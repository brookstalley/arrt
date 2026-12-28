"""A look at a work the library does not hold: what each image source holds, before any Get.

The service is built here over its own finders and a clock the test moves, so the
cache's ages are stated rather than waited for. Its asks run on its own threads,
as they do in the server; a held look (`hold=`) is how a test waits for them.
"""

import logging
import threading
import time
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fakes import (
    FakePictures,
    FakeRegistry,
    a_decodable_jpeg,
    a_detail,
    a_painting,
    a_roster,
    an_image,
    as_jpeg,
    counted_tokens,
)

from arrt.config import PICTURES_DIRNAME
from arrt.library.discovery.images import FoundImage, ImageQuery, ImageQueryUnanswerable, ImageSearchFailure
from arrt.library.discovery.phase_two import PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.registry import CommonsFile, ItemId, RegistryCreator, RegistryText, RegistryUnavailable, RegistryWork
from arrt.library.services import look as look_module
from arrt.library.services.discovery import ChosenWork
from arrt.library.services.look import (
    ANSWER_KEPT_FOR,
    INLINED,
    LOOK_HOLD_SECONDS,
    MAX_LOOKS,
    MODEL_LOOK_BUDGET_SECONDS,
    PICTURES_WAIT_EVENT,
    PREVIEW_FETCHES_AT_ONCE,
    UNREACHABLE_KEPT_FOR,
    UNWATCHED_AFTER,
    Inlined,
    LookService,
    LookState,
    LookView,
    PreviewFetches,
    SourceState,
)
from arrt.library.services.pictures import PictureStore, picture_key
from arrt.library.services.registry_works import RegistryWorkService, RegistryWorkState, RegistryWorkView
from arrt.library.services.small_copies import KeptSmallPictures
from arrt.library.services.witness import PictureWitness
from arrt.logs import RunCorrelationFilter
from arrt.mcp import bindings
from arrt.persistence.discovery_records import InitiatedBy, RunStatus
from arrt.persistence.kept import KeptAnswers
from arrt.services.errors import ServiceError

TANTRA = ItemId("Q20267229")
SLEEP = ItemId("Q1003")
BILLE = RegistryCreator(qid=ItemId("Q5001"), name=RegistryText("Ejler Bille"))

#: How long a test waits for the look's own threads, at most. Generous, because a
#: loaded CI runner is slow; a passing test never waits it out.
SETTLE = 10.0


def a_work(qid: str, title: str, *, creators: tuple[RegistryCreator, ...] = (BILLE,)) -> RegistryWork:
    return RegistryWork(qid=ItemId(qid), title=RegistryText(title), sitelinks=3, creators=creators)


class Clock:
    """The look's clock, moved by the test."""

    def __init__(self) -> None:
        self.at = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.at

    def advance(self, **delta: float) -> None:
        self.at += timedelta(**delta)


class Source:
    """An image source answering by title, which counts its asks and can be held at a gate.

    `blocks` names titles whose ask waits at `gate` until the test opens it, so a
    test can hold a source busy while it arranges what happens next.
    """

    def __init__(
        self,
        provider: str = "smk",
        holdings: dict[str, Sequence[FoundImage]] | None = None,
        *,
        fails: bool = False,
        declines: bool = False,
        blocks: frozenset[str] = frozenset(),
    ) -> None:
        self._provider = provider
        self.holdings = holdings or {}
        self.fails = fails
        self.declines = declines
        self.blocks = blocks
        self.gate = threading.Event()
        self.entered = threading.Event()
        self.asked: list[ImageQuery] = []
        self.fetched: list[str] = []
        #: What a preview shows, by the address of the scan it is of; a flat colour otherwise.
        self.pictures: dict[str, bytes] = {}

    @property
    def provider(self) -> str:
        return self._provider

    def find_images(self, query: ImageQuery) -> Sequence[FoundImage]:
        self.asked.append(query)
        self.entered.set()
        if query.title in self.blocks:
            assert self.gate.wait(SETTLE), "the test never opened the gate"
        if self.fails:
            raise ImageSearchFailure(f"{self._provider} is down")
        if self.declines:
            raise ImageQueryUnanswerable(f"{self._provider} looks works up by item only")
        return tuple(self.holdings.get(query.title, ()))

    def fetch_preview(self, url: str) -> bytes | None:
        self.fetched.append(url)
        return self.pictures.get(url) or a_decodable_jpeg()

    def titles_asked(self) -> list[str]:
        return [query.title for query in self.asked]


def smk_image(title: str, *, artist: str | None = "Ejler Bille", width: int = 2201, height: int = 2221) -> FoundImage:
    return an_image(
        title,
        artist=artist,
        width=width,
        height=height,
        provider="smk",
        url=f"https://open.smk.dk/artwork/image/{title.replace(' ', '-')}/{width}",
    )


@pytest.fixture
def registry() -> FakeRegistry:
    return FakeRegistry(works={TANTRA: a_work(TANTRA, "Tantra-Vision"), SLEEP: a_work(SLEEP, "Sleep")})


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def build(services, settings, registry, clock):
    """A look over these finders, the server's own registry pages, discovery and picture store."""

    def build(
        *finders, pool: ImageSourcePool | None = None, preview_fetches: int = PREVIEW_FETCHES_AT_ONCE, small=None
    ) -> LookService:
        """A look over `finders`, or over `pool` when the test needs to share it with a run."""
        pool = pool or ImageSourcePool(finders)
        # The server's store directory, fetching from these finders, as the
        # the server's store fetches from the pool its looks ask.
        pictures = PictureStore(
            services.pictures.art_root / PICTURES_DIRNAME,
            art_root=services.pictures.art_root,
            sources=pool,
            now=clock,
            staging_token=counted_tokens(),
        )
        return LookService(
            works=services.registry_works,
            discovery=services.discovery,
            pool=pool,
            judge=PhaseTwoEngine(pool, profile=settings.quality_profile, registry=registry),
            pictures=pictures,
            now=clock,
            preview_fetches=preview_fetches,
            witness=PictureWitness(
                services.registry_works, None if small is None else KeptSmallPictures(small, pictures), pictures, now=clock
            ),
        )

    return build


