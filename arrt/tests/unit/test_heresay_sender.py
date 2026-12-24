"""The sender drains Heresay's queue in order, under each item's key, against a mock Heresay that keeps keys as the real one does.

Every payload is spelled out as the queue holds it and as Heresay must receive
it, never built with the client's own `wire()`, so a change in the client's
shape shows here rather than passing through both sides of a comparison.
"""

import asyncio
import json
import logging
import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from heresay_client import CONTRACT_VERSION, HeresayClient
from heresay_museum import INSTANT, RECORD_URL
from heresay_service import KEY, URL, Heresay

from arrt.library.heresay.sender import Drained, Sender, SenderStatus, Sending
from arrt.persistence.heresay_outbox import Busy, Kind, Outbox, Put, Unusable

RELEASE = "0.11.0"
QUEUED_AT = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)

SEARCH = {
    "reader": "arrt-artic",
    "audience": "product",
    "provider": "artic",
    "query": "Seurat",
    "scope": {"fields": "id,title", "limit": "10"},
    "retrieved_at": "2026-11-29T11:59:58Z",
    "duration_ms": 412,
    "result_count": 1,
    "error": None,
    "degradation": None,
    "results": [{"rank": 0, "url": RECORD_URL, "title": "A Sunday on La Grande Jatte — 1884", "snippet": None, "score": 40.0}],
}

FETCH = {
    "reader": "arrt-artic",
    "witness_audience": "world",
    "url_requested": RECORD_URL,
    "url_final": RECORD_URL,
    "retrieved_at": "2026-11-29T11:59:59.250000Z",
    "outcome": "read",
    "reason": None,
    "chars_read": None,
    "chars_total": None,
    "search": None,
    "published_at": None,
    "etag": '"v1"',
    "last_modified": "2026-11-01T08:00:00Z",
    "document": {"text": '{"data": {"id": 27992}}', "sha256": None, "mime_type": "application/json"},
}

GONE = {
    "reader": "arrt-met",
    "witness_audience": "world",
    "url_requested": "https://collectionapi.metmuseum.org/public/collection/v1/objects/1",
    "url_final": "https://collectionapi.metmuseum.org/public/collection/v1/objects/1",
    "retrieved_at": "2026-11-29T12:00:01Z",
    "outcome": "failed",
    "reason": "HTTP 410 Gone",
    "chars_read": None,
    "chars_total": None,
    "search": None,
    "published_at": None,
    "etag": None,
    "last_modified": None,
    "document": None,
}


@pytest.fixture
def outbox(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: QUEUED_AT, release=RELEASE)
    yield box
    box.close()


@pytest.fixture
def heresay():
    return Heresay()


def queue_search_then_fetch(outbox: Outbox) -> tuple[str, str]:
    outbox.put(Kind.SEARCH, source="artic", payload=SEARCH, key="item-search")
    outbox.put(Kind.FETCH, source="artic", payload=FETCH, search_key="item-search", key="item-fetch")
    return "item-search", "item-fetch"


def sender(outbox: Outbox, heresay: Heresay, **kwargs) -> Sender:
    return Sender(outbox, client=heresay.client, now=lambda: INSTANT, **kwargs)


def drain(target: Sender) -> Drained:
    return asyncio.run(target.drain())


def states(outbox: Outbox) -> dict[str, tuple[str, str | None]]:
    rows = outbox._open().execute("SELECT key, state, refused_code FROM items ORDER BY seq").fetchall()
    return {key: (state, code) for key, state, code in rows}


# -- off -------------------------------------------------------------------------


