"""The Heresay line's reading: the queue's counts and ages, and the sender's state, in the sentence Status and MCP state."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from arrt.library.heresay.sender import OFF, SenderStatus, Sending
from arrt.persistence.heresay_outbox import Kind, Outbox
from arrt.persistence.records import BackupReading
from arrt.services.health import HealthReading, HeresayReading, PicturesReading, TroubleKind, heresay_reading

QUEUED = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
NOW = QUEUED + timedelta(hours=2)


def test_a_queue_not_yet_made_reads_as_nothing_waiting_and_is_not_made(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite")

    reading = heresay_reading(box, OFF, now=NOW)

    assert (reading.waiting, reading.refused, reading.sent, reading.unreadable) == (0, 0, 0, None)
    assert reading.describe() == (
        "Nothing waits to be told to Heresay. Nothing has been told to it yet. Sending is off, so nothing leaves the machine."
    )
    assert not (tmp_path / "heresay").exists()


def test_what_waits_was_refused_and_was_sent_is_counted_with_its_ages(tmp_path):
    box = Outbox(tmp_path / "outbox.sqlite", now=lambda: QUEUED)
    for key in ("a", "b", "c", "d"):
        box.put(Kind.FETCH, source="artic", payload={"text": "x" * 500_000}, key=key)
    box.refused("a", code="invalid_field", message="no")
    sent_at = NOW - timedelta(minutes=5)
    Outbox(tmp_path / "outbox.sqlite", now=lambda: sent_at).sent("b", {"request": "st_1"})

    reading = heresay_reading(box, SenderStatus(Sending.SENDING), now=NOW)

    assert (reading.waiting, reading.refused, reading.sent) == (2, 1, 1)
    assert reading.sent_bytes == reading.waiting_bytes // 2
    assert reading.oldest_age_seconds == 7200.0
    assert reading.last_sent_at == sent_at
    assert reading.last_sent_age_seconds == 300.0
    assert reading.describe() == (
        "2 items (976.6 KiB) wait to be told to Heresay, the oldest queued 2 hours ago. Heresay refused 1 item, kept "
        "with its code for the record; python -m arrt heresay lists them. It was last told 5 minutes ago, and the "
        "1 item told (488.3 KiB) is kept here for a replay. Sending is on."
    )
    box.close()


@pytest.mark.parametrize(
    ("status", "ending"),
    [
        (SenderStatus(Sending.STARTING), "Sending is on, and Heresay has not answered yet."),
        (
            SenderStatus(Sending.WAITING, "unreachable (no answer)"),
            "Sending is on, and waits to try again: unreachable (no answer).",
        ),
        (
            SenderStatus(Sending.WAITING, "rate_limited (Too many requests)", NOW + timedelta(seconds=40)),
            "Sending is on, and waits to try again in 40 seconds: rate_limited (Too many requests).",
        ),
        (
            SenderStatus(Sending.STOPPED, "Heresay refused the handshake: contract_unsupported"),
            (
                "Sending has stopped: Heresay refused the handshake: contract_unsupported. Nothing more goes until "
                "that is mended and the server is restarted."
            ),
        ),
    ],
)
def test_the_senders_state_ends_the_sentence(tmp_path, status, ending):
    reading = heresay_reading(Outbox(tmp_path / "outbox.sqlite"), status, now=NOW)

    assert reading.sending == str(status.sending)
    assert reading.problem == status.problem
    assert reading.retry_at == status.retry_at
    assert reading.retry_in_seconds == (None if status.retry_at is None else (status.retry_at - NOW).total_seconds())
    assert reading.describe().endswith(ending)


def test_a_queue_that_cannot_be_read_says_its_counts_are_unknown_not_zero(tmp_path):
    path = tmp_path / "outbox.sqlite"
    path.write_bytes(b"not a database, only bytes " * 200)

    reading = heresay_reading(Outbox(path), OFF, now=NOW)

    assert reading.unreadable is not None
    assert reading.describe().startswith("Heresay's queue cannot be read, so what waits for it is not known: ")


@pytest.mark.parametrize(
    ("size", "said"),
    [(1, "(1 byte)"), (1023, "(1,023 bytes)"), (48_200, "(47.1 KiB)"), (2_500_000, "(2.4 MiB)"), (512 << 20, "(512.0 MiB)")],
)
def test_a_small_queue_is_sized_in_a_unit_that_does_not_round_it_to_nothing(size, said):
    reading = HeresayReading("off", None, 1, size, 0.0, 0, 0, None, None)

    assert reading.describe().startswith(f"1 item {said} waits to be told to Heresay")


# -- a stopped sender is a trouble (owner, 2026-11-29) ----------------------------------


def _panel_with(heresay):
    return HealthReading(
        walls=(),
        backup=BackupReading(
            path=Path("/art/backup-receipt.json"), completed_at=NOW, age_seconds=60.0, contents={}, problem=None
        ),
        pictures=PicturesReading(pictures_bytes=0, pictures_files=0, age_seconds=0.0),
        heresay=heresay,
        read_at=NOW,
    )


def test_a_stopped_sender_is_a_trouble_the_top_bar_counts():
    stopped = HeresayReading("stopped", "Heresay refused the sender: unauthenticated", 3, 900, 60.0, 0, 0, None, None)

    troubles = _panel_with(stopped).troubles()

    assert [(trouble.about, trouble.subject, trouble.words) for trouble in troubles] == [
        (TroubleKind.HERESAY, None, "Sending to Heresay has stopped")
    ]


@pytest.mark.parametrize("sending", ["off", "starting", "sending", "waiting"])
def test_a_sender_that_has_not_stopped_is_no_trouble(sending):
    reading = HeresayReading(sending, "unreachable (no answer)" if sending == "waiting" else None, 3, 900, 60.0, 0, 0, None, None)

    assert [trouble for trouble in _panel_with(reading).troubles() if trouble.about is TroubleKind.HERESAY] == []
    assert [trouble for trouble in _panel_with(None).troubles() if trouble.about is TroubleKind.HERESAY] == []
