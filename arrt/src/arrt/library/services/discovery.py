"""Discovery operations — everything a work goes through before it is accepted.

The counterpart to `catalogue.py`, and the split is the pipeline's own: the
catalogue holds works that are already in the collection, discovery holds runs,
proposed works, the image instances found for them, and the curator's verdicts.
What each run spent is the spend ledger's (`spend.py`), which runs, Ask and the
mat all write to. The catalogue and discovery are reached the same way — a surface unpacks arguments,
calls one method here, and formats the result — so the rules live in exactly one
place regardless of which concern they belong to.

**A work is accepted one way** (`_accepted`), whether a curator accepts it in
review or asked to keep it as they chose it. The second is accepted by the search
that finds it, and only where there is nothing left to judge (`_not_kept_because`).

**This is where the pipeline's rules are enforced, at write time.** Two state
machines are closed here rather than described: a run cannot leave a terminal
state, a resolve run cannot reach the phase-1 states it skipped, and the verdict
`wanted` has one entry, `want`. Suppressing a scan has one entry too: turning it
down, which `want` does when it names the scan and `reject_image` does when the
scan was only an alternate. Wanting a work suppresses nothing it was not told to,
and turning down a scan always suppresses it. A rule applied on the way out is a
rule the data can already violate.

**Discovery depends on the catalogue and never the other way round.** Acceptance
is a promotion: a candidate work becomes an Artwork and its image instances
become that work's Sources. The dependency runs in the direction the pipeline
does, so nothing in the catalogue has to know that candidates exist.

Methods are synchronous, for the same reason the catalogue's are: the store is a
local file answering point lookups in well under a millisecond, and a synchronous
core keeps this logic testable without an event loop.
"""

import logging
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final, NamedTuple

from arrt.library.discovery.dedup import clean_name, work_dedup_key
from arrt.library.discovery.phase_two import CONFIDENT, names_the_work
from arrt.library.registry import CommonsFile
from arrt.library.registry.pictures import is_file
from arrt.library.services import attribution, selection
from arrt.library.services.catalogue import CatalogueService, machine_now, new_id
from arrt.library.services.quality import Fit, QualityProfile
from arrt.library.services.remembered import checked_qid
from arrt.library.services.taste import observe_artist
from arrt.persistence.discovery import DiscoveryStore
from arrt.persistence.discovery_records import (
    CandidateImage,
    CandidateWork,
    DiscoveryRun,
    InitiatedBy,
    NotKept,
    ResolutionStatus,
    ResolveRunWork,
    RunKind,
    RunStatus,
    UnresolvedReason,
    Verdict,
    WorkProvenance,
)
from arrt.persistence.records import AcquisitionMethod, Artist, EventKind, RecordFacts, RightsStatus, SourceClass
from arrt.services.errors import NotFound, ServiceError
from arrt.services.fields import relative_path, require_member, require_text
from arrt.services.store import store_write

log = logging.getLogger(__name__)

#: What a work asked to be kept is left waiting for when no scan of it is on
#: record to choose, by which kind of nothing the search came back with. A result refused
#: because its record names another work is this work not being found.
_NOTHING_CHOSEN: Final[Mapping[UnresolvedReason | None, NotKept]] = {
    UnresolvedReason.SIZE_UNKNOWN: NotKept.SIZE_UNKNOWN,
    UnresolvedReason.ALL_REJECTED: NotKept.TURNED_DOWN,
}


class SearchedAgain(StrEnum):
    """Why a work somebody asked to keep is searched for again, which decides how many tries it has left."""

    #: A person asked again: a new wish, and the count begins again.
    ASKED_FOR = "asked_for"
    #: The time it was promised for has come: one of the few searches the server makes by itself.
    DUE = "due"
    #: The server started and its last search had ended without an answer: none of the tries promised is used.
    AT_START = "at_start"


#: How long after each search of a kept work that a museum could not be asked about the
#: server searches again by itself, and so how many times it does. Ten minutes is how long
#: a look leaves such a museum too (`UNREACHABLE_KEPT_FOR`); an outage longer than that is
#: an evening's, and after the last it is for the person to ask.
ASKED_AGAIN_AFTER: Final[tuple[timedelta, ...]] = (timedelta(minutes=10), timedelta(hours=1), timedelta(hours=6))

#: The longest wait a museum can ask for and still be asked again by itself. Past it a
#: page would be promising a day, and *Try again* is there.
LONGEST_PROMISE: Final[timedelta] = timedelta(hours=12)


def _is_left_alone(work: CandidateWork, now: datetime) -> bool:
    """Whether a museum that could not be asked about this work asked not to be yet."""
    return work.left_alone_until is not None and work.left_alone_until > now


@dataclass(frozen=True, slots=True)
class WantedWork:
    """A work the curator wants, and how many of its scans they turned down.

    `scans_turned_down` is zero for a work wanted because nothing was found, and
    counts every scan turned down otherwise, whichever call turned it down. Read
    from the instances, not stored, so it cannot disagree with them.
    """

    work: CandidateWork
    scans_turned_down: int


@dataclass(frozen=True, slots=True)
class VerdictOutcome:
    """A recorded verdict, and what recording it did beyond the verdict itself.

    Acceptance mints an artwork and may mint an artist, and the artist is the one
    part a curator can neither see nor undo from the work alone: a new `Artist`
    row that duplicates a painter already held looks, in the catalogue, exactly
    like a painter newly encountered. `minted_artist` and `duplicate_candidates`
    are how that reaches them at the moment it happens.

    Both are empty for a rejection, and for an acceptance that matched an artist
    already held or named none — the three cases where nothing was decided that a
    reader could not work out from the work.
    """

    work: CandidateWork
    minted_artist: Artist | None = None
    duplicate_candidates: Sequence[Artist] = ()


@dataclass(frozen=True, slots=True)
class RunResults:
    """A run's works, split by whether an image was found for them.

    **Not "proposed works" any more**: a run may also carry works a wired
    collection offered, and they sit in these same buckets. Anything reporting a
    number to a person has to split them by `provenance` first — the curator
    approved a list of a stated size and the supplement adds to it.

    `unresolved` is a bucket rather than an omission: a run that quietly returned
    a shorter list would be discarding its own most useful signal. **What the
    signal says depends on the work's `unresolved_reason`** — only `NOT_HELD` is
    evidence phase 1 may have invented the work, and the rest report a collection
    that has it and cannot offer it usably, or a curator who has already turned
    down what it offered.
    """

    run: DiscoveryRun
    #: Named for the `resolution_status` values they hold, rather than for
    #: near-synonyms: a bucket called something the model does not say is a
    #: second vocabulary for the same three facts.
    resolved: Sequence[CandidateWork]
    unresolved: Sequence[CandidateWork]
    pending: Sequence[CandidateWork]

    @property
    def works(self) -> Sequence[CandidateWork]:
        """Every work this run is responsible for, whatever came of it.

        The buckets partition the works, so callers that want the whole set get
        it from here rather than re-adding three lengths in their own arithmetic
        — which is how two surfaces come to disagree about how big a run was.
        """
        return [*self.resolved, *self.unresolved, *self.pending]


@dataclass(frozen=True, slots=True)
class ResolutionOutcome:
    """What a resolution attempt concluded about one work, and whether it stuck.

    `applied` is false when the curator reached a terminal verdict while the
    attempt was running. The result is then reported rather than written: only
    the curator's verdict is authoritative, and a background job overwriting an
    acceptance would leave a work holding an `artwork_id` and a non-accepted
    verdict — a combination nothing else in this model can produce or repair.
    """

    work: CandidateWork
    resolution_status: ResolutionStatus
    selected: CandidateImage | None
    applied: bool


@dataclass(frozen=True, slots=True)
class ChosenWork:
    """A work the curator chose from the registry, as a Get asks for it.

    The title and maker are the registry's, so the image sources and phase 2's
    identity check compare like with like when a source answers in the
    registry's own words.
    """

    qid: str
    title: str
    artist: str | None = None


@dataclass(frozen=True, slots=True)
class AskedFor:
    """The search somebody asked for of one Wikidata item, and the proposed work it is about."""

    run_id: str
    candidate_work_id: str
    #: The library's own work it became, once it is accepted.
    artwork_id: str | None = None


class Proposed(NamedTuple):
    """An undecided work an item was proposed as. In this order: of several, the greatest is the one meant."""

    #: It waits on a scan the curator chose.
    chosen: bool
    #: A search under way may still find it, and keep it where it is asked to.
    may_be_found: bool
    #: It waits with a scan the curator can judge.
    to_judge: bool
    proposed_at: datetime
    work_id: str
    #: A search is under way over it, or its Get goes on for other works.
    under_way: bool


