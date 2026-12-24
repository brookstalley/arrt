"""A work's palette, named from its pixels in a small fixed vocabulary.

**Free, offline and deterministic, by the owner's ruling of 2026-12-14**: "let's
try the free offline approach first, then see how it does". No model is asked,
nothing is spent, and the same master gives the same palette on every machine.
A model-labelled palette is the alternative that ruling left open.

**The vocabulary is closed** (`PALETTE_VOCABULARY`): the eleven basic colour
terms of English, which are the words a curator says and the taste side can
match, and four words for the picture's character. A closed set is what keeps
the Artworks rail's Palette group short and every value countable; a free
description ("a hazy blue-grey dusk") would be a value on one work each.

**How a colour becomes a work's.** The picture is brought down to a thumbnail, a
flat margin around it is trimmed, and median cut reduces it to a few dozen
colours, each of which is named by where it falls in CIE LCh. A name is the
work's when the colours carrying it cover a tenth of the picture, or a quarter
for a neutral (Black, White, Grey), at most `_MOST_COLOURS` of them, commonest
first; a picture where no name reaches its share (a confetti of many colours) is
named by its commonest, so every picture has at least one colour, and a work
with a palette is never mistaken for one still owed it.

**The first name is the colour the eye goes to**, because *By colour* files a
work under it. That is the commonest, unless the commonest is dull (a neutral, a
Brown, or a colour too weak to carry) and a vivid one covers a modest part of
the picture: a blazing sky over dark trees is a red picture and not a grey one,
though the trees and the dusk cover three times as much.

Each threshold was judged by eye over the distinct works of the owner's
catalogue copy, and each states what it was set against.

`PALETTE_RULE` is the rule's name, written as each row's `source_note`: a
change to the rule that would give any work a different answer is a new name, and
the old one joins `EARLIER_PALETTE_RULES`. Preparation withdraws the rows of
those, and every start queues each work with no row of today's rule, so a work
already read is read again by itself.
"""

from dataclasses import dataclass
from math import atan2, degrees, hypot
from pathlib import Path
from typing import Final, cast

from PIL import Image, ImageChops, ImageOps

from arrt.library.acquisition.color import rgb_to_lab
from arrt.library.services.imaging import reading

#: What every palette row says it came from, and so which rows the next answer
#: replaces. Names the rule's version, because a changed rule is a different claim.
PALETTE_RULE: Final[str] = "palette from the image, rule 2"

#: What rows say that an earlier version of the rule wrote. A reading withdraws
#: them first: left, they would hold the old order, and a name both rules give
#: would keep its old row, so the work would be owed a palette for ever.
EARLIER_PALETTE_RULES: Final[tuple[str, ...]] = ("palette from the image, rule 1",)

#: The colour names, in the order the rule tests them.
COLOUR_NAMES: Final[tuple[str, ...]] = (
    "Red",
    "Orange",
    "Yellow",
    "Green",
    "Blue",
    "Purple",
    "Pink",
    "Brown",
    "Black",
    "White",
    "Grey",
)

#: The words for a picture's character: its key (Dark, Light) and its
#: saturation (Muted, Vivid). At most one of each pair.
CHARACTER_NAMES: Final[tuple[str, ...]] = ("Dark", "Light", "Muted", "Vivid")

#: Every value a palette facet can take.
PALETTE_VOCABULARY: Final[frozenset[str]] = frozenset(COLOUR_NAMES + CHARACTER_NAMES)

_NEUTRALS: Final[frozenset[str]] = frozenset({"Black", "White", "Grey"})

#: The thumbnail's long edge. Palette is a question about areas, not detail, and
#: 160 px answers it in tens of milliseconds from a 7,680 px master.
_EDGE: Final[int] = 160

#: How many colours median cut reduces the thumbnail to. Enough that one box
#: rarely straddles two names: at a handful, Albers' violet and red squares
#: averaged into one colour that was neither.
_CLUSTERS: Final[int] = 48

