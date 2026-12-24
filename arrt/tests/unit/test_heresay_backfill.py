"""`python -m arrt heresay backfill`: every source page read once more, through the tap, with nothing sent.

Every museum here is an `httpx.MockTransport` under the real tap, driven through the Art Institute plugin's own
reader (`tests/heresay_museum.py`), over a real queue file; no request leaves the process and no Heresay is
reached, because nothing in a backfill sends. The wait between two reads goes through an injected clock that only
adds up what it was asked to wait, so no test sleeps.
"""

import contextlib
import io
import json
import logging
import shutil
import sqlite3
from dataclasses import dataclass, field

import httpx
import pytest
from heresay_museum import INSTANT, RECORD, answering, plugin_on

from arrt.library.discovery.images import ImageSearchFailure, LinkGone
from arrt.library.heresay import backfill as backfilling
from arrt.library.heresay import reads
from arrt.library.heresay.backfill import Backfill, describe, source_pages
from arrt.library.heresay.command import backfill_options
from arrt.library.heresay.tap import TellingTransport
from arrt.library.sources import TellFetch, artic
from arrt.library.sources.loading import Route
from arrt.persistence.heresay_outbox import Kind, Outbox, PageOutcome, Unusable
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
    #: What it answers 200 with for an object, where that is not the object's record.
    bodies: dict[str, bytes] = field(default_factory=dict)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path.rsplit("/", 1)[-1])
        self.clock.now += self.clock.request_takes
        status = self.answers.get(self.asked[-1], 200)
        record = self.bodies.get(self.asked[-1]) or _record_of(self.asked[-1])
        return answering(record if status == 200 else b'{"status":"no"}', status=status)(request)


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


def test_a_page_answered_with_something_other_than_its_record_is_counted_failed_and_asked_again(
    services, store, outbox, museum, reader, clock
):
    """A 200 the reader cannot use is told as read, so something was told, and still nobody said the page is gone."""
    hold(services, page(1), page(2))
    museum.bodies["1"] = b'{"detail":"down for maintenance"}'

    first = walk(store, outbox, route_of(reader), clock, pace_seconds=0)

    tally = first.plugins["artic"]
    assert (tally.failed, tally.gone, tally.read) == (1, 0, 1)
    assert told_pages(outbox) == ["1", "2"], "the answer was a document, so the tap told it"

    museum.bodies.clear()
    museum.asked.clear()
    second = walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    assert museum.asked == ["1"]
    assert (second.plugins["artic"].read, second.plugins["artic"].already) == (1, 1)