def until(condition, *, within: float = SETTLE) -> None:
    deadline = time.monotonic() + within
    while not condition():
        assert time.monotonic() < deadline, "the look's threads never got there"
        time.sleep(0.01)


# -- what it says --------------------------------------------------------------------


def test_a_source_holding_the_work_is_found_with_a_key_per_picture(build):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})

    view = build(smk).look(TANTRA, hold=SETTLE)

    assert view.state is LookState.ANSWERED
    (source,) = view.sources
    assert (source.provider, source.state) == ("smk", SourceState.FOUND)
    (picture,) = view.pictures
    found = picture.judged.found
    assert picture.key == picture_key("smk", found.url)
    assert found.estimated_width == 2201
    assert "matching the requested title and artist" in picture.judged.rationale
    assert view.note is None


def test_a_find_by_another_artist_is_refused_shown_as_such_and_has_no_key(build):
    """Phase 2's identity gate, applied: the title held under another name is not the work."""
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision", artist="Somebody Else")]})
    look = build(smk)

    view = look.look(TANTRA, hold=SETTLE)

    (source,) = view.sources
    assert source.state is SourceState.REFUSED
    assert view.pictures == ()
    assert [str(reason) for reason in source.refusals] == ["identity_refused"]
    refused_url = smk.holdings["Tantra-Vision"][0].url
    assert look.picture(TANTRA, picture_key("smk", refused_url)) is None, "a refused find has no picture to serve"


def test_a_source_holding_only_other_works_holds_none(build):
    smk = Source(holdings={"Tantra-Vision": [smk_image("A Different Painting")]})

    view = build(smk).look(TANTRA, hold=SETTLE)

    assert view.sources[0].state is SourceState.HOLDS_NONE
    assert view.note == "No image source holds a picture of this work now."


def test_a_source_that_cannot_look_the_work_up_says_so_and_is_kept(build, clock):
    commons = Source("commons", declines=True)
    look = build(commons)

    first = look.look(TANTRA, hold=SETTLE)
    clock.advance(hours=5)
    again = look.look(TANTRA, hold=SETTLE)

    assert first.sources[0].state is SourceState.CANNOT
    assert again.sources[0].state is SourceState.CANNOT
    assert len(commons.asked) == 1, "'can't look this up' is an answer, kept as one"


def test_one_source_failing_leaves_the_others_answers_standing(build):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})
    met = Source("met", fails=True)

    view = build(smk, met).look(TANTRA, hold=SETTLE)

    states = {source.provider: source.state for source in view.sources}
    assert states == {"smk": SourceState.FOUND, "met": SourceState.UNREACHABLE}
    assert len(view.pictures) == 1


# -- the cache -------------------------------------------------------------------------


def test_an_answer_is_kept_six_hours_and_asked_again_after(build, clock):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})
    look = build(smk)
    look.look(TANTRA, hold=SETTLE)

    clock.advance(seconds=ANSWER_KEPT_FOR.total_seconds() - 60)
    kept = look.look(TANTRA, hold=SETTLE)
    assert len(smk.asked) == 1
    assert kept.sources[0].state is SourceState.FOUND

    clock.advance(seconds=120)
    look.look(TANTRA, hold=SETTLE)
    assert len(smk.asked) == 2


def test_holds_nothing_is_kept_as_an_answer(build, clock):
    smk = Source()
    look = build(smk)
    look.look(TANTRA, hold=SETTLE)

    clock.advance(hours=5)
    view = look.look(TANTRA, hold=SETTLE)

    assert view.sources[0].state is SourceState.HOLDS_NONE
    assert len(smk.asked) == 1


def test_a_failure_is_kept_ten_minutes_and_never_as_holding_none(build, clock):
    met = Source("met", fails=True)
    look = build(met)

    first = look.look(TANTRA, hold=SETTLE)
    (source,) = first.sources
    assert source.state is SourceState.UNREACHABLE
    assert source.retry_at == clock() + UNREACHABLE_KEPT_FOR
    assert first.note == "No image source that answered holds a picture of this work now."

    clock.advance(minutes=9)
    assert look.look(TANTRA, hold=SETTLE).sources[0].state is SourceState.UNREACHABLE
    assert len(met.asked) == 1

    met.fails = False
    clock.advance(minutes=2)
    after = look.look(TANTRA, hold=SETTLE)
    assert len(met.asked) == 2
    assert after.sources[0].state is SourceState.HOLDS_NONE


def test_the_least_recently_looked_at_work_is_forgotten_past_the_bound(build, registry):
    qids = [ItemId(f"Q{900000 + n}") for n in range(MAX_LOOKS + 1)]
    for qid in qids:
        registry.works[qid] = a_work(qid, f"Work {qid}")
    smk = Source()
    look = build(smk)
    for qid in qids:
        look.look(qid, hold=SETTLE)
    assert len(smk.asked) == MAX_LOOKS + 1

    look.look(qids[1], hold=SETTLE)
    assert len(smk.asked) == MAX_LOOKS + 1, "the second-oldest is still kept"
    look.look(qids[0], hold=SETTLE)
    assert len(smk.asked) == MAX_LOOKS + 2, "the oldest was dropped when the bound was passed"


def test_a_second_look_joins_the_first_and_the_source_is_asked_once(build):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]}, blocks=frozenset({"Tantra-Vision"}))
    look = build(smk)

    first = look.look(TANTRA)
    assert smk.entered.wait(SETTLE)
    second = look.look(TANTRA)
    smk.gate.set()
    settled = look.look(TANTRA, hold=SETTLE)

    assert first.state is LookState.ASKING
    assert second.state is LookState.ASKING
    assert second.sources[0].state is SourceState.ASKING
    assert settled.sources[0].state is SourceState.FOUND
    assert len(smk.asked) == 1


