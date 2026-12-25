"""What is held that a few half-remembered words fit, each work with what the words found in it.

The listing's own `q` finds words written about a work: its title, its artist's
name, its description, medium and date. Somebody looking for a picture they half
remember says what it *was*: "the Japanese one", "something orange", "that 1950s
one". So this also reads what each work is: where its artist is from, its
movements, subjects, colours and making, and the years it was made in.

**A title or an artist's name comes first, always**: works are in the order of how
directly the words name them, so nothing found by what it is can push down
something found by name. Every work the listing's `q` finds is here too.

**Each asked word must be answered**, by anything at all: "dutch 17th century"
is both. A word that asks for nothing ("from", "the", "picture") is passed over.

The catalogue alone answers this: no network, and no model.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from arrt.library.dates import StatedDate, stated_date
from arrt.library.media import called
from arrt.library.naming import names_somebody, names_the_work
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.folding import search_fold
from arrt.persistence.records import Artist, Artwork, VocabularyKind
from arrt.services.errors import ServiceError

#: How many works are given when nobody says, and the most that may be asked for.
DEFAULT_FOUND: Final[int] = 50
MOST_FOUND: Final[int] = 200


class MatchKind(StrEnum):
    """What of a work the words found. A title and an artist's name are not here: the work's own label says those."""

    NATIONALITY = "nationality"
    MOVEMENT = "movement"
    SUBJECT = "subject"
    PALETTE = "palette"
    MEDIUM = "medium"
    #: When it was made: the decade or century asked for, or the date as the source wrote it.
    ERA = "era"
    #: Words in what is written about it; `value` is the word.
    DESCRIPTION = "description"


@dataclass(frozen=True, slots=True)
class Match:
    """One thing the words found in a work, as the work's own record says it."""

    kind: MatchKind
    value: str


@dataclass(frozen=True, slots=True)
class Found:
    """One work, and what in it answered. Empty when its title or its artist's name did."""

    work_id: str
    matched: tuple[Match, ...]
    #: Whether the words are its title, or its title and its artist's name (`library/naming.py`).
    named: bool = False


@dataclass(frozen=True, slots=True)
class HeldFound:
    """The works found, the most directly named first, and how many there are in all."""

    works: Sequence[Found]
    total: int
    #: How many the listing's own `q` finds with the same words, which is what *Collection* shows for them.
    by_words: int


#: The facets the words are looked for in, and the order in which one of two equal answers is told.
_FACETS: Final[Mapping[VocabularyKind, MatchKind]] = {
    VocabularyKind.MOVEMENT: MatchKind.MOVEMENT,
    VocabularyKind.SUBJECT: MatchKind.SUBJECT,
    VocabularyKind.PALETTE: MatchKind.PALETTE,
    VocabularyKind.MEDIUM: MatchKind.MEDIUM,
    VocabularyKind.ERA: MatchKind.ERA,
}
_KIND_ORDER: Final[Sequence[MatchKind]] = tuple(MatchKind)

#: Words that ask for nothing: the ones that join others, and what every work here is.
#: Left out unless they are all there is.
_NOTHING_WORDS: Final[str] = (
    "a an and by for from in of on or some something that the this to with "
    "art artwork artworks image images one ones picture pictures piece pieces work works"
)
_ASKING_NOTHING: Final[frozenset[str]] = frozenset(_NOTHING_WORDS.split())

#: The fewest letters of a word that may stand for a longer one: "japan" is the
#: start of *Japanese*, and "man" must not be the start of *manuscript*.
_FEWEST_LETTERS: Final[int] = 4

#: Two spellings of one word.
_SPELLINGS: Final[Mapping[str, str]] = {"gray": "grey", "colour": "color", "watercolour": "watercolor", "violet": "purple"}

#: A country, and what its people and their art are called, where one is not
#: simply the start of the other. Read on both sides, since a source may write either.
_PEOPLES: Final[Mapping[str, str]] = {
    "britain": "british",
    "china": "chinese",
    "denmark": "danish",
    "england": "english",
    "finland": "finnish",
    "flanders": "flemish",
    "france": "french",
    "germany": "german",
    "greece": "greek",
    "holland": "dutch",
    "iceland": "icelandic",
    "ireland": "irish",
    "italy": "italian",
    "mexico": "mexican",
    "netherlands": "dutch",
    "netherlandish": "dutch",
    "norway": "norwegian",
    "poland": "polish",
    "portugal": "portuguese",
    "scotland": "scottish",
    "spain": "spanish",
    "sweden": "swedish",
    "switzerland": "swiss",
    "turkey": "turkish",
    "wales": "welsh",
}
#: Whose people are British too.
_BRITISH: Final[frozenset[str]] = frozenset({"english", "scottish", "welsh"})