#: How far a pixel's largest channel may differ from the corner's and still be
#: margin, and how much of the picture a trim must leave. A museum's photograph
#: often sits on a white or grey ground, which otherwise counts as the work's
#: White (a fifth of an Albers that has none); a trim leaving less than a quarter
#: would be cutting into a picture whose corner colour is its own.
_MARGIN_TOLERANCE: Final[int] = 24
_MARGIN_MIN_KEPT: Final[float] = 0.25

#: The share of the picture a colour name needs to be the work's. Neutrals need
#: more: at one tenth, Grey was the palette of three works in four, which filters
#: nothing.
_COLOUR_SHARE: Final[float] = 0.10
_NEUTRAL_SHARE: Final[float] = 0.25

#: The most colour names a work carries: a palette is what the picture is mostly
#: made of, and Kelly's five-band panel is about as far as that goes.
_MOST_COLOURS: Final[int] = 4

#: Mean L* below which a picture is Dark, and above which it is Light.
_DARK_BELOW: Final[float] = 35.0
_LIGHT_ABOVE: Final[float] = 70.0

#: Vivid: at least this share of the picture has chroma above `_VIVID_CHROMA`.
_VIVID_CHROMA: Final[float] = 45.0
_VIVID_SHARE: Final[float] = 0.20

#: Muted: the picture has colour (at least this share is not a neutral) and that
#: colour is weak (its mean chroma is below `_MUTED_CHROMA`). Measured over the
#: coloured part only, so a black-and-white Kline or a Mondrian on a white ground
#: is not called muted for being mostly without colour.
_MUTED_MIN_COLOURED: Final[float] = 0.30
_MUTED_CHROMA: Final[float] = 25.0

#: The share of the picture one colour must cover vividly (chroma above
#: `_VIVID_CHROMA`) to be named before a dull colour covering more. Magritte's
#: red sky is 0.22 of *The Banquet* and Rothko's red field 0.20 of a picture
#: filed under Brown; the red on Gober's white bag is 0.09, and that is a white
#: bag.
_LEADING_SHARE: Final[float] = 0.15


@dataclass(frozen=True, slots=True)
class _Below:
    """A corner of LCh: chroma below one value, and lightness past another."""

    chroma: float
    lightness: float


#: Chroma below which no colour reads as a hue.
_HUELESS: Final[float] = 10.0
#: Paper and cream: faintly coloured and light (lightness above), read as white or grey.
_PAPER: Final[_Below] = _Below(chroma=16.0, lightness=78.0)
#: Soot: faintly coloured and very dark (lightness below).
_SOOT: Final[_Below] = _Below(chroma=14.0, lightness=20.0)
#: A dark colour still too dull to name a hue by (lightness below).
_NEAR_BLACK: Final[_Below] = _Below(chroma=25.0, lightness=18.0)
#: Where a neutral is Black, and where White; Grey between.
_BLACK_BELOW: Final[float] = 22.0
_WHITE_ABOVE: Final[float] = 85.0
#: A red that is Brown: dull and not light (lightness below).
_UMBER: Final[_Below] = _Below(chroma=30.0, lightness=60.0)
#: An orange or yellow that is Brown: dark and not saturated, or dull and not light.
_OCHRE_DARK: Final[_Below] = _Below(chroma=60.0, lightness=50.0)
_OCHRE_DULL: Final[_Below] = _Below(chroma=30.0, lightness=70.0)
#: Pink: a light red or purple towards magenta, or a pale, soft red (lightness above).
_ROSE_LIGHTNESS: Final[float] = 65.0
_ROSE_HUE: Final[float] = 330.0
_PALE_RED: Final[_Below] = _Below(chroma=45.0, lightness=72.0)
#: The upper hue angle of each family, in order; Red also wraps past the last.
_FAMILIES: Final[tuple[tuple[float, str], ...]] = (
    (45.0, "Red"),
    (75.0, "Orange"),
    (110.0, "Yellow"),
    (200.0, "Green"),
    (300.0, "Blue"),
    (340.0, "Purple"),
)


def palette_of(image_path: Path) -> tuple[str, ...]:
    """The work's palette: its colour names, the one the eye goes to first and then commonest first, then its character.

    Raises `ServiceError` for an image that will not decode, as every reader of
    a work's image does (`imaging.reading`).
    """
    return reading(image_path, lambda: _palette(image_path))


