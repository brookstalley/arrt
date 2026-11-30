"""`python -m arrt heresay`: the owner reads what a send would make, from a queue the tap really wrote."""

import io
import json
import sqlite3

import pytest
from heresay_museum import INSTANT, PAGE_URL, RECORD, answering, plugin_on

from arrt.library.heresay.command import run
from arrt.persistence.heresay_outbox import FORMAT, Busy, Kind, Outbox, Unusable


def printed(arguments, outbox):
    out = io.StringIO()
    code = run(arguments, outbox=outbox, out=out)
    return code, out.getvalue()


def test_show_prints_a_read_record_exactly_as_it_will_be_sent(tmp_path):
    outbox = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: INSTANT)
    plugin_on(outbox, answering(RECORD)).reader.read(PAGE_URL)
    [item] = outbox.next_waiting(1)

    code, text = printed(["--show", "1"], outbox)

    assert code == 0
    summary, shown = text.split("\n\n")
    assert "Waiting: 1 (" in summary
    assert summary.splitlines()[2].split()[:3] == ["artic", "fetch", "1"]
    head, reader, body = shown.split("\n", 2)
    assert head == f"# 1 of 1: fetch from artic, queued 2026-11-26 05:00:00 UTC, key {item.key}"
    assert reader == f"# `reader` is sent as the id Heresay gives arrt-artic at release {item.release}"
    assert json.loads(body) == item.payload
    assert json.loads(body)["document"]["text"] == RECORD.decode("utf-8")
    outbox.close()


def test_without_show_only_the_summary_is_printed(tmp_path):
    outbox = Outbox(tmp_path / "outbox.sqlite", now=lambda: INSTANT)
    outbox.put(Kind.FETCH, source="artic", payload={"marker": "never printed without --show"})

    code, text = printed([], outbox)

    assert code == 0
    assert "never printed" not in text
    assert "Sent: 0 (0 bytes kept for a replay), the last never" in text
    outbox.close()


def test_a_queue_that_does_not_exist_yet_is_said_so_and_not_made(tmp_path):
    outbox = Outbox(tmp_path / "heresay" / "outbox.sqlite")

    code, text = printed(["--show", "3"], outbox)

    assert code == 0
    assert "does not exist yet" in text
    assert not (tmp_path / "heresay").exists()


def test_a_queue_that_cannot_be_read_is_named_and_fails(tmp_path):
    path = tmp_path / "outbox.sqlite"
    path.write_bytes(b"not a database at all, and longer than a header" * 4)

    code, text = printed([], Outbox(path))

    assert code == 1
    assert "cannot be read" in text


def test_a_queue_file_of_another_format_is_named_and_fails_without_a_traceback(tmp_path):
    path = tmp_path / "outbox.sqlite"
    other = sqlite3.connect(path)
    other.execute("PRAGMA user_version = 99")
    other.commit()
    other.close()

    code, text = printed(["--show", "1"], Outbox(path))

    assert code == 1
    assert f"is format 99, not {FORMAT}" in text


def test_replay_marks_every_sent_item_waiting_again_in_its_order_and_leaves_refused_ones(tmp_path):
    outbox = Outbox(tmp_path / "outbox.sqlite", now=lambda: INSTANT)
    for key in ("first", "second", "refused", "waiting"):
        outbox.put(Kind.FETCH, source="artic", payload={"marker": key}, key=key)
    outbox.sent("first", {"request": "st_1"})
    outbox.sent("second", {"request": "st_2"})
    outbox.refused("refused", code="invalid_field", message="no")

    code, text = printed(["replay"], outbox)

    assert code == 0
    assert text.startswith("Marked 2 sent item(s) waiting again, to be sent in their original order.\n")
    assert "Sent: 0 (" in text
    assert [item.key for item in outbox.next_waiting(10)] == ["first", "second", "waiting"]
    assert outbox.summary().refused == 1
    outbox.close()


def test_replay_of_a_queue_that_does_not_exist_makes_nothing(tmp_path):
    outbox = Outbox(tmp_path / "heresay" / "outbox.sqlite")

    code, text = printed(["replay"], outbox)

    assert code == 0
    assert "does not exist yet" in text
    assert not (tmp_path / "heresay").exists()


def test_the_refused_items_are_listed_by_their_code_most_first(tmp_path):
    """A refused item is kept for the record; the command is where the operator reads them by code."""
    outbox = Outbox(tmp_path / "outbox.sqlite", now=lambda: INSTANT)
    for key in ("a", "b", "c", "d"):
        outbox.put(Kind.FETCH, source="artic", payload={"marker": key}, key=key)
    outbox.refused("a", code="invalid_field", message="no")
    outbox.refused("b", code="request_too_large", message="no")
    outbox.refused("c", code="request_too_large", message="no")

    code, text = printed([], outbox)

    assert code == 0
    lines = text.splitlines()
    at = lines.index("Refused by Heresay: 3")
    assert [line.split() for line in lines[at + 1 : at + 3]] == [["request_too_large", "2"], ["invalid_field", "1"]]
    assert lines[at + 3].startswith("Sent: ")
    assert outbox.summary().refused_by_code == (("request_too_large", 2), ("invalid_field", 1))
    outbox.close()


def test_a_replay_that_cannot_be_written_says_nothing_was_marked_and_fails(tmp_path):
    outbox = Outbox(tmp_path / "outbox.sqlite", now=lambda: INSTANT)
    outbox.put(Kind.FETCH, source="artic", payload={"marker": "sent"}, key="sent")
    outbox.sent("sent", {"request": "st_1"})
    holder = sqlite3.connect(outbox.path, timeout=0)
    holder.execute("BEGIN EXCLUSIVE")
    blocked = Outbox(outbox.path, now=lambda: INSTANT, busy_timeout_seconds=0)

    try:
        code, text = printed(["replay"], blocked)
    finally:
        holder.rollback()
        holder.close()

    assert code == 1
    assert text.startswith("Heresay's queue cannot be written, so no item was marked to go again: ")
    assert "Marked" not in text
    assert outbox.summary().sent == 1
    blocked.close()
    outbox.close()


def test_a_queue_another_connection_holds_is_busy_not_broken(tmp_path):
    """A lock is a state that passes, told apart from a file that cannot be used, so the sender waits rather than stops."""
    outbox = Outbox(tmp_path / "outbox.sqlite", now=lambda: INSTANT, busy_timeout_seconds=0)
    outbox.put(Kind.FETCH, source="artic", payload={"marker": "x"}, key="x")
    holder = sqlite3.connect(outbox.path, timeout=0)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(Busy):
            outbox.sent("x", {"request": "st_1"})
    finally:
        holder.rollback()
        holder.close()
    outbox.sent("x", {"request": "st_1"})
    assert outbox.summary().sent == 1
    outbox.close()

    broken = tmp_path / "broken.sqlite"
    broken.write_bytes(b"not a database at all, and longer than a header" * 4)
    with pytest.raises(Unusable) as raised:
        Outbox(broken).summary()
    assert not isinstance(raised.value, Busy)