def test_with_sending_off_the_server_makes_no_sender_and_nothing_is_sent(tmp_path, monkeypatch, heresay):
    """`main` builds a sender only when HERESAY_SEND is on; off, nothing reaches Heresay and the queue keeps its items."""
    from arrt import __main__ as entry
    from arrt.config import Settings

    key_file = tmp_path / "heresay.key"
    key_file.write_text(KEY)
    monkeypatch.setenv("ART_ROOT", str(tmp_path))
    monkeypatch.setenv("HERESAY_URL", "https://heresay.test")
    monkeypatch.setenv("HERESAY_KEY_FILE", str(key_file))
    monkeypatch.setenv("HERESAY_ENVIRONMENT", "production")
    monkeypatch.setenv("HERESAY_SEND", "off")
    settings = Settings.from_env()
    box = Outbox.under(tmp_path)
    box.put(Kind.SEARCH, source="artic", payload=SEARCH)

    assert entry._heresay_sender(settings, box) is None
    assert heresay.asked == []
    assert [item.payload for item in box.next_waiting(5)] == [SEARCH]

    monkeypatch.setenv("HERESAY_SEND", "on")
    assert isinstance(entry._heresay_sender(Settings.from_env(), box), Sender)
    box.close()


# -- on: in order, under each key, the search before its fetch ----------------------


def test_items_go_in_order_under_their_keys_with_the_reader_id_and_the_search_event_filled_in(outbox, heresay):
    queue_search_then_fetch(outbox)
    outbox.put(Kind.FETCH, source="met", payload=GONE, key="item-gone")

    assert drain(sender(outbox, heresay)) is Drained.EMPTY

    artic_reader = heresay.readers[("consumer", "arrt-artic", RELEASE)]
    met_reader = heresay.readers[("consumer", "arrt-met", RELEASE)]
    search, fetch, gone = heresay.told
    assert (search.path, search.key, search.body) == ("/tell/search", "item-search", {**SEARCH, "reader": artic_reader})
    event = outbox.answer_of("item-search")["event"]
    assert event.startswith("st_")
    linked = {**FETCH, "reader": artic_reader, "search": event}
    assert (fetch.path, fetch.key, fetch.body) == ("/tell/fetch", "item-fetch", linked)
    assert (gone.path, gone.key, gone.body) == ("/tell/fetch", "item-gone", {**GONE, "reader": met_reader})
    assert states(outbox) == {"item-search": ("sent", None), "item-fetch": ("sent", None), "item-gone": ("sent", None)}
    assert outbox.next_waiting(5) == ()


def test_the_reader_is_registered_at_the_release_that_queued_the_item(tmp_path, heresay):
    older = Outbox(tmp_path / "outbox.sqlite", release="0.10.0")
    older.put(Kind.FETCH, source="artic", payload=FETCH, key="from-0.10")
    older.close()
    newer = Outbox(tmp_path / "outbox.sqlite", release="0.11.0")
    newer.put(Kind.FETCH, source="artic", payload=FETCH, key="from-0.11")

    drain(sender(newer, heresay))

    first, second = heresay.told
    assert first.body["reader"] == heresay.readers[("consumer", "arrt-artic", "0.10.0")]
    assert second.body["reader"] == heresay.readers[("consumer", "arrt-artic", "0.11.0")]
    assert first.body["reader"] != second.body["reader"]
    newer.close()


def test_a_fetch_whose_search_heresay_refused_goes_unlinked(outbox, heresay):
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/search"] = ["invalid_field"]

    assert drain(sender(outbox, heresay)) is Drained.EMPTY

    [fetch] = heresay.told
    assert fetch.key == "item-fetch"
    assert fetch.body["search"] is None
    assert states(outbox) == {"item-search": ("refused", "invalid_field"), "item-fetch": ("sent", None)}


def test_a_fetch_naming_a_search_that_was_never_queued_goes_unlinked(outbox, heresay):
    outbox.put(Kind.FETCH, source="artic", payload=FETCH, search_key="a-search-whose-put-failed", key="item-fetch")

    drain(sender(outbox, heresay))

    [fetch] = heresay.told
    assert fetch.body["search"] is None


# -- retryable, unreachable, refused -------------------------------------------------