@pytest.mark.parametrize("status", [200, 404])
def test_a_page_whose_telling_a_full_queue_refused_is_counted_failed_and_told_by_a_run_with_room(
    services, store, tmp_path, museum, clock, status
):
    """Four pages over a queue with room for one: the three it refused are told by the next run, whatever was refused."""
    hold(services, page(1), page(2), page(3), page(4))
    path = tmp_path / "small" / "outbox.sqlite"
    museum.answers = {str(number): status for number in range(1, 5)}
    one = Outbox(path, now=lambda: INSTANT)
    walk(store, one, route_of(plugin_on(one, museum.handler).reader), clock, pace_seconds=0, limit=1)
    size = one.summary().waiting[0].size
    one.close()
    # Room for the one told and half of another.
    full = Outbox(path, now=lambda: INSTANT, waiting_cap_bytes=size + size // 2)

    first = walk(store, full, route_of(plugin_on(full, museum.handler).reader), clock, pace_seconds=0)

    tally = first.plugins["artic"]
    assert (tally.already, tally.failed, tally.read, tally.gone) == (1, 3, 0, 0)
    full.close()

    roomy = Outbox(path, now=lambda: INSTANT)
    museum.asked.clear()
    second = walk(store, roomy, route_of(plugin_on(roomy, museum.handler).reader), clock, pace_seconds=0)
    assert sorted(museum.asked) == ["2", "3", "4"]
    assert (second.plugins["artic"].already, second.plugins["artic"].failed) == (1, 0)
    assert told_pages(roomy) == ["1", "2", "3", "4"]
    roomy.close()


def test_a_page_whose_telling_the_queue_could_not_write_is_counted_failed_and_asked_again(
    services, store, outbox, museum, reader, clock
):
    """The document's own write fails while the marks beside it still work, so only the put's answer says so."""
    hold(services, page(1))
    outbox.summary()  # makes the file
    with contextlib.closing(sqlite3.connect(outbox.path)) as other:
        other.execute("CREATE TRIGGER no_more BEFORE INSERT ON items BEGIN SELECT RAISE(ABORT, 'no space'); END")
        other.commit()
    first = walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    assert (first.plugins["artic"].failed, first.plugins["artic"].read, first.stopped) == (1, 0, None)

    outbox.close()  # the next run is another process
    with contextlib.closing(sqlite3.connect(outbox.path)) as other:
        other.execute("DROP TRIGGER no_more")
        other.commit()
    second = walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    assert (second.plugins["artic"].told, second.plugins["artic"].already) == (1, 0)


def failures_logged(caplog):
    return [record for record in caplog.records if getattr(record, "event", None) == "heresay.backfill_page_failed"]


def test_each_failed_page_is_logged_once_with_its_address_and_why(services, store, outbox, museum, reader, clock, caplog):
    """A summary's count says how many; which page, and what stopped it, is a line each."""
    hold(services, page(1), page(2) + "?token=secret", page(3))
    museum.answers["1"] = 503
    museum.bodies["2"] = b"[]"

    with caplog.at_level(logging.WARNING, logger=backfilling.__name__):
        walk(store, outbox, route_of(reader), clock, pace_seconds=0)

    lines = {line.page: line for line in failures_logged(caplog)}
    assert set(lines) == {page(1), page(2) + "?…"}
    assert {line.plugin for line in lines.values()} == {"artic"}
    assert "503" in lines[page(1)].error
    assert all(line.error for line in lines.values())


def test_a_page_a_full_queue_or_a_held_one_failed_is_logged_with_that_reason(
    services, store, outbox, museum, reader, clock, caplog, monkeypatch
):
    hold(services, page(1))
    monkeypatch.setattr(outbox, "_cap", 1)
    with caplog.at_level(logging.WARNING, logger=backfilling.__name__):
        walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    (full,) = failures_logged(caplog)
    assert (full.page, full.error) == (page(1), "Heresay's queue is full, so what the page said was not kept")

    caplog.clear()
    monkeypatch.undo()

    def held(url, outcome):
        raise backfilling.Busy("held for now")

    monkeypatch.setattr(outbox, "mark_backfilled", held)
    with caplog.at_level(logging.WARNING, logger=backfilling.__name__):
        walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    (busy,) = failures_logged(caplog)
    assert (busy.page, busy.plugin, busy.error) == (page(1), "artic", "held for now")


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


def held_for_page_one(outbox, monkeypatch, *outcomes: str):
    """Another connection holds the file while the first page's record is written with one of `outcomes`."""
    real = outbox.mark_backfilled

    def mark(url, outcome):
        if url == page(1) and outcome in outcomes:
            raise backfilling.Busy("held for now")
        real(url, outcome)

    monkeypatch.setattr(outbox, "mark_backfilled", mark)


def test_a_page_whose_record_cannot_be_written_first_is_not_asked_and_uses_no_part_of_the_limit(
    services, store, outbox, museum, reader, clock, monkeypatch
):
    hold(services, page(1), page(2))
    held_for_page_one(outbox, monkeypatch, "asked")

    report = walk(store, outbox, route_of(reader), clock, pace_seconds=0, limit=1)

    assert (report.plugins["artic"].failed, report.plugins["artic"].read, report.stopped) == (1, 1, None)
    assert not report.limited
    assert (museum.asked, told_pages(outbox)) == (["2"], ["2"])

    monkeypatch.undo()
    assert walk(store, outbox, route_of(reader), clock, pace_seconds=0).plugins["artic"].read == 1
    assert museum.asked == ["2", "1"]


@pytest.mark.parametrize("held", [("read",), ("read", "failed")], ids=["its outcome", "its outcome and its failure"])
def test_a_page_whose_outcome_cannot_be_written_is_counted_failed_and_asked_again_and_the_walk_goes_on(
    services, store, outbox, museum, reader, clock, monkeypatch, held
):
    hold(services, page(1), page(2))
    held_for_page_one(outbox, monkeypatch, *held)

    report = walk(store, outbox, route_of(reader), clock, pace_seconds=0)

    assert (report.plugins["artic"].failed, report.plugins["artic"].read, report.stopped) == (1, 1, None)
    assert told_pages(outbox) == ["1", "2"]

    monkeypatch.undo()
    museum.asked.clear()
    assert walk(store, outbox, route_of(reader), clock, pace_seconds=0).plugins["artic"].already == 1
    assert museum.asked == ["1"]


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
        (
            "artic        read 1; told 1; not told 0; gone 1; failed 0; set aside after 3 tries 0; "
            "already read 0; not readable here 0"
        ),
    ]


