"""Whether the words somebody typed name a work, and which of the works found they most likely mean.

Somebody who half remembers a picture types what they remember of its name. A
search index answers with everything that holds the words, and a parody holds
them as surely as the picture it is of: *Creation of Adam* found *Sistine Chapel
of Football*. So a work the words **name** comes before every work that only holds
them, and among each the best known does.

**The words name a work when they are its title**, leaving off an article at the
front, or its title and its maker's name: "creation of adam", "the last supper by
leonardo". Case, accents and punctuation say nothing.

**The start of a famous title means it**, where nobody has written of a work called
just that: *The Great Wave* is what people call *The Great Wave off Kanagawa*, though
somebody else painted a *Great Wave*. One such work, the best known.

**A person's name is their pictures.** Where the words are the name of somebody who
made one of the works found, a work *called* that is no better an answer than
any: *Vermeer* is asked for by people who mean his.
"""

import re
from collections.abc import Callable, Iterable
from typing import Final

from arrt.persistence.folding import search_fold

_WORDS: Final[re.Pattern[str]] = re.compile(r"[^\W_]+")

#: What a title may begin with and a memory of it leave off.
_ARTICLES: Final[frozenset[str]] = frozenset({"the", "a", "an"})

#: What joins a title to its maker: "The Kiss by Klimt", "Klimt's Kiss" with its apostrophe opened.
_JOINING: Final[frozenset[str]] = frozenset({"by", "of", "from", "s"})

#: How many Wikipedias have an article on a work whose title the words only begin, for it to be the one meant.
FAMOUS: Final[int] = 10


def names_the_work(asked: str, *, title: str, maker: str | None) -> bool:
    """Whether `asked` is this work's title, or its title and some of its maker's name."""
    words, called = _named(asked), _named(title)
    if not called or len(words) < len(called):
        return False
    if words == called:
        return True
    by = set(_words(maker or ""))
    # The title first and then the maker, or the other way about: "adam michelangelo", "michelangelo's adam".
    beside = [words[len(called) :]] if words[: len(called)] == called else []
    if words[-len(called) :] == called:
        beside.append(words[: -len(called)])
    return any(_is_of(said, by) for said in beside)


def names_somebody(asked: str, makers: Iterable[str | None]) -> bool:
    """Whether `asked` is the name, or part of the name, of one of these makers."""
    words = set(_words(asked))
    return bool(words) and any(words <= set(_words(maker or "")) for maker in makers)


def best_known_first[T](
    asked: str,
    works: Iterable[T],
    *,
    title: Callable[[T], str],
    maker: Callable[[T], str | None],
    known: Callable[[T], int],
) -> list[tuple[T, bool]]:
    """These works, each with whether `asked` names it: those it names first, and each half by how many know them.

    Works known alike stay in the order they came in.
    """
    found = list(works)
    somebody = names_somebody(asked, map(maker, found))
    judged = [(work, not somebody and names_the_work(asked, title=title(work), maker=maker(work))) for work in found]
    if not somebody and not any(named and known(work) for work, named in judged):
        words = _named(asked)
        begun = [at for at, work in enumerate(found) if known(work) >= FAMOUS and _named(title(work))[: len(words)] == words]
        if words and begun:
            meant = max(begun, key=lambda at: known(found[at]))
            judged[meant] = (found[meant], True)
    return sorted(judged, key=lambda each: (not each[1], -known(each[0])))


def _is_of(said: list[str], maker: set[str]) -> bool:
    names = [word for word in said if word not in _JOINING]
    return bool(names) and set(names) <= maker


def _named(text: str) -> list[str]:
    """The words of a name, without the article it may begin with."""
    words = _words(text)
    return words[1:] if words and words[0] in _ARTICLES else words


def _words(text: str) -> list[str]:
    return _WORDS.findall(search_fold(text))
