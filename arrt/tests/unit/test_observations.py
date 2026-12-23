"""Reading a document a job wrote to say it ran, and saying how old it is.

The shared parser behind the health panel — the product's only alerting surface —
so a branch here that nothing exercises is a branch of the one thing that tells an
operator anything at all.

**The units are the point of most of this file.** The panel's whole service is
converting an age into something a person reads without doing arithmetic, and
`observability-strategy.md` names the target wording outright. A boundary that
moved by a factor of sixty would still produce a plausible sentence, which is
exactly the kind of wrong nothing notices.
"""

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest

from arrt import observations
from arrt.persistence import backup
from arrt.programming.manifest import heartbeat


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0 seconds ago"),
        (1, "1 second ago"),
        (2, "2 seconds ago"),
        (89, "89 seconds ago"),
        # The boundaries themselves, from both sides. A unit table is read in
        # order, so an off-by-one here reports 90 minutes as an hour and a half
        # of hours as two days — plausible either way, which is why each edge is
        # named rather than sampled.
        (90, "2 minutes ago"),
        (60 * 60, "60 minutes ago"),
        (90 * 60 - 1, "90 minutes ago"),
        (90 * 60, "2 hours ago"),
        (48 * 3600 - 1, "48 hours ago"),
        (48 * 3600, "2 days ago"),
        (4 * 86400, "4 days ago"),
    ],
)
def test_an_age_reads_in_the_unit_a_person_reads_it_in(seconds, expected):
    assert observations.ago(seconds) == expected


def test_the_singular_is_only_ever_reachable_in_seconds():
    """A panel reading "1 days ago" is a panel someone stops trusting.

    **And the plural rule is more general than the thresholds it serves, which is
    worth stating rather than discovering.** Each unit hands over at 90 of the one
    below — 90 seconds reads better than "2 minutes" for the same instant — so the
    minute, hour and day bands all *begin* at a rounded 2 and "1 minute" is
    unreachable by construction. Asserted here so the dead branch is a recorded
    property of the thresholds rather than something a later reader takes for a
    bug, and so that lowering a threshold to 60 turns this red and prompts the
    singular to be checked for real.
    """
    assert observations.in_words(1) == "1 second"
    assert observations.in_words(60) == "60 seconds"
    for band_starts_at in (90, 90 * 60, 48 * 3600):
        assert observations.in_words(band_starts_at).startswith("2 "), band_starts_at


def test_a_document_stamped_ahead_of_this_clock_says_so():
    """A server and a Player whose clocks disagree is the quiet fault this surface states.

    Folded into zero it reads as "just now" — the most reassuring possible
    rendering of a machine that does not agree with this one about what time it
    is. The magnitude is reported and the direction is named.
    """
    assert observations.in_words(-300) == "5 minutes in the future"
    assert observations.ago(-300) == "5 minutes in the future"
    # Never "ago", which would be the same sentence a correct reading produces.
    assert "ago" not in observations.ago(-300)


def test_the_direction_is_asked_of_the_number_not_of_the_phrase():
    """`ago` must not decide by grepping its own output for "in the future".

    A sentence that reads itself starts saying "ago" the day that wording is
    reworded, and the failure is silent.
    """
    assert observations.ago(-1).endswith("in the future")
    assert observations.ago(1).endswith("ago")


