"""A work's dimensions as a label sets them, and the size of the picture they state.

A label's text is `for_label`: one system of units, whole numbers. The height and
width a page draws a picture at, beside others at the same scale, are
`picture_size`.

**The stored string is the source's and stays the source's** (`data-model.md`,
`dimensions`: "as the source states them"). Museums write both systems, in
either order, with fractions of an inch, a comma for a decimal point, a letter
on each number, and several measurements in one string. A wall label reads
better with one system and round numbers, so this turns the first measurement
into the units the deployment asks for, at the moment the label's text is set,
and never writes anything back.

**What it cannot read, it leaves alone.** A first measurement this does not
wholly read comes back as the source wrote it: the source's own words are a
better label than nothing, and a better one than a guess. Only the first part
comes back, read or not, so no dimensions a label is sent carry a line break.
"""

import functools
import math
import re
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Final


class Units(StrEnum):
    """The system a label states a work's dimensions in."""

    IMPERIAL = "imperial"
    METRIC = "metric"


#: How many of each unit make an inch.
_PER_INCH: Final[dict[str, Fraction]] = {
    "in": Fraction(1),
    "cm": Fraction(254, 100),
    "mm": Fraction(254, 10),
}

#: A number as museums write one: a whole number and a fraction ("29 7/16"), a
#: fraction alone ("13/16"), or whole or decimal (with a point or a comma). The
#: fractions come first, because an alternation takes the first branch that
#: matches, and "13" alone matches the start of "13/16".
_NUMBER: Final = r"\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?"

#: One measured value, with the letter some sources put on it ("w203", "h53").
#: The letter must begin a word, so the "h" ending "Width" is not taken for one.
_VALUE: Final = rf"(?:\b[whdWHD]\s*)?(?:{_NUMBER})"

#: Values joined by "×" or "x", then the unit they are all in.
_MEASUREMENT: Final = re.compile(
    rf"(?P<values>{_VALUE}(?:\s*[×xX]\s*{_VALUE})*)\s*(?P<unit>cm|mm|inches|inch|in\b\.?|\")",
)

_ONE_VALUE: Final = re.compile(rf"(?:\b(?P<letter>[whdWHD]))?\s*(?P<number>{_NUMBER})")


def for_label(dimensions: str | None, units: Units) -> str | None:
    """The first measurement in `dimensions`, in `units`, rounded to whole units.

    "76.5 × 97.3 cm (30 1/8 × 38 1/4 in.)" is "30 × 38 in" in imperial and
    "77 × 97 cm" in metric. Words before the first measurement stay with it
    ("Image/paper: 8 × 10 in", "H. 8 in"); later measurements (a mount, a frame,
    a repeat, side panels) are dropped. The source's figures in the asked-for
    system are preferred to a conversion of the other's, since they are what it
    measured.

    **A part this does not wholly read is left as the source wrote it**: two
    measurements in one system ("30 cm × 40 cm"), or a figure outside any
    measurement, would otherwise lose a dimension without saying so. The parts
    after it are dropped as they are after a part that is read, so a line break
    between two measurements never reaches a label.
    """
    if dimensions is None:
        return None
    first = _first_part(dimensions)
    found = list(_MEASUREMENT.finditer(first))
    if not found or not _wholly_read(first, found):
        return first
    qualifier = first[: found[0].start()].strip()
    measurements = [(match.group("values"), _unit(match.group("unit"))) for match in found]
    target = "in" if units is Units.IMPERIAL else "cm"
    values, unit = next(
        ((values, unit) for values, unit in measurements if _system(unit) == _system(target)),
        measurements[0],
    )
    stated = " × ".join(_converted(match, unit, target) for match in _ONE_VALUE.finditer(values))
    text = f"{stated} {target}"
    return f"{qualifier} {text}" if qualifier else text


def _wholly_read(part: str, found: list[re.Match[str]]) -> bool:
    """At most one measurement per system, no figure left outside them, and no
    number this cannot read for certain.

    A comma followed by three digits ("1,200") may be a thousands separator or a
    decimal comma, and a fraction over nought states nothing; either is the
    source's to state, not this function's to guess.
    """
    systems = [_system(_unit(match.group("unit"))) for match in found]
    if len(systems) != len(set(systems)):
        return False
    if any(re.search(r"\d,\d{3}(?!\d)|/0+(?!\d)", match.group(0)) for match in found):
        return False
    outside = part
    for match in found:
        outside = outside.replace(match.group(0), "", 1)
    return not re.search(r"\d", outside)