_ORDINAL_WORDS: Final[str] = (
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
    "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth twenty-first"
)
_ORDINALS: Final[Mapping[str, int]] = {word: number for number, word in enumerate(_ORDINAL_WORDS.split(), start=1)}
#: The times a person asks for: a century by number or word, and a decade.
_CENTURY: Final[re.Pattern[str]] = re.compile(
    rf"\b(?:(?P<number>\d{{1,2}})(?:st|nd|rd|th)|(?P<word>{'|'.join(sorted(_ORDINALS, key=len, reverse=True))}))"
    r"[\s-]+c(?:ent(?:ury|uries|\.)?|\.)?(?![a-z])(?P<before>\s*b\.?\s?c\.?(?:\s?e\.?)?(?![a-z]))?"
)
_YEARS_FROM: Final[re.Pattern[str]] = re.compile(r"(?<![\d'’])(?P<start>\d{3}0)['’]?s\b")
_SHORT_DECADE: Final[re.Pattern[str]] = re.compile(r"(?<![\w'’])['’]?(?P<ten>[1-9]0)['’]?s\b")

_WORDS: Final[re.Pattern[str]] = re.compile(r"[^\W_]+")


@dataclass(frozen=True, slots=True)
class _Time:
    """A decade or a century somebody asked for."""

    #: As it is told back: "1950s", "19th century".
    label: str
    #: As it was typed, folded, for a title that says it in words.
    typed: str
    first: int
    last: int

    def holds(self, date: StatedDate) -> bool:
        """A date beginning or ending in it; for a century, one that touches it at all."""
        if date.first > self.last or date.last < self.first:
            return False
        ends_in_it = self.first <= date.first <= self.last or self.first <= date.last <= self.last
        return ends_in_it or self.last - self.first >= _A_CENTURY


_A_CENTURY: Final[int] = 99
_HUNDRED: Final[int] = 100


@dataclass(frozen=True, slots=True)
class _Word:
    """One asked word: as typed and folded, and as it meets a fact's own words."""

    typed: str
    plain: tuple[str, ...]
    #: The same, where a country is its people: "france" is *French*.
    people: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Asked:
    #: The words with no time in them, and the times.
    words: tuple[_Word, ...]
    times: tuple[_Time, ...]
    #: Every word as the listing's `q` reads them.
    as_typed: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Fact:
    kind: MatchKind
    value: str
    words: tuple[str, ...]
    #: Where it stands among its own kind: a picture is Orange first or Orange last.
    place: int


@dataclass(frozen=True, slots=True)
class _Held:
    """One work, read once for every search until something is written."""

    id: str
    #: Its title, folded, which works found alike are ordered by.
    title: str
    #: Its artist's name, folded.
    maker: str
    #: Its title and its artist's name, folded, and the words of both.
    named: str
    named_words: frozenset[str]
    #: Everything the listing's `q` reads, folded.
    text: str
    facts: tuple[_Fact, ...]
    #: The date and the medium as written, for a word inside one ("1931", "canvas").
    written: tuple[tuple[MatchKind, str, str], ...]
    date: StatedDate | None


class HeldSearchService:
    """Find held works by name, and by what they are."""

    def __init__(self, store: CatalogueStore) -> None:
        self._store = store
        #: The last reading, and the file's mark when it was made, as one value.
        self._kept: tuple[tuple[int, int], Sequence[_Held]] | None = None

    def find(self, q: str, *, limit: int | None = None) -> HeldFound:
        """The held works, archived ones included as the listing includes them, that every word of `q` finds something in."""
        shown = DEFAULT_FOUND if limit is None else limit
        if not 1 <= shown <= MOST_FOUND:
            raise ServiceError(f"limit must be between 1 and {MOST_FOUND}, got {shown}.")
        asked = _read(q)
        if not asked.as_typed:
            return HeldFound(works=(), total=0, by_words=0)
        found: list[tuple[tuple[int, int, str, str], _Held, tuple[Match, ...]]] = []
        by_words = 0
        for work in self._works():
            by_words += all(word in work.text for word in asked.as_typed)
            answer = _answer(work, asked)
            if answer is not None:
                rank, place, matched = answer
                found.append(((rank, place, work.title, work.id), work, matched))
        found.sort(key=lambda entry: entry[0])
        # Somebody's name is a way of asking for all of theirs, and of no one work called after them.
        somebody = names_somebody(q, (work.maker for _order, work, _matched in found))
        works = tuple(
            Found(work.id, matched, named=not somebody and names_the_work(q, title=work.title, maker=work.maker))
            for _order, work, matched in found[:shown]
        )
        return HeldFound(works=works, total=len(found), by_words=by_words)

    def _works(self) -> Sequence[_Held]:
        with self._store.reading():
            mark, kept = self._store.written_mark(), self._kept
            if kept is not None and kept[0] == mark:
                return kept[1]
            works = self._store.list_artworks(WorkQuery(), limit=-1, offset=0).artworks
            artists = {artist.id: artist for artist in self._store.list_artists()}
            facets = self._store.facet_values_of([work.id for work in works], _FACETS.keys())
        held = [_held(work, artists.get(work.artist_id or ""), facets.get(work.id, ())) for work in works]
        if mark is not None:
            self._kept = (mark, held)
        return held


