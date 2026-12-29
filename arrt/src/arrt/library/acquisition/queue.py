"""Fetching and preparing every accepted work that holds no image, in the background.

Acceptance makes a work and its sources, and until now nothing fetched the work's
master image or prepared it for a wall, so a work accepted through Get or Ask
stayed off every wall until somebody called `retry_acquisition` and `regenerate`
by hand. This is the worker that does both: one thread, one work at a time, woken
by acceptance and catching up at every start, shaped like the topic sweep.

**One at a time, fetch then prepare.** The Pi's memory is the limit
(`nonfunctional-requirements.md`): a tiled fetch can take half an hour and a
gigapixel, and a preparation decodes what it brought. A pass takes the works due
in order, oldest acceptance first and a Retry ahead of all of them, and for each
one fetches (`AcquisitionService.acquire`) when it holds no image, then prepares
(`PreparationService.prepare`). A first preparation asks the vision model for the
mat colour, so the queue spends; `PreparationService` records it.

**What counts, and what it costs the work.** A fetch that comes back with gaps is
an image, and the work goes on the wall with it (`partial_tiles` is a recorded
outcome, not a failure). A fetch that records a failure, a refusal about this
work (no source, or several and none primary), or a preparation that refuses is
one failure. **When it is tried again depends on what the fetch said**
(`RETRY_RULES`, by the fetch's `FetchOutcome`): a holder that could not be asked
(`unasked`) on the queue's next pass, since nothing is known of the image; a
plugin that faulted once Arrt next loads its plugins, since asking the same
plugin again cannot help; a page that shows no image or is gone (`none_held`,
`link_gone`) not at all, until a Retry or until the work's Wikidata item is
another; and every other failure, those recorded before outcomes were included,
on the schedule `RETRY_AFTER` holds, giving up after `GIVE_UP_AFTER` in a row
until someone asks again (`retry`). The schedule counts only its own failures: one
under another rule starts its count again (`_record_failure`). A preparation that failed after a good fetch is
retried by preparing alone: the image is held, and fetching it again would cost
a museum a gigapixel to repeat what already worked.

**A deployment fault pauses the queue and costs no work anything.** The
conditions acquisition raises for rather than records (`DEPLOYMENT_FAULTS`: a
disk below `MIN_FREE_BYTES`, no dezoomify-rs, a provider with no resolver) are
none of them one work's fault, and retrying the work cannot fix any of them. So
the pass stops, the queue remembers why, and it tries again every 15 minutes and
on every wake. `acquire` journals the fault itself (`acquisition.deployment_fault`);
the queue adds the pause. So does a fault of the host that surfaces mid-work, as an
`OSError` for a full or read-only disk (`ENOSPC`, `EROFS`) or the store's `StorageFault`:
it would fail every work in turn, so it pauses the queue and counts against none.

**What is stored answers these questions and no more** (`data-model.md` Q31 to
Q35, the `acquisition_queue` table): which works are due, how many times each has
failed in a row and when it may next be tried, why the last attempt failed and
what its fetch said (`outcome`, `plugin`), when it last failed (`failed_at`),
whether the queue gave up or the work is settled (`settled_qid`), and which
source a Retry named. What is in flight and why the queue is paused live in
memory; a restart re-derives both by trying.
"""

import errno
import logging
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, Protocol

from arrt import atomic, periodic
from arrt import clock as ambient
from arrt.counting import counted
from arrt.library.acquisition.dezoomify import TileCacheSweep
from arrt.library.acquisition.master import MASTER_RULE
from arrt.library.acquisition.mat import MAT_LIGHTNESS_FLOOR, below_the_floor
from arrt.library.acquisition.palette import PALETTE_RULE
from arrt.library.acquisition.preparation import PreparationResult
from arrt.library.acquisition.service import (
    DEPLOYMENT_FAULTS,
    AcquisitionOutcome,
    AcquisitionResult,
    SourceRefused,
    remedy_for,
)
from arrt.library.services.catalogue import CatalogueService
from arrt.library.sources.loading import NotAskedThisPass, StillAsking, one_pass
from arrt.library.sources.names import museum_name
from arrt.persistence.catalogue import CatalogueStore, WorkToAcquire
from arrt.persistence.errors import StorageFault
from arrt.persistence.records import ArtworkStatus, FailureKind, FetchOutcome, QueuedAcquisition
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: How long after each failure in a row the work is tried again: the owner's
#: schedule of 2026-10-02. One entry per retry, so the number of attempts before
#: the queue gives up is one more than its length.
RETRY_AFTER: Final[tuple[timedelta, ...]] = (timedelta(hours=1), timedelta(days=1), timedelta(days=3))

#: Failures in a row after which the queue stops trying a work until Retry: the
#: first attempt and each retry above.
GIVE_UP_AFTER: Final[int] = len(RETRY_AFTER) + 1


class RetryRule(StrEnum):
    """When a work whose last fetch failed is tried again, by what the fetch said."""

    #: `RETRY_AFTER`'s schedule, then given up after `GIVE_UP_AFTER` failures in
    #: a row: every failure before outcomes were recorded, and any not classified.
    SCHEDULE = "schedule"
    #: On the queue's next pass, never given up: the holder could not be asked,
    #: so nothing is known of the image, and asking again is the only way to learn.
    NEXT_PASS = "next_pass"  # noqa: S105 -- a retry rule's name, not a password
    #: Once Arrt next loads its plugins (its next start): the plugin faulted, and
    #: asking the same plugin again cannot help until it is replaced.
    NEXT_LOAD = "next_load"
    #: Not again until a Retry, or until the work's Wikidata item is another:
    #: the holder answered, and what it said will not change by asking again.
    SETTLED = "settled"
    #: Not a failure: the work holds its image, and the queue holds no failure for it.
    HELD = "held"


#: Each outcome's rule, the queue's one statement of when a failure is tried
#: again. Every `FetchOutcome` has one, checked at import below: an outcome
#: added without one fails there, by name, rather than taking a default.
RETRY_RULES: Final[Mapping[FetchOutcome, RetryRule]] = {
    FetchOutcome.OK: RetryRule.HELD,
    FetchOutcome.PARTIAL_TILES: RetryRule.HELD,
    FetchOutcome.NONE_HELD: RetryRule.SETTLED,
    FetchOutcome.LINK_GONE: RetryRule.SETTLED,
    FetchOutcome.UNASKED: RetryRule.NEXT_PASS,
    FetchOutcome.FAULTED: RetryRule.NEXT_LOAD,
    FetchOutcome.FAILED: RetryRule.SCHEDULE,
}

#: What a group of works is listed under in Activity › Queue when their fetches
#: said one thing at one plugin, in words naming no work: one sentence per
#: outcome whose rule is not the schedule, `{museum}` the plugin's. Works whose
#: fetch said `failed`, or whose failure was no fetch's, keep their own words,
#: which are the only thing that tells one such cause from another.
OUTCOME_CAUSES: Final[Mapping[FetchOutcome, str]] = {
    FetchOutcome.UNASKED: (
        "The {museum} plugin could not be asked about the source, so nothing is known of its image yet; "
        "it is asked again on the queue's next pass."
    ),
    FetchOutcome.FAULTED: (
        "The {museum} plugin faulted while reading the source; it is asked again once Arrt next starts and " "loads its plugins."
    ),
    FetchOutcome.NONE_HELD: (
        "The {museum} plugin read the source's page, and it shows no image; settled until a Retry, or until "
        "the work's Wikidata item changes."
    ),
    FetchOutcome.LINK_GONE: (
        "The {museum} plugin read that the source's page is gone; settled until a Retry, or until the work's "
        "Wikidata item changes."
    ),
}

if _unruled := set(FetchOutcome) - set(RETRY_RULES):
    raise RuntimeError(f"Fetch outcomes with no retry rule: {', '.join(sorted(_unruled))}.")
if _unworded := {
    outcome
    for outcome, rule in RETRY_RULES.items()
    if rule not in (RetryRule.SCHEDULE, RetryRule.HELD) and outcome not in OUTCOME_CAUSES
}:
    raise RuntimeError(f"Fetch outcomes with no cause to list their works under: {', '.join(sorted(_unworded))}.")


