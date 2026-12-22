"""The downscales this product does, and the header it reads, so their callers cannot drift apart.

Thumbnails and inline previews want the same twelve lines — open, decode at a
reduced scale, respect EXIF rotation, flatten to RGB, resample, encode JPEG — and
differ only in the numbers they pass and what they do when it fails. Those
differences are real and stay with the callers. The decode is not, and keeping two
copies of it is how one acquires a fix the other does not: the copies had already
diverged on which exceptions they name, so the caller that missed one leaked it to
an HTTP 500 and stranded a temp file on the way out.

**Nothing here decides policy.** No size, no quality, no failure posture, no
caching. It raises what Pillow raises and lets each caller name the exceptions it
means to answer for — a thumbnail's absence is an error the API reports, a
preview's is a picture that simply does not travel, and flattening those into one
behaviour here would make the wrong one right somewhere.
"""

import logging
import math
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import BinaryIO, Final

from PIL import Image, ImageOps

from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: What Pillow raises for a file that is not a picture it can decode, named once
#: so every caller catches the same set: `OSError` for a truncated file (and
#: `UnidentifiedImageError`, which is an `OSError`, for one that is not an image
#: at all), and `ValueError` from `convert` for at least one mode (`La`).
UNDECODABLE: Final[tuple[type[Exception], ...]] = (OSError, ValueError)

#: `UNDECODABLE`, and Pillow's guard against a file engineered to exhaust memory,
#: which derives straight from `Exception`. For a caller that answers both the
#: same way; one that words a bomb differently catches it by name first.
UNREADABLE: Final[tuple[type[Exception], ...]] = (*UNDECODABLE, Image.DecompressionBombError)

#: JPEG, always. Both callers produce something a client renders immediately
#: rather than an archival copy, and the source is already whatever the museum
#: served — re-encoding to a second format would cost a decision nobody needs.
_FORMAT: Final[str] = "JPEG"

#: How many pixels this process decodes at most, as a multiple of the pixel
#: ceiling's area (`TILE_MAX_PIXELS` squared), above the floor below. Four times,
#: so a JPEG a museum served at up to twice the ceiling per side can still be
#: opened to be reduced to it: at the default ceiling this is about 268 million.
DECODE_LIMIT_FACTOR: Final[int] = 4

#: `Image.MAX_IMAGE_PIXELS` as Pillow ships it, about 89 million: Pillow warns
#: above it and refuses above twice it, about 179 million. The limit is never set
#: below it, because every original held before the ceiling bounded direct
#: fetches was decoded under it: a lower ceiling bounds new fetches, and leaves
#: the files a work already holds decodable when its master, mat or palette is
#: made again.
PILLOW_DEFAULT_MAX_IMAGE_PIXELS: Final[int] = 89_478_485

#: The formats an over-ceiling image may be reduced from at ingest: a JPEG decodes
#: at a reduced DCT scale (`draft`), so reducing one never holds its full size in
#: memory. MPO is Pillow's name for a JPEG that carries more than one picture.
REDUCIBLE: Final[frozenset[str]] = frozenset({"JPEG", "MPO"})


#: How much larger than the box it will be fitted to an image is decoded before
#: it is resampled: Pillow's own `reducing_gap` convention. A JPEG decoded at a
#: reduced DCT scale straight to the fitted size is averaged by the decoder, not
#: resampled, and a detailed picture aliases; twice the box leaves the resampler
#: the margin it needs while still decoding at a quarter of the pixels or fewer.
DRAFT_HEADROOM: Final[int] = 2


def draft_with_headroom(image: Image.Image, *, max_edge: int) -> None:
    """Have a JPEG decode at the smallest DCT scale that still holds twice the box it will be fitted inside `max_edge`.

    The box is the image's own fit, not a square of `max_edge`: a square asks a
    square image for exactly the fitted size, which leaves no headroom at all.
    Read from the stored size, before any EXIF rotation, which is the size the
    decoder scales; a fit inside a square is the same box either way round.
    A no-op for formats without reduced decoding, and for an image already
    within twice its box.
    """
    width, height = image.size
    scale = min(1.0, max_edge / max(width, height, 1))
    image.draft("RGB", (max(1, math.ceil(width * scale * DRAFT_HEADROOM)), max(1, math.ceil(height * scale * DRAFT_HEADROOM))))