def test_a_dry_run_says_it_asked_nothing(services, store, outbox, reader, clock):
    hold(services, page(1))
    out = io.StringIO()

    describe(walk(store, outbox, route_of(reader), clock, dry_run=True), dry_run=True, out=out)

    assert out.getvalue().splitlines() == [
        "artic        would read 1; set aside after 3 tries 0; already read 0; not readable here 0",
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


def test_a_queue_marked_before_a_page_was_recorded_as_asked_reads_its_marks_as_done(services, store, tmp_path, clock):
    """Such a file holds `read` and `gone` alone. An outcome this release never writes is a page not finished."""
    path = tmp_path / "heresay" / "outbox.sqlite"
    left = Outbox(path)
    left.put(Kind.FETCH, source="x", payload={"n": 1})
    left.close()
    with contextlib.closing(sqlite3.connect(path)) as file:
        file.execute("CREATE TABLE backfilled (url TEXT PRIMARY KEY, outcome TEXT NOT NULL, at TEXT NOT NULL) WITHOUT ROWID")
        rows = [(page(1), "read"), (page(2), "gone"), (page(3), "what a later release calls it")]
        file.executemany("INSERT INTO backfilled VALUES (?, ?, '2026-12-22T00:00:00+00:00')", rows)
        file.commit()
    hold(services, page(1), page(2), page(3))
    museum = Museum(clock)

    queue = Outbox(path, now=lambda: INSTANT)
    report = walk(store, queue, route_of(plugin_on(queue, museum.handler).reader), clock, pace_seconds=0)
    queue.close()

    assert (report.plugins["artic"].already, report.plugins["artic"].read) == (2, 1)
    assert museum.asked == ["3"]


def test_the_marks_survive_reopening_the_queue(tmp_path):
    path = tmp_path / "heresay" / "outbox.sqlite"
    first = Outbox(path)
    first.put(Kind.FETCH, source="x", payload={"n": 1})
    first.mark_backfilled("https://a.test/1", PageOutcome.READ)
    first.close()

    second = Outbox(path)
    assert second.backfilled("https://a.test/1") is PageOutcome.READ
    assert second.backfilled("https://a.test/2") is None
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


# -- when a page is done ----------------------------------------------------------------
#
# Each way a page's read can end, for a page whose address is the first thing its
# reader asks for (so a run that fails leaves that address queued as a fetch) and
# one whose reader asks at another address. The holder keeps a work in two records,
# the second linked from the first, and an image service, as the Rijksmuseum does.

RECORD_AT = "https://records.test/7"
LINKED_AT = "https://records.test/linked/7"
MOVED_TO = "https://records.test/moved/7"
IMAGE_AT = "https://images.test/7/info.json"
OUTAGE = {"detail": "down for maintenance"}


class Killed(BaseException):
    """The process going away while a museum answers."""


@dataclass
class Holder:
    """What the holder answers at each address, healthy but for what a run changes, and what it was asked."""

    #: Address → a status with no record, a body in place of the record, an address to go to instead, or an exception.
    faults: dict[str, object] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.asked.append(url)
        # The linked record is long, so a queue can have room for the first and not for it.
        linked = {"image": IMAGE_AT, "words": "x" * 5000}
        healthy = {RECORD_AT: {"linked": LINKED_AT}, LINKED_AT: linked, MOVED_TO: linked, IMAGE_AT: {"width": 1}}
        fault = self.faults.get(url)
        if isinstance(fault, BaseException):
            raise fault
        if isinstance(fault, str):
            return httpx.Response(302, headers={"location": fault})
        if isinstance(fault, int):
            return answering(b"{}", status=fault)(request)
        return answering(json.dumps(fault or healthy[url]).encode())(request)


@dataclass
class LinkedReader:
    """Reads a page's record, the one it links to, and its image service, stopping at the first that is not what it needs."""

    client: httpx.Client

    def read(self, url: str) -> None:
        del url
        address = RECORD_AT
        for wanted in ("linked", "image", "width"):
            try:
                answer = self.client.get(address)
            except httpx.TransportError as exc:
                raise ImageSearchFailure(f"{address} never answered") from exc
            if answer.status_code != 200 or wanted not in answer.json():
                raise ImageSearchFailure(f"{address} is not what it should be ({answer.status_code})")
            address = answer.json()[wanted]


def told_records(request):
    """The holder's records are told, and its image service is not."""
    return None if request.url == IMAGE_AT else TellFetch(audience="world")


def a_run(store, path, holder, *, room: int = 1 << 20, label=told_records):
    """One run of the backfill in a process of its own, over the queue at `path`; (tally, told, asked)."""
    outbox = Outbox(path, now=lambda: INSTANT, waiting_cap_bytes=room)
    holder.asked.clear()
    before = 0 if not path.exists() else len(outbox.next_waiting(100))
    tap = TellingTransport(source="linked", label=label, outbox=outbox, inner=httpx.MockTransport(holder))
    route = Route(plugin="linked", reader=LinkedReader(httpx.Client(transport=tap, follow_redirects=True)))
    try:
        report = walk(store, outbox, lambda url, provider: route, Clock(), pace_seconds=0)
        return report.plugins["linked"], len(outbox.next_waiting(100)) - before, list(holder.asked)
    finally:
        outbox.close()


@pytest.fixture(params=[RECORD_AT, "https://holder.test/works/7"], ids=["its own address", "another address"])
def linked_page(services, request):
    """A page whose address is its reader's own first fetch, or is not."""
    hold(services, request.param)
    return request.param


@pytest.mark.parametrize(
    ("faults", "counted", "told"),
    [
        ({}, "read", 2),
        ({RECORD_AT: 404}, "gone", 1),
        ({LINKED_AT: 410}, "gone", 2),
        ({IMAGE_AT: 404}, "read", 2),
        ({IMAGE_AT: 503}, "read", 2),
        ({IMAGE_AT: OUTAGE}, "read", 2),
        ({IMAGE_AT: httpx.ReadTimeout("no answer")}, "read", 2),
        ({IMAGE_AT: ImageSearchFailure("the read's time was up")}, "read", 2),
        ({LINKED_AT: MOVED_TO, IMAGE_AT: 503}, "read", 2),
    ],
    ids=[
        "told whole",
        "gone",
        "its linked record gone",
        "told, then no image service there",
        "told, then the image service down",
        "told, then an outage page from the image service",
        "told, then the image service never answers",
        "told, then the host stops waiting for the image service",
        "told where a redirect led, then the image service down",
    ],
)
def test_a_page_whose_record_was_told_is_done_and_no_later_run_asks_it(store, tmp_path, linked_page, faults, counted, told):
    path = tmp_path / "heresay" / "outbox.sqlite"

    first, queued, _ = a_run(store, path, Holder(faults=faults))
    assert (getattr(first, counted), first.failed, queued) == (1, 0, told)

    for _again in range(2):
        tally, queued, asked = a_run(store, path, Holder())
        assert (tally.already, asked, queued) == (1, [], 0)


@pytest.mark.parametrize(
    ("faults", "room"),
    [
        ({RECORD_AT: 503}, None),
        ({LINKED_AT: 503}, None),
        ({RECORD_AT: OUTAGE}, None),
        ({LINKED_AT: OUTAGE}, None),
        ({LINKED_AT: httpx.ReadTimeout("no answer")}, None),
        ({LINKED_AT: ImageSearchFailure("the read's time was up")}, None),
        ({LINKED_AT: MOVED_TO, MOVED_TO: 503}, None),
        ({}, 1),
        ({}, 3000),
        ({RECORD_AT: Killed()}, None),
        ({LINKED_AT: Killed()}, None),
        ({IMAGE_AT: Killed()}, None),
    ],
    ids=[
        "record refused",
        "linked record refused",
        "outage under a 200",
        "outage under a 200 for the linked record",
        "linked record never answered",
        "the host stops waiting for the linked record",
        "linked record refused where a redirect led",
        "queue full before",
        "queue full part way",
        "killed at the record",
        "killed at the linked record",
        "killed at the image service",
    ],
)
def test_a_page_whose_record_was_not_told_whole_is_asked_by_the_next_run_and_by_none_after_that(
    store, tmp_path, linked_page, faults, room
):
    path = tmp_path / "heresay" / "outbox.sqlite"
    if any(isinstance(fault, Killed) for fault in faults.values()):
        with pytest.raises(Killed):
            a_run(store, path, Holder(faults=faults))
    else:
        first, _, _ = a_run(store, path, Holder(faults=faults), **({} if room is None else {"room": room}))
        assert (first.failed, first.read, first.gone) == (1, 0, 0)

    second, queued, asked = a_run(store, path, Holder())
    assert (second.read, second.told, second.already, second.failed) == (1, 1, 0, 0)
    assert (asked, queued) == ([RECORD_AT, LINKED_AT, IMAGE_AT], 2)

    third, queued, asked = a_run(store, path, Holder())
    assert (third.already, asked, queued) == (1, [], 0)


@pytest.mark.parametrize("mislabelled", ["raises", "answers something else"])
def test_a_record_whose_label_is_at_fault_is_not_taken_for_an_image_service(store, tmp_path, linked_page, mislabelled):
    """The first record is told and the second is refused; taken for an image service, the second would leave the page done."""

    def label(request):
        if request.url != LINKED_AT:
            return told_records(request)
        if mislabelled == "raises":
            raise RuntimeError("a bug in the label")
        return "world"

    path = tmp_path / "heresay" / "outbox.sqlite"
    tally, queued, _ = a_run(store, path, Holder(faults={LINKED_AT: 503}), label=label)
    assert (tally.failed, tally.read, queued) == (1, 0, 1)


def test_a_failed_page_of_a_plugin_that_tells_nothing_is_counted_failed_and_asked_again(store, tmp_path, linked_page):
    """With no record marked, nothing says the failure came after one."""
    path = tmp_path / "heresay" / "outbox.sqlite"
    for _run in range(2):
        tally, queued, asked = a_run(store, path, Holder(faults={IMAGE_AT: 503}), label=lambda request: None)
        assert (tally.failed, tally.read, tally.already, queued) == (1, 0, 0, 0)
        assert asked == [RECORD_AT, LINKED_AT, IMAGE_AT]


@pytest.mark.parametrize("room", [1, 3000], ids=["no room", "room for the first record only"])
def test_an_answer_the_queue_did_not_keep_is_not_one_that_was_told(tmp_path, room):
    outbox = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: INSTANT, waiting_cap_bytes=room)
    tap = TellingTransport(source="linked", label=told_records, outbox=outbox, inner=httpx.MockTransport(Holder()))
    with reads.watching() as asked:
        LinkedReader(httpx.Client(transport=tap)).read(RECORD_AT)
    outbox.close()

    first = reads.Telling.NOTHING if room == 1 else reads.Telling.READ
    assert [(request.marked, request.told) for request in asked.requests] == [
        (True, first),
        (True, reads.Telling.NOTHING),
        (False, reads.Telling.NOTHING),
    ]