def _first_part(dimensions: str) -> str:
    """The first measurement's stretch of the string: up to a semicolon or a line break.

    Any line break `str.splitlines` knows, not only a line feed: a renderer breaks a
    row at a carriage return or a line separator too. Empty when no part has text.
    """
    for piece in dimensions.split(";"):
        for part in piece.splitlines():
            if part.strip():
                return part.strip()
    return ""


def _unit(spelled: str) -> str:
    spelled = spelled.lower().rstrip(".")
    return "in" if spelled in {"in", "inch", "inches", '"'} else spelled


def _system(unit: str) -> str:
    return "imperial" if unit == "in" else "metric"


def _converted(value: re.Match[str], unit: str, target: str) -> str:
    """One value, in the target unit, rounded half up to a whole number.

    A value under one whole unit keeps one decimal place, and is never stated
    as less than 0.1, because rounding it would state a size of nothing.
    """
    amount = _parsed(value.group("number")) / _PER_INCH[unit] * _PER_INCH[target]
    shown = f"{max(float(amount), 0.1):.1f}" if amount < 1 else str(math.floor(amount + Fraction(1, 2)))
    return f"{(value.group('letter') or '').lower()}{shown}"


def _parsed(number: str) -> Fraction:
    """A number `_NUMBER` matched, as an exact fraction.

    Split on any whitespace, as `_NUMBER` matches any: text taken from a web page
    often joins "29" and "7/16" with a non-breaking space.
    """
    return sum((Fraction(piece) for piece in number.replace(",", ".").split()), Fraction(0))


# -- the picture's own size ------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PictureSize:
    """How large the work itself is, in centimetres to a millimetre; a side nobody stated is None."""

    height_cm: float | None
    width_cm: float | None

    @property
    def area(self) -> float | None:
        """Square centimetres, or None when either side is unknown."""
        return None if self.height_cm is None or self.width_cm is None else self.height_cm * self.width_cm


#: The words a source names a side with, and which side each is. A length is left
#: out: it is the height of a scroll and the width of a carpet.
_SIDES: Final[dict[str, str]] = {
    **dict.fromkeys(("h", "ht", "height", "hoogte", "hauteur", "höhe", "højde"), "height"),
    **dict.fromkeys(("w", "width", "breedte", "largeur", "breite", "bredde"), "width"),
    **dict.fromkeys(("d", "depth", "diepte", "profondeur", "tiefe", "dybde", "thickness"), "depth"),
    **dict.fromkeys(("diam", "diameter", "diamètre", "durchmesser"), "diameter"),
}

_SIDE_WORD: Final = rf"\b(?:{'|'.join(sorted(_SIDES, key=len, reverse=True))})(?:\.|(?![^\W\d_]))"
_LENGTH_UNIT: Final = r"cm|mm|m|inches|inch|in|ft|feet|\""
_FEET: Final = r"\d++\s*(?:ft\.?|feet|')\s*"

#: A number as `_NUMBER` reads one, taken whole or not at all: a source's text can
#: hold thousands of figures in a row, and every way of splitting them would be tried.
_FIGURE: Final = r"(?<!\d)(?<!\d[.,])(?:\d++\s\d++/\d++|\d++/\d++|\d++(?:[.,]\d++)?)"

#: One side: its name where it has one, any whole feet, a number, and its unit
#: where it has one of its own.
_SIDE: Final = rf"(?:{_SIDE_WORD}\s*:?\s*)?(?:{_FEET}(?=\d))?{_FIGURE}(?![.,]?\d)\s*(?:(?:{_LENGTH_UNIT})(?![^\W\d_])\.?)?"
_BY: Final = rf"\s*(?:[×xX]|[,;]?\s*(?={_SIDE_WORD}))\s*"

#: Sides joined by "×", or by nothing more than the next one's name.
_SIZE: Final = re.compile(rf"{_SIDE}(?:{_BY}{_SIDE})*", re.IGNORECASE)

_ONE_SIDE: Final = re.compile(
    rf"(?:(?P<side>{_SIDE_WORD})\s*:?\s*)?(?:(?P<feet>\d++)\s*(?:ft\.?|feet|')\s*(?=\d))?(?P<number>{_FIGURE})\s*"
    rf"(?:(?P<unit>{_LENGTH_UNIT})(?![^\W\d_]))?",
    re.IGNORECASE,
)

