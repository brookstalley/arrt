"""The queue of what Arrt will tell Heresay: `ART_ROOT/heresay/outbox.sqlite`.

A store of its own beside the catalogue, as the kept answers file is, and in
this package for the reason that one is: only here may a module bind to the
storage driver (`tests/unit/test_persistence_boundary.py`). The tap that fills
it and the command that reads it are `arrt.library.heresay`.

Arrt drops a museum's document once it has parsed it, so a document that is not
copied as it is read is lost to Heresay for good. The copy is queued here on
disk, and a sender drains the queue when the owner has turned sending on. The
file is its own, outside the catalogue and every backup generation: losing it
loses what was not yet sent, and the kept bodies a replay would send again.

**Each row is a payload exactly as it will go out**, built with
`heresay-client`'s own `wire()`, so the owner reads what Heresay would be sent
before the first send. What the format must answer, from the queue's consumers
(the sender, the owner's inspection, the health line, and the backfill):

1. What is waiting, by source and kind, and how old the oldest is.
2. The next payloads, as they will be sent.
3. What Heresay refused, with its code: kept for the record, and never sent again.
4. Each item's idempotency key, minted when it is queued, stable across restarts.
5. What was sent and Heresay's answer. **Sent items are kept, bodies and all**,
   so a production reset of Heresay can be replayed in the original order with
   the original keys (owner, 2026-11-26, `owner-rulings.md`).

Two fields of a payload are not yet what goes out, since only Heresay can give
them: `reader` holds the reader's name (`arrt-artic`), which a tell names by the
id Heresay gave it (`rd_…`), registered at the Arrt release that queued the
item (`release`); and a fetch made for a search gets that search's event id in
`search` from the answer to the search's own tell. The sender fills both in
(`arrt.library.heresay.sender`), each the same on every attempt, so a retry
under an item's key sends the same body.

**A write never fails the fetch that made it.** `put` catches the SQLite and OS
errors a write can raise, counts them, and answers `False`. A damaged file, or
one of another format, is never replaced, because it may hold items not yet
sent: every write is refused and counted until the operator moves it aside and
the server starts again.
"""

import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Final

from arrt import clock as ambient

log = logging.getLogger(__name__)

#: The format this module reads and writes (`PRAGMA user_version`). Format 1
#: kept no release and read each row's size past its payload; no queue of it was
#: ever written outside a test or a scratch root, so it is refused by name, never
#: moved.
FORMAT: Final[int] = 2

#: Where the queue lives under `ART_ROOT`.
RELATIVE_PATH: Final[Path] = Path("heresay") / "outbox.sqlite"

#: The most the items still waiting may hold, in bytes of payload, before new
#: items are refused and counted as full. So a sender left off for months cannot
#: fill the disk. Items already sent do not count against it: they are kept for
#: a replay, and dropped only when the owner says Heresay's data is kept for
#: good. *The figure is the builder's, offered to the owner as removable.*
DEFAULT_WAITING_CAP_BYTES: Final[int] = 512 * 1024 * 1024

# Every small column comes before the payload and the answer, so the summary
# and the sender's reads never walk a large payload's overflow pages to reach
# one; the summary's index covers every column it reads, so it reads no row.
_SCHEMA: Final[str] = """
CREATE TABLE items (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('fetch', 'search')),
    source TEXT NOT NULL,
    release TEXT NOT NULL,
    queued_at TEXT NOT NULL,
    size INTEGER NOT NULL,
    search_key TEXT,
    state TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'sent', 'refused')),
    attempts INTEGER NOT NULL DEFAULT 0,
    sent_at TEXT,
    refused_code TEXT,
    last_error TEXT,
    refused_message TEXT,
    answer TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX items_by_state ON items (state, seq);
CREATE INDEX items_summary ON items (state, source, kind, queued_at, size, sent_at);
"""


#: Made when the backfill first asks (`Outbox.has_fetch`), never at open.
_FETCH_INDEX: Final[str] = (
    "CREATE INDEX IF NOT EXISTS items_fetch_by_url ON items (json_extract(payload, '$.url_requested')) WHERE kind = 'fetch'"
)

