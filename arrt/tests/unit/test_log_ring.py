"""The log ring (`arrt.logs.LogRing`) and the reading System › Logs takes of it (`SystemService.logs`).

The ring holds what `JsonFormatter` wrote, so what the page shows is what the
journal holds, scrubbed alike. It is bounded, and it must never block or fail a
logging call: a record it cannot format is dropped and counted, and a slow
reader holds up no logger.
"""

import json
import logging
import threading
from pathlib import Path

import pytest
from fakes import GATE_SECONDS

from arrt import logs
from arrt.logs import RING, LogRing
from arrt.services.errors import ServiceError
from arrt.services.system import DEFAULT_LOG_LIMIT, SystemService
from arrt.services.tasks import TaskBoard


@pytest.fixture
def logger():
    """A logger of its own, writing to nothing but the ring a test attaches, at every level."""
    named = logging.getLogger("arrt.tests.log_ring")
    named.setLevel(logging.DEBUG)
    named.propagate = False
    yield named
    for handler in list(named.handlers):
        named.removeHandler(handler)
    named.propagate = True
    named.setLevel(logging.NOTSET)


def attached(logger, capacity: int = 10) -> LogRing:
    ring = LogRing(capacity)
    logger.addHandler(ring)
    return ring


def test_the_ring_holds_what_the_journal_s_formatter_writes_newest_first(logger):
    ring = attached(logger)
    logger.info("first", extra={"event": "probe.first", "count": 2})
    logger.warning("second")

    held = ring.lines()

    assert [line["message"] for line in held] == ["second", "first"]
    record = logging.LogRecord("arrt.tests.log_ring", logging.INFO, __file__, 1, "first", (), None)
    record.event, record.count = "probe.first", 2
    expected = json.loads(logs.JsonFormatter().format(record))
    assert {key: held[1][key] for key in expected if key != "time"} == {
        key: value for key, value in expected.items() if key != "time"
    }


def test_the_ring_holds_its_bound_and_drops_the_oldest(logger):
    ring = attached(logger, capacity=3)
    for number in range(5):
        logger.info("line %d", number)

    assert [line["message"] for line in ring.lines()] == ["line 4", "line 3", "line 2"]


def test_a_secret_in_a_url_reaches_the_ring_scrubbed(logger):
    ring = attached(logger)
    logger.warning(
        "GET https://museum.example/api/works?apikey=sk-live-123 failed",
        extra={"event": "probe.failed", "url": "https://museum.example/api?token=tok-456"},
    )

    (line,) = ring.lines()
    assert "sk-live-123" not in json.dumps(line)
    assert "tok-456" not in json.dumps(line)
    assert line["message"] == "GET https://museum.example/api/works?… failed"


def test_a_record_the_ring_cannot_format_neither_raises_nor_is_held_and_is_counted(logger):
    ring = attached(logger)

    class Raises(logging.Formatter):
        def format(self, record):
            raise RuntimeError("the formatter broke")

    ring.setFormatter(Raises())

    logger.info("this call must return")

    assert ring.lines() == ()
    assert ring.unformatted == 1


def test_a_slow_reader_never_holds_up_a_logging_call(logger, monkeypatch):
    """Reading parses outside the ring's lock: a reader stuck in a parse leaves every logger free."""
    ring = attached(logger)
    logger.info("already held")
    inside, release = threading.Event(), threading.Event()
    real_loads = json.loads

    def slow_loads(text, *args, **kwargs):
        inside.set()
        assert release.wait(GATE_SECONDS)
        return real_loads(text, *args, **kwargs)

    monkeypatch.setattr(logs.json, "loads", slow_loads)
    reader = threading.Thread(target=ring.lines)
    reader.start()
    try:
        assert inside.wait(GATE_SECONDS), "the reader never reached its parse"
        logged = threading.Event()
        writer = threading.Thread(target=lambda: (logger.info("logged while a reader parses"), logged.set()))
        writer.start()
        assert logged.wait(1.0), "a logging call waited on a reader"
    finally:
        release.set()
        reader.join(timeout=GATE_SECONDS)
    monkeypatch.undo()
    assert [line["message"] for line in ring.lines()] == ["logged while a reader parses", "already held"]


def test_configuring_twice_installs_the_process_s_ring_once_beside_the_journal():
    root = logging.getLogger()
    logs.configure()
    logs.configure()

    assert sum(handler is RING for handler in root.handlers) == 1


def test_a_ring_holds_at_least_one_line():
    with pytest.raises(ValueError, match="at least one line"):
        LogRing(0)


# -- the reading System › Logs takes -------------------------------------------------


def a_reading_of(ring: LogRing) -> SystemService:
    return SystemService(tasks=TaskBoard(), ring=ring, art_root=Path("/art"))


