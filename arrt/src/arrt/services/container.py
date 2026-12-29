"""The services a surface is handed, and how they relate to each other.

Operation logic is split by concern rather than gathered into one class: the
catalogue owns works already accepted, discovery owns everything before
acceptance, and display owns what reaches the wall — themes, walls, and the
feed built from them. A surface takes this container
rather than any single service, so adding a concern changes the wiring here and
nothing in `create_app` or in an MCP binding — which is what keeps a surface from
quietly binding to one service and becoming the reason a second one is awkward to
add.

How the services relate is decided here, once. Both discovery and display hold
the catalogue, and neither is held by it: acceptance is a promotion *into* the
catalogue, and a theme is a grouping *of* catalogue works. Both directions are
facts about the product rather than conveniences of one call site, which is why
they are settled in one place instead of per constructor.
"""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Final, Protocol, TypedDict
from zoneinfo import ZoneInfo

# Module scope, and the three `_default_*` helpers below used to import this at
# function scope instead, explained as breaking a cycle: "config reads this
# package to compose its settings objects". It does not. `arrt.config`
# imports `manifest.builder`, `manifest.heartbeat`, `services.quality` and
# `services.runner`, and none of those reaches this module — `services/__init__`
# is a docstring. The deferral hid container→config from anything reading the
# import graph while teaching a pattern on a premise that was never true. If a
# real cycle ever appears, the fix is to move the constants, not to hide the edge.
from arrt.config import (
    DEFAULT_ACQUISITION_USER_AGENT,
    DEFAULT_MAT_IMAGE_MAX_EDGE,
    DEFAULT_MAX_IMAGE_BYTES,
    DEFAULT_MIN_FREE_BYTES,
    DEFAULT_TILE_BINARY,
    DEFAULT_TILE_MAX_PIXELS,
    DEFAULT_TILE_TIMEOUT_SECONDS,
    ORIGINALS_DIRNAME,
    PICTURES_DIRNAME,
    PREVIEWS_DIRNAME,
    TILE_CACHE_DIRNAME,
)
from arrt.library.acquisition.direct import StreamOpener
from arrt.library.acquisition.mat import MatEngine
from arrt.library.acquisition.preparation import PreparationService, PreparationSettings
from arrt.library.acquisition.queue import AcquisitionQueue
from arrt.library.acquisition.service import AcquisitionService, AcquisitionSettings
from arrt.library.acquisition.transport import no_transport
from arrt.library.acquisition.urls import Resolver, check_fetchable
from arrt.library.discovery.engine import DiscoveryEngine
from arrt.library.discovery.openrouter import KeyStatus
from arrt.library.discovery.phase_two import PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.events import WorkChange
from arrt.library.facade import LibraryFacade
from arrt.library.heresay.sender import OFF as HERESAY_OFF
from arrt.library.heresay.sender import SenderStatus
from arrt.library.registry import Registry
from arrt.library.registry.pictures import SmallPictures
from arrt.library.registry.wikipedia import Encyclopedia
from arrt.library.services.artists import ArtistService
from arrt.library.services.better_scans import BetterScanService
from arrt.library.services.beyond import BeyondService
from arrt.library.services.catalogue import CatalogueService, machine_now, new_id
from arrt.library.services.collection import CollectionService
from arrt.library.services.detail import DetailService
from arrt.library.services.discovery import DiscoveryService
from arrt.library.services.fact_sweep import FactSweep
from arrt.library.services.finds import FindsService
from arrt.library.services.get import GetService
from arrt.library.services.held_search import HeldSearchService
from arrt.library.services.identity import IdentityService
from arrt.library.services.look import LookService
from arrt.library.services.picture_mats import PictureMatService
from arrt.library.services.pictures import PictureStore, import_previews
from arrt.library.services.previews import PreviewCache
from arrt.library.services.quality import QualityProfile
from arrt.library.services.registry_search import RegistrySearchService
from arrt.library.services.registry_works import RegistryWorkService
from arrt.library.services.related import RelatedService
from arrt.library.services.review import ReviewService
from arrt.library.services.runner import DiscoveryRunner, DiscoverySettings
from arrt.library.services.scheduler import KeepsJob, PassResult, Scheduler, WatchJob
from arrt.library.services.settings import LABEL_UNITS, TIME_ZONE, Limits, SettingsService
from arrt.library.services.sightings import SightingService
from arrt.library.services.small_copies import KeptSmallPictures
from arrt.library.services.spend import SpendService
from arrt.library.services.spending import BudgetService
from arrt.library.services.survey import SurveyService
from arrt.library.services.taste import TasteService
from arrt.library.services.thumbnails import ThumbnailService, ThumbnailSettings
from arrt.library.services.topic_sweep import TopicSweep
from arrt.library.services.topics import TopicService, TopicWarming
from arrt.library.services.unattended import UnattendedAllowance
from arrt.library.services.watches import WatchService
from arrt.library.services.wikidata_match import WikidataMatchService
from arrt.library.services.witness import PictureWitness
from arrt.library.sources.loading import SourceRoster
from arrt.logs import RING, LogRing
from arrt.persistence.backup import receipt_path
from arrt.persistence.catalogue import CatalogueStore
from arrt.persistence.discovery import DiscoveryStore
from arrt.persistence.heresay_outbox import Outbox
from arrt.persistence.kept import KeptAnswers
from arrt.programming.access import PlayerAccess
from arrt.programming.clients import ClientService
from arrt.programming.display import DisplayService, DisplaySettings
from arrt.programming.feeds import SCHEDULED
from arrt.programming.store import ProgrammingStore
from arrt.services.health import HealthService
from arrt.services.life import LifeService
from arrt.services.system import SystemService
from arrt.services.tasks import TaskBoard
from arrt.services.today import TodayService

