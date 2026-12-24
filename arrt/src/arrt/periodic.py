"""A job run over and over on a daemon thread until the server stops: the one loop the background jobs share.

The backup, the scheduler, the topic sweep and the acquisition queue each run
the same shape: a pass at once (or after a first wait), then a wait for the
next, until a stop is asked for; a shutdown that sets the stop, wakes the job
and joins the thread for a bound; and a line saying so when the thread would not
stop in time. Each copied that shape by hand, and each copy was a place a fault
could hide. Here it is written once, and each job says only what differs: what
one pass does, how it waits, what wakes it, and the words of its lines.

**A pass that raises never ends the loop.** A background loop that dies stops
doing its work in silence, so a pass's failure is logged and the next pass runs
as it would have. Two kinds of failure are told apart:

- a failure the job has already said in the log (its `quiet` types: `Logged`,
  and whatever else the job logs before it raises) is recorded on the task
  board and logged **nothing more**, so one failed pass is one line;
- anything else is unexpected, and is logged with its traceback once, under
  the job's own event.

**Every pass is reported to the task board** (`arrt.services.tasks`): when it
began, when it ended, what it did or why it failed, and when the next is due.
The board is for a person reading System › Tasks, so **a board that cannot be
written to never stops a job**: each report is its own guarded call, and one
that raises is logged and dropped.

No persistence or Library module is imported here, and nothing here knows
which jobs exist: a job's module builds its `Job` and starts it.
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, Protocol

from arrt import clock as ambient
from arrt.counting import counted
from arrt.logs import scrub

log = logging.getLogger(__name__)

#: How long a report of a pass's failure may run, so a failure whose text is a
#: whole page (a museum's error body) reads as one line on the board.
DETAIL_CHARACTERS: Final[int] = 500


#: How soon a job asks again after someone did not answer it.
ASK_AGAIN_SECONDS: Final[float] = 300.0


def asked_again_in(silences: int, *, longest: float) -> float:
    """How long to leave someone who has not answered `silences` times running, in seconds.

    Five minutes, and three times as long each time after, up to `longest`: most
    silences are over in a minute, and one that is not should not be asked about
    all day.
    """
    # The power is bounded because only the wait has a limit: silences have none.
    return min(ASK_AGAIN_SECONDS * 3 ** min(silences - 1, 10), longest)


class Outcome(StrEnum):
    """How a pass ended."""

    OK = "ok"
    FAILED = "failed"


class Board(Protocol):
    """What the loop tells about each pass: `arrt.services.tasks.TaskBoard`, or a test's own."""

    def register(
        self, task: str, *, title: str, schedule: str, interval_seconds: float, wakes_early: bool, next_due_at: datetime
    ) -> None: ...

    def begun(self, task: str, *, at: datetime) -> None: ...

    def ended(self, task: str, *, at: datetime, outcome: Outcome, detail: str, next_due_at: datetime | None) -> None: ...


class Logged(Exception):
    """A pass failed and has already said so in the log; the loop records it and logs nothing more.

    Its text is what the board says the pass did.
    """


@dataclass(frozen=True, slots=True)
class Job:
    """One background job: what a pass does, how it waits, and the words of its lines."""

    #: The board's key for it, fixed: `backup`, `scheduler`, `topic_sweep`, `fact_sweep`, `kept_scans`, `todays_finds`,
    #: `acquisition_queue`.
    task: str
    #: What System › Tasks calls it.
    title: str
    #: When it runs, in words, for the same page: "Every 24 hours".
    schedule: str
    #: The thread's name, in a stack dump and in the tests that look for it.
    thread_name: str
    #: One pass, given the loop's stop to check between its steps. Returns what
    #: it did, in a short sentence for the board.
    run_pass: Callable[[threading.Event], str]
    #: The longest wait between passes.
    interval_seconds: float
    #: The event and message of a pass that raised what the job did not expect.
    failed_event: str
    failed_message: str
    #: The event and message of a thread that would not stop within `join_seconds`.
    wedged_event: str
    wedged_message: str
    #: How long a shutdown waits for the pass in flight.
    join_seconds: float
    #: Waits for the next pass itself, returning early when woken; None waits
    #: `interval_seconds` on the stop. A job whose wait can be woken (an
    #: acceptance nudging the queue) gives its own.
    wait: Callable[[], None] | None = None
    #: What a shutdown calls after setting the stop, so a job waiting on its own
    #: event, or in a pass that checks one, notices.
    wake: Callable[[], None] = lambda: None
    #: How long before the first pass; none by default, so it runs at once.
    first_wait_seconds: float = 0.0
    #: The failures the job logs itself before raising: recorded, never logged again.
    quiet: tuple[type[Exception], ...] = (Logged,)
    #: Called with an unexpected failure after it is logged (the queue pauses on one).
    on_failure: Callable[[Exception], None] = lambda _exc: None


def start(
    job: Job,
    *,
    board: Board | None = None,
    clock: Callable[[], datetime] = ambient.now,
    after_pass: Callable[[], None] = lambda: None,
) -> Callable[[], None]:
    """Run `job` on a daemon thread, returning the call that stops it.

    The halt sets the stop, wakes the job, and joins the thread for
    `job.join_seconds`; a thread still alive after that is logged under the
    job's wedged event and left, a daemon, to the process's exit.
    """
    stop = threading.Event()
    thread = threading.Thread(
        target=run,
        args=(job,),
        kwargs={"stop": stop, "board": board, "clock": clock, "after_pass": after_pass},
        name=job.thread_name,
        daemon=True,
    )
    thread.start()

    def halt() -> None:
        stop.set()
        job.wake()
        thread.join(timeout=job.join_seconds)
        if thread.is_alive():
            log.warning(job.wedged_message, extra={"event": job.wedged_event, "waited_seconds": job.join_seconds})

    return halt