def test_a_reading_narrows_to_a_level_and_above_newest_first_and_carries_each_line_s_fields(logger):
    ring = attached(logger)
    logger.debug("debug")
    logger.info("info", extra={"event": "probe.info"})
    logger.warning("warning", extra={"event": "probe.warning", "wall_id": "w1"})
    logger.error("error")

    reading = a_reading_of(ring).logs(level="warning")

    assert [line.message for line in reading.lines] == ["error", "warning"]
    assert reading.level == "WARNING"
    warning = reading.lines[1]
    assert (warning.level, warning.logger, warning.event) == ("WARNING", "arrt.tests.log_ring", "probe.warning")
    # The test harness stamps records with fields of its own; what matters is the
    # line's own, and that no column is said twice.
    assert warning.fields["wall_id"] == "w1"
    assert not set(warning.fields) & {"time", "level", "logger", "message", "event"}
    assert (reading.held, reading.capacity) == (4, 10)


def test_a_reading_returns_at_most_its_limit_the_newest_and_two_hundred_when_not_told(logger):
    ring = attached(logger, capacity=300)
    for number in range(250):
        logger.info("line %d", number)
    system = a_reading_of(ring)

    assert [line.message for line in system.logs(limit=2).lines] == ["line 249", "line 248"]
    told_nothing = system.logs()
    assert (len(told_nothing.lines), told_nothing.limit) == (DEFAULT_LOG_LIMIT, DEFAULT_LOG_LIMIT)
    assert told_nothing.level is None


@pytest.mark.parametrize(
    ("asked", "refusal"),
    [
        ({"level": "LOUD"}, "level must be one of DEBUG, INFO, WARNING, ERROR, CRITICAL, not 'LOUD'"),
        ({"limit": 0}, "limit must be from 1 to 10, not 0"),
        ({"limit": 11}, "limit must be from 1 to 10, not 11"),
    ],
)
def test_a_level_or_a_limit_outside_what_is_held_is_refused_by_name(logger, asked, refusal):
    with pytest.raises(ServiceError) as refused:
        a_reading_of(attached(logger)).logs(**asked)

    assert str(refused.value) == refusal


# -- an answered request's access line is not held -------------------------------------


def _access(logger, target: str, status: int) -> None:
    """One access line as uvicorn writes it: `(client address, method, target, HTTP version, status)`."""
    logger.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:50000", "GET", target, "1.1", status)


@pytest.fixture
def access():
    """uvicorn's access logger, writing to nothing but the ring a test attaches."""
    named = logging.getLogger("uvicorn.access")
    before = (named.level, named.propagate, list(named.handlers), list(named.filters))
    named.setLevel(logging.INFO)
    named.propagate = False
    for handler in before[2]:
        named.removeHandler(handler)
    for kept in before[3]:
        named.removeFilter(kept)
    yield named
    for handler in list(named.handlers):
        named.removeHandler(handler)
    named.level, named.propagate = before[0], before[1]
    for handler in before[2]:
        named.addHandler(handler)
    for kept in before[3]:
        named.addFilter(kept)


@pytest.mark.parametrize("status", [200, 204, 206, 301, 304, 399])
def test_an_answered_request_s_access_line_is_not_held(access, status):
    """Opening Logs asks for the page's own scripts: held, those lines were every line the page showed."""
    ring = attached(access)

    _access(access, "/static/screens/logs.js", status)
    _access(access, "/api/system/logs?level=WARNING", status)

    assert ring.lines() == ()


@pytest.mark.parametrize("status", [400, 404, 413, 500, 503])
def test_a_refused_or_failed_request_s_access_line_is_held(access, status):
    ring = attached(access)

    _access(access, "/api/works/none-such", status)

    (line,) = ring.lines()
    assert line["logger"] == "uvicorn.access"
    assert f'"GET /api/works/none-such HTTP/1.1" {status}' in line["message"]


def test_an_access_line_in_a_shape_the_ring_does_not_know_is_held(access):
    """A filter that dropped what it did not understand would make a missing line mean two things."""
    ring = attached(access)

    access.info("served %s", "/static/app.js")
    access.info('%s - "%s %s HTTP/%s" %s', "127.0.0.1:50000", "GET", "/static/app.js", "1.1", "200")

    assert [line["message"] for line in ring.lines()] == [
        '127.0.0.1:50000 - "GET /static/app.js HTTP/1.1" 200',
        "served /static/app.js",
    ]


def test_another_logger_s_line_that_reads_like_an_access_line_is_held(logger):
    ring = attached(logger)

    _access(logger, "/static/app.js", 200)

    assert len(ring.lines()) == 1


def test_the_journal_still_writes_an_answered_request_s_access_line(access):
    """Only the ring leaves it out: the container's output keeps every line but a Player's answered poll."""
    logs.configure()
    journal = next(handler for handler in logging.getLogger().handlers if getattr(handler, logs._INSTALLED, False))

    assert not any(isinstance(kept, logs.QuietAnsweredRequests) for kept in journal.filters)
    assert any(isinstance(kept, logs.QuietAnsweredRequests) for kept in RING.filters)
