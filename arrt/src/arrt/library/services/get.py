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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from time import monotonic
from typing import Final

from arrt.library.registry import Registry, RegistryUnavailable, RegistryWork
from arrt.library.services.discovery import AskedFor, ChosenWork, DiscoveryService, Proposed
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

#: How long a press may spend comparing the scans that wait before it is answered: as long
#: as Wikidata may take over the one question that finds it down
#: (`registry.wikidata.INTERACTIVE_TIMEOUT_SECONDS`), so that nothing down is waited for
#: once for each work pressed. A small copy came from Commons in under a second on 2026-12-24.
COMPARING_SECONDS: Final[float] = 20.0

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
    #: Where a run proposed this very item already, that work and the search it is followed
    #: by (`DiscoveryService.search_about`). None for one that waits under its name only.
    asked: AskedFor | None = None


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


@dataclass(frozen=True, slots=True)
class OnRecord:
    """What is on record for a selection at the moment it is decided, read once however long it is.

    Keeping one item changes nothing here about another.
    """

    #: Every item the library holds in circulation.
    held: frozenset[str]
    #: What each item was proposed as (`DiscoveryService.proposals_by_item`).
    proposed: Mapping[str, Sequence[Proposed]]

    def is_under_way(self, qid: str) -> bool:
        return any(one.under_way for one in self.proposed.get(qid, ()))

    def answers(self, qid: str) -> bool:
        """Whether an item can be left out with nothing asked of the registry: one held, or being looked for."""
        return qid in self.held or self.is_under_way(qid)


def _maker(work: RegistryWork) -> dict[str, str | None]:
    """The maker a registry work is matched to a held or proposed one by, as `Twins` asks for them."""
    maker = work.creators[0] if work.creators else None
    return {"maker": maker.name if maker else None, "maker_qid": maker.qid if maker else None}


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
        accepted now if its scan is one to be sure of; if not it goes on waiting
        there, though it is being looked for again. One waiting under a name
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
        """Ask the registry whatever must be asked, then decide the whole selection and begin its Get in one act.

        **Nothing is decided while Wikidata is waited for.** A search may settle an item
        meanwhile, and its curator decide it on another screen, so what was true before the
        lookups may not be after them. Whichever came first, the answer and what is done
        are those of one moment. An item that needs asking about only then, since the search
        it was left to has ended, is asked about and the selection looked at once more.

        Wikidata is asked before any scan is compared, so where it does not answer the
        refusal comes at once.
        """
        known: dict[str, RegistryWork | None] = {}
        compared = not keep
        while True:
            with self._discovery.one_act():
                now = OnRecord(
                    held=frozenset(self._store.circulating_ids_by_qid()), proposed=self._discovery.proposals_by_item(wanted)
                )
                unasked = [qid for qid in wanted if qid not in known and not now.answers(qid)]
                if compared and not unasked:
                    skipped, chosen = self._decided(wanted, known, now, keep=keep)
                    run = (
                        self._runner.get(
                            works=chosen, initiated_by=initiated_by, destination_theme_id=destination_theme_id, keep=keep
                        )
                        if chosen
                        else None
                    )
                    break
            if not unasked:
                self._compare_what_waits(now)
                compared = True
                continue
            try:
                known.update((qid, registry.work(qid)) for qid in unasked)
            except RegistryUnavailable as exc:
                raise ServiceError(COULD_NOT_ASK) from exc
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

    def _compare_what_waits(self, now: OnRecord) -> None:
        """Compare the scans on record for each item with the picture its page shows, before anything is kept of it.

        Apart from the act that keeps it, since it may ask Wikidata for the work and
        Commons for its picture. **It is given `COMPARING_SECONDS`**, whatever takes them: a
        service that is down, or a long selection. A scan not compared by then only goes on
        waiting for its curator, and those that were are not compared by the next press.
        """
        by = monotonic() + COMPARING_SECONDS
        for one in (one for qid, proposed in now.proposed.items() if qid not in now.held for one in proposed):
            if monotonic() >= by:
                return
            self._runner.compare_waiting(one.work_id)

    def _decided(
        self, wanted: Sequence[str], known: Mapping[str, RegistryWork | None], now: OnRecord, *, keep: bool
    ) -> tuple[Sequence[Skipped], Sequence[ChosenWork]]:
        """What is left out of the selection and why, and what is asked for; with `keep`, what was proposed is kept."""
        twins = Twins(self._store, self._discovery)
        skipped: list[Skipped] = []
        chosen: list[ChosenWork] = []
        for qid in wanted:
            work = known.get(qid)
            left_out = self._left_out(qid, work, now, twins, keep=keep)
            if left_out is not None:
                skipped.append(left_out)
            elif work is not None:
                chosen.append(chosen_work(qid, work))
        return skipped, chosen

    def _left_out(self, qid: str, work: RegistryWork | None, now: OnRecord, twins: Twins, *, keep: bool) -> Skipped | None:
        """Why an item is not asked for, or None to ask for it.

        A held work with no item, or another, is matched as search and the Artist
        page match it, so no surface pays for a work the browser shows as held.
        A work a run found and nobody has judged is not paid for twice either. One
        that waits by its title and artist only is not known to be the item pressed,
        so nothing is kept of it.
        """
        if qid in now.held or (work is not None and twins.held_work(qid, work.title, **_maker(work))):
            return Skipped(qid, SkipReason.HELD)
        if proposed := now.proposed.get(qid):
            reason = SkipReason.BEING_GOT if now.is_under_way(qid) else SkipReason.IN_REVIEW
            return self._as_proposed(qid, proposed, reason, keep=keep)
        if work is None:
            return Skipped(qid, SkipReason.NOT_FOUND)
        return Skipped(qid, SkipReason.IN_REVIEW) if twins.waiting_work(qid, work.title, **_maker(work)) else None

    def _as_proposed(self, qid: str, proposed: Sequence[Proposed], reason: SkipReason, *, keep: bool) -> Skipped:
        """An item left out, as the work it is meant as; with `keep`, that work is asked to be kept: `KEPT` if one is taken now.

        **Every proposal of the item that waits with a scan is asked first**, so a scan to be
        sure of is taken before any search is waited for: the press is on the picture, not on
        a search. In the order they are meant in, so one the curator chose goes before one a
        search did.

        One that waits with a scan to judge is `IN_REVIEW` though it is being looked for
        again: no search accepts such a work, so nothing may be said to be on its way.
        """
        meant = proposed[0]
        if keep:
            waits = [one for one in proposed if one.to_judge]
            for one in waits if meant.to_judge else (*waits, meant):
                if self._discovery.keep(one.work_id).verdict is Verdict.ACCEPTED:
                    return Skipped(qid, SkipReason.KEPT, asked=self._discovery.search_about(one.work_id))
            if meant.to_judge:
                reason = SkipReason.IN_REVIEW
        return Skipped(qid, reason, asked=self._discovery.search_about(meant.work_id))