#: What a group of works is listed under when each failed on the schedule for one
#: kind of reason (`FailureKind`) at one plugin, in words naming no work, whatever
#: per-work detail each one's own sentence carries (an address, a size, an
#: exception's words). `{source}` is the plugin's museum, or "its source" for a
#: fetch no plugin read. Every kind has words, checked at import below. Each
#: sentence is followed by when the group is tried again (`SCHEDULE_WORDS`).
KIND_CAUSES: Final[Mapping[FailureKind, str]] = {
    FailureKind.UNREACHABLE: "The image could not be downloaded from {source}: the connection failed, stalled or was cut off.",
    FailureKind.HTTP_REFUSED: "The request for the image was refused by {source} (an HTTP refusal, such as 403 or 429).",
    FailureKind.HTTP_MISSING: "The image's address at {source} answered that nothing is there (HTTP 404 or 410).",
    FailureKind.HTTP_SERVER: "The server at {source} failed while sending the image (an HTTP 5xx error).",
    FailureKind.TOO_LARGE: (
        "The image from {source} is larger than this server keeps: too many bytes, or too many pixels to reduce."
    ),
    FailureKind.EMPTY: "The download from {source} arrived empty.",
    FailureKind.UNREADABLE: "What arrived from {source} is not an image this server can read.",
    FailureKind.URL_REFUSED: (
        "The image's address at {source} was refused before anything was fetched: it is not a public web address."
    ),
    FailureKind.REDIRECT_REFUSED: (
        "The image's address at {source} redirected in a way this server does not follow: too many times in a row, "
        "or to no address."
    ),
    FailureKind.NOT_WRITTEN: (
        "The image from {source} could not be written to this server's art folder: the fault is this server's disk "
        "or folder, not the source."
    ),
    FailureKind.TILES_FAILED: "The tiles of the image at {source} could not be assembled into a picture.",
    FailureKind.TIMED_OUT: "Fetching the image's tiles from {source} did not finish in the time allowed.",
    FailureKind.NO_FETCH_PATH: "The work's source names a way of fetching that this server does not have.",
    FailureKind.NO_SOURCE: "The work has no source to fetch its image from, or the one named is not the work's.",
    FailureKind.NO_PRIMARY: "The work has several sources and none is the one to fetch from; name one with Retry.",
    FailureKind.NOT_PREPARED: "The image was fetched, and preparing it for the walls failed.",
    FailureKind.UNEXPECTED: (
        "Something this server did not expect went wrong while fetching or preparing the work; the journal has the details."
    ),
}

#: The units a wait of the schedule is said in, largest first, each with its one.
_WAIT_UNITS: Final[tuple[tuple[timedelta, str, str], ...]] = (
    (timedelta(days=1), "day", "a day"),
    (timedelta(hours=1), "hour", "an hour"),
    (timedelta(minutes=1), "minute", "a minute"),
)

#: Counts said in words; a larger one is said in figures.
_COUNT_WORDS: Final[tuple[str, ...]] = (
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
)


def _a_wait(wait: timedelta) -> str:
    """One wait in words, in the largest unit it is a whole number of: "an hour", "three days", "36 hours"."""
    for unit, name, one in _WAIT_UNITS:
        count, rest = divmod(wait, unit)
        if count and not rest:
            if count == 1:
                return one
            said = _COUNT_WORDS[count - 2] if count - 2 < len(_COUNT_WORDS) else str(count)
            return f"{said} {name}s"
    raise ValueError(f"A wait of {wait} is no whole number of minutes, so it has no words.")


def schedule_words(retry_after: Sequence[timedelta]) -> str:
    """What a group on the schedule is told of when it is tried again: each wait of `retry_after`, then the Retry it waits for."""
    waits = [_a_wait(wait) for wait in retry_after]
    listed = f"{', '.join(waits[:-1])} and {waits[-1]}" if len(waits) > 1 else "".join(waits)
    return f"It is tried again after {listed}, then waits for a Retry."


#: When a group listed by its kind is tried again: every kind is the schedule's,
#: so it is said from the schedule the queue follows.
SCHEDULE_WORDS: Final[str] = schedule_words(RETRY_AFTER)

#: What `{source}` reads when no plugin read the source.
_NO_PLUGIN_SOURCE: Final[str] = "its source"

if _unworded_kinds := set(FailureKind) - set(KIND_CAUSES):
    raise RuntimeError(f"Failure kinds with no cause to list their works under: {', '.join(sorted(_unworded_kinds))}.")


def retry_rule(queued: QueuedAcquisition) -> RetryRule:
    """When this failed work is tried again: its outcome's rule, or the schedule for a failure with none.

    A row with no failures (never failed, or a Retry since) has nothing to
    retry, and is the schedule's, which tries it at once. Its outcome is not
    read: a Retry written by a release that records no outcome leaves the last
    one beside it. A failure row whose outcome is a success is no row this
    queue writes, and is refused by name.
    """
    if queued.failures == 0 or queued.outcome is None:
        return RetryRule.SCHEDULE
    rule = RETRY_RULES[queued.outcome]
    if rule is RetryRule.HELD:
        raise ValueError(f"The queue holds a failure for {queued.artwork_id!r} whose fetch said {queued.outcome}.")
    return rule


#: How often a paused queue tries again when nothing wakes it. Freeing disk or
#: installing the binary is somebody at the machine, and a quarter of an hour is
#: soon enough after they have done it without polling a full disk every minute.
PAUSED_RETRY_SECONDS: Final[float] = 900.0

#: How long the queue sleeps with nothing due and nothing waking it. A pass then
#: runs anyway and logs, so a queue that died can be told from one with nothing
#: to do, and a work catalogued by another process is found within a day.
IDLE_SECONDS: Final[float] = 86_400.0

#: The shortest wait between passes, so a retry falling due a moment from now is
#: never a busy loop.
_MIN_WAIT_SECONDS: Final[float] = 1.0

#: How long the queue waits at most, after a pass that did not ask a work (its
#: plugin still owed another work an answer, or the pass held the plugin back),
#: before a pass looks again. Such a work is due by its clock, so without this
#: the shortest wait applied and the queue passed once a second for as long as
#: the plugin owed its answer, up to `DEADLINE_CEILING_SECONDS`. The owed call's
#: end wakes the queue (`StillAsking.when_answered`); this bounds what a lost
#: wake costs, and what a held-back plugin's next pass waits for. Five minutes:
#: at most twelve passes over the longest call a plugin may owe, against 3,600
#: at one a second, and a work at most five minutes late if the wake is lost.
NOT_ASKED_RECHECK_SECONDS: Final[float] = 300.0

#: What the queue's thread is called, in `journalctl` and in a stack dump, and
#: what a test looks for to say it was or was not started.
ACQUISITION_QUEUE_THREAD_NAME: Final[str] = "acquisition-queue"

#: The queue's key on the task board.
ACQUISITION_QUEUE_TASK: Final[str] = "acquisition_queue"

#: How long a shutdown waits for the work in hand. A tiled fetch can run for
#: half an hour, so this does not wait for one: the thread is a daemon, and the
#: line it logs says a fetch was abandoned rather than finished.
_SHUTDOWN_JOIN_SECONDS: Final[float] = 5.0


class Acquirer(Protocol):
    """What the queue needs of acquisition: `AcquisitionService.acquire`, its tile cache's sweep, and its art tree's files."""

    def acquire(self, artwork_id: str, *, source_id: str | None = None, better_only: bool = False) -> AcquisitionResult: ...

    def sweep_tile_cache(self, *, keep: Callable[[str], bool], now: datetime) -> TileCacheSweep: ...

    def on_disk(self, relative_path: str) -> bool: ...


class Preparer(Protocol):
    """What the queue needs of preparation: `PreparationService.prepare`."""

    def prepare(self, artwork_id: str, *, force: bool = False) -> PreparationResult: ...


class AcquisitionPhase(StrEnum):
    """Where one work stands in the queue."""

    #: Due now, waiting its turn.
    QUEUED = "queued"
    #: Being fetched, or prepared straight after its fetch, right now.
    FETCHING = "fetching"
    #: Failed, and waiting for its next try.
    FAILED = "failed"
    #: Failed `GIVE_UP_AFTER` times in a row; waits for Retry.
    GAVE_UP = "gave_up"
    #: Due now, and held back because the queue is paused.
    PAUSED = "paused"


@dataclass(frozen=True, slots=True)
class AcquisitionState:
    """One work's place in the queue, as a surface says it."""

    artwork_id: str
    phase: AcquisitionPhase
    #: Failures in a row so far, under the retry rule of the last one. Non-zero
    #: on a work queued again after one.
    failures: int = 0
    #: Why the last attempt failed (`failed`, `gave_up`, and a queued work that
    #: failed before), or why the queue is paused (`paused`).
    detail: str | None = None
    #: When a failed work will next be tried.
    next_try_at: datetime | None = None
    #: When the fetch in hand began (`fetching`).
    since: datetime | None = None
    #: The deployment fault the queue is paused on, by its exception's name (`paused`).
    condition: str | None = None
    #: What the last failed fetch said (`FetchOutcome`), when it said more than
    #: that it failed; null for a failure that was no fetch's or is unclassified.
    outcome: FetchOutcome | None = None
    #: The source plugin that answered it, by its name.
    plugin: str | None = None
    #: When the last failure was recorded; null when not recorded.
    failed_at: datetime | None = None
    #: What kind of failure the last one was, when it was the schedule's (`FailureKind`).
    failure_kind: FailureKind | None = None

    @property
    def remedy(self) -> str | None:
        """What an operator changes to end the pause this work waits on; None when there is none to name."""
        return None if self.condition is None else remedy_for(self.condition)


