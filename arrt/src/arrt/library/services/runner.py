"""Running a discovery run, end to end: starting it, gating it, driving both
phases, supplementing what they could not confirm, pricing it, and reporting it.

`DiscoveryService` owns the *records* — the two state machines, the verdicts —
and `SpendService` the spend rows; both are deliberately synchronous and free of
any notion of a process. This is the concern above them: the thing that decides
a run should begin, hands phase 1 to an engine, orchestrates phase 2 over
`PhaseTwoEngine`, decides when a wired collection is asked for grounded
alternatives once the identity gate has refused, prices the run, and answers
"where is it now". A record layer that also knew about worker threads and
long-polls would be untestable without both.

**Each phase's policy sits behind a collaborator, and this holds the timing.**
Phase 2's provider work is `PhaseTwoEngine`'s; how a run is supplemented (which
artists are asked about, how far the answers spread, what bounds them, how a
decline is handled) is `CollectionSupplement`'s (`library/discovery/supplement.py`).
This class keeps the worker threads, the wake protocol, the estimates and their tiers,
pricing and view assembly, and the three guards around the supplement: it runs
after phase 2, only on a discovery run with a collection wired and a bound above
zero, and a collection that cannot be browsed costs the run nothing but a log line.

**Discovery must not block.** `start` returns a run handle and the work happens
behind it, because a call that ran for the length of a discovery run would be
killed by the client long before it finished — the idle abort is five minutes and
a run takes many. `status` is the other half: it holds until something changes,
so a caller polls rarely rather than in a tight loop, and it holds for less than
a minute so no single call approaches any client threshold.

**Nothing here decides whether money may be spent.** The ceiling is a
provider-side credit limit and arrives as a refusal from the engine, which this
turns into a run state an agent can act on. What *is* enforced here is the per-run
search allowance, which is a different thing: a bound on one run's fan-out, so
that the figure a curator authorised is one the run cannot freely exceed.
"""

import logging
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from time import monotonic
from typing import Final, Protocol

from arrt.counting import agree, counted, noun
from arrt.library.acquisition.urls import UrlRefused, check_fetchable
from arrt.library.discovery.browse import CollectionBrowse, CollectionBrowseFailure
from arrt.library.discovery.dedup import work_dedup_key
from arrt.library.discovery.engine import (
    REJECTED_TOLD,
    BudgetExhausted,
    DiscoveryEngine,
    EngineFailure,
    EngineSpend,
    GalleryTarget,
    RejectedWork,
    WorkList,
    WorkListRequest,
)
from arrt.library.discovery.images import FoundImage, ImageQuery, ImageSearchFailure
from arrt.library.discovery.phase_two import FoundTooSmall, JudgedImage, PhaseTwoEngine
from arrt.library.discovery.pool import NoSourceCanAnswer, SourcesNotAsked
from arrt.library.discovery.supplement import CollectionSupplement
from arrt.library.discovery_settings import DiscoverySettings
from arrt.library.registry import ItemId

#: Re-exported from `arrt.library.discovery_settings`, where they are declared: importing them from here gives the same object.
__all__ = ["DiscoverySettings"]
from arrt.library.services.discovery import ChosenWork, DiscoveryService, SearchedAgain
from arrt.library.services.previews import PreviewCache
from arrt.library.services.sightings import SightingService, page_host
from arrt.library.services.spend import SpendService, SpendTotal
from arrt.library.services.spending import CostTier, cost_tier
from arrt.library.services.witness import PictureWitness
from arrt.library.sources.loading import one_pass
from arrt.library.sources.names import museum_name
from arrt.logs import run_context, scrub
from arrt.persistence.discovery_records import (
    CandidateWork,
    DiscoveryRun,
    InitiatedBy,
    ResolutionStatus,
    RunKind,
    RunStatus,
    UnresolvedReason,
    WorkProvenance,
)
from arrt.persistence.records import RecordFacts
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: How long `status` holds before answering with whatever it has. Sized to sit
#: under the 60-second tool timeout a client applies to a single call, which
#: leaves the whole surface comfortably clear of both the two-minute
#: auto-background and the five-minute idle abort.
STATUS_HOLD_SECONDS: Final[float] = 45.0

#: How often a held `status` re-checks when nothing has signalled it. The wait is
#: normally woken by the change itself; this only bounds how long a change made
#: by something outside this process could go unnoticed.
_RECHECK_SECONDS: Final[float] = 5.0

#: What a run records when its worker raised something nothing anticipated. A
#: fixed sentence and never the exception's text, which can carry paths and
#: addresses and which a curator cannot act on; the traceback is logged at the
#: same moment, which is where this sends them.
_UNEXPECTED: Final[str] = "{phase} failed unexpectedly. The server log has the details."

#: What a run records when the error that ended it carried no message. Says so
#: rather than pointing at the log, which holds the same empty message.
_NO_REASON: Final[str] = "The Get stopped without saying why: the error that ended it carried no message."

#: How many runs one listing may carry. **Nothing else bounds this list**, and it
#: is the only listing in the product that grows with what people *typed*: a run
#: row carries the operator's verbatim intent, so the payload grows with both the
#: number of runs and the length of each request. A household box discovering art
#: for a year would otherwise make one `list_runs` call the largest thing either
#: surface can emit — into a model's context window on one of them.
#:
#: 50 because a row here is about eleven short fields plus the intent, near 120
#: tokens in practice, so a full listing is ~6,000 — under the 10,000 at which a
#: client warns, and sized the same way `MAX_WORKS_LISTED` was.
#:
#: **The newest survive**, which is what makes a cap usable rather than merely
#: safe: the store returns runs newest-first, and the run somebody is looking for
#: is nearly always recent. A cap that kept the oldest would bound the payload and
#: answer nobody's question.
MAX_RUNS_LISTED: Final[int] = 50


@dataclass(frozen=True, slots=True)
class RunListing:
    """A page of runs, and how many there were before the cap.

    `total` is carried rather than left to be inferred from `len(runs)`, because
    a silently short list is indistinguishable from a complete one — which is how
    a caller concludes there have been fifty runs when there have been four
    hundred. `api-contract.md § Conditional Patterns` requires the count as well
    as the fact: *"a truncated result says so explicitly and gives the total"*.
    """

    runs: Sequence[DiscoveryRun]
    total: int
    #: Works with an image and no verdict yet, by the run that holds them, for
    #: every run and not only the listed ones; a run with none is absent.
    awaiting: Mapping[str, int] = field(default_factory=dict)

    @property
    def awaiting_works(self) -> int:
        """How many works, across every run, are waiting for the curator."""
        return sum(self.awaiting.values())

    @property
    def truncated(self) -> bool:
        return self.total > len(self.runs)


class WorkOutcome(StrEnum):
    """What phase 2 managed for one work. Four things, none of which absorbs another.

    Named rather than returned as a boolean-with-a-null because the fourth
    arrived and there was no room for it: a work whose curator decided it while
    the search was running is not `resolved`, even when an instance was found,
    because nothing was written to the work. Counting it as resolved would have a
    re-search report that it changed something it did not.
    """

    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    UNREACHABLE = "unreachable"
    VERDICT_STOOD = "verdict_stood"


@dataclass(frozen=True, slots=True)
class _Seen:
    """One judged instance, with what was made of its picture."""

    entry: JudgedImage
    #: Where its preview is kept, or None where there is none.
    kept_at: str | None
    #: As `CandidateImage.shows_picture`.
    shows: bool | None


@dataclass(frozen=True, slots=True)
class Estimate:
    """What something is expected to cost, and which question was answered.

    `phase` is carried rather than left for a caller to infer from whether they
    passed a run id, because the two figures answer genuinely different
    questions — "what will it cost me to ask this" and "what will it cost to
    resolve what I found" — and a number whose meaning depends on remembering
    what you sent is a number that gets read wrong.
    """

    phase: str
    cost_usd: Decimal
    basis: str
    run_id: str | None = None

    @property
    def tier(self) -> CostTier:
        """The figure as the curator reads it before acting: free, `$`, `$$` or `$$$` (`spending.cost_tier`).

        An Ask's figure is its bound, so an Ask shows the tier of what it may
        spend at most rather than of a typical run.
        """
        return cost_tier(self.cost_usd)


