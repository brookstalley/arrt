"""The task board (`arrt.services.tasks`) and what reports to it: the loop's jobs, and Heresay's sender."""

import asyncio
import threading
from datetime import UTC, datetime, timedelta

import pytest
from heresay_service import Heresay

from arrt.library.heresay.sender import Sender
from arrt.periodic import Outcome
from arrt.persistence.heresay_outbox import Kind, Outbox
from arrt.services.tasks import TaskBoard

AT = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def registered(board: TaskBoard, task: str = "backup", **fields) -> None:
    values = {
        "title": "Catalogue backup",
        "schedule": "Every day",
        "interval_seconds": 86_400.0,
        "wakes_early": False,
        "next_due_at": AT,
    }
    values.update(fields)
    board.register(task, **values)


def test_a_registered_job_has_run_no_pass_yet_and_is_due_when_it_said():
    board = TaskBoard()
    registered(board)

    (reading,) = board.readings()
    assert (reading.task, reading.title, reading.schedule, reading.next_due_at) == ("backup", "Catalogue backup", "Every day", AT)
    assert (reading.running_since, reading.last_started_at, reading.last_outcome, reading.last_seconds) == (None,) * 4


def test_a_pass_is_running_from_its_start_until_its_end_and_then_says_how_it_went():
    board = TaskBoard()
    registered(board)
    board.begun("backup", at=AT)
    running = board.readings()[0]
    board.ended("backup", at=AT + timedelta(seconds=3), outcome=Outcome.FAILED, detail="the disk is full", next_due_at=AT)

    ended = board.readings()[0]
    assert running.running_since == AT
    assert ended.running_since is None
    assert (ended.last_started_at, ended.last_ended_at, ended.last_seconds) == (AT, AT + timedelta(seconds=3), 3.0)
    assert (ended.last_outcome, ended.last_detail) == (Outcome.FAILED, "the disk is full")


def test_jobs_are_listed_in_the_order_they_started_and_a_restarted_one_is_listed_afresh():
    board = TaskBoard()
    registered(board, "topic_sweep")
    registered(board, "backup")
    board.begun("topic_sweep", at=AT)
    board.ended("topic_sweep", at=AT, outcome=Outcome.OK, detail="done", next_due_at=None)
    registered(board, "topic_sweep", title="Topic sweep")

    assert [reading.task for reading in board.readings()] == ["topic_sweep", "backup"]
    assert board.readings()[0].last_outcome is None


def test_a_report_for_a_job_never_registered_raises_rather_than_inventing_one():
    with pytest.raises(KeyError):
        TaskBoard().begun("nothing", at=AT)


def test_reports_from_many_threads_at_once_each_land():
    board = TaskBoard()
    tasks = [f"job-{number}" for number in range(8)]
    for task in tasks:
        registered(board, task)

    def report(task: str) -> None:
        for _ in range(200):
            board.begun(task, at=AT)
            board.ended(task, at=AT, outcome=Outcome.OK, detail=task, next_due_at=None)

    threads = [threading.Thread(target=report, args=(task,)) for task in tasks]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert [(reading.task, reading.last_detail) for reading in board.readings()] == [(task, task) for task in tasks]


# -- Heresay's sender, which runs on the event loop rather than the periodic loop ----------------

SEARCH = {
    "reader": "arrt-artic",
    "audience": "product",
    "provider": "artic",
    "query": "Seurat",
    "scope": {"limit": "10"},
    "retrieved_at": "2026-11-29T11:59:58Z",
    "duration_ms": 412,
    "result_count": 0,
    "error": None,
    "degradation": None,
    "results": [],
}


@pytest.fixture
def outbox(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: AT, release="0.11.0")
    yield box
    box.close()


def run_until_it_sleeps(sender: Sender, board) -> None:
    """Run the sender until its first wait, which ends the run."""

    async def sleep(_seconds):
        raise asyncio.CancelledError

    sender._sleep = sleep
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(sender.run(board=board))


def test_the_sender_reports_what_it_told_and_when_it_looks_again(outbox):
    outbox.put(Kind.SEARCH, source="artic", payload=SEARCH, key="one")
    outbox.put(Kind.SEARCH, source="artic", payload={**SEARCH, "query": "Klimt"}, key="two")
    board = TaskBoard()

    run_until_it_sleeps(Sender(outbox, client=Heresay().client, now=lambda: AT, idle_seconds=30.0), board)

    (reading,) = board.readings()
    assert (reading.task, reading.title, reading.interval_seconds) == ("heresay", "Heresay sender", 30.0)
    assert (
        reading.schedule
        == "Every 30 seconds while nothing waits; after a send that could not go, a wait from 5 seconds doubling to 15 minutes, "
        "or as long as Heresay asks, up to a day"
    )
    assert (reading.last_outcome, reading.last_detail) == (Outcome.OK, "Told Heresay 2 items; nothing more waits")
    assert reading.next_due_at == AT + timedelta(seconds=30)


def test_a_sender_that_cannot_reach_heresay_reports_a_failed_pass_and_its_wait(outbox):
    outbox.put(Kind.SEARCH, source="artic", payload=SEARCH, key="one")
    heresay = Heresay()
    heresay.failing["/contract"] = ["unreachable"]
    board = TaskBoard()

    run_until_it_sleeps(Sender(outbox, client=heresay.client, now=lambda: AT), board)

    (reading,) = board.readings()
    assert reading.last_outcome is Outcome.FAILED
    assert reading.last_detail.startswith("Waiting: ")
    assert reading.next_due_at == AT + timedelta(seconds=5)


def test_a_stopped_sender_reports_why_and_nothing_due(outbox):
    outbox.put(Kind.SEARCH, source="artic", payload=SEARCH, key="one")
    heresay = Heresay()
    heresay.failing["/contract"] = ["unauthenticated"]
    board = TaskBoard()

    asyncio.run(Sender(outbox, client=heresay.client, now=lambda: AT).run(board=board))

    (reading,) = board.readings()
    assert reading.last_outcome is Outcome.FAILED
    assert reading.last_detail.startswith("Stopped: ")
    assert reading.next_due_at is None


def test_a_board_that_raises_never_stops_the_sender(outbox):
    outbox.put(Kind.SEARCH, source="artic", payload=SEARCH, key="one")
    heresay = Heresay()

    class Broken:
        def register(self, *args, **kwargs):
            raise RuntimeError("the board is broken")

        begun = ended = register

    run_until_it_sleeps(Sender(outbox, client=heresay.client, now=lambda: AT), Broken())

    assert [each.key for each in heresay.told] == ["one"]
