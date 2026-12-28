"""The server's log shape, and the run id every line inside a run carries.

**Failure here is silent by construction**: the only feedback channel the
household has is a picture on a wall, and a stalled loader is indistinguishable
from a working one showing a static image. Logs are the primary signal, which
makes their shape load-bearing rather than cosmetic.

**One line is one JSON object.** A discovery run fans one curator action out
across minutes and many external calls, and reconstructing it from prose means
grepping for a substring and hoping the message text has not been reworded. A
machine-readable line means `journalctl | jq 'select(.run_id == "...")'` returns
the run and nothing else. Nothing is exported anywhere: there is no collector, no
metrics store and no tracing backend, and an exporter with no collector is
machinery pretending to be observability.

**`run_id` is bound, not passed.** It rides a context variable and is stamped
onto every record by a filter, so a module that logs inside a run carries the
correlation key without knowing it exists. The alternative — threading the id
into every call site that might log — is a discipline, and a discipline is
exactly what one forgotten call site defeats. The lines that go missing that way
are the ones logged from deep inside a failure, which are the ones worth having.

**No secret may ever reach a line here.** This repository is public and log
excerpts are what gets pasted into an issue. Nothing in this module reads the
environment or renders a configuration object; what is logged is what a call site
passed. **Every URL's query string is cut from the finished line**, message,
fields and traceback alike, because that is where a paid source's key travels,
and a source plugin's URLs and error text reach lines this repository's authors
never wrote (`source-plugins.md`). Cutting it here, once, covers every call site,
including the next one. Prompts, intents and model output are not secrets and may be logged
freely — they carry artwork metadata and curatorial intent, nothing personal.

**A Player's successful poll writes no access line.** uvicorn logs one line per
request on `uvicorn.access`, which reaches the handler below. A wall's Player asks
for its manifest and its label every second, so one wall wrote about 170,000 lines
a day, and the `run_id` lines this shape exists for sat in that haystack. A request
to a Player's route answered `2xx` or `304` is dropped by `QuietPlayerPolls`;
a refusal, a missing feed and every request to any other route keep their line,
because those are the ones somebody reads the log for.

**The newest lines are kept in memory too** (`LogRing`), for System › Logs and
`art_display(action='logs')`: the same lines, formatted by the same
`JsonFormatter`, so what the page shows is what the journal holds, scrubbed
alike. Since this server started, and bounded: the oldest goes first. The
journal stays the record; the ring is the last few thousand lines of it, for
someone who cannot reach the container's output. **One kind of line is left
to the journal alone**: the access line of a request that was answered
(`QuietAnsweredRequests`), because the browser client's own requests would
otherwise be most of what the ring holds.
"""

import json
import logging
import re
import threading
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Final

#: The correlation key for the run currently being worked on, if any. A context
#: variable rather than a thread local because it must survive both — the run
#: lifecycle runs on a worker thread while surfaces answer on others, and a
#: context variable is the one mechanism that behaves under both.
_RUN_ID: ContextVar[str | None] = ContextVar("curation_run_id", default=None)

#: The work a look is asking the image sources about (`library/services/look.py`),
#: bound as `run_id` is and for its reason: a look fans one page's question out
#: across every source, on threads of its own, and its lines are found by this.
_LOOK_QID: ContextVar[str | None] = ContextVar("curation_look_qid", default=None)

#: What every line carries. Ordered so a raw line reads left to right the way a
#: person scans one: when, how bad, where from, what happened.
_ALWAYS: Final[tuple[str, ...]] = ("time", "level", "logger", "message")

#: `LogRecord`'s own attributes. Anything a call site passes through `extra=`
#: lands on the record beside these, and the only way to tell the two apart is to
#: know the built-in set — so it is written out rather than guessed at. Built
#: from a real record so a Python release adding an attribute cannot turn it into
#: a field that appears in every log line.
_BUILT_IN: Final[frozenset[str]] = frozenset(
    vars(logging.LogRecord(name="", level=0, pathname="", lineno=0, msg="", args=(), exc_info=None))
) | {"message", "asctime", "taskName"}


#: The Player's routes as `contract/routes.json` spells them, which `http/player.py`
#: mounts. Kept here and not read from the router, because this module is imported
#: by the Library and may not import the HTTP surface; `tests/unit/test_logs.py`
#: holds the two lists equal, so a route added to one and not the other fails by name.
PLAYER_ROUTE_TEMPLATES: Final[tuple[str, ...]] = (
    "/client",
    "/client/heartbeat",
    "/walls/{wall_id}/manifest/v{major}",
    "/walls/{wall_id}/heartbeat",
    "/labels/{label_id}",
    "/media/sha256-{sha256}",
)


def _route_pattern(template: str) -> re.Pattern[str]:
    """`template` as a pattern: each `{field}` is one path segment's worth of anything but `/`."""
    return re.compile("[^/]+".join(re.escape(part) for part in re.split(r"\{[^}]*\}", template)))


