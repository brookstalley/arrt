"""One entry for one work, where a registry keeps several items for it.

A bronze cast three times, a print in four museums and a painting its maker
repeated each have an item apiece, all by one name, and an answer that lists them
all looks as if it had lost its place. So the same title by the same artist is
one entry.

**Unless the title names nothing.** Three pictures called *Untitled* are three
pictures, and so are three self-portraits: the words say what kind of picture it
is and not which. `names_nothing` is that test, by the title's words alone, since
nothing else about two works is known well enough to rest on: a cast is dated
apart from its original, and two untitled canvases are dated the same. A number
or anything beyond the words of a kind makes it a name again: *Composition VIII*,
*Untitled (Black on Grey)*, *Self-Portrait with Monkeys*.

What that costs is said plainly: an artist who gave two different pictures one
real name (Monet's *Water Lilies*) has one of them in an answer, and the rest on
their own page. Two items by one title showing one photograph are one entry even
where the title names nothing or nobody says who made them. By two titles they are
two works on one photograph, as the panels of an altarpiece are.
"""

import functools
import re
import unicodedata
from collections.abc import Callable, Iterable
from typing import Final

from arrt.library.discovery.dedup import artist_key, title_key


def _words(title: str) -> list[str]:
    """The words of a title, without case, accents or punctuation."""
    decomposed = unicodedata.normalize("NFKD", title.casefold())
    return re.findall(r"\w+", "".join(mark for mark in decomposed if not unicodedata.combining(mark)))


#: Words that say what kind of picture a work is, or that it has no name, and the
#: small words between them, in the languages museums title in. A title of these
#: alone names no work.
_KINDS: Final[frozenset[str]] = frozenset(
    _words(
        # No name at all.
        "untitled no title sans titre ohne titel sin titulo senza titolo sem zonder titel uten tittel utan bez nazwy nazvu "
        "nimeton без названия 無題 "
        # The kind of picture.
        "composition composicion composizione komposition compositie kompozycja композиция "
        "abstraction abstract abstraccion astrazione abstraktion abstrakte abstraktes bild "
        "study studies sketch etude estudio studio studie studien skizze "
        "drawing drawings dessin dibujo disegno zeichnung tekening painting peinture pintura malerei gemalde schilderij "
        "print prints engraving etching lithograph woodcut photograph watercolor watercolour aquarelle collage "
        "self portrait portraits autoportrait autorretrato autoritratto selbstbildnis selbstportrat zelfportret автопортрет "
        "retrato ritratto bildnis portret портрет "
        "still life nature morte bodegon naturaleza muerta natura morta stillleben stilleben stilleven натюрморт "
        "landscape landscapes paysage paisaje paesaggio landschaft landschap пейзаж seascape marine cityscape interior interieur "
        "nude nudes nu desnudo nudo akt naakt figure figures figura figur head heads tete cabeza testa kopf bust "
        "man men woman women girl boy child lady gentleman couple homme femme fille garcon hombre mujer uomo donna "
        "mann frau vrouw young old jeune junger junge "
        # What joins them.
        "a an the of with and in la le les un une de du des d l el los las una del di der die das ein eine "
        "einer eines mit van een"
    )
)

#: A year alone, which dates a work and does not name it.
_YEAR: Final[re.Pattern[str]] = re.compile(r"1\d{3}|20\d{2}")


def names_nothing(title: str) -> bool:
    """Whether a title says only what kind of picture the work is, or that it has no title."""
    return all(word in _KINDS or _YEAR.fullmatch(word) for word in _words(title))


@functools.lru_cache(maxsize=32_768)
def work_name(title: str, maker: str | None) -> str | None:
    """What two entries for one work share, or None where the title and maker do not say which work it is."""
    made_by = artist_key(maker) if maker else ""
    if not made_by or names_nothing(title):
        return None
    named = title_key(title)
    # The key leaves out what a catalogue puts in brackets after a name, which is
    # the whole of the name in "Landschaft (Murnau)".
    return f"{made_by}|{' '.join(_words(title)) if names_nothing(named) else named}"


def one_entry_each[T](
    works: Iterable[T], *, title: Callable[[T], str], maker: Callable[[T], str | None], image: Callable[[T], str | None]
) -> list[list[T]]:
    """These works gathered into one list for each work, in the order its first entry stood.

    `image` is the picture an entry is shown by, None where it has none.
    """
    entries: list[list[T]] = []
    seen: dict[tuple[str, str], list[T]] = {}
    for work in works:
        called, shown_by = title(work), image(work)
        named = work_name(called, maker(work))
        marks = [("work", named)] if named else []
        if shown_by:
            marks.append((shown_by, " ".join(_words(called))))
        entry = next((seen[mark] for mark in marks if mark in seen), None)
        if entry is None:
            entry = []
            entries.append(entry)
        entry.append(work)
        for mark in marks:
            seen.setdefault(mark, entry)
    return entries
