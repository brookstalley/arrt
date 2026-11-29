"""Which search a museum call is making, so a record read during it is linked to that search.

Heresay keeps a fetch's link to the search it was made for (`Fetch.search`) and
never edits what it has kept, so the link has to be known when the fetch is
queued. Only the host knows where a plugin's search call begins and ends: it
runs `find_images` and `browse` inside `searching`, and the tap records each
search it queues there (`told`). A record the plugin reads before that call
returns is linked to the latest search the call queued (`linked`); one read
anywhere else, an acquisition's read of a work's page included, is not linked.
Each labelled search clears the link as it is asked (`asked`), so a record read
after a search that was never queued (too long a query, an answer that cannot
be read, a queue that is full) is linked to nothing, never to an earlier search
it was not made for.

A context variable, so a plugin's own threads see it only where the host's
call started them, and the host already runs every plugin call in a copy of
the caller's context. Kept apart from the tap so the loader can mark its calls
without importing the tap and the HTTP stack.
"""

import threading
from collections.abc import Callable
from contextvars import ContextVar


class _Call:
    """One plugin call that searches, and the queue key of the latest search it told."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: str | None = None

    def told(self, key: str | None) -> None:
        with self._lock:
            self._key = key

    @property
    def key(self) -> str | None:
        with self._lock:
            return self._key


_CALL: ContextVar[_Call | None] = ContextVar("arrt_heresay_search_call", default=None)


def searching[T](call: Callable[[], T]) -> T:
    """What `call` answers, with each search it tells linked to the records it reads after it."""
    token = _CALL.set(_Call())
    try:
        return call()
    finally:
        _CALL.reset(token)


def asked() -> None:
    """A labelled search is being asked: until it is queued, records read in this call are made for no search."""
    call = _CALL.get()
    if call is not None:
        call.told(None)


def told(key: str) -> None:
    """A search was queued under `key`: records read later in this call are made for it."""
    call = _CALL.get()
    if call is not None:
        call.told(key)


def linked() -> str | None:
    """The queue key of the search a record read now was made for, or `None`."""
    call = _CALL.get()
    return None if call is None else call.key