def test_the_queues_file_tells_a_page_that_failed_from_one_a_run_was_killed_at(store, tmp_path, linked_page):
    path = tmp_path / "heresay" / "outbox.sqlite"

    def outcome():
        with contextlib.closing(sqlite3.connect(path)) as file:
            return file.execute("SELECT outcome FROM backfilled WHERE url = ?", (linked_page,)).fetchall()

    with pytest.raises(Killed):
        a_run(store, path, Holder(faults={RECORD_AT: Killed()}))
    assert outcome() == [("asked",)]
    a_run(store, path, Holder(faults={RECORD_AT: 503}))
    assert outcome() == [("failed",)]


# -- when a page that never finishes is set aside ----------------------------------------
#
# The reader stops at a record it was given: at a sound one naming an image it will not
# take, or at an outage page under a 200. Nothing can tell those apart, so both count.

STOPPED_AT_THE_RECORD = {LINKED_AT: OUTAGE}


def came_to(tally):
    """The tally's counts that are not nought."""
    return {name: count for name, count in backfilling._counts(tally).items() if count}


def said_of_pages(caplog):
    return [record.event for record in caplog.records if getattr(record, "event", "").startswith("heresay.backfill_page")]


@pytest.mark.parametrize("fault", [STOPPED_AT_THE_RECORD, {RECORD_AT: OUTAGE}], ids=["the linked record", "the first"])
def test_the_third_run_to_stop_at_a_told_record_sets_the_page_aside_and_no_later_run_asks_it(
    store, tmp_path, linked_page, caplog, fault
):
    path = tmp_path / "heresay" / "outbox.sqlite"
    for _run in range(2):
        tally, queued, _ = a_run(store, path, Holder(faults=fault))
        assert came_to(tally) == {"failed": 1}
        assert queued > 0
    assert said_of_pages(caplog) == ["heresay.backfill_page_failed"] * 2
    caplog.clear()

    tally, _, _ = a_run(store, path, Holder(faults=fault))

    assert came_to(tally) == {"set_aside": 1}
    assert said_of_pages(caplog) == ["heresay.backfill_page_set_aside"]
    (line,) = (record for record in caplog.records if getattr(record, "event", None) == "heresay.backfill_page_set_aside")
    assert (line.page, line.plugin, line.tries, line.levelname) == (linked_page, "linked", 3, "WARNING")
    assert "is not what it should be" in line.error
    caplog.clear()

    for _later in range(2):
        tally, queued, asked = a_run(store, path, Holder())
        assert (came_to(tally), queued, asked) == ({"set_aside": 1}, 0, [])
    assert said_of_pages(caplog) == []