def failure_instant(state: AcquisitionState) -> datetime | None:
    """When this work's last fetch failed, or None when that is not known.

    **The queue's own record of it** (`failed_at`), which
    `AcquisitionQueue._record_failure` writes at every failure, the one it gives
    up on included, whatever the failure's outcome.

    **Read back from the retry schedule only for a row written before that
    column existed**, which holds none: `_record_failure` set its `next_try_at`
    to the failure's instant plus `RETRY_AFTER[failures - 1]`, so the instant is
    that less the same step. Here, beside the schedule it inverts, so a change
    to the schedule is made where its inverse is. Such a row given up on has no
    `next_try_at` either, so its instant is not known, and none is guessed.
    """
    if state.failed_at is not None:
        return state.failed_at
    if state.phase is not AcquisitionPhase.FAILED or state.next_try_at is None:
        return None
    if not 1 <= state.failures <= len(RETRY_AFTER):
        return None
    return state.next_try_at - RETRY_AFTER[state.failures - 1]


@dataclass(frozen=True, slots=True)
class QueuePause:
    """Why the queue is paused: a condition that is the deployment's, not any work's."""

    #: The exception's own type name, as `acquisition.deployment_fault` carries it.
    condition: str
    detail: str
    since: datetime

    @property
    def remedy(self) -> str | None:
        """What an operator changes to end it. None for an error nothing anticipated: the journal has that one."""
        return remedy_for(self.condition)


@dataclass(frozen=True, slots=True)
class QueuePassResult:
    """What one pass did."""

    #: Works due when the pass began.
    due: int = 0
    #: Fetched (or held already) and prepared.
    acquired: int = 0
    #: Failed and will be tried again.
    failed: int = 0
    #: Failed for the last time; the queue gave up on them.
    gave_up: int = 0
    #: Owed something and not due yet, or given up on.
    waiting: int = 0
    #: The pause the pass ended in, if it ended in one.
    paused: QueuePause | None = None


@dataclass(frozen=True, slots=True)
class QueueEntry:
    """One work the queue owes something, named for a person reading the queue.

    `state.detail` names the work by its title, never its id. `cause` is set for
    a work that failed or that the queue gave up on: why, in words that name no
    work, so every work that failed for the same reason shares it.
    """

    title: str
    state: AcquisitionState
    cause: str | None = None


@dataclass(frozen=True, slots=True)
class FailureCause:
    """Every work whose last try failed for one reason, in the order the queue holds them.

    The reason is `cause`, in words naming no work. A group whose fetches said
    one classified thing at one plugin carries both (`outcome`, `plugin`), and
    its words are that outcome's (`OUTCOME_CAUSES`), so the same cause worded
    two ways by two holders is one group. A group whose works failed on the
    schedule for one kind of reason at one plugin carries that kind and the
    plugin, if one read the source (`kind`, `plugin`), and its words are the
    kind's (`KIND_CAUSES`). Any other group, a failure recorded before kinds
    were, has none of them and is grouped by its own words.
    """

    cause: str
    entries: Sequence[QueueEntry]
    outcome: FetchOutcome | None = None
    plugin: str | None = None
    kind: FailureKind | None = None

    @property
    def failed(self) -> int:
        """How many will be tried again on their own."""
        return sum(1 for entry in self.entries if entry.state.phase is AcquisitionPhase.FAILED)

    @property
    def gave_up(self) -> int:
        """How many the queue gave up on, which wait for Retry."""
        return sum(1 for entry in self.entries if entry.state.phase is AcquisitionPhase.GAVE_UP)


@dataclass(frozen=True, slots=True)
class QueueListing:
    """What Activity › Queue shows of acquisition: the pause, if any, then every work owed.

    Split two ways for a surface, because thousands of works failing for one
    reason are one problem: `in_line` is every work still in line (queued,
    fetching, paused), and `causes` groups every work that failed or was given
    up on by its cause, the largest group first.
    """

    pause: QueuePause | None
    entries: Sequence[QueueEntry]

    @property
    def in_line(self) -> Sequence[QueueEntry]:
        return tuple(entry for entry in self.entries if entry.cause is None)

    @property
    def failing(self) -> int:
        """How many works failed or were given up on: every work the listing holds that is not in line."""
        return sum(1 for entry in self.entries if entry.cause is not None)

    @property
    def cause_count(self) -> int:
        """How many causes those works failed for: the number of groups `causes` lists."""
        return len({entry.cause for entry in self.entries if entry.cause is not None})

    @property
    def causes(self) -> Sequence[FailureCause]:
        grouped: dict[str, list[QueueEntry]] = {}
        for entry in self.entries:
            if entry.cause is not None:
                grouped.setdefault(entry.cause, []).append(entry)
        # Largest first; a tie keeps the order the queue holds the groups' first works in.
        ordered = sorted(grouped.items(), key=lambda item: -len(item[1]))
        return tuple(_group(cause, tuple(entries)) for cause, entries in ordered)


@dataclass(frozen=True, slots=True)
class RetryAllResult:
    """What retrying one cause's group did to its works: how many it put back in line, and why it refused the rest."""

    cause: str
    retried: int
    #: Each reason a work was not retried, naming no work, with how many it held back.
    refused: Mapping[str, int]


class _Paused(Exception):
    """Internal: an attempt met a deployment fault, and the pass stops."""

    def __init__(self, pause: QueuePause) -> None:
        super().__init__(pause.detail)
        self.pause = pause