log = logging.getLogger(__name__)


class OneCatalogueFile(CatalogueStore, ProgrammingStore, Protocol):
    """The one open file, which answers the Library's protocol and Programming's.

    Named here, where both sides are composed, because nowhere else may know
    that one object serves both. When Programming's tables move to a file of
    their own, `bind` takes two stores and this type goes.
    """


#: How many scheduler passes (`PASS_SECONDS`, 300 s) a reconcile waits between
#: runs: one in six, so every thirty minutes, the first at the scheduler's first
#: pass. Measured 2026-11-20 on one developer machine (Apple silicon, in-process,
#: the suite's `ready_work` seeding, one theme per wall, every work carried by a
#: feed, nothing to fix, 7 timed passes after one warm pass), the pass held the
#: store's lock for, median / worst: 2,000 works on 4 walls 414 / 497 ms, on 12
#: walls 461 / 546 ms; 5,000 works on 4 walls 1,131 / 1,195 ms, on 12 walls
#: 1,713 / 2,525 ms (that run under other load on the machine); 85-90 % of it the
#: Library's per-work `playable` lookups. Those are now batched (five statements,
#: six with an artist, at any size), and measured the same way, old and new taking
#: turns on one seeded file with the machine loaded, the median (worst) became
#: 2,000 works on 4 walls 250 (432) ms, 5,000 on 12 walls 1,534 (2,555) ms; what is
#: left is each wall's feed read and the works' readiness, outside the store. The
#: deployment's NAS is slower than that machine, so a pass there costs more. Every
#: five minutes that was an act waiting a second or more each pass; one in six
#: keeps that rare, and the cadence stayed when the lookups were batched. A drift check tolerates the wait: what it mends is a
#: feed changed behind the server's back or an announcement a crash lost (which
#: the start's own reconcile mends first), and either is put right within half
#: an hour rather than five minutes, while every act's own publish is immediate.
RECONCILE_EVERY_PASSES: Final[int] = 6


class FeedsJob:
    """Programming's scheduled reconcile, handed to the Library's scheduler from here, the one module that sees both.

    **Every published feed made true to the Library and the catalogue, once
    every `RECONCILE_EVERY_PASSES` scheduler passes** (thirty minutes): the
    start's whole reconciliation (`FeedPublisher.reconcile`), run again, so a
    feed changed on disk behind the server's back (removed, or an entry no longer
    the Library's) is put right within that period rather than at the next start.
    It runs at the first pass, and a pass whose reconcile raised is not counted,
    so the next pass tries again. A pass between reconciles looks at no wall:
    its line says 0 due. The scheduler is the
    Library's and imports nothing of Programming (`test_seam_imports.py`); this
    adapter is its job, and reads Programming only through `DisplayService`.

    **It is an act like any other**: the reconciliation is one publishing
    transaction under the store's lock, so it waits for an act in flight to
    commit and decides from what that act wrote, never from a state an open
    transaction is changing. What it corrects is said with the event
    `feeds.reconciled`; a feed it would publish over the bound is passed over
    and said once (`feed.over_bound`). Its `scheduler.pass` line counts: due,
    the walls looked at; started, the walls whose feed was rewritten; refused,
    the works the Library will not show that some feed carried or might have.
    """

    name: Final[str] = "feeds"

    def __init__(self, display: DisplayService, *, every: int = RECONCILE_EVERY_PASSES) -> None:
        self._display = display
        self._every = every
        #: Passes since the last reconcile that ran to its end; due at once.
        self._since = every

    def run_pass(self) -> PassResult:
        if self._since < self._every:
            self._since += 1
            return PassResult(due=0, started=0, refused=0)
        done = self._display.reconcile(cause=SCHEDULED)
        self._since = 1
        return PassResult(due=done.walls, started=len(done.republished), refused=len(done.refused))


def _follow_setting(key: str, *, move_nights: Callable[[], None]) -> None:
    """What a changed setting moves: each wall's nights are published in the household's time zone, so they move with it.

    The change is stored by now, so a wall that cannot be republished must neither
    undo it nor misreport it: the scheduled reconcile puts the wall right.
    """
    if key != TIME_ZONE.key:
        return
    try:
        move_nights()
    except Exception:  # prawduct:allow prawduct/broad-except -- after the setting is stored; logged, then reconciled
        log.exception(
            "The time zone is changed, and the walls' dark hours could not be moved to it; "
            "the next reconcile puts them right.",
            extra={"event": "setting.not_followed", "setting": key},
        )


