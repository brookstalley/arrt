"""`python -m arrt heresay backfill`: every source page read once more, through the tap, with nothing sent.

Every museum here is an `httpx.MockTransport` under the real tap, driven through the Art Institute plugin's own
reader (`tests/heresay_museum.py`), over a real queue file; no request leaves the process and no Heresay is
reached, because nothing in a backfill sends. The wait between two reads goes through an injected clock that only
adds up what it was asked to wait, so no test sleeps.
"""

import io
import json
import shutil
import sqlite3
from dataclasses import dataclass, field

import httpx
import pytest
from heresay_museum import INSTANT, RECORD, answering, plugin_on

from arrt.library.discovery.images import LinkGone
from arrt.library.heresay import backfill as backfilling
from arrt.library.heresay.backfill import Backfill, describe, source_pages
from arrt.library.heresay.command import backfill_options
from arrt.library.sources import artic
from arrt.library.sources.loading import Route
from arrt.persistence.heresay_outbox import Kind, Outbox, Unusable
from arrt.persistence.records import AcquisitionMethod, RightsStatus, SourceClass


def page(object_id: int) -> str:
    return f"https://www.artic.edu/artworks/{object_id}/a-work-{object_id}"


@dataclass
class Clock:
    """Time that moves only when a test says so: each museum request takes `request_takes`, and a wait adds what it waited."""

    now: float = 0.0
    request_takes: float = 0.0
    #: How long reading the clock takes, so a wait is topped up by what has passed since the last answer.
    tick: float = 0.0
    waits: list[float] = field(default_factory=list)

    def monotonic(self) -> float:
        moment = self.now
        self.now += self.tick
        return moment

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


@dataclass
class Museum:
    """The Art Institute, as far as the tap and the reader can tell: what it was asked, and what it answers per object."""

    clock: Clock
    asked: list[str] = field(default_factory=list)
    answers: dict[str, int] = field(default_factory=dict)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path.rsplit("/", 1)[-1])
        self.clock.now += self.clock.request_takes
        status = self.answers.get(self.asked[-1], 200)
        return answering(_record_of(self.asked[-1]) if status == 200 else b'{"status":"no"}', status=status)(request)


def _record_of(object_id: str) -> bytes:
    """The recorded answer, saying it is the record of the object asked for, as the museum's own do."""
    record = json.loads(RECORD)
    record["data"]["id"] = int(object_id)
    return json.dumps(record).encode()


@pytest.fixture
def outbox(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: INSTANT)
    yield box
    box.close()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def museum(clock):
    return Museum(clock)


@pytest.fixture
def reader(outbox, museum):
    return plugin_on(outbox, museum.handler).reader


def route_of(reader, **others: Route):
    """The Art Institute's pages go to its reader; a name in `others` routes the addresses starting with it."""

    def route(url: str, provider: str | None) -> Route:
        for prefix, found in others.items():
            if url.startswith(f"https://{prefix}"):
                return found
        return Route(plugin="artic", reader=reader) if artic.claims(url) else Route()

    return route


def hold(services, *urls: str, archived: bool = False):
    """One work per address, holding it as a source; archived ones are still held."""
    for url in urls:
        work = services.catalogue.add_artwork(title=f"Work at {url}")
        services.catalogue.add_source(
            artwork_id=work.id,
            url=url,
            provider="artic",
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DEZOOMIFY,
            rights_status=RightsStatus.UNKNOWN,
            is_primary=True,
        )
        if archived:
            services.catalogue.archive_artwork(work.id)


def walk(store, outbox, route, clock, **options):
    return Backfill(outbox, route=route, sleep=clock.sleep, monotonic=clock.monotonic, **options).run(source_pages(store))


def told_pages(outbox):
    return sorted(
        item.payload["url_requested"].rsplit("/", 1)[-1] for item in outbox.next_waiting(1000) if item.kind is Kind.FETCH
    )


# -- a first run, and a rerun over other inputs ----------------------------------------


def test_a_first_run_tells_every_page_once_archived_works_and_a_shared_page_included(
    services, store, outbox, museum, reader, clock
):
    hold(services, page(1), page(2))
    hold(services, page(3), archived=True)
    hold(services, page(1))  # a second work holding the first one's page

    report = walk(store, outbox, route_of(reader), clock)

    assert (report.plugins["artic"].read, report.plugins["artic"].told) == (3, 3)
    assert told_pages(outbox) == ["1", "2", "3"]
    assert sorted(museum.asked) == ["1", "2", "3"]