class AcquisitionQueue:
    """Fetch, then prepare, every accepted work that holds no image, one at a time."""

    def __init__(
        self,
        store: CatalogueStore,
        catalogue: CatalogueService,
        acquisition: Acquirer,
        preparation: Preparer,
        *,
        clock: Callable[[], datetime] = ambient.now,
        loaded_at: datetime | None = None,
        museum_of: Callable[[str], str] = museum_name,
    ) -> None:
        self._store = store
        self._catalogue = catalogue
        self._acquisition = acquisition
        self._preparation = preparation
        self._clock = clock
        #: When this process loaded its source plugins: a work a plugin faulted
        #: on before it is due again (`RetryRule.NEXT_LOAD`). The queue is made
        #: once the plugins are loaded, so its making stands for their load.
        self._loaded_at = loaded_at if loaded_at is not None else clock()
        #: The museum a plugin is named by in a failure cause's sentence: the
        #: wiring hands in the one owner a surface's `museum` beside the cause
        #: quotes (`HealthService.museum_of`, from the plugin's own reading), so
        #: the sentence and the field cannot name one plugin two ways. The
        #: default, the latest load's names, is for a queue built by hand.
        self._museum_of = museum_of
        #: Set by `nudge`, so a waiting loop runs a pass now rather than later.
        self._wake = threading.Event()
        #: One pass at a time: a nudge arriving mid-pass runs the next one.
        self._pass_lock = threading.Lock()
        #: Guards the in-memory state below, which request threads read.
        self._state_lock = threading.Lock()
        self._fetching: tuple[str, datetime] | None = None
        self._pause: QueuePause | None = None
        #: Works a Retry asked for, in the order asked, taken before the rest.
        #: In memory only: after a restart a retried work simply waits its turn
        #: in acceptance order, which is the low-impact half of the ordering.
        self._front: list[str] = []
        #: Works to prepare again once the work in hand is done with them (`prepare_again`).
        self._again: set[str] = set()
        #: The works the last pass did not ask (`NotAskedThisPass`), each left
        #: exactly as it was: due by its clock, and not woken by it
        #: (`_seconds_until_due`). In memory only, as nothing about the work was
        #: learnt: a restart's first pass asks each again.
        self._not_asked: frozenset[str] = frozenset()

    # -- what a surface calls --------------------------------------------------

    def nudge(self) -> None:
        """Ask for a pass soon: a work was accepted or restored. Never blocks, never fetches."""
        self._wake.set()

    def retry(self, artwork_id: str, *, source_id: str | None = None, better_only: bool = False) -> AcquisitionState:
        """Forget a work's failures and put it at the front of the queue; fetch nothing here.

        Naming a source makes the next attempt fetch from it, even for a work
        that already holds an image: that is how a curator asks for a different
        or a complete scan. Without one, the next attempt finishes what is owed
        — a fetch for a work with no image, a preparation for one with, and for
        one whose standing row still owes a fetch from a named source, that fetch
        as it was asked for: a Retry in Activity names none, and would otherwise
        drop the scan it was pressed for.

        `better_only` asks for the named source's image as a better scan: it
        replaces the one held only if it comes back whole and bigger, and is
        asked for that way however many tries it takes.
        """
        if better_only and source_id is None:
            raise ValueError("A better scan is fetched from a source somebody named.")
        artwork = self._catalogue.get_artwork(artwork_id).artwork
        # Each refusal names the work by its title: it is read beside the Retry a
        # curator pressed, where an id says nothing.
        named = _quoted(artwork.title)
        if artwork.status is ArtworkStatus.ARCHIVED:
            raise ServiceError(f"{named} is archived; restore it and it will be fetched.")
        sources = {source.id for source in self._catalogue.list_sources(artwork_id)}
        if not sources:
            # Refused here rather than queued to fail an hour later: nothing a
            # retry schedule does can give a work a source, and the caller asking
            # is the one who can.
            raise ServiceError(f"{named} has no source to acquire from.")
        if source_id is not None and source_id not in sources:
            raise ServiceError(f"Source {source_id!r} does not belong to {named}.")
        with self._state_lock:
            if self._fetching is not None and self._fetching[0] == artwork_id:
                raise ServiceError(f"{named} is being fetched now; there is nothing to retry yet.")
            if source_id is None and self._store.get_original(artwork_id) is not None:
                standing = self._store.get_queued_acquisition(artwork_id)
                if standing is not None and standing.source_id in sources:
                    source_id, better_only = standing.source_id, standing.better_only
            self._store.set_queued_acquisition(
                QueuedAcquisition(artwork_id=artwork_id, source_id=source_id, better_only=better_only)
            )
            if artwork_id in self._front:
                self._front.remove(artwork_id)
            self._front.append(artwork_id)
        log.info(
            "acquisition of %s asked for again", artwork_id, extra={"event": "acquisition.queue_retry", "artwork_id": artwork_id}
        )
        self.nudge()
        return self.state_of([artwork_id])[artwork_id]

    def prepare_again(self, artwork_id: str) -> None:
        """Owe this work a preparation of the image it holds now, first in line, in place of whatever it was owed.

        For a work whose image changed by an act of the curator's own rather
        than by a fetch. Never refused: one being worked on at this moment is
        prepared again after, since what is in hand may have read the image
        there was before.
        """
        with self._state_lock:
            self._store.set_queued_acquisition(QueuedAcquisition(artwork_id=artwork_id))
            if self._fetching is not None and self._fetching[0] == artwork_id:
                self._again.add(artwork_id)
            if artwork_id in self._front:
                self._front.remove(artwork_id)
            self._front.append(artwork_id)
        self.nudge()

    def retry_cause(self, cause: str) -> RetryAllResult:
        """Retry every work whose last try failed for `cause`, as `listing().causes` words it.

        One call for the whole group, so a surface asks once however many works
        share the cause. Each work is retried as `retry` retries it, and a work
        `retry` refuses (no source, being fetched) is counted under its reason,
        in words naming no work, rather than ending the rest. A cause no work
        holds any more is refused by name: a group can empty between the
        listing that showed it and the press.
        """
        group = next((each for each in self.listing().causes if each.cause == cause), None)
        if group is None:
            raise ServiceError(
                "No work in the queue failed for that reason now; the queue may have tried them again since. "
                "Load the queue again to see where they stand."
            )
        retried = 0
        refused: dict[str, int] = {}
        for entry in group.entries:
            artwork_id = entry.state.artwork_id
            try:
                self.retry(artwork_id)
            except ServiceError as refusal:
                reason = _unnamed(str(refusal), artwork_id, entry.title)
                refused[reason] = refused.get(reason, 0) + 1
            else:
                retried += 1
        log.info(
            "%d works asked for again together, %d refused",
            retried,
            sum(refused.values()),
            extra={"event": "acquisition.queue_retry_cause", "retried": retried, "refused": sum(refused.values())},
        )
        return RetryAllResult(cause=cause, retried=retried, refused=refused)

    def _owe_preparation(self, artwork_id: str, *, original_gone: bool = False) -> bool:
        """Have a work that holds an image prepared on the next pass. Whether its row changed; under the state lock.

        A row is left as it is, so nothing here resets a failure count, but for one
        that owes a fetch from a named source. That one may wait days or have given
        up, with the work off every wall meanwhile, so it is made due: the attempt
        prepares the image held, and then asks for the one it names again. With
        `original_gone` there is no image held, and the source named is not the one
        that image came from, so the row is for that instead.
        """
        standing = self._store.get_queued_acquisition(artwork_id)
        if standing is None or (original_gone and standing.source_id is not None):
            owed = QueuedAcquisition(artwork_id=artwork_id)
        elif standing.source_id is not None:
            owed = QueuedAcquisition(artwork_id=artwork_id, source_id=standing.source_id, better_only=standing.better_only)
        else:
            return False
        if owed == standing:
            return False
        self._store.set_queued_acquisition(owed)
        return True

    def owe_presentation_masters(self) -> int:
        """Queue a preparation for every accepted work with no master made from its Original. Returns how many.

        Run at startup, so every work held before masters existed gets one, and
        so does a work whose Original was replaced while this process was down,
        and every work whose master was made by a rule since changed.
        `prepare` makes the master and keeps a mat the work may keep, so a work
        with one gets its master and nothing else; no mat is chosen and nothing
        is spent. A recorded master whose file is gone is not found here, since
        no query sees a file's absence: `owe_missing_files` looks at the disk for
        it. A work the queue already holds a row for is left to it (`_owe_preparation`).
        """
        queued = 0
        with self._state_lock:
            for artwork_id in self._store.works_owing_a_presentation_master(MASTER_RULE):
                queued += self._owe_preparation(artwork_id)
        log.info(
            "%d works queued to have a presentation master made",
            queued,
            extra={"event": "preparation.masters_queued", "queued": queued},
        )
        if queued:
            self.nudge()
        return queued

    def owe_palettes(self) -> int:
        """Queue a preparation for every accepted work with a master and no palette read by today's rule. Returns how many.

        Run at startup, so every work prepared before palettes were read gets
        one, and so does every work when the rule changes. `prepare` reads it
        from the master it finds, and a work with a mat it may keep has nothing
        else done and nothing spent; one with none was queued for its mat by
        `owe_mats_over_the_floor` already. A work the queue already holds a row
        for is left to it (`_owe_preparation`).
        """
        queued = 0
        with self._state_lock:
            for artwork_id in self._store.works_owing_a_palette(PALETTE_RULE):
                queued += self._owe_preparation(artwork_id)
        log.info(
            "%d works queued to have their palette read",
            queued,
            extra={"event": "preparation.palettes_queued", "queued": queued},
        )
        if queued:
            self.nudge()
        return queued

    def owe_missing_files(self) -> int:
        """Queue every accepted work whose Original's or current master's file is missing from disk. Returns how many.

        Run at startup, so a catalogue restored without its image tree heals
        rather than leaving every work off every wall: a missing Original is
        fetched again from its source (`_attempt`), and a missing master is
        made again by `prepare`. The rows are kept: the size and hash they hold
        stand until a new image replaces them, and if the tree comes back the
        work needs nothing. A work the queue already holds a row for is left to
        it (`_owe_preparation`); its next attempt finds the file gone the same way. One stat per file, a few thousand at most.
        """
        originals = masters = 0
        with self._state_lock:
            for held in self._store.files_of_accepted_works(MASTER_RULE):
                original_gone = not self._acquisition.on_disk(held.original_path)
                master_gone = held.master_path is not None and not self._acquisition.on_disk(held.master_path)
                if not (original_gone or master_gone):
                    continue
                if not self._owe_preparation(held.artwork_id, original_gone=original_gone):
                    continue
                if original_gone:
                    originals += 1
                else:
                    masters += 1
        log.info(
            "%d works queued to fetch their missing original, and %d to make their missing master",
            originals,
            masters,
            extra={"event": "acquisition.missing_files_queued", "originals": originals, "masters": masters},
        )
        if originals or masters:
            self.nudge()
        return originals + masters

    def sweep_tile_cache(self) -> TileCacheSweep:
        """Remove the cached tiles of every source this queue will not fetch from again on its own. Returns the tally.

        Tiles are worth their disk only while a fetch could resume from them.
        Kept: the tiles of each source an automatic retry will fetch from (a
        work holding no image, or one a Retry named a source for, that the
        queue has not given up on or settled), and of the source a work's
        partial image came from, which a curator's Retry can finish. Removed:
        a source no accepted work has (rejected, archived, or gone), a work
        holding its complete image (the other sources' too), and a work the
        queue gave up on or settled, whose next fetch waits on a person. And
        anything unchanged for a week, kept or not (`TILE_CACHE_MAX_AGE`),
        which outlasts the schedule's last retry: a Retry after that pays a
        whole download.

        Every source of a work due a fetch is kept, not only the one the fetch
        will choose, so this never restates which source that is
        (`AcquisitionService._select_source`); a source not chosen has tiles
        only if it was fetched from before, and the week removes them.

        Run at startup and after each pass, both on the thread that fetches or
        before it starts, so no fetch is writing tiles while they are judged.
        """
        now = self._clock()
        with self._store.reading():
            fetching = {
                work.artwork_id: None if work.queued is None else work.queued.source_id
                for work in self._store.works_to_acquire()
                if (not work.holds_original or (work.queued is not None and work.queued.source_id is not None))
                and self._wait(work.queued, now, work.wikidata_qid) is not _Wait.GIVEN_UP
            }
            sources = self._store.sources_of_accepted_works()
        keep = {
            source.source_id
            for source in sources
            if source.holds_partial or (source.artwork_id in fetching and fetching[source.artwork_id] in (None, source.source_id))
        }
        swept = self._acquisition.sweep_tile_cache(keep=keep.__contains__, now=now)
        log.info(
            "the tile cache kept %d sources' tiles (%d bytes) and removed %d (%d bytes)",
            swept.kept,
            swept.kept_bytes,
            swept.removed,
            swept.removed_bytes,
            extra={
                "event": "acquisition.tile_cache_swept",
                "kept": swept.kept,
                "kept_bytes": swept.kept_bytes,
                "removed": swept.removed,
                "removed_bytes": swept.removed_bytes,
                "unremovable": swept.unremovable,
            },
        )
        return swept

    def owe_mats_over_the_floor(self) -> int:
        """Queue a preparation for every prepared work with no mat it may keep. Returns how many.

        Run at startup, so mats that predate the floor (all of them carried from
        2024) are chosen again without anyone asking for each, and so is the mat
        of a prepared work with no mat at all, which is what a fresh seed leaves
        for a 2024 colour below the floor. Prepared means holding a presentation
        master; a work with none is queued by `owe_presentation_masters`, and
        its preparation chooses the mat too. `prepare` does the choosing, and the
        new colour reaches each wall's feed. Each one is a paid model call, and
        the count is in the journal. A work the queue already holds a row for is
        left to it (`_owe_preparation`).

        `CatalogueService.record_mat_color` refuses a colour below the floor, so
        once these are chosen this finds nothing on later starts.
        """
        queued = 0
        with self._state_lock:
            for artwork_id, hex_rgb in self._store.current_mats_of_works_with_a_master():
                owed = hex_rgb is None or below_the_floor(hex_rgb)
                queued += owed and self._owe_preparation(artwork_id)
        log.info(
            "%d works queued to have a mat chosen: none, or one below the floor of L* %g",
            queued,
            MAT_LIGHTNESS_FLOOR,
            extra={"event": "preparation.mat_rechoice_queued", "queued": queued, "floor": MAT_LIGHTNESS_FLOOR},
        )
        if queued:
            self.nudge()
        return queued

    @property
    def pause(self) -> QueuePause | None:
        """Why the queue is paused, or None while it is not."""
        with self._state_lock:
            return self._pause

    def state_of(self, artwork_ids: Sequence[str]) -> Mapping[str, AcquisitionState]:
        """Where each of these works stands, for those the queue owes something.

        A work that holds its image and owes nothing, an archived work, and an
        id the catalogue does not hold are absent from the answer rather than
        given a state of their own: the queue has nothing to say about them.
        """
        with self._state_lock:
            fetching, pause = self._fetching, self._pause
        now = self._clock()
        states: dict[str, AcquisitionState] = {}
        with self._store.reading():
            for artwork_id in artwork_ids:
                artwork = self._store.get_artwork(artwork_id)
                if artwork is None or artwork.status is not ArtworkStatus.ACCEPTED:
                    continue
                queued = self._store.get_queued_acquisition(artwork_id)
                if queued is None and self._store.get_original(artwork_id) is not None:
                    continue
                states[artwork_id] = _state(
                    artwork_id, queued, fetching=fetching, pause=pause, wait=self._wait(queued, now, artwork.wikidata_qid)
                )
        return states

    def listing(self) -> QueueListing:
        """Everything the queue owes, in the order it will be tried, and why it is paused if it is.

        The work being fetched leads, then a Retry's works, then oldest
        acceptance; works given up on and works waiting for a retry follow in
        the same order, since each still holds its place.
        """
        with self._state_lock:
            fetching, pause = self._fetching, self._pause
        now = self._clock()
        entries = []
        # Each plugin's museum asked once per listing: the owner the wiring
        # hands in reads every plugin's state to name one, and a listing can
        # hold thousands of failures at a handful of plugins.
        museums: dict[str, str] = {}

        def museum_of(plugin: str) -> str:
            if plugin not in museums:
                museums[plugin] = self._museum_of(plugin)
            return museums[plugin]

        # Each state from the row `works_to_acquire` already read, rather than
        # through `state_of`, which reads it again: the listing is every work
        # owed, and at thousands of them the second read per work is most of
        # the answer's time. The works it selects are the ones `state_of`
        # answers for: accepted, and holding no image or holding a queue row.
        with self._store.reading():
            works = self._in_turn(list(self._store.works_to_acquire()))
            if fetching is not None:
                works.sort(key=lambda work: work.artwork_id != fetching[0])
            for work in works:
                artwork = self._store.get_artwork(work.artwork_id)
                if artwork is None:
                    continue
                state = _state(
                    work.artwork_id,
                    work.queued,
                    fetching=fetching,
                    pause=pause,
                    wait=self._wait(work.queued, now, artwork.wikidata_qid),
                )
                entries.append(_entry(artwork.title, state, museum_of))
        return QueueListing(pause=pause, entries=tuple(entries))

    def failed_states(self) -> tuple[AcquisitionState, ...]:
        """Every work the queue holds as failed or given up on, as its state, reading no work's title.

        **The works `listing()` lists under a cause, and nothing else**: the same
        rows, through the same `_wait` and `_state`, so the health count and
        Activity › Queue's "Failed (N)" cannot disagree
        (`test_failed_fetches.py` holds the two alike). What it leaves out is
        what the count never reads: each work's title, and the reason reworded
        around it, so `detail` is the holder's words as recorded. It reads
        `works_to_acquire()` once, which already carries each work's Wikidata
        item for a settled row, and no work a second time: at 2,000 failed
        works the listing's per-work reads were most of `GET /api/health`'s time.
        """
        with self._state_lock:
            fetching, pause = self._fetching, self._pause
        now = self._clock()
        found = []
        with self._store.reading():
            for work in self._store.works_to_acquire():
                if work.queued is None or not work.queued.failures:
                    # Never failed: in line, whatever else it is.
                    continue
                state = _state(
                    work.artwork_id,
                    work.queued,
                    fetching=fetching,
                    pause=pause,
                    wait=self._wait(work.queued, now, work.wikidata_qid),
                )
                if state.phase in (AcquisitionPhase.FAILED, AcquisitionPhase.GAVE_UP):
                    found.append(state)
        return tuple(found)

    # -- the worker ------------------------------------------------------------

    def wait_for_work(self) -> None:
        """Wait until nudged, or until the next thing falls due, whichever is sooner.

        A paused queue waits at most `PAUSED_RETRY_SECONDS`; otherwise the wait
        ends when the earliest failed work's next try falls due, and at most
        after `IDLE_SECONDS`. The nudge is cleared on the way out, as the topic
        sweep's is: one landing after that wakes the pass after.
        """
        self._wake.wait(self._seconds_until_due())
        self._wake.clear()

    def note_error(self, exc: Exception) -> None:
        """Pause on an error a pass did not expect, so the loop that caught it does not spin.

        The work in hand is due again at once, so a loop that went straight back
        to it would raise the same error as fast as it could log it. As a pause it
        is tried every 15 minutes, and Activity says why, as it does for a full disk.
        """
        self._enter_pause(QueuePause(condition=type(exc).__name__, detail=str(exc) or repr(exc), since=self._clock()))

    def run(self, *, stop: threading.Event | None = None) -> QueuePassResult:
        """Work through every due work, one at a time. Safe to call at any time, any number of times.

        `stop` is checked between works, so a shutdown ends the pass after the
        work in hand rather than after the whole backlog.
        """
        with self._pass_lock:
            candidates = self._store.works_to_acquire()
            now = self._clock()
            # Each work's item from the list itself, as `failed_states` takes it:
            # a settled row costs no read of its own to learn it is not due.
            due = self._in_turn([work for work in candidates if self._wait(work.queued, now, work.wikidata_qid) is _Wait.DUE])
            acquired = failed = gave_up = 0
            paused: QueuePause | None = None
            not_asked: set[str] = set()
            # One pass for the plugins (`one_pass`): after three could-not-be-asked
            # answers in a row from one plugin, the rest of this pass does not ask
            # it, and each work it would have read is left exactly as it was.
            with one_pass():
                for work in due:
                    if stop is not None and stop.is_set():
                        break
                    try:
                        outcome = self._attempt(work)
                    except _Paused as halted:
                        paused = halted.pause
                        break
                    except NotAskedThisPass as refused:
                        # Nothing was asked, so nothing is counted or recorded, and
                        # the empty row `_attempt` writes first for a work that had
                        # none goes too: the work is left exactly as it was.
                        if work.queued is None and self._store.get_queued_acquisition(work.artwork_id) == QueuedAcquisition(
                            artwork_id=work.artwork_id
                        ):
                            self._store.remove_queued_acquisition(work.artwork_id)
                        # Asked again when the plugin's owed call ends, which
                        # wakes the queue, and at most after the recheck either way.
                        not_asked.add(work.artwork_id)
                        if isinstance(refused, StillAsking):
                            refused.when_answered(self.nudge)
                        continue
                    if outcome is _Outcome.DONE:
                        acquired += 1
                    elif outcome is _Outcome.FAILED:
                        failed += 1
                    else:
                        gave_up += 1
            with self._state_lock:
                self._not_asked = frozenset(not_asked)
            if paused is None:
                # Every attempt got past the deployment's checks, or nothing was
                # due for a pause to hold back: either way it is over.
                self._leave_pause()
            result = QueuePassResult(
                due=len(due),
                acquired=acquired,
                failed=failed,
                gave_up=gave_up,
                waiting=len(candidates) - len(due),
                paused=paused,
            )
        # At INFO on every pass, including one with nothing due, for the topic
        # sweep's reason: a periodic job that logs only when it acts cannot be told from
        # one that died.
        log.info(
            "acquisition queue pass",
            extra={
                "event": "acquisition.queue_pass",
                "due": result.due,
                "acquired": result.acquired,
                "failed": result.failed,
                "gave_up": result.gave_up,
                "waiting": result.waiting,
                "paused": None if result.paused is None else result.paused.condition,
            },
        )
        return result

    # -- one work --------------------------------------------------------------

    def _attempt(self, work: WorkToAcquire) -> _Outcome:
        artwork_id = work.artwork_id
        # Read again rather than taken from the pass's list: a Retry made while
        # an earlier work was being fetched has reset this row since. Read under
        # the lock `retry` writes under, and marked as fetching in the same
        # breath, so a Retry lands either before the read (and is used) or after
        # the mark (and is refused) — never between, where this attempt would
        # overwrite the reset or delete a named source on success.
        with self._state_lock:
            queued = self._store.get_queued_acquisition(artwork_id)
            entry = queued or QueuedAcquisition(artwork_id=artwork_id)
            if queued is None:
                # Written before anything is fetched, so a process that dies between
                # the fetch and the preparation leaves a row saying the preparation is
                # owed, and the next start finishes it instead of leaving the work
                # off the wall.
                self._store.set_queued_acquisition(entry)
            self._fetching = (artwork_id, self._clock())
            if artwork_id in self._front:
                self._front.remove(artwork_id)
        try:
            try:
                if work.holds_original and entry.source_id is not None:
                    self._prepare_what_is_held(artwork_id)
                entry, failure = self._fetch_if_owed(work, entry)
                if failure is not None:
                    detail, outcome, plugin, kind = failure
                    return self._record_failure(entry, detail, outcome, plugin, kind=kind)
                try:
                    self._preparation.prepare(artwork_id)
                except ServiceError as exc:
                    return self._record_failure(
                        entry, f"the image was fetched but could not be prepared: {exc}", kind=FailureKind.NOT_PREPARED
                    )
            # What the pass decides rather than this work: a pause, and a pass that
            # held the work's plugin back (`run` leaves that work exactly as it was).
            except _Paused, NotAskedThisPass:
                raise
            except (
                Exception
            ) as exc:  # prawduct:allow prawduct/broad-except -- one work's surprise must not hold every work behind it
                if _is_host_fault(exc):
                    # The host's, not this work's: a full or read-only disk and a
                    # database that cannot be written fail every work in turn, and
                    # counting each against its own work would give all of them up
                    # in about four days. Paused instead, as `NotEnoughSpace` is
                    # before a fetch, with the work still first in line and its
                    # failure count as it was.
                    pause = QueuePause(condition=_host_condition(exc), detail=str(exc) or repr(exc), since=self._clock())
                    log.exception(
                        "acquiring %s hit a fault of the host's, so the queue pauses and the work is not counted: %s",
                        artwork_id,
                        pause.detail,
                        extra={"event": "acquisition.queue_host_fault", "artwork_id": artwork_id, "condition": pause.condition},
                    )
                    self._enter_pause(pause)
                    raise _Paused(pause) from exc
                # Counted against this work rather than pausing the queue: a
                # pause leaves the work first in line, so an error peculiar to it
                # would be met again on every pass and nothing behind it would
                # ever be fetched. A fault that is the host's is not this: it is
                # paused on above, before it can be counted.
                log.exception(
                    "acquiring %s raised an error nothing expected; it counts as a failure of that work",
                    artwork_id,
                    extra={"event": "acquisition.queue_unexpected", "artwork_id": artwork_id},
                )
                return self._record_failure(
                    entry, f"an unexpected error: {type(exc).__name__}: {exc}", kind=FailureKind.UNEXPECTED
                )
            self._store.remove_queued_acquisition(artwork_id)
            return _Outcome.DONE
        finally:
            with self._state_lock:
                self._fetching = None
                if artwork_id in self._again:
                    # Asked for while this attempt was under way, which may have
                    # read the image there was before: owed once more, whatever
                    # this attempt came to.
                    self._again.remove(artwork_id)
                    self._store.set_queued_acquisition(QueuedAcquisition(artwork_id=artwork_id))

    def _prepare_what_is_held(self, artwork_id: str) -> None:
        """Make the held image ready before another is asked for, which may be a long time coming or never come.

        Naming a source replaces the work's row, and with it a preparation that row
        still owed (an image just gone back to), without which no wall may show
        the work. It costs nothing where nothing is owed. What stops it does not
        stop the fetch, which may be what puts it right.
        """
        try:
            self._preparation.prepare(artwork_id)
        except ServiceError as exc:
            log.warning(
                "the image %s holds could not be prepared before another is fetched: %s",
                artwork_id,
                exc,
                extra={"event": "acquisition.queue_held_unprepared", "artwork_id": artwork_id},
            )

    def _fetch_if_owed(
        self, work: WorkToAcquire, entry: QueuedAcquisition
    ) -> tuple[QueuedAcquisition, tuple[str, FetchOutcome | None, str | None, FailureKind | None] | None]:
        """Fetch the work's image when this attempt owes one; the row as it stands after, and why the fetch failed if it did.

        Owed when the work holds no image, when a Retry named a source, and
        when the Original's row outlived its file (a restore without the image
        tree, a tree deleted by hand): preparation cannot start from a file
        that is not there. That one is fetched from the source the Original
        came from, and its row is kept, so its size and hash stand until the
        new image replaces them.
        """
        if not work.holds_original or entry.source_id is not None:
            failure = self._fetch(entry)
            if failure is None and entry.source_id is not None:
                # Fetched from the source that was named, so the next attempt,
                # if preparation fails, must not fetch again.
                entry = replace(entry, source_id=None, better_only=False)
                self._store.set_queued_acquisition(entry)
            return entry, failure
        if (refetch_from := self._source_of_a_missing_original(work.artwork_id)) is not None:
            return entry, self._fetch(replace(entry, source_id=refetch_from))
        return entry, None

    def _source_of_a_missing_original(self, artwork_id: str) -> str | None:
        """The source a work's Original came from, when the row names a file that is not on disk; None otherwise."""
        original = self._store.get_original(artwork_id)
        if original is None or self._acquisition.on_disk(original.relative_path):
            return None
        return original.source_id

    def _fetch(self, entry: QueuedAcquisition) -> tuple[str, FetchOutcome | None, str | None, FailureKind | None] | None:
        """Fetch the work's image; why it failed, what the fetch said, which plugin said it and its kind, or None once held."""
        try:
            result = self._acquisition.acquire(entry.artwork_id, source_id=entry.source_id, better_only=entry.better_only)
        except DEPLOYMENT_FAULTS as exc:
            pause = QueuePause(condition=type(exc).__name__, detail=str(exc), since=self._clock())
            self._enter_pause(pause)
            raise _Paused(pause) from exc
        except ServiceError as exc:
            # A refusal about this work — no source, several and none primary, a
            # named source that went away — which a curator can act on. No
            # fetch was made, so no outcome classifies it: the schedule's, under
            # the refusal's kind when it names one.
            return str(exc), None, None, exc.kind if isinstance(exc, SourceRefused) else None
        if result.outcome is AcquisitionOutcome.FAILED:
            return result.detail, result.fetch_outcome, result.plugin, result.failure_kind
        # Acquired, partial, or kept-held: every one leaves the work holding an
        # image, and a partial is one the owner chose to show rather than retry.
        return None

    def _record_failure(
        self,
        entry: QueuedAcquisition,
        detail: str,
        outcome: FetchOutcome | None = None,
        plugin: str | None = None,
        *,
        kind: FailureKind | None = None,
    ) -> _Outcome:
        """Count one failure against the work, and say when it is tried again, by its outcome's rule.

        `failed_at` is written on every one, the one given up on included,
        because "when did it last fail" is what the schedule's clearing of
        `next_try_at` on giving up would otherwise lose.

        **`failures` counts the failures in a row under one rule.** One under
        another rule than the last starts the count again at one, because the
        schedule's give-up and its `RETRY_AFTER` step read that count, and the
        rules that never give up (`NEXT_PASS`, `NEXT_LOAD`, `SETTLED`) are not
        the schedule's to count: four passes with a museum down, then one
        transient error, is the schedule's first failure, not its fifth. A row
        an older release wrote reads the same way, by the outcome it carries, so
        none is rewritten; one it already gave up on by a count so inflated
        stays given up until a Retry, since nothing recorded tells it apart. The
        cost: failures that alternate between a rule that never gives up and
        the schedule are never given up, each scheduled one retried after the
        schedule's first wait (`RETRY_AFTER[0]`).
        """
        now = self._clock()
        # The kind only beside an outcome the schedule retries: a classified
        # outcome is its own group, and a kind beside it would be a second
        # grouping that could disagree with the first.
        scheduled = outcome is None or RETRY_RULES[outcome] is RetryRule.SCHEDULE
        failed = replace(
            entry,
            detail=detail,
            outcome=outcome,
            plugin=plugin,
            failed_at=now,
            settled_qid=None,
            failure_kind=kind if scheduled else None,
        )
        under_another_rule = entry.failures > 0 and retry_rule(entry) is not retry_rule(replace(failed, failures=1))
        failures = 1 if under_another_rule else entry.failures + 1
        failed = replace(failed, failures=failures)
        rule = retry_rule(failed)
        next_try_at = None
        if rule is RetryRule.SCHEDULE:
            gave_up = failures >= GIVE_UP_AFTER
            next_try_at = None if gave_up else now + RETRY_AFTER[failures - 1]
        else:
            # Never given up by count: the next pass, the next load and the item's
            # change are what bring these back, not the schedule.
            gave_up = rule is RetryRule.SETTLED
            if gave_up:
                failed = replace(failed, settled_qid=self._qid_of(entry.artwork_id))
        self._store.set_queued_acquisition(replace(failed, next_try_at=next_try_at))
        said = None if outcome is None else str(outcome)
        if gave_up:
            log.warning(
                "gave up acquiring %s after %d failures; it waits for Retry: %s",
                entry.artwork_id,
                failures,
                detail,
                extra={
                    "event": "acquisition.queue_gave_up",
                    "artwork_id": entry.artwork_id,
                    "failures": failures,
                    "outcome": said,
                    "failure_kind": None if failed.failure_kind is None else str(failed.failure_kind),
                    "rule": str(rule),
                },
            )
            return _Outcome.GAVE_UP
        log.info(
            "acquiring %s failed (%d of %d); next try at %s: %s",
            entry.artwork_id,
            failures,
            GIVE_UP_AFTER,
            next_try_at.isoformat() if next_try_at else str(rule),
            detail,
            extra={
                "event": "acquisition.queue_failed",
                "artwork_id": entry.artwork_id,
                "failures": failures,
                "outcome": said,
                "failure_kind": None if failed.failure_kind is None else str(failed.failure_kind),
                "rule": str(rule),
            },
        )
        return _Outcome.FAILED

    def _qid_of(self, artwork_id: str) -> str | None:
        artwork = self._store.get_artwork(artwork_id)
        return None if artwork is None else artwork.wikidata_qid

    def _wait(self, queued: QueuedAcquisition | None, now: datetime, qid: str | None) -> _Wait:
        """Whether a work is tried on this pass, waits, or waits for Retry: its outcome's rule, applied (`_standing`)."""
        return self._standing(queued, now, qid)[0]

    def _standing(self, queued: QueuedAcquisition | None, now: datetime, qid: str | None) -> tuple[_Wait, datetime | None]:
        """Where a work stands against its outcome's rule, and when a clock next makes it due: the queue's one statement of both.

        `qid` is the work's Wikidata item as the caller read it, for the item a
        settled work is compared against; every caller has read it already
        (`WorkToAcquire.wikidata_qid`, or the work itself), so nothing here reads
        a work. The time is the schedule's `next_try_at`, while the schedule has
        not given up, which is what `wait_for_work` sleeps until; every other
        rule falls due by an event no clock marks (a pass, a load of the
        plugins, a Retry, another item), and has none.
        """
        if queued is None:
            return _Wait.DUE, None
        rule = retry_rule(queued)
        if rule is RetryRule.NEXT_PASS:
            return _Wait.DUE, None
        if rule is RetryRule.NEXT_LOAD:
            # A fault recorded under this load waits for the next; one recorded
            # under an earlier load (or not recorded when) is due now.
            due = queued.failed_at is None or queued.failed_at < self._loaded_at
            return (_Wait.DUE if due else _Wait.LATER), None
        if rule is RetryRule.SETTLED:
            return (_Wait.DUE if qid != queued.settled_qid else _Wait.GIVEN_UP), None
        if queued.failures >= GIVE_UP_AFTER:
            return _Wait.GIVEN_UP, None
        due = queued.next_try_at is None or queued.next_try_at <= now
        return (_Wait.DUE if due else _Wait.LATER), queued.next_try_at

    # -- the pause and the order -----------------------------------------------

    def _enter_pause(self, pause: QueuePause) -> None:
        with self._state_lock:
            previous, self._pause = self._pause, pause
        if previous is None or previous.condition != pause.condition:
            # Once per condition rather than once per pass: the pass line carries
            # `paused` every time, and this is the line that says why.
            log.warning(
                "the acquisition queue is paused: %s",
                pause.detail,
                extra={"event": "acquisition.queue_paused", "condition": pause.condition},
            )

    def _leave_pause(self) -> None:
        with self._state_lock:
            self._pause = None

    def _in_turn(self, due: list[WorkToAcquire]) -> list[WorkToAcquire]:
        """The due works in the order they are tried: a Retry first, then oldest acceptance."""
        with self._state_lock:
            front = list(self._front)
        rank = {artwork_id: position for position, artwork_id in enumerate(front)}
        return sorted(due, key=lambda work: rank.get(work.artwork_id, len(rank)))

    def _seconds_until_due(self) -> float:
        """How long `wait_for_work` sleeps: a paused queue's interval, or until a clock next makes a work due (`_standing`).

        A work the last pass did not ask is due by its clock and no pass can ask
        it until its plugin answers, so its clock is not read: the owed call's
        end wakes the queue, and `NOT_ASKED_RECHECK_SECONDS` bounds the wait.
        """
        if self.pause is not None:
            return PAUSED_RETRY_SECONDS
        now = self._clock()
        with self._state_lock:
            not_asked = self._not_asked
        upcoming = [
            at
            for work in self._store.works_to_acquire()
            if work.artwork_id not in not_asked and (at := self._standing(work.queued, now, work.wikidata_qid)[1]) is not None
        ]
        if not_asked:
            upcoming.append(now + timedelta(seconds=NOT_ASKED_RECHECK_SECONDS))
        if not upcoming:
            return IDLE_SECONDS
        return min(IDLE_SECONDS, max(_MIN_WAIT_SECONDS, (min(upcoming) - now).total_seconds()))


