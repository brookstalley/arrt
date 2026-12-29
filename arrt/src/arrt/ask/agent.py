"""Ask's agent: one thread, the surface's tools in `ASK_SCOPE`, replies streamed as 3tears events.

**The agent is a third thin binding over the services**, beside the MCP tools
and the HTTP handlers. It is offered the MCP surface's own tool definitions,
whole, and each call goes to the same `dispatch` an MCP client's call reaches,
in-process rather than over HTTP. An action outside `ASK_SCOPE` is answered
with a teaching error naming what is in scope, and is never dispatched.

**The stream is 3tears' vocabulary, unchanged**, one event per line:
`stream_start`, `stream_token`, `tool_call_start` and `tool_call_end`, then
exactly one of `stream_end` or `stream_error`. The lifecycle is driven here
rather than by `StreamingResponse.run_graph`, which emits no tool events and
ends without the reply's cost.

**Threads live in memory and a restart forgets them** (the owner,
2026-10-08: "nobody will care if old ones are just gone"). At most
`THREADS_KEPT` are held, the least recently used dropped first.
"""

import asyncio
import json
import logging
import time
import weakref
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, AgentState, ModelCallLimitMiddleware, hook_config
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, RemoveMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, StructuredTool
from threetears.langgraph.streaming import CANCELLED_ERROR_CODE, DEFAULT_ERROR_CODE, StreamingResponse

from arrt import clock as ambient
from arrt.ask.cards import cards_for, proposals_in, scans_in
from arrt.ask.prompt import ASK_SCOPE, ask_system
from arrt.library.discovery.openrouter import budget_spent, names_the_key_limit
from arrt.library.services.spend import SpendTotal
from arrt.mcp.envelope import IMAGE_BLOCKS
from arrt.mcp.registry import HELP_ACTION
from arrt.mcp.server import tool_definitions
from arrt.services.threads import CallPool, ask_pool

log = logging.getLogger("arrt.ask")

#: How many threads the server holds. Each holds every message of its thread,
#: tool results included, on a server with a memory cap; twenty is more than
#: one household has open at once.
THREADS_KEPT: Final[int] = 20

#: The terminal code for a reply stopped at the step limit. Its own code rather
#: than 3tears' `AGENT_FAILED`, because the client says something different:
#: the agent ran out of steps, nothing broke.
STEP_LIMIT_CODE: Final[str] = "STEP_LIMIT"

#: The stream's error code when the provider refused at the key's credit limit.
BUDGET_SPENT_CODE: Final[str] = "BUDGET_SPENT"

#: OpenRouter's status for a call refused because the key's credit limit is
#: spent (`openrouter-api-findings.md` § Exhaustion is 403).
_KEY_SPENT_STATUS: Final[int] = 403

#: The statuses with which a provider has not said a call cost nothing: a
#: gateway or the provider gave up on it, and the model may have run.
_UNSETTLED_FROM: Final[int] = 500
_REQUEST_TIMEOUT: Final[int] = 408

#: How many of a thread's turns the model is sent and the thread keeps. Every
#: reply resends what the thread holds, tool results included, so an unbounded
#: thread would cost more each reply and in time pass the model's context. Ten
#: is several directions' worth; the oldest go first, whole turns at a time.
TURNS_REMEMBERED: Final[int] = 10

#: Graph steps allowed per model call: far more than one call takes, so only the call limit binds.
_GRAPH_STEPS_PER_CALL: Final[int] = 10

#: The tool whose `set` records taste, counted in the reply's log line.
_TASTE_TOOL: Final[str] = "art_taste"