def _zone_named(name: str) -> ZoneInfo | None:
    """The household's zone from `TIME_ZONE`'s value, None while it is empty: the setting checked it names a zone."""
    return ZoneInfo(name) if name else None


class _RunnerOptions(TypedDict, total=False):
    """`DiscoveryRunner`'s arguments that `bind` passes only when asked, so the runner's own default stands otherwise."""

    check_page: Callable[[str], str]


class _AcquisitionOptions(TypedDict, total=False):
    """`AcquisitionService`'s, as `_RunnerOptions` is the runner's."""

    resolve: Resolver


@dataclass(frozen=True, slots=True)
class Services:
    """Every service the server offers, assembled over one open file."""

    catalogue: CatalogueService
    #: The Library as Programming reaches it. Held here so that a test or a
    #: binding asking "can this work go on a wall" gets the answer the manifest
    #: build gets, from the same object.
    library: LibraryFacade
    #: Which Player may read which wall, by its client's token.
    access: PlayerAccess
    #: The installed Players the server knows, and which walls each shows.
    clients: ClientService
    discovery: DiscoveryService
    #: The spend ledger: what every paid call cost, and the sums read from it.
    #: Its own service rather than part of discovery, because discovery runs,
    #: Ask and the mat all write to it, and the unattended allowance, Watches
    #: and the Spend page read it.
    spend: SpendService
    display: DisplayService
    thumbnails: ThumbnailService
    #: Works composed the way a surface showing them to a human needs them. It is
    #: its own concern rather than a method on the catalogue because it spans
    #: three of them, and because both surfaces need the identical composition —
    #: which is the same reason the service layer exists at all.
    survey: SurveyService
    #: The same composition on the other side of acceptance: proposed works and
    #: the instances found for them, each with the size it would render at and a
    #: picture small enough to travel. Separate from `survey` because they read
    #: different entities entirely — one the catalogue, one the pipeline — and a
    #: single service spanning both would hold the catalogue and discovery stores
    #: at once for no shared logic.
    review: ReviewService
    #: Every picture fetched from outside, kept for good under `ART_ROOT/pictures/`.
    #: Built whatever the deployment: one with no image source still answers
    #: review from what is kept, and fetches nothing.
    pictures: PictureStore
    #: Everything the health panel states, gathered in one call. Its own concern
    #: rather than a composite the handler assembles, because the panel is the
    #: product's only alerting surface and "which signals does it make" is a
    #: product rule — one that belongs where it can be tested without HTTP, and
    #: where the next signal is added in one place rather than two.
    health: HealthService
    #: Running a discovery run, as distinct from recording one. It sits above
    #: `discovery` rather than inside it because the record layer is deliberately
    #: synchronous and knows nothing of processes, and everything about starting
    #: work behind a handle does.
    runner: DiscoveryRunner
    #: Acquiring the master image a work was accepted for. Held beside the
    #: catalogue rather than inside it because it is the one service that reaches
    #: outside the machine to do its job — a subprocess and an HTTP transport —
    #: and the record layer is deliberately free of both.
    acquisition: AcquisitionService
    #: Turning a held original into a presentation master and a mat. Its own
    #: service rather than the tail of acquisition: a work is prepared again over its
    #: life — whenever the panel changes, the mat is re-chosen, or a rendition
    #: goes stale — while it is acquired once. Folding the two together would make
    #: every re-render look like a re-fetch to whatever reads the journal.
    preparation: PreparationService
    #: Fetching, then preparing, every accepted work that holds no image, in the
    #: background and one at a time. Built whatever the deployment;
    #: it runs only when the application is asked to start it.
    acquisition_queue: AcquisitionQueue
    #: The curator's standing judgments. Its own concern because taste outlives
    #: every thread that contributed to it: an affinity is accumulated over time,
    #: is correctable from a screen with no thread in front of it, and is what
    #: discovery consults.
    taste: TasteService
    #: Which registry item each held work and artist is (ruling 7). The
    #: curator's corrections work without a registry; matching needs one, and
    #: says so when it is absent rather than matching nothing quietly.
    identity: IdentityService
    #: The artists the library holds, and what the registry knows about each,
    #: for the Artist page. Over the same registry as `identity`.
    artists: ArtistService
    #: One registry work, for the page of a work the library may not hold, and
    #: which held works are it. Over the same registry as `artists`.
    registry_works: RegistryWorkService
    #: The mat for the page of a work the library does not hold, read off its picture.
    picture_mats: PictureMatService
    #: The registry's half of one-world search: artists and works found for a
    #: few typed words, each marked where the library holds it.
    registry_search: RegistrySearchService
    #: A Get: works chosen by their Wikidata items, turned into one run over the
    #: image sources. Over the same registry and runner as the services above.
    get: GetService
    #: A look: what the image sources hold of a work the library does not, asked
    #: before any Get and kept in memory. Over the same sources and judge as a
    #: Get's run, so what it shows is what a Get would find.
    look: LookService
    #: Better scans of works already held: looked for through `look`, fetched
    #: through `acquisition_queue`, and gone back from.
    better_scans: BetterScanService
    #: Topics: the library's, from the facet rows, and a topic's registry
    #: sections. Over the same registry as `artists`.
    topics: TopicService
    #: Keeping the library's works' topics as facets. Built whatever the
    #: registry; without one it does nothing, and the application
    #: says so once when it would have started it.
    topic_sweep: TopicSweep
    #: Filling the labels of the library's works from their museums, Wikidata and
    #: Wikipedia. Started by the application, as the topic sweep is.
    fact_sweep: FactSweep
    #: Wikidata's items for a wanted work, for the curator to pick from. Over the
    #: same registry as `identity`; says it is off without one.
    wikidata_match: WikidataMatchService
    #: The pages found for works that no installed plugin reads, by host. Over
    #: the same routing acquisition uses, so a page a plugin claims is not one.
    sightings: SightingService
    #: What is left of the month's budget, read from the provider's key, for
    #: the sidebar. Display only: nothing gates on it.
    budget: BudgetService
    #: The household's settings, read when each is used and changed from the
    #: browser or over MCP alike.
    settings: SettingsService
    #: Whether agent work may start with nobody watching, and what it has spent
    #: this month. Asked by whatever starts such work, before it starts.
    unattended: UnattendedAllowance
    #: The household's standing requests, which the scheduler re-runs with
    #: nobody watching. Written from the browser or over MCP alike.
    watches: WatchService
    #: Runs each scheduled job's pass: the Watches, then the feeds' reconcile
    #: (`FeedsJob`). Started by the app's lifespan when it is asked to schedule,
    #: as the topic sweep is.
    scheduler: Scheduler
    #: What each background job last did and does next: the loops report to
    #: it (`arrt.periodic`), and System › Tasks reads it.
    tasks: TaskBoard
    #: About, Logs and Tasks, as System's pages and `art_display` read them.
    system: SystemService
    #: What is held that a few half-remembered words fit, and what they found in it.
    held_search: HeldSearchService
    #: The held works to go to from one of them, each with what it shares.
    related: RelatedService
    #: When a work came, and when and where it has hung: the Library's half and
    #: Programming's together.
    life: LifeService
    #: What the first page shows today.
    today: TodayService
    #: The works not held that a picture leads to. Over the same registry, and
    #: the same kept answers, as `artists` and `topics`.
    beyond: BeyondService
    #: Works not held that today offers: a daily job gathers them, a page reads them.
    finds: FindsService
    #: The clock every service here was built over (`bind`'s `now`), for a
    #: composition across them that needs an instant of its own: the Library's
    #: *Last shown* narrowing (`works_filter.narrowing`).
    now: Callable[[], datetime] = machine_now

    @classmethod
    def bind(
        cls,
        *,
        catalogue: OneCatalogueFile,
        discovery: DiscoveryStore,
        display_settings: DisplaySettings,
        thumbnails: ThumbnailSettings,
        quality_profile: QualityProfile,
        engine: DiscoveryEngine,
        discovery_settings: DiscoverySettings,
        #: The settings the environment gives, by key, as text, which lock them
        #: (`library/services/settings.py`). Empty for the suites, which set no
        #: deployment; `main` passes what `Settings.from_env` read.
        settings_environment: Mapping[str, str] | None = None,
        acquisition: AcquisitionSettings | None = None,
        open_stream: StreamOpener | None = None,
        #: How a hostname becomes addresses for the fetch policy. Defaults to the
        #: system resolver, which is what a deployment wants and what a test suite
        #: must not have — a suite whose job is to be green cannot depend on DNS.
        #: Exposed here rather than left to whoever knows the attribute name: a
        #: caller reaching past this to write `acquisition._resolve` gets no error
        #: when the attribute is renamed, it just silently resolves for real again.
        resolve: Resolver | None = None,
        preparation: PreparationSettings | None = None,
        mat_engine: MatEngine | None = None,
        #: Wikidata, or None while `WIKIDATA_USER_AGENT` is unset. Never a default
        #: client, for the reason `sources` has none: a test suite must not
        #: be able to reach a foreign API through a wiring default.
        registry: Registry | None = None,
        #: Wikipedia, on the same terms as `registry` and with the same User-Agent.
        encyclopedia: Encyclopedia | None = None,
        small_pictures: SmallPictures | None = None,
        #: Where the registry pages keep answers across restarts. Defaults to
        #: keeping them for the life of the process, which is a real deployment
        #: and not a stub: it is what every registry page did before the file.
        kept: KeptAnswers | None = None,
        #: Every installed source plugin: the finders phase 2 asks, the collection
        #: a run supplements from, the readers acquisition routes a source's URL
        #: to, and what the health panel states. **The only source input**, so the
        #: four cannot disagree: a process assembled with finders and no roster
        #: would search while the panel said no plugin is installed. `None` is a
        #: process with no plugins, which is what most tests are.
        sources: SourceRoster | None = None,
        #: The clock a look's kept answers age by. Defaults to `now`; a suite
        #: moves it to expire a look without waiting six hours.
        look_now: Callable[[], datetime] | None = None,
        #: How the provider's key is asked what is left of the month, or None
        #: with no key: the budget then says nothing spends. Never a default
        #: client, for the reason `registry` has none.
        key_status: Callable[[], KeyStatus] | None = None,
        #: The month's budget on a key with no limit (`MONTHLY_BUDGET_USD`).
        monthly_budget_usd: Decimal | None = None,
        #: Heresay's queue, and how the sender says where it stands, for the
        #: health line. None states none: most suites have no queue.
        heresay: Outbox | None = None,
        heresay_sending: Callable[[], SenderStatus] = lambda: HERESAY_OFF,
        #: The lines System › Logs shows: the process's ring, which `logs.configure`
        #: installs; a suite passes one of its own to read what it logged.
        log_ring: LogRing = RING,
        #: The commit the image was built from (`ARRT_COMMIT`), for About; None when the build gave none.
        build_commit: str | None = None,
        #: The one clock every service built here reads, and the one source of
        #: every identity they mint. A deployment passes neither and gets the
        #: machine's; a suite passes its own, so what one service stamps and
        #: mints the others stamp and mint from the same clock and source.
        now: Callable[[], datetime] = machine_now,
        mint_id: Callable[[], str] = new_id,
    ) -> Services:
        """Assemble the services over an already-open file.

        The engines are injected rather than constructed here for the reason
        every foreign dependency is: a container that built its own model client
        or museum client would make "run the service layer without touching a
        foreign API" impossible to arrange, and that is the arrangement most of
        this product's tests need.

        A roster with no finder runs phase 1 and stops, which is a coherent
        deployment — and the one every test that has no business reaching a
        museum uses.
        """
        catalogue_service = CatalogueService(catalogue, art_root=thumbnails.art_root, now=now, mint_id=mint_id)
        tasks = TaskBoard()
        kept = kept or KeptAnswers.in_memory()
        # The quality profile reaches discovery for one reason: automatic
        # selection must withhold an instance below its minimum.
        sources = SourceRoster.empty() if sources is None else sources
        pool = ImageSourcePool(sources.finders, searches=discovery, now=now) if sources.finds_images else None
        discovery_service = DiscoveryService(
            discovery,
            catalogue_service,
            quality_profile,
            precedence=None if pool is None else pool.precedence,
            # `registry_works` is assigned below, before anything is searched for.
            # One that may be of something else, or that nobody could look into, stands for nothing.
            named_picture=lambda qid: (
                kept.image if (kept := registry_works.kept(qid)) is not None and kept.image_doubted is False else None
            ),
            now=now,
            mint_id=mint_id,
        )
        spend_service = SpendService(discovery, catalogue_service, now=now, mint_id=mint_id)

        # Discovery before the facade, because the facade answers where a Get
        # sent its accepted works, and only the run knows.
        settings = SettingsService(
            discovery,
            environment=settings_environment,
            limits=Limits(monthly_budget_usd=monthly_budget_usd),
            now=now,
            # `display_service` is assigned below, before anything can change a setting.
            on_changed=lambda key: _follow_setting(key, move_nights=display_service.follow_time_zone),
        )
        library = LibraryFacade(catalogue_service, discovery_service, label_units=lambda: settings.value(LABEL_UNITS))
        # A key is what `key_status` exists for: None is the keyless deployment.
        unattended = UnattendedAllowance(settings, spend_service, has_key=key_status is not None, now=now)
        # Late-bound through the lambda: the runner is built below, and a Watch's
        # run is in flight only while the runner has it in hand.
        watches = WatchService(
            discovery,
            settings,
            unattended,
            working_on=lambda run_id: runner_service.is_working_on(run_id),  # noqa: PLW0108 -- runner_service is assigned below
            now=now,
            mint_id=mint_id,
        )
        # The same open file passed as Programming's store: one object serves
        # both protocols until Programming's tables get a file of their own.
        # The household's time zone reaches Programming as a callable, as the
        # label units reach the facade: read at each build, and a change
        # republishes the walls it moves (`_follow_setting`). Never an import of
        # the Library's settings from Programming.
        display_service = DisplayService(
            catalogue,
            library,
            display_settings,
            now=now,
            mint_id=mint_id,
            time_zone=lambda: _zone_named(settings.value(TIME_ZONE)),
        )
        # Programming hears the Library's changes here, where both are composed,
        # rather than subscribing itself: the subscription is wiring, and a
        # service that wired itself could not be built for a test without it.
        library.subscribe(display_service.on_work_changed)
        thumbnail_service = ThumbnailService(catalogue_service, thumbnails)
        topic_service = TopicService(catalogue, registry, kept=kept, wanted=discovery_service)

        def identity_changed() -> None:
            # A Wikidata item set, cleared or matched changes what a work's
            # topics come from, and makes a work the queue settled under
            # another item due again (`AcquisitionQueue._standing`), and an item
            # is what a label's facts are looked up by: all three are woken, so
            # none waits for its next pass or its idle day. Each is assigned
            # below, before anything can set, clear or match one.
            topic_sweep.nudge()
            acquisition_queue.nudge()
            fact_sweep.nudge()

        def topics_swept() -> TopicWarming:
            # Each pass of the sweep ends here, its topics written: finds that had
            # nothing to go on in a library just begun look again now.
            finds_service.topics_swept()
            return topic_service.warm_offered()

        identity_service = IdentityService(
            catalogue, registry, on_changed=identity_changed, on_corrected=catalogue_service.take_back_item_facts
        )
        # The sweep's thread is the one Wikidata thread the server runs; it
        # matches the library's works and artists before each pass and warms
        # what Library › Topics offers after it, rather than starting more.
        topic_sweep = TopicSweep(catalogue, catalogue_service, registry, warm=topics_swept, identity=identity_service)
        # The Library's own announcement, heard by the Library's own sweep: an
        # accepted or restored work is asked about now rather than at the
        # interval. Identity changes reach it through `identity_changed` above.
        catalogue_service.subscribe(lambda event: topic_sweep.nudge() if event.change is WorkChange.ACCEPTED else None)
        fact_sweep = FactSweep(catalogue, catalogue_service, registry, encyclopedia, pool, now=now)
        catalogue_service.subscribe(lambda event: fact_sweep.nudge() if event.change is WorkChange.ACCEPTED else None)
        # The picture store's directory is derived, never configured, as the
        # catalogue's filename is. `art_root` is read off the thumbnail settings
        # rather than taken as an argument of its own: it is the same deployment
        # value, every catalogue path is relative to it, and it is already
        # required and validated there. A third copy would be a third chance for
        # the copies to disagree. `ReviewService` reaches it through the store.
        pictures = PictureStore(
            thumbnails.art_root / PICTURES_DIRNAME,
            art_root=thumbnails.art_root,
            sources=pool,
            now=now,
            # A temporary file's name, from the one id source: the machine's
            # gives what the store's own default gives, a uuid4's hex.
            staging_token=lambda: mint_id().replace("-", ""),
        )
        acquisition_options: _AcquisitionOptions = {} if resolve is None else {"resolve": resolve}
        acquisition_service = AcquisitionService(
            catalogue_service,
            acquisition or _default_acquisition(thumbnails.art_root),
            # Defaults to a transport that refuses rather than to a live one.
            # A server assembled without wiring one has a wiring mistake, and
            # a real client here would let that mistake reach a museum from a
            # test suite instead of failing where it was made.
            open_stream=open_stream or no_transport,
            # A source's URL reaches the reader of the plugin that claims it. A
            # plugin that claims it and is not loaded is a deployment fault named
            # by that plugin; a URL nobody claims is fetched as recorded.
            route=sources.route,
            **acquisition_options,
        )
        preparation_service = PreparationService(
            catalogue_service,
            # Defaults to an engine with no client, which is not a stub: it is
            # exactly the keyless deployment, and it produces recorded
            # dominant-colour mats. A real client here would let a wiring
            # mistake spend money from a test suite rather than failing where
            # it was made — the same reason `open_stream` defaults to refusing.
            mat_engine or _default_mat_engine(),
            preparation or _default_preparation(thumbnails.art_root),
            # The mat's cost is written to the one ledger, through its one method.
            spend=spend_service,
            # An offer of mat colours expires by the process's clock, and is named by its ids.
            now=now,
            mint_id=mint_id,
        )
        acquisition_queue = AcquisitionQueue(
            catalogue,
            catalogue_service,
            acquisition_service,
            preparation_service,
            # The health service's, which the `museum` field beside a failure
            # cause quotes, so the cause's sentence names the plugin as the
            # field does. Read when a listing is built, after `health` is.
            museum_of=lambda plugin: health.museum_of(plugin),  # noqa: PLW0108 -- health is assigned below
            clock=now,
        )
        # Acceptance, and a restore, wake the queue, as they wake the topic
        # sweep: the work is fetched now rather than at the next pass. A lost
        # announcement delays the fetch until the next start, which catches up.
        catalogue_service.subscribe(lambda event: acquisition_queue.nudge() if event.change is WorkChange.ACCEPTED else None)

        sighting_service = SightingService(discovery, catalogue, route=sources.route)
        registry_works = RegistryWorkService(catalogue, registry, kept=kept, wanted=discovery_service, profile=quality_profile)
        # One set of small copies, which a page is coloured from and a scan is compared with.
        small_copies = None if small_pictures is None else KeptSmallPictures(small_pictures, pictures)
        # One witness for a run and a look, so neither can say of a scan what the other
        # would not.
        witness = PictureWitness(registry_works, small_copies, pictures, now=now)
        # One judge for a run and a look, so the two cannot judge a find apart.
        judge = None if pool is None else PhaseTwoEngine(pool, profile=quality_profile, registry=registry)
        # One taste service, whose brief both Ask's prompt and phase 1's read.
        taste_service = TasteService(discovery, now=now, mint_id=mint_id)
        runner_options: _RunnerOptions = {} if resolve is None else {"check_page": partial(check_fetchable, resolve=resolve)}
        runner_service = DiscoveryRunner(
            discovery_service,
            spend_service,
            engine,
            discovery_settings,
            images=judge,
            previews=None if pool is None else PreviewCache(pictures),
            # Independent of the phase-2 pair: a deployment may resolve images
            # without supplementing, and a run with no collection simply offers
            # nothing.
            collection=sources.collection,
            sightings=sighting_service,
            taste=taste_service.brief,
            # An artist at a gallery phase 1 names is listed by the plugin that
            # claims the page, as acquisition would route it.
            list_works=sources.list_works,
            witness=witness,
            # The pages a run's search cited reach a plugin only past the fetch
            # policy, resolving names the way acquisition does: a suite's stated
            # answers, or the system's.
            **runner_options,
        )
        clients = ClientService(catalogue, display_settings, library, now=now, mint_id=mint_id)
        # Built before the services are gathered, because the queue's failure
        # causes name their museum by it (`museum_of` above). The receipt is
        # located off the thumbnail settings' `art_root`, as the picture store
        # is above, and for the same reason. It is not a `DisplaySettings` field
        # beside the art root the heartbeats are named from: that settings
        # object carries what the *walls'* operations need, and the backup is
        # the server's own business rather than a wall's.
        health = HealthService(
            display_service,
            backup_receipt_path=receipt_path(thumbnails.art_root),
            sources=sources,
            yields=discovery.source_yields,
            searches=discovery.search_tallies,
            pictures=pictures,
            watches=watches.reading,
            # The queue's failed works: with every Player's state, which
            # the walls' reading carries, the two halves of the one health
            # model the masthead counts.
            queue=acquisition_queue.failed_states,
            heresay=heresay,
            heresay_sending=heresay_sending,
            now=now,
        )
        artists = ArtistService(catalogue, registry, kept=kept, wanted=discovery_service, awaiting=discovery_service)
        beyond = BeyondService(
            catalogue,
            registry,
            artists=artists,
            topics=topic_service,
            works=registry_works,
            undertakings=discovery_service,
            kept=kept,
        )

        def zone() -> tzinfo:
            # Read at each asking, so a zone set in Settings moves the day at once.
            return _zone_named(settings.value(TIME_ZONE)) or UTC

        finds_service = FindsService(
            catalogue,
            registry,
            artists=artists,
            topics=topic_service,
            taste=taste_service,
            undertakings=discovery_service,
            kept=kept,
            day=lambda: now().astimezone(zone()).date(),
        )
        survey = SurveyService(catalogue_service, thumbnail_service, quality_profile, acquisition=acquisition_queue)
        look = LookService(
            works=registry_works,
            discovery=discovery_service,
            pool=pool,
            judge=judge,
            pictures=pictures,
            witness=witness,
            now=now if look_now is None else look_now,
        )
        collection = CollectionService(catalogue)
        return cls(
            catalogue=catalogue_service,
            library=library,
            # The access service asks the client service's placements who shows a
            # wall, so admission and `GET /client` cannot disagree.
            access=PlayerAccess(catalogue, clients.placements, now=now),
            clients=clients,
            discovery=discovery_service,
            spend=spend_service,
            display=display_service,
            thumbnails=thumbnail_service,
            survey=survey,
            review=ReviewService(
                discovery_service,
                catalogue=catalogue_service,
                registry_works=registry_works,
                profile=quality_profile,
                pictures=pictures,
            ),
            pictures=pictures,
            health=health,
            runner=runner_service,
            acquisition=acquisition_service,
            preparation=preparation_service,
            acquisition_queue=acquisition_queue,
            taste=taste_service,
            identity=identity_service,
            artists=artists,
            registry_works=registry_works,
            picture_mats=PictureMatService(registry_works, small_copies, kept=kept),
            registry_search=RegistrySearchService(
                catalogue, registry, kept=kept, wanted=discovery_service, awaiting=discovery_service, pictures=catalogue_service
            ),
            get=GetService(store=catalogue, discovery=discovery_service, runner=runner_service, registry=registry),
            look=look,
            better_scans=BetterScanService(
                catalogue=catalogue_service,
                works=registry_works,
                look=look,
                pictures=pictures,
                queue=acquisition_queue,
                art_root=thumbnails.art_root,
                max_side=acquisition_service.max_side,
                now=now,
            ),
            topics=topic_service,
            topic_sweep=topic_sweep,
            fact_sweep=fact_sweep,
            wikidata_match=WikidataMatchService(discovery_service, registry),
            sightings=sighting_service,
            budget=BudgetService(key_status, monthly_budget_usd=monthly_budget_usd),
            settings=settings,
            unattended=unattended,
            watches=watches,
            scheduler=Scheduler(
                [
                    WatchJob(
                        watches,
                        unattended,
                        runner_service,
                        settings,
                        estimate=lambda: discovery_settings.phase1_estimate_usd,
                    ),
                    KeepsJob(discovery_service, runner_service),
                    FeedsJob(display_service),
                ]
            ),
            tasks=tasks,
            system=SystemService(tasks=tasks, ring=log_ring, art_root=thumbnails.art_root, commit=build_commit, now=now),
            held_search=HeldSearchService(catalogue),
            related=RelatedService(collection),
            life=LifeService(catalogue_service, display_service),
            today=TodayService(
                collection=collection,
                display=display_service,
                discovery=discovery_service,
                taste=taste_service,
                details=DetailService(thumbnail_service),
                survey=survey,
                now=now,
                time_zone=zone,
            ),
            beyond=beyond,
            finds=finds_service,
            now=now,
        )

    def reconcile(self) -> None:
        """Repair whatever the file on disk may predate. Run once, as the server starts.

        A catalogue file outlives any single version of this code, so a rule
        added after a file was written has to be brought to that file rather than
        assumed of it. Each service owns the repairs for its own records; this is
        the one call a process start has to remember, so a service gaining a
        repair does not mean an entry point gaining a line.

        **The display service reconciles too, and for a different reason**: not
        a rule the file predates, but an announcement it may have missed. The
        Library tells Programming when a work changes, after the change commits,
        and a crash between the two loses the announcement. So every start takes
        any work the Library now refuses off every published manifest and pin,
        offers any accepted work never offered its theme (the default, or the
        one its Get named), and publishes the hung theme's feed for any wall
        with a theme hung and none on disk, so a lost announcement delays a
        correction until the next reconcile (the start's, or `FeedsJob`'s: the
        first scheduler pass, then every sixth) rather than leaving it undone. A
        lost addition reaches the wall at its next roll. A theme that keeps
        itself in order is put back in it, for a year or a school whose
        announcement was lost.
        """
        self.discovery.reconcile()
        # After discovery's own repairs, so the verdicts it reads are settled.
        self.taste.reobserve()
        # Before anything serves: a write the last process died in leaves a
        # temporary file, and the old preview directory's files are moved into
        # the store and their rows repointed, so a card is answered from the
        # store from the first request.
        self.pictures.clean()
        import_previews(self.pictures, self.discovery, legacy=self.pictures.art_root / PREVIEWS_DIRNAME)
        # Mats darker than the floor, all of them older than it, are chosen
        # again: a queue row each, the queue's `prepare` choosing. Nothing is
        # done here; the queue does it once serving.
        self.acquisition_queue.owe_mats_over_the_floor()
        # And every work with no presentation master made from its Original,
        # the same way: the queue's `prepare` makes it.
        self.acquisition_queue.owe_presentation_masters()
        # And every work with a master but no palette read by today's rule: free,
        # read from the master by the same `prepare`.
        self.acquisition_queue.owe_palettes()
        # And every work whose image or master the rows name and the disk lacks,
        # which a catalogue restored without its image tree leaves: the queue
        # fetches the image again and remakes the master.
        self.acquisition_queue.owe_missing_files()
        # And the tile cache loses the tiles of every source the queue will not
        # fetch from again on its own, before the queue's thread starts writing.
        self.acquisition_queue.sweep_tile_cache()
        # Before the walls, and outside their `OSError` guard: it writes no
        # manifest, only the catalogue, and a failure here is one to see.
        self.display.catch_up_offers()
        # For an archive whose announcement was lost, as above.
        self.display.drop_archived_covers()
        # For a year or a school whose announcement was, and for a rule this
        # release orders by differently from the last. Inside the walls' guard
        # below, since it publishes.
        try:
            self.display.keep_in_order()
            self.display.reconcile()
        except OSError:
            # A manifest that cannot be rewritten (a full disk, a directory gone
            # read-only) must not keep the curation interface down: the wall
            # goes on showing its last manifest, which is where it would be with
            # the server stopped, and the interface is where a curator finds out
            # why. The reconciliation is one act (`FeedPublisher.publishing`):
            # every feed it decided is written beside its file first, and a
            # write that fails there removes those and rolls the act back, so
            # no wall's feed has changed and the next reconcile (the scheduler's, within half an hour) tries again.
            log.exception("Could not reconcile the walls' manifests against the Library at startup; serving anyway.")
        # Last, because it starts work behind this call: the searches the last
        # process died in have ended and the picture store is clean, and a work
        # asked to be kept is searched for again.
        self.runner.resume_kept()