def test_a_page_told_after_two_runs_stopped_at_its_record_ends_as_read(store, tmp_path, linked_page):
    path = tmp_path / "heresay" / "outbox.sqlite"
    for _run in range(2):
        assert came_to(a_run(store, path, Holder(faults=STOPPED_AT_THE_RECORD))[0]) == {"failed": 1}

    assert came_to(a_run(store, path, Holder())[0]) == {"read": 1, "told": 1}

    tally, _, asked = a_run(store, path, Holder())
    assert (came_to(tally), asked) == ({"already": 1}, [])


@pytest.mark.parametrize(
    ("faults", "room"),
    [
        ({RECORD_AT: 503}, None),
        ({RECORD_AT: httpx.ConnectError("no route")}, None),
        ({LINKED_AT: 503}, None),
        ({}, 1),
        ({}, 3000),
        (STOPPED_AT_THE_RECORD, 1),
        ({LINKED_AT: Killed()}, None),
    ],
    ids=[
        "record refused",
        "record never answered",
        "linked record refused",
        "queue full before",
        "queue full part way",
        "queue full, and the reader stopped at the record",
        "killed",
    ],
)
def test_no_number_of_runs_its_record_was_not_told_in_sets_a_page_aside(store, tmp_path, linked_page, faults, room):
    """Two runs that count come first, so one wrongly counted would be the third."""
    path = tmp_path / "heresay" / "outbox.sqlite"
    for _run in range(2):
        a_run(store, path, Holder(faults=STOPPED_AT_THE_RECORD))
    with contextlib.closing(sqlite3.connect(path)) as file:
        (waiting,) = file.execute("SELECT SUM(size) FROM items").fetchone()

    for _run in range(5):
        if any(isinstance(fault, Killed) for fault in faults.values()):
            with pytest.raises(Killed):
                a_run(store, path, Holder(faults=faults))
            continue
        tally, _, asked = a_run(store, path, Holder(faults=faults), **({} if room is None else {"room": waiting + room}))
        assert came_to(tally) == {"failed": 1}
        assert asked[0] == RECORD_AT

    tally, _, asked = a_run(store, path, Holder(faults=STOPPED_AT_THE_RECORD))
    assert (came_to(tally), asked) == ({"set_aside": 1}, [RECORD_AT, LINKED_AT]), "the two that counted were forgotten"


