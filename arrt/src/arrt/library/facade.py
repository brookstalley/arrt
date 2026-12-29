"""The Library as Programming sees it: the one module Programming may import.

**Written as if the Library were already on another host** (`architecture.md`
§ Direction, the Library/Programming seam, rule 2). A call takes ids and returns
plain frozen data: never a store record, never a handle that reads more later.
It is coarse, answering a whole theme in one call rather than one work per
call, and asking twice returns the same answer while nothing has changed. If
Programming ever runs as its own process, this class becomes a client for an
HTTP endpoint with the same shape, and nothing that calls it changes.

`tests/preferences/test_seam_imports.py` holds the import half of the rule:
Programming reaches nothing in the Library but this module, and the Library
reaches nothing in Programming.
"""

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

from arrt.library.dimensions import Units
from arrt.library.events import WorkChange, WorkChanged, WorkChangedHandler
from arrt.library.movements import is_a_reason
from arrt.library.readiness import (
    Media,
    PlayableWork,
    Unplayable,
    UnplayableReason,
    WorkInputs,
    assess,
    label_of,
    master_rendition_of,
    not_in_catalogue,
    playable_from,
)
from arrt.library.services.catalogue import CatalogueService, HeldWork
from arrt.library.services.discovery import DiscoveryService
from arrt.persistence.records import EventKind
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: One work's answer: it can go on a wall, or it cannot and here is why.
type Playability = PlayableWork | Unplayable

#: The acts Programming performs that the Library's history records. Programming
#: may record these and no others: a Get or a verdict is the Library's own act,
#: written where it happens.
PROGRAMMING_ACTS: Final[frozenset[EventKind]] = frozenset(
    {
        EventKind.HUNG,
        EventKind.LEFT_THEME,
        EventKind.EXCLUDED,
        EventKind.ALLOWED,
        EventKind.SCENE_APPLIED,
        EventKind.SCENE_ENDED,
    }
)


@dataclass(frozen=True, slots=True)
class ProgrammingAct:
    """One act on the walls, for the history: plain ids and plain words, as a request body would carry.

    The wall and the theme are Programming's, and the Library keeps their ids
    without knowing what they name, which is why `detail` carries the words the
    history is read by (a theme's name, whether it was a selection).
    """

    kind: EventKind
    wall_id: str | None = None
    theme_id: str | None = None
    work_id: str | None = None
    detail: Mapping[str, object] = field(default_factory=dict)


__all__ = [
    "PROGRAMMING_ACTS",
    "EventKind",
    "LibraryFacade",
    "Media",
    "OrderingFacts",
    "Playability",
    "PlayableWork",
    "ProgrammingAct",
    "Unplayable",
    "UnplayableReason",
    "WorkChange",
    "WorkChanged",
    "WorkChangedHandler",
]


@dataclass(frozen=True, slots=True)
class OrderingFacts:
    """What a theme can put a work in order by: plain values, as a response body would carry them."""

    title: str
    #: The first year its date states; None where it states none (`library/dates.py`).
    year: int | None = None
    #: The movements recorded of it that two pictures can share (`library/movements.py`).
    schools: tuple[str, ...] = ()
    #: What it is recorded as depicting, and its genre.
    subjects: tuple[str, ...] = ()