class TestWhatObserveFinds:
    def test_a_path_with_nothing_at_it_is_absent_rather_than_a_problem(self, tmp_path):
        seen = observations.observe(tmp_path / "nothing.json", key="reported_at")
        assert seen.absent is True
        assert seen.problem is None
        assert seen.at is None
        assert seen.age_seconds is None

    def test_a_document_that_will_not_parse_is_a_problem_rather_than_absent(self, tmp_path):
        """Nothing has ever run is normal; a file that will not parse is a fault.

        Collapsing them hides the second behind the first, which on this surface
        means an operator reads a corrupt heartbeat as a Player that has not
        started yet.
        """
        path = tmp_path / "broken.json"
        path.write_text("{not json at all", encoding="utf-8")

        seen = observations.observe(path, key="reported_at")

        assert seen.absent is False
        assert seen.problem is not None
        assert seen.contents is None

    def test_a_document_that_is_not_utf8_is_a_problem_rather_than_an_exception(self, tmp_path):
        """The one malformation that used to take the health panel down with it.

        A reader can catch a document mid-write, and bytes that are not UTF-8
        raise `UnicodeDecodeError` — a `ValueError`, not a `JSONDecodeError`, so
        it escaped the catch, escaped `HealthService.observe`, and reached the
        browser as a 500. The panel that exists to report that a document is
        unreadable is the one thing that must not fail on an unreadable document.
        """
        path = tmp_path / "mid-write.json"
        path.write_bytes(b'{"reported_at": "\xff\xfe not utf-8"}')

        seen = observations.observe(path, key="reported_at")

        assert seen.absent is False
        assert seen.problem is not None
        assert seen.contents is None

    def test_a_document_that_is_not_an_object_is_refused_by_name(self, tmp_path):
        """Valid JSON is not the same as a document. A bare list parses fine."""
        path = tmp_path / "list.json"
        path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")

        seen = observations.observe(path, key="reported_at")

        assert seen.problem == "it does not hold a JSON object."
        assert seen.contents is None

    def test_a_document_missing_its_key_keeps_what_it_does_say(self, tmp_path):
        """The file is real, so dropping its contents would report it as unwritten."""
        path = tmp_path / "no-key.json"
        path.write_text(json.dumps({"tv_connected": False}), encoding="utf-8")

        seen = observations.observe(path, key="reported_at")

        assert seen.absent is False
        assert seen.contents == {"tv_connected": False}
        assert "reported_at" in seen.problem

    def test_a_timestamp_that_is_not_a_string_is_no_timestamp(self, tmp_path):
        path = tmp_path / "numeric.json"
        path.write_text(json.dumps({"reported_at": 1754400000}), encoding="utf-8")

        assert observations.observe(path, key="reported_at").at is None

    @pytest.mark.parametrize(
        "document",
        [None, b"{not json at all", b"[1, 2, 3]", b'{"reported_at": 1754400000}'],
        ids=["absent", "unreadable", "not-an-object", "no-timestamp"],
    )
    def test_a_reading_with_nothing_to_age_never_reads_the_clock(self, tmp_path, the_moment_is, document):
        """Its answer depends on the file alone, which is what lets a test of one be reused from the runner's cache."""

        def no_clock() -> datetime:
            raise AssertionError("the clock was read for a reading with nothing to age")

        the_moment_is(no_clock)
        path = tmp_path / "doc.json"
        if document is not None:
            path.write_bytes(document)

        assert observations.observe(path, key="reported_at").age_seconds is None

    def test_a_naive_timestamp_is_read_as_utc(self, tmp_path):
        """The alternative makes the reported age wrong by the machine's offset.

        Wrong quietly: a Player that last reported an hour ago reads as current on
        a machine seven zones over, which is the panel confidently saying the one
        thing it exists to disprove.
        """
        path = tmp_path / "naive.json"
        moment = datetime(2026, 8, 5, 12, 0, 0)  # noqa: DTZ001 -- the naive timestamp is the case under test
        path.write_text(json.dumps({"reported_at": moment.isoformat()}), encoding="utf-8")

        seen = observations.observe(path, key="reported_at", now=moment.replace(tzinfo=UTC))

        assert seen.age_seconds == 0


#: The moment the readings below are taken at, passed in rather than read from
#: the clock, so each test depends on its files alone.
NOW = datetime(2026, 8, 5, 12, 0, tzinfo=UTC)