def _held(work: Artwork, artist: Artist | None, facets: Sequence[tuple[VocabularyKind, str]]) -> _Held:
    name = "" if artist is None else artist.name
    facts: list[_Fact] = []
    if artist is not None and artist.nationality:
        facts.append(_Fact(MatchKind.NATIONALITY, artist.nationality, _peoples(_words(artist.nationality)), 0))
    places: dict[VocabularyKind, int] = {}
    for kind, value in facets:
        place = places[kind] = places.get(kind, -1) + 1
        # Which colour a picture is of first says how much of it is that colour. No other facet's order says anything.
        facts.append(_Fact(_FACETS[kind], value, _words(value), place if kind is VocabularyKind.PALETTE else 0))
    if work.medium:
        # And by what a person calls it: an etching is a print, whether or not its museum says so.
        facts.append(_Fact(MatchKind.MEDIUM, work.medium, _words(" ".join((work.medium, *called(work.medium)))), 0))
    named = f"{search_fold(work.title)}\n{search_fold(name)}"
    written = [(MatchKind.MEDIUM, work.medium), (MatchKind.ERA, work.date_created)]
    about = (work.title, work.description, work.commentary, work.medium, work.date_created, name)
    return _Held(
        id=work.id,
        title=search_fold(work.title),
        maker=search_fold(name),
        named=named,
        named_words=frozenset(_WORDS.findall(named)),
        text="\n".join(search_fold(text) for text in about if text),
        facts=tuple(facts),
        written=tuple((kind, text, search_fold(text)) for kind, text in written if text),
        date=stated_date(work.date_created),
    )


#: How directly the words name a work, the most first. A work's place in the answer.
_NAMED: Final[int] = 0
_PART_NAMED: Final[int] = 1
_IS_IT: Final[int] = 2
_WRITTEN_OF: Final[int] = 3


def _answer(work: _Held, asked: _Asked) -> tuple[int, int, tuple[Match, ...]] | None:
    """How `work` answers every part of what was asked, or None when some part finds nothing in it."""
    # A word that is one of the title's own is answered. One that is only part of
    # one ("red" in *Fred*) may be better answered by what the work is.
    open_words = [word for word in asked.words if word.typed not in work.named_words]
    told, place, left = _told(work.facts, open_words)
    rank = max((_nameness(work, word) for word in open_words), default=_NAMED)
    if told:
        rank = min(rank, _IS_IT)
    for word in left:
        if word.typed in work.named:
            continue
        written = _written_match(work, word.typed)
        if written is None:
            return None
        match, how = written
        told.append(match)
        rank = max(rank, how)
    for time in asked.times:
        if time.typed in work.named:
            continue
        in_time = _time_match(work, time)
        if in_time is None:
            return None
        told.append(in_time)
        rank = max(rank, _WRITTEN_OF if in_time.kind is MatchKind.DESCRIPTION else _IS_IT)
    return rank, place, tuple(dict.fromkeys(told))


def _nameness(work: _Held, word: _Word) -> int:
    """How directly a word that is not one of the name's own still names the work: *Orangerie* is named by "orange"."""
    if word.typed not in work.named:
        return _IS_IT
    # The middle of a word names nothing: "red" is in *Snow-Covered*, and found there only because the listing finds it.
    return _PART_NAMED if any(name.startswith(word.typed) for name in work.named_words) else _WRITTEN_OF


def _told(facts: Sequence[_Fact], words: Sequence[_Word]) -> tuple[list[Match], int, list[_Word]]:
    """The fewest facts that answer the words, the fullest answer first; the place the least direct holds; and the words left."""
    told: list[Match] = []
    place, left = 0, list(words)
    while left:
        best: tuple[tuple[int, int, int, int], _Fact, set[_Word]] | None = None
        for fact in facts:
            answered = {word: closeness for word in left if (closeness := _closeness(word, fact)) is not None}
            if not answered:
                continue
            spare = len(fact.words) - len(answered)
            order = (-len(answered), sum(answered.values()), _KIND_ORDER.index(fact.kind), spare)
            if best is None or order < best[0]:
                best = (order, fact, set(answered))
        if best is None:
            break
        _order, fact, answered_words = best
        told.append(Match(fact.kind, fact.value))
        place = max(place, fact.place)
        left = [word for word in left if word not in answered_words]
    return told, place, left


