"""What a surface is handed, and what one call to it reaches.

The container exists so that a surface binds to the service layer rather than to
one service in it. Two things are worth pinning: that it actually carries every
concern, and that the single repair call an entry point makes reaches each
service that has one. The second is the wiring, and wiring is where a fully
tested behaviour still ends up doing nothing.
"""

import asyncio
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fakes import FakeRegistry

from arrt.app import MCP_PATH, MCP_SESSION_IDLE_TIMEOUT_SECONDS, create_app
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.discovery import DiscoveryService
from arrt.library.services.finds import FINDS_TASK, FINDS_THREAD_NAME
from arrt.library.services.pictures import PictureStore
from arrt.library.services.topic_sweep import TOPIC_SWEEP_THREAD_NAME
from arrt.library.services.topics import TopicWarming
from arrt.persistence.backup import BACKUP_RECEIPT_FILENAME, CatalogueBackup
from arrt.persistence.discovery_records import InitiatedBy, RunStatus
from arrt.persistence.records import Theme
from arrt.programming.display import DisplayService

_A_MOMENT = datetime(2026, 7, 20, 9, 30, tzinfo=UTC)


class _TopicSweepSpy:
    """A topic sweep with a registry, counting passes; waits briefly between them rather than a day."""

    configured = True
    #: What the real sweep sleeps between passes; the loop reads it for System › Tasks.
    interval_seconds = 86400.0

    def __init__(self) -> None:
        self.passes = 0
        self.swept = threading.Event()
        self._wake = threading.Event()

    def run(self) -> None:
        self.passes += 1
        self.swept.set()

    def nudge(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._wake.set()

    def warm(self) -> TopicWarming:
        return TopicWarming()

    def wait_for_work(self) -> None:
        self._wake.wait(0.05)
        self._wake.clear()


def _topic_sweep_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == TOPIC_SWEEP_THREAD_NAME and thread.is_alive()]


def test_the_container_carries_every_concern_a_surface_may_need(services):
    """A surface takes this, so a concern missing from it is a concern no surface can reach."""
    assert isinstance(services.catalogue, CatalogueService)
    assert isinstance(services.discovery, DiscoveryService)
    assert isinstance(services.display, DisplayService)
    assert isinstance(services.pictures, PictureStore)


def test_reconcile_promotes_nothing_onto_a_wall(services, store, wall_id):
    """The display repair was dropped on 2026-08-12 rather than made per-wall.

    It promoted the oldest theme when none was active, which with more than one
    wall hangs the same theme in every room unbidden and on a schedule nobody
    asked for. This test is what the previous one became: it was
    `test_one_reconcile_call_reaches_the_display_repair`, and it asserted the
    promotion this asserts the absence of. Seeded through the store so the themes
    exist without anything having chosen to hang one.
    """
    store.add_theme(Theme(id="t1", name="Late night", created_at=_A_MOMENT))
    store.add_theme(Theme(id="t2", name="Daylight", created_at=_A_MOMENT))

    services.reconcile()

    assert services.display.hanging_on(wall_id) is None


def test_one_reconcile_call_reaches_the_discovery_repair(discovery, services):
    """The second repair, asserted through the same single call an entry point makes.

    Its own tests enter through `DiscoveryService.reconcile`, and every one of
    them passes with the container's call to it deleted — which is the shape of
    defect this file exists for: the behaviour is fine and nothing invokes it.
    """
    run = discovery.start_discovery_run(intent_text="Surrealist paintings", initiated_by=InitiatedBy.MCP_CLIENT)

    services.reconcile()

    assert discovery.get_run(run.id).status is RunStatus.INTERRUPTED


