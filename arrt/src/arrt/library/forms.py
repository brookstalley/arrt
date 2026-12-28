"""Whether a work was made to hang: the one place that says so, for every list of works not held.

A person with a wall wants pictures. Commons may share a photograph of a public
sculpture and not one of a painting still in copyright, so the works of a modern
artist or movement that can be *seen* are mostly steel and stone. This says what
each work is, and puts the pictures first.

**Read from what the registry says a work is, then from what it says it is made
of.** `form_of` is given the kinds a work is an instance of, with everything
above them in the registry's own tree, and its materials:

- a **picture** is a painting (a fresco, a mural, an icon, a pastel and a hanging
  scroll are kinds of one), a drawing, a print, a photograph, a poster, a
  textile, stained glass, a mosaic or a collage;
- an **object** is a sculpture (a statue, a mobile and an installation are kinds of
  one) or anything built: a chapel, a fountain, a memorial;
- a work called only "work of art" is judged by its materials: metal, stone or
  clay is an object, and paint, ink or paper is a picture;
- anything else is **unsaid**. It is not put forward as a picture, and it is not
  sent to the back with the statues.

A work that is both is a picture: a mosaic and a stained-glass window are built,
and are looked at as pictures are.
"""

from collections.abc import Collection, Iterable, Sequence
from enum import Enum
from typing import Final, Protocol

from arrt.library.media import makings


class WorkForm(Enum):
    """What a work is, as the wall sees it.

    An `Enum` and not a `StrEnum`, as `TopicKind` is: it is Arrt's reading of the
    registry's classes, never words the registry wrote.
    """

    PICTURE = "picture"
    OBJECT = "object"
    UNSAID = "unsaid"


#: The kinds of work that are pictures, each with everything the registry puts
#: under it. Names and trees checked against Wikidata on 2026-12-24.
_PICTURES: Final[frozenset[str]] = frozenset(
    {
        "Q3305213",  # painting
        "Q93184",  # drawing
        "Q11060274",  # print
        "Q125191",  # photograph
        "Q429785",  # poster
        "Q22075301",  # textile artwork: tapestry, quilt, embroidery
        "Q1473346",  # stained glass
        "Q21061279",  # stained-glass window
        "Q133067",  # mosaic
        "Q22669857",  # collage
        "Q111609766",  # work on paper
        "Q15727816",  # painting series
        "Q19960510",  # series of prints
    }
)

#: And those that are not.
_OBJECTS: Final[frozenset[str]] = frozenset(
    {
        "Q860861",  # sculpture: statue, relief, mobile, installation, maquette
        "Q19479037",  # sculpture series
        "Q811979",  # built structure: chapel, fountain, memorial, monument
    }
)

#: Materials that stand in a room, read before the flat ones: painted steel is steel.
#: Wood is neither, since a panel is wood and so is a carving.
_SOLID: Final[frozenset[str]] = frozenset(
    {
        "Q34095",  # bronze
        "Q11427",  # steel
        "Q172587",  # stainless steel
        "Q677",  # iron
        "Q663",  # aluminium
        "Q753",  # copper
        "Q39782",  # brass
        "Q40861",  # marble
        "Q41177",  # granite
        "Q23757",  # limestone
        "Q22731",  # stone
        "Q22657",  # concrete
        "Q42302",  # clay
        "Q60424",  # terracotta
        "Q45621",  # ceramic
    }
)

#: Materials of a picture: what one is made with, and what it is on.
_FLAT: Final[frozenset[str]] = frozenset(
    {
        "Q296955",  # oil paint
        "Q207849",  # acrylic paint
        "Q3374389",  # watercolor paint
        "Q204330",  # gouache paint
        "Q175166",  # tempera
        "Q189085",  # pastel
        "Q127418",  # ink
        "Q1424515",  # charcoal
        "Q14674",  # pencil
        "Q16871959",  # graphite pencil
        "Q12321255",  # canvas
        "Q4259259",  # canvas, the fabric
        "Q11472",  # paper
        "Q389782",  # cardboard
        "Q18668582",  # cardboard, the material
    }
)

#: Every item that decides a form, so a registry is asked about these and no others.
TELLING: Final[frozenset[str]] = _PICTURES | _OBJECTS | _SOLID | _FLAT

#: The kinds a picture is most often said to be outright. A question that has to
#: be quick asks for these by name, where walking the tree above every work of a
#: movement is not. The rarer kinds are missed by it, and by nothing else.
PICTURE_CLASSES: Final[tuple[str, ...]] = (
    *sorted(_PICTURES),
    "Q18761202",  # watercolor painting
    "Q21281546",  # gouache painting
    "Q12043905",  # pastel artwork
    "Q55439",  # panel painting
    "Q2188827",  # hanging scroll
    "Q219423",  # mural
    "Q22669139",  # fresco
    "Q132137",  # icon
    "Q31884439",  # charcoal drawing
    "Q18219090",  # woodcut print
    "Q18218093",  # etching print
    "Q23657281",  # drypoint print
    "Q11835431",  # engraving
    "Q15123870",  # lithograph print
    "Q22569957",  # screen print
    "Q184296",  # tapestry
)


def form_of(said: Collection[str]) -> WorkForm:
    """What a work is, from the items a registry says it is an instance of (with those above them) or made of."""
    if not _PICTURES.isdisjoint(said):
        return WorkForm.PICTURE
    if not _OBJECTS.isdisjoint(said) or not _SOLID.isdisjoint(said):
        return WorkForm.OBJECT
    return WorkForm.UNSAID if _FLAT.isdisjoint(said) else WorkForm.PICTURE


#: The makings (`media.py`) of something that stands in a room.
_MODELLED: Final[frozenset[str]] = frozenset({"Bronze", "Marble", "Ceramic"})


def form_held(medium: str | None, kinds: Iterable[str]) -> WorkForm:
    """What a held work is, from its own label and then from the kinds the topic sweep recorded for it.

    The label first, because it is what the household reads and may have
    corrected. Nothing is asked of the registry for it.
    """
    made = makings(medium)
    if made:
        return WorkForm.OBJECT if _MODELLED.issuperset(made) else WorkForm.PICTURE
    return form_of(frozenset(kinds))


class HasForm(Protocol):
    @property
    def form(self) -> WorkForm: ...


def standing(form: WorkForm, wanted: WorkForm) -> int:
    """How far from the front a work of this form stands where `wanted` ones are: 0, 1 for one unsaid, or 2."""
    if form is wanted:
        return 0
    return 1 if form is WorkForm.UNSAID else 2


def made_to_hang_first[T: HasForm](works: Sequence[T], *, wanted: WorkForm = WorkForm.PICTURE) -> list[T]:
    """These works with the pictures first, or with the objects first where those are `wanted`; each kind in its own order."""
    return sorted(works, key=lambda work: standing(work.form, wanted))
