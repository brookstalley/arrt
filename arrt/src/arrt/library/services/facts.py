"""What a source's record may write onto a work or its artist: the empty facts, and only those.

Three sources are asked, in one order (`fact_sweep.py`): the record of the museum
the picture came from, then Wikidata, then, for the description alone, Wikipedia.
Each answers a `RecordFacts`, and each is laid over the catalogue here, so the
rules are the same whoever answered:

- **a fact already there stays**, whoever wrote it: a person who typed a date
  knows something the record does not, and the first source asked outranks the
  next;
- **a fact someone took out stays out** (`FactLookup.had`);
- **a description needs its credit**, or it is nobody's words under nobody's
  licence, and is not used;
- **an artist's facts are taken together or not at all where they disagree** with
  what is held: a record giving another year of birth is about someone else, or
  is at odds with a source already believed, and says nothing safe about the rest.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Final

from arrt.library.registry import RegistryWorkFacts
from arrt.persistence.records import Artist, Artwork, FactLookup, RecordFacts
from arrt.services.fields import description_markup

#: The facts of a work that are filled, as `Artwork` names them.
WORK_FACTS: Final[tuple[str, ...]] = ("date_created", "medium", "dimensions", "description")

#: The facts of an artist that are filled, as `Artist` names them.
ARTIST_FACTS: Final[tuple[str, ...]] = ("nationality", "born", "died")


def held_facts(subject: Artwork | Artist) -> frozenset[str]:
    """The facts this work or artist has a value for."""
    names = WORK_FACTS if isinstance(subject, Artwork) else ARTIST_FACTS
    return frozenset(name for name in names if getattr(subject, name) not in (None, ""))


def open_facts(subject: Artwork | Artist, lookup: FactLookup | None) -> frozenset[str]:
    """The facts a source may still fill: empty, and not known to have been emptied by someone."""
    names = WORK_FACTS if isinstance(subject, Artwork) else ARTIST_FACTS
    return frozenset(names) - held_facts(subject) - (frozenset() if lookup is None else lookup.had)


def work_with(artwork: Artwork, facts: RecordFacts, *, fillable: frozenset[str]) -> Artwork:
    """`artwork` with each of the `fillable` facts this record gives."""

    def filled(name: str, held: str | None, said: str | None) -> str | None:
        return said if said and name in fillable else held

    described = replace(
        artwork,
        date_created=filled("date_created", artwork.date_created, facts.date),
        medium=filled("medium", artwork.medium, facts.medium),
        dimensions=filled("dimensions", artwork.dimensions, facts.dimensions),
    )
    description = description_markup(facts.description)
    if facts.credit is None or not description or "description" not in fillable:
        return described
    return replace(described, description=description, description_credit=facts.credit)


def artist_with(artist: Artist, facts: RecordFacts, *, fillable: frozenset[str]) -> Artist:
    """`artist` with each of the `fillable` facts this record gives, or unchanged when the record is about another life."""
    years = ((artist.born, facts.born), (artist.died, facts.died))
    at_odds = any(None not in (held, said) and held != said for held, said in years)
    backwards = facts.born is not None and facts.died is not None and facts.died <= facts.born
    if at_odds or backwards:
        return artist
    return replace(
        artist,
        nationality=facts.nationality if facts.nationality and "nationality" in fillable else artist.nationality,
        born=facts.born if facts.born is not None and "born" in fillable else artist.born,
        died=facts.died if facts.died is not None and "died" in fillable else artist.died,
    )


def from_registry(said: RegistryWorkFacts) -> RecordFacts:
    """What a registry knows of a work, worded as a label prints it."""
    return RecordFacts(date=_made(said), medium=_made_of(said), dimensions=_sized(said))


def _made(said: RegistryWorkFacts) -> str | None:
    if said.year is None:
        return None
    years = str(said.year) if said.year_to is None else f"{said.year}–{said.year_to}"
    return f"c. {years}" if said.circa else years


def _made_of(said: RegistryWorkFacts) -> str | None:
    """ "Oil paint on canvas"; several materials in name order, since the registry gives them in none."""
    if not said.materials:
        return None
    words = _listed(said.materials)
    if said.supports:
        words = f"{words} on {_listed(said.supports)}"
    return words[:1].upper() + words[1:]


def _sized(said: RegistryWorkFacts) -> str | None:
    if said.height_cm is None or said.width_cm is None:
        return None
    return f"{said.height_cm:g} × {said.width_cm:g} cm"


def _listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