def test_a_museum_down_for_five_runs_is_still_asked_by_the_sixth(store, tmp_path, linked_page):
    path = tmp_path / "heresay" / "outbox.sqlite"
    for _run in range(5):
        assert came_to(a_run(store, path, Holder(faults={RECORD_AT: 503}))[0]) == {"failed": 1}

    assert came_to(a_run(store, path, Holder())[0]) == {"read": 1, "told": 1}


def test_a_limit_of_one_reaches_the_next_page_once_the_first_is_set_aside(services, store, outbox, museum, reader, clock):
    hold(services, page(1), page(2))
    museum.bodies["1"] = b'{"detail":"down for maintenance"}'

    for _run in range(4):
        walk(store, outbox, route_of(reader), clock, pace_seconds=0, limit=1)

    assert museum.asked == ["1", "1", "1", "2"]


def test_the_try_that_would_set_a_page_aside_is_not_counted_while_the_queue_is_held(
    services, store, outbox, museum, reader, clock, monkeypatch
):
    hold(services, page(1), page(2))
    museum.bodies["1"] = b'{"detail":"down for maintenance"}'

    def held(url, **_):
        raise backfilling.Busy("held for now")

    for _run in range(2):
        walk(store, outbox, route_of(reader), clock, pace_seconds=0)
    monkeypatch.setattr(outbox, "mark_tried", held)
    assert came_to(walk(store, outbox, route_of(reader), clock, pace_seconds=0).plugins["artic"]) == {"failed": 1, "already": 1}
    monkeypatch.undo()
    assert came_to(walk(store, outbox, route_of(reader), clock, pace_seconds=0).plugins["artic"]) == {
        "set_aside": 1,
        "already": 1,
    }


