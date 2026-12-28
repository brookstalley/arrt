"""Whether a scan shows the picture somebody pressed, by its shape and by its look.

A search finds a work's scans by what their records say, and a record can be right and
the picture not: Commons ties to *The Starry Night* the whole of it and five details, to
*The Night Watch* a book's cover, and to *Whaam!* a photograph of Lichtenstein standing
before it. All of those are of the work, by title and by maker, and large. So the scan is
looked at beside the picture the page showed.

**From two small copies, on this machine, and the same answer every time**: no model is
asked. Both are read in grey, evened out, so a black-and-white plate, a faded one and one
with a colour cast compare as the picture under them does.

**What is asked is whether one can be laid over the other**, each side of either allowed
to give up a thin strip: honest scans of one work differ by a border, or by where they
were trimmed, and by no more than that. Every pairing of strips is tried coarsely and the
best few brought to register, and then what is compared is the paint: shapes a few
hundredths of the picture across, not where it is light and dark. That is what tells a
work's other versions from its other scans, since the five *Berceuse*s share a
composition and not one brushstroke. A detail, a cover cut from the picture and a
photograph of the room cannot be laid over it at all.

**The work's recorded size is a second witness, and can only condemn**, once it is one a
work can have (`registry/sizes.py`). A flat work's scan has the work's shape. Where the
picture the page showed has not, either that is a detail or a photograph of something
else, or the size is wrong. Nothing here can say which, so **neither is believed**: no scan
is compared with the one or doubted by the other, and all of them wait for a person. Nor
is the size believed while a picture is named that could not be fetched to check it by.

**Every answer says what settled it** (`Why`), so that a scan turned away by a wrong size
can be told from one that fell just short of being alike.

What the numbers below were set on, and how they sort it, is the table the tests read:
`tests/fixtures/scan_likeness.json`, described in `wikidata-findings.md` § A scan that is
not the picture.
"""

import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import cached_property
from io import BytesIO
from itertools import product
from pathlib import Path
from typing import Final

from PIL import Image, ImageChops, ImageFilter, ImageOps

from arrt.library.registry import RegistryImageSize
from arrt.library.registry.sizes import plausible_size
from arrt.library.services.imaging import UNREADABLE, draft_with_headroom

#: The side of the square both pictures are read at. A square, whatever their shapes, so
#: that a strip is a share of a side in both.
_SIDE: Final[int] = 192

#: What the paint is read between, as blurs of that square in pixels: finer than the first
#: a small copy does not hold, and coarser than the second is where it is light and dark.
_FINEST: Final[float] = 1
_COARSEST: Final[float] = 7

#: The widest strip a side may give up, as a share of it: what surrounds the picture in
#: the scan, and what the scan was trimmed of.
BORDER: Final[float] = 0.05
TRIM: Final[float] = 0.06

#: How alike the paint must be, laid over at the best register found, from 0 for no
#: likeness to 1 for the same.
ALIKE: Final[float] = 0.70

#: How far what is laid over may be from the shape of what it lies on, as a factor. Two
#: scans of one work agree to a couple of parts in a hundred; a frame's moulding is as wide
#: at the sides as at the top, so what is left of a framed picture is out of shape.
STRETCH: Final[float] = 1.05

#: How far a flat work's scan may be from the work's recorded shape, as a factor.
SHAPE: Final[float] = 1.25

#: The coarse search: every side's strip at each of these shares of its bound, compared
#: at this many pixels a side; and how many of the best are brought to register.
_COARSE: Final[tuple[float, ...]] = (-1.0, -0.5, 0.0, 0.5, 1.0)
_COARSE_PX: Final[int] = 16
_STARTS: Final[int] = 3

#: How alike the very small copies must be for two pictures to be brought to register at
#: all. Six in seven of the pairs that are not of one picture end here, a sixth of the
#: work; the least alike of those that are was 0.51.
_WORTH_REGISTERING: Final[float] = 0.40

#: The register: the picture's side in pixels, and how far a strip moves at a time.
_FINER: Final[tuple[tuple[int, float], ...]] = ((24, 0.02), (32, 0.01), (48, 0.005), (64, 0.0025))

