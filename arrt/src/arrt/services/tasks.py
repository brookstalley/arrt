"""The task board: each background job's last pass and its next, for System › Tasks and `art_display(action='tasks')`.

Every job the server runs on its own reports here: the four on `arrt.periodic`'s
loop (the backup, the scheduler, the topic sweep and the acquisition queue)
through that loop, and Heresay's sender from its own task. A job appears once
it starts, so a job the deployment does not run (no `BACKUP_DIR`, no registry,
sending off) is not listed; what is listed is what runs.

**In memory, since this server started.** Nothing here is written to the
catalogue: a pass's record is about this process, and the journal holds every
pass's own line for longer than any page would show.

**Read-only.** Nothing here starts a job; a *Run now* would be a service act,
with an MCP twin and spend gating for the jobs that spend.

**Thread-safe and cheap.** Jobs report from their own threads, and the event
loop's sender from it, so each call takes one lock for a dictionary update. A
report for a task never registered raises `KeyError`; the loop's reporter
(`periodic.Reporter`) is what guarantees a job outlives a report that raises.
"""

import threading
from dataclasses import dataclass, replace
from datetime import datetime

from arrt.periodic import Outcome


@dataclass(frozen=True, slots=True)
class TaskReading:
    """One job as the board holds it."""

    #: The fixed key: `backup`, `scheduler`, `topic_sweep`, `fact_sweep`, `kept_scans`, `todays_finds`, `acquisition_queue`,
    #: `heresay`.
    task: str
    title: str
    #: When it runs, in words.
    schedule: str
    #: The longest wait between its passes.
    interval_seconds: float
    #: True when something can wake it before `next_due_at` (an acceptance, a nudge).
    wakes_early: bool
    #: When the pass in flight began; None when none is.
    running_since: datetime | None = None
    last_started_at: datetime | None = None
    last_ended_at: datetime | None = None
    last_outcome: Outcome | None = None
    #: What the last pass did, or why it failed, in one line.
    last_detail: str | None = None
    #: When the next pass is due: at the latest, when `wakes_early`.
    next_due_at: datetime | None = None

    @property
    def last_seconds(self) -> float | None:
        """How long the last pass took; None before one has ended."""
        if self.last_started_at is None or self.last_ended_at is None:
            return None
        return max(0.0, (self.last_ended_at - self.last_started_at).total_seconds())


class TaskBoard:
    """What each background job last did and does next, in the order the jobs started."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, TaskReading] = {}

    def register(
        self, task: str, *, title: str, schedule: str, interval_seconds: float, wakes_early: bool, next_due_at: datetime
    ) -> None:
        """List a job as it starts. A job started again (a second server lifespan in one process) is listed afresh."""
        with self._lock:
            self._tasks[task] = TaskReading(
                task=task,
                title=title,
                schedule=schedule,
                interval_seconds=interval_seconds,
                wakes_early=wakes_early,
                next_due_at=next_due_at,
            )

    def begun(self, task: str, *, at: datetime) -> None:
        """A pass began."""
        with self._lock:
            self._tasks[task] = replace(self._tasks[task], running_since=at)

    def ended(self, task: str, *, at: datetime, outcome: Outcome, detail: str, next_due_at: datetime | None) -> None:
        """A pass ended, how, having done what, and when the next is due."""
        with self._lock:
            reading = self._tasks[task]
            self._tasks[task] = replace(
                reading,
                running_since=None,
                last_started_at=reading.running_since,
                last_ended_at=at,
                last_outcome=outcome,
                last_detail=detail,
                next_due_at=next_due_at,
            )

    def readings(self) -> tuple[TaskReading, ...]:
        """Every job listed, in the order each started."""
        with self._lock:
            return tuple(self._tasks.values())