@pytest.mark.parametrize(
    "failure", ["unreachable", "store_unavailable", "rate_limited", "internal", "idempotency_in_flight", "budget_exhausted"]
)
def test_an_item_heresay_cannot_take_now_stays_waiting_and_goes_on_a_later_pass(outbox, heresay, failure):
    """The first failure ends the pass: the client tries nothing again itself, so the three left are never met."""
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/search"] = [failure] * 4
    target = sender(outbox, heresay)

    assert drain(target) is Drained.WAITING
    assert heresay.told == []
    assert states(outbox)["item-search"] == ("waiting", None)
    assert outbox.next_waiting(1)[0].attempts == 1
    status = target.status()
    assert status.sending is Sending.WAITING
    assert failure in status.problem
    assert status.retry_at == INSTANT + timedelta(seconds=5)

    heresay.failing.clear()
    assert drain(target) is Drained.EMPTY
    assert [each.key for each in heresay.told] == ["item-search", "item-fetch"]
    assert target.status().sending is Sending.SENDING


def test_an_unreachable_heresay_at_the_handshake_is_tried_again(outbox, heresay):
    queue_search_then_fetch(outbox)
    heresay.failing["/contract"] = ["unreachable"]
    target = sender(outbox, heresay)

    assert drain(target) is Drained.WAITING
    assert drain(target) is Drained.EMPTY
    assert len(heresay.told) == 2


def test_each_wait_after_a_failed_pass_is_longer_up_to_a_cap(outbox, heresay):
    queue_search_then_fetch(outbox)
    heresay.failing["/contract"] = ["unreachable"] * 20
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 10:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(sender(outbox, heresay, sleep=sleep).run())

    assert waits == [5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 320.0, 640.0, 900.0, 900.0]


def test_the_wait_starts_again_from_the_first_once_an_item_goes(outbox, heresay):
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/search"] = ["unreachable", "unreachable"]
    heresay.failing["/tell/fetch"] = ["unreachable"]
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 4:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(sender(outbox, heresay, sleep=sleep, idle_seconds=30.0).run())

    # Two failed passes at the search, then it goes and the fetch fails: the
    # fetch's wait is the first again, not the third. Then the queue is empty.
    assert waits == [5.0, 10.0, 5.0, 30.0]


@pytest.mark.parametrize("route", ["/contract", "/readers", "/tell/search"])
@pytest.mark.parametrize(
    ("asked", "waited"),
    [
        ("2", 5.0),  # shorter than the sender's own first wait, which is kept
        ("120", 120.0),
        ("604800", 86_400.0),  # a week, taken as the day the client bounds it at
        ("inf", 86_400.0),
    ],
)
def test_a_wait_heresay_asks_for_is_the_senders_own_and_status_says_when_it_ends(outbox, heresay, route, asked, waited):
    """Waited out inside the client's call it would show nowhere: Status would say Arrt is sending for as long as it lasts."""
    queue_search_then_fetch(outbox)
    heresay.failing[route] = ["rate_limited"]
    heresay.retry_after = asked
    target = sender(outbox, heresay)

    assert drain(target) is Drained.WAITING

    assert heresay.slept == []
    path = ("GET" if route == "/contract" else "POST", route)
    assert heresay.asked.count(path) == 1
    status = target.status()
    assert status.sending is Sending.WAITING
    assert "rate_limited" in status.problem
    assert status.retry_at == INSTANT + timedelta(seconds=waited)
    assert set(states(outbox).values()) == {("waiting", None)}


def test_the_sender_sleeps_as_long_as_heresay_asked_once_and_then_as_long_as_it_would_have(outbox, heresay):
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/search"] = ["rate_limited"] * 20
    heresay.retry_after = "3600"
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        heresay.retry_after = None
        if len(waits) == 3:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(sender(outbox, heresay, sleep=sleep).run())

    assert waits == [3600.0, 10.0, 20.0]


def test_the_journal_says_how_long_the_wait_is_and_says_so_again_when_heresay_asks_for_more(outbox, heresay, caplog):
    """Status is held in memory, so after a restart the journal is what tells a day's wait from an outage."""
    queue_search_then_fetch(outbox)
    target = sender(outbox, heresay)
    waits = []
    for failure, asked in [
        ("unreachable", None),
        ("unreachable", None),
        ("rate_limited", "86400"),
        ("rate_limited", "86400"),
        ("rate_limited", "2"),
    ]:
        heresay.failing["/tell/search"] = [failure]
        heresay.retry_after = asked
        caplog.clear()
        assert drain(target) is Drained.WAITING
        said = [record for record in caplog.records if getattr(record, "event", None) == "heresay.unreachable"]
        waits.append([(record.wait_seconds, record.retry_at) for record in said])

    first, a_day = ((wait, (INSTANT + timedelta(seconds=wait)).isoformat()) for wait in (5.0, 86_400.0))
    assert waits == [[first], [], [a_day], [], []]