def test_a_rerun_over_other_inputs_reads_and_tells_only_what_is_new(services, store, outbox, museum, reader, clock):
    hold(services, page(1), page(2))
    walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    museum.asked.clear()

    # Between the runs: a new work, an archived one, and the old pages still held.
    hold(services, page(4))
    hold(services, page(5), archived=True)
    again = walk(store, outbox, route_of(reader), clock, pace_seconds=0.5, limit=10)

    assert (again.plugins["artic"].read, again.plugins["artic"].told, again.plugins["artic"].already) == (2, 2, 2)
    assert sorted(museum.asked) == ["4", "5"]
    assert told_pages(outbox) == ["1", "2", "4", "5"]


def test_a_page_whose_own_address_is_a_queued_fetch_is_not_read_again(services, store, outbox, clock):
    """`has_fetch` is consulted: the page is a record address another read already queued."""
    address = "https://example.test/records/9"
    outbox.put(Kind.FETCH, source="example", payload={"url_requested": address})
    asked = []

    class Reader:
        def read(self, url):
            asked.append(url)

    hold(services, address)
    report = walk(store, outbox, lambda url, provider: Route(plugin="example", reader=Reader()), clock)

    assert asked == []
    assert report.plugins["example"].already == 1


def test_a_page_a_run_read_and_told_nothing_for_is_not_read_again(services, store, outbox, clock):
    """A plugin with no label reads and tells nothing; the page is still done, so a rerun does not ask its museum again."""
    asked = []

    class Reader:
        def read(self, url):
            asked.append(url)

    hold(services, "https://example.test/a")

    def route(url, provider):
        return Route(plugin="example", reader=Reader())

    first = walk(store, outbox, route, clock)
    second = walk(store, outbox, route, clock)

    assert (first.plugins["example"].read, first.plugins["example"].told, first.plugins["example"].not_told) == (1, 0, 1)
    assert asked == ["https://example.test/a"]
    assert second.plugins["example"].already == 1


# -- a dry run, a limit ----------------------------------------------------------------


def test_a_dry_run_asks_no_museum_queues_nothing_and_marks_nothing(services, store, outbox, museum, reader, clock):
    hold(services, page(1), page(2), page(3), archived=False)

    report = walk(store, outbox, route_of(reader), clock, dry_run=True)

    assert report.plugins["artic"].would_read == 3
    assert (museum.asked, clock.waits, outbox.counts().queued) == ([], [], 0)
    assert not outbox.backfilled(page(1), making_table=False)
    # The real run after it still reads all three.
    assert walk(store, outbox, route_of(reader), clock, pace_seconds=0).plugins["artic"].told == 3


def test_a_limit_stops_the_walk_and_the_next_run_goes_on_from_there(services, store, outbox, museum, reader, clock):
    hold(services, *(page(number) for number in range(1, 6)))

    first = walk(store, outbox, route_of(reader), clock, limit=2, pace_seconds=0)
    assert (first.plugins["artic"].read, first.limited) == (2, True)
    assert len(museum.asked) == 2

    rest = walk(store, outbox, route_of(reader), clock, limit=None, pace_seconds=0)
    assert (rest.plugins["artic"].read, rest.limited) == (3, False)
    assert sorted(museum.asked) == ["1", "2", "3", "4", "5"]


# -- the pace --------------------------------------------------------------------------


@pytest.mark.parametrize(("pace", "tick", "waits"), [(2.0, 0.0, [2.0, 2.0]), (3.0, 0.25, [2.75, 2.75])])
def test_one_plugins_museum_is_asked_no_sooner_than_the_pace_after_its_last_answer(
    services, store, outbox, reader, clock, pace, tick, waits
):
    clock.tick = tick
    hold(services, page(1), page(2), page(3))

    walk(store, outbox, route_of(reader), clock, pace_seconds=pace)

    # What has passed since the last answer (here, the clock's own reads) is taken off the wait.
    assert clock.waits == waits


def test_a_pace_of_zero_waits_never_and_another_plugins_museum_does_not_wait_for_this_ones(
    services, store, outbox, reader, clock
):
    read = []

    class Other:
        def read(self, url):
            read.append(url)

    hold(services, page(1), "https://other.test/1", page(2), "https://other.test/2")
    route = route_of(reader, **{"other.test": Route(plugin="other", reader=Other())})

    walk(store, outbox, route, clock, pace_seconds=2.0)

    # Two plugins, two pages each, interleaved: each waits for its own previous read only.
    assert clock.waits == [2.0, 2.0]
    assert len(read) == 2

    clock.waits.clear()
    hold(services, page(7), page(8))
    walk(store, outbox, route, clock, pace_seconds=0)
    assert clock.waits == []


