"""Whether a search result names a work by its artist: what the review card's *Not confirmed* is read from.

Phase 1's model says of each work whether a source names it, and says so of
nearly every one, right or wrong (`openrouter-api-findings.md` § What the
discovery run found). The pages it was given travel with its answer, so the
question is asked of them instead, at no cost.

**Text and name are cut into words one way, and a name is found as a run of
them.** The words are the product's own identity's (`title_key`, `artist_key`):
no accents, no case, no punctuation, and no leading article, date or alternate
title on the name. So whatever a page puts around a name, a dash, a slash, a
possessive, brackets, it is still found, and *Campbell's Soup Cans* is the same
four words in both.

**Three things are not a naming**, each a way a page can hold the words and not
the work:

- the title in one result and the artist in another;
- a title or a surname of one word written in lower case: *Bed* and *Canyon* are
  works, and words any page uses, and "oil on wood" names no Grant Wood;
- a surname the page gives to somebody else: "Sonia Delaunay, Rythme" is no
  source for a *Rythme* by Robert.

`library.naming` asks another question, of a few words somebody typed: whether
they are a title. Here a title is looked for inside a page.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from arrt.library.discovery.dedup import artist_key, surname, title_key
from arrt.library.discovery.openrouter import Citation

#: A word as `title_key` and `artist_key` leave one, except that an underscore
#: is Markdown's emphasis here and no part of a word.
_WORD: Final = re.compile(r"[^\W_]+")

#: What may stand between a given name and a surname: space, or an initial's stop and space.
_SPACE: Final = re.compile(r"\s+")
_INITIALS_STOP: Final = re.compile(r"\.\s*")

#: What stands between them in a catalogue's order: "Delaunay, Sonia".
_COMMA: Final = re.compile(r",\s*")


@dataclass(frozen=True, slots=True)
class _Word:
    key: str
    #: Written as a name is: not beginning in lower case. True of a script that has no case.
    as_a_name: bool
    #: What the page holds between the word before and this one.
    after: str


def _words(text: str) -> tuple[_Word, ...]:
    letters = "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))
    words = []
    end = 0
    for match in _WORD.finditer(letters):
        word = match.group()
        words.append(_Word(key=word.casefold(), as_a_name=not word[0].islower(), after=letters[end : match.start()]))
        end = match.end()
    return tuple(words)


def _keys(name: str) -> tuple[str, ...]:
    return tuple(word.key for word in _words(name))


def _runs(words: Sequence[_Word], name: Sequence[str]) -> list[int]:
    """Where `name` begins in `words`, each word of it in turn. None for a name of no words."""
    if not name:
        return []
    return [
        start
        for start in range(len(words) - len(name) + 1)
        if words[start].key == name[0] and all(words[start + at].key == key for at, key in enumerate(name))
    ]


@dataclass(frozen=True, slots=True)
class _Wanted:
    """A work's title and artist, as the words looked for."""

    title: tuple[str, ...]
    #: The title is one word, and the proposal wrote it as a name: a page must too.
    title_as_a_name: bool
    #: Empty for a work with no artist, which its title alone names.
    artist: tuple[str, ...]
    #: Empty where the credit is not one person's name (`dedup.surname`).
    surname: tuple[str, ...]

    @classmethod
    def of(cls, title: str, artist: str | None) -> _Wanted:
        key = _keys(title_key(title))
        return cls(
            title=key,
            title_as_a_name=len(key) == 1 and any(word.as_a_name for word in _words(title) if word.key == key[0]),
            artist=_keys(artist_key(artist or "")),
            surname=_keys(surname(artist or "") or ""),
        )

    def titled_at(self, words: Sequence[_Word]) -> list[int]:
        return [start for start in _runs(words, self.title) if words[start].as_a_name or not self.title_as_a_name]

    def credited_in(self, words: Sequence[_Word], titled_at: Sequence[int]) -> bool:
        """Whether the words name the artist: the whole name, or the surname given to nobody else."""
        if _runs(words, self.artist):
            return True
        return any(
            words[start].as_a_name and not self._is_anothers(words, start, titled_at) for start in _runs(words, self.surname)
        )

    def _is_anothers(self, words: Sequence[_Word], start: int, titled_at: Sequence[int]) -> bool:
        """Whether the page gives the surname beginning at `start` a given name that is not the artist's.

        Read on either side of it: "Sonia Delaunay", and "Delaunay, Sonia" where
        what follows the comma is not the title. A part of the artist's own name
        before it is stepped over, so "Elaine de Kooning" is not Willem.
        """
        first = start
        while first and _joined(words, first) and words[first - 1].key in self.artist:
            first -= 1
        if first and _joined(words, first) and words[first - 1].as_a_name and not self._may_be_theirs(words[first - 1].key):
            return True
        after = start + len(self.surname)
        return (
            after < len(words)
            and after not in titled_at
            and _COMMA.fullmatch(words[after].after) is not None
            and words[after].as_a_name
            and not words[after].key.isdigit()
            and not self._may_be_theirs(words[after].key)
        )

    def _may_be_theirs(self, given: str) -> bool:
        """Whether a given name is one of the artist's, or an initial and a name that begin alike."""
        return any(given == own or (given[0] == own[0] and 1 in (len(given), len(own))) for own in self.artist)


def _joined(words: Sequence[_Word], at: int) -> bool:
    """Whether the word at `at` and the one before it can be parts of one name, by what is between them."""
    between = words[at].after
    return _SPACE.fullmatch(between) is not None or (
        len(words[at - 1].key) == 1 and _INITIALS_STOP.fullmatch(between) is not None
    )


class SearchResults:
    """What a run's searches gave the model, read once and asked of each work it proposed."""

    def __init__(self, citations: Sequence[Citation]) -> None:
        #: A page's title is part of what the model was given of it, and is no part of the excerpt's sentence.
        self._results = tuple((_words(citation.title), _words(citation.content)) for citation in citations)

    def name(self, *, title: str, artist: str | None) -> bool | None:
        """Whether any one result names the work by its artist, or `None` where there was no result to ask.

        A work with no artist is named by its title alone. No result is not a
        no: nothing was looked in, which the card says as *Unchecked*.
        """
        if not self._results:
            return None
        wanted = _Wanted.of(title, artist)
        return any(self._names(result, wanted) for result in self._results)

    @staticmethod
    def _names(result: Sequence[Sequence[_Word]], wanted: _Wanted) -> bool:
        titled = [wanted.titled_at(words) for words in result]
        if not any(titled):
            return False
        return not wanted.artist or any(
            wanted.credited_in(words, titled_at) for words, titled_at in zip(result, titled, strict=True)
        )