def test_a_wait_heresay_asked_for_is_kept_when_the_queue_is_locked_as_it_is_recorded(outbox, heresay, monkeypatch):
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/search"] = ["rate_limited"]
    heresay.retry_after = "3600"

    def locked(*args, **kwargs):
        raise Busy("database is locked")

    monkeypatch.setattr(outbox, "failed", locked)
    target = sender(outbox, heresay)

    assert drain(target) is Drained.WAITING

    status = target.status()
    assert "rate_limited" in status.problem
    assert status.retry_at == INSTANT + timedelta(seconds=3600)


def test_the_deployments_own_client_leaves_every_wait_to_the_sender(tmp_path, monkeypatch, heresay):
    """The client `main` builds, not the mock's: with the client's own retries it would wait inside the call."""
    from arrt import __main__ as entry
    from arrt.config import Settings

    key_file = tmp_path / "heresay.key"
    key_file.write_text(KEY)
    for name, value in {
        "ART_ROOT": str(tmp_path),
        "HERESAY_URL": URL,
        "HERESAY_KEY_FILE": str(key_file),
        "HERESAY_ENVIRONMENT": "production",
        "HERESAY_SEND": "on",
    }.items():
        monkeypatch.setenv(name, value)

    async def slept(seconds):
        heresay.slept.append(seconds)

    transport = httpx.MockTransport(heresay.handle)
    monkeypatch.setattr(
        entry,
        "HeresayClient",
        lambda *args, **kwargs: HeresayClient(*args, http=httpx.AsyncClient(transport=transport), sleep=slept, **kwargs),
    )
    box = Outbox.under(tmp_path)
    queue_search_then_fetch(box)
    heresay.failing["/tell/search"] = ["store_unavailable"]
    heresay.retry_after = "3600"
    target = entry._heresay_sender(Settings.from_env(), box)

    assert drain(target) is Drained.WAITING

    assert heresay.slept == []
    assert target.status().sending is Sending.WAITING
    box.close()


def test_a_refused_item_is_kept_with_its_code_and_never_tried_again(outbox, heresay):
    outbox.put(Kind.SEARCH, source="artic", payload=SEARCH, key="item-search")
    outbox.put(Kind.FETCH, source="met", payload=GONE, key="item-gone")
    heresay.failing["/tell/search"] = ["invalid_field"]
    target = sender(outbox, heresay)

    assert drain(target) is Drained.EMPTY
    assert drain(target) is Drained.EMPTY

    assert [each.key for each in heresay.told] == ["item-gone"]
    assert heresay.asked.count(("POST", "/tell/search")) == 1
    assert states(outbox)["item-search"] == ("refused", "invalid_field")
    assert outbox.summary().refused == 1


@pytest.mark.parametrize(("route", "code"), [("/tell/search", "unauthenticated"), ("/readers", "reader_not_allowed")])
def test_a_refusal_of_the_sender_stops_it_and_refuses_no_item(outbox, heresay, route, code):
    queue_search_then_fetch(outbox)
    heresay.failing[route] = [code]
    target = sender(outbox, heresay)

    assert drain(target) is Drained.STOPPED

    assert heresay.told == []
    assert set(states(outbox).values()) == {("waiting", None)}
    status = target.status()
    assert status.sending is Sending.STOPPED
    assert code in status.problem


def test_a_heresay_in_another_environment_is_refused_at_the_handshake_and_nothing_is_sent(outbox):
    staging = Heresay(environment="staging")
    queue_search_then_fetch(outbox)

    assert drain(Sender(outbox, client=staging.client, now=lambda: INSTANT)) is Drained.STOPPED

    assert staging.asked == [("GET", "/contract")]
    assert set(states(outbox).values()) == {("waiting", None)}