def decode_limit(max_side: int) -> int:
    """The most pixels an image may have for this process to decode it, under a ceiling of `max_side` per side.

    Four times the ceiling's area, and never less than what Pillow's own default
    decodes (twice `PILLOW_DEFAULT_MAX_IMAGE_PIXELS`), whatever the ceiling.
    """
    return max(DECODE_LIMIT_FACTOR * max_side * max_side, 2 * PILLOW_DEFAULT_MAX_IMAGE_PIXELS)


def bound_decodes(max_side: int) -> None:
    """Make Pillow's guard against oversized images this server's number. Call once, as the process starts.

    **Process-wide, which is why it is one call at startup and nowhere else**:
    `Image.MAX_IMAGE_PIXELS` is read by every decode in the process, the request
    threads' thumbnails and pictures as well as the queue's acquisitions, so a
    caller that set it around one decode would set it for all of them at once.

    Pillow refuses an image above twice its limit and warns from the limit up,
    so the limit is set to half of `decode_limit`: what is refused is above this
    server's number, which is never below Pillow's default, so an original held
    before a ceiling was lowered still opens. The warning below it is silenced,
    because it would print a line of prose to the journal for an image the
    refusal has already been chosen to allow.
    """
    Image.MAX_IMAGE_PIXELS = decode_limit(max_side) // 2
    warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)


def decodes_at_most() -> int | None:
    """The most pixels Pillow decodes in this process now, or None when nothing bounds it (`bound_decodes`)."""
    limit = Image.MAX_IMAGE_PIXELS
    return None if limit is None else 2 * limit


@dataclass(frozen=True, slots=True)
class ImageHeader:
    """What an image's header says: its size as a viewer sees it, and its format by Pillow's name."""

    width: int
    height: int
    #: `JPEG`, `PNG`, `TIFF` and so on; None when Pillow names none.
    format: str | None


@dataclass(frozen=True, slots=True)
class EncodedFrame:
    """A downscaled image and the size it actually came out at.

    The dimensions are the *encoded* ones, not the ones asked for: `thumbnail`
    preserves aspect ratio and never enlarges, so a 300 px source asked to fit 400
    stays 300. Callers report these to a client, so reporting the request instead
    would describe a picture nobody received.
    """

    data: bytes
    width: int
    height: int


def encode_downscaled(source: Path | BinaryIO, *, max_edge: int, quality: int) -> EncodedFrame:
    """Decode `source`, fit it inside `max_edge`, and return it as JPEG bytes.

    `source` is a file on disk or bytes already in memory: the picture store
    re-encodes what a source served without first writing it anywhere, because
    the only file it may write is the re-encoded one.

    Raises whatever Pillow raises — `UnidentifiedImageError` for a file that is
    not an image, `OSError` for a truncated one, `Image.DecompressionBombError`
    for one engineered to exhaust memory, and `ValueError` from `convert` for at
    least one mode (`La`, premultiplied greyscale alpha). Callers catch what they
    mean to answer for.
    """
    with Image.open(source) as image:
        # Decodes at a reduced DCT scale — up to eight times smaller per axis —
        # so a 47-megapixel master never becomes a 47-megapixel bitmap in memory
        # on its way to a few hundred pixels. A no-op for formats without it.
        draft_with_headroom(image, max_edge=max_edge)
        upright = ImageOps.exif_transpose(image) or image
        # CMYK and greyscale scans both appear in museum downloads, and neither
        # saves as a JPEG every client renders the same way.
        frame = upright.convert("RGB")
        frame.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        buffer = BytesIO()
        frame.save(buffer, format=_FORMAT, quality=quality, optimize=True)
        width, height = frame.size
    return EncodedFrame(data=buffer.getvalue(), width=width, height=height)


