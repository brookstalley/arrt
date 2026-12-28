"""The Heresay line on a running server: what waits with sending off, and the queue emptying against a mock Heresay with it on.

Through the real application, served by uvicorn, and `GET /api/health`, the
route Status reads: the chunk's acceptance (with sending off, a running server
shows the waiting count; with sending on against the mock, the queue empties
and the line says when it last sent).
"""

import time
from datetime import UTC, datetime

import httpx
import pytest
from heresay_service import Heresay
from serving import serve

from arrt.app import create_app
from arrt.library.heresay.sender import Sender
from arrt.mcp import bindings
from arrt.persistence.heresay_outbox import Kind, Outbox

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
def heresay_outbox(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: datetime(2026, 11, 29, 12, 0, tzinfo=UTC), release="0.11.0")
    box.put(Kind.SEARCH, source="artic", payload=SEARCH, key="one")
    box.put(Kind.SEARCH, source="artic", payload={**SEARCH, "query": "Klimt"}, key="two")
    yield box
    box.close()


@pytest.fixture
def mock_heresay():
    return Heresay()


@pytest.fixture
def sender(heresay_outbox, mock_heresay):
    return Sender(heresay_outbox, client=mock_heresay.client, idle_seconds=0.05)


def heresay_line(url: str) -> dict:
    answer = httpx.get(f"{url}/api/health", timeout=10)
    answer.raise_for_status()
    return answer.json()["heresay"]


def test_with_sending_off_a_running_server_shows_what_waits(services, mock_heresay):
    with serve(create_app(services)) as url:
        line = heresay_line(url)
    # `art_display(action='status')`, the panel's twin, carries the same line. Its
    # ages and sentence are read at its own instant, so they are compared by name only.
    timed = {"oldest_age_seconds", "last_sent_age_seconds", "description"}
    tool = bindings._wall_status(services, {})["heresay"]
    assert set(tool) == set(line)
    assert {k: v for k, v in tool.items() if k not in timed} == {k: v for k, v in line.items() if k not in timed}

    assert (line["sending"], line["waiting"], line["sent"], line["last_sent_at"]) == ("off", 2, 0, None)
    assert line["description"].startswith("2 items (")
    assert "Sending is off, so nothing leaves the machine." in line["description"]
    assert mock_heresay.asked == []


class TestSendingOn:
    @pytest.fixture
    def heresay_sending(self, sender):
        return sender.status

    def test_against_a_mock_the_queue_empties_and_the_line_says_when_it_last_sent(self, services, sender, mock_heresay):
        with serve(create_app(services, heresay_sender=sender)) as url:
            deadline = time.monotonic() + 10
            line = heresay_line(url)
            while line["waiting"] and time.monotonic() < deadline:
                time.sleep(0.05)
                line = heresay_line(url)

        assert (line["sending"], line["waiting"], line["sent"]) == ("sending", 0, 2)
        assert line["last_sent_at"] is not None
        assert "It was last told" in line["description"]
        assert [each.key for each in mock_heresay.told] == ["one", "two"]


class TestSenderStopped:
    """A Heresay in another environment refuses the handshake: the sender stops, and the masthead counts it.

    The owner's ruling of 2026-11-29."""

    @pytest.fixture
    def mock_heresay(self):
        return Heresay(environment="staging")

    @pytest.fixture
    def heresay_sending(self, sender):
        return sender.status

    def test_a_stopped_sender_is_among_the_troubles_and_its_panel_says_why(self, services, sender, mock_heresay):
        with serve(create_app(services, heresay_sender=sender)) as url:
            deadline = time.monotonic() + 10
            health = httpx.get(f"{url}/api/health", timeout=10).json()
            while health["heresay"]["sending"] != "stopped" and time.monotonic() < deadline:
                time.sleep(0.05)
                health = httpx.get(f"{url}/api/health", timeout=10).json()

        assert [trouble for trouble in health["troubles"] if trouble["about"] == "heresay"] == [
            {"about": "heresay", "subject": None, "state": None, "words": "Sending to Heresay has stopped"}
        ]
        assert "staging" in health["heresay"]["problem"]
        assert health["heresay"]["waiting"] == 2
        assert mock_heresay.told == []