def test_an_ask_queued_for_a_work_nobody_is_looking_at_is_dropped_before_it_starts(build, clock, caplog):
    smk = Source(blocks=frozenset({"Tantra-Vision"}))
    look = build(smk)
    look.look(TANTRA)
    assert smk.entered.wait(SETTLE)
    look.look(SLEEP)  # queued behind Tantra-Vision at the one source

    clock.advance(seconds=UNWATCHED_AFTER.total_seconds() + 1)
    with caplog.at_level(logging.INFO, logger="arrt.library.services.look"):
        smk.gate.set()
        until(lambda: any(getattr(r, "event", None) == "look.abandoned" for r in caplog.records))

    assert smk.titles_asked() == ["Tantra-Vision"], "nobody was waiting for Sleep, so nobody asked"
    again = look.look(SLEEP, hold=SETTLE)
    assert smk.titles_asked() == ["Tantra-Vision", "Sleep"], "looking again queues it again"
    assert again.sources[0].state is SourceState.HOLDS_NONE


def test_an_ask_that_has_started_finishes_and_is_kept_even_when_nobody_waits(build, clock):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]}, blocks=frozenset({"Tantra-Vision"}))
    look = build(smk)
    look.look(TANTRA)
    assert smk.entered.wait(SETTLE)

    clock.advance(seconds=UNWATCHED_AFTER.total_seconds() + 1)
    smk.gate.set()
    view = look.look(TANTRA, hold=SETTLE)

    assert view.sources[0].state is SourceState.FOUND
    assert len(smk.asked) == 1


def test_a_run_asking_a_source_goes_first_and_the_look_waits_behind_it(build):
    """A Get's run is what a curator pressed for; a look's question waits until the run is done with the source."""
    smk = Source(blocks=frozenset({"A Work A Run Wants"}))
    pool = ImageSourcePool([smk])
    look = build(pool=pool)
    run = threading.Thread(target=lambda: pool.find_images(ImageQuery(title="A Work A Run Wants")), daemon=True)
    run.start()
    assert smk.entered.wait(SETTLE)

    asking = look.look(TANTRA)
    time.sleep(0.5)
    assert smk.titles_asked() == ["A Work A Run Wants"], "the look asked while a run was using the source"
    assert asking.sources[0].state is SourceState.ASKING

    smk.gate.set()
    run.join(SETTLE)
    look.look(TANTRA, hold=SETTLE)
    assert smk.titles_asked() == ["A Work A Run Wants", "Tantra-Vision"]


# -- its question is a Get's ----------------------------------------------------------


@pytest.fixture
def got_registry(registry) -> FakeRegistry:
    # Padded, as a label can be: a Get's row stores it stripped, and the look must ask the same.
    registry.works[TANTRA] = a_work(TANTRA, "  Tantra-Vision ")
    return registry


@pytest.fixture
def get_source() -> Source:
    return Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})


@pytest.fixture
def sources(got_registry, get_source):
    """The server's own sources, which a Get's run asks: here, `get_source`."""
    return a_roster(get_source)


def test_the_look_asks_the_sources_exactly_what_a_get_of_the_work_asks(services, build, get_source):
    outcome = services.get.start([TANTRA], initiated_by=InitiatedBy.WEB_UI)
    assert outcome.run is not None
    until(lambda: services.runner.run_status(outcome.run.id, wait=False).run.status is not RunStatus.RESOLVING_IMAGES)
    (get_query,) = get_source.asked

    look_source = Source()
    build(look_source).look(TANTRA, hold=SETTLE)
    (look_query,) = look_source.asked

    assert look_query == get_query
    assert look_query.title == "Tantra-Vision"


# -- what it asks nothing for ------------------------------------------------------------


def test_a_work_a_get_is_already_asking_about_asks_nothing(services, build, sources):
    services.discovery.start_get_run(works=[ChosenWork(TANTRA, "Tantra-Vision")], initiated_by=InitiatedBy.WEB_UI)
    smk = Source()

    view = build(smk).look(TANTRA, hold=SETTLE)

    assert view.state is LookState.BEING_GOT
    assert view.note == "A Get is already asking the sources about this work."
    assert smk.asked == []


def test_a_held_work_asks_nothing_and_names_the_library_s_works(services, build, ready_work):
    work = ready_work()
    services.identity.set_work_identity(work.id, TANTRA)
    smk = Source()

    view = build(smk).look(TANTRA, hold=SETTLE)

    assert view.state is LookState.HELD
    assert view.held == (work.id,)
    assert smk.asked == []


def test_a_work_wikidata_has_no_item_for_asks_nothing(build):
    smk = Source()

    view = build(smk).look("Q1999", hold=SETTLE)

    assert view.state is LookState.NOT_FOUND
    assert smk.asked == []


def test_a_malformed_qid_is_refused(build):
    with pytest.raises(ServiceError, match="not a Wikidata item id"):
        build(Source()).look("tantra")


# -- pictures ---------------------------------------------------------------------------


def test_a_picture_is_served_from_the_store_only_for_a_key_this_work_s_look_names(build, registry, clock):
    registry.works[SLEEP] = a_work(SLEEP, "Sleep")
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")], "Sleep": [smk_image("Sleep")]})
    look = build(smk)
    tantra = look.look(TANTRA, hold=SETTLE).pictures[0].key
    sleep = look.look(SLEEP, hold=SETTLE).pictures[0].key

    served = look.picture(TANTRA, tantra)
    assert served is not None
    assert served.data.startswith(b"\xff\xd8\xff")
    assert look.picture(TANTRA, sleep) is None, "another work's key"
    assert look.picture(TANTRA, "0" * 64) is None, "a key no look names"
    assert len(smk.fetched) == 1, "only the picture served was fetched"

    look.picture(TANTRA, tantra, enlarged=True)
    assert len(smk.fetched) == 1, "the store answers the second ask, at either size"

    clock.advance(seconds=ANSWER_KEPT_FOR.total_seconds() + 1)
    assert look.picture(TANTRA, tantra) is None, "a key from a look no longer kept"


