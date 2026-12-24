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

**A photograph of something else** is the harder case, and `may_be_something_else`
says where one is likely. A work still in copyright may have on Commons a photograph
of a copy of it, or of its artist, and somebody names that: *Guernica* is a tiled
copy in a street of the town, *Marilyn Diptyque* the actress, *Whaam!* the artist
standing in front of it. No name tells those, and Commons' own categories do. **It is
a doubt and not a verdict**, so such a picture is shown with a plain sentence beside it,
is not offered on Today or Discover, and is no reason to accept a copy by itself.

The rules, and what each found and would have lost, are in `wikidata-findings.md`
§ A picture that is not the work. The picture's shape against the work's recorded size
was measured for the same use and left out: it was wrong more often than right.
"""

import re
from collections.abc import Collection, Iterable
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


#: The items of the kinds of work that are honestly what a category below names.
MURAL: Final[str] = "Q219423"  # and wall painting and fresco painting, which are kinds of one
STREET_ART: Final[str] = "Q17516"  # and graffiti
TILE: Final[str] = "Q468402"
PHOTOGRAPH: Final[str] = "Q125191"
POSTAGE_STAMP: Final[str] = "Q37930"

#: What a category of a file's says the file is a photograph of, each with the kinds
#: of work it is nothing strange of.
_SOMETHING_ELSE: Final[tuple[tuple[re.Pattern[str], frozenset[str]], ...]] = (
    (re.compile(r"\b(murals?|graffiti|street art)\b"), frozenset({MURAL, STREET_ART, TILE})),
    (
        re.compile(r"\bportrait photographs\b|\bphotographs of (\w+ ){0,2}(men|women|people)\b|\bpublicity photos?\b"),
        frozenset({PHOTOGRAPH}),
    ),
    (re.compile(r"\bstamps?\b"), frozenset({POSTAGE_STAMP})),
    # A corner of it: the words of *Drowning Girl* without the girl.
    (re.compile(r"\bdetails of paintings\b"), frozenset()),
    (re.compile(r"\bvisitors\b|\bqrpedia\b|\bat the white house\b"), frozenset()),
)

#: Where a painter's own murals are kept, whatever Wikidata calls each of them.
_THEIR_OWN: Final[re.Pattern[str]] = re.compile(r"\bmurals by\b")

#: The kinds a work must be known to be, or not to be, for `may_be_something_else`.
TELLING_KINDS: Final[frozenset[str]] = frozenset().union(*(kinds for _, kinds in _SOMETHING_ELSE))

#: The first year a work may have been made in and still want another picture: what is
#: older is out of copyright, and its own photograph is there to be named. No rule here
#: found anything among the older works measured.
MAY_HAVE_NO_PICTURE_FROM: Final[int] = 1900


def may_be_something_else(categories: Iterable[str], *, title: str | None, kinds: Collection[str]) -> bool:
    """Whether a file in these categories may not be a picture of the work itself.

    `title` is the work's, and `kinds` the items it is an instance of, with those above
    them: a mural photographed on its wall is a picture of the mural.
    """
    said = [_words(category) for category in categories]
    kinds = {*kinds, MURAL} if any(_THEIR_OWN.search(category) for category in said) else kinds
    called = _words(title or "")
    return any(
        sign.search(category) and not honest.intersection(kinds) and not sign.search(called)
        for sign, honest in _SOMETHING_ELSE
        for category in said
    )


__all__ = [
    "MAY_HAVE_NO_PICTURE_FROM",
    "TELLING_KINDS",
    "may_be_something_else",
    "shows_the_work",
]