def _default_acquisition(art_root: Path) -> AcquisitionSettings:
    """Acquisition settings for a caller that expressed no preference.

    Every value here is a library default rather than a deployment value, which
    is right for a test and wrong for the Pi — so the entry point passes its own,
    resolved from the environment like everything else it configures.
    """
    return AcquisitionSettings(
        art_root=art_root,
        originals_path=art_root / ORIGINALS_DIRNAME,
        tile_cache_path=art_root / TILE_CACHE_DIRNAME,
        user_agent=DEFAULT_ACQUISITION_USER_AGENT,
        tile_binary=DEFAULT_TILE_BINARY,
        tile_max_pixels=DEFAULT_TILE_MAX_PIXELS,
        tile_timeout_seconds=DEFAULT_TILE_TIMEOUT_SECONDS,
        max_image_bytes=DEFAULT_MAX_IMAGE_BYTES,
        min_free_bytes=DEFAULT_MIN_FREE_BYTES,
    )


def _default_mat_engine() -> MatEngine:
    """A mat engine for a caller that wired no model client.

    **No client is a real deployment, not a stub.** A server with no
    `OPENROUTER_API_KEY` serves its whole catalogue and pays for nothing; works
    acquired there get dominant-colour mats recorded as such. So the default is
    that deployment rather than something that would fail if used.
    """
    return MatEngine(None, image_max_edge=DEFAULT_MAT_IMAGE_MAX_EDGE)


def _default_preparation(art_root: Path) -> PreparationSettings:
    """Preparation settings for a caller that expressed no preference: the root, which is all there is."""
    return PreparationSettings(art_root=art_root)
