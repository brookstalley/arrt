"""The years a work's free-text date states, for ordering works and for saying what is true of them.

**The stored string is the source's and stays the source's** (`Artwork.date_created`).
This reads years out of it when they are asked for, and never writes one back.

**A year here is a year the source wrote.** "c. 1834" states 1834, "1921/33"
states 1921 and 1933, "100 BCE–500 CE" states −100 and 500, "1880s" states 1880.
"19th century" and "Edo period (1615–1868)" state no year of the work's, so they
have none: placing them would be this module's guess and not the source's word.

**What may be said of a work is narrower than where it sorts.** `exact` is true
only when every word beside the years was understood and none of them hedges, so
a word nobody taught this ("begun", "vers") makes the date inexact, never exact.
"Made a hundred years ago this year" is said only of an exact date.
"""

import functools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

#: The latest year read as one. A four-digit number past it is an inventory
#: number or a typing error, whatever the calendar says today.
_LATEST_YEAR: Final[int] = 2099

#: Words that say a date is not certain, wherever they stand.
_HEDGES: Final[re.Pattern[str]] = re.compile(
    r"\?|\b(?:c|ca|circa|cca|about|around|approx|approximately|probably|possibly|perhaps|maybe|uncertain|unknown|"
    r"before|after|by|until|early|late|mid|vers|avant|après|um|etwa|nach|vor|omkring|ongeveer)\b",
    re.IGNORECASE,
)

_MONTH_NAMES: Final[str] = (
    "january february march april may june july august september october november december "
    "jan feb mar apr jun jul aug sep sept oct nov dec "
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre "
    "januar februar märz juni juli oktober dezember januari februari maart mei augustus"
)
_MONTHS: Final[frozenset[str]] = frozenset(_MONTH_NAMES.split())

#: Words that may stand beside a year and leave it exact: months, seasons, what
#: joins two years, and what a year of making is introduced by.
_BESIDE_A_YEAR: Final[str] = (
    "spring summer autumn fall winter "
    "and to in dated made painted drawn executed modeled modelled carved woven photographed "
    "st nd rd th et bis"
)
_PLAIN_WORDS: Final[frozenset[str]] = _MONTHS | frozenset(_BESIDE_A_YEAR.split())

#: The fewest figures a year has with no era beside it: a shorter number is a day,
#: a dynasty or a century.
_FEWEST_FIGURES: Final[int] = 3

#: The first year anyone speaks of a decade from: "the 1890s", never "the 890s".
_DECADES_FROM: Final[int] = 1000

_BEFORE_CHRIST: Final = r"(?:b\.?\s?c\.?(?:\s?e\.?)?|av\.?\s*j\.?-?\s*c\.?)(?![a-z])"
_AFTER_CHRIST: Final = r"(?:c\.?\s?e\.?|a\.?\s?d\.?|ap\.?\s*j\.?-?\s*c\.?)(?![a-z])"

#: One year as it is written, with the mark of its era or its decade where it
#: has one.
_YEAR: Final[re.Pattern[str]] = re.compile(
    rf"(?<!\d)(?<!\d\.)(?:(?P<ad>{_AFTER_CHRIST})\s*)?(?P<digits>\d{{1,4}})(?!\d)"
    rf"(?:\s*(?P<bc>{_BEFORE_CHRIST})|\s*(?P<ce>{_AFTER_CHRIST})|(?P<decade>['’]?s\b))?",
    re.IGNORECASE,
)

#: A year and the shortened end of its span: "1888–89", "1921/33", "1650-5". Not
#: the day of a second date ("1935 - 15 mars 1936").
_SHORT_END: Final[re.Pattern[str]] = re.compile(
    rf"(?<!\d)(?P<first>\d{{4}})(?P<join>\s*[-–—/]\s*)(?P<end>\d{{1,2}})(?![\d/]|\.\d|st\b|nd\b|rd\b|th\b|\.?\s+(?:{'|'.join(sorted(_MONTHS))})\b)",
    re.IGNORECASE,
)

#: A calendar date in figures, whose year is the only part that is one.
_CALENDAR: Final[re.Pattern[str]] = re.compile(
    r"(?<!\d)(?:(?P<leading>\d{4})[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.](?P<trailing>\d{4}))(?!\d)"
)

_ASIDE: Final[re.Pattern[str]] = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")


@dataclass(frozen=True, slots=True)
class StatedDate:
    """The first and last year a date states, and whether it says so without a hedge."""

    #: Negative before the common era: 100 BCE is −100. There is no year 0.
    first: int
    last: int
    #: Every word beside the years was understood, and none says *about*.
    exact: bool

    @property
    def single_year(self) -> int | None:
        """The one year the work was made in, or None when the date is a span or a guess."""
        return self.first if self.exact and self.first == self.last else None

    @property
    def decade(self) -> int | None:
        """The decade the whole date falls in, by its first year (1890), or None when it is hedged or spans two.

        None before `_DECADES_FROM` too.
        """
        start = self.first - self.first % 10
        return start if self.exact and self.first >= _DECADES_FROM and self.last <= start + 9 else None


#: Above the works of any library this serves, so a read of the whole of it reads each date once.
_REMEMBERED: Final[int] = 32_768