class TestTheTwoReadings:
    """Both callers share the parse and differ only in filename, key and sentence."""

    def test_the_heartbeat_and_the_backup_read_different_keys(self, tmp_path):
        """A receipt spelling the other one's key is a reading that never ages.

        Both ends of the backup's contract are ours, unlike the heartbeat's, so
        this cannot drift between the server and a Player — but reader and writer can
        drift apart if one ships without the other.
        """
        stamped = json.dumps({"reported_at": NOW.isoformat()})
        path = tmp_path / backup.BACKUP_RECEIPT_FILENAME
        path.write_text(stamped, encoding="utf-8")

        reading = backup.read(path, now=NOW)

        assert reading.completed_at is None
        assert backup.COMPLETED_AT_KEY in reading.problem

    def test_a_stale_backup_is_stated_in_days(self, tmp_path):
        path = tmp_path / backup.BACKUP_RECEIPT_FILENAME
        path.write_text(
            json.dumps({"completed_at": (NOW - timedelta(days=6)).isoformat()}),
            encoding="utf-8",
        )

        assert "6 days ago" in backup.read(path, now=NOW).describe()

    def test_a_stale_heartbeat_is_stated_in_days_too(self, tmp_path):
        path = heartbeat.heartbeat_path_in(tmp_path, "a-wall")
        path.write_text(
            json.dumps({"reported_at": (NOW - timedelta(days=4)).isoformat()}),
            encoding="utf-8",
        )

        assert "4 days ago" in heartbeat.read(path, now=NOW).describe()

    def test_a_heartbeat_is_said_to_come_from_the_walls_player(self, tmp_path):
        """What reports is a Player; "the display plane" named an architecture this server no longer has."""
        path = heartbeat.heartbeat_path_in(tmp_path, "a-wall")
        absent = heartbeat.read(path, now=NOW).describe()
        path.write_text(json.dumps({"reported_at": (NOW - timedelta(minutes=3)).isoformat()}), encoding="utf-8")
        present = heartbeat.read(path, now=NOW).describe()

        # Absent, it names no Player as "this wall's": the file cannot say the
        # wall has one, and a wall no Player shows has none to have not reported.
        assert absent == f"No heartbeat file exists at {path}; no Player has reported for this wall yet."
        assert present == "This wall's Player last reported 3 minutes ago."
        assert not any("plane" in sentence for sentence in (absent, present))

    @pytest.mark.parametrize("reading", [heartbeat, backup])
    def test_neither_reading_ever_states_a_verdict(self, reading, tmp_path):
        """Never a green dot, in any of the three states either can be in.

        A word like healthy, ok, fine or degraded appearing here is the panel
        judging rather than reporting — and a verdict computed from a file that
        may simply be young is how a health surface starts lying.
        """
        path = tmp_path / "doc.json"
        sentences = [reading.read(path, now=NOW).describe()]
        path.write_text("{broken", encoding="utf-8")
        sentences.append(reading.read(path, now=NOW).describe())
        key = heartbeat.REPORTED_AT_KEY if reading is heartbeat else backup.COMPLETED_AT_KEY
        path.write_text(json.dumps({key: NOW.isoformat()}), encoding="utf-8")
        sentences.append(reading.read(path, now=NOW).describe())

        for sentence in sentences:
            lowered = sentence.lower()
            assert not any(word in lowered for word in ("healthy", "unhealthy", "degraded", " ok", "fine", "stale"))


WEEK = timedelta(days=7)


