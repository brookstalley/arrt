"""Whether a search result names a work by its artist: what the review card's *Not confirmed* is read from.

Phase 1's model says of each work whether a source names it, and says so of
nearly every one, right or wrong (`openrouter-api-findings.md` § What the
discovery run found). The pages it was given travel with its answer, so the
question is asked of them instead, at no cost.

**A result names a work when it writes the work's title and names its artist**,
in its page title or its excerpt.

**Which mistake to prefer.** A wrong yes leaves the card without a mark, and
phase 2 still compares the artist with each holder's record. A wrong no prints
*No source the Get found names this work by this artist. It may not exist*
beside a work a source does name. So a page is refused only on what it can be
read to say, and never on a guess at what a word is.

*The title* is the product's own (`title_key`): no accents, case, punctuation,
leading article, date or alternate title, found as a run of whole words. One of
one word (*Bed*, *Canyon*) is written as a name, with a capital, since a page
uses the word for other things. One that names nothing in particular
(*Untitled*) has the year proposed, where one was, somewhere in the result,
which is all that tells it from the artist's others.

*The artist* is named by the whole name, or by the surname with a capital:

- beside their own given name or initial, whatever stands between ("Frederic
  Edwin Church", "JMW Turner");
- or alone ("Lichtenstein's Whaam!"), unless the first the result writes of that
  surname is beside another given name. A page gives a person's name in full
  before it calls them by the surname, so "Sonia Delaunay ... Delaunay" is her.

An artist of one name is named by it, with a capital, and several makers by each
being named. A credit that is no one person's, a firm's or "Jan Brueghel the
Elder", is found whole. A name inside the title is what the work is called.

**What no page can tell, and is read as a yes**: "Delaunay, Sonia." is written
exactly as "Monet, Poppies." is, and "Raphael Soyer" as "Raphael Sanzio" is, so
neither is taken for somebody else. **What is read as a no**: a capitalised word
before the first surname that is no name and is not in `_NOT_A_GIVEN_NAME`.

**A title that is a number is never looked for**, since a page writes 1953 for a
date, nor one that names nothing in particular by nobody: there is no answer.

`library.naming` asks another question, of a few words somebody typed: whether
they are a title. Here a title is looked for inside a page.
"""

import html
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, auto
from typing import Final

from arrt.library.discovery.dedup import (
    artist_key,
    credited_names,
    is_a_number,
    names_nothing_in_particular,
    parted_name,
    title_key,
)
from arrt.library.discovery.openrouter import Citation

#: A word as `title_key` and `artist_key` leave one, an underscore being no part of it.
_WORD: Final = re.compile(r"[^\W_]+")

#: Markdown's emphasis and a file name's underscores: all that parts two words
#: where one stands between them, and nothing anywhere else.
_MARKS_BETWEEN: Final = re.compile(r"(?<=[^\W_])[*_`]+(?=[^\W_])")
_MARKS: Final = re.compile(r"[*_`]+")

#: What may stand between two words of one name, on one line, and after an initial.
_WITHIN_A_NAME: Final = re.compile(r"[^\S\n]+|-")
_AFTER_AN_INITIAL: Final = re.compile(r"\.[^\S\n]*")

_YEAR: Final = re.compile(r"1[0-9]{3}|20[0-9]{2}")

#: Words of a surname, or before one, that are no given name.
_PARTICLES: Final = frozenset(
    {"de", "del", "della", "den", "der", "des", "di", "da", "dos", "du", "la", "le", "ten", "ter", "van", "von", "zu"}
)