#: A strip on each side, left, top, right, bottom, as a share of the side. Above nought it
#: is cut from the scan, as a border is; below, from the picture it is compared with.
_Strips = tuple[float, float, float, float]
_NONE: Final[_Strips] = (0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Glance:
    """A picture as it is compared: its shape, and its paint evened out on a small square."""

    width: int
    height: int
    paint: Image.Image

    @cached_property
    def bordered(self) -> Mapping[_Strips, bytes]:
        """Its coarse cuts as a scan, by what each side gives up."""
        return _coarse_cuts(self.paint, BORDER)

    @cached_property
    def trimmed(self) -> Mapping[_Strips, bytes]:
        """Its coarse cuts as the picture scans are laid over: made once, however many are."""
        return _coarse_cuts(self.paint, TRIM)


@dataclass(frozen=True, slots=True)
class Laid:
    """How one picture lay over another at the best register found."""

    alike: float
    strips: _Strips
    #: How far what is left of one, its strips given up, is from the shape of what is left
    #: of the other, as a factor: 1 where they are the same shape.
    stretch: float = 1.0

    @property
    def matches(self) -> bool:
        """Whether that is near enough for the one to show the whole of the other."""
        return self.alike >= ALIKE and self.stretch <= STRETCH


def glance(source: Path | bytes) -> Glance | None:
    """A picture read for comparing, or `None` when it cannot be read as one."""
    try:
        with Image.open(source if isinstance(source, Path) else BytesIO(source)) as image:
            draft_with_headroom(image, max_edge=2 * _SIDE)
            grey = (ImageOps.exif_transpose(image) or image).convert("L")
            width, height = grey.size
            square = grey.resize((_SIDE, _SIDE), Image.Resampling.BOX if min(grey.size) >= _SIDE else Image.Resampling.BILINEAR)
    except UNREADABLE:
        return None
    even = ImageOps.equalize(square)
    paint = ImageChops.subtract(
        even.filter(ImageFilter.GaussianBlur(_FINEST)), even.filter(ImageFilter.GaussianBlur(_COARSEST)), offset=128
    )
    return Glance(width=width, height=height, paint=paint)


class Why(StrEnum):
    """What settled whether a scan shows the picture: one for each way there is, for whoever reads the log."""

    #: Yes: it can be laid over the picture.
    LIES_OVER = "lies_over"

    #: No: it is not the shape the work's recorded size gives it.
    OUT_OF_SHAPE = "out_of_shape"
    #: No: it cannot be laid over the picture.
    UNLIKE = "unlike"

    #: Not known: it is unlike the picture, and of a thing in the round, which has other sides.
    ANOTHER_SIDE = "another_side"
    #: Not known: the picture and the work's recorded size disagree, so neither is believed.
    SIZE_AT_ODDS = "size_at_odds"
    #: Not known: there is no picture to compare with. Wikidata names none, or no item is known.
    NO_PICTURE = "no_picture"
    #: Not known: the picture there is may be of something else (`library/reproductions.py`).
    PICTURE_DOUBTED = "picture_doubted"
    #: Not known: what Commons has is no picture that can be opened here, or is one too large to.
    PICTURE_UNREADABLE = "picture_unreadable"
    #: Not known: Commons did not give the picture this time.
    COMMONS_SILENT = "commons_silent"
    #: Not known: Wikidata did not say what the work's picture is this time.
    WIKIDATA_SILENT = "wikidata_silent"
    #: Not known: the scan's own small copy is not kept here.
    NO_PREVIEW = "no_preview"
    #: Not known: the scan's own small copy cannot be read as a picture.
    PREVIEW_UNREADABLE = "preview_unreadable"
    #: Not known: whoever asked had no more time for it.
    OUT_OF_TIME = "out_of_time"

    @property
    def may_pass(self) -> bool:
        """Whether asking again soon may well answer: it was somebody's silence or haste, and nothing about the two pictures."""
        return self in {Why.COMMONS_SILENT, Why.WIKIDATA_SILENT, Why.OUT_OF_TIME}


@dataclass(frozen=True, slots=True)
class Pictured:
    """A work as the page showed it: what a scan of it is compared with."""

    #: Its picture, or `None` where there is none that could be read or trusted.
    glance: Glance | None
    #: Its recorded height over its width, or `None` where that is not recorded or not believed.
    shape: float | None
    #: Whether it is a thing in the round, which another honest photograph shows from
    #: another side: likeness can then vouch for a scan, and nothing here can doubt one.
    in_the_round: bool
    #: Why there is no `glance`. Says nothing where there is one.
    without: Why = Why.NO_PICTURE

    @property
    def says_something(self) -> bool:
        """Whether there is anything to compare a scan with."""
        return self.glance is not None or self.shape is not None


def pictured(
    glance: Glance | None,
    *,
    height_cm: float | None,
    width_cm: float | None,
    in_the_round: bool,
    without: Why = Why.NO_PICTURE,
) -> Pictured:
    """The work as a reference: its picture and its recorded shape, or neither where the two disagree.

    `without` is why there is no `glance`, where there is none. A picture that is named and
    could not be had leaves the size unbelieved too: it is the picture that would show the
    size to be another's, or its sides to be swapped. One that may be of something else
    would show neither, so it is as if there were none, and the size is believed.
    """
    height, width = (None, None) if in_the_round else plausible_size(height_cm, width_cm, None)
    unchecked = glance is None and without not in {Why.NO_PICTURE, Why.PICTURE_DOUBTED}
    if height is None or width is None or unchecked:
        return Pictured(glance=glance, shape=None, in_the_round=in_the_round, without=without)
    if glance is not None and None in plausible_size(height, width, RegistryImageSize(width=glance.width, height=glance.height)):
        return Pictured(glance=None, shape=None, in_the_round=False, without=Why.SIZE_AT_ODDS)
    return Pictured(glance=glance, shape=height / width, in_the_round=False, without=without)


@dataclass(frozen=True, slots=True)
class Compared:
    """What comparing one scan with its work's picture said, and what settled it."""

    #: Whether the scan shows the whole of the picture, or `None` when nobody can say, which is never a yes.
    shows: bool | None
    why: Why
    #: How the one lay over the other, where it came to that.
    laid: Laid | None = None


def compare(scan: Glance, work: Pictured) -> Compared:
    """Whether a scan shows the whole of the picture the page showed.

    A work with no picture to trust leaves the question open, and so does a scan unlike
    the picture of a thing in the round.
    """
    if work.shape is not None and abs(math.log(scan.height / scan.width / work.shape)) > math.log(SHAPE):
        return Compared(shows=False, why=Why.OUT_OF_SHAPE)
    if work.glance is None:
        return Compared(shows=None, why=work.without)
    laid = lay(scan, work.glance)
    if laid.matches:
        return Compared(shows=True, why=Why.LIES_OVER, laid=laid)
    if work.in_the_round:
        return Compared(shows=None, why=Why.ANOTHER_SIDE, laid=laid)
    return Compared(shows=False, why=Why.UNLIKE, laid=laid)


def lay(scan: Glance, over: Glance) -> Laid:
    """How well one picture lies over another, each side of either giving up a strip at most.

    The first way found that is near enough is the answer, since bringing the others to
    register too could only say the same thing better.
    """
    laying = _Laying(scan, over)
    starts = [Laid(alike=laying.alike(_NONE, _COARSE_PX), strips=_NONE), *_coarsely(scan, over)]
    starts.sort(key=lambda start: start.alike, reverse=True)
    best = _stretched(scan, over, starts[0])
    if best.alike < _WORTH_REGISTERING:
        return best
    tried: list[Laid] = []
    for start in starts:
        tried.append(_stretched(scan, over, _registered(laying, start.strips)))
        if tried[-1].matches:
            return tried[-1]
    return max(tried, key=lambda found: found.alike)


def _stretched(scan: Glance, over: Glance, laid: Laid) -> Laid:
    """The same, with how far out of shape what is left of the one is."""
    borders, trims = _apart(laid.strips)
    apart = math.log(_shape_within(scan, borders) / _shape_within(over, trims))
    return replace(laid, stretch=math.exp(abs(apart)))


def _shape_within(picture: Glance, strips: _Strips) -> float:
    left, top, right, bottom = strips
    return picture.height * (1 - top - bottom) / (picture.width * (1 - left - right))


def _coarsely(scan: Glance, over: Glance) -> list[Laid]:
    """The few pairings of strips most alike when every one is tried on a very small copy."""
    shares = [share * (BORDER if share > 0 else TRIM) for share in _COARSE]
    tried: list[Laid] = []
    for left, top, right, bottom in product(shares, repeat=4):
        strips = (left, top, right, bottom)
        borders, trims = _apart(strips)
        tried.append(Laid(alike=_correlation(scan.bordered[borders], over.trimmed[trims]), strips=strips))
    tried.sort(key=lambda laid: laid.alike, reverse=True)
    return tried[:_STARTS]


def _registered(laying: _Laying, start: _Strips) -> Laid:
    """The strips moved a little at a time, on finer and finer copies, while that brings the two nearer."""
    best = Laid(alike=-1.0, strips=start)
    for pixels, step in _FINER:
        best = Laid(alike=laying.alike(best.strips, pixels), strips=best.strips)
        nearer = True
        while nearer:
            nearer = False
            for strips in _moves(best.strips, step):
                alike = laying.alike(strips, pixels)
                if alike > best.alike + 1e-6:
                    best, nearer = Laid(alike=alike, strips=strips), True
    return best


def _moves(strips: _Strips, step: float) -> Iterator[_Strips]:
    """One side moved by a step, or two facing sides moved together, within what a side may give up."""
    ways = [(side, None) for side in range(4)] + [(0, 2), (1, 3)]
    for (side, facing), by in product(ways, (-step, step)):
        moved = list(strips)
        moved[side] += by
        if facing is not None:
            moved[facing] -= by
        if all(-TRIM - 1e-9 <= strip <= BORDER + 1e-9 for strip in moved):
            yield (moved[0], moved[1], moved[2], moved[3])


def _apart(strips: _Strips) -> tuple[_Strips, _Strips]:
    """What is cut from the scan, and what is cut from the picture it is laid over."""
    left, top, right, bottom = strips
    return (
        (max(0.0, left), max(0.0, top), max(0.0, right), max(0.0, bottom)),
        (max(0.0, -left), max(0.0, -top), max(0.0, -right), max(0.0, -bottom)),
    )


class _Laying:
    """One picture laid over another, which cuts and compares each way of doing it once.

    Bringing the best few starts to register tries most ways several times over. Each cut
    lets go of the interpreter and waits to have it back, which costs nothing on a quiet
    server and five milliseconds beside one busy thread: a thousand cuts were 60 ms alone
    and a second and a half during a Keep (2026-12-24).
    """

    def __init__(self, scan: Glance, over: Glance) -> None:
        self._scan = scan
        self._over = over
        self._cuts: dict[tuple[bool, _Strips, int], bytes] = {}
        self._alike: dict[tuple[_Strips, int], float] = {}

    def alike(self, strips: _Strips, pixels: int) -> float:
        """How alike the two are with these strips given up, at so many pixels a side."""
        known = self._alike.get((strips, pixels))
        if known is None:
            borders, trims = _apart(strips)
            known = _correlation(self._cut(borders, pixels, scan=True), self._cut(trims, pixels, scan=False))
            self._alike[strips, pixels] = known
        return known

    def _cut(self, strips: _Strips, pixels: int, *, scan: bool) -> bytes:
        kept = self._cuts.get((scan, strips, pixels))
        if kept is None:
            kept = _cut((self._scan if scan else self._over).paint, strips, pixels)
            self._cuts[scan, strips, pixels] = kept
        return kept


def _coarse_cuts(paint: Image.Image, most: float) -> Mapping[_Strips, bytes]:
    """`_cut` at the coarse size for every pairing of the coarse strips up to `most`, nine to a resize.

    A resize takes the columns and then the rows, so the nine ways of cutting the sides
    are laid beside each other and the top and bottom cut from all of them at once.
    """
    ways = list(product([share * most for share in _COARSE if share >= 0], repeat=2))
    row = _COARSE_PX * len(ways)
    beside = Image.new("L", (row, _SIDE))
    for at, (left, right) in enumerate(ways):
        box = (left * _SIDE, 0, (1 - right) * _SIDE, _SIDE)
        beside.paste(paint.resize((_COARSE_PX, _SIDE), Image.Resampling.BILINEAR, box=box), (at * _COARSE_PX, 0))
    cuts: dict[_Strips, bytes] = {}
    for top, bottom in ways:
        band = (0, top * _SIDE, row, (1 - bottom) * _SIDE)
        cut = beside.resize((row, _COARSE_PX), Image.Resampling.BILINEAR, box=band).tobytes()
        for at, (left, right) in enumerate(ways):
            first = at * _COARSE_PX
            cuts[left, top, right, bottom] = b"".join(
                cut[line * row + first : line * row + first + _COARSE_PX] for line in range(_COARSE_PX)
            )
    return cuts


def _cut(paint: Image.Image, strips: _Strips, pixels: int) -> bytes:
    left, top, right, bottom = strips
    box = (left * _SIDE, top * _SIDE, (1 - right) * _SIDE, (1 - bottom) * _SIDE)
    return paint.resize((pixels, pixels), Image.Resampling.BILINEAR, box=box).tobytes()


def _correlation(one: bytes, other: bytes) -> float:
    """How two grey pictures rise and fall together: 1 for the same, 0 for no likeness, and 0 where either is flat."""
    count = len(one)
    sum_one, sum_other = sum(one), sum(other)
    vary_one = count * math.sumprod(one, one) - sum_one * sum_one
    vary_other = count * math.sumprod(other, other) - sum_other * sum_other
    if vary_one <= 0 or vary_other <= 0:
        return 0.0
    return (count * math.sumprod(one, other) - sum_one * sum_other) / math.sqrt(vary_one * vary_other)
