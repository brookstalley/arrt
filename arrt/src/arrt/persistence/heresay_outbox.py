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
3. What Heresay refused, with its code: kept until the operator acts.
4. Each item's idempotency key, minted when it is queued, stable across restarts.
5. What was sent and Heresay's answer. **Sent items are kept, bodies and all**,
   so a production reset of Heresay can be replayed in the original order with
   the original keys (owner, 2026-11-26, `owner-rulings.md`).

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
from pathlib import Path
from typing import Any, Final

from arrt import clock as ambient

log = logging.getLogger(__name__)

#: The format this module reads and writes (`PRAGMA user_version`).
FORMAT: Final[int] = 1

#: Where the queue lives under `ART_ROOT`.
RELATIVE_PATH: Final[Path] = Path("heresay") / "outbox.sqlite"

#: The most the items still waiting may hold, in bytes of payload, before new
#: items are refused and counted as full. So a sender left off for months cannot
#: fill the disk. Items already sent do not count against it: they are kept for
#: a replay, and dropped only when the owner says Heresay's data is kept for
#: good. *The figure is the builder's, offered to the owner as removable.*
DEFAULT_WAITING_CAP_BYTES: Final[int] = 512 * 1024 * 1024

_SCHEMA: Final[str] = """
CREATE TABLE items (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('fetch', 'search')),
    source TEXT NOT NULL,
    queued_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    size INTEGER NOT NULL,
    search_key TEXT REFERENCES items (key),
    state TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'sent', 'refused')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    refused_code TEXT,
    refused_message TEXT,
    sent_at TEXT,
    answer TEXT
);
CREATE INDEX items_by_state ON items (state, seq);
"""


class Kind(StrEnum):
    """What an item tells: one of Heresay's tell calls."""

    FETCH = "fetch"
    SEARCH = "search"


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


@dataclass(frozen=True, slots=True)
class Counts:
    """What this process's writes came to since it started."""

    queued: int = 0
    full: int = 0
    failed: int = 0


def _utc_now() -> datetime:
    return ambient.now()


class Outbox:
    """The queue file, opened on first use."""

    def __init__(
        self,
        path: Path,
        *,
        waiting_cap_bytes: int = DEFAULT_WAITING_CAP_BYTES,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._path = path
        self._cap = waiting_cap_bytes
        self._now = now
        self._lock = threading.Lock()
        self._connection: sqlite3.Connection | None = None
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
                waiting = connection.execute("SELECT COALESCE(SUM(size), 0) FROM items WHERE state = 'waiting'").fetchone()[0]
                if waiting + size > self._cap:
                    return self._ended(Put.FULL, source=source, detail=f"waiting items hold {waiting} bytes of a {self._cap} cap")
                connection.execute(
                    "INSERT INTO items (key, kind, source, queued_at, payload, size, search_key) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (key or ambient.new_id(), kind.value, source, self._now().isoformat(), body, size, search_key),
                )
                connection.commit()
            except (sqlite3.Error, OSError, Unusable) as exc:
                return self._ended(Put.FAILED, source=source, detail=str(exc))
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
            refused = connection.execute("SELECT COUNT(*) FROM items WHERE state = 'refused'").fetchone()[0]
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
        )

    def next_waiting(self, limit: int) -> tuple[Item, ...]:
        """The next `limit` waiting items, in the order they will be sent. Raises `Unusable` as `summary` does."""
        with self._reading():
            rows = (
                self._open()
                .execute(
                    "SELECT key, kind, source, queued_at, payload, search_key FROM items WHERE state = 'waiting' "
                    "ORDER BY seq LIMIT ?",
                    (limit,),
                )
                .fetchall()
            )
        return tuple(
            Item(
                key=key,
                kind=Kind(kind),
                source=source,
                queued_at=datetime.fromisoformat(queued_at),
                payload=json.loads(payload),
                search_key=search_key,
            )
            for key, kind, source, queued_at, payload, search_key in rows
        )

    @contextmanager
    def _reading(self) -> Iterator[None]:
        """The lock, with any way a read of the file fails told as `Unusable`, so a reader needs no driver."""
        with self._lock:
            try:
                yield
            except (sqlite3.Error, OSError) as exc:
                raise Unusable(f"{self._path} cannot be read: {exc}") from exc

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
        connection = sqlite3.connect(str(self._path), check_same_thread=False)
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