_PLAYER_ROUTES: Final[tuple[re.Pattern[str], ...]] = tuple(_route_pattern(template) for template in PLAYER_ROUTE_TEMPLATES)


#: uvicorn's access record carries `(client address, method, target, HTTP version, status)`.
_ACCESS_ARGUMENTS: Final[int] = 5

#: The statuses a successful poll answers with: any 2xx, and 304 for a manifest
#: or a picture the Player already holds. Plain integers rather than
#: `http.HTTPStatus`: this module is imported everywhere, and the guard that keeps
#: the network beyond the engine seam reads any import of `http` as reach.
_OK: Final[int] = 200
_MULTIPLE_CHOICES: Final[int] = 300
_NOT_MODIFIED: Final[int] = 304


class QuietPlayerPolls(logging.Filter):
    """Drop uvicorn's access line for a request to a Player's route that succeeded.

    Attached to the `uvicorn.access` logger, whose records carry the request as
    arguments: `(client address, method, target, HTTP version, status)`. A record
    in any other shape is kept: a filter that dropped what it did not understand
    would make a missing line mean two things.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if not isinstance(args, tuple) or len(args) != _ACCESS_ARGUMENTS:
            return True
        target, status = args[2], args[4]
        if not isinstance(target, str) or not isinstance(status, int):
            return True
        if not (_OK <= status < _MULTIPLE_CHOICES or status == _NOT_MODIFIED):
            return True
        path = target.partition("?")[0]
        return not any(pattern.fullmatch(path) for pattern in _PLAYER_ROUTES)


#: The first status that is a refusal or a failure, which keeps its line everywhere.
_BAD_REQUEST: Final[int] = 400

#: The logger uvicorn writes one line per request on.
_ACCESS_LOGGER: Final[str] = "uvicorn.access"


class QuietAnsweredRequests(logging.Filter):
    """Keep an answered request's access line out of the ring; a refused or failed one stays.

    On the ring alone, never on the journal. Opening a page of the browser
    client asks for its scripts, its stylesheet and its readings, each an
    access line at INFO, so with those held the ring's newest lines were the
    requests of whoever was reading it, and the lines a person opens Logs for
    were pushed out behind them. A request answered below 400 is left to the
    journal, which keeps it. A record in any other shape, or from any other
    logger, is kept: a filter that dropped what it did not understand would
    make a missing line mean two things.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name != _ACCESS_LOGGER:
            return True
        args = record.args
        if not isinstance(args, tuple) or len(args) != _ACCESS_ARGUMENTS:
            return True
        status = args[4]
        return not isinstance(status, int) or status >= _BAD_REQUEST


#: A URL's query string, which is where a paid source's key usually travels.
#: The address and the query each run to whitespace, `"`, `<` or `>`, the
#: characters an HTTP client always encodes; the address also stops at `?` and
#: `#`. Neither stops at `'` or `\\`, which httpx leaves in a path and a query as
#: they are (`/artists/O'Keeffe`, `?q=O'Keeffe&key=…`): a cut that ended there
#: kept the rest of the URL, key and all. Running past a closing quote costs only
#: that quote. `tests/unit/test_logs.py` checks every character httpx leaves
#: unencoded, read from httpx itself.
_QUERY: Final[re.Pattern[str]] = re.compile(r"(https?://[^\s?#\"<>]+)\?[^\s\"<>]*")


def scrub(text: str) -> str:
    """`text` with every URL's query string cut, leaving the address it was asked of."""
    return _QUERY.sub(r"\1?…", text)


@contextmanager
def run_context(run_id: str) -> Iterator[None]:
    """Bind a run id to everything logged inside this block, on this task or thread.

    Restores whatever was bound before rather than clearing, so a nested block —
    a resolve run inside the run that spawned it — leaves the outer id in place
    on the way out instead of silently dropping correlation for the rest of it.
    """
    token = _RUN_ID.set(run_id)
    try:
        yield
    finally:
        _RUN_ID.reset(token)


@contextmanager
def look_context(qid: str) -> Iterator[None]:
    """Bind a look's QID to everything logged inside this block, restoring what was bound before."""
    token = _LOOK_QID.set(qid)
    try:
        yield
    finally:
        _LOOK_QID.reset(token)


def current_run_id() -> str | None:
    """The run being worked on here, if this is inside one."""
    return _RUN_ID.get()