def test_a_heresay_rolled_back_below_the_clients_contract_stops_the_sender_and_nothing_is_sent(outbox):
    # The client refuses at start-up a service whose newest minor is older than its own: a service rolled back
    # to one serving only the minor before the client's stops the sender, with the queue left waiting for the
    # right client or service.
    major, minor = CONTRACT_VERSION.split(".")
    older = f"{major}.{int(minor) - 1}"
    rolled_back = Heresay(served=(older,))
    queue_search_then_fetch(outbox)
    target = Sender(outbox, client=rolled_back.client, now=lambda: INSTANT)

    assert drain(target) is Drained.STOPPED

    assert rolled_back.asked == [("GET", "/contract")]
    assert set(states(outbox).values()) == {("waiting", None)}
    status = target.status()
    assert status.sending is Sending.STOPPED
    assert "contract_unsupported" in status.problem
    # The refusal is for the old minor, not another handshake refusal sharing its code.
    assert f"serves {older}, older than this client's {CONTRACT_VERSION}" in status.problem


@pytest.mark.parametrize(
    ("stated", "status", "code", "stamped"),
    [
        ("1.9", 200, None, "1.11"),
        ("1.11", 200, None, "1.11"),
        ("1.12", 400, "contract_unsupported", None),
        ("2.0", 400, "contract_unsupported", None),
        (None, 400, "contract_missing", None),
    ],
)
def test_the_mock_judges_a_stated_contract_as_heresay_does_and_stamps_the_version_it_serves(stated, status, code, stamped):
    # Heresay answers an earlier minor under the version it serves, and its stamp names that version, not the one
    # stated (`ops/reading.py`); a newer minor, an unserved major or no header is refused (`Contracts.stated`).
    mock = Heresay(served=("1.11",))
    headers = {"Authorization": f"Bearer {KEY}"}
    if stated is not None:
        headers["Heresay-Contract"] = stated
    body = {"kind": "museum", "name": "artic", "version": "1"}

    answer = mock.handle(httpx.Request("POST", f"{URL}/readers", headers=headers, json=body))

    assert answer.status_code == status
    if code is not None:
        assert answer.json()["code"] == code
        assert mock.readers == {}
    else:
        assert answer.json()["stamp"]["contract"] == stamped


def test_a_stopped_sender_ends_its_run(outbox, heresay):
    queue_search_then_fetch(outbox)
    heresay.failing["/contract"] = ["unauthenticated"]

    async def sleep(seconds):
        raise AssertionError(f"a stopped sender waited {seconds} s to try again")

    asyncio.run(sender(outbox, heresay, sleep=sleep).run())

    assert heresay.asked == [("GET", "/contract")]


# -- restart mid-drain, and replay ----------------------------------------------------


def test_a_restart_after_heresay_kept_an_item_whose_answer_was_lost_sends_it_again_under_its_key_and_nothing_twice(
    outbox, heresay
):
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/fetch"] = ["lost"]

    assert drain(sender(outbox, heresay)) is Drained.WAITING
    assert [each.key for each in heresay.told] == ["item-search", "item-fetch"]
    assert states(outbox)["item-fetch"] == ("waiting", None)

    # A new process: a new sender, a new client, the readers registered again.
    assert drain(sender(outbox, heresay)) is Drained.EMPTY

    assert [each.key for each in heresay.told] == ["item-search", "item-fetch"]
    assert heresay.asked.count(("POST", "/tell/fetch")) == 2
    assert outbox.answer_of("item-fetch")["replayed"] is True
    assert states(outbox)["item-fetch"] == ("sent", None)


def test_replay_after_a_reset_sends_every_kept_item_again_in_order_under_its_key_with_the_new_event(outbox, heresay):
    queue_search_then_fetch(outbox)
    outbox.put(Kind.FETCH, source="met", payload=GONE, key="item-gone")
    drain(sender(outbox, heresay))
    first_event = outbox.answer_of("item-search")["event"]

    heresay.reset()
    assert outbox.replay() == 3
    assert drain(sender(outbox, heresay)) is Drained.EMPTY

    assert [each.key for each in heresay.told] == ["item-search", "item-fetch", "item-gone"]
    new_event = outbox.answer_of("item-search")["event"]
    assert new_event != first_event
    search, fetch, gone = heresay.told
    reader = heresay.readers[("consumer", "arrt-artic", RELEASE)]
    assert search.body == {**SEARCH, "reader": reader}
    assert fetch.body == {**FETCH, "reader": reader, "search": new_event}
    assert gone.body == {**GONE, "reader": heresay.readers[("consumer", "arrt-met", RELEASE)]}


