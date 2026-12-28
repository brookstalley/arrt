"""The server's account of itself: About, Logs and Tasks, for System's pages and `art_display`'s actions of those names.

One service, so the browser's routes (`GET /api/system/about`, `/logs`,
`/tasks`) and the MCP actions read the same answer from the same call and
decide nothing themselves.

**Nothing here carries a secret, a host or an address.** About names the
server's version, the commit its image was built from (`ARRT_COMMIT`, a build
argument, "not recorded" when the build gave none), how long it has run, the
Python it runs on, the manifest schema its Player routes serve and the plugin
interface it offers, and the art root, which the browser shows only under
`?debug`. Logs are what the journal holds, formatted and scrubbed by
`arrt.logs`; Tasks are what each job reported (`arrt.services.tasks`), scrubbed
by `arrt.periodic`.
"""

import logging
import platform
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from importlib import metadata
from pathlib import Path
from typing import Any, Final

from arrt import clock as ambient
from arrt.library.sources.plugin import API_VERSION
from arrt.logs import RING_CAPACITY, LogRing
from arrt.programming.manifest.v2 import SCHEMA_MAJOR, SCHEMA_MINOR
from arrt.services.errors import ServiceError
from arrt.services.tasks import TaskBoard, TaskReading

log = logging.getLogger(__name__)

#: The levels a reading of the logs may be narrowed to: that level and the ones above it.
LOG_LEVELS: Final[tuple[str, ...]] = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

#: Each level's number, as the logging module ranks them.
_LEVEL_NUMBERS: Final[Mapping[str, int]] = logging.getLevelNamesMapping()

#: How many lines a reading returns when it is not told.
DEFAULT_LOG_LIMIT: Final[int] = 200

#: A commit as git names one: hexadecimal, abbreviated or whole (SHA-1 or SHA-256).
_COMMIT: Final[re.Pattern[str]] = re.compile(r"[0-9a-f]{7,64}")

#: The keys every line carries, shown as columns; the rest of a line is its fields.
_COLUMNS: Final[frozenset[str]] = frozenset({"time", "level", "logger", "message", "event"})


@dataclass(frozen=True, slots=True)
class About:
    """What this server is and how long it has run."""

    version: str
    #: The commit the image was built from, or None when the build recorded none.
    commit: str | None
    started_at: datetime
    uptime_seconds: float
    python_version: str
    #: The manifest schema the Player routes serve, as `major.minor`.
    manifest_schema: str
    #: The source-plugin interface this server offers, as `major.minor`.
    plugin_interface: str
    art_root: str


@dataclass(frozen=True, slots=True)
class LogLine:
    """One line as the journal holds it: its columns, and every other field it carried."""

    time: str
    level: str
    logger: str
    event: str | None
    message: str
    fields: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class LogsReading:
    """The newest lines held, newest first, narrowed to a level and its betters when asked."""

    lines: tuple[LogLine, ...]
    #: What was asked: the lowest level returned (None for every level), and at most how many.
    level: str | None
    limit: int
    #: How many lines the ring holds of every level, and at most how many it holds.
    held: int
    capacity: int
    #: Records the ring could not format, so holds no line of.
    unformatted: int


class SystemService:
    """About, Logs and Tasks, read."""

    def __init__(
        self,
        *,
        tasks: TaskBoard,
        ring: LogRing,
        art_root: Path,
        commit: str | None = None,
        now: Callable[[], datetime] = ambient.now,
    ) -> None:
        self._tasks = tasks
        self._ring = ring
        self._art_root = art_root
        self._commit = _commit(commit)
        self._now = now
        #: When the services were assembled, which is when this server started:
        #: the entry point builds them once, just before it serves.
        self._started_at = now()

    def about(self) -> About:
        now = self._now()
        return About(
            version=_version(),
            commit=self._commit,
            started_at=self._started_at,
            uptime_seconds=max(0.0, (now - self._started_at).total_seconds()),
            python_version=platform.python_version(),
            manifest_schema=f"{SCHEMA_MAJOR}.{SCHEMA_MINOR}",
            plugin_interface=f"{API_VERSION[0]}.{API_VERSION[1]}",
            art_root=str(self._art_root),
        )

    def logs(self, *, level: str | None = None, limit: int | None = None) -> LogsReading:
        """The newest `limit` lines at `level` or above (every level when None), newest first.

        Refused by name for a level that is not one of `LOG_LEVELS` (any case)
        and for a limit outside 1 to the ring's capacity.
        """
        floor = _level(level)
        count = min(DEFAULT_LOG_LIMIT, self._ring.capacity) if limit is None else limit
        if not 1 <= count <= self._ring.capacity:
            raise ServiceError(f"limit must be from 1 to {self._ring.capacity}, not {count}")
        held = self._ring.lines()
        lines: list[LogLine] = []
        for line in held:
            if floor is not None and _LEVEL_NUMBERS.get(str(line.get("level")), logging.NOTSET) < floor[1]:
                continue
            lines.append(_line(line))
            if len(lines) == count:
                break
        return LogsReading(
            lines=tuple(lines),
            level=None if floor is None else floor[0],
            limit=count,
            held=len(held),
            capacity=self._ring.capacity,
            unformatted=self._ring.unformatted,
        )

    def tasks(self) -> tuple[TaskReading, ...]:
        """Every background job that runs here, in the order each started."""
        return self._tasks.readings()


def _version() -> str:
    """This server's release, as its package was installed."""
    return metadata.version("arrt")


def _commit(given: str | None) -> str | None:
    """The build's commit, when it is one; a value that is not a commit is not shown, and said once."""
    if given is None or not given.strip():
        return None
    commit = given.strip().lower()
    if _COMMIT.fullmatch(commit) is None:
        log.warning(
            "ARRT_COMMIT is not a git commit, so About says the commit is not recorded",
            extra={"event": "system.commit_unreadable", "characters": len(commit)},
        )
        return None
    return commit


def _level(level: str | None) -> tuple[str, int] | None:
    if level is None or not level.strip():
        return None
    name = level.strip().upper()
    if name not in LOG_LEVELS:
        raise ServiceError(f"level must be one of {', '.join(LOG_LEVELS)}, not {level!r}")
    return name, _LEVEL_NUMBERS[name]


def _line(line: Mapping[str, Any]) -> LogLine:
    event = line.get("event")
    return LogLine(
        time=str(line.get("time", "")),
        level=str(line.get("level", "")),
        logger=str(line.get("logger", "")),
        event=None if event is None else str(event),
        message=str(line.get("message", "")),
        fields={key: value for key, value in line.items() if key not in _COLUMNS},
    )


__all__ = ["DEFAULT_LOG_LIMIT", "LOG_LEVELS", "RING_CAPACITY", "About", "LogLine", "LogsReading", "SystemService"]
