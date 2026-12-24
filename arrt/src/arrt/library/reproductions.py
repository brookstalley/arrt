"""Whether a file on Commons shows the work, or is a drawing, a plan or a model of it.

A work still in copyright has no free photograph, and somebody helpful draws one
instead: Johns's *Three Flags* is an `.svg` of three flags, and Newman's *Black Fire
I* a file named `Black-fire-i-mock-up.png`. Wikidata names either as the work's
picture. Neither is one, and a person offered it is offered a diagram.

Two things in the file's own name tell. **Its type**: a photograph or a scan is a
reproduction, and those are `_RASTER`; an `.svg` is drawn, and a `.pdf` or a `.webm`
is no picture. **A word** of `_NOT_THE_WORK` that begins or ends its name, unless the
work's own title has it too: a print called *Diagram for a Horse's Bit* and a painting
called *Map* are works, and their files are named after them. In the middle of a name
the word describes the work: two sheets of Leonardo's hold "a diagram of the spine".

Measured on 2026-12-24 over the paintings, drawings, prints, watercolours and works
of art Wikidata lists (`wikidata-findings.md` § A picture that is not the work): 78
are shown by a `.pdf`, mostly documents, and 12 by an `.svg`, eight of them signs,
emblems and maps and four a painting's photograph wrapped in one. Words tried and
left out, because the files that hold them are the work: *reconstruction*,
*outline*, *stamp*, *render*, *template*, *layout*, *floor plan*.
"""

import re
from typing import Final

from arrt.persistence.folding import search_fold

#: The endings of a photograph or a scan. Some old scans of paintings are GIFs: too
#: small to hang, and the work all the same.
_RASTER: Final[tuple[str, ...]] = (".jpg", ".jpeg", ".jpe", ".png", ".tif", ".tiff", ".webp", ".gif")

#: What a file is called that is not the work, as a name with its joints opened has it.
_NOT_THE_WORK: Final[tuple[str, ...]] = ("mock up", "mockup", "diagram", "schematic")

#: What joins the words of a file's name.
_JOINTS: Final[re.Pattern[str]] = re.compile(r"[\s_\-.,;:()\[\]]+")


def shows_the_work(name: str, title: str | None) -> bool:
    """Whether the Commons file called `name` is a reproduction of the work called `title`."""
    if not name.casefold().endswith(_RASTER):
        return False
    # Without its ending, so that what the name ends with is a word of it.
    said, called = _words(name.rsplit(".", 1)[0]), f" {_words(title or '')} "
    return not any(_begins_or_ends(said, word) and f" {word} " not in called for word in _NOT_THE_WORK)


def _words(text: str) -> str:
    return _JOINTS.sub(" ", search_fold(text)).strip()


def _begins_or_ends(name: str, word: str) -> bool:
    return name == word or name.startswith(f"{word} ") or name.endswith(f" {word}")


__all__ = ["shows_the_work"]