def name_of(lightness: float, a: float, b: float) -> str:
    """The colour name of one CIE LAB colour.

    Neutrals first, by chroma: below `_HUELESS` nothing reads as a hue, and paper
    and cream read as white up to `_PAPER` (Demuth's and Kline's grounds were
    Yellow without it). Then the hue angle picks a family, and lightness and
    chroma pick Brown and Pink out of the warm families, which is where English
    puts them: Brown is a dark or dull orange or yellow, and a dull dark red
    (umber), but a saturated dark red stays Red (Johns' Target and Rothko's
    maroon were Brown when it did not).
    """
    chroma = hypot(a, b)
    hue = degrees(atan2(b, a)) % 360
    paper = chroma < _PAPER.chroma and lightness > _PAPER.lightness
    soot = chroma < _SOOT.chroma and lightness < _SOOT.lightness
    if chroma < _HUELESS or paper or soot:
        return _neutral(lightness)
    if chroma < _NEAR_BLACK.chroma and lightness < _NEAR_BLACK.lightness:
        return "Black"
    return _warm(_family(hue), hue=hue, lightness=lightness, chroma=chroma)


def _neutral(lightness: float) -> str:
    """The neutral a colour with no hue to speak of is, by its lightness."""
    if lightness < _BLACK_BELOW:
        return "Black"
    if lightness > _WHITE_ABOVE:
        return "White"
    return "Grey"


def _warm(family: str, *, hue: float, lightness: float, chroma: float) -> str:
    """The family's name, or Brown or Pink where English names a warm colour apart from its hue."""
    umber = family == "Red" and chroma < _UMBER.chroma and lightness < _UMBER.lightness
    dark_ochre = chroma < _OCHRE_DARK.chroma and lightness < _OCHRE_DARK.lightness
    dull_ochre = chroma < _OCHRE_DULL.chroma and lightness < _OCHRE_DULL.lightness
    if umber or (family in ("Orange", "Yellow") and (dark_ochre or dull_ochre)):
        return "Brown"
    rose = family in ("Red", "Purple") and lightness > _ROSE_LIGHTNESS and hue >= _ROSE_HUE
    pale_red = family == "Red" and lightness > _PALE_RED.lightness and chroma < _PALE_RED.chroma
    if rose or pale_red:
        return "Pink"
    return family


def _family(hue: float) -> str:
    """The hue family of a CIE LCh hue angle, in degrees."""
    for upper, family in _FAMILIES:
        if hue < upper:
            return family
    return "Red"


def _palette(image_path: Path) -> tuple[str, ...]:
    with Image.open(image_path) as image:
        image.draft("RGB", (_EDGE * 2, _EDGE * 2))
        upright = ImageOps.exif_transpose(image) or image
        frame = upright.convert("RGB")
        frame.thumbnail((_EDGE, _EDGE), Image.Resampling.LANCZOS)
    frame = _trimmed(frame)
    quantised = frame.quantize(colors=_CLUSTERS, method=Image.Quantize.MEDIANCUT)
    palette = quantised.getpalette() or []
    # (count, palette index) pairs; a quantised image has at most `_CLUSTERS`.
    counts: list[tuple[int, int]] = quantised.getcolors(maxcolors=256) or []  # type: ignore[assignment]
    total = sum(count for count, _ in counts) or 1

    shares: dict[str, float] = {}
    vividly: dict[str, float] = {}
    chromas: dict[str, float] = {}
    mean_lightness = 0.0
    coloured = 0.0
    coloured_chroma = 0.0
    for count, index in counts:
        lab = rgb_to_lab((palette[index * 3], palette[index * 3 + 1], palette[index * 3 + 2]))
        share = count / total
        chroma = hypot(lab.a, lab.b)
        name = name_of(lab.l, lab.a, lab.b)
        shares[name] = shares.get(name, 0.0) + share
        chromas[name] = chromas.get(name, 0.0) + chroma * share
        mean_lightness += lab.l * share
        if chroma > _VIVID_CHROMA:
            vividly[name] = vividly.get(name, 0.0) + share
        if name not in _NEUTRALS:
            coloured += share
            coloured_chroma += chroma * share

    dull = {name for name, share in shares.items() if _is_dull(name, chromas[name] / share)}
    colours = _led_by_the_vivid(colours_of(shares), vividly=vividly, dull=dull)

    character: list[str] = []
    if mean_lightness < _DARK_BELOW:
        character.append("Dark")
    elif mean_lightness > _LIGHT_ABOVE:
        character.append("Light")
    if sum(vividly.values()) >= _VIVID_SHARE:
        character.append("Vivid")
    elif coloured >= _MUTED_MIN_COLOURED and coloured_chroma / coloured < _MUTED_CHROMA:
        character.append("Muted")
    return (*colours, *character)