#: Capitalised words that stand before a surname and are nobody's given name:
#: what a sentence begins with, what an artist is called, where a work hangs, and
#: a nationality. A word here that is also a name ("Art") is read as no name,
#: which is the mistake to prefer. "April", "June", "August", "May" and "Will" are
#: left out: they are given names as often.
_NOT_A_GIVEN_NAME: Final = frozenset(
    {"a", "about", "above", "across", "after", "again", "against", "all", "along", "already", "also", "although"}
    | {"always", "among", "amongst", "an", "and", "another", "any", "are", "around", "as", "at", "be", "because"}
    | {"been", "before", "behind", "below", "beside", "besides", "between", "beyond", "both", "but", "by", "can"}
    | {"could", "despite", "did", "do", "does", "during", "each", "early", "either", "even", "eventually", "ever"}
    | {"every", "few", "finally", "first", "following", "for", "from", "had", "has", "have", "he", "hence", "her"}
    | {"here", "hers", "his", "how", "however", "i", "if", "in", "indeed", "inside", "instead", "into", "is", "it"}
    | {"its", "just", "last", "late", "later", "like", "many", "maybe", "meanwhile", "moreover", "most", "much"}
    | {"my", "near", "neither", "never", "new", "next", "no", "nor", "not", "now", "of", "off", "often", "on", "once"}
    | {"one", "only", "onto", "or", "other", "our", "over", "perhaps", "possibly", "probably", "rather", "same"}
    | {"second", "see", "she", "should", "since", "so", "some", "sometimes", "soon", "still", "such", "than", "that"}
    | {"the", "their", "then", "there", "therefore", "these", "they", "this", "those", "though", "three", "through"}
    | {"throughout", "thus", "to", "today", "together", "toward", "towards", "two", "under", "unlike", "until", "upon"}
    | {"very", "was", "we", "were", "what", "when", "whenever", "where", "whereas", "whether", "which", "while"}
    | {"who", "whose", "why", "with", "within", "without", "would", "yet", "you", "young", "your"}
    | {"buy", "explore", "shop", "view"}
    | {"art", "artist", "artists", "artwork", "artworks", "drawing", "drawings", "exhibition", "master", "modernist"}
    | {"painter", "painting", "paintings", "photograph", "photographer", "photographs", "print", "printmaker", "prints"}
    | {"sculptor", "sculpture", "work", "works", "dame", "sir", "mr", "mrs", "ms", "dr"}
    | {"collection", "estate", "fondation", "fondazione", "foundation", "galerie", "galleria", "gallery", "house"}
    | {"institute", "musee", "museo", "museu", "museum", "studio"}
    | {"american", "austrian", "belgian", "british", "canadian", "chinese", "danish", "dutch", "english", "flemish"}
    | {"french", "german", "irish", "italian", "japanese", "mexican", "norwegian", "polish", "russian", "scottish"}
    | {"spanish", "swedish", "swiss"}
)

#: How a word for what an artist belonged to ends: "the French Impressionist Monet".
_OF_A_MOVEMENT: Final = ("ist", "ists")


@dataclass(frozen=True, slots=True)
class _Word:
    key: str
    written: str
    #: What the page holds between the word before and this one.
    after: str

    @property
    def as_a_name(self) -> bool:
        """Not beginning in lower case, as a script with no case never does."""
        return not self.written[0].islower()

    @property
    def may_be_given(self) -> bool:
        """Whether this may be somebody's given name, by how it is written and what it is."""
        return self.written[0].isupper() and self.key not in _NOT_A_GIVEN_NAME and not self.key.endswith(_OF_A_MOVEMENT)


def _words(text: str) -> tuple[_Word, ...]:
    plain = unicodedata.normalize("NFKD", html.unescape(text)).replace("&", " and ")
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    plain = _MARKS.sub("", _MARKS_BETWEEN.sub(" ", plain))
    words = []
    end = 0
    for match in _WORD.finditer(plain):
        words.append(_Word(key=match.group().casefold(), written=match.group(), after=plain[end : match.start()]))
        end = match.end()
    return tuple(words)


def _keys(name: str) -> tuple[str, ...]:
    return tuple(word.key for word in _words(name))


def _runs(words: Sequence[_Word], name: Sequence[str]) -> list[range]:
    """Where `words` holds `name`, each word of it in turn. None for a name of no words."""
    if not name:
        return []
    return [
        range(start, start + len(name))
        for start in range(len(words) - len(name) + 1)
        if all(words[start + at].key == key for at, key in enumerate(name))
    ]


def _joined(words: Sequence[_Word], at: int) -> bool:
    """Whether the word at `at` and the one before it can be parts of one name, by what is between them."""
    return at > 0 and (_WITHIN_A_NAME.fullmatch(words[at].after) is not None or _is_an_initial(words, at - 1))


def _is_an_initial(words: Sequence[_Word], at: int) -> bool:
    """Whether the word at `at` is a capital and a stop before another word, as a list's "1." and "Christie's." are not."""
    initial = len(words[at].key) == 1 and words[at].written.isupper()
    return initial and _AFTER_AN_INITIAL.fullmatch(words[at + 1].after) is not None


class _Whose(Enum):
    THEIRS = auto()
    NOT_SAID = auto()
    ANOTHERS = auto()