class RunCorrelationFilter(logging.Filter):
    """Stamp the bound run id, and a look's QID, onto every record that passes through.

    A filter rather than a formatter concern: the id belongs to the record, so
    anything that later formats or routes it can see it. Never rejects a record —
    a log filter that dropped lines would make the absence of a signal mean two
    different things.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        run_id = _RUN_ID.get()
        if run_id is not None:
            record.run_id = run_id
        look_qid = _LOOK_QID.get()
        if look_qid is not None:
            record.look_qid = look_qid
        return True


class JsonFormatter(logging.Formatter):
    """One log record as one JSON object, with whatever the call site attached.

    Fields passed through `extra=` are carried through verbatim, so adding
    structure to a line is a keyword argument rather than a change here. Values
    that will not serialise are rendered with `str` rather than dropped: a line
    that vanished because one field was an odd type is the worst outcome
    available to a logger.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        run_id = getattr(record, "run_id", None)
        if run_id is not None:
            payload["run_id"] = run_id
        payload.update({name: value for name, value in vars(record).items() if name not in _BUILT_IN and name != "run_id"})
        if record.exc_info:
            # The trace goes to the journal and never to a caller. It is one
            # field rather than trailing lines so a multi-line traceback cannot
            # break the one-line-one-object rule the whole shape rests on.
            payload["exception"] = self.formatException(record.exc_info)
        # Scrubbed value by value, before the line is JSON: encoding first turns
        # an accented letter into an escape, and a cut that stopped there left the
        # rest of the query, key and all. Every value is scrubbed, so a key cannot
        # arrive by a route this line did not think of: a field, an argument, or
        # the message a traceback repeats.
        return json.dumps(_scrubbed(payload), default=str)


def _scrubbed(value: object) -> object:
    """`value` with every string in it scrubbed; anything JSON cannot hold becomes its scrubbed `str`."""
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, dict):
        return {scrub(str(key)): _scrubbed(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_scrubbed(item) for item in value]
    # Rendered here rather than by `json.dumps(default=str)`, which would render
    # it after the scrub: an `httpx.URL` or an exception in a field carries its
    # query string in its `str`.
    return scrub(str(value))


#: How many lines the ring keeps: a busy day's lines at INFO, with answered
#: requests' access lines left out, in a few megabytes. Fixed, not a setting: the journal is the record.
RING_CAPACITY: Final[int] = 2_000


class LogRing(logging.Handler):
    """The newest log lines, as `JsonFormatter` wrote them, in memory; the oldest dropped past `capacity`.

    **It never blocks or fails a logging call.** A record is formatted outside
    any lock this class holds, and appending it takes one lock for one append.
    Reading copies the lines under that lock and parses them outside it, so a
    slow reader holds up no logger. A record that cannot be formatted is
    dropped here and counted (`unformatted`); the journal's handler beside this
    one reports it as it reports any.
    """

    def __init__(self, capacity: int = RING_CAPACITY) -> None:
        super().__init__()
        if capacity < 1:
            raise ValueError(f"a ring holds at least one line, not {capacity}")
        self.capacity = capacity
        self.setFormatter(JsonFormatter())
        self.addFilter(RunCorrelationFilter())
        self.addFilter(QuietAnsweredRequests())
        self._held: deque[str] = deque(maxlen=capacity)
        self._guard = threading.Lock()
        self._unformatted = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
        except Exception:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- a logging call must not fail for the ring
            with self._guard:
                self._unformatted += 1
            return
        with self._guard:
            self._held.append(line)

    @property
    def unformatted(self) -> int:
        """How many records could not be formatted and so are not held."""
        with self._guard:
            return self._unformatted

    def lines(self) -> tuple[dict[str, Any], ...]:
        """Every line held, newest first, each as the object it was written as."""
        with self._guard:
            held = tuple(self._held)
        return tuple(json.loads(line) for line in reversed(held))


#: The process's ring, which `configure` installs beside the journal's handler.
RING: Final[LogRing] = LogRing()


#: Marks the handler this module installed, so a second call can replace its own
#: rather than evicting handlers it knows nothing about.
_INSTALLED: Final[str] = "_curation_log_handler"


def configure(level: int = logging.INFO) -> None:
    """Install the server's log shape on the root logger.

    Called once, from the entry point. Calling it twice replaces the handler
    from the first call rather than adding a second, so lines cannot start
    arriving in duplicate. The process's `RING` is installed beside it.

    **Only this module's own handler is removed.** Evicting every root handler
    would be the tidier-looking implementation and a badly behaved one: it
    silently disables anything else attached to the root logger, and the first
    casualty is a test harness's capture — which fails as "no lines were logged"
    rather than as "your logging setup removed my handler".
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RunCorrelationFilter())
    setattr(handler, _INSTALLED, True)

    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, _INSTALLED, False):
            root.removeHandler(existing)
    root.addHandler(handler)
    # The ring holds what the journal is written: the same records, past the
    # same root level, formatted by the same formatter. Unmarked, because it is
    # one object for the process: a second call finds it attached and
    # `addHandler` leaves it as it is.
    root.addHandler(RING)
    root.setLevel(level)

    # On the logger the access lines are written to, so the line is dropped
    # before it propagates anywhere. Replaced, not added to, for the same reason
    # as the handler: a second call must not stack a second filter.
    access = logging.getLogger("uvicorn.access")
    for installed in list(access.filters):
        if getattr(installed, _INSTALLED, False):
            access.removeFilter(installed)
    quiet = QuietPlayerPolls()
    setattr(quiet, _INSTALLED, True)
    access.addFilter(quiet)