#: Where a size with no label stands among `_PICTURE_PARTS`.
_UNLABELLED: Final[int] = 1

#: What a source calls the part of a work it measured, for the parts that are the
#: picture, the picture itself first. **A word not here is not the picture**: a
#: frame, a mount, a repeat, one panel of three, or a word nobody has met yet.
_PICTURE_PARTS: Final[dict[str, int]] = {
    **dict.fromkeys(("image", "painting", "picture", "composition", "sight", "visible"), 0),
    **dict.fromkeys(("unframed", "plate", "block"), _UNLABELLED),
    **dict.fromkeys(("overall", "object", "work", "canvas", "support", "stretcher", "board", "panel", "sheet", "paper"), 2),
    **dict.fromkeys(
        ("dimensions", "measurements", "size", "of", "the", "approx", "approximately", "about", "c", "ca"), _UNLABELLED
    ),
}
_WITHOUT_ITS_FRAME: Final = re.compile(r"\b(?:without|excluding|excl\.?)\s+(?:the\s+)?frame\b", re.IGNORECASE)

#: How far a stated shape may be from the picture's own and still be the same one.
_SAME_SHAPE: Final[float] = 0.05

_CM_PER_INCH: Final = Fraction(254, 100)
_CM_PER: Final[dict[str, Fraction]] = {
    "cm": Fraction(1),
    "mm": Fraction(1, 10),
    "m": Fraction(100),
    "in": _CM_PER_INCH,
    "ft": 12 * _CM_PER_INCH,
}


#: Above the works of any library this serves, so a read of the whole of it reads each size once.
_REMEMBERED: Final[int] = 32_768


@functools.lru_cache(maxsize=_REMEMBERED)
def picture_size(dimensions: str | None, *, pixels: tuple[int, int] | None = None) -> PictureSize | None:
    """The height and width of the work itself, or None when `dimensions` does not say them for certain.

    Height first, as museums write it, unless the source names the sides, or
    `pixels` (the picture's width and height) shows that the source wrote the
    width first: "92 x 73 cm" beside a picture of just that upright shape is 73
    wide. A third figure is the depth and is dropped.

    A size is the picture's only when what it is a size of is: "Image", "Sheet",
    "Unframed" or nothing at all. A framed size, a mount's, a repeat's, one panel
    of a triptych and any part this does not know give None, because a picture
    drawn beside another at its frame's size would be drawn wrong.
    """
    if dimensions is None:
        return None
    best: tuple[int, PictureSize] | None = None
    # A part with no label of its own goes on with the one before it: AIC states
    # "Including frame: 146.4 × 191.1 cm; 146.4 × 191.2 cm", and both are framed.
    spoken_of: int | None = _UNLABELLED
    for part in re.split(r"[;\r\n\v\f\x85\u2028\u2029]+", dimensions):
        sizes, spoken_of = _picture_sizes(" ".join(part.split()), spoken_of)
        for rank, size in sizes:
            if best is None or rank < best[0]:
                best = (rank, size)
            elif rank == best[0]:
                best = (rank, _completed(best[1], size))
    return None if best is None else _turned(best[1], pixels, named=_names_a_side(dimensions))


def _picture_sizes(part: str, spoken_of: int | None) -> tuple[list[tuple[int, PictureSize]], int | None]:
    """Each size `part` states of the picture itself, with how surely it is the picture (less is surer).

    Beside them, what the part ends speaking of, for the next to go on with.
    `spoken_of` is the rank of what the text was measuring before this part, None
    for something that is not the picture.
    """
    # Figures with no unit are words of the label ("Sheet 3"), not a size.
    found = [match for match in _SIZE.finditer(part) if _has_a_unit(match.group(0))]
    sizes: list[tuple[int, PictureSize]] = []
    index = 0
    while index < len(found):
        first = index
        label = part[found[first - 1].end() if first else 0 : found[first].start()]
        # A size in brackets straight after another is the same size in the other system.
        while index + 1 < len(found) and part[found[index].end() : found[index + 1].start()].strip() == "(":
            index += 1
        same = found[first : index + 1]
        end = found[index].end()
        after = part[end : found[index + 1].start() if index + 1 < len(found) else len(part)]
        index += 1
        if re.search(r"\w", label):
            spoken_of = _rank(label)
        rank = spoken_of
        if rank is None or not _leaves_it_the_picture(after, last=index == len(found)):
            continue
        read = [size for size in (_read(match.group(0)) for match in same) if size is not None]
        # The fullest reading first, then the metric one: it is what the source measured.
        read.sort(key=lambda each: (each[0].width_cm is None, not each[1]))
        if read:
            sizes.append((rank, read[0][0]))
    return sizes, spoken_of