#: The `errno`s of an `OSError` that is the host's rather than a work's: the disk
#: is full, or has been remounted read-only (`atomic.DISK_FAULT_ERRNOS`, the set
#: the writers let through for this). Anything else an `OSError` says (a missing
#: file, a refused permission) is about the path of one work.
_HOST_ERRNOS: Final[frozenset[int]] = atomic.DISK_FAULT_ERRNOS


def _is_host_fault(exc: Exception) -> bool:
    """Whether `exc` would fail every work in turn, so it pauses the queue instead of counting against one.

    A full or read-only disk, or a database the store reports as a `StorageFault`
    (locked, unable to open, disk I/O). Not every `OSError`: most are about one
    work's file.

    A locked database is in the pause too, though it is usually brief: it is
    the host's contention and no work's doing, so counting it would push the work
    in hand an hour back and a step towards being given up, where the pause costs
    the queue at most a quarter of an hour and ends on the next wake.
    """
    if isinstance(exc, StorageFault):
        return True
    return isinstance(exc, OSError) and exc.errno in _HOST_ERRNOS


def _host_condition(exc: Exception) -> str:
    """The name a host fault's pause carries, which is how `DEPLOYMENT_REMEDIES` finds its remedy.

    A disk's fault by its `errno` (`ENOSPC`, `EROFS`), not its type: `OSError`
    by name is also what `note_error` records for a surprise, which has no
    remedy to give. A database's by its type, `StorageFault`.
    """
    if isinstance(exc, OSError) and exc.errno is not None:
        return errno.errorcode[exc.errno]
    return type(exc).__name__