@dataclass(frozen=True, slots=True)
class SpendReport:
    """What was actually spent, over a run or over a calendar month.

    A run's headline figure includes every re-search descended from it, because
    "what did asking for Dalí cost" is that number and not the narrower one. The
    narrower one is carried alongside rather than replaced: a run billed little
    itself whose re-searches cost ten times more is a fact worth being able to
    see.

    `cost_usd` sums what the provider said; `unknown_cost_calls` counts the
    calls in the same scope that were sent and never said what they cost, so
    with any the figure is a floor, and `summary` says so in words.
    """

    scope: str
    cost_usd: Decimal
    run_id: str | None = None
    run_direct_usd: Decimal | None = None
    year: int | None = None
    month: int | None = None
    unknown_cost_calls: int = 0

    @property
    def summary(self) -> str:
        """The figure in words, "at least" when any call's cost is unknown (`SpendTotal.words`)."""
        return SpendTotal(cost_usd=self.cost_usd, unknown_calls=self.unknown_cost_calls).words


@dataclass(frozen=True, slots=True)
class RunView:
    """A run, its works, and what it has spent of its search allowance.

    The allowance is *this deployment's current* setting, while the usage is the
    run's own recorded history. They are reported side by side rather than
    reduced to a verdict, so a run read after the setting changed shows both
    numbers instead of a boolean silently recomputed against a rule it never ran
    under.
    """

    run: DiscoveryRun
    #: The works themselves, not only how many there are. A surface that reported
    #: counts alone left every action taking a work id — `resolve_images` first
    #: among them — with no way for a caller to obtain one, so an advertised
    #: action was one a model could read in full and had no path to invoke.
    #: Naming which works a re-search covers is also the question
    #: `ResolveRunWork` exists to make answerable.
    works: Sequence[CandidateWork]
    searches_used: int
    search_allowance: int
    #: Whether this deployment can resolve images at all. Carried on the view
    #: because a run sitting in `resolving_images` means two different things
    #: depending on it — work under way, or work nothing will ever pick up — and
    #: a surface describing that state has no other way to tell them apart. It
    #: was a hardcoded sentence once, and it went from true to false the day
    #: phase 2 was built; a fact read from the wiring cannot go stale that way.
    image_resolution_available: bool

    @property
    def work_count(self) -> int:
        return len(self.works)

    # Offered and proposed works are counted apart wherever a number is shown,
    # because the curator authorised a work list of a stated size and the
    # supplement adds to it (`product-brief.md`). A single total would report a
    # run as having found more than it did, and the difference is exactly what
    # the offered/proposed distinction exists to keep visible.
    @property
    def proposed_count(self) -> int:
        """How many works the model named, apart from any a collection offered."""
        return sum(1 for work in self.works if work.provenance is WorkProvenance.PROPOSED)

    @property
    def offered_count(self) -> int:
        """How many works a wired collection volunteered on top of that list."""
        return sum(1 for work in self.works if work.provenance is WorkProvenance.OFFERED)

    @property
    def chosen_count(self) -> int:
        """How many works the curator chose for a Get. Only a Get holds any."""
        return sum(1 for work in self.works if work.provenance is WorkProvenance.CHOSEN)

    @property
    def resolved_proposals(self) -> int:
        """How many of the model's own works ended up with an image.

        **Counted directly, never as `resolved` minus `offered_count`.** That
        subtraction is right only while every offered work is still resolved, and
        an offered work does not stay that way: a curator who turns down its
        instance is told to re-search, and a re-search that finds nothing derives
        `unresolved` on it. The run stays completed, the subtraction goes
        negative, and the sentence a curator reads becomes "-1 of 1 proposed
        works have an image". Every other tally on this view is a direct count
        over the works for exactly this reason.
        """
        return sum(
            1
            for work in self.works
            if work.provenance is WorkProvenance.PROPOSED and work.resolution_status is ResolutionStatus.RESOLVED
        )

    # The three tallies are counted off the works rather than carried beside
    # them, because a view holding both could be built with a count that
    # disagrees with the list under it — and the notice quotes the counts while
    # a caller acts on the list.
    @property
    def resolved(self) -> int:
        return self._counted(ResolutionStatus.RESOLVED)

    @property
    def unresolved(self) -> int:
        return self._counted(ResolutionStatus.UNRESOLVED)

    @property
    def pending(self) -> int:
        return self._counted(ResolutionStatus.PENDING)

    def _counted(self, status: ResolutionStatus) -> int:
        return sum(1 for work in self.works if work.resolution_status is status)

    @property
    def searches_exhausted(self) -> bool:
        """Whether this run has used every search its allowance currently permits."""
        return self.searches_used >= self.search_allowance


def _searchable(run: DiscoveryRun, works: Sequence[CandidateWork]) -> int:
    """How many of a run's works phase 2 will actually search, for sizing its allowance.

    The two run kinds count differently, and conflating them publishes a bound a
    run cannot live under. A **discovery** run searches the works the model
    proposed; one the collection offered arrived carrying its image and was never
    searched, so counting it reports an allowance larger than anything the run
    could have spent.

    A **re-search** searches everything it covers, whatever provenance those works
    carry. Its works belong to the *parent* run and carry the parent's
    provenance — so filtering them by `PROPOSED` here would size a re-search of
    offered works at zero and publish `exhausted: true` for a run about to spend.
    """
    if run.kind is not RunKind.DISCOVERY:
        # A re-search and a Get search every work they hold: the curator named each.
        return len(works)
    return sum(1 for work in works if work.provenance is WorkProvenance.PROPOSED)


def image_query(title: str, artist: str | None, qid: str | None, *, pages: tuple[str, ...] = ()) -> ImageQuery:
    """The question phase 2 asks the image sources about one work.

    One builder, so a look at a work asks exactly what a Get of it would
    (`library/services/look.py`): the title and maker as the work's row
    records them, its item, and the pages its run's search cited, which a Get
    has none of.
    """
    return ImageQuery(title=title, artist=artist, qid=None if qid is None else ItemId(qid), pages=pages)


#: How many of a gallery's listed works one run proposes for one artist at it,
#: taken in the page's own order. A gallery page can list a career, and a run
#: that asked about one artist should not become that artist's catalogue.
LISTED_WORKS_PER_GALLERY: Final[int] = 24

#: How many artists at galleries one run has listed. Each is a request to a
#: gallery's own site, which the run's search allowance does not count, so the
#: number of them is bounded here instead.
GALLERIES_PER_RUN: Final[int] = 3


class ListWorks(Protocol):
    """Asks the plugin that claims a page what it lists there for an artist (`SourceRoster.list_works`)."""

    def __call__(self, page: str, artist: str, *, at_most: int) -> tuple[FoundImage, ...] | None:
        """At most `at_most` works, or `None` when no plugin here can be asked; raises `ImageSearchFailure`."""


def _listed_rationale(page: str, artist: str) -> str:
    """Why a listed work is on the review grid: where it was listed, and for whom."""
    host = (page_host(page) or page).removeprefix("www.")
    return f"Listed on {host}'s page for {artist}, which the search cited and whose excerpt named no works."


#: The name every thread carrying a run's work is started under, so something
#: outside the runner (a test closing the store it writes to) can find them.
RUN_THREAD_NAME: Final = "discovery-run"


def _not_asked(unasked: Counter[str] | None, museum: Callable[[str], str]) -> str:
    """Which museums could not be asked, and about how many works, as a sentence ending in a space; empty when none is known.

    By the museum, never the plugin id: a curator reads it on the run.
    """
    if not unasked:
        return ""
    named = ", ".join(f"{museum(name)} ({counted(count, 'work')})" for name, count in unasked.most_common())
    return f"Could not ask {named}. "


def _daemon_thread(work: Callable[[], None]) -> None:
    """Run a run's phase-1 work behind the handle that was already returned.

    Daemon threads on purpose: a run in flight when the process stops is a
    designed-for event, not a case to drain. The catalogue holds the run's state,
    startup reconciliation moves whatever was mid-flight to `interrupted`, and
    that WARNING is the only signal a run died — a dying process cannot report
    its own death. Draining instead would hold a deploy restart open for the
    length of a run to reach the same place.
    """
    threading.Thread(target=work, name=RUN_THREAD_NAME, daemon=True).start()