# -- one page does not end the run ----------------------------------------------------


def test_a_page_that_cannot_be_asked_is_counted_and_asked_again_next_run_while_the_rest_are_read(
    services, store, outbox, museum, reader, clock
):
    hold(services, page(1), page(2), page(3))
    museum.answers["2"] = 503

    first = walk(store, outbox, route_of(reader), clock, pace_seconds=0)

    tally = first.plugins["artic"]
    assert (tally.read, tally.told, tally.failed) == (2, 2, 1)
    assert first.stopped is None
    assert told_pages(outbox) == ["1", "3"]

    museum.answers.clear()
    museum.asked.clear()
    second = walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    assert (second.plugins["artic"].told, second.plugins["artic"].already) == (1, 2)
    assert museum.asked == ["2"]


def test_a_record_the_museum_says_is_gone_is_told_as_failed_counted_gone_and_not_asked_again(
    services, store, outbox, museum, reader, clock
):
    """The Art Institute's reader fails on a 404; the tap told it, so the page is done."""
    hold(services, page(1), page(2))
    museum.answers["1"] = 404

    report = walk(store, outbox, route_of(reader), clock, pace_seconds=0)

    tally = report.plugins["artic"]
    assert (tally.gone, tally.read, tally.failed) == (1, 1, 0)
    assert sorted(item.payload["outcome"] for item in outbox.next_waiting(10)) == ["failed", "read"]
    museum.asked.clear()
    assert walk(store, outbox, route_of(reader), clock).plugins["artic"].already == 2
    assert museum.asked == []


def test_a_reader_that_says_the_page_is_gone_counts_it_gone_and_marks_it(services, store, outbox, clock):
    class Gone:
        def read(self, url):
            raise LinkGone("no such object")

    hold(services, "https://example.test/a")

    def route(url, provider):
        return Route(plugin="example", reader=Gone())

    assert walk(store, outbox, route, clock).plugins["example"].gone == 1
    assert walk(store, outbox, route, clock).plugins["example"].already == 1


def test_a_queue_another_connection_holds_for_now_counts_the_page_failed_and_the_walk_goes_on(
    services, store, outbox, museum, reader, clock, monkeypatch
):
    hold(services, page(1), page(2))
    real = outbox.mark_backfilled
    held = []

    def mark(url, outcome):
        if not held:
            held.append(url)
            raise backfilling.Busy("held for now")
        real(url, outcome)

    monkeypatch.setattr(outbox, "mark_backfilled", mark)

    report = walk(store, outbox, route_of(reader), clock, pace_seconds=0)

    assert (report.plugins["artic"].failed, report.plugins["artic"].read, report.stopped) == (1, 1, None)
    assert told_pages(outbox) == ["1", "2"]


def test_a_queue_that_cannot_be_used_stops_the_walk_and_says_why(services, store, outbox, museum, reader, clock, monkeypatch):
    hold(services, page(1), page(2))
    outbox.put(Kind.FETCH, source="x", payload={"n": 1})  # the file exists, as one a server has written does

    def broken(url, **_):
        raise Unusable("the queue is not a database")

    monkeypatch.setattr(outbox, "backfilled", broken)

    report = walk(store, outbox, route_of(reader), clock)

    assert report.stopped == "the queue is not a database"
    assert museum.asked == []


def test_pages_no_loaded_plugin_reads_are_counted_and_left(services, store, outbox, museum, reader, clock):
    hold(services, page(1), "https://elsewhere.test/a", "https://declined.test/b")
    route = route_of(reader, **{"declined.test": Route(plugin="moma", reader=None, unavailable="MOMA_KEY is unset")})

    report = walk(store, outbox, route, clock, pace_seconds=0)

    assert report.plugins["moma"].unreadable == 1
    assert report.plugins[backfilling.UNCLAIMED].unreadable == 1
    assert (report.plugins["artic"].told, museum.asked) == (1, ["1"])


# -- what is printed -------------------------------------------------------------------


