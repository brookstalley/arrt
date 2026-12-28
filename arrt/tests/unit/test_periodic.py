"""The loop the background jobs share (`arrt.periodic`): passes, failures said once, reports, the halt and its bound.

Each job's own module keeps its own tests of what its passes do and how its
halt behaves (`test_backup_writer.py`, `test_scheduler.py`,
`test_topic_sweep.py`, `test_acquisition_queue.py`); these hold what every job
gets from the loop, through a job made here.
"""

import logging
import threading
from datetime import UTC, datetime, timedelta

import pytest
from fakes import GATE_SECONDS, Ticking

from arrt import periodic
from arrt.periodic import Logged, Outcome
from arrt.services.tasks import TaskBoard

START = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
THREAD = "periodic-under-test"


def a_job(run_pass, **overrides) -> periodic.Job:
    fields = {
        "task": "probe",
        "title": "Probe",
        "schedule": "Every minute",
        "thread_name": THREAD,
        "run_pass": run_pass,
        "interval_seconds": 60.0,
        "failed_event": "probe.raised",
        "failed_message": "a probe pass raised",
        "wedged_event": "probe.wedged",
        "wedged_message": "the probe did not stop when asked",
        "join_seconds": GATE_SECONDS,
    }
    fields.update(overrides)
    return periodic.Job(**fields)


def passes_then_stop(count: int):
    """An `after_pass` that sets the returned stop once `count` passes have run, and the list it counts them in."""
    stop = threading.Event()
    seen: list[int] = []

    def after_pass() -> None:
        seen.append(1)
        if len(seen) >= count:
            stop.set()

    return stop, seen, after_pass


def events(caplog) -> list[str]:
    return [getattr(record, "event", None) for record in caplog.records]


def test_a_pass_that_raises_the_unexpected_is_logged_once_with_its_traceback_and_the_next_pass_runs(caplog):
    calls = []

    def run_pass(_stop):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("something nobody anticipated")
        return "fine"

    stop, seen, after_pass = passes_then_stop(2)
    board = TaskBoard()
    with caplog.at_level(logging.INFO, logger="arrt.periodic"):
        periodic.run(a_job(run_pass, interval_seconds=0.0), stop=stop, board=board, clock=Ticking(START), after_pass=after_pass)

    assert len(seen) == 2, "the loop ended after a pass raised"
    (raised,) = [record for record in caplog.records if getattr(record, "event", None) == "probe.raised"]
    assert raised.exc_info is not None
    assert "something nobody anticipated" in str(raised.exc_info[1])
    (reading,) = board.readings()
    assert reading.last_outcome is Outcome.OK
    assert reading.last_detail == "fine"


def test_a_failure_the_job_has_logged_is_recorded_as_failed_and_logged_no_second_time(caplog):
    """The job says it; the loop records it. Two lines for one failed pass was the defect."""

    class DiskFull(OSError):
        pass

    def run_pass(_stop):
        logging.getLogger("arrt.probe").warning("the probe failed: no room", extra={"event": "probe.failed"})
        raise DiskFull("no room left on the device")

    stop, _, after_pass = passes_then_stop(1)
    board = TaskBoard()
    with caplog.at_level(logging.DEBUG):
        periodic.run(a_job(run_pass, quiet=(OSError,)), stop=stop, board=board, clock=Ticking(START), after_pass=after_pass)

    assert [event for event in events(caplog) if event and event.startswith("probe.")] == ["probe.failed"]
    (reading,) = board.readings()
    assert (reading.last_outcome, reading.last_detail) == (Outcome.FAILED, "no room left on the device")


def test_logged_is_quiet_for_every_job_and_its_text_is_the_board_s(caplog):
    stop, _, after_pass = passes_then_stop(1)
    board = TaskBoard()

    def run_pass(_stop):
        raise Logged("2 works due; the sweep raised (see the log)")

    with caplog.at_level(logging.DEBUG):
        periodic.run(a_job(run_pass), stop=stop, board=board, clock=Ticking(START), after_pass=after_pass)

    assert "probe.raised" not in events(caplog)
    (reading,) = board.readings()
    assert (reading.last_outcome, reading.last_detail) == (Outcome.FAILED, "2 works due; the sweep raised (see the log)")


def test_an_unexpected_failure_is_handed_to_the_job_after_it_is_logged():
    handed: list[Exception] = []
    stop, _, after_pass = passes_then_stop(1)
    boom = ValueError("the store said no")

    def run_pass(_stop):
        raise boom

    periodic.run(a_job(run_pass, on_failure=handed.append), stop=stop, after_pass=after_pass)

    assert handed == [boom]


