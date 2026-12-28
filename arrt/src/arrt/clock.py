"""The one place Arrt reads the moment, draws an identity and asks how much disk is free.

Code that stamps a row, ages a file, names a new record or checks for headroom
asks here instead of reading the system clock, the random source or the file
system's free space itself. Production reads the
machine, exactly as a direct read would. A suite replaces the one owner
(`install`), so a test's result depends on what it passes in rather than on the
moment it ran, and a test runner can reuse a result it has already seen.

A function that takes a clock or an id source as a parameter keeps doing so and
defaults to the owner's functions below: the defaults are bound once, to the
dispatchers, so replacing the owner reaches them too.
"""

import random
import secrets
import shutil
import time
import uuid
from collections.abc import Callable, MutableSequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Sources:
    """What the reads below are answered from."""

    #: The moment, in UTC.
    now: Callable[[], datetime]
    #: Seconds since the epoch, for a measure against a file's modification time, which the
    #: file system stamps by the wall clock.
    wall_seconds: Callable[[], float]
    #: A new record's identity.
    new_id: Callable[[], str]
    #: A name for a staging file, which only has to differ from the next one's.
    new_token: Callable[[], str]
    #: A bearer secret, which no one but its holder may be able to guess.
    new_secret: Callable[[], str]
    #: A shuffler made from a seed: each call puts a list in a new order, in place. Two made
    #: from one seed put the same lists in the same orders, call for call, which is what lets
    #: a wall rebuilt from the same inputs play the same pictures.
    shuffler: Callable[[str], Callable[[MutableSequence[str]], None]]
    #: The bytes free on the file system holding a path that exists, as an unprivileged writer
    #: may use them. It changes with everything else written to that disk, so a test that read
    #: it would answer differently from one run to the next.
    free_bytes: Callable[[Path], int]


def _system_now() -> datetime:
    return datetime.now(UTC)


def _system_new_id() -> str:
    return str(uuid.uuid4())


def _system_new_token() -> str:
    return uuid.uuid4().hex


def _system_new_secret() -> str:
    return secrets.token_urlsafe(32)


def _system_shuffler(seed: str) -> Callable[[MutableSequence[str]], None]:
    return random.Random(seed).shuffle  # noqa: S311 -- an order for pictures, not a secret


def _system_free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


#: This machine's clock, random source and disks: what runs unless a suite installs its own.
SYSTEM = Sources(
    now=_system_now,
    wall_seconds=time.time,
    new_id=_system_new_id,
    new_token=_system_new_token,
    new_secret=_system_new_secret,
    shuffler=_system_shuffler,
    free_bytes=_system_free_bytes,
)


class _Owner:
    """The reads' current answerer, held in an object so replacing it needs no `global`."""

    sources: Sources = SYSTEM


_owner = _Owner()


def install(sources: Sources) -> Sources:
    """Answer the reads from `sources` from now on, and return what answered them before, to be installed again."""
    previous = _owner.sources
    _owner.sources = sources
    return previous


def current() -> Sources:
    """What answers the reads now, for a caller that replaces one of them and keeps the rest."""
    return _owner.sources


def now() -> datetime:
    """The moment, in UTC."""
    return _owner.sources.now()


def wall_seconds() -> float:
    """Seconds since the epoch, to be measured against a file's modification time."""
    return _owner.sources.wall_seconds()


def new_id() -> str:
    """A new record's identity, shaped as a UUID."""
    return _owner.sources.new_id()


def new_token() -> str:
    """A name for a staging file, as hexadecimal digits."""
    return _owner.sources.new_token()


def shuffler(seed: str) -> Callable[[MutableSequence[str]], None]:
    """A function that shuffles a list in place, repeatably for one `seed`."""
    return _owner.sources.shuffler(seed)


def new_secret() -> str:
    """A bearer secret, as URL-safe text."""
    return _owner.sources.new_secret()


def free_bytes(path: Path) -> int:
    """The bytes free on the file system holding `path`, which must exist."""
    return _owner.sources.free_bytes(path)


__all__ = [
    "SYSTEM",
    "Sources",
    "current",
    "free_bytes",
    "install",
    "new_id",
    "new_secret",
    "new_token",
    "now",
    "shuffler",
    "wall_seconds",
]
