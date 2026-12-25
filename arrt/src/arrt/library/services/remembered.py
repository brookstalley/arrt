"""What the registry's pages share: how many answers each keeps, the sentence for a
registry that is not configured, the check on a QID an address carries, and how soon an
answer is asked for again whose pictures could not all be looked into.

The answers themselves are kept across restarts by `persistence/kept.py`, each
page section in a namespace of its own, bounded at `REMEMBERED` entries.
"""

import logging
from collections.abc import Callable, Hashable, Iterable
from datetime import timedelta
from typing import Final, Protocol, overload

from arrt.library.registry import QID, RegistryUnavailable
from arrt.persistence.kept import Kept
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: The sentence every registry page shows when `WIKIDATA_USER_AGENT` is unset.
#:
#: In the household's words, naming no setting: it reaches the Artist page, the search results, a work's page and
#: Ask's agent, which reads the same answer through the MCP surface and speaks
#: to the household. The setting is named where the operator sets it: Settings ›
#: Sources and Status, through each declined source's reason.
NOT_CONFIGURED_NOTE: Final[str] = "Wikidata is not configured on this server."

#: How many answers each page section keeps. Above the library's artist count by a
#: margin, so browsing never evicts the page a curator came from.
REMEMBERED: Final[int] = 512


#: How soon an answer is asked for again where Commons did not say what some of its pictures
#: are of (`image_doubted` is None). Long enough that a page which asks again every few seconds asks
#: Wikidata nothing; short enough that the next visit has the answer, since Commons counts
#: its limit by the minute (`wikidata-findings.md` § A photograph of something else).
NOT_LOOKED_INTO_FOR: Final[timedelta] = timedelta(minutes=2)


class _Pictured(Protocol):
    @property
    def image_doubted(self) -> bool | None: ...


def asked_again_in(works: Iterable[_Pictured]) -> timedelta | None:
    """How soon an answer listing `works` is asked for again: None for no sooner than any other.

    A failure is never kept (`persistence/kept.py`), and one picture nobody could look into
    is a failure inside an answer. The rest of it is as good as ever, so it is kept as long
    as any other for whoever only reads (`Kept.last`).
    """
    return NOT_LOOKED_INTO_FOR if any(work.image_doubted is None for work in works) else None


@overload
def answered[K: Hashable, V](kept: Kept[K, V], key: K, ask: Callable[[], V], *, afresh: bool = False) -> V: ...
@overload
def answered[K: Hashable, V](kept: Kept[K, V], key: K, ask: Callable[[], V | None], *, afresh: bool = False) -> V | None: ...
def answered[K: Hashable, V](kept: Kept[K, V], key: K, ask: Callable[[], V | None], *, afresh: bool = False) -> V | None:
    """The answer kept for `key`, or what `ask` gives, which is kept; None is not, as it may exist tomorrow.

    `afresh` is to ask though an answer is kept. Where the registry cannot be asked, the
    last answer stands, though it be time to ask again; `RegistryUnavailable` is for when
    there is none.

    `ask` is called under no lock: a query takes seconds, and another page must not wait
    for this one's.
    """
    found = None if afresh else kept.get(key)
    if found is not None:
        return found
    try:
        found = ask()
    except RegistryUnavailable as exc:
        last = kept.last(key)
        if last is None:
            raise
        log.warning("Wikidata could not be asked again; its last answer stands: %s", exc, extra={"event": "registry.last_answer"})
        return last
    if found is not None:
        kept.put(key, found)
    return found


def checked_qid(qid: str) -> str:
    """A QID as an address carries it, refused as the curator's mistake when it is not one."""
    if not QID.match(qid):
        raise ServiceError(f"{qid!r} is not a Wikidata item id (Q followed by digits).")
    return qid