#: What a failed work's cause is when its row recorded none, which no path
#: writes today; said rather than grouped under an empty heading.
_NO_REASON: Final[str] = "No reason was recorded."


def _quoted(title: str) -> str:
    return f"\u201c{title}\u201d"


def _renamed(text: str, artwork_id: str, title: str, *, first: str, rest: str) -> str:
    """`text` with every way a recorded reason names this work replaced: `first` where it opens the text, else `rest`.

    The ways are the id as a refusal quotes it, with or without "Artwork"
    before it, and the title as `retry` quotes it; the longest first, so
    "Artwork 'x'" goes whole rather than leaving "Artwork" behind. Plain
    string replacement, not a pattern: a listing renames every work it owes,
    and compiling a pattern per work was most of its time at thousands.
    """
    quoted_id = repr(artwork_id)
    for form in (f"Artwork {quoted_id}", f"artwork {quoted_id}", quoted_id, _quoted(title)):
        if text.startswith(form):
            text = first + text[len(form) :]
        text = text.replace(form, rest)
    return text


def _named(text: str, artwork_id: str, title: str) -> str:
    """A reason with the work named by its title, never its id: what a curator reads beside the title."""
    return _renamed(text, artwork_id, title, first=_quoted(title), rest=_quoted(title))


def _unnamed(text: str, artwork_id: str, title: str) -> str:
    """A reason naming no work, so every work that failed for it shares the words.

    "Artwork 'x' has no source to acquire from." is one cause across a thousand
    works only once the id is gone. At the start of the text it is "The work",
    elsewhere "the work".
    """
    return _renamed(text, artwork_id, title, first="The work", rest="the work")


