"""The narrow reverse channel: what a wall's Player says about itself.

The feed runs server → Player. This is the only thing that runs the other way,
and it is deliberately not a dependency: the Player POSTs a heartbeat for each
wall it shows (`player-contract.md` § The heartbeat) and never waits on what the
server makes of it, so a server that is down changes nothing about the wall. The
server keeps each one as a file per wall under `ART_ROOT`
(`DisplayService.record_heartbeat`), which is what every reader here reads; a
stale one, or none at all, is likewise not an error — it is an observation, and
this module's job is to report it as one.

**Nothing here decides whether a Player is healthy.** It reports what was
found and how old it is, in absolute terms. A green dot is a verdict, and a
verdict computed from a file that may simply be young is how a health surface
starts lying: the reader is told the age and decides.

The writer is Arrt Player's — `src/arrt_player/heartbeat.py` in
brookstalley/arrt-player, which declares the same names; each side holds its own
to the contract (`arrt/tests/contract/test_heartbeat_key.py` here), since neither
can import the other to check. A heartbeat that has never been written is still an ordinary
answer and is reported as one: a fresh deployment has no writer running yet, and
that is a true and useful thing to say rather than a zero that reads like a
reading.

The parse is `observations.observe`'s, shared with the backup receipt — the same
document-with-an-instant, read for the same panel. Three things are this module's
own: the filename, the key, and the sentence. **A heartbeat is aged by when the
server received it** (`RECEIVED_AT_KEY`), which the server writes into the file it
keeps; the Player's `reported_at` is still the key a report must carry, and is
read beside the receipt to tell a Player whose clock is wrong.
"""

import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from arrt import observations
from arrt.defaults import HEARTBEAT_FILENAME_TEMPLATE, heartbeat_path_in

#: Re-exported from `arrt.defaults`, where they are declared: importing them from here gives the same object.
__all__ = ["HEARTBEAT_FILENAME_TEMPLATE", "heartbeat_path_in"]

#: The key carrying the instant, and a contract rather than a preference. A writer
#: that spells it `timestamp` produces a Player that looks *down* to the server while
#: running perfectly — this product's defining failure mode manufactured by the
#: mechanism built to detect it. `observability-strategy.md` names it for the same
#: reason. Everything else in the document is the writer's to shape.
REPORTED_AT_KEY: Final[str] = "reported_at"

#: The key the server writes into each heartbeat it keeps, wall and client
#: alike: the instant it received the report, overwriting any a Player sent. A
#: report is aged by it, and a showing dated by it, because a Player's own
#: clock can be wrong (a Pi with no clock battery boots on its last saved time,
#: a week stale, and reports before NTP corrects it). `reported_at` stays the
#: Player's, required and read, and is how a clock fault is told
#: (`clock_skew_of`). Written into the kept file rather than read from its
#: modification time, which a copy or a restore of `ART_ROOT` would move.
RECEIVED_AT_KEY: Final[str] = "received_at"

#: How far a report's `reported_at` may sit from its receipt before the Player's
#: clock is said to be wrong: two minutes, past any delivery delay a working
#: network adds, and well inside the hour a wrong time zone or a stale boot is off by.
CLOCK_SKEW_SECONDS: Final[float] = 120.0

#: How often a Player reports each wall's heartbeat: Arrt Player's
#: `INTERVAL_SECONDS`. Written again here because neither side imports the other;
#: each holds its copy to the contract's `timing()`, and
#: `arrt/tests/contract/test_staleness_threshold.py` holds this and the browser's.
INTERVAL_SECONDS: Final[float] = 60.0

#: Past this age a wall's report says nothing about now, and the wall is
#: `silent`. Three missed reports, not one: a report a few seconds late is a busy
#: Pi, and three in a row is a Player that has stopped. The browser's
#: `STALE_AFTER_SECONDS` is the same expression, so Walls and the server cannot
#: call one report current and stale at once.
STALE_AFTER_SECONDS: Final[float] = 3 * INTERVAL_SECONDS

