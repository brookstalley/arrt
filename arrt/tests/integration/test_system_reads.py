"""About, Logs and Tasks on a running server: `GET /api/system/*` and `art_display`'s actions of those names.

Through the real application, served by uvicorn. Each route and its MCP twin
read one service call (`services.system`), so the two answers are compared
value for value; a value read at its own instant (About's uptime) is compared
by its kind, and said so where it is.
"""

import importlib.metadata
import logging
import time

import httpx
import pytest
from serving import serve

from arrt.app import create_app
from arrt.library.sources.plugin import API_VERSION
from arrt.logs import RING
from arrt.mcp.server import dispatch
from arrt.persistence.backup import BACKUP_RECEIPT_FILENAME, CatalogueBackup
from arrt.programming.manifest.v2 import SCHEMA_MAJOR, SCHEMA_MINOR


def read(url: str, path: str, **params) -> dict:
    answer = httpx.get(f"{url}/api/system/{path}", params=params, timeout=10)
    answer.raise_for_status()
    return answer.json()


def the_tool(answer: dict) -> dict:
    assert answer.pop("success") is True, answer
    return answer


def test_about_says_what_the_server_is_and_the_tool_says_the_same(services, settings):
    with serve(create_app(services)) as url:
        page = read(url, "about")
    tool = the_tool(dispatch(services, "art_display", {"action": "about"}))

    # The uptime is read at each call's own instant, on a clock that ticks.
    assert page.pop("uptime_seconds") >= 0
    assert tool.pop("uptime_seconds") >= 0
    assert tool == page
    assert page == {
        "version": importlib.metadata.version("arrt"),
        # The suite's services are built with no build commit, as an image built without the argument is.
        "commit": None,
        "started_at": page["started_at"],
        "python_version": page["python_version"],
        "manifest_schema": f"{SCHEMA_MAJOR}.{SCHEMA_MINOR}",
        "plugin_interface": f"{API_VERSION[0]}.{API_VERSION[1]}",
        "art_root": str(settings.art_root),
    }


@pytest.fixture
def logged():
    """A logger writing to the process's ring, as `logs.configure` attaches it to the root in a deployment."""
    named = logging.getLogger("arrt.tests.system_reads")
    named.setLevel(logging.INFO)
    named.addHandler(RING)
    yield named
    named.removeHandler(RING)
    named.setLevel(logging.NOTSET)


def test_a_line_carrying_a_key_reaches_the_logs_route_scrubbed(services, logged):
    logged.warning(
        "GET https://museum.example/api/works?apikey=sk-live-route-123 refused",
        extra={"event": "probe.refused", "url": "https://museum.example/api?token=tok-route-456"},
    )
    with serve(create_app(services)) as url:
        page = read(url, "logs", level="WARNING", limit=2000)
    tool = the_tool(dispatch(services, "art_display", {"action": "logs", "level": "WARNING", "limit": 2000}))

    assert tool == page
    (line,) = [line for line in page["lines"] if line["event"] == "probe.refused"]
    assert line["message"] == "GET https://museum.example/api/works?… refused"
    assert line["fields"]["url"] == "https://museum.example/api?…"
    assert line["logger"] == "arrt.tests.system_reads"
    assert line["level"] == "WARNING"
    assert "sk-live-route-123" not in str(page)
    assert "tok-route-456" not in str(page)
    assert (page["level"], page["limit"], page["capacity"]) == ("WARNING", 2000, 2000)


def test_a_level_the_logs_do_not_know_is_refused_by_name(services):
    with serve(create_app(services)) as url:
        answer = httpx.get(f"{url}/api/system/logs", params={"level": "LOUD"}, timeout=10)

    assert answer.status_code == 400
    assert "level must be one of DEBUG, INFO, WARNING, ERROR, CRITICAL" in answer.text


def test_a_backup_that_failed_shows_its_outcome_on_tasks_and_the_tool_says_the_same(services, settings, tmp_path):
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("a file where the backups would go")
    backup = CatalogueBackup(
        catalogue_path=settings.catalogue_path,
        directory=blocked,
        receipt_path=settings.art_root / BACKUP_RECEIPT_FILENAME,
        keep=2,
    )
    with serve(create_app(services, backup=backup, backup_interval_seconds=3600)) as url:
        deadline = time.monotonic() + 10
        tasks = read(url, "tasks")["tasks"]
        while not (tasks and tasks[0]["last_outcome"]) and time.monotonic() < deadline:
            time.sleep(0.05)
            tasks = read(url, "tasks")["tasks"]
        page = read(url, "tasks")
        tool = the_tool(dispatch(services, "art_display", {"action": "tasks"}))

    assert tool == page
    (task,) = page["tasks"]
    assert (task["task"], task["title"], task["last_outcome"]) == ("backup", "Catalogue backup", "failed")
    assert str(blocked) in task["last_detail"]
    assert task["schedule"] == "Every hour, and at start unless a recent backup stands"
    assert task["next_due_at"] is not None
    assert task["running_since"] is None


def test_a_server_running_no_job_lists_no_task(services):
    with serve(create_app(services)) as url:
        assert read(url, "tasks") == {"tasks": []}


def test_the_tool_refuses_a_level_it_does_not_know_before_reading_anything(services):
    answer = dispatch(services, "art_display", {"action": "logs", "level": "LOUD"})

    assert answer["success"] is False
    assert "LOUD" in str(answer)