def _entry(title: str, state: AcquisitionState, museum_of: Callable[[str], str]) -> QueueEntry:
    """One work's place, named by its title, with its cause when it failed or was given up on.

    A classified fetch's cause is its outcome's words at its plugin
    (`OUTCOME_CAUSES`), whatever the holder's own words were, so one cause is
    one group however each holder phrased it; a scheduled failure's is its
    kind's words at its plugin (`KIND_CAUSES`); a failure recorded before kinds
    were keeps its own words, with the work's name taken out. The plugin's
    museum is `museum_of`'s: the queue's own (`AcquisitionQueue._museum_of`).
    """
    artwork_id = state.artwork_id
    cause = None
    if state.phase in (AcquisitionPhase.FAILED, AcquisitionPhase.GAVE_UP):
        if state.outcome is not None and state.outcome in OUTCOME_CAUSES:
            cause = OUTCOME_CAUSES[state.outcome].format(museum=museum_of(state.plugin or "unnamed"))
        elif state.failure_kind is not None:
            source = _NO_PLUGIN_SOURCE if state.plugin is None else museum_of(state.plugin)
            cause = f"{KIND_CAUSES[state.failure_kind].format(source=source)} {SCHEDULE_WORDS}"
        else:
            cause = _unnamed(state.detail, artwork_id, title) if state.detail else _NO_REASON
    detail = None if state.detail is None else _named(state.detail, artwork_id, title)
    return QueueEntry(title=title, state=replace(state, detail=detail), cause=cause)


