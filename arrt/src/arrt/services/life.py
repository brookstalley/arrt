"""A work's life in the household: when it came, and when and where it has hung.

Composed across the seam as `works_filter.py` composes a listing: the Library
says when the work arrived, and Programming what its walls have shown of it.

**What is known begins when a Player first reported.** A work older than that
may have hung before anyone wrote it down, so the answer carries the day the
record begins (`counted_since`) wherever it does not reach back to the work's
arrival, and a surface can say "since March" rather than "never".
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from arrt.library.services.catalogue import CatalogueService
from arrt.programming.display import DisplayService


@dataclass(frozen=True, slots=True)
class WallTimes:
    """How often one wall has shown the work."""

    wall_id: str
    #: None for a wall removed since.
    name: str | None
    times: int


@dataclass(frozen=True, slots=True)
class WorkLife:
    """When the work came, and what the walls have shown of it since the record of them began."""

    added_at: datetime
    first_hung_at: datetime | None
    last_hung_at: datetime | None
    times_hung: int
    #: The most often first.
    walls: Sequence[WallTimes]
    #: When the record of showings begins, where that is after the work arrived;
    #: None where the record covers all of its life, or there is none at all.
    counted_since: datetime | None


class LifeService:
    """Say when a work came and where it has hung."""

    def __init__(self, catalogue: CatalogueService, display: DisplayService) -> None:
        self._catalogue = catalogue
        self._display = display

    def life_of(self, artwork_id: str) -> WorkLife:
        """The work's life so far; an unknown id is refused."""
        work = self._catalogue.get_artwork(artwork_id).artwork
        shown = self._display.hangings_of(artwork_id)
        added = work.accepted_at or work.created_at
        return WorkLife(
            added_at=added,
            first_hung_at=min((wall.first_at for wall in shown.walls), default=None),
            last_hung_at=max((wall.last_at for wall in shown.walls), default=None),
            times_hung=sum(wall.times for wall in shown.walls),
            walls=[WallTimes(wall_id=each.wall_id, name=shown.names.get(each.wall_id), times=each.times) for each in shown.walls],
            counted_since=shown.began_at if shown.began_at is not None and shown.began_at > added else None,
        )