def test_a_board_that_raises_on_every_report_never_stops_the_job(caplog):
    class Broken:
        def register(self, *args, **kwargs):
            raise RuntimeError("the board is broken")

        begun = ended = register

    ran = []
    stop, seen, after_pass = passes_then_stop(3)
    with caplog.at_level(logging.WARNING, logger="arrt.periodic"):
        periodic.run(
            a_job(lambda _stop: ran.append(1) or "did it", interval_seconds=0.0),
            stop=stop,
            board=Broken(),
            clock=Ticking(START),
            after_pass=after_pass,
        )

    assert (len(ran), len(seen)) == (3, 3)
    reports = [record for record in caplog.records if getattr(record, "event", None) == "tasks.report_failed"]
    # One for the registration, and a begun and an ended for each of the three passes.
    assert len(reports) == 7
    assert all(record.levelno == logging.WARNING and record.task == "probe" for record in reports)


def test_the_board_hears_when_each_pass_began_ended_and_when_the_next_is_due():
    clock = Ticking(START, step=timedelta(seconds=1))
    board = TaskBoard()
    stop, _, after_pass = passes_then_stop(1)

    periodic.run(
        a_job(lambda _stop: "did one thing", interval_seconds=300.0), stop=stop, board=board, clock=clock, after_pass=after_pass
    )

    (reading,) = board.readings()
    # Registered at START, begun a second later, ended a second after that.
    assert (reading.last_started_at, reading.last_ended_at) == (START + timedelta(seconds=1), START + timedelta(seconds=2))
    assert reading.next_due_at == START + timedelta(seconds=2, minutes=5)
    assert reading.running_since is None
    assert (reading.title, reading.schedule, reading.interval_seconds, reading.wakes_early) == (
        "Probe",
        "Every minute",
        300.0,
        False,
    )
    assert reading.last_seconds == 1.0


def test_a_pass_in_flight_shows_as_running_on_the_board():
    board = TaskBoard()
    inside, release = threading.Event(), threading.Event()

    def run_pass(_stop):
        inside.set()
        assert release.wait(GATE_SECONDS)
        return "done"

    halt = periodic.start(a_job(run_pass), board=board, clock=Ticking(START))
    try:
        assert inside.wait(GATE_SECONDS)
        (reading,) = board.readings()
        assert reading.running_since is not None
        assert reading.last_outcome is None
    finally:
        release.set()
        halt()


def test_what_the_board_says_a_pass_did_has_its_query_strings_cut_and_is_one_bounded_line():
    board = TaskBoard()
    stop, _, after_pass = passes_then_stop(1)
    long_tail = "x" * 2_000

    def run_pass(_stop):
        raise RuntimeError(f"GET https://museum.example/api?key=sk-secret-123\nfailed {long_tail}")

    periodic.run(a_job(run_pass), stop=stop, board=board, clock=Ticking(START), after_pass=after_pass)

    (reading,) = board.readings()
    assert "sk-secret-123" not in reading.last_detail
    assert "https://museum.example/api?…" in reading.last_detail
    assert "\n" not in reading.last_detail
    assert len(reading.last_detail) == periodic.DETAIL_CHARACTERS
    assert reading.last_detail.endswith("…")


def test_the_halt_waits_for_the_pass_in_flight_before_it_returns():
    inside, release = threading.Event(), threading.Event()
    order: list[str] = []

    def run_pass(_stop):
        inside.set()
        assert release.wait(GATE_SECONDS)
        order.append("passed")
        return "done"

    halt = periodic.start(a_job(run_pass))
    assert inside.wait(GATE_SECONDS)
    halting = threading.Thread(target=lambda: (halt(), order.append("halted")))
    halting.start()
    # A halt that did not join returns at once, well inside this.
    halting.join(timeout=0.2)
    assert halting.is_alive(), "the halt returned while the pass was still running"
    release.set()
    halting.join(timeout=GATE_SECONDS)

    assert order == ["passed", "halted"]
    assert THREAD not in {thread.name for thread in threading.enumerate()}