def _group(cause: str, entries: tuple[QueueEntry, ...]) -> FailureCause:
    """One cause's works, with the outcome and plugin its words are, when they are an outcome's."""
    first = entries[0].state
    if first.outcome is not None and first.outcome in OUTCOME_CAUSES:
        return FailureCause(cause=cause, entries=entries, outcome=first.outcome, plugin=first.plugin)
    if first.failure_kind is not None:
        return FailureCause(cause=cause, entries=entries, plugin=first.plugin, kind=first.failure_kind)
    return FailureCause(cause=cause, entries=entries)


class _Outcome(StrEnum):
    DONE = "done"
    FAILED = "failed"
    GAVE_UP = "gave_up"


class _Wait(StrEnum):
    """Where a work stands against its retry rule (`AcquisitionQueue._wait`)."""

    #: Tried on this pass.
    DUE = "due"
    #: Failed, and waits: for its next try, or for Arrt's next load of its plugins.
    LATER = "later"
    #: Waits for Retry: given up on by the schedule, or settled by what its holder said.
    GIVEN_UP = "given_up"


def _state(
    artwork_id: str,
    queued: QueuedAcquisition | None,
    *,
    fetching: tuple[str, datetime] | None,
    pause: QueuePause | None,
    wait: _Wait,
) -> AcquisitionState:
    failures = 0 if queued is None else queued.failures
    detail = None if queued is None else queued.detail
    if fetching is not None and fetching[0] == artwork_id:
        return AcquisitionState(artwork_id, AcquisitionPhase.FETCHING, failures=failures, since=fetching[1])
    if queued is not None and failures:
        failed = AcquisitionState(
            artwork_id,
            AcquisitionPhase.FAILED,
            failures=failures,
            detail=detail,
            outcome=queued.outcome,
            plugin=queued.plugin,
            failed_at=queued.failed_at,
            failure_kind=queued.failure_kind,
        )
        if wait is _Wait.GIVEN_UP:
            return replace(failed, phase=AcquisitionPhase.GAVE_UP)
        if wait is _Wait.LATER:
            return replace(failed, next_try_at=queued.next_try_at)
        if retry_rule(queued) is RetryRule.NEXT_PASS:
            # Due, and failed: listed under its cause until the next pass takes
            # it, never as if it were in line for the first time.
            return failed
    if pause is not None:
        return AcquisitionState(
            artwork_id, AcquisitionPhase.PAUSED, failures=failures, detail=pause.detail, condition=pause.condition
        )
    return AcquisitionState(artwork_id, AcquisitionPhase.QUEUED, failures=failures, detail=detail)


def run_acquisition_queue(
    queue: AcquisitionQueue,
    *,
    stop: threading.Event,
    after_pass: Callable[[], None] = lambda: None,
    board: periodic.Board | None = None,
) -> None:
    """Run a pass at once, then whenever nudged or something falls due, until `stop` is set.

    `after_pass` is called once per completed pass: the seam a test counts passes by.
    """
    periodic.run(_job(queue), stop=stop, after_pass=after_pass, board=board)


def start_acquisition_queue(queue: AcquisitionQueue, *, board: periodic.Board | None = None) -> Callable[[], None]:
    """Run the queue on a daemon thread, returning the call that stops it. The loop is `arrt.periodic`'s."""
    return periodic.start(_job(queue), board=board)


def _job(queue: AcquisitionQueue) -> periodic.Job:
    return periodic.Job(
        task=ACQUISITION_QUEUE_TASK,
        title="Fetching images",
        schedule="When a work is accepted or a failed fetch falls due, and at least once a day",
        thread_name=ACQUISITION_QUEUE_THREAD_NAME,
        run_pass=lambda stop: _queue_pass(queue, stop),
        interval_seconds=IDLE_SECONDS,
        wait=lambda: _wait_for_work(queue),
        wake=queue.nudge,
        failed_event="acquisition.queue_error",
        failed_message="an acquisition queue pass failed; it pauses and tries again",
        on_failure=queue.note_error,
        wedged_event="acquisition.queue_wedged",
        wedged_message="the acquisition queue did not stop when asked; a fetch is still running and is abandoned",
        join_seconds=_SHUTDOWN_JOIN_SECONDS,
    )


def _queue_pass(queue: AcquisitionQueue, stop: threading.Event) -> str:
    """Work through what is due, then sweep the tile cache; what the pass did, in words.

    A pass that raises pauses the queue (`note_error`), so a broken store cannot
    spin the loop, and is logged here with its traceback; the sweep still runs,
    and the pass raises `periodic.Logged` so it is not logged again.
    """
    failure: Exception | None = None
    try:
        result = queue.run(stop=stop)
    except Exception as exc:  # prawduct:allow prawduct/broad-except -- a background loop that dies stops every fetch, silently
        log.exception("an acquisition queue pass failed; it pauses and tries again", extra={"event": "acquisition.queue_error"})
        queue.note_error(exc)
        failure = exc
    # After the pass, on this thread, so no fetch writes tiles while they are
    # judged. Its own catch: a sweep that fails costs disk, not fetches, so
    # it is logged and the queue goes on unpaused.
    if not stop.is_set():
        try:
            queue.sweep_tile_cache()
        except Exception:  # prawduct:allow prawduct/broad-except -- a sweep that raised would end the loop, and every fetch
            log.exception(
                "the tile cache could not be swept; it is swept again after the next pass",
                extra={"event": "acquisition.tile_cache_sweep_failed"},
            )
    if failure is not None:
        raise periodic.Logged(f"raised {type(failure).__name__}: {failure}; the queue pauses")
    return _pass_words(result)


def _pass_words(result: QueuePassResult) -> str:
    said = f"{counted(result.due, 'work')} due: {result.acquired} acquired, {result.failed} failed, {result.gave_up} given up"
    if result.paused is not None:
        return f"{said}; paused ({result.paused.condition}: {result.paused.detail})"
    return said


def _wait_for_work(queue: AcquisitionQueue) -> None:
    """Wait for the next work, pausing on a failure rather than ending the loop.

    Its own catch, because waiting reads the store too (when is the next retry
    due?), and a read that fails here would otherwise end the thread with no
    line in the journal while every accepted work read "queued". A pause is the
    answer, as for a failed pass: a paused queue's wait reads nothing, so a
    broken store cannot spin the loop.
    """
    try:
        queue.wait_for_work()
    except Exception as exc:  # prawduct:allow prawduct/broad-except -- a background loop that dies stops every fetch, silently
        log.exception(
            "the acquisition queue could not wait for its next work; it pauses and tries again",
            extra={"event": "acquisition.queue_error"},
        )
        queue.note_error(exc)


__all__ = [
    "ACQUISITION_QUEUE_THREAD_NAME",
    "GIVE_UP_AFTER",
    "IDLE_SECONDS",
    "KIND_CAUSES",
    "NOT_ASKED_RECHECK_SECONDS",
    "OUTCOME_CAUSES",
    "PAUSED_RETRY_SECONDS",
    "RETRY_AFTER",
    "RETRY_RULES",
    "SCHEDULE_WORDS",
    "AcquisitionPhase",
    "AcquisitionQueue",
    "AcquisitionState",
    "FailureCause",
    "QueueEntry",
    "QueueListing",
    "QueuePassResult",
    "QueuePause",
    "RetryAllResult",
    "RetryRule",
    "failure_instant",
    "retry_rule",
    "schedule_words",
    "start_acquisition_queue",
]