def test_the_mcp_surface_reaps_sessions_it_stops_hearing_from(services):
    """Sessions with no expiry are a growing collection with no lifecycle.

    Each holds an instance and a live task for the life of the process, on an
    always-on server whose unit sets `MemoryMax` — so the failure mode is an
    OOM-killed unit, not a slow leak. Asserted through `create_app` because the
    value only does anything if the application actually passes it.
    """
    app = create_app(services)

    managers = [
        route.app.__closure__[0].cell_contents
        for route in app.routes
        if getattr(route, "path", None) == MCP_PATH and getattr(route, "app", None) is not None
    ]
    assert managers, "the MCP mount was not found, so this assertion would pass vacuously"
    assert managers[0].session_idle_timeout == MCP_SESSION_IDLE_TIMEOUT_SECONDS


async def test_the_application_sweeps_topics_while_it_is_serving(services):
    """The topic sweep runs only because the lifespan starts it.

    Every test of the sweep itself calls `run` directly, so with the lifespan's
    call deleted Library › Topics and the Artworks rail stay empty forever while
    the suite stays green.
    """
    spy = _TopicSweepSpy()
    app = create_app(replace(services, topic_sweep=spy), sweep_topics=True)

    async with app.router.lifespan_context(app):
        assert spy.swept.wait(timeout=5), "the application served without ever sweeping topics"

    assert spy.passes >= 1


class TestTodaysFinds:
    @pytest.fixture
    def registry(self):
        return FakeRegistry()

    async def test_the_application_gathers_them_while_it_is_serving_and_stops_after(self, services):
        """The job runs only because the lifespan starts it; System › Tasks is where it is seen to have run."""
        app = create_app(services, gather_finds=True)

        async with app.router.lifespan_context(app):
            deadline = time.monotonic() + 30
            while not (ended := [task for task in services.tasks.readings() if task.last_ended_at]):
                assert time.monotonic() < deadline, "the application served without ever gathering finds"
                await asyncio.sleep(0.01)
            assert [task.task for task in ended] == [FINDS_TASK]
            assert any(thread.name == FINDS_THREAD_NAME for thread in threading.enumerate())

        assert not any(thread.name == FINDS_THREAD_NAME for thread in threading.enumerate())


async def test_the_application_stops_sweeping_topics_when_it_stops_serving(services):
    """A topic sweep that outlives the lifespan writes facet rows into a catalogue the application is finished with."""
    spy = _TopicSweepSpy()
    app = create_app(replace(services, topic_sweep=spy), sweep_topics=True)

    async with app.router.lifespan_context(app):
        assert spy.swept.wait(timeout=5)
        # Pinned from both sides: a renamed
        # thread would make the check after the block pass vacuously.
        assert _topic_sweep_threads(), "no thread by that name was running, so the assertion below would pass vacuously"

    assert not _topic_sweep_threads()


async def test_an_application_not_asked_to_never_sweeps_topics(services):
    """Off by default, so a test harness never acquires a thread writing facet rows behind it."""
    spy = _TopicSweepSpy()
    app = create_app(replace(services, topic_sweep=spy))

    async with app.router.lifespan_context(app):
        pass

    assert spy.passes == 0


def _backup_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == "catalogue-backup" and thread.is_alive()]


async def test_the_application_backs_up_while_it_is_serving_and_stops_when_it_stops(services, settings, tmp_path):
    """The backup runs only because the lifespan starts it, and must not outlive the application.

    Every test of the writer calls `run` directly and passes with the lifespan's
    call deleted, which is the silent failure the receipt exists to expose: a NAS
    with `BACKUP_DIR` set that never backs up.
    """
    receipt = settings.art_root / BACKUP_RECEIPT_FILENAME
    job = CatalogueBackup(catalogue_path=settings.catalogue_path, directory=tmp_path / "backups", receipt_path=receipt, keep=3)
    app = create_app(services, backup=job, backup_interval_seconds=3600)

    async with app.router.lifespan_context(app):
        for _ in range(100):
            if receipt.exists():
                break
            await asyncio.sleep(0.05)
        assert receipt.exists(), "the application served without ever backing up"
        assert list((tmp_path / "backups").glob("catalogue-*.sqlite"))
        assert _backup_threads(), "no backup thread by that name was running, so the check below would pass vacuously"

    assert not _backup_threads()