def test_replay_against_a_heresay_that_kept_everything_stores_nothing_twice(outbox, heresay):
    queue_search_then_fetch(outbox)
    drain(sender(outbox, heresay))

    outbox.replay()
    assert drain(sender(outbox, heresay)) is Drained.EMPTY

    assert [each.key for each in heresay.told] == ["item-search", "item-fetch"]
    assert set(states(outbox).values()) == {("sent", None)}


def test_a_replayed_search_answered_without_its_event_keeps_the_one_its_fetches_went_with(outbox, heresay):
    """Heresay clears a replay's full answer after 30 days, and a fetch sent again must carry the same body."""
    queue_search_then_fetch(outbox)
    drain(sender(outbox, heresay))
    event = outbox.answer_of("item-search")["event"]
    for key, (path, body, answer) in list(heresay._keys.items()):
        if path == "/tell/search":
            heresay._keys[key] = (path, body, {"stamp": answer["stamp"]})

    outbox.replay()
    assert drain(sender(outbox, heresay)) is Drained.EMPTY

    assert outbox.answer_of("item-search")["event"] == event
    assert states(outbox) == {"item-search": ("sent", None), "item-fetch": ("sent", None)}


# -- what it refuses to send changed, and the key ------------------------------------


def test_a_payload_the_client_would_send_changed_stops_the_sender_and_sends_nothing(outbox, heresay):
    outbox.put(Kind.SEARCH, source="artic", payload={**SEARCH, "result_count": 7}, key="item-miscounted")

    assert drain(sender(outbox, heresay)) is Drained.STOPPED

    assert heresay.told == []
    assert states(outbox)["item-miscounted"] == ("waiting", None)


def test_the_key_never_reaches_a_log_line(outbox, heresay, caplog):
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/search"] = ["store_unavailable"]
    caplog.set_level(logging.DEBUG)

    assert drain(sender(outbox, heresay)) is Drained.WAITING
    assert drain(sender(outbox, heresay)) is Drained.EMPTY, "what a send that succeeds logs is read too"
    heresay.failing["/contract"] = ["unauthenticated"]
    drain(sender(outbox, heresay))

    assert caplog.records
    for record in caplog.records:
        assert KEY not in record.getMessage()
        assert KEY not in repr(record.__dict__)


def test_a_replay_under_the_running_sender_registers_the_readers_again_after_a_reset(outbox, heresay):
    """`heresay replay` runs beside the server, whose sender still holds the ids the reset store no longer knows."""
    queue_search_then_fetch(outbox)
    running = sender(outbox, heresay)
    drain(running)

    heresay.reset()
    outbox.replay()

    assert drain(running) is Drained.EMPTY
    assert [each.key for each in heresay.told] == ["item-search", "item-fetch"]
    assert heresay.told[0].body["reader"] == heresay.readers[("consumer", "arrt-artic", RELEASE)]


def test_a_tell_refused_for_its_reader_twice_stops_the_sender_and_refuses_no_item(outbox, heresay):
    queue_search_then_fetch(outbox)
    heresay.failing["/tell/search"] = ["reader_not_allowed", "reader_not_allowed"]
    target = sender(outbox, heresay)

    assert drain(target) is Drained.STOPPED
    assert "reader_not_allowed" in target.status().problem
    assert set(states(outbox).values()) == {("waiting", None)}
    assert heresay.asked.count(("POST", "/readers")) == 2