def colours_of(shares: dict[str, float]) -> list[str]:
    """The colour names a picture carries, from the share of it each name covers.

    Commonest first; a tie is broken by name, so the answer never depends on the
    order median cut returned its boxes in.
    """
    ranked = sorted(shares.items(), key=lambda item: (-item[1], item[0]))
    covering = [name for name, share in ranked if share >= (_NEUTRAL_SHARE if name in _NEUTRALS else _COLOUR_SHARE)]
    return covering[:_MOST_COLOURS] or [ranked[0][0]]


def _is_dull(name: str, chroma: float) -> bool:
    """Whether a colour of this name and mean chroma is one the eye passes over for a vivid one."""
    return name in _NEUTRALS or name == "Brown" or chroma < _MUTED_CHROMA


def _led_by_the_vivid(colours: list[str], *, vividly: dict[str, float], dull: set[str]) -> list[str]:
    """`colours` with the vivid one the eye goes to first, where a dull one led.

    Only the first place changes, and only from a dull colour: where the
    commonest is a colour in its own right (Kelly's blue panels beside red and
    yellow ones), covering most is what being the picture's colour means.
    """
    if colours[0] not in dull:
        return colours
    leading = [name for name in colours if name not in dull and vividly.get(name, 0.0) >= _LEADING_SHARE]
    if not leading:
        return colours
    # The most of it, and by name between equals, for the same reason `colours_of` sorts so.
    first = min(leading, key=lambda name: (-vividly[name], name))
    return [first, *(name for name in colours if name != first)]


def _trimmed(frame: Image.Image) -> Image.Image:
    """The picture without a flat margin around it.

    **A margin surrounds the picture, so all four corners must share its
    colour.** One corner alone would take a band of colour running along one
    edge of the picture (Kelly's panels, Rothko's fields) for a ground, and cut
    the work's own colour away.
    """
    width, height = frame.size
    corners = [_rgb(frame, x, y) for x in (0, width - 1) for y in (0, height - 1)]
    if any(max(abs(one - two) for one, two in zip(corners[0], corner, strict=True)) > _MARGIN_TOLERANCE for corner in corners):
        return frame
    ground = Image.new("RGB", frame.size, corners[0])
    difference = ImageChops.difference(frame, ground)
    # The largest channel's difference, so a margin differing only in blue (whose
    # luma is small) is still told apart from the picture.
    red, green, blue = difference.split()
    largest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    box = largest.point(lambda value: 255 if value > _MARGIN_TOLERANCE else 0).getbbox()
    if box is None:
        return frame
    kept = (box[2] - box[0]) * (box[3] - box[1])
    if kept < _MARGIN_MIN_KEPT * frame.size[0] * frame.size[1]:
        return frame
    return frame.crop(box)


def _rgb(frame: Image.Image, x: int, y: int) -> tuple[int, int, int]:
    """One pixel of an RGB image, typed as the three channels it is."""
    red, green, blue = cast("tuple[int, int, int]", frame.getpixel((x, y)))
    return red, green, blue


__all__ = [
    "CHARACTER_NAMES",
    "COLOUR_NAMES",
    "EARLIER_PALETTE_RULES",
    "PALETTE_RULE",
    "PALETTE_VOCABULARY",
    "colours_of",
    "name_of",
    "palette_of",
]