@functools.lru_cache(maxsize=_REMEMBERED)
def stated_date(text: str | None) -> StatedDate | None:
    """The years `text` states, or None when it states none.

    Read from the first part of the text that states a year: what follows a comma
    or a semicolon ("1884–86, border added 1888–89") and what stands in brackets
    ("1912 (removed 1967)") is about something else, unless it is nothing but
    more years ("1898, 1900") or the whole text is in brackets.
    """
    if text is None:
        return None
    plain = " ".join(text.split())
    supplied = plain.startswith("[") and plain.endswith("]")
    if plain and _ASIDE.fullmatch(plain):
        plain = plain[1:-1]
    asides = _ASIDE.findall(plain)
    parts = [part.strip() for part in re.split(r"[,;]", _ASIDE.sub(" ", plain))]
    read = [(part, _years_in(part)) for part in parts]
    at = next((index for index, (_part, years) in enumerate(read) if years), None)
    if at is None:
        return None
    part, years = read[at]
    exact = _wholly_understood(part)
    for later, more in read[at + 1 :]:
        if more and not _words_beside_years(later):
            years = [*years, *more]
            exact = exact and _wholly_understood(later)
        elif not more and _hedges(later):
            exact = False
    # Brackets with a year of their own date something else ("base c. 1922");
    # without one they speak of the date before them ("1890 (?)").
    if any(_hedges(aside) for aside in asides if not _years_in(aside)):
        exact = False
    first = years[0][0]
    last = max(end for _start, end in years)
    if last < first:
        return StatedDate(first=first, last=first, exact=False)
    # Square brackets round the whole date are a cataloguer's own: the work does not say it.
    return StatedDate(first=first, last=last, exact=exact and not supplied)


@dataclass(frozen=True, slots=True)
class _Written:
    """One year as it is written: its figures, its era where one is beside it, and whether it is a plural ("1880s")."""

    number: int
    common_era: bool | None
    decade: bool


def _years_in(part: str) -> list[tuple[int, int]]:
    """Each year `part` states, in order, as the first and last year it covers: itself, or a decade's ten."""
    text = _SHORT_END.sub(_with_whole_end, _CALENDAR.sub(lambda date: date.group("leading") or date.group("trailing"), part))
    found: list[_Written] = []
    for match in _YEAR.finditer(text):
        figures = match.group("digits")
        before = match.group("bc") is not None
        era = before or match.group("ce") is not None or match.group("ad") is not None
        if int(figures) == 0 or (int(figures) > _LATEST_YEAR and not before):
            continue
        if len(figures) < _FEWEST_FIGURES and not era and not _joins_an_era(text, match):
            continue
        found.append(_Written(int(figures), (not before) if era else None, match.group("decade") is not None))
    years: list[tuple[int, int]] = []
    for index, written in enumerate(found):
        year = written.number if _is_common_era(found, index) else -written.number
        years.append((year, year + _covered(written.number) if written.decade and year > 0 else year))
    return years


def _is_common_era(found: Sequence[_Written], index: int) -> bool:
    """Whether the year at `index` is of the common era, by its own mark or by the one its span ends with.

    "300–100 BCE" writes the era once, for both. A smaller number before a larger
    one is not so: nothing counts up to a year before the era.
    """
    written = found[index]
    if written.common_era is not None:
        return written.common_era
    marked = next((later for later in found[index + 1 :] if later.common_era is not None), None)
    return marked is None or bool(marked.common_era) or marked.number > written.number


def _covered(number: int) -> int:
    """How many years past `number` a plural covers: "1880s" nine, and "1800s" ninety-nine, since it may mean the century."""
    if number % 100 == 0:
        return 99
    return 9 if number % 10 == 0 else 0


def _joins_an_era(text: str, match: re.Match[str]) -> bool:
    """Whether a short number starts a span whose end carries the era: the 27 of "27–14 BCE"."""
    rest = text[match.end() :]
    return re.match(rf"\s*[-–—/]\s*\d{{1,4}}\s*(?:{_BEFORE_CHRIST}|{_AFTER_CHRIST})", rest, re.IGNORECASE) is not None


def _with_whole_end(span: re.Match[str]) -> str:
    """ "1888–89" as "1888–1889". An end that would run backwards ("1889-12") stays as written, and is no year."""
    first, end = span.group("first"), span.group("end")
    whole = first[: -len(end)] + end
    return f"{first}{span.group('join')}{whole}" if int(whole) > int(first) else span.group(0)


def _hedges(part: str) -> bool:
    """Whether `part` says it is not certain. Read without the years and their eras, whose "B.C." is no circa."""
    return _HEDGES.search(_YEAR.sub(" ", part)) is not None


def _words_beside_years(part: str) -> list[str]:
    """The words of `part` that are neither a year nor its era or decade."""
    return re.findall(r"[^\W\d_]+", _YEAR.sub(" ", part))


def _wholly_understood(part: str) -> bool:
    """Whether every word beside the years is one that leaves them exact, and every figure is a year or a day."""
    if _hedges(part) or any(word.casefold() not in _PLAIN_WORDS for word in _words_beside_years(part)):
        return False
    backwards = [span for span in _SHORT_END.finditer(part) if _with_whole_end(span) == span.group(0)]
    return not backwards or _CALENDAR.search(part) is not None