def test_a_queue_that_cannot_be_written_stops_the_sender_by_name(outbox, heresay, monkeypatch):
    queue_search_then_fetch(outbox)

    def unwritable(*args, **kwargs):
        raise Unusable("the disk is full")

    monkeypatch.setattr(outbox, "sent", unwritable)
    target = sender(outbox, heresay)

    assert drain(target) is Drained.STOPPED
    assert target.status().problem == "Heresay's queue cannot be used, so nothing more is sent: the disk is full"


def test_a_queue_that_cannot_be_read_stops_the_sender_by_name(tmp_path, heresay):
    path = tmp_path / "outbox.sqlite"
    path.write_bytes(b"not a database, only bytes " * 200)
    target = Sender(Outbox(path), client=heresay.client, now=lambda: INSTANT)

    assert drain(target) is Drained.STOPPED
    assert target.status().problem.startswith("Heresay's queue cannot be used, so nothing more is sent: ")


def test_a_fetch_ahead_of_its_waiting_search_stops_the_sender_and_sends_neither(outbox, heresay):
    outbox.put(Kind.FETCH, source="artic", payload=FETCH, search_key="item-search", key="item-fetch")
    outbox.put(Kind.SEARCH, source="artic", payload=SEARCH, key="item-search")
    target = sender(outbox, heresay)

    assert drain(target) is Drained.STOPPED
    assert target.status().problem == "fetch item-fetch is ahead of its search item-search, which is still waiting"
    assert heresay.told == []


def test_a_sender_that_raises_stops_and_says_so_rather_than_dying_in_silence(outbox, heresay, monkeypatch, caplog):
    queue_search_then_fetch(outbox)
    target = sender(outbox, heresay)

    async def broken():
        raise RuntimeError("a bug in the sender")

    monkeypatch.setattr(target, "drain", broken)
    asyncio.run(target.run())

    assert target.status() == SenderStatus(Sending.STOPPED, "the sender raised RuntimeError; see the log")
    assert [record.event for record in caplog.records if hasattr(record, "event")] == ["heresay.sender_raised"]


def test_a_search_result_without_a_title_stops_the_sender_by_name(outbox, heresay):
    untitled = {**SEARCH, "results": [{**SEARCH["results"][0], "title": None}]}
    outbox.put(Kind.SEARCH, source="artic", payload=untitled, key="item-untitled")
    target = sender(outbox, heresay)

    assert drain(target) is Drained.STOPPED
    assert target.status().problem.startswith("item item-untitled cannot be read as a search (ValueError")


# -- codes it does not know, a queue held for now, and what Status reads mid-drain --------


@pytest.mark.parametrize("code", ["audience_not_allowed", "product_suspended"])
def test_a_refusal_that_is_not_the_callers_stops_the_sender_rather_than_refusing_the_queue(outbox, heresay, code):
    """Only a caller-class code is about the item; any other would meet every item alike, so none is marked refused."""
    queue_search_then_fetch(outbox)
    outbox.put(Kind.FETCH, source="met", payload=GONE, key="item-gone")
    heresay.failing["/tell/search"] = [code]
    target = sender(outbox, heresay)

    assert drain(target) is Drained.STOPPED

    assert set(states(outbox).values()) == {("waiting", None)}
    assert outbox.summary().refused == 0
    assert heresay.asked.count(("POST", "/tell/search")) == 1
    assert ("POST", "/tell/fetch") not in heresay.asked
    status = target.status()
    assert status.sending is Sending.STOPPED
    assert f"{code}, class refusal" in status.problem


def test_a_queue_another_process_holds_locked_waits_and_tries_again(outbox, heresay, monkeypatch):
    queue_search_then_fetch(outbox)
    real_sent = outbox.sent
    held = [True]

    def locked_once(*args, **kwargs):
        if held.pop() if held else False:
            raise Busy("database is locked")
        return real_sent(*args, **kwargs)

    monkeypatch.setattr(outbox, "sent", locked_once)
    target = sender(outbox, heresay)

    assert drain(target) is Drained.WAITING
    status = target.status()
    assert status.sending is Sending.WAITING
    assert status.problem == "Heresay's queue is locked by another process for now: database is locked"
    assert states(outbox)["item-search"] == ("waiting", None)

    # Heresay kept the search before the lock; sent again under its key, it is a replay and stored once.
    assert drain(target) is Drained.EMPTY
    assert [each.key for each in heresay.told] == ["item-search", "item-fetch"]
    assert set(states(outbox).values()) == {("sent", None)}


