"""Where in a picture there is something to recognise: a square of it, as fractions of its sides.

Today shows a piece of one work and lets a person see whether they know it, so
the piece has to have something in it. This looks for where the picture changes
most, in edges and in tone together, and answers nothing for a picture that
changes nowhere: a square of an even colour field is a colour and not a detail.

**The borders are left out.** A scan's own edge, a frame and a signature's
corner are where the strongest lines often are, and none is what a person
remembers of a picture.

It reads the tile the library already keeps, reduced further, so it takes a few
milliseconds whatever the size of the master.
"""

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PIL import Image, ImageChops, ImageFilter

from arrt.library.services.imaging import UNDECODABLE
from arrt.library.services.thumbnails import ThumbnailService, ThumbnailUnavailable

log = logging.getLogger(__name__)

#: The side of the square, as a part of the picture's shorter side: enough to
#: hold a face or a hand, too little to give the whole away.
_SIDE: Final[float] = 0.34

#: The part of each side left out at each border.
_BORDER: Final[float] = 0.08

#: The longer side the picture is read at. Texture finer than this (a canvas's
#: weave, a print's grain) is not what anyone recognises, and reads as detail.
_READ_AT: Final[int] = 192

#: The least a square must hold, in the units of `_scores`. Read off forty real
#: works: a Rothko's fields (8), Kelly's three bands (15) and an Albers of two
#: near tones (18) fall under it; a mark on a Still (20), a wave (26) and a face
#: (42) are above.
_LEAST: Final[float] = 19.0

#: Regions remembered: more than are asked for in a year of days.
_REMEMBERED: Final[int] = 2048


@dataclass(frozen=True, slots=True)
class Region:
    """A part of a picture: its left, top, width and height as fractions of the picture's own."""

    x: float
    y: float
    width: float
    height: float


class DetailService:
    """Find the part of a held work's picture worth recognising, once per picture."""

    def __init__(self, thumbnails: ThumbnailService) -> None:
        self._thumbnails = thumbnails
        self._lock = threading.Lock()
        #: By work and by its tile's own stamp, so a replaced picture is read again.
        self._found: dict[tuple[str, int, int], Region | None] = {}

    def region_of(self, artwork_id: str) -> Region | None:
        """The part to show, or None for a picture with none, or with no file to read."""
        try:
            tile = self._thumbnails.thumbnail(artwork_id)
            stamp = tile.stat()
        except (ThumbnailUnavailable, OSError) as absent:
            log.info("no detail can be read of work %s: %s", artwork_id, absent)
            return None
        key = (artwork_id, stamp.st_mtime_ns, stamp.st_size)
        with self._lock:
            if key in self._found:
                return self._found[key]
        region = region_in(tile)
        with self._lock:
            if len(self._found) >= _REMEMBERED:
                self._found.clear()
            self._found[key] = region
        return region


def region_in(path: Path) -> Region | None:
    """`DetailService.region_of` for a picture file; None too for one that cannot be read."""
    try:
        with Image.open(path) as picture:
            picture.draft("RGB", (_READ_AT, _READ_AT))
            read = picture.convert("RGB")
    except UNDECODABLE as unreadable:
        log.warning("no detail can be read of %s: %s", path, unreadable)
        return None
    return telling_region(read)


def telling_region(picture: Image.Image) -> Region | None:
    """The square of `picture` that holds the most, its borders left out; None when none holds enough."""
    read = picture.convert("RGB")
    read.thumbnail((_READ_AT, _READ_AT))
    width, height = read.size
    side = max(1, round(min(width, height) * _SIDE))
    scores = _scores(read, side)
    best: tuple[float, int, int] | None = None
    across, down = round(width * _BORDER), round(height * _BORDER)
    for top in range(down, height - down - side + 1):
        for left in range(across, width - across - side + 1):
            score = scores[(top + side // 2) * width + left + side // 2]
            if best is None or score > best[0]:
                best = (score, left, top)
    if best is None or best[0] < _LEAST:
        return None
    _, left, top = best
    return Region(
        x=round(left / width, 4), y=round(top / height, 4), width=round(side / width, 4), height=round(side / height, 4)
    )


def _scores(picture: Image.Image, side: int) -> list[float]:
    """For each pixel, how much the square of `side` around it holds: its mean edge, times how far its tones range.

    Edges alone choose a field of grass over the horse in it, and range alone
    chooses the line where a wall meets a floor; a face, a hand or a knot of
    figures has both.
    """
    # The strongest of the three colours' edges, so a red shape on a green
    # ground of the same lightness has an outline.
    red, green, blue = (band.filter(ImageFilter.FIND_EDGES) for band in picture.split())
    edges = _around(ImageChops.lighter(ImageChops.lighter(red, green), blue), side)
    grey = picture.convert("L")
    # How far each point is from the tone around it, rather than a variance: a
    # square of an 8-bit value kept in 8 bits loses every quiet difference.
    ranges = _around(ImageChops.difference(grey, grey.filter(ImageFilter.BoxBlur(side // 2))), side)
    return [(edge * tones) ** 0.5 for edge, tones in zip(edges, ranges, strict=True)]


def _around(band: Image.Image, side: int) -> bytes:
    """For each pixel of a single 8-bit band, the mean of the square of `side` around it."""
    return band.filter(ImageFilter.BoxBlur(side // 2)).tobytes()