def inspect(source: Path) -> ImageHeader:
    """The size an image would display at, and its format, without decoding it.

    Reads the header rather than the pixels, so asking a gigapixel master how
    large it is costs no memory — which matters because acquisition asks this of
    every image it writes.

    **EXIF orientation is applied**, so a portrait photograph stored as a rotated
    landscape reports portrait dimensions. The catalogue's width and height feed
    the display-fit verdict and the mat geometry, both of which are judgements
    about the picture as a viewer sees it; reporting the stored orientation would
    make a work that renders tall get judged as though it were wide.

    Raises whatever Pillow raises for a file that is not a readable image, on the
    same terms as `encode_downscaled` above, `Image.DecompressionBombError`
    included for one with more pixels than `decodes_at_most`.
    """
    with Image.open(source) as image:
        width, height = image.size
        # `exif_transpose` would decode; the orientation tag alone answers the
        # question, and values 5 through 8 are the four that transpose the axes.
        orientation = image.getexif().get(0x0112)
        if orientation in (5, 6, 7, 8):
            width, height = height, width
        return ImageHeader(width=width, height=height, format=image.format)


def measure(source: Path) -> tuple[int, int]:
    """The size an image would display at, without decoding it: `inspect`'s width and height."""
    header = inspect(source)
    return header.width, header.height


def reduce_jpeg(source: Path, into: BinaryIO, *, max_side: int, quality: int) -> None:
    """Write `source`, a JPEG, fitted inside `max_side` per side, to `into` as a JPEG.

    For a held original rather than a picture a client shows, so it keeps what a
    later decode reads: the mode (a CMYK scan stays CMYK), the EXIF block (its
    orientation tag says the same thing of the smaller image) and the colour
    profile. Decoded at a reduced DCT scale with twice the fitted size in hand
    (`reducing_gap`, Pillow's convention), so the reduction loses no detail the
    fitted image could show and never decodes the full image when a smaller scale
    holds that much.

    Raises whatever Pillow raises, on the same terms as `encode_downscaled`.
    """
    with Image.open(source) as image:
        kept: dict[str, bytes] = {
            key: value for key in ("exif", "icc_profile") if isinstance(value := image.info.get(key), bytes) and value
        }
        image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS, reducing_gap=2.0)
        image.save(into, format=_FORMAT, quality=quality, **kept)


def reading[T](source: Path, read: Callable[[], T]) -> T:
    """Run a read of `source`, turning any decode failure into one named refusal.

    **The translation lives here for the same reason the decode does**: every
    caller that opens an image needs it, and the copies drift. This module's own
    history is the argument — its two original callers had already diverged on
    which exceptions they named before it existed — and the mat engine and the
    compositor reproduced exactly that, one translating Pillow's failures and one
    letting them escape, so an undecodable original raised a bare
    `UnidentifiedImageError` from whichever path happened to reach it first.

    **This raises where the callers above it may fall back**, and the distinction
    is worth keeping: a work whose bytes will not decode has no mat *and* no
    canvas, because both are read from the same file. A caller that fell back
    here would raise the identical exception a few lines later from a site whose
    message names something unrelated.

    Broad on purpose. The decode seam raises what Pillow raises, and that is
    deliberately not one family — `UnidentifiedImageError` and a truncated file
    give `OSError`, a `La`-mode image gives `ValueError`, and an image engineered
    to exhaust memory gives `DecompressionBombError`, straight from `Exception`.
    These bytes came from a URL discovery found, which the security model treats
    as attacker-influenceable, so the one an attacker *chooses* is the one a
    narrower catch would let escape untranslated.
    """
    try:
        return read()
    except Exception as exc:  # prawduct:allow prawduct/broad-except -- attacker-influenced bytes, translated not swallowed
        # Logged with its type and traceback before it becomes a ServiceError, so
        # a `TypeError` from a future edit to a caller does not read in the
        # journal as a museum having served bad bytes.
        log.warning("reading the image at %s raised %s", source.name, type(exc).__name__, exc_info=True)
        raise ServiceError(
            f"The image at {source.name} could not be read, so it cannot be given a mat or rendered: {exc}"
        ) from exc