def test_the_look_writes_nothing_to_the_catalogue(build, catalogue_file):
    def every_row() -> dict[str, list]:
        tables = [row["name"] for row in catalogue_file.select_rows("SELECT name FROM sqlite_master WHERE type = 'table'")]
        rows = {}
        for table in tables:
            statement = f"SELECT * FROM {table}"  # noqa: S608 -- names are sqlite_master's own, read just above
            rows[table] = sorted(map(repr, catalogue_file.select_rows(statement)))
        return rows

    before = every_row()
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})
    look = build(smk)
    view = look.look(TANTRA, hold=SETTLE)
    look.picture(TANTRA, view.pictures[0].key)

    assert view.pictures, "the look found something, so a write would have had something to write"
    assert every_row() == before


def test_a_look_s_lines_carry_its_qid(build, caplog):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})
    caplog.handler.addFilter(RunCorrelationFilter())
    with caplog.at_level(logging.INFO):
        build(smk).look(TANTRA, hold=SETTLE)

    answered = [r for r in caplog.records if getattr(r, "event", None) == "look.source_answered"]
    started = [r for r in caplog.records if getattr(r, "event", None) == "look.started"]
    assert [r.look_qid for r in answered] == [TANTRA]
    assert [r.look_qid for r in started] == [TANTRA]


def test_two_answers_judged_at_once_ask_the_registry_for_the_work_s_pages_once(settings, registry):
    """A look judges each source's answer on that source's thread, against one link per work."""
    entered, release = threading.Event(), threading.Event()
    asked = registry.pages_about

    def slowly(qid):
        entered.set()
        assert release.wait(SETTLE)
        return asked(qid)

    registry.pages_about = slowly
    pool = ImageSourcePool([Source()])
    link = PhaseTwoEngine(pool, profile=settings.quality_profile, registry=registry).link(
        ImageQuery(title="Tantra-Vision", qid=TANTRA)
    )
    answers: list[str | None] = []
    first = threading.Thread(target=lambda: answers.append(link.unlinked("https://a.example/1")))
    second = threading.Thread(target=lambda: answers.append(link.unlinked("https://a.example/2")))
    first.start()
    assert entered.wait(SETTLE)
    second.start()
    time.sleep(0.2)
    release.set()
    first.join(SETTLE)
    second.join(SETTLE)

    assert registry.pages_asked == [TANTRA]
    assert answers == ["not_recorded", "not_recorded"]


# -- review fixes: the slot's state, the link's lifetime, the branches nothing reached ----


def test_a_look_arriving_as_an_unwatched_ask_is_dropped_keeps_the_source_and_gets_it_asked(build, clock, monkeypatch):
    """The drop is decided, then a held look arrives, then the drop would land: the look must win.

    Deterministic: the drop is held at its door until the held look has
    registered as watching, which is exactly the interleaving a poll can hit.
    """
    smk = Source(holdings={"Sleep": [smk_image("Sleep")]}, blocks=frozenset({"Tantra-Vision"}))
    look = build(smk)
    look.look(TANTRA)
    assert smk.entered.wait(SETTLE)
    look.look(SLEEP)  # queued behind Tantra-Vision, then left unwatched
    clock.advance(seconds=UNWATCHED_AFTER.total_seconds() + 1)

    held: list = []
    drop = look._abandon

    def a_look_arrives_first(entry, provider, why):
        waiter = threading.Thread(target=lambda: held.append(look.look(SLEEP, hold=SETTLE)), daemon=True)
        waiter.start()
        until(lambda: look._looks[SLEEP].watchers > 0)
        return drop(entry, provider, why)

    monkeypatch.setattr(look, "_abandon", a_look_arrives_first)
    smk.gate.set()
    until(lambda: held)

    (view,) = held
    assert [source.provider for source in view.sources] == ["smk"], "the source vanished from the held look"
    assert view.sources[0].state is SourceState.FOUND, "the watched ask was dropped rather than made"
    assert smk.titles_asked() == ["Tantra-Vision", "Sleep"]


def test_every_configured_source_has_a_row_even_before_its_slot_exists(build):
    smk, met = Source(blocks=frozenset({"Tantra-Vision"})), Source("met", blocks=frozenset({"Tantra-Vision"}))
    look = build(smk, met)
    look.look(TANTRA)
    with look._changed:
        del look._looks[TANTRA].slots["met"]  # as a dropped ask leaves it
        view = look._view(look._looks[TANTRA], look._pool, look._judge)
    smk.gate.set()
    met.gate.set()

    assert [(source.provider, source.state) for source in view.sources] == [
        ("smk", SourceState.ASKING),
        ("met", SourceState.ASKING),
    ]
    assert view.state is LookState.ASKING


def test_a_registry_outage_while_judging_is_not_kept_for_hours_and_a_later_look_asks_again(build, registry, clock):
    """A differently titled find on the item's page is linked only if Wikidata answers which pages describe the work."""
    page = "https://open.smk.dk/artwork/image/KMS8010"
    registry.pages[TANTRA] = [page]
    smk = Source(holdings={"Tantra-Vision": [an_image("Tantrisk syn", artist="Ejler Bille", provider="smk", url=page)]})
    asked = registry.pages_about

    def down(qid):
        raise RegistryUnavailable("Wikidata is down")

    registry.pages_about = down
    look = build(smk)
    during = look.look(TANTRA, hold=SETTLE)
    assert during.sources[0].state is SourceState.HOLDS_NONE

    registry.pages_about = asked
    clock.advance(seconds=UNREACHABLE_KEPT_FOR.total_seconds() + 1)
    after = look.look(TANTRA, hold=SETTLE)

    assert len(smk.asked) == 2, "an answer shaped by an outage is kept only as long as an outage is"
    assert after.sources[0].state is SourceState.FOUND, "the second ask judged against the link built during the outage"


