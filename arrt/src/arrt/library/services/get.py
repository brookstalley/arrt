"""Get: acquire works the curator chose from the registry, by their Wikidata items.

The action ruling 3 of `ia-proposal.md` makes of Add New: a selection of works,
each named by its item, becomes one run that looks for their images. This
service decides which of the chosen items a Get asks for, and the runner does
the asking.

**An item is skipped, never refused, when it cannot be asked for**: one the
library already holds, one a Get under way is already looking for, one a run
already found that waits in New arrivals, and one the registry has no work for. A selection usually mixes these, and a Get that
refused the whole selection over one held work would make the curator untick it
by hand to get the rest. Every skip is reported with its reason.

A work waiting in New arrivals is matched as Search and the Artist page match it
(`twins.Twins.waiting_work`): by the item, or by title and artist for one
proposed by name. Asking for it again would pay a second time for an image a
verdict is already owed on.

**A Get may ask to keep what it finds** (`keep`), which is the curator deciding
as they choose: each work found by a confirmed scan is accepted with no second
act (`DiscoveryService.record_resolution`). Asked of a work already on its way,
or already waiting, it is said of that work and starts nothing new
(`DiscoveryService.keep`).
"""

import logging
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from arrt.library.registry import Registry, RegistryUnavailable, RegistryWork
from arrt.library.services.discovery import ChosenWork, DiscoveryService
from arrt.library.services.remembered import checked_qid
from arrt.library.services.runner import DiscoveryRunner
from arrt.library.services.twins import Twins
from arrt.persistence.catalogue import CatalogueStore
from arrt.persistence.discovery_records import DiscoveryRun, InitiatedBy, Verdict
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: The most items one Get asks for. Each new item is one Wikidata lookup made
#: while the request waits, so the bound is on the request's length; a page of
#: the Artist hub or the results page shows fewer works than this.
MAX_ITEMS_PER_GET = 50

#: Why a Get was refused when Wikidata did not answer. The reason alone: a long
#: list is asked for as several Gets, and a page that repeats this about one of
#: them must not say of the others that nothing was started.
COULD_NOT_ASK: Final[str] = "Wikidata could not be asked just now. Try again."


class SkipReason(StrEnum):
    """Why a chosen item was left out of a Get."""

    HELD = "held"
    BEING_GOT = "being_got"
    IN_REVIEW = "in_review"
    NOT_FOUND = "not_found"
    #: It was waiting in New arrivals on a scan to be sure of, and the asking to
    #: keep it accepted it there. Only a Get that asks to keep gives this.
    KEPT = "kept"


@dataclass(frozen=True, slots=True)
class Skipped:
    qid: str
    reason: SkipReason


@dataclass(frozen=True, slots=True)
class GetOutcome:
    """The run a Get started, if any work was left to ask for, and what it skipped."""

    run: DiscoveryRun | None
    skipped: tuple[Skipped, ...]


def chosen_work(qid: str, work: RegistryWork) -> ChosenWork:
    """The work a Get asks the image sources for, as the registry names it: its title and first maker.

    A look asks the sources with the same words (`library/services/look.py`), so
    what it shows is what a Get of the work would find.
    """
    return ChosenWork(qid=qid, title=work.title, artist=work.creators[0].name if work.creators else None)