class DiscoveryRunner:
    """Start discovery runs, drive phase 1, and answer where a run has got to."""

    def __init__(
        self,
        discovery: DiscoveryService,
        spend: SpendService,
        engine: DiscoveryEngine,
        settings: DiscoverySettings,
        *,
        images: PhaseTwoEngine | None = None,
        previews: PreviewCache | None = None,
        collection: CollectionBrowse | None = None,
        sightings: SightingService | None = None,
        spawn: Callable[[Callable[[], None]], None] = _daemon_thread,
        check_page: Callable[[str], str] = check_fetchable,
        taste: Callable[[], str] = lambda: "",
        list_works: ListWorks | None = None,
        witness: PictureWitness | None = None,
    ) -> None:
        self._discovery = discovery
        #: Says whether a scan shows the picture a work's page showed. Optional:
        #: without it no scan is compared, and a work asked to be kept waits.
        self._witness = witness
        #: How an artist at a gallery phase 1 named is listed (`ListWorks`).
        #: Optional: without it a run proposes only the works phase 1 named,
        #: as before galleries.
        self._list_works = list_works
        #: The ledger every paid call of a run is written to, and what a run's
        #: cost, its searches and a month's spend are read from.
        self._spend = spend
        #: The household's taste as phase 1 is told it (`TasteService.brief`),
        #: read at each run's start. Empty by default: a runner built without it
        #: asks exactly what it asked before taste reached phase 1.
        self._taste = taste
        #: Decides whether a page a run's search cited may reach a finder: the
        #: acquisition fetch policy, raising `UrlRefused` for a LAN address or a
        #: `.local` name. A plugin's own requests are unguarded, so this is the
        #: one check those addresses get. An argument so tests can state what a
        #: name resolves to.
        self._check_page = check_page
        #: Where the pages a search found and nothing here reads are recorded.
        #: Optional: without it they are found and dropped, as before sightings.
        self._sightings = sightings
        self._engine = engine
        self._settings = settings
        #: The collection a run supplements from, if one is wired. Optional on its
        #: own — unlike the phase-2 pair above — because a deployment can sensibly
        #: resolve images without offering adjacent works, while the reverse is
        #: incoherent: there is nothing to supplement until the gate has refused
        #: something. A run with no collection simply offers nothing. How a run is
        #: supplemented is the collaborator's; when, and what a failure costs, is
        #: this runner's (`_supplement`).
        self._offers = (
            None if collection is None else CollectionSupplement(discovery, collection, bound=settings.offered_works_per_run)
        )
        #: Phase 2, and the picture store its previews are kept in. Optional together: a
        #: deployment without an image provider runs phase 1 and stops, which is
        #: a coherent configuration and the one every phase-1 test uses. What is
        #: not coherent is one without the other, so the pair is checked rather
        #: than each being defaulted independently.
        if (images is None) != (previews is None):
            raise ServiceError(
                "Phase 2 needs both an image engine and a preview cache, or neither. One without the other "
                "would either find instances it cannot show or cache previews for instances nothing finds."
            )
        self._images = images
        self._previews = previews
        self._spawn = spawn
        #: Woken whenever any run's state changes, so a held `status` answers as
        #: soon as there is something to say. The counter is what closes the gap
        #: between reading a run and starting to wait: a change landing in
        #: between moves it, and the waiter re-reads instead of sleeping through
        #: the news it was waiting for.
        self._changed = threading.Condition()
        self._generation = 0
        #: Runs this process is actively working on, which is what `status`
        #: decides to hold on. Guarded by the same condition as the counter, so
        #: a waiter cannot read it between a run being registered and the wake
        #: that follows.
        self._in_flight: set[str] = set()

    # -- reads ----------------------------------------------------------------

    def is_working_on(self, run_id: str) -> bool:
        """Whether this process has the run in hand: phase 1 or phase 2 under way on a worker.

        A run's status alone cannot say so. One whose phase 2 this deployment
        has no engine for stays `resolving_images` with nothing advancing it,
        and a caller that waited on that status would wait for ever. The same
        rule `run_status` holds by.
        """
        with self._changed:
            return run_id in self._in_flight

    def estimate(self, run_id: str | None = None) -> Estimate:
        """Price a question, or price resolving what a run already found.

        Free and read-only, on the one tool that otherwise exists to spend: an
        agent has no wallet and no instinct for what is expensive, so it must be
        able to price an intent without committing to it.

        With no run id this is the phase-1 figure, computable before anything
        exists. With one it is that run's *stored* phase-2 figure — stored rather
        than recomputed because prices and allowances are configuration, and a
        run reviewed later must still report the estimate it was authorised
        against rather than what today's settings would imply.
        """
        if run_id is None:
            return Estimate(
                phase="phase_1",
                cost_usd=self._settings.phase1_estimate_usd,
                basis=(
                    f"One model call plus up to {self._settings.phase1_search_allowance} web searches, "
                    "which is the most asking may use. Bounded, not typical."
                ),
            )
        run = self._discovery.get_run(run_id)
        if run.estimated_cost_usd is None:
            raise ServiceError(
                f"Get {run_id!r} has no phase-2 estimate yet: it is {run.status}, and the figure is computed "
                "when phase 1 finishes and the work count is known. Call estimate with no run_id for the "
                "phase-1 figure, or status to see where this Get has got to."
            )
        return Estimate(phase="phase_2", cost_usd=run.estimated_cost_usd, basis=self._phase_two_basis(run), run_id=run_id)

    def _phase_two_basis(self, run: DiscoveryRun) -> str:
        """What the phase-2 figure prices, in the terms of the run being asked about.

        A re-search has no work list of its own, so the sentence written for a
        discovery run would tell a curator that this run proposed nothing.
        """
        held = self._discovery.run_results(run.id).works
        free = "Finding the images asks museum APIs, which are free, and identifies works locally"
        if run.kind is RunKind.RESOLVE:
            return f"Re-searching the {counted(len(held), 'work')} this Get covers. {free}, so this re-search costs nothing."
        if run.kind is RunKind.GET:
            return f"Getting the {counted(len(held), 'work')} you chose. {free}, so this Get costs nothing."
        # Proposed only: this sentence says what phase 2 will resolve, and a work
        # the collection offered was never phase 1's to propose nor phase 2's to
        # resolve. Counting it here described twelve works as proposed that the
        # model never named.
        proposed = sum(1 for work in held if work.provenance is WorkProvenance.PROPOSED)
        return f"Resolving the {counted(proposed, 'work')} this Get proposed. {free}, so this costs nothing further."

    def spend_report(self, *, run_id: str | None = None, year: int | None = None, month: int | None = None) -> SpendReport:
        """What a run cost, or what a calendar month cost.

        Which question is answered is decided here rather than at a surface, so
        the browser and an agent cannot come to differ about what `spend` with no
        arguments means.
        """
        if run_id is not None:
            if year is not None or month is not None:
                raise ServiceError(
                    "spend answers about one Get or about one month, not both. Pass run_id on its own for a "
                    "Get's cost, or year and month on their own for a month's."
                )
            cost = self._spend.run_cost(run_id)
            return SpendReport(
                scope="run",
                cost_usd=cost.total,
                run_id=run_id,
                run_direct_usd=cost.direct,
                unknown_cost_calls=cost.total_unknown,
            )
        if (year is None) != (month is None):
            raise ServiceError("A month needs both year and month, or neither — omitting both reports the current month.")
        now = self._spend.now()
        # The **UTC** month, matching the boundary the provider's own credit
        # limit resets on. A report on the operator's local month would disagree
        # with the only figure that can actually stop spending.
        year, month = (year, month) if year is not None and month is not None else (now.year, now.month)
        spent = self._spend.month_spend(year=year, month=month)
        return SpendReport(
            scope="month",
            cost_usd=spent.cost_usd,
            year=year,
            month=month,
            unknown_cost_calls=spent.unknown_calls,
        )

    def list_runs(
        self, *, status: RunStatus | str | None = None, kind: RunKind | str | None = None, awaiting: bool = False
    ) -> RunListing:
        """The newest runs, optionally narrowed, capped at `MAX_RUNS_LISTED`.

        **`status` and `kind` are filters, not bounds.** Omitting both is the
        documented default — "omit to list every run" — and until this cap
        existed that returned the store's entire history in one payload, on both
        surfaces. Filtering narrows *which* runs; only the cap bounds how many.

        The cap is applied here rather than in either binding so the two surfaces
        cannot come to disagree about how much history there is: fixing one alone is how they
        drift apart.
        """
        waiting = self._discovery.awaiting_verdict()
        runs = self._discovery.list_runs(status=status, kind=kind)
        if awaiting:
            # Narrowed before the cap, so an older run with works still to judge
            # is listed rather than lost behind fifty newer ones.
            runs = [run for run in runs if run.id in waiting]
        return RunListing(runs=runs[:MAX_RUNS_LISTED], total=len(runs), awaiting=waiting)

    def run_status(self, run_id: str, *, wait: bool = True) -> RunView:
        """Where a run is, holding until that changes if work is actually under way.

        **The hold is keyed on this process having the run in hand, not on the
        run's state.** The two are not the same, and the difference is not
        academic: a run's status can name a phase that nothing in this build
        advances, and holding there would make every caller wait out the full
        poll to be told something that was already true and was never going to
        change. Asking what is in flight is also the one formulation that cannot
        go stale — a phase this process does not run is a phase it does not
        register, without anyone having to remember to say so.

        A run waiting for a curator, or one that has ended, therefore answers at
        once, as does one whose worker died with the process that owned it.

        **Whether the run is in flight is asked before the run is read, never
        after.** A worker writes everything it has to say and only then leaves
        `_in_flight`, so a run found idle is one whose last write a read made
        afterwards sees. Asked the other way round, a worker finishing between
        the read and the question leaves a reading from mid-run going out as
        the final answer: no estimate, the phase it was in.
        """
        deadline = monotonic() + STATUS_HOLD_SECONDS
        with self._changed:
            seen = self._generation
        while True:
            with self._changed:
                working = run_id in self._in_flight
            view = self._view(run_id)
            remaining = deadline - monotonic()
            if not wait or not working or remaining <= 0:
                return view
            with self._changed:
                if self._generation == seen:
                    self._changed.wait(min(remaining, _RECHECK_SECONDS))
                seen = self._generation

    # -- writes ---------------------------------------------------------------

    def start(
        self,
        *,
        intent_text: str,
        initiated_by: InitiatedBy,
        model: str | None = None,
        watch_id: str | None = None,
    ) -> DiscoveryRun:
        """Begin a run and return its handle at once; phase 1 proceeds behind it.

        `model` asks phase 1 of another model than the engine's own (a Watch runs
        on the household's unattended model); None is the engine's. `watch_id`
        records which Watch's pass started the run.

        An engine that cannot run is refused here rather than by creating a run
        that immediately fails. The two would be indistinguishable to a caller
        reading the catalogue afterwards, and only one of them is true: nothing
        was attempted, so nothing should be recorded as having been.
        """
        unavailable = self._engine.unavailable_reason
        if unavailable is not None:
            raise ServiceError(unavailable)
        run = self._discovery.start_discovery_run(intent_text=intent_text, initiated_by=initiated_by, watch_id=watch_id)
        # Registered before the work is handed off, so a `status` arriving in
        # the gap between the handle being returned and the worker starting
        # still sees a run in flight and holds for it.
        with self._changed:
            self._in_flight.add(run.id)
        self._bump()
        with run_context(run.id):
            log.info(
                "discovery run started",
                extra={
                    "event": "run.started",
                    "initiated_by": str(run.initiated_by),
                    "intent_text": run.intent_text,
                    "watch_id": run.watch_id,
                    "model": model,
                    "search_allowance": self._settings.phase1_search_allowance,
                    "estimated_cost_usd": str(self._settings.phase1_estimate_usd),
                },
            )
        self._spawn(lambda: self._enumerate(run.id, intent_text, model))
        return run

    def approve(self, run_id: str) -> RunView:
        """Accept the work list and its price, and let phase 2 begin behind it.

        Only a run stored `awaiting_approval` before the gate was removed can be
        approved: no run stops for approval now (`finish_work_list`).

        Returns as soon as the decision is recorded, exactly as `start` does and
        for the same reason: resolving a work list takes minutes, and a call held
        open for it would be abandoned by the client long before it finished.
        """
        view = self._transition(self._discovery.approve_run, run_id, event="run.approved")
        self._begin_phase_two(run_id)
        return view

    def decline(self, run_id: str) -> RunView:
        """Refuse the work list of a run stored awaiting approval. It ends without phase 2 ever spending."""
        return self._transition(self._discovery.decline_run, run_id, event="run.declined")

    def cancel(self, run_id: str) -> RunView:
        """Stop a run from wherever it is. Money already spent stays recorded."""
        return self._transition(self._discovery.cancel_run, run_id, event="run.cancelled")

    def resolve_images(
        self,
        *,
        candidate_work_ids: Sequence[str],
        initiated_by: InitiatedBy,
        why: SearchedAgain = SearchedAgain.ASKED_FOR,
    ) -> DiscoveryRun:
        """Look again for images of works whose instances the curator turned down.

        Returns a handle at once and re-searches behind it, exactly as `start`
        does and for the same reason: this takes minutes, and a call held open
        for it would be abandoned by the client long before it finished. The
        handle is a run, so `status`, `cancel` and `spend` work on it with
        nothing special to know.

        **A deployment with no image provider is refused here** rather than
        given a run. `approve` on a discovery run tolerates that case, because
        the run's work list is real and was worth producing whatever happens
        next; a re-search has nothing else in it, so the same tolerance would
        mint a row that nothing will ever pick up and report it as under way.

        `why` says whether a person asks or the server does by itself, for a work
        somebody asked to keep: it does so a few times and no more.
        """
        images = self._images
        if images is None:
            raise ServiceError(
                "This deployment has no image provider configured, so a re-search has nothing to ask. "
                "Nothing was started and nothing was spent."
            )
        run = self._discovery.start_resolve_run(
            candidate_work_ids=candidate_work_ids,
            initiated_by=initiated_by,
            price=self._settings.phase2_estimate_usd,
        )
        self._discovery.keep_searched_again(candidate_work_ids, why=why)
        # Registered before the work is handed off, so a `status` arriving in
        # the gap between the handle being returned and the worker starting
        # still sees a run in flight and holds for it.
        with self._changed:
            self._in_flight.add(run.id)
        self._bump()
        with run_context(run.id):
            log.info(
                "re-search started",
                extra={
                    "event": "run.started",
                    "initiated_by": str(run.initiated_by),
                    "parent_run_id": run.parent_run_id,
                    "works_covered": len(self._discovery.covered_works(run.id)),
                    "estimated_cost_usd": str(run.estimated_cost_usd),
                },
            )
        self._spawn(lambda: self._resolve_run(run.id))
        return run

    def compare_waiting(self, candidate_work_id: str) -> None:
        """Compare the scans of a work already found with the picture its page shows, where no search has yet.

        For a work waiting from before scans were compared, when its curator presses
        *keep* on it: from the previews already kept, so it asks Commons for one small
        picture and no museum for anything.
        """
        witness = self._witness
        uncompared = [
            image
            for image in self._discovery.list_candidate_images(candidate_work_id)
            if image.shows_picture is None and image.rejected_at is None
        ]
        if witness is None or not uncompared:
            return
        pressed = witness.of(self._discovery.get_candidate_work(candidate_work_id).wikidata_qid, to_judge=True)
        for image in uncompared:
            shows = witness.compare(pressed, scan=image.url, stored=image.preview_path).shows
            if shows is not None:
                self._discovery.record_comparison(image.id, shows_picture=shows)

    def get(
        self,
        *,
        works: Sequence[ChosenWork],
        initiated_by: InitiatedBy,
        destination_theme_id: str | None = None,
        keep: bool = False,
    ) -> DiscoveryRun:
        """Begin a Get over works the curator chose, and return its handle at once.

        Refused with no image source, for `resolve_images`' reason: a Get has
        nothing in it but phase 2, so a run nothing would pick up would be
        reported as under way. `destination_theme_id` and `keep` are recorded as
        `DiscoveryService.start_get_run` says.

        Asked for as part of a larger act, it is looked for once that act is
        written, and never where the act is undone.
        """
        images = self._images
        if images is None:
            raise ServiceError(
                "This deployment has no image source configured, so a Get has nothing to ask. "
                "Nothing was started and nothing was spent."
            )
        run = self._discovery.start_get_run(
            works=works, initiated_by=initiated_by, destination_theme_id=destination_theme_id, keep=keep
        )
        self._discovery.once_written(lambda: self._take_up(run, keep=keep))
        return run

    def _take_up(self, run: DiscoveryRun, *, keep: bool) -> None:
        """Start looking for the works of a Get that is on record."""
        with self._changed:
            self._in_flight.add(run.id)
        self._bump()
        with run_context(run.id):
            log.info(
                "get started",
                extra={
                    "event": "run.started",
                    "initiated_by": str(run.initiated_by),
                    "works_chosen": len(self._discovery.list_candidate_works(run.id)),
                    "destination_theme_id": run.destination_theme_id,
                    "keep": keep,
                },
            )
        self._spawn(lambda: self._resolve_run(run.id))

    def resume_kept(self) -> Sequence[DiscoveryRun]:
        """Search for the works asked to be kept whose search ended without an answer. Run once, as the server starts.

        A re-search per Get, so each keeps its place in that Get's history and
        its works go where that Get said. Free, as every phase 2 is. After
        `DiscoveryService.reconcile`, which is what ends the searches a dead
        process left. With no image source there is nothing to ask, and the works
        wait for a start that has one, promised nothing until then.
        """
        if self._images is None:
            self._discovery.promise_no_search()
            return ()
        self._discovery.promise_those_left_alone()
        owed = self._discovery.kept_works_at_start()
        return [self.search_again(run_id, work_ids, why=SearchedAgain.AT_START) for run_id, work_ids in owed.items()]

    def search_again(self, run_id: str, candidate_work_ids: Sequence[str], *, why: SearchedAgain) -> DiscoveryRun:
        """Search with nobody asking for kept works of the Get `run_id`, in the name of whoever pressed Keep."""
        return self.resolve_images(
            candidate_work_ids=candidate_work_ids,
            initiated_by=self._discovery.get_run(run_id).initiated_by,
            why=why,
        )

    # -- phase 1 --------------------------------------------------------------

    def _enumerate(self, run_id: str, intent_text: str, model: str | None = None) -> None:
        """Ask the engine for a work list and write down whatever came back.

        Runs on the worker, behind the handle `start` already returned, so it
        never raises to a caller — everything that can go wrong has to end as a
        run state instead. A worker that died with an exception would leave the
        run process-held and looking alive until the next restart reconciled it,
        turning every engine bug into a phantom hang.
        """
        try:
            with run_context(run_id):
                self._attempt_phase_one(run_id, intent_text, model)
        finally:
            # Released however this ended, including on a path that raised past
            # every handler inside. A run left registered would hold every later
            # `status` call on it for the full poll, which is the failure the
            # register exists to prevent.
            with self._changed:
                self._in_flight.discard(run_id)
            self._bump()

    def _attempt_phase_one(self, run_id: str, intent_text: str, model: str | None = None) -> None:
        """Call the engine and turn whatever it did into a run state."""
        try:
            # Built inside the guard because it reads the catalogue (the taste and
            # the rejections), and a read that raised here would leave the run
            # held with nothing working on it, as an engine fault would.
            request = WorkListRequest(
                intent_text=intent_text,
                search_allowance=self._settings.phase1_search_allowance,
                taste=self._taste(),
                rejected=tuple(
                    RejectedWork(title=work.proposed_title, artist=work.proposed_artist)
                    for work in self._discovery.rejected_works(REJECTED_TOLD)
                ),
                model=model,
            )
            # Recording and settling are inside the guard, not in an `else`.
            # `_settle` expects only `ServiceError`, so any other refusal from
            # the record layer at settling time would otherwise escape and leave
            # the run in `resolving_works` with nothing working on it — the same
            # hang the engine's own half is guarded against, one exception class
            # over.
            #
            # **A sustained record-layer outage is not covered here, and cannot
            # be.** Ending a run is itself a write, so if the catalogue is down
            # the handler below fails too. That case is answered by the trace it
            # logs first and by startup reconciliation, which moves every
            # process-held run to `interrupted` — no in-process handler can
            # write a failure record when the thing that records is what failed.
            produced = self._engine.enumerate_works(request)
            self._record_spend(run_id, produced.spend)
            self._settle(run_id, produced)
        except BudgetExhausted as exc:
            self._record_spend(run_id, exc.spend)
            self._end(run_id, self._discovery.halt_run_for_budget, "run.halted_by_budget", str(exc))
        except EngineFailure as exc:
            self._record_spend(run_id, exc.spend)
            self._end(run_id, self._discovery.fail_run, "run.failed", str(exc))
        except Exception:  # prawduct:allow prawduct/broad-except -- worker boundary: a fault must end the run, not hang it
            log.exception("phase 1 raised an unexpected error", extra={"event": "run.failed"})
            self._end(run_id, self._discovery.fail_run, "run.failed", _UNEXPECTED.format(phase="Phase 1"))

    def _settle(self, run_id: str, produced: WorkList) -> None:
        """Turn an engine's answer into proposed works and close phase 1."""
        allowance = self._settings.phase1_search_allowance
        if produced.searches_used > allowance:
            # Failed rather than accepted and reported. An engine that overran
            # the bound spent money the estimate did not cover, so the run's
            # results were bought outside what anyone authorised — reporting it
            # as a successful run with a note would make the breach a footnote on
            # a bill somebody already paid.
            self._end(
                run_id,
                self._discovery.fail_run,
                "run.failed",
                f"Phase 1 used {produced.searches_used} web searches against an allowance of {allowance}. "
                "The Get's results are not accepted: the search cap is what makes the estimate made before it started a bound.",
            )
            return
        try:
            self._discovery.record_search(run_id, strategy=produced.strategy, citations=produced.citations)
            proposed, suppressed, duplicates, listed = self._propose(run_id, produced)
            estimate = self._settings.phase2_estimate_usd(proposed)
            self._discovery.finish_work_list(run_id, estimated_cost_usd=estimate)
        except ServiceError as exc:
            self._could_not_settle(run_id, exc)
            return
        self._bump()
        log.info(
            "phase 1 finished",
            extra={
                "event": "run.work_list_ready",
                "works_proposed": proposed,
                "works_suppressed": suppressed,
                "works_duplicate": duplicates,
                "works_listed": listed,
                "searches_used": produced.searches_used,
                "search_allowance": allowance,
                "estimated_cost_usd": str(estimate),
            },
        )
        # Straight on: asking was the approval. Inline on this worker rather than
        # spawned onto another. This thread is already registered as working on
        # the run, and handing off would let `_enumerate`'s release run first —
        # leaving a run whose phase 2 is under way looking idle to every `status`
        # call, which is the one thing the registration exists to prevent.
        self._attempt_phase_two(run_id)

    def _could_not_settle(self, run_id: str, exc: ServiceError) -> None:
        """Decide what a refusal during settling actually was, rather than assuming.

        Two very different things raise here and the run's own state is what
        tells them apart. If it has ended, a curator cancelled it while the
        engine was working: its spend stands, its results are discarded, and
        that is an ordinary outcome — writing works onto a run somebody stopped
        would resurrect the thing they stopped.

        **Anything else is a fault, and must end the run.** An engine returning
        a work with no title or no rationale is refused by the record layer with
        the same exception type, and treating that as a cancellation would leave
        the run sitting in a phase nothing is working on, with nothing recorded
        as wrong — the silent hang this whole worker is arranged to prevent.
        """
        if self._discovery.get_run(run_id).status.is_terminal:
            log.info(
                "phase 1 finished on a run that had already ended; discarding its results: %s",
                exc,
                extra={"event": "run.discarded"},
            )
            return
        self._end(
            run_id, self._discovery.fail_run, "run.failed", f"Phase 1 produced a work list that could not be recorded: {exc}"
        )

    def _propose(self, run_id: str, produced: WorkList) -> tuple[int, int, int, int]:
        """Record each work once, skipping what the curator already turned down; then the galleries' listed works.

        Two kinds of skip, counted separately because they mean different things.
        A *suppressed* work is one a curator rejected in an earlier run, and
        skipping it is the whole point of the dedup key — proposing it again
        would ask them to decline the same painting forever. A *duplicate* is the
        engine naming one work twice inside a single answer, which is the engine
        being imprecise rather than the curator having decided anything.

        Both are logged rather than silently dropped: a run that proposed twelve
        works from an engine that named twenty is a run whose count needs an
        explanation.

        **A listed work goes through the same two skips**, after every work the
        engine named, so a work both named and listed is proposed once, as the
        engine named it. The last count is how many listed works were proposed,
        which the first count includes. **The gallery's page confirms it all the
        same**: it was listed because the excerpt named none of its works, so the
        excerpt alone would say no source names it.

        **The galleries are asked once the engine's works are stored**, which a
        slow gallery or a stopped server would otherwise lose, already paid for.

        **A listed work its page credits to nobody is looked for with no artist
        too**, in both skips. It is stored by the artist whose page it is, and the
        same work may be stored with none: named so by the model, or listed by a
        release up to v0.13.0, which gave such a work no artist.
        """
        counts = Counter[str]()
        #: Each work this run has met, by its key: its stored id, or `None` where it was skipped as suppressed.
        seen: dict[str, str | None] = {}
        for work in produced.works:
            self._propose_one(
                run_id,
                title=work.title,
                artist=work.artist,
                rationale=work.rationale,
                source_confirmed=work.source_confirmed,
                keys=(work_dedup_key(title=work.title, artist=work.artist),),
                seen=seen,
                counts=counts,
            )
        before = counts["proposed"]
        for page, title, artist, credited in self._listed(produced):
            keys = tuple(work_dedup_key(title=title, artist=name) for name in ((artist,) if credited else (artist, None)))
            for key in keys:
                named = seen.get(key)
                if named is not None:
                    self._discovery.confirm_work(named)
            self._propose_one(
                run_id,
                title=title,
                artist=artist,
                rationale=_listed_rationale(page, artist),
                # The holder's own page lists it, by the holder's own title.
                source_confirmed=True,
                keys=keys,
                seen=seen,
                counts=counts,
            )
        return counts["proposed"], counts["suppressed"], counts["duplicate"], counts["proposed"] - before

    def _propose_one(
        self,
        run_id: str,
        *,
        title: str,
        artist: str | None,
        rationale: str,
        source_confirmed: bool | None,
        keys: Sequence[str],
        seen: dict[str, str | None],
        counts: Counter[str],
    ) -> None:
        """Store a work unless this run has met it, or the curator turned it down, under any of `keys`: its own first."""
        if any(key in seen for key in keys):
            counts["duplicate"] += 1
            log.info("skipping a work this run already proposed", extra={"event": "work.duplicate", "work_title": title})
            return
        seen[keys[0]] = None
        if any(self._discovery.is_work_suppressed(key) for key in keys):
            counts["suppressed"] += 1
            log.info(
                "skipping a work the curator has already rejected",
                extra={"event": "work.suppressed", "work_title": title},
            )
            return
        seen[keys[0]] = self._discovery.propose_work(
            run_id=run_id,
            proposed_title=title,
            rationale=rationale,
            proposed_artist=artist,
            source_confirmed=source_confirmed,
        ).id
        counts["proposed"] += 1

    def _listed(self, produced: WorkList) -> Iterator[tuple[str, str, str, bool]]:
        """Each work a gallery lists for an artist phase 1 named at it: the page, its title, its artist, and whether credited.

        The artist is the one the listing credits, or the one whose page it is
        where it credits none.

        **Only a page the search cited is asked about.** `page_url` is the
        model's word for which citation it meant, and an address the model wrote
        is not one the search read (`WorkList.citations`), so any other is
        dropped by name. A cited page still passes the fetch policy before a
        plugin is handed it, as every page a finder is given does. At most
        `GALLERIES_PER_RUN` artists are listed and `LISTED_WORKS_PER_GALLERY` of
        each one's works taken. A gallery that could not be asked costs the run
        that gallery's works and nothing else.
        """
        if self._list_works is None or not produced.galleries:
            return
        cited = set(produced.citations)
        targets = [target for target in produced.galleries if self._cited(target, cited)]
        for skipped in targets[GALLERIES_PER_RUN:]:
            log.info(
                "not listing an artist at a gallery: the run has listed as many as it may",
                extra={"event": "discovery.gallery_over_bound", "page_url": scrub(skipped.page_url), "bound": GALLERIES_PER_RUN},
            )
        for target in targets[:GALLERIES_PER_RUN]:
            try:
                page = self._check_page(target.page_url)
            except UrlRefused as exc:
                log.info(
                    "not listing a cited gallery page: %s",
                    exc,
                    extra={"event": "discovery.gallery_refused", "page_url": scrub(target.page_url)},
                )
                continue
            try:
                listed = self._list_works(page, target.artist, at_most=LISTED_WORKS_PER_GALLERY + 1)
            except ImageSearchFailure as exc:
                log.warning(
                    "could not list the works on a cited gallery page; the run keeps the rest: %s",
                    exc,
                    extra={"event": "discovery.gallery_unreachable", "page_url": scrub(page)},
                )
                continue
            if listed is None:
                log.info(
                    "no source plugin here lists the works on a cited gallery page",
                    extra={"event": "discovery.gallery_unlisted", "page_url": scrub(page)},
                )
                continue
            log.info(
                "listed a gallery's works for an artist phase 1 named at it",
                extra={
                    "event": "discovery.gallery_listed",
                    "page_url": scrub(page),
                    "works_listed": min(len(listed), LISTED_WORKS_PER_GALLERY),
                    "more_listed": len(listed) > LISTED_WORKS_PER_GALLERY,
                },
            )
            for found in listed[:LISTED_WORKS_PER_GALLERY]:
                if found.title.strip():
                    credited = (found.artist or "").strip()
                    yield page, found.title.strip(), credited or target.artist, bool(credited)

    @staticmethod
    def _cited(target: GalleryTarget, cited: set[str]) -> bool:
        if target.page_url in cited:
            return True
        log.warning(
            "dropping an artist at a gallery whose page %s is not one the search cited",
            scrub(target.page_url),
            extra={"event": "discovery.gallery_not_cited", "page_url": scrub(target.page_url)},
        )
        return False

    # -- phase 2 --------------------------------------------------------------

    def _begin_phase_two(self, run_id: str) -> None:
        """Put phase 2 on a worker, if this deployment has one to run.

        A deployment with no image provider simply leaves the run where it is,
        which `status` reports in words. Nothing is created and nothing fails:
        the run's work list is real and was worth producing, and a run that
        failed because a capability is absent would be indistinguishable from
        one that failed because something broke.
        """
        if self._images is None:
            return
        # Registered before the hand-off, so a `status` arriving in the gap
        # between approval returning and the worker starting still sees a run in
        # flight and holds for it.
        with self._changed:
            self._in_flight.add(run_id)
        self._bump()
        self._spawn(lambda: self._resolve_run(run_id))

    def _resolve_run(self, run_id: str) -> None:
        """Phase 2 on its own worker, releasing the run however it ends."""
        try:
            with run_context(run_id):
                self._attempt_phase_two(run_id)
        finally:
            with self._changed:
                self._in_flight.discard(run_id)
            self._bump()

    def _attempt_phase_two(self, run_id: str) -> None:
        """Resolve every pending work, then close the run.

        Runs on a worker with nobody to raise to, so everything that can go wrong
        ends as a run state. A worker dying with an exception would leave the run
        process-held and looking alive until the next restart reconciled it,
        turning every provider bug into a phantom hang.

        The engine and the cache are read once here and passed down, so the
        deployment that has neither returns before anything else looks — and no
        method below has to defend against a `None` it cannot do anything about.
        """
        images, previews = self._images, self._previews
        if images is None or previews is None:
            return
        try:
            self._resolve_pending(run_id, images, previews)
        except ServiceError as exc:
            # The record layer refusing. Distinguished from a fault the same way
            # phase 1 does it — by the run's own state — because a curator
            # cancelling mid-resolve is an ordinary outcome and not a failure.
            if self._discovery.get_run(run_id).status.is_terminal:
                log.info("phase 2 finished on a run that had already ended: %s", exc, extra={"event": "run.discarded"})
                return
            self._end(run_id, self._discovery.fail_run, "run.failed", f"Phase 2 could not record what it found: {exc}")
        except Exception:  # prawduct:allow prawduct/broad-except -- worker boundary: a fault must end the run, not hang it
            log.exception("phase 2 raised an unexpected error", extra={"event": "run.failed"})
            self._end(run_id, self._discovery.fail_run, "run.failed", _UNEXPECTED.format(phase="Phase 2"))

    def _works_to_resolve(self, run_id: str) -> Sequence[CandidateWork]:
        """Which works this run should be asking about, which depends on its kind.

        A discovery run proposed a whole list and resolves the part of it that
        has not been resolved yet. **A re-search asks about everything it
        covers, with no such filter**: coverage is the scope a curator named and
        the thing constraint 14 holds against double-submission, so a covered
        work left unasked would be a silent no-op that still blocked the work
        from being re-searched until the run ended. Every work a re-search
        covers has already been resolved once, by definition — that is what the
        curator is asking to redo.
        """
        run = self._discovery.get_run(run_id)
        if run.kind is RunKind.RESOLVE:
            return self._discovery.covered_works(run_id)
        return [
            work for work in self._discovery.list_candidate_works(run_id) if work.resolution_status is ResolutionStatus.PENDING
        ]

    def _resolve_pending(self, run_id: str, images: PhaseTwoEngine, previews: PreviewCache) -> None:
        """Ask the provider about each work this run is responsible for, as one pass.

        **One pass** (`one_pass`): a plugin that answers "could not be asked"
        three times in a row is not asked about the rest of this run's works,
        which stay as they are for their next search; every other plugin is
        asked as before.
        """
        with one_pass():
            self._resolve_each(run_id, images, previews)

    def _resolve_each(self, run_id: str, images: PhaseTwoEngine, previews: PreviewCache) -> None:
        works = self._works_to_resolve(run_id)
        tally: Counter[WorkOutcome] = Counter()
        #: For each source, how many of the run's works it could not be asked
        #: about (or had not answered in time) where no source answered: what a
        #: run none of whose works could be asked about names as the reason.
        unasked: Counter[str] = Counter()
        #: The proposing run's pages, checked once for this pass and shared by its
        #: works. Keyed by the proposing run because a re-search is a run of its
        #: own, with no search: its works' pages are the run that proposed them
        #: (the record layer keeps a re-search to one such run).
        pages: dict[str, tuple[str, ...]] = {}
        for work in works:
            # Re-read each time round rather than once before the loop: a curator
            # cancelling partway through must stop the run there, and a decision
            # read before the first work would honour it only if it arrived
            # before any of them.
            if self._discovery.get_run(run_id).status.is_terminal:
                log.info(
                    "phase 2 stopping: the run ended underneath it",
                    extra={"event": "run.discarded", "works_remaining": len(works) - sum(tally.values())},
                )
                return
            if work.discovery_run_id not in pages:
                pages[work.discovery_run_id] = self._fetchable_citations(work.discovery_run_id)
            tally[self._resolve_work(work, images, previews, pages=pages[work.discovery_run_id], unasked=unasked)] += 1
        self._supplement(run_id, previews)
        self._close_phase_two(run_id, tally=tally, works=len(works), unasked=unasked, museum=images.museum)

    def _supplement(self, run_id: str, previews: PreviewCache) -> None:
        """Offer works the collection holds by the artists this run could not confirm (`CollectionSupplement`).

        **After the gate, never instead of it.** Called once phase 2 has searched
        and judged every proposed work, so nothing the supplement offers can
        become the route by which a named work gets its image.

        Failure is swallowed to a log on purpose. A supplement is an extra, and a
        collection that could not be browsed must not take down a run that
        resolved works perfectly well — the opposite of phase 2, where being
        unable to reach the provider is the whole answer for that work.
        """
        if self._offers is None or self._settings.offered_works_per_run <= 0:
            # Said out loud, because silence here is indistinguishable from the two
            # outcomes that mean something entirely different: a collection that held
            # nothing, and one whose every candidate was declined. All three read as
            # `works_offered: 0`, and the operator asking "why did nothing get
            # offered" is the one person the answer is cheap for.
            log.info(
                "the offered-works supplement is off for this run; nothing will be offered",
                extra={
                    "event": "browse.supplement_off",
                    "reason": "no_collection" if self._offers is None else "offered_works_per_run_zero",
                },
            )
            return
        if self._discovery.get_run(run_id).kind is not RunKind.DISCOVERY:
            # A re-search and a Get look for images of works a curator already
            # named; neither is supplemented. Stated here rather than left to the
            # record layer, which refuses an offer on any other kind of run by
            # *raising* — and this runs on a worker whose caller turns a
            # ServiceError into a failed run. A Get owns its candidate works, so
            # without this guard an unresolved work in it would reach that
            # refusal and the curator would be told the Get broke.
            return
        try:
            self._offers.offer(run_id, previews)
        except CollectionBrowseFailure as exc:
            log.warning(
                "could not browse the collection for adjacent works; the run keeps what it resolved: %s",
                exc,
                extra={"event": "browse.unreachable"},
            )

    def _fetchable_citations(self, run_id: str) -> tuple[str, ...]:
        """The pages a run's search read that may reach a finder, in the search's order.

        A refused page is dropped and logged with the fetch policy's reason, and the
        rest go on: one unreachable citation says nothing about the others.
        """
        kept: list[str] = []
        for url in self._discovery.run_citations(run_id):
            try:
                kept.append(self._check_page(url))
            except UrlRefused as exc:
                log.info(
                    "not handing a cited page to the finders: %s",
                    exc,
                    extra={"event": "phase_two.page_refused", "run_id": run_id},
                )
        return tuple(kept)

    def _resolve_work(
        self,
        work: CandidateWork,
        images: PhaseTwoEngine,
        previews: PreviewCache,
        *,
        pages: tuple[str, ...] = (),
        unasked: Counter[str] | None = None,
    ) -> WorkOutcome:
        """Find and record one work's instances.

        Four outcomes, and they are genuinely different — which is why this
        returns a named one rather than a boolean with a null for "don't know".
        `RESOLVED`: an instance was found and selected. `UNRESOLVED`: the
        provider was asked and nothing usable came back — and the work's
        `unresolved_reason` says which kind of nothing, because only one of the
        routes there (`NOT_HELD`) is the signal that phase 1 may have proposed
        something that does not exist. The others mean the collection has the
        work and cannot offer it usably, or that the curator has already turned
        down everything it offered. `UNREACHABLE`:
        the provider could not be asked at all, which says nothing about the work
        and so must not be recorded as a verdict on it. `VERDICT_STOOD`: the
        curator had already decided, so whatever was found is reported and not
        applied.

        **A work the curator has already decided is not searched at all.** The
        result could not be applied to it, and recording instances against a work
        already promoted to the catalogue would leave rows no surface reaches —
        its images became `Source`s when it was accepted.

        The verdict is re-read here rather than trusted from the list, which was
        gathered before the first work was searched: on a long run that value is
        minutes stale by the time the last work is reached, so trusting it would
        make this check answer about the past. A verdict landing *during* this
        work's own search is narrower still and is refused at the write, by
        `record_image` declining a decided work and `record_resolution` declining
        to apply the outcome — so nothing here depends on winning the race.
        """
        work = self._discovery.get_candidate_work(work.id)
        if work.verdict.is_terminal:
            log.info(
                "not re-searching a work the curator has already decided; its result could not be applied",
                extra={"event": "phase_two.verdict_stands", "work_title": work.proposed_title, "verdict": str(work.verdict)},
            )
            return WorkOutcome.VERDICT_STOOD
        try:
            resolution = images.resolve(
                image_query(work.proposed_title, work.proposed_artist, work.wikidata_qid, pages=pages), work_id=work.id
            )
        except ImageSearchFailure as exc:
            if unasked is not None and isinstance(exc, SourcesNotAsked):
                unasked.update(exc.sources)
            # Two reasons a work goes unasked, logged apart: a source that was
            # down, and no wired source able to look a work like this up at all.
            unanswerable = isinstance(exc, NoSourceCanAnswer)
            log.warning(
                (
                    "no image source can look this work up; it stays pending: %s"
                    if unanswerable
                    else "could not search for a work's images; it stays pending rather than being called unresolved: %s"
                ),
                exc,
                extra={
                    "event": "phase_two.unanswerable" if unanswerable else "phase_two.unreachable",
                    "work_title": work.proposed_title,
                },
            )
            return self._kept_waiting(work, exc, previews)
        if self._sightings is not None:
            # Recorded from an attempt that answered, whatever it found. Phase 2
            # raises for one that could not be asked, and that attempt's pages go
            # with it; a later search of the work records them.
            self._sightings.record(work.wikidata_qid, resolution.pages, work_title=work.proposed_title)
        return self._settle_work(
            work,
            self._compared(work, resolution.instances, previews),
            refusals=resolution.refusals,
            named=resolution.named,
        )

    def _kept_waiting(self, work: CandidateWork, failure: ImageSearchFailure, previews: PreviewCache) -> WorkOutcome:
        """What is recorded and told of a work some source could not be asked about, where somebody asked to keep it.

        **Where the others hold a copy of the picture that is only too small, that settles
        it**: the person is shown that copy and may take it, and a work waiting with a scan
        to judge is theirs, so nothing searches for it again by itself. Of any other small
        scan nothing is recorded, nor of a work nobody asked to keep: its next search finds
        them again.
        """
        # Read again: a Keep pressed while this search ran is on the row and not on `work`.
        if isinstance(failure, FoundTooSmall) and self._discovery.get_candidate_work(work.id).keep:
            seen = self._compared(work, failure.instances, previews)
            if any(
                self._discovery.shows_what_was_pressed(work, url=one.entry.found.url, shows_picture=one.shows) for one in seen
            ):
                return self._settle_work(work, seen)
        self._discovery.keep_not_asked(
            work.id,
            sources=failure.sources if isinstance(failure, SourcesNotAsked) else (),
            retry_after=failure.retry_after,
        )
        return WorkOutcome.UNREACHABLE

    def _settle_work(
        self,
        work: CandidateWork,
        seen: Iterable[_Seen],
        *,
        refusals: frozenset[UnresolvedReason] = frozenset(),
        named: bool = False,
    ) -> WorkOutcome:
        """Record the scans found of a work and what they settle, in one act.

        Every picture has been fetched and compared by now, so nothing here waits for a museum.

        The refusals travel on because they cannot be recovered from the store:
        a result the search discarded never became a row, so which gate turned
        it away is knowable only at the attempt that made the judgement. `named`
        travels for the same reason: a record that named the work and had no size
        is one of those.
        """
        with self._discovery.one_act():
            self._record(work, seen)
            outcome = self._discovery.record_resolution(work.id, refusals=refusals, named=named)
        if not outcome.applied:
            log.info(
                "a resolution finished against a work the curator had already decided; reporting, not applying",
                extra={"event": "phase_two.verdict_stands", "work_title": work.proposed_title},
            )
            return WorkOutcome.VERDICT_STOOD
        return WorkOutcome.RESOLVED if outcome.resolution_status is ResolutionStatus.RESOLVED else WorkOutcome.UNRESOLVED

    def _compared(self, work: CandidateWork, entries: Sequence[JudgedImage], previews: PreviewCache) -> list[_Seen]:
        """Every instance judged to be this work, its picture kept and compared with the one the work's page showed.

        The picture store answers from what it keeps, fetching the preview only
        on a miss, before the row is written, so the path is recorded
        with it rather than by a second update — a row written first and patched
        after is a row that is briefly wrong, and on a crash permanently so.
        """
        pressed = self._witness.of(work.wikidata_qid, to_judge=True) if self._witness is not None and entries else None
        seen = []
        for entry in entries:
            found = entry.found
            kept_at = previews.store(found.provider, found.url, found.preview_url) if found.preview_url else None
            shows = None
            if self._witness is not None and pressed is not None:
                shows = self._witness.compare(pressed, scan=found.url, stored=kept_at).shows
            seen.append(_Seen(entry, kept_at=kept_at, shows=shows))
        return seen

    def _record(self, work: CandidateWork, seen: Iterable[_Seen]) -> None:
        """Write down each instance as it was judged and compared."""
        for one in seen:
            found = one.entry.found
            self._discovery.record_image(
                candidate_work_id=work.id,
                url=found.url,
                provider=found.provider,
                source_class=found.source_class,
                acquisition_method=found.acquisition_method,
                confidence=one.entry.confidence,
                preview_url=found.preview_url,
                preview_path=one.kept_at,
                shows_picture=one.shows,
                estimated_width=found.estimated_width,
                estimated_height=found.estimated_height,
                rights_status=found.rights_status,
                quality_score=one.entry.quality_score,
                selection_rationale=one.entry.rationale,
                # A finder that gave none was still asked, which is what an empty
                # record says and a missing one does not (`CandidateImage.facts`).
                facts=found.facts if found.facts is not None else RecordFacts(),
            )

    def _close_phase_two(
        self,
        run_id: str,
        *,
        tally: Counter[WorkOutcome],
        works: int,
        unasked: Counter[str] | None = None,
        museum: Callable[[str], str] = museum_name,
    ) -> None:
        """End the run on what phase 2 actually managed.

        **A run whose every work was unreachable failed**, and saying otherwise
        is the difference that matters here: "we looked and your paintings are
        not in the collection" and "we could not reach the collection" lead to
        opposite actions, and only the first is a fact about the works. A run
        that reached the provider for some of them completed, with the rest left
        pending and visible as such rather than silently called unresolved.
        """
        unreachable = tally[WorkOutcome.UNREACHABLE]
        if works and unreachable == works:
            self._end(
                run_id,
                self._discovery.fail_run,
                "run.failed",
                # Three agreements over one count, and a one-work run against an
                # unreachable provider is the ordinary way here — the seventh
                # site of the count's agreement, in a module that already imports
                # `counted`. Nothing announces a sentence
                # that only a failure path prints.
                f"Phase 2 could not reach an image provider for any of this Get's {counted(works, 'work')}. "
                f"{_not_asked(unasked, museum)}"
                f"Nothing is known about whether {agree(works, 'it exists', 'they exist')}; "
                f"the {noun(works, 'work')} {agree(works, 'is', 'are')} unchanged and can be re-searched.",
            )
            return
        try:
            self._discovery.complete_run(run_id, actual_cost_usd=self._spend.run_cost(run_id).direct)
        except ServiceError as exc:
            log.info("could not complete the run; it had already ended: %s", exc, extra={"event": "run.already_ended"})
            return
        self._bump()
        log.info(
            "phase 2 finished",
            extra={
                "event": "run.completed",
                "works_resolved": tally[WorkOutcome.RESOLVED],
                "works_unresolved": tally[WorkOutcome.UNRESOLVED],
                "works_unreachable": unreachable,
                # A work whose curator decided it first is neither resolved nor
                # unresolved: the search happened, or was skipped, and either way
                # nothing was written to the work. Folding it into `resolved`
                # would report a re-search as having changed something it did not.
                "works_verdict_stood": tally[WorkOutcome.VERDICT_STOOD],
            },
        )

    # -- internals ------------------------------------------------------------

    def _view(self, run_id: str) -> RunView:
        results = self._discovery.run_results(run_id)
        return RunView(
            run=results.run,
            works=results.works,
            searches_used=self._spend.searches_in_run(run_id),
            search_allowance=self._allowance_for(results.run, _searchable(results.run, results.works)),
            image_resolution_available=self._images is not None,
        )

    def _allowance_for(self, run: DiscoveryRun, works: int) -> int:
        """The two-part cap as one number, for the phases this run actually performs.

        A discovery run gets the flat phase-1 allowance plus a per-work component
        that only exists once phase 1 has said how many works there are. **A
        re-search gets only the per-work component**, because phase 1 already
        happened on its parent: granting it the flat allowance as well would
        report a bound larger than anything it could legitimately use, on the
        operation a curator can repeat as often as they like.
        """
        per_work = works * self._settings.phase2_searches_per_work
        if run.kind is not RunKind.DISCOVERY:
            # No phase 1 happened on this run: a re-search's was its parent's, and
            # a Get has none.
            return per_work
        return self._settings.phase1_search_allowance + per_work

    def _record_spend(self, run_id: str, spend: Sequence[EngineSpend]) -> None:
        """Write down what the engine spent, whether or not the run succeeded.

        Before any state change, and on every path out of the engine including
        the failing ones: a run that broke halfway still incurred what it
        incurred, and a failure path that skipped this would under-report the
        month by exactly what the failures cost.
        """
        for entry in spend:
            self._spend.record_spend(
                category=entry.category,
                cost_usd=entry.cost_usd,
                discovery_run_id=run_id,
                model_id=entry.model_id,
                input_tokens=entry.input_tokens,
                output_tokens=entry.output_tokens,
                units=entry.units,
                cost_status=entry.cost_status,
            )

    def _end(self, run_id: str, ending: Callable[..., DiscoveryRun], event: str, reason: str) -> None:
        """Move a run to a terminal state from the worker, tolerating a race.

        A curator cancelling while phase 1 was working leaves nothing to end, and
        that is an ordinary outcome rather than a second failure — so it is
        logged and dropped rather than raised into a worker that has nobody to
        raise to.

        The reason is stored on the run as well as logged, because the run is
        what a curator reads, and the log is out of their reach.

        **A blank reason is replaced here, not passed on.** The service refuses
        one, and this runs inside the worker's exception handlers: a refusal
        raised from here would escape them and leave the run in a process-held
        state with nothing working on it. An engine error with an empty message
        is the way a blank one arrives.
        """
        reason = reason.strip() or _NO_REASON
        try:
            ending(run_id, reason=reason, actual_cost_usd=self._spend.run_cost(run_id).direct)
        except ServiceError as exc:
            log.info("could not end the run; it had already ended: %s", exc, extra={"event": "run.already_ended"})
            return
        self._bump()
        log.warning(reason, extra={"event": event})

    def _transition(self, change: Callable[[str], DiscoveryRun], run_id: str, *, event: str) -> RunView:
        """Apply a curator's decision and wake anything holding on this run.

        Answers with the whole view rather than the bare record, so every action
        that acts on a run replies in the same shape `status` does. A caller that
        approved a run should not have to make a second call to learn what it
        approved, and two shapes for one entity is how a client comes to parse
        one of them wrongly.
        """
        run = change(run_id)
        self._bump()
        with run_context(run_id):
            log.info("run %s", run.status, extra={"event": event, "status": str(run.status)})
        return self._view(run_id)

    def _bump(self) -> None:
        """Announce that some run's state changed, waking every held `status`.

        Called after the write rather than inside it, and never while the
        catalogue's own lock is held: a waiter woken here goes straight to the
        store to re-read, and waking it from inside a transaction would have it
        block on the lock the waker is still holding.
        """
        with self._changed:
            self._generation += 1
            self._changed.notify_all()