def test_an_outage_answer_that_found_a_picture_is_kept_ten_minutes_and_the_re_ask_finds_the_one_it_missed(build, registry, clock):
    """A source holding the work under its title and under another title that only the item's page names.

    While Wikidata is down the title match is found and the other refused; that
    answer found something, and is still kept only as long as an outage is, so
    the look after the registry recovers finds both.
    """
    page = "https://open.smk.dk/artwork/image/KMS8010"
    registry.pages[TANTRA] = [page]
    smk = Source(
        holdings={
            "Tantra-Vision": [
                smk_image("Tantra-Vision"),
                an_image("Tantrisk syn", artist="Ejler Bille", provider="smk", url=page),
            ]
        }
    )
    asked = registry.pages_about

    def down(qid):
        raise RegistryUnavailable("Wikidata is down")

    registry.pages_about = down
    look = build(smk)
    during = look.look(TANTRA, hold=SETTLE)
    assert during.sources[0].state is SourceState.FOUND
    assert len(during.pictures) == 1, "the find only the item's page links is refused while the page cannot be read"

    registry.pages_about = asked
    clock.advance(seconds=UNREACHABLE_KEPT_FOR.total_seconds() + 1)
    after = look.look(TANTRA, hold=SETTLE)

    assert len(smk.asked) == 2, "an outage answer that found something is kept only as long as an outage is"
    assert len(after.pictures) == 2, "the re-ask after recovery finds the picture the outage answer missed"


def test_a_names_outage_while_judging_is_not_kept_for_hours_and_a_later_look_asks_again(build, registry, clock):
    """A find on the item's page under another name for the artist passes only if Wikidata answers the creator's names."""
    page = "https://open.smk.dk/artwork/image/KMS8010"
    registry.pages[TANTRA] = [page]
    registry.names[TANTRA] = {BILLE.qid: {"Ejler Bille", "Ejler Bille Petersen"}}
    smk = Source(holdings={"Tantra-Vision": [an_image("Tantra-Vision", artist="Ejler Bille Petersen", provider="smk", url=page)]})
    asked = registry.creator_names

    def down(qid):
        raise RegistryUnavailable("Wikidata is down")

    registry.creator_names = down
    look = build(smk)
    during = look.look(TANTRA, hold=SETTLE)
    assert during.sources[0].state is SourceState.REFUSED

    registry.creator_names = asked
    clock.advance(seconds=UNREACHABLE_KEPT_FOR.total_seconds() + 1)
    after = look.look(TANTRA, hold=SETTLE)

    assert len(smk.asked) == 2, "an answer shaped by an outage is kept only as long as an outage is"
    assert after.sources[0].state is SourceState.FOUND


def test_a_finder_fault_turns_its_row_unreachable_at_warning_and_never_leaves_it_asking(build, caplog):
    class Broken(Source):
        def find_images(self, query):
            raise RuntimeError("a defect in the finder")

    with caplog.at_level(logging.INFO):
        view = build(Broken("broken")).look(TANTRA, hold=SETTLE)

    assert view.sources[0].state is SourceState.UNREACHABLE
    (line,) = [r for r in caplog.records if getattr(r, "event", None) == "look.source_unreachable"]
    assert line.levelno == logging.WARNING
    assert line.exc_info is not None


def test_a_source_that_could_not_be_asked_logs_it_at_warning(build, caplog):
    with caplog.at_level(logging.INFO):
        build(Source("met", fails=True)).look(TANTRA, hold=SETTLE)

    (line,) = [r for r in caplog.records if getattr(r, "event", None) == "look.source_unreachable"]
    assert (line.levelno, line.provider) == (logging.WARNING, "met")


def test_a_look_thread_that_dies_turns_its_rows_unreachable(build, monkeypatch):
    smk = Source()
    look = build(smk)

    def dies(provider, *, timeout):
        raise RuntimeError("the wait broke")

    monkeypatch.setattr(look._pool, "wait_for_runs", dies)
    view = look.look(TANTRA, hold=SETTLE)

    assert view.state is LookState.ANSWERED
    assert view.sources[0].state is SourceState.UNREACHABLE
    assert smk.asked == []


def test_a_look_thread_that_never_starts_turns_its_row_unreachable(services, settings, registry, clock):
    def cannot_start(_work):
        raise RuntimeError("can't start new thread")

    pool = ImageSourcePool([Source()])
    look = LookService(
        works=services.registry_works,
        discovery=services.discovery,
        pool=pool,
        judge=PhaseTwoEngine(pool, profile=settings.quality_profile, registry=registry),
        pictures=services.pictures,
        now=clock,
        spawn=cannot_start,
    )

    view = look.look(TANTRA)

    assert view.sources[0].state is SourceState.UNREACHABLE


def test_an_ask_queued_for_a_look_no_longer_kept_is_dropped_as_forgotten(build, registry, caplog):
    qids = [ItemId(f"Q{800000 + n}") for n in range(MAX_LOOKS)]
    for qid in qids:
        registry.works[qid] = a_work(qid, f"Work {qid}")
    smk = Source(blocks=frozenset({"Tantra-Vision"}))
    look = build(smk)
    look.look(TANTRA)
    assert smk.entered.wait(SETTLE)
    look.look(SLEEP)  # queued behind Tantra-Vision
    with caplog.at_level(logging.INFO, logger="arrt.library.services.look"):
        for qid in qids:  # Sleep is pushed past the bound while it waits
            look.look(qid)
        smk.gate.set()
        until(lambda: any(getattr(r, "reason", None) == "forgotten" for r in caplog.records))

    assert "Sleep" not in smk.titles_asked()


def test_no_image_source_asks_nothing_and_says_so(services, clock):
    look = LookService(
        works=services.registry_works,
        discovery=services.discovery,
        pool=None,
        judge=None,
        pictures=services.pictures,
        now=clock,
    )

    view = look.look(TANTRA)

    assert (view.state, view.note) == (LookState.NO_SOURCES, "No image source is configured to ask.")


@pytest.mark.parametrize("registry_state", [state for state in RegistryWorkState if state is not RegistryWorkState.KNOWN])
def test_every_registry_state_but_known_has_a_look_state_of_its_own(build, registry, registry_state):
    smk = Source()
    look = build(smk)
    answer = RegistryWorkView(state=registry_state, note="Said by the registry page.")
    look._works = type("Works", (), {"known": lambda self, qid: answer})()

    view = look.look(TANTRA)

    assert str(view.state) == str(registry_state)
    assert view.note == "Said by the registry page."
    assert smk.asked == []