class TestAHeartbeatDatedByItsReceipt:
    """A heartbeat is aged by when the server received it, and `reported_at` is read to tell a clock fault."""

    def test_a_document_carrying_a_receipt_is_aged_from_it(self, tmp_path):
        path = tmp_path / "doc.json"
        path.write_text(
            json.dumps({"reported_at": (NOW - WEEK).isoformat(), "received_at": (NOW - timedelta(seconds=30)).isoformat()}),
            encoding="utf-8",
        )

        seen = observations.observe(path, key="reported_at", dated_by="received_at", now=NOW)

        assert (seen.at, seen.age_seconds, seen.problem) == (NOW - timedelta(seconds=30), 30.0, None)

    @pytest.mark.parametrize("receipt", [None, "not an instant"], ids=["kept-before-receipts", "unreadable-receipt"])
    def test_a_document_with_no_readable_receipt_is_aged_from_its_writers_instant(self, tmp_path, receipt):
        """A file kept before the server wrote receipts reads as it always did."""
        path = tmp_path / "doc.json"
        path.write_text(
            json.dumps({"reported_at": (NOW - WEEK).isoformat()} | ({} if receipt is None else {"received_at": receipt})),
            encoding="utf-8",
        )

        seen = observations.observe(path, key="reported_at", dated_by="received_at", now=NOW)

        assert (seen.at, seen.age_seconds) == (NOW - WEEK, WEEK.total_seconds())

    def test_a_receipt_does_not_make_a_document_without_its_writers_instant_readable(self, tmp_path):
        """`reported_at` stays the one key a heartbeat must carry: a receipt beside nothing else is still unreadable."""
        path = tmp_path / "doc.json"
        path.write_text(json.dumps({"received_at": NOW.isoformat()}), encoding="utf-8")

        seen = observations.observe(path, key="reported_at", dated_by="received_at", now=NOW)

        assert seen.at is None
        assert "'reported_at'" in seen.problem

    def test_a_wall_heartbeat_from_a_player_a_week_behind_reads_young_and_dated_by_its_receipt(
        self, services, wall_id, wall_settings, shared_clock, a_player_shows_the_wall
    ):
        """The Pi with no clock battery: booted on a week-old time, it reports before NTP corrects it."""
        stale = shared_clock() - WEEK

        services.display.record_heartbeat(wall_id, {"reported_at": stale.isoformat()})

        kept = json.loads(wall_settings.heartbeat_path(wall_id).read_text(encoding="utf-8"))
        [seen] = [entry for entry in services.display.survey_wall_status() if entry.wall.id == wall_id]
        assert kept["reported_at"] == stale.isoformat(), "the Player's own instant is kept as it sent it"
        assert seen.heartbeat.reported_at == datetime.fromisoformat(kept["received_at"])
        assert 0 <= seen.heartbeat.age_seconds < heartbeat.STALE_AFTER_SECONDS
        assert seen.state.state != "silent"

    def test_a_receipt_a_player_sends_is_overwritten_by_the_servers(
        self, services, wall_id, wall_settings, shared_clock, a_player_shows_the_wall
    ):
        planted = (shared_clock() + WEEK).isoformat()

        services.display.record_heartbeat(wall_id, {"reported_at": shared_clock().isoformat(), "received_at": planted})

        kept = json.loads(wall_settings.heartbeat_path(wall_id).read_text(encoding="utf-8"))
        assert kept["received_at"] != planted
        assert datetime.fromisoformat(kept["received_at"]) < datetime.fromisoformat(planted)

    def test_a_wall_players_wrong_clock_is_said_once_an_episode(
        self, services, wall_id, shared_clock, caplog, a_player_shows_the_wall
    ):
        """Said on the first report far from its receipt, not on each one after; a right report ends the episode."""

        def report(offset: timedelta) -> None:
            services.display.record_heartbeat(wall_id, {"reported_at": (shared_clock() + offset).isoformat()})

        with caplog.at_level(logging.WARNING, logger="arrt.programming.display"):
            report(-WEEK)
            report(-WEEK)
            report(timedelta(seconds=5))
            report(-WEEK)
            report(timedelta(seconds=-heartbeat.CLOCK_SKEW_SECONDS + 1))

        lines = [record for record in caplog.records if getattr(record, "event", None) == "wall.clock_skew"]
        assert [line.wall_id for line in lines] == [wall_id, wall_id]
        assert all(line.skew_seconds < -WEEK.total_seconds() + 60 for line in lines)
        assert "7 days behind this server's" in lines[0].getMessage()