#: One record per source page the backfill has asked for, apart from `items`: the
#: address a museum was asked at is not the page's, so a fetch cannot say which page
#: it was read for, nor whether the rest of that page followed it. `outcome` is a
#: `PageOutcome`, and `tries` counts the runs `Outbox.mark_tried` recorded. Made
#: when the backfill first asks (`Outbox.backfilled`), and given `tries`, at
#: nought, where it was made without one.
_BACKFILLED_TABLE: Final[str] = (
    "CREATE TABLE IF NOT EXISTS backfilled "
    "(url TEXT PRIMARY KEY, outcome TEXT NOT NULL, at TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID"
)
_BACKFILLED_TRIES: Final[str] = "ALTER TABLE backfilled ADD COLUMN tries INTEGER NOT NULL DEFAULT 0"


class Kind(StrEnum):
    """What an item tells: one of Heresay's tell calls."""

    FETCH = "fetch"
    SEARCH = "search"


class PageOutcome(StrEnum):
    """What the backfill recorded of one source page. Kept in the file, so the values are its format."""

    #: Written before the page is asked, and what is left when a run ends part way through one.
    ASKED = "asked"
    #: The page's record was told.
    READ = "read"
    #: The museum said the record is not there.
    GONE = "gone"
    #: Asked, and what came back was not the record, or the queue did not keep it.
    FAILED = "failed"
    #: Failed as many times as the backfill will try, each time with its record told.
    SET_ASIDE = "set aside"


class Put(StrEnum):
    """How a `put` ended."""

    QUEUED = "queued"
    #: The waiting items already hold the cap.
    FULL = "full"
    #: The file could not be written, or is not one this module can write.
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Waiting:
    """The items waiting from one source, of one kind."""

    source: str
    kind: Kind
    count: int
    size: int
    oldest: datetime


@dataclass(frozen=True, slots=True)
class Summary:
    """What the queue holds, for a person: the `heresay` command and the health line."""

    waiting: tuple[Waiting, ...]
    refused: int
    sent: int
    #: Bytes of payload kept for items already sent, for a replay.
    sent_size: int
    last_sent: datetime | None
    #: The refused items by Heresay's code, most first: what the operator reads
    #: them by, since a refused item is kept for the record and never sent again.
    refused_by_code: tuple[tuple[str, int], ...] = ()

    @property
    def oldest_waiting(self) -> datetime | None:
        return min((group.oldest for group in self.waiting), default=None)


@dataclass(frozen=True, slots=True)
class Item:
    """One queued item, with its payload as it will be sent."""

    key: str
    kind: Kind
    source: str
    queued_at: datetime
    payload: Mapping[str, Any]
    #: The search this fetch was made for, by its item key, or `None`.
    search_key: str | None
    #: The Arrt release that queued it: the version of the reader it is told under.
    release: str = ""
    #: How many sends of it have failed and left it waiting.
    attempts: int = 0


class SearchState(StrEnum):
    """Where a fetch's search stands, for the sender filling in the fetch's `search`."""

    #: Told, and Heresay gave its event id.
    TOLD = "told"
    #: Refused by Heresay for good, or told and answered with no id: the fetch goes unlinked.
    UNLINKED = "unlinked"
    #: Not sent yet, so the fetch waits for it.
    WAITING = "waiting"
    #: No such item: its put failed or it was never queued, so the fetch goes unlinked.
    ABSENT = "absent"


@dataclass(frozen=True, slots=True)
class LinkedSearch:
    state: SearchState
    #: Heresay's event id, set only when `state` is `TOLD`.
    event: str | None = None


@dataclass(frozen=True, slots=True)
class Counts:
    """What this process's writes came to since it started."""

    queued: int = 0
    full: int = 0
    failed: int = 0

    @property
    def lost(self) -> int:
        """The items this queue did not keep, full or unwritable."""
        return self.full + self.failed


def _utc_now() -> datetime:
    return ambient.now()


def arrt_release() -> str:
    """This Arrt's release, the version its readers are registered at with Heresay."""
    try:
        return version("arrt")
    except PackageNotFoundError:  # a source tree with nothing installed
        return "0.0.0+unknown"