class Watched(Heresay):
    """A Heresay that reads the sender's status as each tell arrives."""

    def __init__(self) -> None:
        super().__init__()
        self.target: Sender | None = None
        self.seen: list[tuple[str, Sending]] = []

    def handle(self, request):
        if request.url.path.startswith("/tell/") and self.target is not None:
            self.seen.append((request.url.path, self.target.status().sending))
        return super().handle(request)


def test_status_says_sending_once_the_handshake_passes_not_only_once_the_queue_is_empty(outbox):
    watched = Watched()
    queue_search_then_fetch(outbox)
    target = watched.target = sender(outbox, watched)

    assert drain(target) is Drained.EMPTY

    assert watched.seen == [("/tell/search", Sending.SENDING), ("/tell/fetch", Sending.SENDING)]


def test_status_leaves_waiting_when_an_item_goes_and_a_second_outage_is_logged_again(outbox, caplog):
    watched = Watched()
    queue_search_then_fetch(outbox)
    outbox.put(Kind.FETCH, source="met", payload=GONE, key="item-gone")
    target = watched.target = sender(outbox, watched)
    caplog.set_level(logging.WARNING)

    watched.failing["/tell/search"] = ["unreachable"]
    assert drain(target) is Drained.WAITING
    # The next pass: the search goes, then the fetch meets a new outage.
    watched.failing["/tell/fetch"] = ["unreachable"]
    assert drain(target) is Drained.WAITING

    assert watched.seen == [
        ("/tell/search", Sending.SENDING),
        ("/tell/search", Sending.WAITING),
        ("/tell/fetch", Sending.SENDING),
    ]
    assert [record.event for record in caplog.records if getattr(record, "event", None) == "heresay.unreachable"] == [
        "heresay.unreachable",
        "heresay.unreachable",
    ]


def test_each_pass_counts_what_waits_from_the_file_so_a_replay_elsewhere_cannot_carry_the_queue_past_its_cap(tmp_path, heresay):
    """`heresay replay` runs in another process: the server's own count does not see the items it marks waiting."""
    path = tmp_path / "heresay" / "outbox.sqlite"
    size = len(json.dumps(SEARCH, ensure_ascii=False, separators=(",", ":")).encode())
    server = Outbox(path, now=lambda: QUEUED_AT, release=RELEASE, waiting_cap_bytes=size + size // 2)
    server.put(Kind.SEARCH, source="artic", payload=SEARCH, key="item-first")
    target = sender(server, heresay)
    assert drain(target) is Drained.EMPTY

    elsewhere = Outbox(path, now=lambda: QUEUED_AT, release=RELEASE)
    assert elsewhere.replay() == 1
    elsewhere.close()
    heresay.failing["/tell/search"] = ["unreachable"]
    assert drain(target) is Drained.WAITING

    assert server.put(Kind.SEARCH, source="artic", payload=SEARCH, key="item-second") is Put.FULL
    server.close()


class EndsRaising(Sender):
    """A sender whose task has already ended with an error by the time the server stops, as a failing close would."""

    async def run(self, *, board=None) -> None:
        raise RuntimeError("the client raised while it closed")


async def test_the_server_stops_its_jobs_even_when_the_senders_task_ended_raising(services, outbox, heresay, caplog):
    from arrt.app import create_app
    from arrt.library.services.scheduler import SCHEDULER_THREAD_NAME

    def scheduler_threads():
        return [thread for thread in threading.enumerate() if thread.name == SCHEDULER_THREAD_NAME]

    app = create_app(services, schedule=True, heresay_sender=EndsRaising(outbox, client=heresay.client))
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0)
        assert scheduler_threads()

    for thread in scheduler_threads():
        thread.join(timeout=5)
    assert not scheduler_threads()
    assert [record.event for record in caplog.records if getattr(record, "event", None) == "heresay.sender_raised"] == [
        "heresay.sender_raised"
    ]