def test_no_registry_asks_nothing_and_says_why(services, store, settings, clock):
    smk = Source()
    pool = ImageSourcePool([smk])
    look = LookService(
        works=RegistryWorkService(
            store,
            None,
            kept=KeptAnswers.in_memory(clock=lambda: clock().timestamp()),
            wanted=services.discovery,
            profile=settings.quality_profile,
        ),
        discovery=services.discovery,
        pool=pool,
        judge=PhaseTwoEngine(pool, profile=settings.quality_profile, registry=None),
        pictures=services.pictures,
        now=clock,
    )

    view = look.look(TANTRA)

    assert view.state is LookState.NOT_CONFIGURED
    assert view.note
    assert smk.asked == []


def test_an_unavailable_registry_asks_nothing(build, registry):
    registry.failing = True
    smk = Source()

    view = build(smk).look("Q4242", hold=SETTLE)

    assert view.state is LookState.UNAVAILABLE
    assert smk.asked == []


def test_a_named_key_whose_picture_cannot_be_kept_is_refused_and_logs_why_with_the_qid(build, caplog):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})
    smk.fetch_preview = lambda url: None
    look = build(smk)
    key = look.look(TANTRA, hold=SETTLE).pictures[0].key
    caplog.handler.addFilter(RunCorrelationFilter())

    with caplog.at_level(logging.INFO), pytest.raises(ServiceError, match="could be kept"):
        look.picture(TANTRA, key)

    (absent,) = [r for r in caplog.records if getattr(r, "event", None) == "picture.absent"]
    assert absent.look_qid == TANTRA


def test_a_served_picture_is_logged_with_its_key_size_and_qid(build, caplog):
    smk = Source(holdings={"Tantra-Vision": [smk_image("Tantra-Vision")]})
    look = build(smk)
    key = look.look(TANTRA, hold=SETTLE).pictures[0].key
    caplog.handler.addFilter(RunCorrelationFilter())

    with caplog.at_level(logging.INFO):
        look.picture(TANTRA, key, enlarged=True)

    (served,) = [r for r in caplog.records if getattr(r, "event", None) == "look.picture_served"]
    assert (served.key, served.size, served.look_qid) == (key, "large", TANTRA)
    (kept,) = [r for r in caplog.records if getattr(r, "event", None) == "picture.kept"]
    assert kept.look_qid == TANTRA


# -- the model's call, within its client's minute ----------------------------------------


def test_the_model_s_look_stays_within_its_budget_and_says_what_it_left_for_later(build):
    slow = 3.0

    class SlowPictures(Source):
        def fetch_preview(self, url):
            self.fetched.append(url)
            time.sleep(slow)
            return a_decodable_jpeg()

    smk = SlowPictures(holdings={"Tantra-Vision": [smk_image("Tantra-Vision"), smk_image("Tantra-Vision", width=3000)]})
    look = build(smk)

    started = time.monotonic()
    view, inlined = look.look_for_a_model(TANTRA, hold=SETTLE, budget=1.0)
    took = time.monotonic() - started

    assert view.state is LookState.ANSWERED
    # Bounded by the fetch, not by the budget plus a guess at overhead: a call
    # that waited for a picture took at least `slow`, so anything under it kept
    # to the budget, with two seconds' room for a loaded machine.
    assert took < slow, f"the call took {took:.1f}s against a 1s budget"
    assert inlined.previews == {}
    assert set(inlined.deferred) == {picture.key for picture in view.pictures}

    until(lambda: len(smk.fetched) == 2)
    time.sleep(3.2)  # the fetches finish behind the answer, into the store
    _, later = look.look_for_a_model(TANTRA, hold=0, budget=1.0)
    assert set(later.previews) == {picture.key for picture in view.pictures}, "a later call inlines what was kept"
    assert later.deferred == ()


def test_the_model_s_look_fits_the_client_s_minute():
    assert LOOK_HOLD_SECONDS < MODEL_LOOK_BUDGET_SECONDS <= 40


def test_the_model_s_notice_says_which_pictures_are_coming_later():
    view = LookView(qid=TANTRA, state=LookState.ANSWERED, note=None)
    pictures = bindings._Pictures()

    notice = bindings._look_notice(view, Inlined(previews={}, deferred=("a" * 64, "b" * 64)), pictures)

    assert notice == (
        "2 pictures had not arrived from their sources in time to send; they are being kept now, "
        "so calling action='look' again soon brings them."
    )


def test_an_unknown_registry_state_is_refused_by_name_rather_than_failing(build):
    look = build(Source())
    answer = RegistryWorkView(state="moved", note=None)
    look._works = type("Works", (), {"known": lambda self, qid: answer})()

    with pytest.raises(ServiceError, match="a state a look has no words for: moved"):
        look.look(TANTRA)


# -- the pictures in transit, bounded across every look ------------------------------


class PicturesThatHang(Source):
    """A source whose previews wait at `gate` until the test opens it, counting how many run at once."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.counting = threading.Condition()
        self.running = 0
        self.most = 0
        self.ended = 0

    def fetch_preview(self, url: str) -> bytes | None:
        with self.counting:
            self.fetched.append(url)
            self.running += 1
            self.most = max(self.most, self.running)
            self.counting.notify_all()
        try:
            assert self.gate.wait(SETTLE), "the test never opened the gate"
            return a_decodable_jpeg()
        finally:
            with self.counting:
                self.running -= 1
                self.ended += 1
                self.counting.notify_all()

    def settled(self, arrived) -> None:
        """Wait, without polling, until `arrived()` holds of the fetches."""
        with self.counting:
            assert self.counting.wait_for(arrived, timeout=SETTLE), "the fetches never got there"


def works_with_pictures(registry, count: int, *, pictures: int = INLINED):
    """`count` works the registry names, and a source's holdings of `pictures` finds of each."""
    qids, holdings = [], {}
    for index in range(count):
        qid, title = ItemId(f"Q8{index:04d}"), f"Study {index}"
        registry.works[qid] = a_work(qid, title)
        holdings[title] = [smk_image(title, width=2201 + 50 * each) for each in range(pictures)]
        qids.append(qid)
    return qids, holdings


