"""The whole of what is held, as its works compare with each other: read at once, in a fixed number of statements.

*Related*, *Today* and the finds all ask what works have in common, which is a
question about every work and not about a page of them. This reads the works in
circulation that hold a picture, each with what it shares by, and answers who
else carries a thing. It writes nothing and asks nothing outside the catalogue.

**Only works with a picture are here**: everything read from it is a door to a
picture, and a work still being fetched is not one yet.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final

from arrt.library.dates import StatedDate, stated_date
from arrt.library.dimensions import PictureSize, picture_size
from arrt.library.media import makings
from arrt.library.reasons import ReasonKind, worth_saying
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.folding import search_fold
from arrt.persistence.records import Artist, Artwork, ArtworkStatus, VocabularyKind
from arrt.services.errors import NotFound

#: The facets works are compared by. `era` is left out: it is a coarser reading
#: of the date, which is compared itself.
_FACETS: Final[Mapping[VocabularyKind, ReasonKind]] = {
    VocabularyKind.MOVEMENT: ReasonKind.MOVEMENT,
    VocabularyKind.SUBJECT: ReasonKind.SUBJECT,
    VocabularyKind.PALETTE: ReasonKind.PALETTE,
    VocabularyKind.MEDIUM: ReasonKind.MEDIUM,
}

#: How many of a palette's words a work is compared by: what the picture is
#: mostly made of. The words that say its character stand last (`palette.py`), so
#: this leaves them out of a many-coloured picture, whose character is its colours.
_MOST_PRESENT: Final[int] = 3

#: What a decade's works are said to be of: "1890s".
_DECADE: Final[str] = "{}s"


@dataclass(frozen=True, slots=True)
class HeldTraits:
    """One held work, as far as it can be like another."""

    id: str
    title: str
    artist_id: str | None
    artist: str | None
    date: StatedDate | None
    added_at: datetime
    size: PictureSize | None
    #: What it is, by kind: the names as this work's own record says them. Of
    #: its palette, the three most present, the most first.
    says: Mapping[ReasonKind, tuple[str, ...]]
    qid: str | None
    date_text: str | None


@dataclass(frozen=True, slots=True)
class Collection:
    """Every held work with a picture, and which of them carry each thing."""

    works: Mapping[str, HeldTraits]
    #: The ids carrying each thing, by kind and by its name folded, in `works`' order.
    #: Only what two works can be said to share (`reasons.worth_saying`): a genre or
    #: a word like *tree* is in a work's own `says`, and nothing is said to share it.
    carrying: Mapping[tuple[ReasonKind, str], Sequence[str]] = field(default_factory=dict)

    def carriers(self, kind: ReasonKind, value: str) -> Sequence[str]:
        """The held works that share `value` in `kind`, however each record writes it; none where sharing it says nothing."""
        return self.carrying.get((kind, search_fold(value)), ())


class CollectionService:
    """Read the collection, or one work, as its works compare."""

    def __init__(self, store: CatalogueStore) -> None:
        self._store = store
        #: The last reading, and the file's mark when it was made. One value, so
        #: a thread sees a whole one, whichever thread wrote it.
        self._kept: tuple[tuple[int, int], Collection] | None = None

    def read(self) -> Collection:
        """Every work in circulation that holds a picture, by title.

        Four statements, whatever is held, and none of them while nothing has
        been written since the last reading: someone going from picture to
        picture asks this at each one.
        """
        with self._store.reading():
            mark, kept = self._store.written_mark(), self._kept
            if kept is not None and kept[0] == mark:
                return kept[1]
            collection = self._read()
        if mark is not None:
            self._kept = (mark, collection)
        return collection

    def _read(self) -> Collection:
        with self._store.reading():
            works = self._store.list_artworks(WorkQuery(status=ArtworkStatus.ACCEPTED), limit=-1, offset=0).artworks
            pictured = self._store.original_sizes()
            artists = {artist.id: artist for artist in self._store.list_artists()}
            facets = self._store.facet_values_of([work.id for work in works], _FACETS.keys())
        held = {
            work.id: _traits(work, artists, facets.get(work.id, ()), pictured[work.id]) for work in works if work.id in pictured
        }
        return Collection(works=held, carrying=_carrying(held.values()))

    def traits_of(self, artwork_id: str) -> HeldTraits:
        """One work as it compares, held in circulation or not, pictured or not; an unknown id is refused."""
        with self._store.reading():
            work = self._store.get_artwork(artwork_id)
            if work is None:
                raise NotFound(f"No artwork with id {artwork_id!r} is in the Library.")
            artist = None if work.artist_id is None else self._store.get_artist(work.artist_id)
            facets = self._store.facet_values_of([artwork_id], _FACETS.keys())
            original = self._store.get_original(artwork_id)
        return _traits(
            work,
            {} if artist is None else {artist.id: artist},
            facets.get(artwork_id, ()),
            None if original is None else (original.width, original.height),
        )


def _traits(
    work: Artwork, artists: Mapping[str, Artist], facets: Sequence[tuple[VocabularyKind, str]], pixels: tuple[int, int] | None
) -> HeldTraits:
    artist = None if work.artist_id is None else artists.get(work.artist_id)
    date = stated_date(work.date_created)
    says: dict[ReasonKind, tuple[str, ...]] = {}
    for kind, value in facets:
        says[_FACETS[kind]] = (*says.get(_FACETS[kind], ()), value)
    if ReasonKind.PALETTE in says:
        says[ReasonKind.PALETTE] = says[ReasonKind.PALETTE][:_MOST_PRESENT]
    # The museum's sentence and the registry's word may name one making twice.
    named = {search_fold(value) for value in says.get(ReasonKind.MEDIUM, ())}
    makes = tuple(making for making in makings(work.medium) if search_fold(making) not in named)
    if makes:
        says[ReasonKind.MEDIUM] = (*makes, *says.get(ReasonKind.MEDIUM, ()))
    if date is not None and date.decade is not None:
        says[ReasonKind.DECADE] = (_DECADE.format(date.decade),)
    if artist is not None:
        says[ReasonKind.ARTIST] = (artist.name,)
    return HeldTraits(
        id=work.id,
        title=work.title,
        artist_id=work.artist_id,
        artist=None if artist is None else artist.name,
        date=date,
        added_at=work.accepted_at or work.created_at,
        size=picture_size(work.dimensions, pixels=pixels),
        says=says,
        qid=work.wikidata_qid,
        date_text=work.date_created,
    )


def _carrying(works: Iterable[HeldTraits]) -> Mapping[tuple[ReasonKind, str], Sequence[str]]:
    found: dict[tuple[ReasonKind, str], list[str]] = {}
    for work in works:
        for kind, values in work.says.items():
            for value in {search_fold(value): None for value in values if worth_saying(kind, value)}:
                found.setdefault((kind, value), []).append(work.id)
    return found
