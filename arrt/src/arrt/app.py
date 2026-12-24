"""The server's ASGI application: the UI and the MCP server, one process.

Both surfaces bind the same in-memory service layer, which is what makes the
thin-binding norm structurally easy rather than a rule someone has to remember.
A separate MCP process would need its own path to the catalogue and would
reintroduce exactly the divergence that norm exists to prevent. The cost
accepted is that the MCP surface goes down when the UI process does — tolerable
because both live on the server, whose downtime is invisible to the
household.

**The lifespan wiring below is load-bearing and its failure mode is total.**
Starlette does not run a mounted sub-app's lifespan, so a session manager
mounted without the host entering `run()` raises `RuntimeError: Task group is
not initialized` on *every* request. The SDK's own `streamable_http_app()` sets
that lifespan on the app it returns — which is precisely why mounting that app
under a host is silent: the correct lifespan exists, mounted where nothing runs
it. Driving the session manager from this application's own lifespan is what
makes the mount work.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Collection, Sequence
from contextlib import asynccontextmanager
from decimal import Decimal
from functools import partial
from typing import Final

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.types import Receive, Scope, Send

from arrt.ask.agent import Ask, ReplyCost
from arrt.config import DEFAULT_ASK_STEP_LIMIT, DEFAULT_BACKUP_INTERVAL_SECONDS
from arrt.http import api, ask, pages, player
from arrt.http.hosts import HostGuard
from arrt.library.acquisition.queue import start_acquisition_queue
from arrt.library.heresay.sender import Sender
from arrt.library.services.fact_sweep import start_fact_sweep
from arrt.library.services.finds import start_finds
from arrt.library.services.kept_scans import start_kept_scans
from arrt.library.services.scheduler import start_scheduler
from arrt.library.services.topic_sweep import start_topic_sweep
from arrt.mcp.server import build_server, dispatch
from arrt.persistence.backup import CatalogueBackup, start_backups
from arrt.persistence.discovery_records import CostStatus, SpendCategory
from arrt.services.container import Services
from arrt.services.errors import NotFound, ServiceError

log = logging.getLogger(__name__)

#: Where MCP clients connect. Frozen with the tool names — a client's server
#: config carries this URL.
MCP_PATH: Final[str] = "/mcp"

#: How long an MCP session may sit idle before the server reaps it.
#:
#: Without a value here sessions never expire, and each one holds an instance and
#: a live task for the life of the process. That is a growing collection with no
#: lifecycle on an always-on server whose systemd unit sets `MemoryMax`, so the
#: failure is an OOM-killed unit rather than a gradual slowdown — and the unit
#: restarting is exactly the event startup reconciliation exists to clean up
#: after. Half an hour is generous for a human-paced review session (the longest
#: designed wait is a 45-second long-poll) and short enough that a client which
#: simply went away does not hold anything until the next restart.
MCP_SESSION_IDLE_TIMEOUT_SECONDS: Final[float] = 1800.0

#: Where the client's stylesheet and script are served from.
STATIC_PATH: Final[str] = "/static"


async def _ended(task: asyncio.Task[None]) -> None:
    """Wait for a cancelled task; what it raised on its way out is logged, never let past the shutdown it is part of."""
    try:
        await task
    except asyncio.CancelledError:
        pass
    except Exception:  # prawduct:allow prawduct/broad-except -- a shutdown step; the jobs after it must still stop
        log.exception("Heresay's sender raised as it ended", extra={"event": "heresay.sender_raised"})


def _start_jobs(
    services: Services,
    *,
    sweep_topics: bool,
    fill_facts: bool,
    look_over_scans: bool,
    gather_finds: bool,
    acquire_queue: bool,
    schedule: bool,
    backup: CatalogueBackup | None,
    backup_interval_seconds: int,
) -> list[Callable[[], None]]:
    """Start each background job asked for, in this order; each one's halt, in the same order.

    Each reports its passes to the task board (`services.tasks`), which System › Tasks reads.
    """
    board = services.tasks
    halts: list[Callable[[], None]] = []
    if sweep_topics:
        halts.append(start_topic_sweep(services.topic_sweep, board=board))
    if fill_facts:
        halts.append(start_fact_sweep(services.fact_sweep, board=board))
    if look_over_scans:
        halts.append(start_kept_scans(services.kept_scans, board=board))
    if gather_finds:
        halts.append(start_finds(services.finds, board=board))
    if acquire_queue:
        halts.append(start_acquisition_queue(services.acquisition_queue, board=board))
    if schedule:
        halts.append(start_scheduler(services.scheduler, board=board))
    if backup is not None:
        halts.append(start_backups(backup, interval_seconds=backup_interval_seconds, board=board))
    return halts


def create_app(
    services: Services,
    *,
    sweep_topics: bool = False,
    fill_facts: bool = False,
    look_over_scans: bool = False,
    gather_finds: bool = False,
    acquire_queue: bool = False,
    schedule: bool = False,
    backup: CatalogueBackup | None = None,
    backup_interval_seconds: int = DEFAULT_BACKUP_INTERVAL_SECONDS,
    ask_model: BaseChatModel | None = None,
    ask_step_limit: int = DEFAULT_ASK_STEP_LIMIT,
    ask_tools: Sequence[BaseTool] = (),
    allowed_hosts: Collection[str] = frozenset(),
    heresay_sender: Sender | None = None,
) -> FastAPI:
    """Build the application around already-constructed services.

    They are injected rather than assembled here so that a test can run the real
    application against a scratch catalogue, and so that nothing at import time
    touches the filesystem.

    **Every background job is off unless a caller asks for it**, and the
    deployment entry point is what asks. A thread that writes is not something a
    test harness should acquire by constructing the application.

    **The topic sweep is off unless asked for**: a suite reading facet rows must
    not race a thread writing them. Asked for with no registry configured, it
    starts nothing and says so once.

    **Filling labels is off unless asked for (`fill_facts`), for the same
    reason**: it writes works a suite is reading, and asks museums about them.

    **So is looking over the scans already kept (`look_over_scans`)**, which writes
    what each shows and asks Commons for the picture to compare it with.

    **So are Today's finds (`gather_finds`)**, which ask the registry: without
    them the page says they are being gathered, or that no registry is configured.

    **The acquisition queue is off unless asked for, for the same reason and a
    stronger one**: it writes originals, renditions and spend rows behind a test
    that accepted a work, and with a live transport it would fetch from a museum.

    **The scheduler is off unless asked for (`schedule`), the strongest case of
    all**: its passes start discovery runs that spend with nobody watching. A
    suite drives a pass itself (`services.scheduler.run_pass()`).

    **Nothing is sent to Heresay without `heresay_sender`**, which `main` gives
    only when the owner has turned sending on. It runs as a task of this
    lifespan, beside the server's own work on the event loop, and is cancelled
    when the server stops; what it has not sent stays queued.

    **Ask answers nothing without `ask_model`**, the keyless deployment. Its
    agent is built here, over the same `dispatch` the MCP surface calls, so its
    tools cannot be wired to anything but these services. `ask_tools` are tools
    beside the surface's, such as web search.

    **Every route and mount but the Player's sits behind the Host and Origin
    guard** (`arrt.http.hosts`), installed as middleware so it wraps the MCP
    mount and the static files as well as the routes. The Player's routes take
    the wall's token instead. `allowed_hosts` are the names it answers to besides
    `localhost` and an IP address.
    """
    mcp_server = build_server(services)
    session_manager = StreamableHTTPSessionManager(
        app=mcp_server,
        session_idle_timeout=MCP_SESSION_IDLE_TIMEOUT_SECONDS,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Stopped in the reverse of the order started, each one only if asked for.
        halts = _start_jobs(
            services,
            sweep_topics=sweep_topics,
            fill_facts=fill_facts,
            look_over_scans=look_over_scans,
            gather_finds=gather_finds,
            acquire_queue=acquire_queue,
            schedule=schedule,
            backup=backup,
            backup_interval_seconds=backup_interval_seconds,
        )
        if backup is None:
            log.info("the catalogue will not be backed up; BACKUP_DIR is not set")
        else:
            log.info("backing up the catalogue every %ds", backup_interval_seconds)
        sending = (
            None
            if heresay_sender is None
            else asyncio.create_task(heresay_sender.run(board=services.tasks), name="heresay-sender")
        )
        try:
            async with session_manager.run():
                log.info("server ready; MCP server mounted at %s", MCP_PATH)
                yield
        finally:
            try:
                if sending is not None:
                    sending.cancel()
                    await _ended(sending)
            finally:
                # The jobs stop whatever the sender's task ended with.
                for halt in reversed(halts):
                    halt()

    app = FastAPI(
        title="Curation",
        description=(
            "Arrt, the household's art server: the Library and Programming, the browser interface, MCP and the Player's routes."
        ),
        lifespan=lifespan,
    )
    # Read by the HTTP handlers off application state. The services are built
    # once, at startup, over one open catalogue file — a per-request dependency
    # would advertise a lifetime they do not have.
    app.state.services = services
    app.state.ask = Ask(
        partial(dispatch, services),
        ask_model,
        step_limit=ask_step_limit,
        record_cost=partial(_record_ask_cost, services),
        local_tools=ask_tools,
        taste=services.taste.brief,
    )

    async def handle_mcp(scope: Scope, receive: Receive, send: Send) -> None:
        await session_manager.handle_request(scope, receive, send)

    app.mount(MCP_PATH, handle_mcp)

    @app.exception_handler(ServiceError)
    async def refused(request: Request, error: ServiceError) -> JSONResponse:
        """Turn a refused operation into the one error shape this surface returns.

        Registered here rather than caught per handler, which is what keeps every
        handler to unpack-call-format. The service layer draws one distinction,
        `NotFound`, and a per-error status table would be this surface inventing
        a taxonomy the layer below it does not have — and the message is already
        written to be shown to whoever asked.

        **`404` is `/api`'s alone.** The handler is the application's, so it also
        catches a refusal a Player's route meets (a client or wall forgotten
        between its admission and its write): those routes answer as the
        contract records (`player-contract.md`, `contract/transport.json`), and
        a refusal there stays `400` whatever its kind, as it was before
        `NotFound` existed.
        """
        log.info("refused: %s", error)
        on_api = request.url.path.startswith(f"{api.router.prefix}/")
        return api.service_error_response(str(error), not_found=on_api and isinstance(error, NotFound))

    @app.exception_handler(player.Refused)
    async def not_admitted(_: Request, error: player.Refused) -> JSONResponse:
        """A Player route's token did not open it: the contract's `401` or `403`.

        The routes declare admission as a dependency that raises this, so the
        refusal is decided once, here, and no Player handler branches on it.
        """
        return player.refusal(error.admission)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> PlainTextResponse:
        """Liveness for a container's healthcheck: the process is up and answering.

        Deliberately not `/api/health`, which reads the whole health panel — the
        wall's heartbeat, the backup's age, the queue — and so is the right page
        for a person and the wrong probe for a healthcheck that calls on a short
        interval for as long as the container runs. This touches nothing.

        When it stops answering, Docker marks the container unhealthy, and that
        is all: nothing in this repository restarts an unhealthy container, and
        the compose file's restart policy acts only when the process exits.
        """
        return PlainTextResponse("ok")

    app.include_router(api.router)
    app.include_router(ask.router)
    app.include_router(player.router)
    app.include_router(pages.router)
    app.mount(STATIC_PATH, pages.ClientFiles(directory=pages.STATIC_DIR), name="static")

    app.add_middleware(HostGuard, allowed_hosts=allowed_hosts, exempt=player.router.routes)

    return app


def _record_ask_cost(services: Services, cost: ReplyCost) -> None:
    """Write one Ask reply's cost to the spend ledger, beside discovery's and the mat's.

    What its calls were billed is one row, when that is more than nothing. Each
    call whose cost is not known is a row of its own at $0 marked unknown
    (`CostStatus.UNKNOWN`), never a known $0: a call the provider answered without
    saying what it cost, and a call sent and never answered (the reply was
    cancelled or failed while it ran). Either may have been billed
    (`ReplyCost.unknown_calls`).
    """
    if cost.cost_usd > 0:
        services.spend.record_spend(
            category=SpendCategory.ASK_TOKENS,
            cost_usd=cost.cost_usd,
            model_id=cost.model_id,
            input_tokens=cost.input_tokens,
            output_tokens=cost.output_tokens,
        )
    for _ in range(cost.unknown_calls):
        services.spend.record_spend(
            category=SpendCategory.ASK_TOKENS,
            cost_usd=Decimal(0),
            model_id=cost.unknown_model_id,
            cost_status=CostStatus.UNKNOWN,
        )