def test_the_summary_names_each_plugin_with_its_counts(services, store, outbox, museum, reader, clock):
    hold(services, page(1), page(2))
    museum.answers["2"] = 404
    out = io.StringIO()

    describe(walk(store, outbox, route_of(reader), clock, pace_seconds=0), dry_run=False, out=out)

    assert out.getvalue().splitlines() == [
        "artic        read 1; told 1; not told 0; gone 1; failed 0; already read 0; not readable here 0",
    ]


def test_a_dry_run_says_it_asked_nothing(services, store, outbox, reader, clock):
    hold(services, page(1))
    out = io.StringIO()

    describe(walk(store, outbox, route_of(reader), clock, dry_run=True), dry_run=True, out=out)

    assert out.getvalue().splitlines() == [
        "artic        would read 1; already read 0; not readable here 0",
        "Dry run: no museum was asked and nothing was marked.",
    ]


# -- the arguments ---------------------------------------------------------------------


def test_the_arguments_are_read_and_the_defaults_are_the_cautious_ones():
    assert backfill_options(["--dry-run", "--limit", "5", "--pace", "0.5"]) == backfill_options(
        ["--limit", "5", "--pace", "0.5", "--dry-run"]
    )
    options = backfill_options([])
    assert (options.dry_run, options.limit, options.pace_seconds) == (False, None, backfilling.DEFAULT_PACE_SECONDS)


@pytest.mark.parametrize("arguments", [["--limit", "-1"], ["--pace", "-1"], ["--nonsense"]])
def test_a_negative_limit_or_pace_is_refused_with_usage(arguments):
    with pytest.raises(SystemExit) as exit_:
        backfill_options(arguments)
    assert exit_.value.code == 2


# -- the queue's own reads -------------------------------------------------------------


def test_has_fetch_finds_a_fetch_by_the_address_it_was_asked_at_and_no_other_kind(outbox):
    outbox.put(Kind.FETCH, source="x", payload={"url_requested": "https://a.test/1"})
    outbox.put(Kind.SEARCH, source="x", payload={"url_requested": "https://a.test/2"})

    assert outbox.has_fetch("https://a.test/1")
    assert not outbox.has_fetch("https://a.test/2")
    assert not outbox.has_fetch("https://a.test/3")


def test_the_marks_survive_reopening_the_queue(tmp_path):
    path = tmp_path / "heresay" / "outbox.sqlite"
    first = Outbox(path)
    first.put(Kind.FETCH, source="x", payload={"n": 1})
    first.mark_backfilled("https://a.test/1", "read")
    first.close()

    second = Outbox(path)
    assert second.backfilled("https://a.test/1")
    assert not second.backfilled("https://a.test/2")
    second.close()


# -- a dry run writes nothing ------------------------------------------------------------


def _schema_and_bytes(path):
    """The file's schema rows and its bytes, read after the queue is closed so its log is folded in."""
    connection = sqlite3.connect(path)
    schema = connection.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    connection.close()
    return schema, path.read_bytes()


def _reopened(path):
    return Outbox(path, now=lambda: INSTANT)


@pytest.mark.parametrize("marked_before", [False, True], ids=["no marker table", "a real run already marked"])
def test_a_dry_run_writes_nothing_to_the_queue_and_counts_what_a_real_run_reads(
    services, store, tmp_path, museum, clock, marked_before
):
    path = tmp_path / "heresay" / "outbox.sqlite"
    queue = _reopened(path)
    # A queue as the server leaves it: told fetches, and no table or index of the backfill's.
    queue.put(Kind.FETCH, source="artic", payload={"url_requested": "https://example.test/old"})
    hold(services, page(1), page(2))
    if marked_before:
        walk(store, queue, route_of(plugin_on(queue, museum.handler).reader), clock, pace_seconds=0, limit=1)
    hold(services, page(3), page(4))
    queue.close()
    before = _schema_and_bytes(path)
    assert any(name == "backfilled" for _, name, _ in before[0]) is marked_before

    dry = _reopened(path)
    dry_report = walk(store, dry, route_of(plugin_on(dry, museum.handler).reader), clock, dry_run=True)
    dry.close()

    assert _schema_and_bytes(path) == before
    real_path = tmp_path / "real.sqlite"
    shutil.copy(path, real_path)
    real = _reopened(real_path)
    real_report = walk(store, real, route_of(plugin_on(real, museum.handler).reader), clock, pace_seconds=0)
    real.close()
    dry_tally, real_tally = dry_report.plugins["artic"], real_report.plugins["artic"]
    assert (dry_tally.would_read, dry_tally.already) == (real_tally.read, real_tally.already)
    assert dry_tally.would_read == (3 if marked_before else 4)
