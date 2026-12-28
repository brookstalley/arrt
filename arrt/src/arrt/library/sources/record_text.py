"""Reading a holder's label text for the facts a `RecordFacts` carries.

Museums print a maker as "Georges Seurat (French, 1859–1891)" and a size with
its frame beside it. A plugin whose record holds only the printed line reads it
here, so every plugin reads it the same way, and strictly: **a line that is not
wholly of a known shape says nothing**. What is read is written into the
catalogue and stays there, so an empty field is better than one that is nearly
right.
"""

import re
from collections.abc import Iterable
from typing import Final, NamedTuple

#: A nationality, any number of "active in" or "born in" clauses, then the years.
#: "c. 1600", "17th century" and "1600/10" are not years this reads.
_LIFE: Final[re.Pattern[str]] = re.compile(
    r"(?P<nationality>[^\W\d_]+(?:[ -][^\W\d_]+)*)"
    r"(?:, (?:active|born)(?: in)? [^,\d()]+)*"
    r", (?:born |b\. )?(?P<born>\d{4})(?: ?[-–—] ?(?P<died>\d{4})?)?"
)

#: A name, then the life in brackets or on a line of its own.
_NAMED: Final[re.Pattern[str]] = re.compile(r"(?P<name>[^()\n;]+?)\s*(?:\((?P<bracketed>[^()]+)\)|\n(?P<below>[^()\n]+))")

#: The words that make the named person not the maker: their years are not the
#: years of whoever made this.
_NOT_THE_MAKER: Final[re.Pattern[str]] = re.compile(
    r"\b(?:after|attributed|circle|copy|follower|imitator|manner|possibly|probably|school|studio|style|workshop)\b",
    re.IGNORECASE,
)

_UNFRAMED: Final[re.Pattern[str]] = re.compile(r"^(?:without (?:frame|mount(?:ing)?)|unframed)\s*:?\s*", re.IGNORECASE)
_OVERALL: Final[re.Pattern[str]] = re.compile(r"^overall\s*:\s*", re.IGNORECASE)
_FRAMED: Final[re.Pattern[str]] = re.compile(r"\b(?:framed?|framing|mount(?:ed|ing)?|mat|matted)\b", re.IGNORECASE)


class MakerLife(NamedTuple):
    """What a label says of the person who made a work, each part only where it says it."""

    nationality: str | None = None
    born: int | None = None
    died: int | None = None


def maker_life(text: object) -> MakerLife:
    """The nationality and years in a maker's label line, or nothing when the line is of any other shape.

    Reads "French, 1859–1891", and the same after one name: "Georges Seurat
    (French, 1859–1891)", or on the line below it. Two people, a workshop, an
    attribution, or a year the label calls approximate says nothing.
    """
    line = text.strip() if isinstance(text, str) else ""
    named = _NAMED.fullmatch(line)
    if named is not None:
        if _NOT_THE_MAKER.search(named.group("name")):
            return MakerLife()
        line = (named.group("bracketed") or named.group("below")).strip()
    found = _LIFE.fullmatch(line)
    if found is None:
        return MakerLife()
    born, died = int(found.group("born")), found.group("died")
    return MakerLife(found.group("nationality"), born, None if died is None else int(died))


def one_line(text: object) -> str | None:
    """A record's text on one line, or None for anything that is not text or says nothing."""
    return (" ".join(text.split()) or None) if isinstance(text, str) else None


def own_size(text: object) -> str | None:
    """The work's own size out of a holder's list of measurements, as the holder writes it.

    Measurements are parted by semicolons or line breaks. One the holder calls
    unframed is the work's, and is given without that word; otherwise whatever is
    not a frame's or a mount's, which may be several (a sheet and its plate).
    """
    if not isinstance(text, str):
        return None
    parts = [" ".join(part.split()) for line in text.splitlines() for part in line.split(";") if part.strip()]
    unframed = [_UNFRAMED.sub("", part) for part in parts if _UNFRAMED.match(part)]
    kept = unframed or [part for part in parts if not _FRAMED.search(part)]
    if len(kept) == 1:
        return _OVERALL.sub("", kept[0]) or None
    return "; ".join(kept) or None


def height_by_width(heights: Iterable[object], widths: Iterable[object], *, unit: str = "cm") -> str | None:
    """The size, as in "45.5 × 68.5 cm", of a work whose record keeps its measurements apart.

    None unless there is one of each: two heights that disagree have no answer to
    pick, and a height alone is not a size.
    """
    high, wide = ({number for value in values if (number := _measure(value)) is not None} for values in (heights, widths))
    if len(high) != 1 or len(wide) != 1:
        return None
    return f"{high.pop():g} × {wide.pop():g} {unit}"


def _measure(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if 0 < number < float("inf") else None