def _rank(label: str) -> int | None:
    """How surely `label` names the picture, or None when it names something else, or nothing this knows."""
    if re.search(r"[\d×]", label):
        return None
    words = re.findall(r"[^\W\d_]+", _WITHOUT_ITS_FRAME.sub(" unframed ", label).casefold())
    ranks = [_PICTURE_PARTS.get(word) for word in words]
    if any(rank is None for rank in ranks):
        return None
    return min((rank for rank in ranks if rank is not None), default=_UNLABELLED)


def _leaves_it_the_picture(after: str, *, last: bool) -> bool:
    """Whether what follows a size leaves it the picture's: not "(framed)", nor a figure this could not read."""
    own = after if last else (re.match(r"[\s.)]*(\([^()]*\))?", after) or [""])[0]
    if re.match(r"[\s.)]*[×xX]\s*\d", after):
        return False
    return _rank(re.sub(r"[()]", " ", own)) is not None


def _has_a_unit(stated: str) -> bool:
    sides = list(_ONE_SIDE.finditer(stated))
    return bool(sides) and sides[-1].group("unit") is not None


def _read(stated: str) -> tuple[PictureSize, bool] | None:
    """The height and width in one stated size, and whether it is metric; None when it is not read for certain."""
    if re.search(r"\d,\d{3}(?!\d)|/0+(?!\d)", stated):
        return None
    sides = list(_ONE_SIDE.finditer(stated))
    units: list[str] = []
    for side in reversed(sides):
        units.insert(0, _length_unit(side.group("unit")) if side.group("unit") else units[0])
    lengths = [
        _centimetres(_parsed(side.group("number")) + 12 * int(side.group("feet") or 0), unit)
        for side, unit in zip(sides, units, strict=True)
    ]
    if any(length <= 0 for length in lengths):
        return None
    metric = units[-1] not in {"in", "ft"}
    names = [_SIDES[side.group("side").rstrip(".").casefold()] if side.group("side") else None for side in sides]
    named = {name: length for name, length in zip(names, lengths, strict=True) if name is not None}
    if named:
        across = named.get("diameter")
        size = PictureSize(height_cm=named.get("height", across), width_cm=named.get("width", across))
        return None if size.height_cm is None and size.width_cm is None else (size, metric)
    if len(lengths) == 1:
        # One length nobody named could be either side, or neither.
        return None
    return PictureSize(height_cm=lengths[0], width_cm=lengths[1]), metric


def _length_unit(spelled: str) -> str:
    spelled = spelled.casefold()
    if spelled in {"inches", "inch", '"'}:
        return "in"
    return "ft" if spelled == "feet" else spelled


def _centimetres(amount: Fraction, unit: str) -> float:
    return round(float(amount * _CM_PER[unit]), 1)


def _names_a_side(dimensions: str) -> bool:
    """Whether the source says which side is which, so no picture need be asked."""
    return any(side.group("side") for side in _ONE_SIDE.finditer(dimensions))


def _completed(size: PictureSize, more: PictureSize) -> PictureSize:
    """`size` with a side it lacks taken from the next part: "Height: 30 cm; Width: 40 cm"."""
    if size.width_cm is None and more.height_cm is None:
        return PictureSize(height_cm=size.height_cm, width_cm=more.width_cm)
    if size.height_cm is None and more.width_cm is None:
        return PictureSize(height_cm=more.height_cm, width_cm=size.width_cm)
    return size


def _turned(size: PictureSize, pixels: tuple[int, int] | None, *, named: bool) -> PictureSize:
    """`size`, or the same two figures the other way round where only that way has the picture's shape."""
    height, width = size.height_cm, size.width_cm
    if named or pixels is None or height is None or width is None or min(pixels) <= 0:
        return size
    drawn = pixels[0] / pixels[1]
    if abs(width / height / drawn - 1) <= _SAME_SHAPE or abs(height / width / drawn - 1) > _SAME_SHAPE:
        return size
    return PictureSize(height_cm=width, width_cm=height)