class _Maker:
    """One maker of a work, as a page may name them."""

    def __init__(self, name: str) -> None:
        self._whole = _keys(artist_key(name.replace("&", " and ")))
        given, surname = parted_name(name) or ("", "")
        self._surname = _keys(surname)
        names = _words(given)
        self._given = {word.key for word in names}
        for word in names:
            # Capitals run together in a name that is not all capitals are initials: "JMW Turner".
            if word.written.isupper() and not name.isupper():
                self._given.update(word.key)
        if len(names) > 1:
            self._given.add("".join(word.key[0] for word in names))

    def is_named(self, result: Sequence[Sequence[_Word]], titled: Sequence[frozenset[int]]) -> bool:
        whose: list[_Whose] = []
        for words, taken in zip(result, titled, strict=True):
            whole = [run for run in _runs(words, self._whole) if taken.isdisjoint(run)]
            if any(len(run) > 1 or words[run.start].as_a_name for run in whole):
                return True
            surnames = [run.start for run in _runs(words, self._surname) if taken.isdisjoint(run)]
            whose += [self._whose(words, at, taken) for at in surnames if words[at].as_a_name]
        return _Whose.THEIRS in whose or whose[:1] == [_Whose.NOT_SAID]

    def _whose(self, words: Sequence[_Word], at: int, taken: frozenset[int]) -> _Whose:
        """Whose the surname at `at` is, by the given names and initials before it."""
        whose = _Whose.NOT_SAID
        while _joined(words, at) and at - 1 not in taken:
            at -= 1
            if words[at].key in _PARTICLES:
                continue
            if not (words[at].may_be_given or _is_an_initial(words, at)):
                break
            if self._is_theirs(words[at].key):
                return _Whose.THEIRS
            whose = _Whose.ANOTHERS
        return whose

    def _is_theirs(self, name: str) -> bool:
        """Whether a given name on a page is one of theirs, or an initial of one, or one of an initial."""
        return any(name == own or (1 in (len(name), len(own)) and name[0] == own[0]) for own in self._given)


class _Title:
    """A work's title, as a page may write it."""

    def __init__(self, title: str) -> None:
        plain = title.replace("&", " and ")
        written = _words(plain)
        self._key = _keys(title_key(plain))
        #: One word, which the proposal wrote as a name: a page must too.
        self._as_a_name = len(self._key) == 1 and any(word.as_a_name for word in written if word.key == self._key[0])
        #: The years proposed of a title naming nothing in particular, one of which the result must hold.
        self._years = (
            frozenset(word.key for word in written if _YEAR.fullmatch(word.key))
            if names_nothing_in_particular(plain)
            else frozenset()
        )

    def runs(self, words: Sequence[_Word]) -> list[range]:
        return [run for run in _runs(words, self._key) if words[run.start].as_a_name or not self._as_a_name]

    def is_dated(self, result: Sequence[Sequence[_Word]]) -> bool:
        return not self._years or any(word.key in self._years for words in result for word in words)


class SearchResults:
    """What a run's searches gave the model, read once and asked of each work it proposed."""

    def __init__(self, citations: Sequence[Citation]) -> None:
        #: Each result's page title and excerpt, apart: the end of one and the start of the other are no name.
        #: A result with no words in either is not one to look in.
        results = ((_words(citation.title), _words(citation.content)) for citation in citations)
        self._results = tuple(result for result in results if any(result))

    def name(self, *, title: str, artist: str | None) -> bool | None:
        """Whether any one result names the work by its artist, or `None` where that cannot be asked.

        A work with no artist is named by its title alone. No result is not a
        no: nothing was looked in, which the card says as *Unchecked*. Nor is a
        title no page can be read for (the module's last case).
        """
        makers = [_Maker(name) for name in credited_names(artist or "") or (artist or "",) if artist_key(name)]
        if not self._results or is_a_number(title) or (not makers and names_nothing_in_particular(title)):
            return None
        wanted = _Title(title)
        return any(_names(result, wanted, makers) for result in self._results)


def _names(result: Sequence[Sequence[_Word]], title: _Title, makers: Sequence[_Maker]) -> bool:
    runs = [title.runs(words) for words in result]
    if not any(runs) or not title.is_dated(result):
        return False
    titled = [frozenset().union(*found) for found in runs]
    return all(maker.is_named(result, titled) for maker in makers)