def test_a_thread_that_will_not_stop_is_logged_as_wedged_and_the_halt_returns_at_its_bound(caplog):
    inside, release = threading.Event(), threading.Event()

    def run_pass(_stop):
        inside.set()
        release.wait(GATE_SECONDS)
        return "done"

    halt = periodic.start(a_job(run_pass, join_seconds=0.05))
    try:
        assert inside.wait(GATE_SECONDS)
        with caplog.at_level(logging.WARNING, logger="arrt.periodic"):
            halt()
        (wedged,) = [record for record in caplog.records if getattr(record, "event", None) == "probe.wedged"]
        assert wedged.getMessage() == "the probe did not stop when asked"
        assert wedged.waited_seconds == 0.05
    finally:
        release.set()


def test_the_halt_wakes_a_job_waiting_on_its_own_event():
    woken = threading.Event()
    waits = []

    def wait():
        waits.append(1)
        woken.wait(GATE_SECONDS)

    passed = threading.Event()
    halt = periodic.start(
        a_job(lambda _stop: passed.set() or "done", interval_seconds=3600.0, wait=wait, wake=woken.set, join_seconds=GATE_SECONDS)
    )
    assert passed.wait(GATE_SECONDS)
    halting = threading.Thread(target=halt)
    halting.start()
    halting.join(timeout=GATE_SECONDS / 2)

    assert not halting.is_alive(), "the halt did not wake the job's own wait"
    assert THREAD not in {thread.name for thread in threading.enumerate()}


def test_a_stop_during_the_first_wait_runs_no_pass():
    ran = []
    halt = periodic.start(a_job(lambda _stop: ran.append(1) or "done", first_wait_seconds=3600.0))
    halt()

    assert ran == []
    assert THREAD not in {thread.name for thread in threading.enumerate()}


def test_the_first_pass_runs_though_the_stop_was_set_before_the_loop_began():
    """A start that decided to pass has: the backup's start-up pass is the case."""
    ran = []
    stop = threading.Event()
    stop.set()

    periodic.run(a_job(lambda _stop: ran.append(1) or "done"), stop=stop)

    assert ran == [1]


def test_the_pass_is_given_the_loop_s_stop():
    seen: list[threading.Event] = []
    stop, _, after_pass = passes_then_stop(1)

    periodic.run(a_job(lambda given: seen.append(given) or "done"), stop=stop, after_pass=after_pass)

    assert seen == [stop]


def test_a_wait_that_raises_is_logged_and_the_loop_passes_again(caplog):
    raised = []

    def wait():
        if not raised:
            raised.append(1)
            raise OSError("database disk image is malformed")

    stop, seen, after_pass = passes_then_stop(2)
    with caplog.at_level(logging.ERROR, logger="arrt.periodic"):
        periodic.run(a_job(lambda _stop: "done", interval_seconds=0.0, wait=wait), stop=stop, after_pass=after_pass)

    assert len(seen) == 2
    (failed,) = [record for record in caplog.records if getattr(record, "event", None) == "periodic.wait_raised"]
    assert failed.task == "probe"
    assert failed.exc_info is not None


def test_a_job_that_can_be_woken_is_registered_as_one():
    board = TaskBoard()
    stop, _, after_pass = passes_then_stop(1)

    periodic.run(a_job(lambda _stop: "done", wait=lambda: None), stop=stop, board=board, after_pass=after_pass)

    assert board.readings()[0].wakes_early is True


def test_a_first_wait_is_the_first_due_time_on_the_board():
    board = TaskBoard()
    halt = periodic.start(a_job(lambda _stop: "done", first_wait_seconds=600.0), board=board, clock=Ticking(START))
    halt()

    (reading,) = board.readings()
    assert reading.next_due_at == START + timedelta(minutes=10)
    assert reading.last_outcome is None


@pytest.mark.parametrize(
    ("seconds", "words"),
    [
        (86_400, "Every day"),
        (2 * 86_400, "Every 2 days"),
        (3_600, "Every hour"),
        (7_200, "Every 2 hours"),
        (300, "Every 5 minutes"),
        (60, "Every minute"),
        (90, "Every 90 seconds"),
        (1, "Every second"),
        (0.01, "Continuously"),
    ],
)
def test_a_schedule_says_its_interval_in_the_largest_whole_unit(seconds, words):
    assert periodic.every(seconds) == words


def test_who_has_not_answered_is_left_longer_each_time_and_never_past_the_longest():
    day = 86_400.0

    assert [periodic.asked_again_in(silences, longest=day) for silences in (1, 2, 3, 4)] == [300, 900, 2700, 8100]
    assert periodic.asked_again_in(10_000, longest=day) == day
    assert periodic.asked_again_in(1, longest=60) == 60