class LibraryFacade:
    """What Programming may ask the Library."""

    def __init__(self, catalogue: CatalogueService, discovery: DiscoveryService, *, label_units: Callable[[], Units]) -> None:
        self._catalogue = catalogue
        self._discovery = discovery
        #: The system every label this facade sets states dimensions in, asked
        #: for at each build, so a changed setting reaches the next label.
        self._label_units = label_units

    def playable(self, work_ids: Iterable[str]) -> dict[str, Playability]:
        """Whether each work can go on a wall, keyed by id, in the order asked.

        **Every id asked about is answered**, including one the catalogue does
        not hold, which comes back as `NOT_IN_CATALOGUE` rather than raising.
        Programming holds work ids as references that may fail to resolve, and a
        call that raised on the first one would make a theme holding one
        dangling reference unbuildable. An id asked twice is answered once.

        **The whole set is read from the catalogue at once** (`held_works`), in
        a fixed number of store reads however many works are asked about,
        because the reconcile asks this of every work of every hung theme.
        Each master is then hashed if it has never been, and measured, one by
        one: those read its file, not the store.
        """
        asked = list(dict.fromkeys(work_ids))
        # Read once per call, so every work in one answer states the same units.
        units = self._label_units()
        held = self._catalogue.held_works(asked)
        return {work_id: self._answer(work_id, held.get(work_id), units) for work_id in asked}

    def labels(self, work_ids: Iterable[str]) -> dict[str, Mapping[str, str | None] | None]:
        """Each work's label text, keyed by id, or None for an id the catalogue does not hold.

        The same ten keys `playable` carries, from the same function, for a
        reader that needs the words and not whether the work can go on a wall:
        a label captioning a picture already on a screen. Asked about once a
        second per label, so it reads only the work and its artist, and says
        nothing in the journal.
        """
        answers: dict[str, Mapping[str, str | None] | None] = {}
        units = self._label_units()
        for work_id in dict.fromkeys(work_ids):
            detail = self._catalogue.find_artwork(work_id)
            answers[work_id] = None if detail is None else label_of(detail.artwork, detail.artist, units=units)
        return answers

    def ordering_facts(self, work_ids: Iterable[str]) -> dict[str, OrderingFacts]:
        """What each of these works can be ordered by, keyed by id: two reads, however many works.

        An id the catalogue does not hold is absent, unlike in `playable`: there
        is nothing to order it by, and the caller says what becomes of it.
        """
        return {
            work_id: OrderingFacts(
                title=known.title,
                year=None if known.date is None else known.date.first,
                schools=tuple(name for name in known.movements if is_a_reason(name)),
                subjects=known.subjects,
            )
            for work_id, known in self._catalogue.known_of(list(dict.fromkeys(work_ids))).items()
        }

    def accepted_work_ids(self) -> Sequence[str]:
        """Every work in circulation, oldest first.

        For a startup catch-up of an announcement a crash lost: Programming asks
        which works exist, here, rather than reading the Library's tables.
        """
        return self._catalogue.accepted_work_ids()

    def held_work_ids(self) -> frozenset[str]:
        """Every work the Library holds, archived ones included."""
        return self._catalogue.matching_ids()

    def destinations(self, work_ids: Iterable[str]) -> dict[str, str | None]:
        """Where each accepted work was sent: a theme id, or None for the default theme.

        A Get may name the theme its accepted works join instead of the default,
        and this is how Programming learns it, for a work announced as accepted
        and for one a startup catch-up finds, so the two land a work in the same
        theme. **Every id asked about is answered**, None included for a work
        whose run named no theme, one no run minted, and one the catalogue does
        not hold. The id is Programming's own, carried opaquely: the Library does
        not know whether that theme still exists, and Programming decides what a
        deleted one means.
        """
        return dict(self._discovery.destinations(work_ids))

    def record(self, act: ProgrammingAct) -> None:
        """Write an act on the walls into the Library's history.

        **After Programming's own change has committed, never inside it**,
        because once the two sides have separate stores no transaction spans
        them, and recording an act that then rolled back would put a hang in the
        history that never happened. A crash between the two loses the line,
        which is the cheaper failure for a history. After a split this is a POST.

        **The one call here that writes, and it is not idempotent**: asked twice,
        it records two lines. Every other call answers the same while nothing
        has changed.
        """
        if act.kind not in PROGRAMMING_ACTS:
            allowed = ", ".join(sorted(str(kind) for kind in PROGRAMMING_ACTS))
            raise ServiceError(f"Programming records only acts on the walls ({allowed}), not {act.kind}.")
        self._catalogue.record_event(act.kind, wall_id=act.wall_id, theme_id=act.theme_id, work_id=act.work_id, detail=act.detail)

    def subscribe(self, handler: WorkChangedHandler) -> None:
        """Be told which works changed, after each change commits.

        The announcement names the works one commit changed and what happened to
        them, and nothing else: a bulk act is one announcement, not one per work.
        A subscriber that needs to know whether a work can still go on a wall
        asks `playable`, which is the only verdict there is. After a split this
        is a webhook registration.
        """
        self._catalogue.subscribe(handler)

    def _answer(self, work_id: str, work: HeldWork | None, units: Units) -> Playability:
        if work is None:
            return not_in_catalogue(work_id)
        inputs = self._inputs(work)
        if inputs.master is not None:
            # Hashed and measured before the verdict, because a master whose file
            # cannot be read is a refusal like any other, named rather than sent.
            master = self._catalogue.with_content(inputs.master)
            inputs = replace(inputs, master=master, master_size=self._catalogue.pixel_size(master))
        refused = assess(inputs)
        if refused is not None:
            return refused
        return playable_from(inputs, units=units)

    @staticmethod
    def _inputs(work: HeldWork) -> WorkInputs:
        """Everything the readiness rule judges one work on, from what the catalogue holds of it.

        Everything comes through the catalogue service, because it owns what
        each of these means. Renditions are not read straight from the store, the hazard the
        mat colour is already routed around: a second path to the same fact decides manifest
        membership while the first decides everything else, and only one of them
        is updated when the rule changes.
        """
        return WorkInputs(
            artwork=work.artwork,
            artist=work.artist,
            original=work.original,
            mat_color=work.mat_color,
            master=master_rendition_of(work.renditions, work.original),
        )
