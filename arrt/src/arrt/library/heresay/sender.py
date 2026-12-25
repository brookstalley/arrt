"""The sender: drains Heresay's queue, oldest first, once the owner has turned sending on.

An asyncio task the application's lifespan starts (`arrt.app`), and never run
when sending is off: then nothing leaves the machine, and the queue keeps
filling. It speaks to Heresay only through `heresay-client`, whose handshake
(`connect()`) refuses a service that is not Heresay, is in another environment
than the one configured, or serves an older contract than the client states;
then nothing is sent, and the sender stops and says why.

**What goes is the payload the queue holds** (`arrt.persistence.heresay_outbox`),
which the owner read with `python -m arrt heresay --show`, with the two fields
only Heresay can give filled in:

- `reader` is the id Heresay gave the item's reader (`arrt-<source>`) at the
  Arrt release that queued it (`POST /readers`, kind `consumer`: a fetcher),
  registered at its first item and again when a tell is refused for its reader,
  as after a Heresay reset.
- a fetch made for a search gets, as `search`, the event id Heresay answered
  that search's own tell with. The search was queued first, so it is sent first.
  A fetch whose search Heresay refused for good, or whose search was never
  queued, goes unlinked.

Both are the same on every attempt, so an item sent again under its key, after a
lost answer or a restart mid-drain, is the same body, and Heresay answers it as
a replay and stores nothing twice. A payload the client would not send as held
(the client's shape moved under the queue) stops the sender rather than going
out changed.

**How each answer is taken**, by Heresay's own error codes, never by catching
everything:

- kept: recorded as sent, with Heresay's ids and store state, and kept for a
  replay (`heresay replay`);
- a refusal of the item, which Heresay classes as the caller's (a field it
  will not take, a key reused with another body): kept as refused, with its
  code, never tried again on its own. A code in `TRY_AGAIN` is not one,
  whatever its class;
- a tell naming a reader Heresay no longer holds (`not_found` at `reader`, as
  after a reset): the readers are registered again and the item sent once more;
- a refusal of the sender (the key, its role, its readers, the contract), or
  any other code that is not retryable and not the caller's, since it would
  meet every item alike: the sender stops, every item stays waiting, and the
  health line says why; a restart sends again once the cause is mended;
- no answer, one that asks to be tried again, or a queue another process holds
  locked for now: the item stays waiting, and the sender waits longer each
  time, up to a cap, before trying again, and never less than an answer's
  `Retry-After` asked for, which the client takes as a day at most.

**Every wait is the sender's**, and the client is given none of its own
(`CLIENT_RETRIES`). The client would sleep out a `Retry-After` inside the call,
once for each retry, and for as long as that lasted Status would say Arrt was
sending and the task board that a pass was running.

Strictly oldest first: an item that cannot go yet holds back the ones behind it,
since a fetch must never go before the search it was made for.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final

from heresay_client import (
    ContractMismatchError,
    Document,
    Fetch,
    HeresayClient,
    HeresayError,
    RetryPolicy,
    Search,
    SearchResult,
)

from arrt import clock as ambient
from arrt import periodic
from arrt.counting import counted
from arrt.persistence.heresay_outbox import Busy, Item, Kind, Outbox, SearchState, Unusable

log = logging.getLogger(__name__)

#: The kind every Arrt reader is registered as: a fetcher, which a consumer key may register.
READER_KIND: Final[str] = "consumer"

#: Codes that refuse the sender rather than the item: the key, what it may do, its
#: readers, or the contract. Every item would meet the same refusal, so none is
#: marked refused for it; the sender stops until the cause is mended and the server restarted.
SENDER_REFUSED: Final[frozenset[str]] = frozenset(
    {
        "unauthenticated",
        "forbidden",
        "contract_missing",
        "contract_unsupported",
        "contract_retired",
        "reader_conflict",
        "reader_not_allowed",
        "operation_not_allowed",
    }
)

#: The one class of Heresay's error codes that is about the item itself: a field,
#: a size, a key reused with another body. A code of any other class that is not
#: retryable (a refusal of the product, an internal fault, a code this Arrt does
#: not know) would meet every item alike, so it stops the sender rather than
#: refusing the queue item by item.
ITEM_CLASS: Final[str] = "caller"

#: Codes that leave the item waiting though Heresay does not call them retryable:
#: no answer at all (`unreachable`), one that does not match the contract, which
#: says nothing of the item, a bug on Heresay's side, a first attempt under the
#: item's key that is still being answered (one this side gave up on, or that a restart
#: cut short), and a budget that is spent for now. The item's key makes a later attempt safe.
TRY_AGAIN: Final[frozenset[str]] = frozenset(
    {"unreachable", "unexpected_response", "internal", "idempotency_in_flight", "budget_exhausted"}
)

#: The sender's key on the task board.
HERESAY_TASK: Final[str] = "heresay"

#: How long the sender waits when the queue is empty before it looks again.
IDLE_SECONDS: Final[float] = 30.0

#: The first wait after a send that could not go, doubled after each one since
#: the last item went, up to the cap.
FIRST_WAIT_SECONDS: Final[float] = 5.0
LONGEST_WAIT_SECONDS: Final[float] = 900.0

#: How the client this sender is given tries a call again by itself: never. Its
#: policy bounds how many times it waits and not how long.
CLIENT_RETRIES: Final[RetryPolicy] = RetryPolicy(waits=())


class Sending(StrEnum):
    """Where the sender stands, for the health line."""

    #: Sending is not turned on: nothing leaves the machine.
    OFF = "off"
    #: Turned on, and not yet through Heresay's handshake.
    STARTING = "starting"
    #: Through the handshake, sending what waits.
    SENDING = "sending"
    #: Heresay could not be reached or asked to wait; the sender tries again.
    WAITING = "waiting"
    #: The sender cannot send until its cause is mended and the server restarted; every item stays waiting.
    STOPPED = "stopped"


@dataclass(frozen=True, slots=True)
class SenderStatus:
    sending: Sending
    #: Why it waits or stopped, in words that never carry the key.
    problem: str | None = None
    #: When it waits, the instant it tries again.
    retry_at: datetime | None = None


OFF: Final[SenderStatus] = SenderStatus(Sending.OFF)


class Drained(StrEnum):
    """How one pass over the queue ended."""

    EMPTY = "empty"
    WAITING = "waiting"
    STOPPED = "stopped"


class _Stop(Exception):
    """The sender cannot go on until its cause is mended and the server restarted."""


class _Later(Exception):
    """Nothing more can go now; try again after a wait, of at least the seconds Heresay `asked` for."""

    def __init__(self, problem: str, *, asked: float | None = None) -> None:
        super().__init__(problem)
        self.asked = asked or 0.0


class _ReaderUnknown(Exception):
    """A tell was refused for its reader, which a Heresay reset since it was registered explains."""


class Sender:
    """Drains one queue to one Heresay, under one key.

    `client` makes the client once, at the first pass: a deployment's is built
    on its configured address, key and environment, and a test's on a mock
    transport, each with `CLIENT_RETRIES`. `sleep` is how it waits, and `now`
    dates its waits.
    """

    def __init__(
        self,
        outbox: Outbox,
        *,
        client: Callable[[], HeresayClient],
        now: Callable[[], datetime] = ambient.now,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        idle_seconds: float = IDLE_SECONDS,
    ) -> None:
        self._outbox = outbox
        self._make_client = client
        self._client: HeresayClient | None = None
        self._connected = False
        self._now = now
        self._sleep = sleep
        self._idle = idle_seconds
        self._wait = FIRST_WAIT_SECONDS
        #: What Heresay asked for at the last pass that could not go, in seconds.
        self._asked = 0.0
        self._readers: dict[tuple[str, str], str] = {}
        self._status = SenderStatus(Sending.STARTING)
        #: How many items the last pass over the queue sent, for the task board.
        self._last_sent = 0

    def status(self) -> SenderStatus:
        return self._status

    async def run(self, *, board: periodic.Board | None = None) -> None:
        """Send until cancelled, or until the sender must stop, reporting each pass over the queue to `board`.

        The board (`services.tasks`) is a reading for System › Tasks; its
        reports are guarded (`periodic.Reporter`), so one that raises never
        stops the sender.
        """
        reporter = periodic.Reporter(board, HERESAY_TASK, clock=self._now)
        reporter.register(
            title="Heresay sender",
            schedule=(
                f"{periodic.every(self._idle)} while nothing waits; after a send that could not go, "
                f"a wait from {periodic.every(FIRST_WAIT_SECONDS).removeprefix('Every ')} doubling to "
                f"{periodic.every(LONGEST_WAIT_SECONDS).removeprefix('Every ')}, or as long as Heresay asks, up to a day"
            ),
            interval_seconds=self._idle,
            wakes_early=False,
        )
        try:
            while True:
                reporter.begun()
                try:
                    drained = await self.drain()
                except Exception as exc:  # prawduct:allow prawduct/broad-except -- a dead sender stops telling in silence
                    log.exception("Heresay's sender raised, so it has stopped", extra={"event": "heresay.sender_raised"})
                    self._status = SenderStatus(Sending.STOPPED, f"the sender raised {type(exc).__name__}; see the log")
                    reporter.ended(periodic.Outcome.FAILED, f"Stopped: {self._status.problem}", next_in_seconds=None)
                    return
                if drained is Drained.STOPPED:
                    reporter.ended(periodic.Outcome.FAILED, f"Stopped: {self._status.problem}", next_in_seconds=None)
                    return
                wait = self._idle if drained is Drained.EMPTY else self._waited()
                if drained is Drained.EMPTY:
                    reporter.ended(periodic.Outcome.OK, self._sent_words(), next_in_seconds=wait)
                else:
                    reporter.ended(periodic.Outcome.FAILED, f"Waiting: {self._status.problem}", next_in_seconds=wait)
                await self._sleep(wait)
        finally:
            await self.close()

    def _sent_words(self) -> str:
        if self._last_sent:
            return f"Told Heresay {counted(self._last_sent, 'item')}; nothing more waits"
        return "Nothing waited"

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
            self._connected = False

    async def drain(self) -> Drained:
        """Send every waiting item, oldest first, until none waits, Heresay cannot take more now, or sending must stop."""
        sent = 0
        try:
            # Another process (`heresay replay`) may have changed what waits, so
            # every pass sums it from the file again, before anything that can
            # fail: the cap is then never checked against a count from before.
            await self._queue(self._outbox.recount)
            client = await self._connect()
            while True:
                waiting = await self._queue(lambda: self._outbox.next_waiting(1))
                if not waiting:
                    self._status = SenderStatus(Sending.SENDING)
                    return Drained.EMPTY
                if await self._send(client, waiting[0]):
                    sent += 1
                    # An item went: whatever wait came before is over, and the
                    # next one is a new outage, logged as such.
                    self._status = SenderStatus(Sending.SENDING)
                self._wait = FIRST_WAIT_SECONDS
        except _Stop as stop:
            log.error(  # noqa: TRY400 -- a stop is a known state, stated; its cause is in the message, not a traceback
                "Heresay's sender has stopped, and nothing more is sent until that is mended and the server restarted: %s",
                stop,
                extra={"event": "heresay.stopped", "problem": str(stop)},
            )
            self._status = SenderStatus(Sending.STOPPED, str(stop))
            return Drained.STOPPED
        except _Later as later:
            retry_at = self._now() + timedelta(seconds=max(self._wait, later.asked))
            # Once as a wait starts, and again where Heresay asks for a longer one than
            # it has: a day's wait must not look like the outage it began in.
            if self._status.sending is not Sending.WAITING or later.asked > max(self._wait, self._asked):
                log.warning(
                    "Heresay cannot take what waits for now, so it stays queued until %s: %s",
                    retry_at.isoformat(),
                    later,
                    extra={
                        "event": "heresay.unreachable",
                        "problem": str(later),
                        "wait_seconds": max(self._wait, later.asked),
                        "retry_at": retry_at.isoformat(),
                    },
                )
            self._asked = later.asked
            self._status = SenderStatus(Sending.WAITING, str(later), retry_at)
            return Drained.WAITING
        finally:
            self._last_sent = sent
            if sent:
                log.info("Heresay was told %d item(s)", sent, extra={"event": "heresay.sent", "count": sent})

    def _waited(self) -> float:
        """This wait, as long as Heresay asked for where that is longer; the next one is doubled, up to the cap."""
        wait = max(self._wait, self._asked)
        self._wait = min(self._wait * 2, LONGEST_WAIT_SECONDS)
        return wait

    # -- the handshake and the readers ----------------------------------------

    async def _connect(self) -> HeresayClient:
        if self._client is None:
            self._client = self._make_client()
        if not self._connected:
            try:
                handshake = await self._client.connect()
            except HeresayError as error:
                raise self._sender_error("the handshake", error) from error
            self._connected = True
            self._status = SenderStatus(Sending.SENDING)
            log.info(
                "Heresay's handshake passed: environment %s, product %s, contract %s",
                handshake.environment,
                handshake.product,
                ", ".join(each.version for each in handshake.contracts),
                extra={"event": "heresay.connected", "environment": handshake.environment, "product": handshake.product},
            )
        return self._client

    async def _reader(self, client: HeresayClient, name: str, release: str) -> str:
        """The id Heresay gave reader `name` at `release`: registered at its first item, kept until a tell is refused for it."""
        known = self._readers.get((name, release))
        if known is not None:
            return known
        try:
            reader = await client.register_reader(READER_KIND, name, release)
        except HeresayError as error:
            raise self._sender_error(f"registering reader {name} at {release}", error) from error
        self._readers[(name, release)] = reader.reader
        return reader.reader

    def _sender_error(self, doing: str, error: HeresayError) -> Exception:
        """What a failure of the handshake or a reader means: stop, or try again later. Never an item's refusal."""
        if isinstance(error, ContractMismatchError) or error.code in SENDER_REFUSED or not _again(error):
            return _Stop(f"Heresay refused {doing}: {error.code} ({_said(error)})")
        return _Later(f"{doing} failed: {error.code} ({_said(error)})", asked=error.retry_after)

    # -- one item -------------------------------------------------------------

    async def _send(self, client: HeresayClient, item: Item) -> bool:
        """Send one item and record how it ended; True when Heresay kept it.

        A tell refused for its reader is sent once more with the readers
        registered again: a Heresay reset since they were registered (a replay's
        case) no longer knows their ids. Refused again, the sender stops.
        """
        try:
            return await self._send_once(client, item)
        except _ReaderUnknown:
            self._readers.clear()
        try:
            return await self._send_once(client, item)
        except _ReaderUnknown as again:
            raise _Stop(f"Heresay refused the sender: {again}") from again

    async def _send_once(self, client: HeresayClient, item: Item) -> bool:
        body = dict(item.payload)
        name = body.get("reader")
        if not isinstance(name, str):
            raise _Stop(f"item {item.key} names no reader, so it cannot be sent as queued")
        body["reader"] = await self._reader(client, name, item.release)
        try:
            if item.kind is Kind.FETCH:
                body["search"] = await self._search_event(item)
                fetch_told = await client.tell_fetch(_as_sent(_fetch, body, item), idempotency_key=item.key)
                answer: dict[str, Any] = {
                    "request": fetch_told.request,
                    "document": fetch_told.document,
                    "document_new": fetch_told.document_new,
                    "replayed": fetch_told.replayed,
                    "store_state": fetch_told.stamp.store_state,
                }
            else:
                # Kept before the send: a replay whose first answer Heresay has
                # cleared carries no event id, and the fetches made for this
                # search must go with the id they went with before.
                before = await self._queue(lambda: self._outbox.answer_of(item.key))
                search_told = await client.tell_search(_as_sent(_search, body, item), idempotency_key=item.key)
                event = search_told.event if search_told.event is not None else (before or {}).get("event")
                answer = {"event": event, "replayed": search_told.replayed, "store_state": search_told.stamp.store_state}
        except HeresayError as error:
            return await self._failed(item, error)
        await self._queue(lambda: self._outbox.sent(item.key, answer))
        return True

    async def _failed(self, item: Item, error: HeresayError) -> bool:
        if _reader_unknown(error):
            raise _ReaderUnknown(f"{error.code} ({_said(error)})")
        if isinstance(error, ContractMismatchError) or error.code in SENDER_REFUSED:
            raise _Stop(f"Heresay refused the sender: {error.code} ({_said(error)})")
        if _again(error):
            later = _Later(f"{error.code} ({_said(error)})", asked=error.retry_after)
            try:
                await self._queue(lambda: self._outbox.failed(item.key, error=f"{error.code}: {_said(error)}"))
            except _Later as locked:
                # The locked file costs this attempt its place in the count, and not
                # what Heresay asked for.
                raise later from locked
            raise later
        if error.error_class != ITEM_CLASS:
            raise _Stop(f"Heresay refused the sender: {error.code}, class {error.error_class} ({_said(error)})")
        await self._queue(lambda: self._outbox.refused(item.key, code=error.code, message=_said(error)))
        log.warning(
            "Heresay refused a queued %s from %s; it is kept, with its code, for the record and never sent again",
            item.kind.value,
            item.source,
            extra={"event": "heresay.refused", "key": item.key, "source": item.source, "code": error.code},
        )
        return False

    async def _search_event(self, item: Item) -> str | None:
        """The event id to send as the fetch's `search`, or None when it goes unlinked."""
        if item.search_key is None:
            return None
        search_key = item.search_key
        linked = await self._queue(lambda: self._outbox.search_of(search_key))
        if linked.state is SearchState.WAITING:
            # A search is queued before every fetch made for it, and the queue is
            # sent oldest first, so this is a queue out of its own order.
            raise _Stop(f"fetch {item.key} is ahead of its search {item.search_key}, which is still waiting")
        # Only a told search carries its event; every other state goes unlinked.
        return linked.event

    async def _queue[T](self, step: Callable[[], T]) -> T:
        """One read or write of the queue, off the event loop: a locked queue waits, one that cannot be used stops the sender."""
        try:
            return await asyncio.to_thread(step)
        except Busy as exc:
            raise _Later(f"Heresay's queue is locked by another process for now: {exc}") from exc
        except Unusable as exc:
            raise _Stop(f"Heresay's queue cannot be used, so nothing more is sent: {exc}") from exc