#: Minor 3's `display_state.state`: what a wall's controller can say its screen
#: is doing (`contract/schemas/heartbeat.v1.schema.json`).
REPORTED_DISPLAY_STATES: Final[frozenset[str]] = frozenset({"showing_art", "in_use", "dark", "no_screen", "unreachable"})

#: RFC 3339 with an offset, the schema's pattern for `display_state.since`.
_INSTANT: Final[re.Pattern[str]] = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})"
)


@dataclass(frozen=True, slots=True)
class HeartbeatReading(observations.Observation):
    """What the server can observe about a wall's Player, stated as observation.

    An `Observation`, whose `absent` and `problem` are different answers on
    purpose: nothing has ever run is a normal state on a fresh deployment; a
    file that exists and will not parse is a fault, and collapsing the two would
    hide it. What is this reading's own is the sentence, and the instant's name.
    """

    @property
    def reported_at(self) -> datetime | None:
        """When the server received the Player's report, the instant the reading is aged from; None when there is nothing to age.

        The report's `received_at`, or for a file kept before the server wrote
        one, the Player's own `reported_at`. The Player's own instant is in
        `contents`.
        """
        return self.at

    def describe(self) -> str:
        """One sentence stating what was observed, never a verdict about it.

        The age is in the unit a person reads it in rather than in seconds. A
        Player down since Tuesday reported "345600 seconds ago", which is
        a conversion the reader has to do on the one surface built so they would
        not have to — and `observability-strategy.md` states the target wording.
        """
        if self.absent:
            # Not "this wall's Player": the file cannot say whether the wall has
            # one, and a wall no Player shows has no Player to have not reported.
            return f"No heartbeat file exists at {self.path}; no Player has reported for this wall yet."
        if self.problem is not None:
            return f"The heartbeat file at {self.path} could not be read: {self.problem}"
        # Neither absent nor unreadable: `observations.observe` aged the document it read.
        assert self.age_seconds is not None  # noqa: S101 -- a document read with no problem carries its age
        return f"This wall's Player last reported {observations.ago(self.age_seconds)}."


def problem_with(document: object) -> str | None:
    """Why this document is not a heartbeat this server can read, or None if it is.

    The same test `read` applies to a file, so a heartbeat accepted over HTTP is
    one the health panel will show and never one it reports as unreadable. A
    `schema` major other than 1 is refused too, because the contract says a
    reader refuses a major it does not know.
    """
    if not isinstance(document, dict):
        return "a heartbeat is a JSON object."
    if observations.instant(document.get(REPORTED_AT_KEY)) is None:
        return f"a heartbeat carries a readable {REPORTED_AT_KEY!r} timestamp."
    schema = document.get("schema")
    if schema is not None and (not isinstance(schema, dict) or schema.get("major") != 1):
        return "this server reads heartbeat schema major 1."
    if "capabilities" in document:
        problem = _problem_with_screen(document["capabilities"])
        if problem is not None:
            return problem
    if "display_state" in document:
        return _problem_with_display_state(document["display_state"])
    return None


def reads_major(document: dict[str, Any], major: int) -> bool:
    """Whether a heartbeat says its Player reads this manifest major.

    **A heartbeat with no `capabilities` counts as `manifest_majors: [1]`**
    (`player-contract.md` § The cutover): a Player from before minor 2, which
    reads only major 1. Reading its silence as "reads everything" would hide
    exactly the wall that cannot read the feed.
    """
    capabilities = document.get("capabilities")
    majors = capabilities.get("manifest_majors") if isinstance(capabilities, dict) else None
    return major in (majors if isinstance(majors, list) else [1])


def _problem_with_screen(capabilities: object) -> str | None:
    """Minor 2's `capabilities.screen`, the part of the capabilities this server checks.

    Absent is fine since minor 4: a Player whose screen is unplugged cannot say
    its size and still says which majors it reads. One that is there is refused
    rather than dropped when it cannot be read: Programming judges which works
    are too small for the wall from it, and a size it quietly ignored would
    leave that judgement unmade with nothing saying why. The rest of the
    capabilities is not checked here; `reads_major` reads `manifest_majors`
    and treats anything but a list as silence.
    """
    if not isinstance(capabilities, dict):
        return "'capabilities' is an object."
    if "screen" not in capabilities:
        return None
    screen = capabilities["screen"]
    if not isinstance(screen, dict):
        return "'capabilities.screen' is an object of 'width_px' and 'height_px'."
    for key in ("width_px", "height_px"):
        value = screen.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            return f"'capabilities.screen.{key}' is a whole number of pixels, at least 1."
    return None