def run(
    job: Job,
    *,
    stop: threading.Event,
    board: Board | None = None,
    clock: Callable[[], datetime] = ambient.now,
    after_pass: Callable[[], None] = lambda: None,
) -> None:
    """The loop itself, on the calling thread, until `stop` is set: what `start` runs.

    The first pass runs once the first wait is over, even if a stop was asked
    for in between that and here: a start that has decided to pass has. After
    each pass `after_pass` is called (the seam a test counts passes by), and the
    loop returns before waiting if the stop is set by then.
    """
    reporter = Reporter(board, job.task, clock=clock)
    reporter.register(
        title=job.title,
        schedule=job.schedule,
        interval_seconds=job.interval_seconds,
        wakes_early=job.wait is not None,
        first_in_seconds=job.first_wait_seconds,
    )
    if job.first_wait_seconds > 0 and stop.wait(job.first_wait_seconds):
        return
    while True:
        _one_pass(job, reporter, stop)
        after_pass()
        if stop.is_set():
            return
        _wait(job, stop)
        if stop.is_set():
            return


def _one_pass(job: Job, reporter: Reporter, stop: threading.Event) -> None:
    reporter.begun()
    try:
        detail = job.run_pass(stop)
    except job.quiet as known:
        reporter.ended(Outcome.FAILED, str(known) or type(known).__name__, next_in_seconds=job.interval_seconds)
        return
    except Exception as exc:  # prawduct:allow prawduct/broad-except -- a background loop that dies stops its work, silently
        log.exception(job.failed_message, extra={"event": job.failed_event})
        _guarded(job.on_failure, exc)
        reporter.ended(Outcome.FAILED, f"raised {type(exc).__name__}: {exc}", next_in_seconds=job.interval_seconds)
        return
    reporter.ended(Outcome.OK, detail, next_in_seconds=job.interval_seconds)


def _wait(job: Job, stop: threading.Event) -> None:
    """Wait for the next pass; a wait that raises is logged and stood in for by the interval, so it cannot spin."""
    if job.wait is None:
        stop.wait(job.interval_seconds)
        return
    try:
        job.wait()
    except Exception:  # prawduct:allow prawduct/broad-except -- a loop whose wait raised would end, or spin
        log.exception(
            "a background job could not wait for its next pass", extra={"event": "periodic.wait_raised", "task": job.task}
        )
        stop.wait(job.interval_seconds)


def _guarded(call: Callable[[Exception], None], exc: Exception) -> None:
    try:
        call(exc)
    except Exception:  # prawduct:allow prawduct/broad-except -- what a failure triggers must not end the loop it is in
        log.exception("a background job's failure handler raised", extra={"event": "periodic.on_failure_raised"})


class Reporter:
    """One task's reports to the board, each guarded, so the board can never stop the job reporting to it.

    With no board it reports nothing. A report that raises is logged at WARNING
    under `tasks.report_failed` and dropped; the job goes on.
    """

    def __init__(self, board: Board | None, task: str, *, clock: Callable[[], datetime] = ambient.now) -> None:
        self._board = board
        self._task = task
        self._clock = clock

    def register(
        self, *, title: str, schedule: str, interval_seconds: float, wakes_early: bool, first_in_seconds: float = 0.0
    ) -> None:
        if self._board is not None:
            board = self._board
            self._guard(
                lambda: board.register(
                    self._task,
                    title=title,
                    schedule=schedule,
                    interval_seconds=interval_seconds,
                    wakes_early=wakes_early,
                    next_due_at=self._clock() + timedelta(seconds=first_in_seconds),
                )
            )

    def begun(self) -> None:
        if self._board is not None:
            board = self._board
            self._guard(lambda: board.begun(self._task, at=self._clock()))

    def ended(self, outcome: Outcome, detail: str, *, next_in_seconds: float | None) -> None:
        if self._board is not None:
            board = self._board

            def report() -> None:
                at = self._clock()
                due = None if next_in_seconds is None else at + timedelta(seconds=next_in_seconds)
                board.ended(self._task, at=at, outcome=outcome, detail=_said(detail), next_due_at=due)

            self._guard(report)

    def _guard(self, report: Callable[[], None]) -> None:
        try:
            report()
        except Exception:  # prawduct:allow prawduct/broad-except -- the board is a reading; a job must outlive it
            log.warning(
                "a background job's report to the task board failed; the job goes on",
                exc_info=True,
                extra={"event": "tasks.report_failed", "task": self._task},
            )


def _said(detail: str) -> str:
    """`detail` as the board shows it: one line, its URLs' query strings cut, at most `DETAIL_CHARACTERS` long."""
    line = " ".join(scrub(detail).split())
    return line if len(line) <= DETAIL_CHARACTERS else f"{line[: DETAIL_CHARACTERS - 1]}…"


def every(seconds: float) -> str:
    """How often a job runs, for its schedule on System › Tasks: "Every day", "Every 5 minutes", "Every 90 seconds"."""
    whole = round(seconds)
    for unit, length in (("day", 86_400), ("hour", 3_600), ("minute", 60), ("second", 1)):
        if whole and whole % length == 0:
            count = whole // length
            # One is said without its number: "Every day", never "Every 1 day".
            if count == 1:
                return f"Every {unit}"
            return f"Every {counted(count, unit)}"
    return "Continuously"