def _again(error: HeresayError) -> bool:
    return error.retryable or error.code in TRY_AGAIN


def _reader_unknown(error: HeresayError) -> bool:
    """Whether a tell was refused for its reader: one Heresay no longer holds (a reset), or not this product's."""
    if error.code == "reader_not_allowed":
        return True
    return error.code == "not_found" and ("reader", "not_found") in error.errors


def _said(error: HeresayError) -> str:
    """The error's words, which never carry the key: the client puts only codes and the service's titles in them."""
    return str(error).removeprefix(f"{error.code}: ") or error.code


def _as_sent[T: (Fetch, Search)](build: Callable[[Mapping[str, Any]], T], body: Mapping[str, Any], item: Item) -> T:
    """The client's own object for `body`, refused unless it sends exactly `body`."""
    try:
        told = build(body)
        sent = told.wire()
    except (KeyError, TypeError, ValueError) as exc:
        raise _Stop(f"item {item.key} cannot be read as a {item.kind.value} ({type(exc).__name__}: {exc})") from exc
    if sent != body:
        raise _Stop(
            f"item {item.key} would not go out as it is queued: the client's {item.kind.value} no longer sends "
            "the queue's shape, so nothing is sent until Arrt is mended"
        )
    return told


def _instant(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


def _fetch(body: Mapping[str, Any]) -> Fetch:
    document = body["document"]
    retrieved_at = _instant(body["retrieved_at"])
    if retrieved_at is None:
        raise ValueError("a fetch needs the instant it was retrieved at")
    return Fetch(
        reader=body["reader"],
        witness_audience=body["witness_audience"],
        url_requested=body["url_requested"],
        url_final=body["url_final"],
        retrieved_at=retrieved_at,
        outcome=body["outcome"],
        reason=body["reason"],
        chars_read=body["chars_read"],
        chars_total=body["chars_total"],
        search=body["search"],
        published_at=_instant(body["published_at"]),
        etag=body["etag"],
        last_modified=_instant(body["last_modified"]),
        document=(
            None
            if document is None
            else Document(text=document["text"], sha256=document["sha256"], mime_type=document["mime_type"])
        ),
    )


def _search(body: Mapping[str, Any]) -> Search:
    retrieved_at = _instant(body["retrieved_at"])
    if retrieved_at is None:
        raise ValueError("a search needs the instant it was retrieved at")
    return Search(
        reader=body["reader"],
        provider=body["provider"],
        query=body["query"],
        scope=body["scope"],
        retrieved_at=retrieved_at,
        results=[
            SearchResult(
                rank=result["rank"],
                url=result["url"],
                title=result["title"],
                snippet=result["snippet"],
                score=result["score"],
            )
            for result in body["results"]
        ],
        duration_ms=body["duration_ms"],
        error=body["error"],
        degradation=body["degradation"],
    )