#: One call to the surface: a tool name and its arguments in, a payload out.
Dispatch = Callable[[str, Mapping[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class ReplyCost:
    """What one reply was billed, summed over its model calls, as the provider reported it.

    A call that reported no cost adds nothing to `cost_usd` and is one of
    `unknown_calls`: the provider answered it and never said what it cost, so it
    may have been billed, and the ledger records it as unknown, never as a
    known $0.
    """

    cost_usd: Decimal
    #: The model the provider says answered, which can differ from the one asked
    #: for; None when its calls named more than one, or none.
    model_id: str | None
    input_tokens: int | None
    output_tokens: int | None
    #: The model calls whose cost is not known: those answered with no cost on
    #: them (`_Tally.uncosted`), and those sent and never answered (the reply
    #: was cancelled or failed while they ran, with no refusal from the provider
    #: to say they cost nothing). Each may have been billed; none is in `cost_usd`.
    unknown_calls: int = 0
    #: The model those calls named, the one answering or the one asked for,
    #: when they all named the same one.
    unknown_model_id: str | None = None


#: Where a reply's cost is written: the spend ledger, so the month's total
#: includes what Ask spent (the owner, 2026-10-09).
RecordCost = Callable[[ReplyCost], None]


@dataclass
class Turn:
    """One thing the curator said, and every event the reply sent, as sent."""

    asked: str
    events: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Thread:
    id: str
    #: What the model is given next time: every message so far, tool results included.
    messages: list[AnyMessage] = field(default_factory=list)
    turns: list[Turn] = field(default_factory=list)
    #: The reply that holds the thread, while one runs: a thread answers one
    #: thing at a time. A token rather than a flag, so a reply releasing it late
    #: cannot release a newer one's.
    claim: object | None = None

    @property
    def replying(self) -> bool:
        return self.claim is not None


class Threads:
    """The threads held in memory, the least recently used dropped first past `kept`."""

    def __init__(self, kept: int = THREADS_KEPT) -> None:
        self._kept = kept
        self._threads: OrderedDict[str, Thread] = OrderedDict()

    def open(self) -> Thread:
        thread = Thread(id=ambient.new_id())
        self._threads[thread.id] = thread
        while len(self._threads) > self._kept:
            self._threads.popitem(last=False)
        return thread

    def get(self, thread_id: str) -> Thread | None:
        thread = self._threads.get(thread_id)
        if thread is not None:
            self._threads.move_to_end(thread_id)
        return thread


class Ask:
    """The agent and its threads. Built once per process; `model=None` is a deployment with no key."""

    def __init__(
        self,
        dispatch: Dispatch,
        model: BaseChatModel | None,
        *,
        step_limit: int,
        record_cost: RecordCost,
        local_tools: Sequence[BaseTool] = (),
        threads: Threads | None = None,
        taste: Callable[[], str] = lambda: "",
        pool: CallPool | None = None,
    ) -> None:
        self._dispatch = dispatch
        self._record_cost = record_cost
        #: The household's taste as `describe_taste` renders it, read afresh for
        #: every reply so a judgment recorded in one is in the next one's prompt.
        self._taste = taste
        self._model = model
        self._step_limit = step_limit
        #: Ask's own threads, for its tool calls and its taste read (`services/threads.py`).
        self._pool = pool or ask_pool()
        self._tools = [*surface_tools(dispatch, pool=self._pool), *local_tools]
        self.threads = threads or Threads()

    @property
    def available(self) -> bool:
        return self._model is not None

    def reply(self, thread: Thread, words: str) -> AsyncIterator[bytes]:
        """Answer `words` in `thread`, one NDJSON line per event.

        The caller checks `available` and `replying` first. This claims the
        thread before it returns, with no await in between, so a second send
        arriving while this one streams is refused.

        The claim is released by the stream's end, or, for a stream the server
        drops before it first reads it (a client gone while the response
        starts), when that stream is collected. Without the second, the thread
        would refuse every send until it was evicted.
        """
        claim = object()
        thread.claim = claim
        lines = self._lines(thread, words, claim)
        weakref.finalize(lines, _release, thread, claim)
        return lines

    async def _lines(self, thread: Thread, words: str, claim: object) -> AsyncIterator[bytes]:
        turn = Turn(asked=words)
        thread.turns.append(turn)
        del thread.turns[:-TURNS_REMEMBERED]
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        task = asyncio.create_task(self._run(thread, words, queue))
        try:
            while (line := await queue.get()) is not None:
                turn.events.append(json.loads(line))
                yield line + b"\n"
            await task
        finally:
            # The client went away mid-reply: stop spending on an answer nobody reads.
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            _release(thread, claim)

    async def _run(self, thread: Thread, words: str, queue: asyncio.Queue[bytes | None]) -> None:
        started = time.monotonic()
        stream = StreamingResponse(
            transport=_Lines(queue), correlation_id=UUID(ambient.new_id()), conversation_id=UUID(thread.id)
        )
        tally = _Tally()
        sent = [*_recent(thread.messages, TURNS_REMEMBERED - 1), HumanMessage(words)]
        ended = "answered"
        # What ended the reply other than an answer, read for whether a call
        # still running then was answered (`_answered`).
        stopped_by: BaseException | None = None
        try:
            await stream.start()
            # On one of Ask's threads, as every tool call is: the service layer is synchronous.
            system = ask_system(await self._pool.run(self._taste))
            assert self._model is not None  # noqa: S101 -- `reply`'s caller checked `available`, which is this
            agent = create_agent(
                self._model,
                self._tools,
                system_prompt=system,
                # What follows the model runs last to first, so the limit has counted a call
                # before it is asked for again: the other way round it never would.
                middleware=[_AskAgain(), ModelCallLimitMiddleware(run_limit=self._step_limit, exit_behavior="error")],
            )
            # The graph's own step bound is set far past the call limit, so the call
            # limit is the one that binds. Each model call costs several graph steps
            # (the middleware's, the model's, the tools'), and LangGraph's default of
            # 25 stops an eight-call reply as a fault rather than at its limit.
            config: RunnableConfig = {"recursion_limit": _GRAPH_STEPS_PER_CALL * (self._step_limit + 1)}
            async for event in agent.astream_events({"messages": [*sent]}, config=config, version="v2"):
                await tally.take(event, stream)
            answer = stream.accumulated_content
            await stream.end(
                metadata={
                    "cost_usd": tally.cost_usd,
                    "uncosted": tally.uncosted,
                    # The figure in words, the one writer's (`SpendTotal.words`):
                    # "at least" when a call reported no cost.
                    "summary": tally.spend.words,
                    "steps": tally.steps,
                    "cards": cards_for(answer, tally.payloads),
                    "proposals": proposals_in(tally.payloads),
                    "scans": scans_in(tally.payloads),
                }
            )
        except ModelCallLimitExceededError as exc:
            stopped_by = exc
            ended = "step_limit"
            await stream.error(code=STEP_LIMIT_CODE, message=_stopped_sentence(self._step_limit, tally))
        except asyncio.CancelledError as exc:
            stopped_by = exc
            ended = "cancelled"
            await stream.error(code=CANCELLED_ERROR_CODE, message="The reply was stopped.")
            raise
        except Exception as exc:  # prawduct:allow prawduct/broad-except -- reply boundary: a fault ends the stream with an error
            stopped_by = exc
            if _refused_at_the_cap(exc):
                ended = "budget_spent"
                await stream.error(code=BUDGET_SPENT_CODE, message=budget_spent(str(getattr(exc, "message", exc))))
            else:
                ended = "failed"
                log.exception("ask reply failed in thread %s", thread.id)
                await stream.error(code=DEFAULT_ERROR_CODE, message=f"Ask could not answer: {type(exc).__name__}.")
        finally:
            # A reply stopped before it wrote anything is still a turn the model
            # must see next time, and an empty assistant message is one a provider
            # may refuse; so it says what happened instead.
            said = stream.accumulated_content or f"(I stopped without answering: {ended}.)"
            thread.messages = _recent(tally.messages or [*sent, AIMessage(said)], TURNS_REMEMBERED)
            tally.settle_open_calls(stopped_by)
            try:
                # However the reply ended, what its calls were billed was spent: a
                # reply stopped at the step limit, refused, or abandoned by its
                # client still cost what it cost before it stopped.
                self._record(tally, thread)
            finally:
                self._log_reply(thread, ended, tally, started)
                await queue.put(None)

    def _log_reply(self, thread: Thread, ended: str, tally: _Tally, started: float) -> None:
        log.info(
            "ask reply thread=%s ended=%s steps=%d tool_calls=%d taste_writes=%d cost_usd=%.5f uncosted=%d "
            "unanswered=%d seconds=%.1f",
            thread.id,
            ended,
            tally.steps,
            tally.tool_calls,
            tally.taste_writes,
            tally.cost_usd,
            tally.uncosted,
            tally.unanswered,
            time.monotonic() - started,
        )

    def _record(self, tally: _Tally, thread: Thread) -> None:
        """Write the reply's cost to the spend ledger, if it was billed anything or may have been.

        Called synchronously, from the reply's last step: it is a row or two, and a
        reply being cancelled must not cancel the record of what it spent, which
        awaiting a worker thread from a cancelled task could. A call the reply
        left running when it stopped is recorded too, as one whose cost is
        unknown (`ReplyCost.unknown_calls`).

        Any failure is logged and the reply still ends. The store refuses in more
        than one vocabulary (a `ServiceError` for what it understands, the
        driver's own error for a file that is read-only, locked or full), and
        either escaping here would leave the client's stream without its last
        line and the thread claimed.
        """
        if tally.cost <= 0 and not tally.spend.unknown_calls:
            return
        try:
            self._record_cost(tally.reply_cost())
        except Exception:  # prawduct:allow prawduct/broad-except -- reply boundary: log it, end the stream
            log.exception("ask reply in thread %s spent %s but its cost was not recorded", thread.id, tally.cost)


def _refused_at_the_cap(exc: Exception) -> bool:
    """Whether the provider refused because the key's credit limit is spent.

    OpenRouter answers that with a 403 whose message names the key's limit
    ("Key limit exceeded", `openrouter-api-findings.md`, measured 2026-08-02).
    It also answers 403 when a moderated model flags the input, so the message
    is read as well as the status. Both are read off the error rather than its
    type, so this module imports no HTTP client: the model is injected, and the
    network is its.
    """
    return getattr(exc, "status_code", None) == _KEY_SPENT_STATUS and names_the_key_limit(str(getattr(exc, "message", "")))


def _answered(stopped_by: BaseException | None) -> bool:
    """Whether what stopped a reply was the provider answering the call it stopped in.

    An error carrying a status below 500, other than 408, is the provider's
    refusal (a 403 at the key's limit, a 400, a 429): answered, and a refused
    call costs nothing. No status (a timeout, a dropped connection, a
    cancellation), a 5xx or a 408 is a call that may have run and been billed
    with nobody told: unanswered. Read off the error, not its type, for the
    reason `_refused_at_the_cap` is.
    """
    status = getattr(stopped_by, "status_code", None)
    return isinstance(status, int) and status < _UNSETTLED_FROM and status != _REQUEST_TIMEOUT


def _release(thread: Thread, claim: object) -> None:
    """End `claim`'s hold on the thread, unless a newer reply holds it now."""
    if thread.claim is claim:
        thread.claim = None


def _recent(messages: list[AnyMessage], turns: int) -> list[AnyMessage]:
    """The last `turns` turns of `messages`, each from the curator's words on.

    Cut only where the curator spoke, so a tool result is never sent without
    the call it answers.
    """
    if turns <= 0:
        return []
    starts = [index for index, message in enumerate(messages) if isinstance(message, HumanMessage)]
    return messages[starts[-turns] :] if len(starts) >= turns else messages


class _Lines:
    """A 3tears `StreamTransport` that hands each event to the HTTP response's generator."""

    def __init__(self, queue: asyncio.Queue[bytes | None]) -> None:
        self._queue = queue

    async def publish(self, payload: bytes) -> None:
        await self._queue.put(payload)


class _AskAgain(AgentMiddleware[Any, None, Any]):
    """Asks the model again when what came back holds neither an answer nor a call that can be made.

    LangChain ends its loop at a message with no tool calls, and the curator would be left
    with a blank answer. A call whose arguments cannot be read is not one: it is set aside
    in `invalid_tool_calls`. The evaluation met this once in seven placings of 61 works
    (2026-12-29), where a reply is read whole; read as a stream, as here, a garbled call is
    mostly mended, and one that is not an object at all still ends the loop. LangChain tells
    the model which call it could not read as it asks again; a message with nothing in it is
    taken back first, since a provider may refuse one. The step limit counts each asking.

    A model may answer beside its last call and then have nothing to add, and may as well say
    there only what it is about to do. Nothing tells the two apart, so it is asked once more,
    and a second empty message in the same place ends the reply on the words it has. One made
    for each reply, since it remembers that place.
    """

    def __init__(self) -> None:
        super().__init__()
        #: How many messages there were when the last empty one came.
        self._empty_at: int | None = None

    @hook_config(can_jump_to=["model", "end"])
    def after_model(self, state: AgentState[Any], runtime: object) -> dict[str, Any] | None:
        del runtime  # LangChain passes it by this name, and nothing here reads it.
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or last.tool_calls:
            return None
        if last.invalid_tool_calls:
            log.warning("ask was sent a call it could not read, and asks again", extra={"event": "ask.unreadable_call"})
            return {"jump_to": "model"}
        if _text_of(last.content).strip():
            return None
        again = self._empty_at == len(state["messages"])
        self._empty_at = len(state["messages"])
        ends = again and _said_since_the_curator(state["messages"])
        log.warning(
            "ask was sent an empty reply, and %s",
            "ends with what was said before it" if ends else "asks again",
            extra={"event": "ask.empty_reply", "ends": ends},
        )
        return {"jump_to": "end" if ends else "model", "messages": [RemoveMessage(id=last.id or "")]}


def _said_since_the_curator(messages: Sequence[AnyMessage]) -> bool:
    """Whether the reply under way has any words in it yet."""
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return False
        if isinstance(message, AIMessage) and _text_of(message.content).strip():
            return True
    return False


@dataclass
class _Tally:
    """What one reply did, read off the graph's events as they pass."""

    steps: int = 0
    tool_calls: int = 0
    #: Taste the agent recorded. Threads are not stored, so this count, beside
    #: the thread id and the time, is what says Ask wrote a judgment at all.
    taste_writes: int = 0
    #: What the calls that reported a cost were billed, summed exactly: the
    #: ledger holds money as Decimal, and the stream shows its float.
    cost: Decimal = Decimal(0)
    #: Calls the provider answered without saying what they cost, and the
    #: models that answered them: each may have been billed, unknown how much.
    uncosted: int = 0
    uncosted_models: set[str] = field(default_factory=set)
    #: Calls left running when the reply stopped and not answered by the
    #: provider (`settle_open_calls`): each may have been billed, unknown how much.
    unanswered: int = 0
    unanswered_models: set[str] = field(default_factory=set)
    #: Every model the provider said answered one of this reply's calls.
    models: set[str] = field(default_factory=set)
    input_tokens: int | None = None
    output_tokens: int | None = None
    payloads: list[object] = field(default_factory=list)
    messages: list[AnyMessage] = field(default_factory=list)
    _started: dict[str, float] = field(default_factory=dict)
    #: Each model call started and not yet ended, by run id, with the model it
    #: asked for when the binding said.
    _calling: dict[str, str | None] = field(default_factory=dict)

    async def take(self, event: Mapping[str, Any], stream: StreamingResponse) -> None:
        kind = event["event"]
        data = event.get("data") or {}
        if kind == "on_chat_model_stream":
            token = _text_of(data["chunk"].content)
            if token:
                await stream.emit_token(token)
        elif kind == "on_chat_model_start":
            asked = (event.get("metadata") or {}).get("ls_model_name")
            self._calling[event["run_id"]] = asked if isinstance(asked, str) and asked else None
        elif kind == "on_chat_model_end":
            self._calling.pop(event["run_id"], None)
            self._count_call(data.get("output"))
        elif kind == "on_tool_start":
            self.tool_calls += 1
            self._started[event["run_id"]] = time.monotonic()
            arguments = data.get("input")
            self.taste_writes += _records_taste(event["name"], arguments)
            summary = said(event["name"], arguments)
            await stream.emit_tool_call_start(tool_name=event["name"], arguments_summary=summary)
        elif kind in {"on_tool_end", "on_tool_error"}:
            elapsed = time.monotonic() - self._started.pop(event["run_id"], time.monotonic())
            payload = _payload_of(data.get("output")) if kind == "on_tool_end" else None
            if payload is not None:
                self.payloads.append(payload)
            succeeded = kind == "on_tool_end" and not (isinstance(payload, Mapping) and payload.get("success") is False)
            await stream.emit_tool_call_end(tool_name=event["name"], success=succeeded, elapsed_ms=int(elapsed * 1000))
        elif kind == "on_chain_end" and not event.get("parent_ids"):
            output = data.get("output")
            if isinstance(output, Mapping) and isinstance(output.get("messages"), list):
                self.messages = list(output["messages"])

    def _count_call(self, output: object) -> None:
        """One model call's step, cost, model and tokens, read off the message it answered with."""
        self.steps += 1
        metadata = getattr(output, "response_metadata", None) or {}
        cost = metadata.get("cost")
        name = metadata.get("model_name")
        named = name if isinstance(name, str) and name else None
        if isinstance(cost, int | float):
            # Through its text, so 0.0012 is recorded as 0.0012 and not as the double nearest it.
            self.cost += Decimal(str(cost))
        else:
            self.uncosted += 1
            if named is not None:
                self.uncosted_models.add(named)
        if named is not None:
            self.models.add(named)
        usage = getattr(output, "usage_metadata", None) or {}
        self.input_tokens = _added(self.input_tokens, usage.get("input_tokens"))
        self.output_tokens = _added(self.output_tokens, usage.get("output_tokens"))

    def settle_open_calls(self, stopped_by: BaseException | None) -> None:
        """Count the calls still running when the reply stopped as unanswered, unless the provider answered.

        Once, at the reply's end. A reply that answered has no call running; one
        stopped by the provider's refusal had its last call answered, at no cost.
        """
        if self._calling and not _answered(stopped_by):
            self.unanswered += len(self._calling)
            self.unanswered_models.update(model for model in self._calling.values() if model)
        self._calling.clear()

    @property
    def cost_usd(self) -> float:
        return float(self.cost)

    @property
    def spend(self) -> SpendTotal:
        """What the reply was billed and how sure that is: every call whose cost is not known counted apart.

        The one writer's figure (`SpendTotal.words`) for every sentence about the
        reply's cost, the stream's `summary` and the step limit's alike, and the
        count the ledger's unknown rows are written from (`reply_cost`).
        """
        return SpendTotal(cost_usd=self.cost, unknown_calls=self.uncosted + self.unanswered)

    def reply_cost(self) -> ReplyCost:
        # One model when every call named the same one. A row naming the last of
        # several would attribute the whole reply's cost to it.
        model_id = next(iter(self.models)) if len(self.models) == 1 else None
        unknown_models = self.unanswered_models | self.uncosted_models
        asked = next(iter(unknown_models)) if len(unknown_models) == 1 else None
        return ReplyCost(
            cost_usd=self.cost,
            model_id=model_id,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            unknown_calls=self.spend.unknown_calls,
            unknown_model_id=asked,
        )


def _added(total: int | None, count: object) -> int | None:
    """`total` plus `count`, where either may be unreported; unreported throughout stays None, not zero."""
    if not isinstance(count, int):
        return total
    return count if total is None else total + count


def _records_taste(tool: str, arguments: object) -> bool:
    """Whether a tool call is the one write Ask may make: `art_taste`'s `set`."""
    return tool == _TASTE_TOOL and isinstance(arguments, Mapping) and arguments.get("action") == "set"


def surface_tools(
    dispatch: Dispatch, scope: Mapping[str, frozenset[str]] = ASK_SCOPE, *, pool: CallPool | None = None
) -> list[BaseTool]:
    """The MCP surface's tools in `scope`, as LangChain tools calling `dispatch` on a thread of `pool`.

    The definitions are the surface's own, whole: the agent reads every action a
    tool has. The thread is there because the service layer is synchronous and
    one of its calls holds for up to 45 seconds; on the event loop that would
    stop every other request in the process. The pool is Ask's own, never
    MCP's, so MCP's held calls never leave Ask's calls waiting; None is a pool
    of `ASK_CALL_THREADS` for these tools alone.
    """
    threads = pool or ask_pool()
    return [
        StructuredTool(
            name=definition.name,
            description=definition.description or "",
            args_schema=definition.inputSchema,
            coroutine=_caller(dispatch, definition.name, scope, threads),
        )
        for definition in tool_definitions()
        if definition.name in scope
    ]


def _caller(dispatch: Dispatch, name: str, scope: Mapping[str, frozenset[str]], threads: CallPool) -> Callable[..., Any]:
    async def call(**arguments: object) -> str:
        refused = outside(scope, name, arguments.get("action"))
        payload = refused if refused is not None else await threads.run(dispatch, name, arguments)
        # Pictures travel as image blocks on the MCP wire and are not relayed to the model here.
        return json.dumps({key: value for key, value in payload.items() if key != IMAGE_BLOCKS}, default=str)

    return call


def outside(scope: Mapping[str, frozenset[str]], tool: str, action: object) -> dict[str, Any] | None:
    """The teaching error for an action outside `scope`, or None for one inside it."""
    allowed = scope.get(tool)
    if allowed is not None and (action == HELP_ACTION or action in allowed):
        return None
    available = sorted(f"{name}(action='{each}')" for name, actions in scope.items() for each in actions)
    return {
        "success": False,
        "error": f"{tool}(action={action!r}) is not available here. Available: {', '.join(available)}.",
    }


#: What each tool call is called in the thread, in the curator's words.
_SAID: Final[Mapping[tuple[str, str], str]] = {
    ("art_discovery", "search"): "Searching Wikidata for “{q}”",
    ("art_discovery", "find_topics"): "Looking for topics named “{q}”",
    ("art_discovery", "artist"): "Reading an artist's entry on Wikidata",
    ("art_discovery", "similar_artists"): "Finding artists like them",
    ("art_discovery", "work"): "Reading a work's entry on Wikidata",
    ("art_discovery", "topic"): "Reading a topic's works and artists",
    ("art_discovery", "source_plugins"): "Checking which museums art can come from",
    ("art_catalogue", "list"): "Looking through your collection",
    ("art_catalogue", "get"): "Reading a work in your collection",
    ("art_catalogue", "topics"): "Looking at your collection's topics",
    ("art_catalogue", "topic"): "Looking at a topic in your collection",
    ("art_theme", "list"): "Looking at your themes",
    ("art_theme", "propose"): "Arranging your collection by {arranged_by}",
    ("art_scans", "small"): "Finding the works too small for your walls",
    ("art_scans", "look"): "Asking the museums for bigger scans",
    ("art_scans", "status"): "Reading what bigger scans were found",
    ("art_taste", "list"): "Reading your taste",
    ("art_taste", "set"): "Recording your taste: {sentiment} “{value}”",
}


def said(tool: str, arguments: object) -> str:
    """One line for a tool call, as the thread shows it while the agent works."""
    if not isinstance(arguments, Mapping):
        arguments = {}
    if tool.rsplit(".", 1)[-1] == "web_search":  # 3tears names it `threetears.web_search`
        return f"Searching the web for “{arguments.get('query', '')}”"
    action = str(arguments.get("action"))
    if action == HELP_ACTION:
        return f"Reading how {tool} works"
    template = _SAID.get((tool, action))
    if template is None:
        return f"Trying {tool} {action}"
    return template.format(
        q=arguments.get("q", ""),
        sentiment=arguments.get("sentiment", ""),
        value=arguments.get("value", ""),
        arranged_by=arguments.get("arranged_by", ""),
    )


def _stopped_sentence(limit: int, tally: _Tally) -> str:
    # The one writer's figure (`SpendTotal.words`): "at least" when a step said no cost.
    spent = f" It cost {tally.spend.words}." if tally.steps else ""
    return f"Ask stopped after {limit} steps without finishing an answer. Try asking for less at once.{spent}"


def _payload_of(output: object) -> object:
    """The JSON a tool returned, from the `ToolMessage` LangGraph hands back; None for one that is not JSON."""
    content = getattr(output, "content", output)
    if not isinstance(content, str):
        return None
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return None


def _text_of(content: object) -> str:
    """A streamed chunk's text, across the shapes providers send it in."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(block.get("text", "") for block in content if isinstance(block, dict))
    return ""