class Outbox:
    """The queue file, opened on first use."""

    def __init__(
        self,
        path: Path,
        *,
        waiting_cap_bytes: int = DEFAULT_WAITING_CAP_BYTES,
        now: Callable[[], datetime] = _utc_now,
        release: str | None = None,
        busy_timeout_seconds: float = 5.0,
    ) -> None:
        self._path = path
        # How long a statement waits for a file another connection holds (the
        # `heresay` command's replay beside the server) before it is `Busy`.
        self._busy_timeout = busy_timeout_seconds
        self._cap = waiting_cap_bytes
        self._now = now
        self._release = release if release is not None else arrt_release()
        self._lock = threading.Lock()
        self._connection: sqlite3.Connection | None = None
        # The bytes of payload the waiting items hold, summed once when the file
        # opens and kept by every write after, so a put inside a museum read
        # never sums the queue. Summed again by `recount`, at the start of every
        # sender pass, since another process (the `heresay` command's replay)
        # can change the file under it.
        self._waiting_bytes = 0
        # Why the file was refused, once it was: it is not asked again.
        self._refused: str | None = None
        self._counts = Counts()
        # The last way a put ended, so an outage or a full queue is logged once
        # when it starts and once when it ends, not once per document.
        self._last: Put = Put.QUEUED

    @classmethod
    def under(cls, art_root: Path) -> Outbox:
        """The queue of the deployment at `art_root`."""
        return cls(art_root / RELATIVE_PATH)

    @property
    def path(self) -> Path:
        return self._path

    def counts(self) -> Counts:
        with self._lock:
            return self._counts

    # -- writing --------------------------------------------------------------

    def put(
        self,
        kind: Kind,
        *,
        source: str,
        payload: Mapping[str, Any],
        search_key: str | None = None,
        key: str | None = None,
    ) -> Put:
        """Queue one payload, and say how that ended. Never raises for the file's sake.

        `key` is the item's idempotency key, minted here when the caller names
        none. A caller names it when something it queues later must point at
        this item: a fetch made for a search carries the search's key.
        """
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        size = len(body.encode("utf-8"))
        with self._lock:
            try:
                connection = self._open()
                waiting = self._waiting_bytes
                if waiting + size > self._cap:
                    return self._ended(Put.FULL, source=source, detail=f"waiting items hold {waiting} bytes of a {self._cap} cap")
                connection.execute(
                    "INSERT INTO items (key, kind, source, release, queued_at, size, search_key, payload) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (key or ambient.new_id(), kind.value, source, self._release, self._now().isoformat(), size, search_key, body),
                )
                connection.commit()
            except (sqlite3.Error, OSError, Unusable) as exc:
                return self._ended(Put.FAILED, source=source, detail=str(exc))
            self._waiting_bytes = waiting + size
            return self._ended(Put.QUEUED, source=source, detail="")

    def _ended(self, how: Put, *, source: str, detail: str) -> Put:
        counts = self._counts
        self._counts = Counts(
            queued=counts.queued + (how is Put.QUEUED),
            full=counts.full + (how is Put.FULL),
            failed=counts.failed + (how is Put.FAILED),
        )
        if how is not self._last:
            if how is Put.FAILED:
                log.warning(
                    "Heresay's queue cannot be written, so what the sources read is not being kept for it; " "the fetches go on",
                    extra={"event": "heresay.queue_failed", "path": str(self._path), "source": source, "error": detail},
                )
            elif how is Put.FULL:
                log.warning(
                    "Heresay's queue is full, so what the sources read is not being kept for it until items are sent",
                    extra={"event": "heresay.queue_full", "path": str(self._path), "source": source, "detail": detail},
                )
            else:
                log.info(
                    "Heresay's queue is being written again",
                    extra={
                        "event": "heresay.queued",
                        "path": str(self._path),
                        "full_so_far": self._counts.full,
                        "failed_so_far": self._counts.failed,
                    },
                )
            self._last = how
        return how

    # -- reading --------------------------------------------------------------

    def summary(self) -> Summary:
        """What is waiting, refused and sent. Raises `Unusable` when the file cannot be read."""
        with self._reading():
            connection = self._open()
            groups = connection.execute(
                "SELECT source, kind, COUNT(*), SUM(size), MIN(queued_at) FROM items WHERE state = 'waiting' "
                "GROUP BY source, kind ORDER BY source, kind"
            ).fetchall()
            by_code = connection.execute(
                "SELECT COALESCE(refused_code, ''), COUNT(*) FROM items WHERE state = 'refused' "
                "GROUP BY refused_code ORDER BY COUNT(*) DESC, refused_code"
            ).fetchall()
            refused = sum(count for _, count in by_code)
            sent, sent_size, last_sent = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(size), 0), MAX(sent_at) FROM items WHERE state = 'sent'"
            ).fetchone()
        return Summary(
            waiting=tuple(
                Waiting(source=source, kind=Kind(kind), count=count, size=size, oldest=datetime.fromisoformat(oldest))
                for source, kind, count, size, oldest in groups
            ),
            refused=refused,
            sent=sent,
            sent_size=sent_size,
            last_sent=None if last_sent is None else datetime.fromisoformat(last_sent),
            refused_by_code=tuple((code, count) for code, count in by_code),
        )

    def next_waiting(self, limit: int) -> tuple[Item, ...]:
        """The next `limit` waiting items, in the order they will be sent. Raises `Unusable` as `summary` does."""
        with self._reading():
            rows = (
                self._open()
                .execute(
                    "SELECT key, kind, source, release, queued_at, search_key, attempts, payload FROM items "
                    "WHERE state = 'waiting' ORDER BY seq LIMIT ?",
                    (limit,),
                )
                .fetchall()
            )
        return tuple(
            Item(
                key=key,
                kind=Kind(kind),
                source=source,
                release=release,
                queued_at=datetime.fromisoformat(queued_at),
                payload=json.loads(payload),
                search_key=search_key,
                attempts=attempts,
            )
            for key, kind, source, release, queued_at, search_key, attempts, payload in rows
        )

    def search_of(self, search_key: str) -> LinkedSearch:
        """Where the search a fetch was made for stands. Raises `Unusable` as `summary` does."""
        with self._reading():
            row = self._open().execute("SELECT kind, state, answer FROM items WHERE key = ?", (search_key,)).fetchone()
        if row is None or row[0] != Kind.SEARCH.value:
            return LinkedSearch(SearchState.ABSENT)
        state, answer = row[1], row[2]
        if state == "waiting":
            return LinkedSearch(SearchState.WAITING)
        event = None if answer is None else json.loads(answer).get("event")
        if state == "sent" and isinstance(event, str):
            return LinkedSearch(SearchState.TOLD, event)
        return LinkedSearch(SearchState.UNLINKED)

    def answer_of(self, key: str) -> Mapping[str, Any] | None:
        """Heresay's last answer for an item, kept through a replay until it is sent again; `None` if never sent."""
        with self._reading():
            row = self._open().execute("SELECT answer FROM items WHERE key = ?", (key,)).fetchone()
        if row is None or row[0] is None:
            return None
        answer: Mapping[str, Any] = json.loads(row[0])
        return answer

    # -- the sender's writes --------------------------------------------------
    #
    # Each raises `Unusable` when the file cannot be written: the sender, which
    # runs off every museum read, stops and says so rather than sending an
    # item it could not record as sent.

    def sent(self, key: str, answer: Mapping[str, Any]) -> None:
        """Record that Heresay kept the item, with its answer (its ids and store state)."""
        with self._writing() as connection:
            size = connection.execute("SELECT size FROM items WHERE key = ? AND state = 'waiting'", (key,)).fetchone()
            connection.execute(
                "UPDATE items SET state = 'sent', sent_at = ?, answer = ?, last_error = NULL WHERE key = ?",
                (self._now().isoformat(), json.dumps(answer, ensure_ascii=False, separators=(",", ":")), key),
            )
            connection.commit()
            if size is not None:
                self._waiting_bytes = max(0, self._waiting_bytes - size[0])

    def refused(self, key: str, *, code: str, message: str) -> None:
        """Record that Heresay refused the item for good: kept, with its code, for the record."""
        with self._writing() as connection:
            size = connection.execute("SELECT size FROM items WHERE key = ? AND state = 'waiting'", (key,)).fetchone()
            connection.execute(
                "UPDATE items SET state = 'refused', refused_code = ?, refused_message = ?, attempts = attempts + 1 "
                "WHERE key = ?",
                (code, message, key),
            )
            connection.commit()
            if size is not None:
                self._waiting_bytes = max(0, self._waiting_bytes - size[0])

    def failed(self, key: str, *, error: str) -> None:
        """Record a send that failed and may be tried again: the item stays waiting."""
        with self._writing() as connection:
            connection.execute("UPDATE items SET attempts = attempts + 1, last_error = ? WHERE key = ?", (error, key))
            connection.commit()

    def replay(self) -> int:
        """Mark every sent item waiting again, in its original order, under its original key; how many.

        For after a production reset of Heresay, when the owner says so. Each
        keeps its answer until it is sent again, so a fetch waits for its
        search's new event id and never goes with the old one.
        """
        with self._writing() as connection:
            count = connection.execute("UPDATE items SET state = 'waiting', attempts = 0 WHERE state = 'sent'").rowcount
            connection.commit()
            self._waiting_bytes = self._summed(connection)
        return count

    # -- the backfill's reads and records ---------------------------------------
    #
    # `python -m arrt heresay backfill` re-reads each museum record once. What it
    # asks the queue is what it recorded of a source's page before, and, for a page
    # it has never asked, whether the page's address is already queued as a fetch.
    # Both are made lazily, in a file that already exists, so the server's own
    # opening of it changes nothing.

    def has_fetch(self, url: str, *, making_index: bool = True) -> bool:
        """Whether a fetch asked at `url` is queued, in any state (waiting, sent or refused).

        Read through an index on the address the fetch was asked at, made the
        first time it is needed: a queue holds a document per museum read, and
        reading each one's payload to find an address would walk every body.
        With `making_index` false nothing is written, and an index not yet made
        is not used: the read walks the fetches, which is slow and changes nothing.
        """
        with self._writing() as connection:
            if making_index:
                connection.execute(_FETCH_INDEX)
                connection.commit()
            row = connection.execute(
                "SELECT 1 FROM items WHERE kind = 'fetch' AND json_extract(payload, '$.url_requested') = ? LIMIT 1", (url,)
            ).fetchone()
        return row is not None

    def backfilled(self, url: str, *, making_table: bool = True) -> PageOutcome | None:
        """What the backfill last recorded of the source page at `url`; None when it has never asked it.

        An outcome this release does not know reads as `FAILED`: a page not finished.
        With `making_table` false nothing is written: a queue the backfill has
        not yet written to has no table, which reads as nothing asked.
        """
        with self._writing() as connection:
            if making_table:
                self._make_backfilled(connection)
                connection.commit()
            elif not connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'backfilled'").fetchone():
                return None
            row = connection.execute("SELECT outcome FROM backfilled WHERE url = ?", (url,)).fetchone()
        if row is None:
            return None
        return PageOutcome(row[0]) if row[0] in PageOutcome else PageOutcome.FAILED

    def mark_backfilled(self, url: str, outcome: PageOutcome) -> None:
        """Record what the backfill made of the source page at `url`, over what it recorded before but its tries."""
        with self._writing() as connection:
            self._make_backfilled(connection)
            connection.execute(
                "INSERT INTO backfilled (url, outcome, at) VALUES (?, ?, ?) "
                "ON CONFLICT (url) DO UPDATE SET outcome = excluded.outcome, at = excluded.at",
                (url, outcome, self._now().isoformat()),
            )
            connection.commit()

    def mark_tried(self, url: str, *, most: int) -> PageOutcome:
        """Count one more run that failed at the page at `url` with its record told, and return its outcome.

        `FAILED`, or `SET_ASIDE` when that makes `most` of them. The page has a
        record by now: it is written before the page is asked.
        """
        with self._writing() as connection:
            self._make_backfilled(connection)
            (tries,) = connection.execute("SELECT tries FROM backfilled WHERE url = ?", (url,)).fetchone() or (0,)
            outcome = PageOutcome.SET_ASIDE if tries + 1 >= most else PageOutcome.FAILED
            connection.execute(
                "UPDATE backfilled SET outcome = ?, tries = ?, at = ? WHERE url = ?",
                (outcome, tries + 1, self._now().isoformat(), url),
            )
            connection.commit()
        return outcome

    @staticmethod
    def _make_backfilled(connection: sqlite3.Connection) -> None:
        """The table of the backfill's records, made or given the column it was made without."""
        connection.execute(_BACKFILLED_TABLE)
        if "tries" not in {row[1] for row in connection.execute("PRAGMA table_info(backfilled)")}:
            connection.execute(_BACKFILLED_TRIES)

    def recount(self) -> None:
        """Sum the waiting items' bytes again, from the file: another process may have changed it."""
        with self._writing() as connection:
            self._waiting_bytes = self._summed(connection)

    @staticmethod
    def _summed(connection: sqlite3.Connection) -> int:
        total: int = connection.execute("SELECT COALESCE(SUM(size), 0) FROM items WHERE state = 'waiting'").fetchone()[0]
        return total

    @contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        """The lock and the connection, with any way a write fails told as `Unusable`."""
        with self._lock:
            try:
                yield self._open()
            except (sqlite3.Error, OSError) as exc:
                raise _unusable(exc, f"{self._path} cannot be written: {exc}") from exc

    @contextmanager
    def _reading(self) -> Iterator[None]:
        """The lock, with any way a read of the file fails told as `Unusable`, so a reader needs no driver."""
        with self._lock:
            try:
                yield
            except (sqlite3.Error, OSError) as exc:
                raise _unusable(exc, f"{self._path} cannot be read: {exc}") from exc

    # -- the file -------------------------------------------------------------

    def _open(self) -> sqlite3.Connection:
        """The connection, opening the file (and making it, when absent) on first use.

        Checked by its format alone, never by a whole-file integrity check: the
        first write happens inside a museum fetch, and the file only grows, since
        sent bodies are kept. A damaged page fails the statement that meets it,
        which `put` counts. A file of another format, or one that is not a
        database at all, is refused once and then at once on every later call,
        until the process starts again. Any other error opening it (locked, a
        failed read) is not a refusal, and the next call tries again.
        """
        if self._connection is not None:
            return self._connection
        if self._refused is not None:
            raise Unusable(self._refused)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self._path), timeout=self._busy_timeout, check_same_thread=False)
        try:
            fault = self._fault(connection)
        except sqlite3.Error as exc:
            connection.close()
            if getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_NOTADB:
                raise
            fault = "is not a database"
        if fault is not None:
            connection.close()
            self._refused = f"{self._path} {fault}; it is left as it is, since it may hold items not yet sent"
            raise Unusable(self._refused)
        self._waiting_bytes = self._summed(connection)
        self._connection = connection
        return connection

    @staticmethod
    def _fault(connection: sqlite3.Connection) -> str | None:
        """Why this file is not a queue of this format, or None. Makes the table in an empty one."""
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if version == 0 and not tables:
            # A document is written per museum read, so the write-ahead log keeps
            # each commit cheap. Durable to the last commit: a lost item is a
            # document Heresay never gets.
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(_SCHEMA)
            connection.execute(f"PRAGMA user_version = {FORMAT}")
            connection.commit()
            return None
        if version != FORMAT:
            return f"is format {version}, not {FORMAT}"
        if "items" not in tables:
            return "holds no queue"
        return None

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None


class Unusable(Exception):
    """The file cannot be used: another format, a database with no queue, not a database, or a read that failed."""


class Busy(Unusable):
    """The file is locked by another connection for now (`heresay replay` beside the server): try again later.

    An `Unusable`, so a caller that only reports the queue as unusable needs no
    change; the sender alone tells it apart, and waits rather than stopping.
    """


#: SQLite's primary result codes for a file another connection holds for now;
#: an extended code (`SQLITE_BUSY_SNAPSHOT`) carries one in its low byte.
_HELD: Final[frozenset[int]] = frozenset({sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED})


def _unusable(exc: sqlite3.Error | OSError, said: str) -> Unusable:
    code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(code, int) and code & 0xFF in _HELD:
        return Busy(said)
    return Unusable(said)