class GetService:
    """Turn a selection of Wikidata items into one Get."""

    def __init__(
        self,
        *,
        store: CatalogueStore,
        discovery: DiscoveryService,
        runner: DiscoveryRunner,
        registry: Registry | None,
    ) -> None:
        self._store = store
        self._discovery = discovery
        self._runner = runner
        self._registry = registry
        #: One Get decided at a time. What a Get skips is read before the
        #: registry is asked and its run is started after, so a button pressed
        #: twice would otherwise find each item free twice and look for it twice.
        self._deciding = threading.Lock()

    def start(
        self,
        qids: Sequence[str],
        *,
        initiated_by: InitiatedBy,
        destination_theme_id: str | None = None,
        keep: bool = False,
    ) -> GetOutcome:
        """Start a Get over the chosen items that can be asked for, and report the rest.

        Refused outright with no registry, because a Get names its works by
        item and nothing else can say what an item is. A registry that cannot be
        asked is refused too: nothing has been started, and trying again later
        is the curator's whole remedy.

        `destination_theme_id` is the theme the accepted works join instead of
        the default, or None for the default. It is not checked here: a theme is
        Programming's, so the surface asks Programming for it first, and an
        unknown one is refused there before anything starts.

        With `keep`, a work a Get is already looking for is marked to be kept
        when it is found, and one waiting in New arrivals **under this item** is
        accepted now if its scan is one to be sure of. One waiting under a name
        only is left waiting: a title and an artist are enough to not search
        twice, and not enough to say which work the curator has just chosen. A
        work already on its way goes where the Get that found it said, not to
        this one's `destination_theme_id`.
        """
        if not qids:
            raise ServiceError("A Get needs at least one work.")
        if len(set(qids)) > MAX_ITEMS_PER_GET:
            raise ServiceError(
                f"A Get asks for at most {MAX_ITEMS_PER_GET} works, and this asked for {len(set(qids))}. "
                "Nothing was started; split the selection."
            )
        wanted = list(dict.fromkeys(checked_qid(qid) for qid in qids))
        if self._registry is None:
            raise ServiceError(
                "A Get names its works by their Wikidata items, and Wikidata is not configured on this server. "
                "Nothing was started."
            )
        with self._deciding:
            return self._start(
                wanted, self._registry, initiated_by=initiated_by, destination_theme_id=destination_theme_id, keep=keep
            )

    def _start(
        self,
        wanted: Sequence[str],
        registry: Registry,
        *,
        initiated_by: InitiatedBy,
        destination_theme_id: str | None,
        keep: bool,
    ) -> GetOutcome:
        held = self._store.circulating_ids_by_qid()
        being_got = self._discovery.works_being_got()
        twins = Twins(self._store, self._discovery)
        skipped: list[Skipped] = []
        chosen: list[ChosenWork] = []
        for qid in wanted:
            if qid in held:
                skipped.append(Skipped(qid, SkipReason.HELD))
                continue
            if qid in being_got:
                skipped.append(Skipped(qid, self._keep(being_got[qid], SkipReason.BEING_GOT) if keep else SkipReason.BEING_GOT))
                continue
            try:
                work = registry.work(qid)
            except RegistryUnavailable as exc:
                raise ServiceError(COULD_NOT_ASK) from exc
            if work is None:
                skipped.append(Skipped(qid, SkipReason.NOT_FOUND))
                continue
            reason, waiting = self._already_here(qid, work, twins)
            if keep and waiting is not None:
                reason = self._keep(waiting, SkipReason.IN_REVIEW)
            if reason is not None:
                skipped.append(Skipped(qid, reason))
                continue
            chosen.append(chosen_work(qid, work))
        run = (
            self._runner.get(works=chosen, initiated_by=initiated_by, destination_theme_id=destination_theme_id, keep=keep)
            if chosen
            else None
        )
        log.info(
            "a get was asked for",
            extra={
                "event": "get.asked",
                "started_run_id": None if run is None else run.id,
                "destination_theme_id": destination_theme_id,
                "keep": keep,
                "works_chosen": len(chosen),
                "skipped": {str(reason): sum(1 for s in skipped if s.reason is reason) for reason in SkipReason},
            },
        )
        return GetOutcome(run=run, skipped=tuple(skipped))

    def _keep(self, candidate_work_id: str, otherwise: SkipReason) -> SkipReason:
        """Ask to keep a work already proposed: `KEPT` when that accepted it, else why it was skipped anyway."""
        self._runner.compare_waiting(candidate_work_id)
        kept = self._discovery.keep(candidate_work_id)
        return SkipReason.KEPT if kept.verdict is Verdict.ACCEPTED else otherwise

    @staticmethod
    def _already_here(qid: str, work: RegistryWork, twins: Twins) -> tuple[SkipReason | None, str | None]:
        """Why a work the registry knows is not asked for, or None to ask for it; and the work waiting under this item.

        Held by its Wikidata item is answered before the registry is asked; a
        held work with no item, or another, is matched as search and the Artist
        page match it, so no surface pays for a work the browser shows as held.
        A work a run found and nobody has judged is not paid for twice either.
        """
        maker = work.creators[0] if work.creators else None
        name, maker_qid = (maker.name, maker.qid) if maker else (None, None)
        if twins.held_work(qid, work.title, maker=name, maker_qid=maker_qid):
            return SkipReason.HELD, None
        waiting = twins.waiting_work(qid, work.title, maker=name, maker_qid=maker_qid)
        if waiting is None:
            return None, None
        return SkipReason.IN_REVIEW, waiting.candidate_work_id if waiting.by_item else None