def test_sixteen_looks_at_once_fetch_no_more_pictures_at_once_than_the_bound(build, registry, caplog):
    # Sixteen: the looks MCP's pool can run at once. Each wants its six best
    # pictures, none of which arrives until the test lets them.
    qids, holdings = works_with_pictures(registry, 16)
    smk = PicturesThatHang(holdings=holdings)
    look = build(smk)
    for qid in qids:
        assert len(look.look(qid, hold=SETTLE).pictures) == INLINED
    asked = len(qids) * INLINED
    fetches = look.preview_fetches
    answers = {}

    def ask(qid):
        # A budget of nothing: each look's deadline has passed by the time its
        # fetches are asked for, so it answers with whatever is already kept.
        answers[qid] = look.look_for_a_model(qid, hold=0, budget=0)

    caplog.handler.addFilter(RunCorrelationFilter())
    caplog.set_level(logging.WARNING, logger=look_module.__name__)
    try:
        threads = [threading.Thread(target=ask, args=(qid,)) for qid in qids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(SETTLE)
        assert len(answers) == len(qids), "a look did not answer at its deadline"
        # Every fetch asked for is either in the source or waiting for a place.
        smk.settled(lambda: smk.running + fetches.waiting == asked)

        assert smk.running == PREVIEW_FETCHES_AT_ONCE, f"{smk.running} of {asked} fetches running at once"
        assert fetches.running == PREVIEW_FETCHES_AT_ONCE, "a fetch past its look's deadline keeps its place"
        assert fetches.waiting == asked - PREVIEW_FETCHES_AT_ONCE
        for qid, (view, inlined) in answers.items():
            assert inlined.previews == {}
            assert inlined.failed == ()
            assert set(inlined.deferred) == {picture.key for picture in view.pictures}, qid
        # What the agent reads of a look whose pictures wait: the sentence for
        # pictures that had not arrived, which a waiting fetch keeps true.
        view, inlined = answers[qids[-1]]
        assert bindings._look_notice(view, inlined, bindings._Pictures()) == (
            "6 pictures had not arrived from their sources in time to send; they are being kept now, "
            "so calling action='look' again soon brings them."
        )
        waits = [record for record in caplog.records if getattr(record, "event", None) == PICTURES_WAIT_EVENT]
        assert sum(record.pictures for record in waits) == asked - PREVIEW_FETCHES_AT_ONCE
        assert {(record.fetches_running, record.fetches_bound) for record in waits} == {
            (PREVIEW_FETCHES_AT_ONCE, PREVIEW_FETCHES_AT_ONCE)
        }
        assert {record.levelno for record in waits} == {logging.WARNING}
        assert {record.look_qid for record in waits} <= set(qids)
    finally:
        smk.gate.set()
    # Each that ends hands its place on, until every fetch has run, never more at once.
    smk.settled(lambda: smk.ended == asked)
    assert smk.most == PREVIEW_FETCHES_AT_ONCE
    # The last is still to be written once its source has answered, and says so in the
    # journal, which the next test reads.
    until(lambda: fetches.running == 0)


def test_a_fetch_that_ends_hands_its_place_to_the_next_and_that_look_carries_its_picture(build, registry, caplog):
    (first, second), holdings = works_with_pictures(registry, 2, pictures=1)
    smk = PicturesThatHang(holdings=holdings)
    look = build(smk, preview_fetches=1)
    for qid in (first, second):
        look.look(qid, hold=SETTLE)
    caplog.handler.addFilter(RunCorrelationFilter())
    caplog.set_level(logging.INFO)
    waited = threading.Event()

    class Waits(logging.Handler):
        def emit(self, record):
            if getattr(record, "event", None) == PICTURES_WAIT_EVENT:
                waited.set()

    journal = logging.getLogger(look_module.__name__)
    handler = Waits()
    journal.addHandler(handler)
    answers = {}
    asking = threading.Thread(target=lambda: answers.update(second=look.look_for_a_model(second, hold=0, budget=SETTLE)))
    try:
        look.look_for_a_model(first, hold=0, budget=0)
        smk.settled(lambda: smk.running == 1)
        asking.start()
        assert waited.wait(SETTLE), "the second look's picture never waited for a place"
        assert (look.preview_fetches.running, look.preview_fetches.waiting) == (1, 1)
        assert "second" not in answers, "a look waiting for a place has a whole budget left"

        smk.gate.set()  # the first fetch ends, and its thread takes up the second
        asking.join(SETTLE)
    finally:
        smk.gate.set()
        journal.removeHandler(handler)

    view, inlined = answers["second"]
    assert set(inlined.previews) == {picture.key for picture in view.pictures}
    assert inlined.deferred == ()
    assert smk.most == 1
    # One thread ran both fetches, and each line it wrote names the look it fetched for.
    kept = [record for record in caplog.records if getattr(record, "event", None) == "picture.kept"]
    assert [getattr(record, "look_qid", None) for record in kept] == [first, second]


def test_a_second_look_at_a_work_joins_its_picture_s_fetch_rather_than_taking_another_place(build, registry):
    (qid,), holdings = works_with_pictures(registry, 1, pictures=1)
    smk = PicturesThatHang(holdings=holdings)
    look = build(smk)
    look.look(qid, hold=SETTLE)
    try:
        _, first = look.look_for_a_model(qid, hold=0, budget=0)
        smk.settled(lambda: smk.running == 1)
        _, again = look.look_for_a_model(qid, hold=0, budget=0)

        assert first.deferred == again.deferred
        assert len(first.deferred) == 1
        assert (look.preview_fetches.running, look.preview_fetches.waiting) == (1, 0)
    finally:
        smk.gate.set()
    smk.settled(lambda: smk.ended == 1)
    assert len(smk.fetched) == 1
    _, later = look.look_for_a_model(qid, hold=0, budget=SETTLE)
    assert set(later.previews) == set(first.deferred), "the fetch ended into the store"


def test_a_fetch_that_raises_is_its_look_s_to_read_and_its_place_goes_to_the_next():
    fetches = PreviewFetches(1)
    gate = threading.Event()

    def unwritable():
        assert gate.wait(SETTLE)
        raise OSError("the picture store's disk is full")

    first, first_waits = fetches.submit(unwritable)
    second, second_waits = fetches.submit(lambda: None)
    assert (first_waits, second_waits) == (False, True)
    gate.set()

    assert isinstance(first.exception(timeout=SETTLE), OSError)
    assert second.result(timeout=SETTLE) is None


def test_a_picture_thread_that_cannot_start_fails_its_fetch_and_gives_its_place_up():
    def refused(_work):
        raise RuntimeError("can't start new thread")

    fetches = PreviewFetches(1, start=refused)
    future, waits = fetches.submit(lambda: None)

    assert not waits
    assert isinstance(future.exception(timeout=0), RuntimeError)
    assert (fetches.running, fetches.waiting) == (0, 0)


def test_the_plane_s_looks_fetch_at_most_the_named_bound_of_pictures_at_once(services):
    assert services.look.preview_fetches.size == PREVIEW_FETCHES_AT_ONCE


# -- what each picture shows -----------------------------------------------------------


@pytest.fixture
def a_museum_of_three():
    """Three scans of one work: a large detail, one of nothing much, and the smaller whole."""
    whole = a_painting()
    given = {
        "detail": (as_jpeg(a_detail(whole)), 9000),
        "nothing": (a_decodable_jpeg(), 8000),
        "whole": (as_jpeg(whole), 3000),
    }
    source = Source()
    scans = []
    for name, (picture, width) in given.items():
        scan = smk_image("Tantra-Vision", width=width, height=width)
        scan = replace(scan, url=f"https://open.smk.dk/{name}", preview_url=f"https://open.smk.dk/{name}/small")
        source.pictures[f"https://open.smk.dk/{name}/small"] = picture
        scans.append(scan)
    source.holdings = {"Tantra-Vision": scans}
    return source


def the_page_shows(registry, picture: bytes | Exception) -> FakePictures:
    file = CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Tantra.jpg")
    registry.works[TANTRA] = replace(registry.works[TANTRA], image=file)
    return FakePictures({file: picture})


def said_of(view) -> list[tuple[str, bool | None]]:
    return [(picture.judged.found.url.rsplit("/", 1)[-1], picture.shows_picture) for picture in view.pictures]


def test_the_whole_picture_comes_before_a_larger_detail_which_is_said_to_be_one(build, registry, a_museum_of_three):
    small = the_page_shows(registry, as_jpeg(a_painting()))

    view = build(a_museum_of_three, small=small).look(TANTRA, hold=SETTLE)

    assert said_of(view) == [("whole", True), ("detail", False), ("nothing", False)]
    assert [picture.key for picture in view.sources[0].pictures] == [picture.key for picture in view.pictures]


def test_the_picture_is_read_once_for_every_source_a_look_asks(build, registry, a_museum_of_three):
    small = the_page_shows(registry, as_jpeg(a_painting()))
    others = [Source(name, {"Tantra-Vision": [smk_image("Tantra-Vision")]}) for name in ("met", "nga", "vam")]

    build(a_museum_of_three, *others, small=small).look(TANTRA, hold=SETTLE)

    assert small.asked == [registry.works[TANTRA].image]


def test_with_no_picture_to_compare_with_nothing_is_said_of_any_scan(build, registry, a_museum_of_three):
    """And none is fetched for it: a look fetches a picture when somebody is to see it."""
    small = the_page_shows(registry, RegistryUnavailable("down"))

    view = build(a_museum_of_three, small=small).look(TANTRA, hold=SETTLE)

    assert said_of(view) == [("detail", None), ("nothing", None), ("whole", None)], "the order they were judged in"
    assert a_museum_of_three.fetched == []


def test_a_source_too_slow_to_compare_is_answered_without(build, registry, a_museum_of_three, monkeypatch):
    monkeypatch.setattr(look_module, "COMPARING_SECONDS", 0.0)
    small = the_page_shows(registry, as_jpeg(a_painting()))

    view = build(a_museum_of_three, small=small).look(TANTRA, hold=SETTLE)

    assert [shows for _, shows in said_of(view)] == [None, None, None]


def test_an_order_commons_could_not_help_with_is_kept_no_longer_than_an_outage(build, registry, a_museum_of_three, clock):
    small = the_page_shows(registry, RegistryUnavailable("down"))
    look = build(a_museum_of_three, small=small)
    assert [shows for _, shows in said_of(look.look(TANTRA, hold=SETTLE))] == [None, None, None]
    small.copies[registry.works[TANTRA].image] = as_jpeg(a_painting())

    clock.advance(seconds=UNREACHABLE_KEPT_FOR.total_seconds() + 1)

    assert said_of(look.look(TANTRA, hold=SETTLE)) == [("whole", True), ("detail", False), ("nothing", False)]


def test_an_order_there_was_no_time_for_is_kept_no_longer_than_an_outage(build, registry, a_museum_of_three, clock, monkeypatch):
    look = build(a_museum_of_three, small=the_page_shows(registry, as_jpeg(a_painting())))
    with monkeypatch.context() as hurried:
        hurried.setattr(look_module, "COMPARING_SECONDS", 0.0)
        look.look(TANTRA, hold=SETTLE)

    clock.advance(seconds=UNREACHABLE_KEPT_FOR.total_seconds() + 1)

    assert said_of(look.look(TANTRA, hold=SETTLE))[0] == ("whole", True)


@pytest.mark.parametrize(
    "picture", [None, b"not a picture", as_jpeg(a_painting())], ids=["none named", "none that can be read", "one compared with"]
)
def test_an_order_that_asking_again_would_not_change_is_kept_as_any_answer_is(build, registry, a_museum_of_three, clock, picture):
    small = the_page_shows(registry, picture)
    if picture is None:
        registry.works[TANTRA] = replace(registry.works[TANTRA], image=None)
    look = build(a_museum_of_three, small=small)
    look.look(TANTRA, hold=SETTLE)

    clock.advance(seconds=ANSWER_KEPT_FOR.total_seconds() - 60)
    look.look(TANTRA, hold=SETTLE)

    assert len(a_museum_of_three.asked) == 1