class DiscoveryService:
    """Read and write the pre-acceptance pipeline."""

    def __init__(
        self,
        store: DiscoveryStore,
        catalogue: CatalogueService,
        profile: QualityProfile | None = None,
        *,
        precedence: selection.Precedence | None = None,
        named_picture: Callable[[str], CommonsFile | None] = lambda _qid: None,
        now: Callable[[], datetime] = machine_now,
        mint_id: Callable[[], str] = new_id,
    ) -> None:
        self._store = store
        self._catalogue = catalogue
        #: The clock every record this service writes is stamped by, and the
        #: source of every identity it mints; defaults read the machine, so no
        #: construction site changes. **One act reads the clock once**: a run's
        #: start or end, a verdict and an acceptance pass their one instant to
        #: the history line and the work they write beside it.
        self._now = now
        self._mint_id = mint_id
        #: The quality profile. Held because automatic selection has to withhold
        #: an instance below its minimum. Optional so a caller with no deployment
        #: profile gets the ranking without a minimum rather than a constructor
        #: it cannot satisfy.
        self._profile = profile
        #: The image sources' preference order, so a level tie between two
        #: sources is settled here as phase 2 settled it. None with no sources.
        self.precedence = precedence
        #: The picture the registry names for an item, which is the one a page showed
        #: when *Keep* was pressed, from what is kept of its answer: asks nothing.
        self._named_picture = named_picture

    def get_run(self, run_id: str) -> DiscoveryRun:
        """Return one run, or refuse if there is no such id."""
        run = self._store.get_run(run_id)
        if run is None:
            raise NotFound(f"No Get with id {run_id!r} exists.")
        return run

    def list_runs(self, *, status: RunStatus | str | None = None, kind: RunKind | str | None = None) -> Sequence[DiscoveryRun]:
        """Every run, newest first, optionally narrowed to one status or kind."""
        resolved_status = None if status is None else require_member(status, enum=RunStatus, field="status")
        resolved_kind = None if kind is None else require_member(kind, enum=RunKind, field="kind")
        return self._store.list_runs(status=resolved_status, kind=resolved_kind)

    def run_results(self, run_id: str) -> RunResults:
        """The run's works, with the ones nothing could be found for reported separately."""
        run = self.get_run(run_id)
        works = self._works_of(run)
        return RunResults(
            run=run,
            resolved=[work for work in works if work.resolution_status is ResolutionStatus.RESOLVED],
            unresolved=[work for work in works if work.resolution_status is ResolutionStatus.UNRESOLVED],
            pending=[work for work in works if work.resolution_status is ResolutionStatus.PENDING],
        )

    # -- writes: a discovery run's life ---------------------------------------

    def start_discovery_run(self, *, intent_text: str, initiated_by: InitiatedBy, watch_id: str | None = None) -> DiscoveryRun:
        """Begin phase 1: the curator's intent becomes a run enumerating works.

        `watch_id` names the Watch whose scheduled pass started it, recorded and
        never read to decide anything, as `initiated_by` is.

        No `strategy` here, deliberately. It is how the intent was *interpreted*,
        which nothing knows until the model has read it — so it is written when
        the work list arrives, and a run in flight honestly has none.
        """
        run = DiscoveryRun(
            id=self._mint_id(),
            kind=RunKind.DISCOVERY,
            initiated_by=require_member(initiated_by, enum=InitiatedBy, field="initiated_by"),
            status=RunStatus.RESOLVING_WORKS,
            approval_required=False,
            started_at=self._now(),
            intent_text=require_text(intent_text, field="intent_text"),
            watch_id=watch_id,
        )
        with self._store.transaction():
            store_write(self._store.add_run, run)
            self._record_started(run, intent=run.intent_text)
        return run

    def record_search(self, run_id: str, *, strategy: str | None, citations: Sequence[str]) -> None:
        """Keep how phase 1 read the intent, and the pages its search read, before any work it named.

        First, because the works outlive the run they came from: a server stopped
        after they are stored, while a gallery is asked, leaves them to be searched
        for later, and that search is given these pages (`run_citations`). Without
        them it would record as held nowhere a work one of the pages shows.

        This is the only writer of either, once a run: they explain the list the
        engine gave, and nothing learns more of them later.
        """
        with self._store.transaction():
            run = self._require_status(run_id, RunStatus.RESOLVING_WORKS, doing="record its search")
            store_write(self._store.update_run, replace(run, strategy=strategy))
            store_write(self._store.add_run_citations, run_id, citations)

    def finish_work_list(self, run_id: str, *, estimated_cost_usd: Decimal | None = None) -> DiscoveryRun:
        """Close phase 1 and go straight to phase 2.

        **No run stops for approval** (the owner's ruling 3 of 2026-10-07):
        asking is the approval, and the month's budget and each action's
        tier are what keep spend in view. A run stored `awaiting_approval`
        before the gate was removed can still be approved or declined
        (`approve_run`, `decline_run`); nothing writes that state now.
        """
        with self._store.transaction():
            run = self._require_status(run_id, RunStatus.RESOLVING_WORKS, doing="finish its work list")
            advanced = replace(
                run,
                status=RunStatus.RESOLVING_IMAGES,
                approval_required=False,
                estimated_cost_usd=estimated_cost_usd,
            )
            store_write(self._store.update_run, advanced)
        return advanced

    def run_citations(self, run_id: str) -> Sequence[str]:
        """The pages a run's phase-1 search read, in the search's order; empty for a Get or an older run."""
        return self._store.list_run_citations(run_id)

    def approve_run(self, run_id: str) -> DiscoveryRun:
        """Accept the work list and its price; phase 2 may proceed.

        Only for a run stored `awaiting_approval` before the gate was removed
        (`finish_work_list`): nothing puts a run there now.
        """
        with self._store.transaction():
            run = self._require_status(run_id, RunStatus.AWAITING_APPROVAL, doing="be approved")
            approved = replace(run, status=RunStatus.RESOLVING_IMAGES)
            store_write(self._store.update_run, approved)
        return approved

    def decline_run(self, run_id: str) -> DiscoveryRun:
        """Refuse the work list. The run ends without phase 2 ever spending."""
        with self._store.transaction():
            run = self._require_status(run_id, RunStatus.AWAITING_APPROVAL, doing="be declined")
            declined = self._ended(run, RunStatus.DECLINED)
            store_write(self._store.update_run, declined)
            self._record_ended(declined)
        return declined

    def complete_run(self, run_id: str, *, actual_cost_usd: Decimal | None = None) -> DiscoveryRun:
        """Finish phase 2. A run that resolved some works and not others still succeeded.

        The unresolved count is written here rather than derived on every read,
        because it is the run's own report of what it could not do and must not
        change afterwards.
        """
        with self._store.transaction():
            run = self._require_status(run_id, RunStatus.RESOLVING_IMAGES, doing="complete")
            unresolved = [work for work in self._works_of(run) if work.resolution_status is ResolutionStatus.UNRESOLVED]
            completed = self._ended(
                run,
                RunStatus.COMPLETED,
                actual_cost_usd=actual_cost_usd,
                unresolved_work_count=len(unresolved),
            )
            store_write(self._store.update_run, completed)
            self._record_ended(completed)
        return completed

    def fail_run(self, run_id: str, *, reason: str, actual_cost_usd: Decimal | None = None) -> DiscoveryRun:
        """End a run because something broke, and keep why. Distinct from every other ending.

        Only a run whose process is working on it can break, which is why this is
        refused from `awaiting_approval`: nothing is executing there, and a run
        that "failed" while waiting for a curator would be describing something
        that did not happen.

        **`reason` is required, and is what a curator reads on the run.** A
        failure that kept no reason is what this argument exists to end, so it is
        not optional and a blank one is refused.
        """
        return self._end_active(
            run_id, RunStatus.FAILED, doing="fail", actual_cost_usd=actual_cost_usd, from_working=True, reason=reason
        )

    def halt_run_for_budget(self, run_id: str, *, reason: str, actual_cost_usd: Decimal | None = None) -> DiscoveryRun:
        """End a run because the provider refused to spend more.

        **The caller reaches this from the provider refusing to spend, and from
        nothing else.**
        The ceiling is a provider-side credit limit; there is deliberately no
        local sum standing between the product and an unbounded bill, because a
        local tally that fails open is indistinguishable from one that works —
        no error, no alert, just a bill. Recording spend therefore never moves a
        run into this state, and nothing here reads `SpendRecord` to decide it.

        Refused from `awaiting_approval` for the same reason failure is: a run
        parked for the curator is not spending, so it cannot be the one the
        provider refused. Phase 1 *can* be — it makes model calls and can search
        the web — so this is reachable from both working states, not only phase 2.

        `reason` is required as failure's is. It quotes the provider's refusal,
        which names the limit that refused, and the page's fixed sentence about a
        halt cannot. (The refusal carrying what was asked for against what was
        left is a 402, which fails the run rather than halting it, so that
        arithmetic reaches a *failed* run's reason.)
        """
        return self._end_active(
            run_id,
            RunStatus.HALTED_BY_BUDGET,
            doing="halt",
            actual_cost_usd=actual_cost_usd,
            from_working=True,
            reason=reason,
        )

    def cancel_run(self, run_id: str, *, actual_cost_usd: Decimal | None = None) -> DiscoveryRun:
        """Stop a run on request, from wherever it is. Money already spent stays recorded.

        Available from every active state, including `awaiting_approval` — a
        curator looking at a work list may simply want the run gone, and that is
        a different thing from declining it.
        """
        with self._store.transaction():
            ended = self._end_active(run_id, RunStatus.CANCELLED, doing="cancel", actual_cost_usd=actual_cost_usd)
            # Cancelling takes back what was asked for, so nothing goes on promising to look again.
            for work in self._works_of(ended):
                if work.search_due_at is not None:
                    store_write(self._store.update_candidate_work, replace(work, search_due_at=None))
        return ended

    # -- writes: the re-search ------------------------------------------------

    def start_resolve_run(
        self,
        *,
        candidate_work_ids: Sequence[str],
        initiated_by: InitiatedBy,
        price: Callable[[int], Decimal] | None = None,
    ) -> DiscoveryRun:
        """Begin a re-search over works an earlier run proposed.

        A resolve run enters at phase 2 and can never reach `resolving_works`,
        `awaiting_approval` or `declined`: phase 1 already happened on the
        parent, so there is no work list to approve or decline.

        **It refuses work ids already covered by a live resolve run, and names
        them.** Double-submitting the same ids would search twice for one result,
        and spend twice if a paid image provider is ever added, and a curator who
        did it by accident should find out rather than be quietly corrected.

        `price` is asked for the estimate rather than handed one, because the
        count it prices is the *deduplicated* one this method works out, and a
        caller pricing the ids it sent would over-charge every request that
        named a work twice. Pricing itself stays out of here: what a search
        costs is configuration, and this layer holds no configuration.
        """
        if not candidate_work_ids:
            raise ServiceError("A re-search needs at least one candidate work.")
        with self._store.transaction():
            works = [self.get_candidate_work(work_id) for work_id in dict.fromkeys(candidate_work_ids)]
            self._refuse_covered(works)
            parent_ids = {work.discovery_run_id for work in works}
            if len(parent_ids) > 1:
                # A resolve run covers a subset of one run's works, and its parent
                # is what keeps its spend attributable to the intent that caused
                # it. Works from several runs have no single such intent.
                raise ServiceError(
                    "A re-search covers works from one Get, and these come from "
                    f"{len(parent_ids)}. Start one per originating Get."
                )
            run = DiscoveryRun(
                id=self._mint_id(),
                kind=RunKind.RESOLVE,
                initiated_by=require_member(initiated_by, enum=InitiatedBy, field="initiated_by"),
                status=RunStatus.RESOLVING_IMAGES,
                approval_required=False,
                started_at=self._now(),
                parent_run_id=parent_ids.pop(),
                estimated_cost_usd=None if price is None else price(len(works)),
            )
            store_write(self._store.add_run, run)
            for work in works:
                store_write(self._store.add_coverage, ResolveRunWork(resolve_run_id=run.id, candidate_work_id=work.id))
            self._record_started(run, works=len(works))
        return run

    def start_get_run(
        self,
        *,
        works: Sequence[ChosenWork],
        initiated_by: InitiatedBy,
        destination_theme_id: str | None = None,
        keep: bool = False,
    ) -> DiscoveryRun:
        """Begin a Get: phase 2 over works the curator chose from the registry.

        It enters at phase 2, like a re-search, because there is no work list to
        draw up or approve: the curator named every work, by its item. It is
        priced at nothing, because phase 2 asks free sources and nothing here
        asks a model.

        **A work the curator rejected before is not suppressed here.** Suppression
        stops phase 1 proposing a declined work again; choosing it by name is the
        curator reconsidering it, which `propose_work` only allows when asked for
        explicitly, and a Get is that request.

        **`destination_theme_id` is where its accepted works go**, a theme in
        place of the default, or None for the default. It is recorded and never
        read here: a theme is Programming's, so the Library holds its id as an
        opaque reference and does not check it. The binding asked Programming
        whether the theme exists before calling this, and `destinations` is how
        Programming learns it back.

        **`keep` is the curator saying "I want this one" as they choose it**, and
        is recorded on each work: `record_resolution` then accepts what it is sure
        of, and says why it left the rest for review.
        """
        if not works:
            raise ServiceError("A Get needs at least one work.")
        chosen = list({work.qid: work for work in works}.values())
        with self._store.transaction():
            run = DiscoveryRun(
                id=self._mint_id(),
                kind=RunKind.GET,
                initiated_by=require_member(initiated_by, enum=InitiatedBy, field="initiated_by"),
                status=RunStatus.RESOLVING_IMAGES,
                approval_required=False,
                started_at=self._now(),
                estimated_cost_usd=Decimal(0),
                destination_theme_id=destination_theme_id,
            )
            store_write(self._store.add_run, run)
            for work in chosen:
                title = require_text(work.title, field="title")
                store_write(
                    self._store.add_candidate_work,
                    CandidateWork(
                        id=self._mint_id(),
                        discovery_run_id=run.id,
                        proposed_title=title,
                        proposed_artist=work.artist,
                        rationale=f"You chose this from Wikidata ({work.qid}).",
                        work_dedup_key=work_dedup_key(title=title, artist=work.artist),
                        provenance=WorkProvenance.CHOSEN,
                        wikidata_qid=work.qid,
                        keep=keep,
                    ),
                )
            self._record_started(run, works=len(chosen))
        return run

    def awaiting_verdict(self) -> Mapping[str, int]:
        """How many works each run holds that found an image and await a verdict, by run id.

        Counted on the run that owns each work, so a work a re-search looked at
        again is counted once, on the run that first named it. Runs with nothing
        waiting are absent.
        """
        return dict(Counter(work.discovery_run_id for work in self._store.list_works_awaiting_verdict()))

    def works_awaiting_review(self) -> Sequence[CandidateWork]:
        """Every work that found an image and awaits a verdict: the works *New arrivals* shows, by title.

        What Search and the Artist page mark *Waiting for review*, so a work a
        run already found is not offered for another Get.
        """
        return self._store.list_works_awaiting_verdict()

    def destinations(self, artwork_ids: Iterable[str]) -> Mapping[str, str | None]:
        """Where each artwork's acceptance asked it to go: a theme id, or None for the default.

        Every id asked is answered. None is the answer for a work accepted from a
        run that named no destination (an Ask, or a Get left at *All works*), for
        one accepted before runs could name one, and for one no run minted
        (seeded, or added by hand) or the catalogue does not hold.
        """
        wanted = list(dict.fromkeys(artwork_ids))
        named = self._store.destinations_of_artworks(wanted)
        return {artwork_id: named.get(artwork_id) for artwork_id in wanted}

    def asked_for(self, qid: str) -> AskedFor | None:
        """The proposed work this item was asked for as, while it is still looked for or waits for the curator, or None.

        What a page about the item says when somebody comes back to it: a Get
        goes on after the page that started it is left. The run is the search
        under way where there is one, a re-search as much as a Get. Named only by
        its item, never by title and artist: it is said of the very work chosen.
        """
        proposed = self.proposals_of(qid)
        return self.search_about(proposed[0].work_id) if proposed else None

    def search_about(self, candidate_work_id: str) -> AskedFor:
        """The search to follow a proposed work by: a re-search under way over it, or else the Get that proposed it.

        In that order while both are under way: the Get has answered for this work, and
        goes on for its others.
        """
        work = self.get_candidate_work(candidate_work_id)
        run_id = self._live_coverage(work.id) or work.discovery_run_id
        return AskedFor(run_id=run_id, candidate_work_id=work.id, artwork_id=work.artwork_id)

    def items_being_got(self) -> frozenset[str]:
        """The Wikidata items a Get or a re-search still under way is over, whichever proposal of the item it is for.

        A re-search counts as a Get does: a work whose first search a restart cut
        short is looked for again by one, and choosing it meanwhile must not start
        a second.
        """
        return frozenset(
            work.wikidata_qid
            for kind in (RunKind.GET, RunKind.RESOLVE)
            for run in self._store.list_runs(kind=kind)
            if not run.status.is_terminal
            for work in self._works_of(run)
            if work.wikidata_qid is not None and not work.verdict.is_terminal
        )

    def proposals_of(self, qid: str) -> Sequence[Proposed]:
        """`proposals_by_item`, of one item; empty where it was proposed as no such work."""
        return self.proposals_by_item([qid]).get(qid, ())

    def proposals_by_item(self, qids: Iterable[str]) -> Mapping[str, Sequence[Proposed]]:
        """The undecided works each item was proposed as, the one it is meant as first; only the items that have any.

        One a search is under way for, or one that waits for the curator. The first is what
        a *Keep* of the item is taken of and what a page about it follows, decided here so
        that they name the same work.

        **Where an item was proposed twice**, first the one that waits on a scan the curator
        chose; then one a search may still find and keep; then one that waits with a scan to
        judge, which no search keeps; and of two alike the one proposed last, whichever search
        began last. A Get goes on for its other works after it has settled one, and nothing
        more comes of that one by itself. A re-search counts for all it covers until it ends,
        since nothing records which of them it has answered.

        Never one the curator has decided: choosing a work they turned down is them
        reconsidering it, which begins a Get.

        It is how they stand at one instant: a search that settles one and ends between two
        reads would otherwise leave it neither looked for nor waiting.
        """
        with self._store.reading():
            undecided = {
                qid: works
                for qid in qids
                if (works := [work for work in self._store.list_works_of_item(qid) if not work.verdict.is_terminal])
            }
            waiting = {work.id for work in self.works_awaiting_review()} if undecided else frozenset()
            stands = {qid: [self._proposal(work) for work in works] for qid, works in undecided.items()}
        open_ones = {
            qid: sorted((one for one in proposals if one.under_way or one.work_id in waiting), reverse=True)
            for qid, proposals in stands.items()
        }
        return {qid: proposals for qid, proposals in open_ones.items() if proposals}

    def _proposal(self, work: CandidateWork) -> Proposed:
        """How a work an item was proposed as stands, inside the caller's read scope."""
        proposed_by = self.get_run(work.discovery_run_id)
        its_get = proposed_by.kind is RunKind.GET and not proposed_by.status.is_terminal
        again = self._live_coverage(work.id) is not None
        to_judge = self.is_theirs_to_judge(work)
        images = self._store.list_candidate_images(work.id) if to_judge else ()
        return Proposed(
            chosen=any(image.is_selected and image.selected_by_person for image in images),
            may_be_found=not to_judge and (again or (its_get and work.resolution_status is ResolutionStatus.PENDING)),
            to_judge=to_judge,
            proposed_at=proposed_by.started_at,
            work_id=work.id,
            under_way=again or its_get,
        )

    def kept_works_due(self) -> Mapping[str, Sequence[str]]:
        """The kept works whose next search by itself is due now, by the Get that asked for them.

        A search is begun by itself only where a page has given the time of it, so a work
        whose search broke off with nothing told is left to the person and to the next start.
        """
        now = self._now()
        return self._unsettled(lambda work: work.asked_again_at is not None and work.asked_again_at <= now)

    def kept_works_at_start(self) -> Mapping[str, Sequence[str]]:
        """The kept works a start searches for, by the Get that asked for them.

        Sooner than any page says, since whoever restarts the server may have mended what
        kept it from a museum. **Never inside the time a museum asked to be left alone
        for**: that one waits for the time told (`kept_works_due`), or for the person.
        """
        now = self._now()
        return self._unsettled(lambda work: not _is_left_alone(work, now))

    def _unsettled(self, chosen: Callable[[CandidateWork], bool]) -> Mapping[str, Sequence[str]]:
        """The works asked to be kept whose search ended without an answer and that `chosen` takes, by their Get.

        A process that died, or a museum that could not be reached, ends a run
        with its works as they were, and a work asked to be kept is still owed
        its search. **Not one whose last search the curator cancelled**: that is
        them taking it back, until they ask again.
        """
        owed: dict[str, list[str]] = {}
        for work in self._store.list_kept_works_pending():
            searches = self._searches_of(work)
            ended = all(run.status.is_terminal for run in searches)
            if ended and searches[-1].status is not RunStatus.CANCELLED and chosen(work):
                owed.setdefault(work.discovery_run_id, []).append(work.id)
        return owed

    def _searches_of(self, work: CandidateWork) -> Sequence[DiscoveryRun]:
        """Every run that has searched for this work, the last begun last: the one that proposed it, then its re-searches."""
        again = (self.get_run(coverage.resolve_run_id) for coverage in self._store.list_coverage_by_work(work.id))
        return [self.get_run(work.discovery_run_id), *sorted(again, key=lambda run: run.started_at)]

    def covered_works(self, resolve_run_id: str) -> Sequence[CandidateWork]:
        """Which works a resolve run is re-searching — its scope, not its provenance."""
        run = self.get_run(resolve_run_id)
        if run.kind is not RunKind.RESOLVE:
            raise ServiceError(f"Get {resolve_run_id!r} has kind {run.kind}; only a Get of kind resolve covers works.")
        return self._works_of(run)

    # -- repair ---------------------------------------------------------------

    def reconcile(self) -> None:
        """Move runs whose process died to `interrupted`. Run once, as the server starts.

        Without this the state machine has no edge for process death: every one
        of its other terminal states is written by the run's own process, which a
        crashed process by definition cannot do. Combined with the double-spend
        guard, a crash would leave the covered works permanently
        un-re-searchable, silently.

        A run in a process-held state only advances while the curation process
        that owns it is alive, and there is exactly one such process. So if
        curation is starting, no previously-recorded run is running: the
        inference is total rather than heuristic, which is why this is startup
        reconciliation and not a timeout to tune or a liveness field to keep
        fresh.

        One line per run, at WARNING, carrying the id and the state it was left
        in. That line is the *only* signal a run died — silence here is not the
        absence of a problem, it is the absence of this repair.
        """
        # One start's repair is one act: every run it ends carries this instant.
        at = self._now()
        with self._store.transaction():
            for status in (held for held in RunStatus if held.is_process_held):
                for run in self._store.list_runs(status=status):
                    # The id goes in `extra`, not only in the message. This is
                    # the one line that says a run died, and the documented way
                    # to reconstruct a run is to select on the `run_id` field —
                    # an id readable only inside the text is invisible to that
                    # filter, so an operator would get every line of the run
                    # except the one explaining its silence, and the artifact
                    # tells them to read that silence as a second defect.
                    log.warning(
                        "Discovery run %s was left in %s by a process that did not survive; marking it interrupted. "
                        "Re-run it; do not investigate it as a failure.",
                        run.id,
                        status,
                        extra={"event": "run.interrupted", "run_id": run.id, "status": str(status)},
                    )
                    # Coverage is released by the run becoming terminal, not by
                    # deleting its rows: the join records what the run's scope
                    # was, and that stays true after the run has ended.
                    interrupted = self._ended(run, RunStatus.INTERRUPTED, at=at)
                    store_write(self._store.update_run, interrupted)
                    self._record_ended(interrupted)
            self._reclean_proposed_titles()

    def _reclean_proposed_titles(self) -> None:
        """Re-clean every stored title, and re-key any row whose key the current rules no longer give.

        **A stored title is a derived value, and this is what keeps it current.**
        `clean_name` runs at the engine seam, so a row records whatever that rule
        removed on the day it was written; improving the rule leaves every earlier
        row carrying markup the product now knows how to strip. Seven real rows
        reached a curator's review cards reading `Lobster Telephone (1938) - cited
        from tate.org.uk (`, and each keyed as a different painting from the same
        work proposed cleanly — so a rejection would not have carried between them.

        Recomputing here rather than in a one-off script is what makes the
        obligation self-discharging: the derivation's own account of itself says
        that changing it against a populated catalogue owes a re-key, and a script
        pays that debt once while this pays it every time. It is idempotent and
        almost always a no-op, which is what makes it safe to run at every start.

        **The key is compared as well as the title**, because the derivation can
        change where the cleaning does not: dropping a leading article left every
        stored "The ..." title as it was and changed its key. Comparing only titles
        would leave those rows keyed by the old rule, and a work rejected as *The
        Tree* would stop suppressing *The Tree* proposed again. Every writer
        derives the key from the title and artist it stores, so a stored key that
        differs from that derivation is stale, never a choice to keep.

        The cost is one walk of a household's candidate rows, in the transaction
        the run repair above already opened — so a start either applies both
        repairs or neither, and a failure here is retried next start rather than
        leaving the catalogue half-repaired with nothing recording which half.

        Deliberately not a verdict-preserving merge. Two rows whose keys converge
        stay two rows — suppression reads every row sharing a key and asks whether
        *any* was rejected, so a converged pair suppresses correctly without
        anything being deleted, and deleting is the direction that loses a
        curator's decision.
        """
        repaired = 0
        rekeyed = 0
        for run in self._store.list_runs():
            for work in self._store.list_candidate_works(run.id):
                title = clean_name(work.proposed_title)
                # `or None` rather than the cleaned string, because an artist that
                # cleans away is *unattributed* and the write path spells that
                # `None` — a repair storing `""` would put a value in the column
                # that no proposal could have written, and only this path could
                # ever produce it.
                artist = (clean_name(work.proposed_artist) or None) if work.proposed_artist else None
                # An empty title is left exactly as it is. `require_text` refuses
                # one on the way in, so a cleaning that emptied a title would be
                # a rule reaching too far, and overwriting the row would destroy
                # the evidence of it while making the row unreadable.
                if not title:
                    continue
                key = work_dedup_key(title=title, artist=artist)
                if title == work.proposed_title and artist == work.proposed_artist:
                    if key == work.work_dedup_key:
                        continue
                    store_write(self._store.update_candidate_work, replace(work, work_dedup_key=key))
                    rekeyed += 1
                    continue
                log.info(
                    "re-cleaned a stored title the citation rules now reach",
                    extra={
                        "event": "work.recleaned",
                        "candidate_work_id": work.id,
                        "run_id": run.id,
                        "work_title": title,
                        "rekeyed": key != work.work_dedup_key,
                    },
                )
                store_write(
                    self._store.update_candidate_work,
                    replace(work, proposed_title=title, proposed_artist=artist, work_dedup_key=key),
                )
                repaired += 1
        if repaired:
            # At WARNING because a repair that fires long after the rule changed
            # means rows sat in front of a curator carrying markup, and the count
            # is the size of what they were shown.
            log.warning(
                "Re-cleaned %d stored title(s) whose citation markup the current rules remove; "
                "their work identities were recomputed to match.",
                repaired,
                extra={"event": "works.recleaned", "works_recleaned": repaired},
            )
        if rekeyed:
            # Apart from the count above, and at INFO, because nothing a curator
            # saw was wrong: the rule that derives the key changed, and these rows
            # now carry the key that rule gives.
            log.info(
                "Re-keyed %d stored work(s) whose identity the current rules derive differently.",
                rekeyed,
                extra={"event": "works.rekeyed", "works_rekeyed": rekeyed},
            )

    # -- reads: proposed works ------------------------------------------------

    def get_candidate_work(self, candidate_work_id: str) -> CandidateWork:
        """Return one proposed work, or refuse if there is no such id."""
        work = self._store.get_candidate_work(candidate_work_id)
        if work is None:
            raise NotFound(f"No candidate work with id {candidate_work_id!r} exists.")
        return work

    def get_candidate_image(self, candidate_image_id: str) -> CandidateImage:
        """Return one image instance, or refuse if there is no such id.

        Public for the same reason `get_candidate_work` is: a surface handed an
        instance id — the one on a review card's own controls — has to be able to
        read it back. It was private while the only callers were the writes below
        it, and a caller that could not reach it would have had to enumerate a
        work's instances and search for the id it was already holding.
        """
        image = self._store.get_candidate_image(candidate_image_id)
        if image is None:
            raise NotFound(f"No candidate image with id {candidate_image_id!r} exists.")
        return image

    def list_candidate_works(self, run_id: str) -> Sequence[CandidateWork]:
        """The works a run proposed."""
        self.get_run(run_id)
        return self._store.list_candidate_works(run_id)

    def rejected_works(self, limit: int) -> Sequence[CandidateWork]:
        """The works the curator turned down, newest first, each once, at most `limit`."""
        return self._store.list_rejected_works(limit)

    def is_work_suppressed(self, work_dedup_key: str) -> bool:
        """Whether this work has already been proposed and declined.

        Work-scoped suppression, and only work-scoped: rejecting an *image* uses
        a different key entirely, so turning down a scan of a painting the
        curator wants leaves the painting eligible.
        """
        return any(
            work.verdict is Verdict.REJECTED
            for work in self._store.list_candidate_works_by_dedup_key(require_text(work_dedup_key, field="work_dedup_key"))
        )

    def held_artwork_id(self, work: CandidateWork) -> str | None:
        """The catalogue artwork this work already is: by its item, through an earlier proposal, or by its title and maker.

        **A run can propose a work the library already holds**: `propose_work`
        refuses only a suppressed work, one the curator rejected, and nothing
        excludes one they accepted. The review card says so and leads with opening
        the held artwork, since accepting again would mint a second artwork for
        the same painting. Sonarr's *Already in your library* on an Add New
        result is the model; Arrt keeps a quieter *Accept anyway* beside it,
        for the key collisions described below.

        An earlier proposal is found by the same identity `is_work_suppressed`
        uses, `work_dedup_key`, normalised title and artist, and it inherits that
        key's limits: two works sharing a title and an artist ("Composition",
        "Untitled") read as one. **A work that came any other way was never
        proposed**, so the catalogue itself is asked too
        (`CatalogueService.held_as`), which says nothing of a title that names
        nothing. Two different items are two works, whatever they are called. An
        archived artwork still counts, since archiving is reversible and the
        painting is still catalogued.
        """
        # `artwork_id` alone, not also the verdict: only acceptance writes one, and
        # a work holding one under any other verdict is a state this model cannot
        # produce (`ResolutionOutcome`), so a verdict check here could never decide.
        # A work that is itself an artwork is the acquisition, not a duplicate of
        # one: after "Accept anyway", the first card must not point at the second.
        if work.artwork_id is not None:
            return None
        for other in self._store.list_candidate_works_by_dedup_key(work.work_dedup_key):
            if other.id != work.id and other.artwork_id is not None and self._may_be(work, other.artwork_id):
                return other.artwork_id
        return self._catalogue.held_as(title=work.proposed_title, artist=work.proposed_artist, qid=work.wikidata_qid)

    def _may_be(self, work: CandidateWork, artwork_id: str) -> bool:
        """Whether nothing says these are two works: two works by one artist can share a title, and two items never are one."""
        held = self._catalogue.get_artwork(artwork_id).artwork.wikidata_qid
        return None in (held, work.wikidata_qid) or held == work.wikidata_qid

    # -- writes: proposed works -----------------------------------------------

    def propose_work(
        self,
        *,
        run_id: str,
        proposed_title: str,
        rationale: str,
        proposed_artist: str | None = None,
        reconsider: bool = False,
        source_confirmed: bool | None = None,
    ) -> CandidateWork:
        """Record a work phase 1 proposed, unless the curator has already declined it.

        `rationale` is required because a review card that cannot say *why* this
        work matched the intent asks the curator to judge a bare title.
        `source_confirmed` is whether a source phase 1 was given names it, or
        `None` where it was given none (`CandidateWork.confirmation`).

        Suppression is refused rather than silently skipped, and `reconsider`
        exists because the rule is "unless the curator explicitly reconsiders it"
        — a decision they are allowed to revisit, but never by accident.

        The work's identity (`work_dedup_key`) is derived here from the title and
        artist as stored, never taken from the caller: the startup repair
        re-derives every row's key from those two and rewrites one that differs,
        so a key a caller chose would suppress until the next start and then be
        replaced.
        """
        title = require_text(proposed_title, field="proposed_title")
        key = work_dedup_key(title=title, artist=proposed_artist)
        with self._store.transaction():
            # Kind before status: a resolve run is never in `resolving_works`, so
            # the status refusal would reach it first and answer a question it did
            # not ask — and this guard would be a branch nothing could enter.
            kind = self.get_run(run_id).kind
            if kind is not RunKind.DISCOVERY:
                raise ServiceError(
                    f"Get {run_id!r} has kind {kind}, whose works were named before it started; "
                    "only a Get of kind discovery proposes works."
                )
            self._require_status(run_id, RunStatus.RESOLVING_WORKS, doing="propose works")
            if not reconsider and self.is_work_suppressed(key):
                raise ServiceError(
                    f"{proposed_title!r} has already been proposed and rejected. "
                    "Pass reconsider=True to propose it again deliberately."
                )
            work = CandidateWork(
                id=self._mint_id(),
                discovery_run_id=run_id,
                proposed_title=title,
                rationale=require_text(rationale, field="rationale"),
                work_dedup_key=key,
                proposed_artist=proposed_artist,
                source_confirmed=source_confirmed,
            )
            store_write(self._store.add_candidate_work, work)
        return work

    def confirm_work(self, candidate_work_id: str) -> None:
        """Record that a source names a proposed work, met after the work was stored.

        A gallery's own page is read once the works phase 1 named are kept, so a
        gallery that is slow, or a server stopped while it is asked, costs none of
        them.
        """
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            if work.provenance is WorkProvenance.PROPOSED and work.source_confirmed is not True:
                store_write(self._store.update_candidate_work, replace(work, source_confirmed=True))

    def offer_work(
        self,
        *,
        run_id: str,
        title: str,
        artist: str | None,
        rationale: str,
        offered_for_artist: str,
        offered_artist_matched: int,
        offered_by: str,
    ) -> CandidateWork | None:
        """Record a work the collection offered, or `None` if it should not be shown.

        The counterpart to `propose_work`, and separate from it in three ways that
        each matter. It writes `OFFERED`, so no surface has to infer provenance
        from which code path made the row. It runs while the run is *resolving
        images* rather than works, because an offer supplements what phase 2 could
        not confirm and cannot be made before there is something to supplement.
        And it declines rather than raising, because a supplement meeting a work
        the curator already declined is an ordinary event on a path with nobody to
        report to — phase 2 runs on a worker — while `propose_work` refuses loudly
        because a caller naming a suppressed work has made a mistake.

        Two reasons to decline, and both are silent by design. A **suppressed**
        work is one the curator rejected in an earlier run, and constraint 7's
        whole point is that it does not come back. A work **already in this run**
        is one phase 1 named: offering it a second time would put the same
        painting on two cards, one of them labelled as though the collection
        volunteered it, which is precisely the merge `product-brief.md` forbids.

        Both are judged by the work's identity, derived here from the title and
        artist as stored, as `propose_work` derives it.
        """
        stored_title = require_text(title, field="title")
        key = work_dedup_key(title=stored_title, artist=artist)
        with self._store.transaction():
            kind = self.get_run(run_id).kind
            if kind is not RunKind.DISCOVERY:
                raise ServiceError(
                    f"Get {run_id!r} has kind {kind}, whose works were named before it started; "
                    "only a Get of kind discovery is offered works."
                )
            self._require_status(run_id, RunStatus.RESOLVING_IMAGES, doing="offer works")
            if self.is_work_suppressed(key):
                log.info(
                    "not offering a work the curator has already rejected",
                    extra={"event": "work.suppressed", "work_title": title},
                )
                return None
            if any(held.work_dedup_key == key for held in self._store.list_candidate_works(run_id)):
                log.info(
                    "not offering a work this run already carries",
                    extra={"event": "work.already_present", "work_title": title},
                )
                return None
            work = CandidateWork(
                id=self._mint_id(),
                discovery_run_id=run_id,
                proposed_title=stored_title,
                rationale=require_text(rationale, field="rationale"),
                work_dedup_key=key,
                provenance=WorkProvenance.OFFERED,
                proposed_artist=artist,
                # Required rather than optional, because an offered work that
                # cannot say which query produced it is one the review surface
                # cannot place in a group — and `product-brief.md` requires it to
                # be placed. Every caller has both to hand: they are what the
                # browse returned.
                offered_for_artist=require_text(offered_for_artist, field="offered_for_artist"),
                offered_artist_matched=offered_artist_matched,
                offered_by=require_text(offered_by, field="offered_by"),
            )
            store_write(self._store.add_candidate_work, work)
        return work

    def set_verdict(
        self, candidate_work_id: str, verdict: Verdict | str, *, reason: str | None = None, image_id: str | None = None
    ) -> VerdictOutcome:
        """Record the curator's decision about a work: accepted or rejected.

        `image_id` is the scan to accept it on; left out, it is the one on offer. It is
        chosen and the work accepted in one act, so until the verdict comes nothing on
        record says that a person chose it.

        **`wanted` is refused here on purpose**, and the refusal names `want`,
        which is its one way in. `want` is where a scan being turned down on the
        way is suppressed in the same transaction, so a work the curator wants
        because its scan was not good enough can never reach that verdict with
        the scan still offerable to a re-search.

        The constraint is on the target value only, never on the source state:
        this is available from `wanted` too, because a curator must never be
        blocked waiting for a background job to finish.
        """
        target = require_member(verdict, enum=Verdict, field="verdict")
        if target is Verdict.WANTED:
            raise ServiceError(
                "A verdict of 'wanted' is set by want, not by set_verdict. Use want, naming the scan being turned "
                "down if there is one, so that scan is suppressed and a re-search cannot return it."
            )
        if target is Verdict.PENDING:
            raise ServiceError("'pending' is where a work starts, not a decision. Valid verdicts are: accepted, rejected.")

        if image_id is not None and target is not Verdict.ACCEPTED:
            raise ServiceError("A scan is named only for a work being accepted. Leave image_id out to turn the work down.")

        # One verdict is one act: the work, the artwork it mints and the history
        # line all carry this instant.
        at = self._now()
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            if work.verdict.is_terminal:
                raise ServiceError(f"Candidate work {candidate_work_id!r} was already {work.verdict}, and that is final.")
            if target is Verdict.ACCEPTED:
                if image_id is not None:
                    self._choose(image_id, of=work)
                return self._accepted(work, at=at)
            rejected = replace(work, verdict=target, rejected_reason=reason, decided_at=at)
            store_write(self._store.update_candidate_work, rejected)
            # A turned-down candidate never became a work, so the event names it
            # by its candidate id and its title rather than by a work id.
            self._catalogue.record_event(
                EventKind.REJECTED,
                run_id=work.discovery_run_id,
                detail={"title": work.proposed_title, "candidate_work_id": work.id},
                at=at,
            )
            observe_artist(self._store, work.proposed_artist, at=at, mint_id=self._mint_id)
        return VerdictOutcome(work=rejected)

    def keep(self, candidate_work_id: str) -> CandidateWork:
        """Record that the curator wants this work on sight, and accept it now if a search has already settled it.

        Pressing *keep* on a work a Get is still looking for, or one waiting in To
        review, is one more thing said about that work rather than a second work:
        the first is accepted when its search settles, and the second at once
        where the scan on offer is one a search would have kept. **A scan turned
        down earlier does not hold it back here**, as it does in
        `record_resolution`: the curator is asking now, with the scan on offer in
        front of them. A decided work is returned as it stands.

        **A scan they chose is the one it is accepted on**, whatever it shows and however
        large it is: choosing it and keeping the work are both their acts. **Where a search
        chose the scan on offer, it is not known to show the picture they pressed and
        another is, that one is taken**: the press is on the picture, and says which
        scan was meant more surely than a search that ran before scans were compared.

        **Pressed while the work is being looked for again, why it waits is what the last
        finished search made of it**, as for any work asked to be kept before that: it is
        what stands if this one never finishes, and is written over when it does.

        **Pressed once that search could not ask some museum about it**, while it goes on
        with other works, the work is told of that as if it had been asked for before
        (`keep_not_asked`): nothing else would come back to it.
        """
        at = self._now()
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            if work.verdict.is_terminal:
                return work
            asked = replace(work, keep=True)
            if work.resolution_status is ResolutionStatus.PENDING:
                if work.not_asked_of and not work.keep:
                    asked = self._told_not_asked(asked, at)
            else:
                held = self._store.list_candidate_images(work.id)
                on_offer = next((image for image in held if image.is_selected and image.rejected_at is None), None)
                if on_offer is None or not (on_offer.selected_by_person or on_offer.shows_picture):
                    best = selection.best(held, profile=self._profile, precedence=self.precedence)
                    on_offer = best if best is not None and best.shows_picture else on_offer
                because = self._not_kept_because(asked, on_offer, held)
                self._log_settled(asked, because)
                if because is None:
                    if on_offer is not None and not on_offer.is_selected:
                        self._select(on_offer, by_person=False)
                    return self._accepted(asked, at=at).work
                asked = replace(asked, not_kept_because=because)
            store_write(self._store.update_candidate_work, asked)
        return asked

    def keep_not_asked(
        self, candidate_work_id: str, *, sources: Sequence[str] = (), retry_after: timedelta | None = None
    ) -> None:
        """Record which `sources` could not be asked about a work, and where it was asked to be kept, what is told of it.

        Being unable to ask says nothing about a work, so it stays unsettled and is asked
        again. One nobody asked to keep is told nothing, and what is recorded is there for
        a *Keep* pressed later. A work that was promised is the exception, because its
        curator was told it would be there: they are told that these could not be asked.

        **It is searched for again by itself** at the time recorded here, a few times
        (`ASKED_AGAIN_AFTER`), and never sooner than `retry_after`, the longest any
        of them asked to be left alone. With no source to name there is nobody to
        ask again, and nothing is promised; nor where the curator cancelled this
        search while it was going on.
        """
        now = self._now()
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            if work.verdict.is_terminal or work.resolution_status is not ResolutionStatus.PENDING:
                return
            until = None if retry_after is None else now + retry_after
            work = replace(work, not_asked_of=tuple(sources), left_alone_until=until)
            store_write(self._store.update_candidate_work, self._told_not_asked(work, now) if work.keep else work)

    def _told_not_asked(self, work: CandidateWork, now: datetime) -> CandidateWork:
        """A kept work whose search could not ask `not_asked_of`, with what its curator is told and when it is asked again."""
        taken_back = self._searches_of(work)[-1].status is RunStatus.CANCELLED
        due = self._next_search(work, now) if work.not_asked_of and not taken_back else None
        told = replace(work, not_kept_because=NotKept.NOT_ASKED, search_due_at=due)
        log.info(
            "a museum could not be asked about a work asked to be kept",
            extra={
                "event": "keep.not_asked",
                "work_title": told.proposed_title,
                "sources": list(told.not_asked_of),
                "asked_again_at": None if told.asked_again_at is None else told.asked_again_at.isoformat(),
                "times_asked_again": told.times_asked_again,
            },
        )
        return told

    def _next_search(self, work: CandidateWork, now: datetime) -> datetime | None:
        """When a work is searched for again by itself, or None where it has been as often as it will be."""
        if work.times_asked_again >= len(ASKED_AGAIN_AFTER):
            return None
        due = max(now + ASKED_AGAIN_AFTER[work.times_asked_again], work.left_alone_until or now)
        return due if due - now <= LONGEST_PROMISE else None

    def keep_searched_again(self, candidate_work_ids: Iterable[str], *, why: SearchedAgain) -> None:
        """Record that a new search of these works has begun, so no page goes on promising the one before it."""
        with self._store.transaction():
            for work_id in candidate_work_ids:
                work = self.get_candidate_work(work_id)
                tried = {
                    SearchedAgain.ASKED_FOR: 0,
                    SearchedAgain.DUE: work.times_asked_again + 1,
                    SearchedAgain.AT_START: work.times_asked_again,
                }[why]
                begun = replace(work, search_due_at=None, left_alone_until=None, times_asked_again=tried)
                if not work.keep:
                    # Told to nobody, so it is not what a Keep pressed during this search is told.
                    begun = replace(begun, not_asked_of=())
                if begun != work:
                    store_write(self._store.update_candidate_work, begun)

    def promise_no_search(self) -> None:
        """Take back every promise to search again, on a server with no source to ask any more.

        The works are owed their search still, and the next start with a source makes it or
        promises it again (`promise_those_left_alone`).
        """
        with self._store.transaction():
            for work in self._store.list_kept_works_pending():
                if work.search_due_at is not None:
                    store_write(self._store.update_candidate_work, replace(work, search_due_at=None))

    def promise_those_left_alone(self) -> None:
        """Promise a search to each kept work a start does not make one for, once the museum's own wait is over.

        For one with a time already told, that stands. One whose wait is longer than a page
        can promise is left to the person, as it was told.
        """
        now = self._now()
        with self._store.transaction():
            for work_ids in self._unsettled(lambda work: work.search_due_at is None and _is_left_alone(work, now)).values():
                for work_id in work_ids:
                    work = self.get_candidate_work(work_id)
                    if work.left_alone_until is not None and work.left_alone_until - now <= LONGEST_PROMISE:
                        store_write(self._store.update_candidate_work, replace(work, search_due_at=work.left_alone_until))

    # -- reads and writes: image instances ------------------------------------

    def list_candidate_images(self, candidate_work_id: str) -> Sequence[CandidateImage]:
        """Every instance found for this work, in the store's ranking.

        *Every* one, unlike the review card built from it, which is capped —
        callers that show these to a person are responsible for saying what they
        left out.

        The selected instance leads where one exists. A work whose scans are all
        below the quality minimum or all turned down has no selection, and then the leading
        row is simply the highest-ranked, which may be a scan already refused.
        `is_selected` is what distinguishes them; position is not.

        Losing instances are kept rather than deleted: they are the alternates a
        review card offers, they make an over-eager merge inspectable, and on
        acceptance they become the work's non-primary sources.
        """
        self.get_candidate_work(candidate_work_id)
        return self._store.list_candidate_images(candidate_work_id)

    def one_act(self) -> AbstractContextManager[None]:
        """Everything recorded inside is written together, or none of it.

        What a search makes of a work is one act: its scans and what they settle. A search
        that dies between two of them would otherwise leave a work that holds a good scan
        and still says that nothing was found, which no later search is owed.
        """
        return self._store.transaction()

    def once_written(self, then: Callable[[], None]) -> None:
        """Do this when the act under way is written, and never where it is undone; at once outside one."""
        self._store.after_commit(then)

    def record_image(
        self,
        *,
        candidate_work_id: str,
        url: str,
        provider: str,
        source_class: SourceClass,
        acquisition_method: AcquisitionMethod,
        confidence: float,
        preview_url: str | None = None,
        preview_path: str | None = None,
        estimated_width: int | None = None,
        estimated_height: int | None = None,
        rights_status: RightsStatus | None = None,
        quality_score: float | None = None,
        selection_rationale: str | None = None,
        facts: RecordFacts | None = None,
        shows_picture: bool | None = None,
    ) -> CandidateImage | None:
        """Record one image instance found for a work, or decline to.

        `None` means nothing was written and nothing is wrong: the work's
        curator has already decided it, so its instances are closed. Every other
        path returns the instance the work now holds for that URL.

        The first surviving instance a work has becomes its selection, so a work
        with instances is never selectionless; a later choice moves the selection
        rather than adding a second one.

        **Unless it is below the quality minimum**, which is never selected
        without a curator asking for it by name. Such an instance is still
        recorded, still offered as an alternate, and still carries its size — a
        work whose every instance is below the minimum simply holds
        no selection, and is reported `unresolved` rather than putting a postage
        stamp on the wall on nobody's authority.

        **A URL the work already holds returns the instance already held**, and
        writes nothing but what a comparison has now said of a scan never compared
        before. A rejection is a fact about the scan at that address, not
        about the row that happens to carry it, so a second row for the same URL
        would come back with a null `rejected_at` and be handed straight back to
        the curator who turned it down — suppression lasting only until something
        searched again. Searching again is exactly what a re-search does, and a
        provider re-offering the same URL is the normal case rather than the
        exotic one.
        """
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            found_at = require_text(url, field="url")
            if work.verdict.is_terminal:
                # A decided work's images are no longer under review — the same
                # ground `reject_image` refuses on. On an accepted work they
                # became catalogue `Source`s at acceptance, and nothing promotes
                # a row added afterwards, so it would be reachable from no
                # surface at all. Declined rather than raised, because the caller
                # that reaches this is a re-search whose subject the curator
                # decided while it was searching — an ordinary race, not a fault,
                # and this is the write that makes losing it harmless.
                log.info(
                    "not recording an instance for %r: the curator decided it while the search was running",
                    work.proposed_title,
                    extra={"event": "image.work_decided", "verdict": str(work.verdict)},
                )
                return None
            held = self._store.list_candidate_images(work.id)
            already = next((instance for instance in held if instance.url == found_at), None)
            if already is not None:
                log.info(
                    "an instance of %r was offered again at a URL the work already holds; keeping the one on record",
                    work.proposed_title,
                    extra={"event": "image.already_held", "rejected": already.rejected_at is not None},
                )
                return self._compared(already, shows_picture=shows_picture)
            image = CandidateImage(
                id=self._mint_id(),
                candidate_work_id=work.id,
                url=found_at,
                provider=require_text(provider, field="provider"),
                source_class=require_member(source_class, enum=SourceClass, field="source_class"),
                acquisition_method=require_member(acquisition_method, enum=AcquisitionMethod, field="acquisition_method"),
                confidence=confidence,
                is_selected=False,
                preview_url=preview_url,
                preview_path=None if preview_path is None else relative_path(preview_path, field="preview_path"),
                estimated_width=estimated_width,
                estimated_height=estimated_height,
                rights_status=(
                    None if rights_status is None else require_member(rights_status, enum=RightsStatus, field="rights_status")
                ),
                quality_score=quality_score,
                selection_rationale=selection_rationale,
                facts=facts,
                shows_picture=shows_picture,
            )
            # Decided from the built row rather than from the arguments, so the
            # minimum is judged against exactly the dimensions being stored.
            claimed = not any(other.is_selected for other in held) and not self._below_minimum(image)
            image = replace(image, is_selected=claimed)
            store_write(self._store.add_candidate_image, image)
        return image

    def select_image(self, candidate_image_id: str, *, rationale: str | None = None) -> CandidateImage:
        """Make this instance the one that represents its work, and the only one, because a person chose it.

        What a person chooses stays on offer until they choose another, turn it down
        or say that they want a better one (`CandidateImage.selected_by_person`).

        A rejected instance is refused: it is excluded from re-selection for this
        work, which is what "the curator turned this scan down" has to mean for
        the rejection to survive the next re-search.
        """
        with self._store.transaction():
            return self._choose(candidate_image_id, rationale=rationale)

    def _choose(
        self, candidate_image_id: str, *, of: CandidateWork | None = None, rationale: str | None = None
    ) -> CandidateImage:
        """A person's choice of a scan, inside the caller's transaction; `of` is the work it has to be a scan of."""
        image = self.get_candidate_image(candidate_image_id)
        if of is not None and image.candidate_work_id != of.id:
            raise ServiceError(f"Image {candidate_image_id!r} is not a scan of {of.proposed_title!r}. Look at the work again.")
        if image.rejected_at is not None:
            raise ServiceError(f"Image {candidate_image_id!r} was rejected for this work, so it cannot be selected again.")
        return self._select(image, by_person=True, rationale=rationale)

    def record_comparison(self, candidate_image_id: str, *, shows_picture: bool) -> CandidateImage:
        """Record whether a scan on record shows the picture its work's page showed, if nothing has said so before.

        For the scans a search recorded before scans were compared. Allowed on a
        decided work, as `repoint_preview` is: it says what a scan shows, and
        changes nothing a curator decided.
        """
        with self._store.transaction():
            return self._compared(self.get_candidate_image(candidate_image_id), shows_picture=shows_picture)

    def repoint_preview(self, candidate_image_id: str, path: str) -> CandidateImage:
        """Point one row's `preview_path` at where its picture is now kept.

        The picture store's import is the caller: a picture moved from the old
        preview directory into the store keeps its row, and only the path the row
        records changes. Allowed on a decided work, unlike every review act,
        because it changes where a file is, not anything a curator decided.
        Pointing a row where it already points writes nothing.
        """
        moved_to = relative_path(path, field="preview_path")
        with self._store.transaction():
            image = self.get_candidate_image(candidate_image_id)
            if image.preview_path == moved_to:
                return image
            moved = replace(image, preview_path=moved_to)
            store_write(self._store.update_candidate_image, moved)
        return moved

    def set_wikidata_item(self, candidate_work_id: str, qid: str) -> CandidateWork:
        """Record the Wikidata item the curator picked for a work still under review.

        The curator's pick, never a match: `data-model.md` § Registry identity
        forbids matching a work by title, and the QID set here becomes the
        artwork's at acceptance, recorded as the curator's (`_accept`). A re-search
        then asks Commons by it. Refused on a decided work, whose identity is the
        catalogue's to change now (`IdentityService.set_work_identity`).
        """
        checked = checked_qid(qid)
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            if work.verdict.is_terminal:
                raise ServiceError(
                    f"Candidate work {candidate_work_id!r} was already {work.verdict}; "
                    "an accepted work's Wikidata item is changed on its Work page."
                )
            picked = replace(work, wikidata_qid=checked)
            store_write(self._store.update_candidate_work, picked)
        log.info(
            "a wanted work's Wikidata item was picked",
            extra={"event": "wanted.item_picked", "work_id": candidate_work_id, "qid": checked},
        )
        return picked

    def want(self, candidate_work_id: str, *, turning_down: str | None = None) -> CandidateWork:
        """Record that the curator wants this work and holds no scan of it they would accept.

        The one way into `wanted`. It covers both reasons a work is wanted — the
        scan on offer was not good enough, or none was found — because they are
        one wish; which it was is read from the work's instances afterwards, never
        stored.

        **`turning_down` names a scan of this work to turn down on the way**, and
        then this suppresses it and fills the vacancy exactly as `reject_image`
        describes, in the same transaction as the verdict. Without it nothing is
        suppressed: wanting a work is not a judgement about any scan, and a scan
        the curator never turned down must stay offerable to the re-search that
        looks for one. Turning a scan down is still the only way to suppress one.

        **A scan they had chosen is no longer their choice**, since they now say that they
        would accept none of these: it stays on offer as a search's would, and the
        re-search may choose another over it.

        Allowed on any work not yet decided, pending or already wanted, whatever
        it holds; refused on an accepted or rejected work, whose verdict is final.
        Wanting a work already wanted, naming no scan, changes nothing.
        """
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            if work.verdict.is_terminal:
                raise ServiceError(f"Candidate work {work.id!r} was already {work.verdict}, and that is final.")
            if turning_down is not None:
                image = self.get_candidate_image(turning_down)
                if image.candidate_work_id != work.id:
                    raise ServiceError(
                        f"Image {turning_down!r} was found for a different work, not {work.proposed_title!r}, "
                        "so it cannot be turned down for this one."
                    )
                self._turn_down(image, work)
            for held in self._store.list_candidate_images(work.id):
                if held.is_selected and held.selected_by_person:
                    store_write(self._store.update_candidate_image, replace(held, selected_by_person=False))
            wanted = replace(work, verdict=Verdict.WANTED)
            store_write(self._store.update_candidate_work, wanted)
        return wanted

    def reject_image(self, candidate_image_id: str) -> CandidateWork:
        """Turn down one scan of a work. Returns the work as it now stands.

        **What else happens depends on which scan it was.** The scan on offer —
        the one a verdict would accept on — is the curator saying this one is not
        good enough, so the work becomes `wanted`, through `want`. An alternate is
        only turned down: the scan on offer stands, the verdict is unchanged, and
        nothing has asked for a better one, because a curator who turned down a
        poor alternate under a scan they like has not.

        Either way the scan is suppressed for this work, so no re-search can hand
        it back, and the work keeps its dedup key unsuppressed, because only the
        scan was turned down.
        """
        with self._store.transaction():
            image = self.get_candidate_image(candidate_image_id)
            work = self.get_candidate_work(image.candidate_work_id)
            # Checked before choosing a path, so a refusal reads the same whichever
            # scan it was: a decided work says its scans are closed.
            self._require_turnable(image, work)
            if image.is_selected:
                return self.want(work.id, turning_down=image.id)
            self._turn_down(image, work)
        return work

    def _turn_down(self, image: CandidateImage, work: CandidateWork) -> None:
        """Suppress one scan for its work, and fill the selection if that left it empty.

        Inside the caller's transaction. If the scan turned down was the one
        representing the work, the selection falls through to the next survivor,
        so a work is never left representing itself by an image its curator turned
        down. If it was an alternate, the standing selection is left exactly where
        it was. If nothing survives, the work holds no selection and re-enters
        phase 2 rather than sitting there.
        """
        self._require_turnable(image, work)
        store_write(
            self._store.update_candidate_image,
            replace(image, is_selected=False, rejected_at=self._now()),
        )
        # Only a vacancy is filled. Rejecting an alternate while the instance
        # actually on offer still stands must not move the selection — a curator
        # who chose the canonical instance did not ask for that, and the move
        # would be silent.
        survivors = self._store.list_candidate_images(work.id)
        if not any(other.is_selected for other in survivors):
            replacement = selection.best(survivors, profile=self._profile, precedence=self.precedence)
            if replacement is not None:
                self._select(replacement, by_person=False)

    @staticmethod
    def _require_turnable(image: CandidateImage, work: CandidateWork) -> None:
        """Refuse to turn down a scan already turned down, or one whose work is decided."""
        if image.rejected_at is not None:
            raise ServiceError(f"Image {image.id!r} was already rejected for this work.")
        if work.verdict.is_terminal:
            raise ServiceError(
                f"Candidate work {work.id!r} was already {work.verdict}, so its images are no longer under review."
            )

    def wanted_qids(self) -> frozenset[str]:
        """The Wikidata items wanted works name, so a page listing registry works can mark them *Wanted*.

        Only a wanted work matched to an item names one; a work wanted with no
        item cannot be told apart from any other registry work, so it marks
        nothing.
        """
        return frozenset(work.wikidata_qid for work in self._store.list_wanted_works() if work.wikidata_qid)

    def list_wanted(self) -> Sequence[WantedWork]:
        """Every wanted work across runs, newest run first, each with how many scans were turned down.

        The read behind Wanted. Newest first by the run that proposed
        the work, since the verdict carries no moment of its own; by title within
        a run. `scans_turned_down` is counted from the work's instances, which is
        what tells "wanted because its scan was turned down" from "wanted because
        none was found" without a second stored fact that could disagree.
        """
        works = self._store.list_wanted_works()
        started = {run_id: self.get_run(run_id).started_at for run_id in dict.fromkeys(work.discovery_run_id for work in works)}
        ordered = sorted(works, key=lambda work: started[work.discovery_run_id], reverse=True)
        return [
            WantedWork(
                work=work,
                scans_turned_down=sum(1 for image in self._store.list_candidate_images(work.id) if image.rejected_at is not None),
            )
            for work in ordered
        ]

    def record_resolution(
        self, candidate_work_id: str, *, refusals: frozenset[UnresolvedReason] = frozenset(), named: bool = False
    ) -> ResolutionOutcome:
        """Close a resolution attempt for one work, from the instances it now holds.

        The outcome is read from the work's instances rather than asserted by the
        caller, so "resolved" cannot disagree with whether anything is actually
        there. A work with any surviving instance is resolved and returns to
        review; a work whose instances are all rejected — or which never had any
        — is `unresolved`, which is a reportable outcome and not an absent row.

        `refusals` is the one thing the store cannot see for itself: a result the
        search discarded never became a row, so which gate refused it is
        unrecoverable here and travels in from the attempt that made the
        judgement. It is evidence, not an assertion of the outcome — the status
        and the reason are both still derived below, and a caller cannot declare
        a work resolved or name a reason the rows contradict.

        A terminal verdict is never overwritten. The curator may have accepted or
        rejected the work while the attempt was running, and only their verdict
        is authoritative; the result is then reported and not applied.

        **A work the curator asked to keep is accepted here, in the same
        transaction**, when the scan chosen is one to be sure of
        (`_not_kept_because`), so no crash can fall between a work being found
        and being kept. Otherwise it waits in New arrivals saying why. It waits too
        where the curator has turned a scan of it down: they are choosing by eye,
        and the next scan is theirs to see.

        **A work that already waits for them with a scan to judge is not accepted here**
        (`is_theirs_to_judge`), however good a scan this search found: it is offered, and
        New arrivals may be holding their decision on another at this moment.

        **A scan the curator chose stays on offer**, whatever this search found, and is
        the one a work they asked to keep is accepted on. Wanting the work since then
        gave the choice up (`want`).

        **A record that names the work confirms it** (`names_the_work`,
        `CandidateWork.source_confirmed`), whatever phase 1's sources said, so no
        card says a work may not exist over a museum's own record of it. One the
        curator turned down counts: the scan was refused, and the record still
        names the work. So does one whose image had no size, which left no row
        here: `named` says the attempt met one.
        """
        at = self._now()
        with self._store.transaction():
            work = self.get_candidate_work(candidate_work_id)
            held = self._store.list_candidate_images(work.id)
            theirs = next((image for image in held if image.is_selected and image.selected_by_person), None)
            chosen = theirs or selection.best(held, profile=self._profile, precedence=self.precedence)
            status = ResolutionStatus.RESOLVED if chosen is not None else ResolutionStatus.UNRESOLVED
            reason = None if chosen is not None else self._unresolved_reason(held, refusals)
            if work.verdict.is_terminal:
                return ResolutionOutcome(work=work, resolution_status=status, selected=chosen, applied=False)
            if chosen is not None and not chosen.is_selected:
                self._select(chosen, by_person=False)
            settled = replace(
                work,
                resolution_status=status,
                unresolved_reason=reason,
                source_confirmed=(
                    True
                    if work.provenance is WorkProvenance.PROPOSED
                    and (
                        named
                        or any(
                            names_the_work(image.confidence, title=work.proposed_title, artist=work.proposed_artist)
                            for image in held
                        )
                    )
                    else work.source_confirmed
                ),
                # A wanted work returns to review once a scan is on offer, which
                # is what a re-search is for. It stays where it is when nothing was
                # found, which is what makes a dead end visible rather than a
                # silent no-op.
                verdict=Verdict.PENDING if chosen is not None else work.verdict,
                not_asked_of=(),
                search_due_at=None,
                left_alone_until=None,
                times_asked_again=0,
            )
            if work.keep:
                turned_down = theirs is None and any(image.rejected_at is not None for image in held)
                because = NotKept.TURNED_DOWN if turned_down else self._not_kept_because(settled, chosen, held)
                if because is None and self.is_theirs_to_judge(work):
                    because = NotKept.LOOKED_AGAIN
                self._log_settled(work, because)
                if because is None:
                    kept = self._accepted(settled, at=at).work
                    return ResolutionOutcome(work=kept, resolution_status=status, selected=chosen, applied=True)
                settled = replace(settled, not_kept_because=because)
            store_write(self._store.update_candidate_work, settled)
        return ResolutionOutcome(work=settled, resolution_status=status, selected=chosen, applied=True)

    def _unresolved_reason(self, held: Sequence[CandidateImage], refusals: frozenset[UnresolvedReason]) -> UnresolvedReason:
        """Which kind of nothing this work came back with.

        The rows the work already holds answer first, because a row on the card
        is further than a result that never became one. Those two cases are
        mutually exclusive rather than ordered: rejected instances are filtered
        out before the minimum applies, so surviving-but-unselectable means every
        survivor is below the minimum, and no survivors at all means the curator
        turned down everything there was.

        Only when the work holds no rows does what the search discarded decide
        it, and then the deepest gate any result reached wins — "the collection
        has it, too small for your wall" is something a curator can act on, and
        "some result did not match" is not. An attempt that refused nothing
        because the provider returned nothing lands on `NOT_HELD`, which is what
        happened: no record came back whose title matched.
        """
        if held:
            surviving = selection.surviving(held, precedence=self.precedence)
            return UnresolvedReason.BELOW_FLOOR if surviving else UnresolvedReason.ALL_REJECTED
        return max(refusals, key=lambda reason: reason.depth, default=UnresolvedReason.NOT_HELD)

    # -- internals ------------------------------------------------------------

    @staticmethod
    def is_theirs_to_judge(work: CandidateWork) -> bool:
        """Whether an earlier search left this work in New arrivals with a scan the curator can keep it on.

        Such a work has been put to them, and an answer they are giving is not on record
        until its Undo has run out. One nothing was found for has nothing to judge, one
        they want instead is given back to the searches.
        """
        has_a_scan = work.resolution_status is ResolutionStatus.RESOLVED or work.unresolved_reason is UnresolvedReason.BELOW_FLOOR
        return work.verdict is Verdict.PENDING and has_a_scan

    def _log_settled(self, work: CandidateWork, because: NotKept | None) -> None:
        """What became of a work somebody pressed *Keep* on, whichever came last: the press, or the search.

        Said once it is written, since the act it is part of may yet be undone.
        """
        said = "a work asked to be kept was accepted" if because is None else "a work asked to be kept waits for review"
        extra = {"event": "keep.settled", "work_title": work.proposed_title, "not_kept_because": because}
        self.once_written(lambda: log.info(said, extra=extra))

    def _not_kept_because(
        self, work: CandidateWork, chosen: CandidateImage | None, held: Sequence[CandidateImage]
    ) -> NotKept | None:
        """Why a work asked to be kept may not be accepted on this scan without its curator, or None to accept it.

        **Nothing is asked of a scan the curator chose**: they looked, and what follows
        stands in for looking.

        Stricter than a curator's own Accept in the three ways nobody is looking to
        judge: the match must be **confirmed**, title and artist both; the scan's
        size known and at the minimum; and the scan must **show the picture they
        pressed** (`CandidateImage.shows_picture`), since a detail of a painting is
        confirmed by title and maker as surely as the whole. `chosen` is the best the
        minimum allows, and a scan that shows the picture leads that ranking, so one
        that does not means none large enough does. A scan nobody could compare
        waits too: not knowing is not a match.

        **Where the best scan that shows the picture is only too small, that is the
        reason** (`small_copy`), whatever larger thing was found that is not it: the
        curator can see that scan and take it. Of small scans none of which is known
        to show the picture, it is that which is said, and not their size.

        A work the catalogue already holds waits as well, whatever the scan and
        whoever chose it: a curator may accept a second copy knowingly, and nothing
        else may.
        """
        if self._already_held(work):
            return NotKept.ALREADY_HELD
        if chosen is not None and chosen.selected_by_person:
            return None
        if self.small_copy(work, held) is not None:
            return NotKept.BELOW_MINIMUM
        if chosen is not None:
            return self._doubt_about(chosen)
        best = next(iter(selection.surviving(held, precedence=self.precedence)), None)
        if best is not None:
            return NotKept.NOT_COMPARED if best.shows_picture is None else NotKept.ANOTHER_PICTURE
        return _NOTHING_CHOSEN.get(work.unresolved_reason, NotKept.NOT_FOUND)

    def small_copy(self, work: CandidateWork, held: Sequence[CandidateImage]) -> CandidateImage | None:
        """The best copy of the picture pressed, where that is one below the minimum, or None.

        A larger scan that nobody could compare may be the picture, so with one of those the
        small one is not known to be the best there is.
        """
        surviving = selection.surviving(held, precedence=self.precedence)
        if any(image.shows_picture is not False and not self._below_minimum(image) for image in surviving):
            return None
        return next(
            (image for image in surviving if self.shows_what_was_pressed(work, url=image.url, shows_picture=image.shows_picture)),
            None,
        )

    def shows_what_was_pressed(self, work: CandidateWork, *, url: str, shows_picture: bool | None) -> bool:
        """Whether the scan at `url` is a copy of the picture on the work's page, for somebody who can look at it.

        **The very file the page showed is one** though nothing could be compared, as where
        the recorded size is another's: whether it shows the whole of the work is then not
        known, so it is never taken unseen, and the person has seen it.
        """
        if shows_picture is not None:
            return shows_picture
        named = None if work.wikidata_qid is None else self._named_picture(work.wikidata_qid)
        return named is not None and is_file(url, named)

    def _doubt_about(self, chosen: CandidateImage) -> NotKept | None:
        """Why the scan chosen is not one to take unseen, or None where it is."""
        if chosen.confidence < CONFIDENT:
            return NotKept.DOUBTFUL_MATCH
        if chosen.estimated_width is None or chosen.estimated_height is None:
            return NotKept.SIZE_UNKNOWN
        if not chosen.shows_picture:
            return NotKept.NOT_COMPARED if chosen.shows_picture is None else NotKept.ANOTHER_PICTURE
        # Reachable only on a scan the curator selected in a release that did not
        # record that they had (`selected_by_person`): no search waives the minimum.
        return NotKept.BELOW_MINIMUM if self._below_minimum(chosen) else None

    def _already_held(self, work: CandidateWork) -> bool:
        """Whether the catalogue holds this work, as its review card would say."""
        return self.held_artwork_id(work) is not None

    def _accepted(self, work: CandidateWork, *, at: datetime) -> VerdictOutcome:
        """Accept a work inside the caller's transaction, with the history line and the taste an acceptance carries.

        The one acceptance: a curator's Accept and a work they asked to keep both
        come through here, so the two cannot differ in what they leave behind.

        **Taste learns from a kept work as from an accepted one.** What
        `observe_artist` counts is the curator's verdict on a painting, and
        choosing this painting to keep is that verdict, given earlier. What Arrt
        decided for them is only which scan of it is good enough, and taste says
        nothing of scans.
        """
        outcome = self._accept(work, at=at)
        detail: dict[str, object] = {"title": work.proposed_title, "candidate_work_id": work.id}
        if work.keep:
            detail["kept"] = True
        self._catalogue.record_event(
            EventKind.ACCEPTED, work_id=outcome.work.artwork_id, run_id=work.discovery_run_id, detail=detail, at=at
        )
        # In the verdict's transaction, so a verdict and the taste it
        # implies commit together or not at all.
        observe_artist(self._store, work.proposed_artist, at=at, mint_id=self._mint_id)
        return outcome

    def _accept(self, work: CandidateWork, *, at: datetime) -> VerdictOutcome:
        """Mint the artwork this candidate becomes, and promote its instances.

        Acceptance is the only way into the catalogue, and it is a promotion
        rather than a transformation: every instance becomes a source, the
        selected one primary and the rest retained as alternates. Keeping the
        losers is what makes re-acquisition survive an institution reorganising
        its site.

        A work nothing could be found for is refused. Constraint on presentation
        alone would not be enough — a work with no credible instance would mint an
        artwork with no source, and so nothing to acquire and no way to answer
        "can this be re-acquired from scratch".

        **A work with instances but no selection is refused too, and that is the
        minimum doing its job.** There are two ways to hold none: every instance
        rejected, and every instance below the quality minimum — `selection.best`
        declines the second, so nothing under the minimum is ever chosen without
        being asked for. Promoting anyway would mint an artwork whose sources are
        every one `is_primary=False`: no record of which scan produced the
        original, and a postage stamp on the wall chosen by nobody. The remedy is
        for the curator to choose an instance explicitly, which is exactly the
        decision the minimum exists to force.
        """
        # Asked of the images rather than of `resolution_status`, which answers a
        # different question: only a resolution attempt recomputes that column, so
        # turning down the last surviving instance leaves it reading `resolved`
        # until the next re-search. Accepting on it would mint a work whose sole
        # source is the scan its curator turned down — and with no primary source
        # naming which one produced the original, because the rejection stood the
        # selection down.
        images = self._store.list_candidate_images(work.id)
        if not [image for image in images if image.rejected_at is None]:
            cause = "every instance found for it has been rejected" if images else f"it is {work.resolution_status}"
            raise ServiceError(
                f"Candidate work {work.id!r}: {cause}, so there is no image to accept it on. "
                "Re-search it with resolve_images, or reject it."
            )
        # The second selectionless state, which the guard above does not cover:
        # instances survive, and every one of them is below the quality minimum, so
        # `selection.best` declined them all. Constraint 8 in `data-model.md` names
        # both exceptions; this is the one that reaches acceptance with sources to
        # promote and nothing to make primary.
        if not any(image.is_selected for image in images):
            # Derived from the data rather than asserted, exactly as the guard
            # above derives its own. The two situations reach this line and read
            # very differently to a curator: a work only ever found small, and one
            # whose good scan they turned down themselves — which is reachable
            # because `set_verdict` is deliberately allowed from `wanted`.
            # Telling the second that every scan found was too small contradicts
            # what they just did.
            cause = (
                "every scan found for it is below the size this deployment will show without being asked"
                if all(self._below_minimum(image) for image in images)
                else "the scans you have not turned down are all below that size, and the ones that cleared "
                "it you have already rejected"
            )
            raise ServiceError(
                f"Candidate work {work.id!r}: no instance is selected, because {cause}. Accepting now "
                "would record the work with no primary source and hang a scan nobody chose. Choose an "
                "instance explicitly, or reject the work."
            )
        # Resolved before the artwork is minted, because `add_artwork` refuses an
        # `artist_id` the catalogue does not hold — so the row has to exist first,
        # and both writes have to land inside the transaction this runs in.
        attributed = attribution.resolve(work.proposed_artist, self._catalogue.list_artists())
        minted: Artist | None = None
        if attributed.mint is not None:
            minted = self._catalogue.add_artist(name=attributed.mint)
        artist = attributed.matched if minted is None else minted
        # What the accepted instance's own record says, and no other instance's: a
        # museum's version of the same title is not this picture.
        chosen = next(image for image in images if image.is_selected)
        artwork = self._catalogue.add_artwork(
            title=work.proposed_title,
            artist_id=None if artist is None else artist.id,
            # The item the curator chose the work by. Works may share one (a
            # duplicate the Artist page shows as *Held ×2*), so nothing is refused.
            wikidata_qid=work.wikidata_qid,
            at=at,
        )
        for image in images:
            # A scan the curator turned down stays a candidate and is never
            # promoted: `Source` has no field to carry the rejection, so a promoted
            # one would come back as an ordinary alternate that retry_acquisition
            # and any better-image flow offer beside the real ones (constraint 7b).
            if image.rejected_at is not None:
                continue
            self._catalogue.add_source(
                artwork_id=artwork.id,
                url=image.url,
                provider=image.provider,
                source_class=image.source_class,
                acquisition_method=image.acquisition_method,
                # "We did not check" is not a value a source may carry: absence is
                # refused catalogue-side, and `unknown` is the honest reading of a
                # candidate that never established one.
                rights_status=image.rights_status if image.rights_status is not None else RightsStatus.UNKNOWN,
                is_primary=image.is_selected,
                confidence=image.confidence,
                selection_rationale=image.selection_rationale,
            )
        if chosen.facts is not None:
            self._catalogue.fill_work(artwork.id, chosen.facts, sources=[chosen.url], at=at)
            if artist is not None and chosen.confidence >= CONFIDENT:
                self._catalogue.fill_artist(artist.id, chosen.facts, at=at)
        accepted = replace(
            work,
            verdict=Verdict.ACCEPTED,
            artwork_id=artwork.id,
            decided_at=at,
            not_kept_because=None,
            not_asked_of=(),
            search_due_at=None,
            left_alone_until=None,
        )
        store_write(self._store.update_candidate_work, accepted)
        return VerdictOutcome(
            work=accepted,
            minted_artist=minted,
            # Only alongside a mint: a matched artist raised none by construction,
            # and reporting them on every acceptance would train a reader to skip
            # the sentence that matters.
            duplicate_candidates=attributed.near_misses if minted is not None else (),
        )

    def meets_quality_minimum(self, *, width: int | None, height: int | None) -> bool:
        """Whether an image this size could be selected without a curator asking.

        Public because the supplement has to answer it *before* writing anything.
        A work phase 1 named is worth showing whatever size the collection holds
        it at — it is the work that was asked for, and its small instance is
        recorded, labelled and offered. A work the collection merely *volunteered*
        is not: there are hundreds more behind it, and one that cannot go on the
        wall is padding a curator has to read past.

        The profile is the only thing that can answer this, and it lives here, so
        the question is asked here rather than a caller being handed the profile
        and trusted to apply the same rule. `False` for dimensions that are absent:
        an unsizeable record cannot be shown to clear anything.
        """
        if width is None or height is None:
            return False
        if self._profile is None:
            # No profile configured is no minimum stated — the same reading
            # `selection.best` takes, rather than this inventing one.
            return True
        return self._profile.judge(width=width, height=height) is Fit.MEETS_MINIMUM

    def _below_minimum(self, image: CandidateImage) -> bool:
        """Whether this instance is too small to be selected without being asked for.

        Answers `False` when no profile was configured, which is the same thing
        `selection.best` does with none: inventing a minimum here would withhold
        instances against a rule nobody wrote.
        """
        return self._profile is not None and selection.below_minimum(image, self._profile)

    def _compared(self, image: CandidateImage, *, shows_picture: bool | None) -> CandidateImage:
        """Record what a comparison said of a scan on record; what is already known of one is left as it is."""
        if shows_picture is None or image.shows_picture is not None:
            return image
        compared = replace(image, shows_picture=shows_picture)
        store_write(self._store.update_candidate_image, compared)
        return compared

    def _select(self, image: CandidateImage, *, by_person: bool, rationale: str | None = None) -> CandidateImage:
        """Make one instance the selected one, standing every other one down. `by_person` is whose choice it is."""
        for other in self._store.list_candidate_images(image.candidate_work_id):
            if other.is_selected and other.id != image.id:
                stood_down = replace(other, is_selected=False, selected_by_person=False)
                store_write(self._store.update_candidate_image, stood_down)
        chosen = replace(
            image, is_selected=True, selected_by_person=by_person, selection_rationale=rationale or image.selection_rationale
        )
        store_write(self._store.update_candidate_image, chosen)
        return chosen

    def _refuse_covered(self, works: Iterable[CandidateWork]) -> None:
        """Refuse works a live resolve run is already re-searching, naming them.

        Keying on "not terminal" is only safe because a crashed run is reconciled
        to `interrupted` at startup. Every other terminal state is written by the
        run's own process, so without that repair a crash would leave these ids
        refused forever — turning a double-spend guard into a permanent block.
        """
        busy = [work for work in works if self._live_coverage(work.id) is not None]
        if busy:
            titles = ", ".join(f"{work.proposed_title!r} ({work.id})" for work in busy)
            raise ServiceError(
                f"A re-search is already running for {titles}. Wait for it to finish, or cancel it — "
                "re-submitting would search twice for one result."
            )

    def _live_coverage(self, candidate_work_id: str) -> str | None:
        """The id of a resolve run still re-searching this work, if there is one."""
        for coverage in self._store.list_coverage_by_work(candidate_work_id):
            run = self._store.get_run(coverage.resolve_run_id)
            if run is not None and not run.status.is_terminal:
                return run.id
        return None

    def _works_of(self, run: DiscoveryRun) -> Sequence[CandidateWork]:
        """A run's works: what it proposed, or for a re-search, what it covers.

        The two relations are deliberately different. A work's
        `discovery_run_id` is its provenance and never changes; coverage records
        which run is re-searching it, which changes every time one does.
        """
        if run.kind is RunKind.RESOLVE:
            return [self.get_candidate_work(coverage.candidate_work_id) for coverage in self._store.list_coverage_by_run(run.id)]
        return self._store.list_candidate_works(run.id)

    def _record_started(self, run: DiscoveryRun, *, intent: str | None = None, works: int | None = None) -> None:
        """Write the history's line for a Get beginning, inside the transaction that begins it."""
        detail: dict[str, object] = {"run_kind": str(run.kind)}
        if intent is not None:
            detail["intent"] = intent
        if works is not None:
            detail["works"] = works
        self._catalogue.record_event(EventKind.GET_STARTED, run_id=run.id, detail=detail, at=run.started_at)

    def _record_ended(self, run: DiscoveryRun) -> None:
        """Write the history's line for a Get ending, however it ended, inside the transaction that ends it."""
        detail: dict[str, object] = {"run_kind": str(run.kind), "status": str(run.status)}
        if run.end_reason is not None:
            detail["reason"] = run.end_reason
        self._catalogue.record_event(EventKind.GET_FINISHED, run_id=run.id, detail=detail, at=run.completed_at)

    def _require_status(self, run_id: str, expected: RunStatus, *, doing: str) -> DiscoveryRun:
        """Refuse a transition the run is not standing on the edge of."""
        run = self.get_run(run_id)
        if run.status is not expected:
            raise ServiceError(f"Get {run_id!r} is {run.status}, so it cannot {doing}; that needs a Get in {expected}.")
        return run

    def _end_active(
        self,
        run_id: str,
        ending: RunStatus,
        *,
        doing: str,
        actual_cost_usd: Decimal | None,
        from_working: bool = False,
        reason: str | None = None,
    ) -> DiscoveryRun:
        """End a run that is still running. A finished run stays as it finished.

        `from_working` narrows the ending to the states a process actually holds.
        Breaking and being refused by the provider are both things that happen to
        a run *while it works*; offering them from `awaiting_approval` would leave
        two edges reachable that the state machine does not draw, and a state
        machine with edges nobody modelled is one nobody can reason about.

        `reason` is written in the same write as the status it explains, so the
        two cannot disagree. Refused when blank, before anything is read: a run
        stored as failing "because" of nothing is the defect the field ends.
        """
        if reason is not None and not reason.strip():
            raise ValueError(f"A Get cannot {doing} without a reason; the reason is what a curator reads on it.")
        with self._store.transaction():
            run = self.get_run(run_id)
            if run.status.is_terminal:
                raise ServiceError(f"Get {run_id!r} already ended as {run.status}, so it cannot {doing}.")
            if from_working and not run.status.is_process_held:
                raise ServiceError(
                    f"Get {run_id!r} is {run.status}, so nothing is running that could {doing}; "
                    "approve, decline, or cancel it instead."
                )
            ended = replace(self._ended(run, ending, actual_cost_usd=actual_cost_usd), end_reason=reason)
            store_write(self._store.update_run, ended)
            self._record_ended(ended)
        return ended

    def _ended(
        self,
        run: DiscoveryRun,
        status: RunStatus,
        *,
        actual_cost_usd: Decimal | None = None,
        unresolved_work_count: int | None = None,
        at: datetime | None = None,
    ) -> DiscoveryRun:
        """The run as it will be stored once it has ended, at `at` or, when None, now.

        A cost already recorded is kept when the caller supplies none: a run that
        spent money before being cancelled still spent it.
        """
        return replace(
            run,
            status=status,
            completed_at=self._now() if at is None else at,
            actual_cost_usd=actual_cost_usd if actual_cost_usd is not None else run.actual_cost_usd,
            unresolved_work_count=(unresolved_work_count if unresolved_work_count is not None else run.unresolved_work_count),
        )