def _closeness(word: _Word, fact: _Fact) -> int | None:
    """0 when `word`'s own words are the fact's, 1 when one is only the start of one of them, None when one is neither."""
    parts = word.people if fact.kind is MatchKind.NATIONALITY else word.plain
    if not parts:
        return None
    if all(part in fact.words for part in parts):
        return 0
    meets = _is_people if fact.kind is MatchKind.NATIONALITY else _is_start
    if all(any(meets(part, of) for of in fact.words) for part in parts):
        return 1
    return None


def _is_start(part: str, of: str) -> bool:
    return part == of or (len(part) >= _FEWEST_LETTERS and of.startswith(part))


def _is_people(part: str, of: str) -> bool:
    """A country is the start of its people, and a source may write either: "Russian" is asked of *born Russia*."""
    return _is_start(part, of) or _is_start(of, part)


def _written_match(work: _Held, word: str) -> tuple[Match, int] | None:
    """Where in the work's text `word` stands, and how much that says: *colored glass* is found by "red", and is given last."""
    for kind, text, folded in work.written:
        if word in folded:
            begins = any(part.startswith(word) for part in _WORDS.findall(folded)) or not word.isalnum()
            return Match(kind, text), _IS_IT if begins else _WRITTEN_OF
    return (Match(MatchKind.DESCRIPTION, word), _WRITTEN_OF) if word in work.text else None


def _time_match(work: _Held, time: _Time) -> Match | None:
    if work.date is not None and time.holds(work.date):
        return Match(MatchKind.ERA, time.label)
    label = _words(time.label)
    if work.date is None and any(fact.kind is MatchKind.ERA and fact.words == label for fact in work.facts):
        return Match(MatchKind.ERA, time.label)
    for kind, text, folded in work.written:
        if time.typed in folded:
            return Match(kind, text)
    # Word by word, as the listing's `q` reads them, so that nothing it finds is missing here.
    return Match(MatchKind.DESCRIPTION, time.typed) if all(word in work.text for word in time.typed.split()) else None


def _read(q: str) -> _Asked:
    """What was typed, as the times in it and its other words."""
    folded = " ".join(search_fold(q).split())
    times: list[_Time] = []

    def took(time: _Time) -> str:
        times.append(time)
        return " "

    rest = _CENTURY.sub(lambda match: took(_century(match)), folded)
    rest = _YEARS_FROM.sub(lambda match: took(_years_from(match, int(match["start"]))), rest)
    rest = _SHORT_DECADE.sub(lambda match: took(_years_from(match, 1900 + int(match["ten"]))), rest)
    typed = rest.split()
    asking = [word for word in typed if word not in _ASKING_NOTHING]
    words = dict.fromkeys(asking if asking or times else typed)
    return _Asked(words=tuple(_word(word) for word in words), times=tuple(times), as_typed=tuple(folded.split()))


def _word(typed: str) -> _Word:
    plain = _words(typed)
    return _Word(typed=typed, plain=plain, people=tuple(_PEOPLES_PLAIN.get(word, word) for word in plain))


def _century(match: re.Match[str]) -> _Time:
    number = int(match["number"]) if match["number"] else _ORDINALS[match["word"]]
    suffix = "th" if number % _HUNDRED in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    # The years a person means and the years a cataloguer does, both: 1800 and 1900 are each the 19th.
    last = number * _HUNDRED
    if match["before"]:
        return _Time(f"{number}{suffix} century BCE", match[0].strip(), -last, _HUNDRED - last)
    return _Time(f"{number}{suffix} century", match[0].strip(), last - _HUNDRED, last)


def _years_from(match: re.Match[str], start: int) -> _Time:
    """ "1950s" is ten years, and "1800s" a hundred."""
    return _Time(f"{start}s", match[0].strip(), start, start + (99 if start % _HUNDRED == 0 else 9))


def _words(text: str) -> tuple[str, ...]:
    """The words of `text` as two ways of writing one thing meet: folded, one spelling, one of a thing, and its movement."""
    return tuple(_plain(word) for word in _WORDS.findall(search_fold(text)))


def _plain(word: str) -> str:
    word = _SPELLINGS.get(word, word)
    if word.endswith("ists"):
        return f"{word[:-2]}m"
    if word.endswith("ist"):
        return f"{word[:-1]}m"
    if len(word) > _FEWEST_LETTERS - 1 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _peoples(words: Iterable[str]) -> tuple[str, ...]:
    """The words of a nationality, a country as its people, and the British among them as that too."""
    said = [_PEOPLES_PLAIN.get(word, word) for word in words]
    return (*said, "british") if _BRITISH.intersection(said) else tuple(said)


#: `_PEOPLES`, its countries as `_words` leaves them ("netherland").
_PEOPLES_PLAIN: Final[Mapping[str, str]] = {_plain(country): people for country, people in _PEOPLES.items()}