def _problem_with_display_state(value: object) -> str | None:
    """Minor 3's `display_state`, checked as the schema states it.

    Refused rather than stored, because Walls and every label read this record:
    a malformed one, or a work named beside a screen that is not showing art,
    would be shown as a fact about the room. **A state name this server does
    not know is not refused**: minors only add, and Players upgrade before the
    server (`player-contract.md`), so refusing it would turn every heartbeat of
    an upgraded Player into a silent wall. It is read as unreachable instead
    (`display_state.reported_state`), and the rest of the heartbeat stands.
    """
    if not isinstance(value, dict) or set(value) != {"state", "work_id", "since"}:
        return "'display_state' is an object of exactly 'state', 'work_id' and 'since'."
    state = value["state"]
    if not isinstance(state, str) or not state:
        return "'display_state.state' is a state name."
    work_id = value["work_id"]
    if work_id is not None and not isinstance(work_id, str):
        return "'display_state.work_id' is a work id, or null."
    if work_id is not None and state in REPORTED_DISPLAY_STATES and state != "showing_art":
        return "'display_state.work_id' names a work only while the state is showing_art."
    since = value["since"]
    if not isinstance(since, str) or _INSTANT.fullmatch(since) is None:
        return "'display_state.since' is an RFC 3339 timestamp with an offset."
    return None


def as_received(document: Mapping[str, Any], at: datetime) -> dict[str, Any]:
    """A report as the server keeps it: as the Player sent it, with the instant it was received under `RECEIVED_AT_KEY`."""
    return {**document, RECEIVED_AT_KEY: at.isoformat()}


def clock_skew_of(document: Mapping[str, Any], at: datetime) -> float | None:
    """How far ahead of its receipt at `at` a report's own `reported_at` is, in seconds; negative when behind.

    None when the report carries no readable `reported_at`, which a report the
    server accepts always does.
    """
    reported = observations.instant(document.get(REPORTED_AT_KEY))
    return None if reported is None else (reported - at).total_seconds()


def clock_words(skew: float) -> str:
    """A skew as the journal says it: "7 days behind" or "3 minutes ahead of", to be followed by "this server's"."""
    return f"{observations.in_words(abs(skew))} {'behind' if skew < 0 else 'ahead of'}"


class ClockSkews:
    """Whose clock is off now, so a wrong clock is said once per episode rather than at every report.

    An episode starts with the first report whose `reported_at` is more than
    `CLOCK_SKEW_SECONDS` from its receipt, and ends with the first that is not.
    Kept in memory: a restart begins with none, and says a clock still wrong
    once more.
    """

    def __init__(self) -> None:
        # Heartbeats are recorded on worker threads.
        self._lock = threading.Lock()
        self._off: set[str] = set()

    def starts(self, subject: str, skew: float | None) -> bool:
        """Whether this report, `skew` seconds from its receipt, starts an episode for `subject`."""
        off = skew is not None and abs(skew) > CLOCK_SKEW_SECONDS
        with self._lock:
            if not off:
                self._off.discard(subject)
                return False
            if subject in self._off:
                return False
            self._off.add(subject)
            return True


def read(path: Path, *, now: datetime | None = None) -> HeartbeatReading:
    """Observe the heartbeat file, aged from its receipt. Absent is an answer, not a failure."""
    seen = observations.observe(path, key=REPORTED_AT_KEY, dated_by=RECEIVED_AT_KEY, now=now)
    # The same test the HTTP route applies, so a file written some other way
    # reads as unreadable on every screen alike, never current on one and
    # silent on another.
    problem = seen.problem or (problem_with(seen.contents) if seen.contents is not None else None)
    return HeartbeatReading(
        path=seen.path,
        at=seen.at,
        age_seconds=seen.age_seconds,
        contents=seen.contents,
        problem=problem,
    )