@pytest.mark.parametrize("left_as", ["asked", "failed"])
def test_a_page_recorded_before_tries_were_counted_has_had_none(store, tmp_path, linked_page, left_as):
    """The table then had no such column. A dry run reads it as it is, and adds none."""
    path = tmp_path / "heresay" / "outbox.sqlite"
    with contextlib.closing(Outbox(path)) as outbox:
        outbox.put(Kind.FETCH, source="x", payload={"n": 1})
    with contextlib.closing(sqlite3.connect(path)) as file:
        file.execute("CREATE TABLE backfilled (url TEXT PRIMARY KEY, outcome TEXT NOT NULL, at TEXT NOT NULL) WITHOUT ROWID")
        file.execute("INSERT INTO backfilled VALUES (?, ?, '2026-12-24T00:00:00+00:00')", (linked_page, left_as))
        file.commit()
    as_it_was = _schema_and_bytes(path)
    with contextlib.closing(_reopened(path)) as outbox:
        dry = walk(store, outbox, lambda url, provider: Route(plugin="linked", reader=LinkedReader(None)), Clock(), dry_run=True)
    assert came_to(dry.plugins["linked"]) == {"would_read": 1}
    assert _schema_and_bytes(path) == as_it_was

    ends = [came_to(a_run(store, path, Holder(faults=STOPPED_AT_THE_RECORD))[0]) for _run in range(4)]

    assert ends == [{"failed": 1}, {"failed": 1}, {"set_aside": 1}, {"set_aside": 1}]


#: What `operational-spec.md` § Telling Heresay has an operator run to have a page asked again.
ASK_AGAIN = "UPDATE backfilled SET outcome = 'failed', tries = 0 WHERE url = ?"


def test_a_page_set_aside_is_asked_again_once_an_operator_says_so_with_three_tries_more(store, tmp_path, linked_page):
    path = tmp_path / "heresay" / "outbox.sqlite"
    for _run in range(3):
        a_run(store, path, Holder(faults=STOPPED_AT_THE_RECORD))

    with contextlib.closing(sqlite3.connect(path)) as file:
        assert file.execute("SELECT url FROM backfilled WHERE outcome = 'set aside'").fetchall() == [(linked_page,)]
        file.execute(ASK_AGAIN, (linked_page,))
        file.commit()

    ends = [came_to(a_run(store, path, Holder(faults=STOPPED_AT_THE_RECORD))[0]) for _run in range(3)]
    assert ends == [{"failed": 1}, {"failed": 1}, {"set_aside": 1}]


def test_the_summary_counts_a_page_set_aside_apart_from_the_failed_and_the_read(store, tmp_path, linked_page):
    path = tmp_path / "heresay" / "outbox.sqlite"
    for _run in range(3):
        a_run(store, path, Holder(faults=STOPPED_AT_THE_RECORD))
    route = Route(plugin="linked", reader=LinkedReader(None))
    printed = {}
    for dry_run in (False, True):
        out = io.StringIO()
        with contextlib.closing(_reopened(path)) as outbox:
            describe(walk(store, outbox, lambda url, provider: route, Clock(), dry_run=dry_run), dry_run=dry_run, out=out)
        printed[dry_run] = out.getvalue().splitlines()[0]

    assert printed == {
        False: "linked       read 0; told 0; not told 0; gone 0; failed 0; set aside after 3 tries 1; already read 0; "
        "not readable here 0",
        True: "linked       would read 0; set aside after 3 tries 1; already read 0; not readable here 0",
    }
