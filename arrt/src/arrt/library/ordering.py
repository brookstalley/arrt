"""The orders a works listing can be asked for, and the three the storage cannot answer.

The store orders by what it stores: a title, an artist's name, when a work was
added. A work's year and its size are read out of free text (`dates.py`,
`dimensions.py`), and when a work was last on a wall is Programming's, handed in
as a mapping of opaque ids, so those three are ordered here, over the works a
filter selects, already in title order.

**A work with nothing to order by goes last**, never first and never left out: an
undated work is not older than the oldest, and a listing's total counts it.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from enum import StrEnum
from typing import Final

from arrt.library.dates import stated_date
from arrt.library.dimensions import picture_size
from arrt.persistence.records import Artwork, WorkOrder


class WorkSort(StrEnum):
    """The toolbar's Sort, and `art_catalogue`'s: every order a listing can come back in."""

    TITLE = "title"
    ARTIST = "artist"
    NEWEST = "newest"
    #: By the first year the date states, earliest first.
    YEAR = "year"
    #: Never on a wall first, then longest since it was on one.
    UNSEEN = "unseen"
    #: By the work's own height times its width, largest first.
    SIZE = "size"


#: The orders the store answers with a statement; the rest are `in_order`'s.
STORED: Final[Mapping[WorkSort, WorkOrder]] = {
    WorkSort.TITLE: WorkOrder.TITLE,
    WorkSort.ARTIST: WorkOrder.ARTIST,
    WorkSort.NEWEST: WorkOrder.NEWEST,
}


def in_order(works: Sequence[Artwork], sort: WorkSort, last_shown: Mapping[str, datetime]) -> list[Artwork]:
    """`works`, which come by title, in `sort`'s order; works that tie keep the order they came in."""
    if sort is WorkSort.YEAR:
        return _by(works, {work.id: date.first for work in works if (date := stated_date(work.date_created)) is not None})
    if sort is WorkSort.SIZE:
        areas = {work.id: size.area for work in works if (size := picture_size(work.dimensions)) is not None}
        return _by(works, {work_id: -area for work_id, area in areas.items() if area is not None})
    if sort is WorkSort.UNSEEN:
        return sorted(
            works, key=lambda work: (work.id in last_shown, last_shown[work.id].timestamp() if work.id in last_shown else 0)
        )
    raise ValueError(f"{sort} is the store's order, not one of these.")


def _by(works: Sequence[Artwork], place: Mapping[str, float]) -> list[Artwork]:
    return sorted(works, key=lambda work: (work.id not in place, place.get(work.id, 0)))
