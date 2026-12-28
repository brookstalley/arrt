"""The Player's surface: its client, a wall's manifest, a label's document, media by content hash, and the heartbeats.

`player-contract.md` § Transport is the specification, and `contract/routes.json`
holds these routes' spelling, so the server and a Player in another repository
agree on them the way the server and a Player already agree on the heartbeat's filename. They
sit at the root, beside `/api` rather than under it: `/api` is the curator's
surface, and this one is the Player's.

**Every request carries a client's token** (`clients.md`). A client learns its
walls and labels from `GET /client`, reports its outputs to
`POST /client/heartbeat`, is admitted to the per-wall routes for the walls
assigned to it, and to `GET /labels/{label_id}` for the label outputs it holds.

**Bindings, like every route.** Admission is a dependency each route declares:
it asks the access service, and a refused token raises `Refused`, which the
application turns into the `401` or `403` (`app.py`), so no handler branches on
the answer. A handler then makes its service call and turns the answer into a
response. The token check is the access service's, and the refusal log with it.

**Synchronous `def`**, for the reason `http/api.py` gives: the work is real file and
database I/O, and Starlette runs a sync handler in a worker thread. The client
heartbeat and the wall heartbeat are the two `async def`s, because each reads
the raw body so that a body that is not a JSON object is refused with the same
`400` as one that is the wrong JSON; the token check and the write still run in
a worker thread.
"""

import hashlib
import json
import re
from collections.abc import Callable, Coroutine
from pathlib import PurePosixPath
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool

from arrt.library.readiness import CONTENT_TYPES, MEDIA_PATH_TEMPLATE
from arrt.persistence.records import Client
from arrt.programming.access import Admission
from arrt.programming.manifest.v2 import SCHEMA_MAJOR as MANIFEST_MAJOR
from arrt.services.container import Services

#: The most a Player's request may carry: 256 KiB. A heartbeat is a few kilobytes,
#: so this is ten times anything valid. It is a limit of this server's, not a rule
#: of the contract's schema (`player-contract.md` § Transport), which is why
#: raising it cuts no contract tag. Without it the body was read whole and parsed
#: before anything judged it, by any holder of a client token.
BODY_LIMIT_BYTES: Final[int] = 256 * 1024

#: Why a client heartbeat whose body is not JSON was refused, in the words its
#: Player's reading carries (`ClientService.refused`).
NOT_JSON: Final[str] = "its body is not JSON."


def too_large_problem(size: int | None) -> str:
    """Why a client heartbeat over the limit was refused, in the words its Player's reading carries.

    `size` is the length the request declared; None for a body sent with none,
    of which only the part past the limit was read.
    """
    limit = f"this server takes at most {BODY_LIMIT_BYTES // 1024} KiB"
    if size is None:
        return f"its body is over {BODY_LIMIT_BYTES // 1024} KiB, and {limit}."
    return f"its body is {size:,} bytes, and {limit}."


_BodyHandler = Callable[[Request], Coroutine[Any, Any, Response]]


def too_large() -> JSONResponse:
    """`413` in the contract's error shape."""
    return JSONResponse(
        status_code=413,
        content={"error": f"A request to this server may carry at most {BODY_LIMIT_BYTES // 1024} KiB."},
    )


class BoundedRoute(APIRoute):
    """A route that refuses a body over `BODY_LIMIT_BYTES` with `413`, before anything parses it.

    On the router rather than in each handler because FastAPI parses a declared
    body before a handler or its dependencies run, so a check inside a handler is
    a check after the cost. A `Content-Length` over the limit is refused unread; a
    body with none (chunked) is read only until it passes the limit. What was read
    within the limit is handed on as the body, so the handler sees what was sent.

    A client heartbeat refused this way is remembered as any refused report is
    (`ClientService.refused`), naming its size, when its token names a Player:
    the token is a header, so it is read without the body. The answer is `413`
    whatever the token, and nothing is remembered for a token that names no
    Player, nor for any other route, since none of them is a report.
    """

    def get_route_handler(self) -> _BodyHandler:
        handler = super().get_route_handler()
        remembered = self.path == CLIENT_HEARTBEAT_ROUTE

        async def refuse(request: Request, size: int | None) -> Response:
            if remembered:
                await run_in_threadpool(_remember_too_large, _services(request), _token(request), size)
            return too_large()

        async def bounded(request: Request) -> Response:
            if request.method not in {"POST", "PUT", "PATCH"}:
                return await handler(request)
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > BODY_LIMIT_BYTES:
                return await refuse(request, int(declared))
            body = bytearray()
            async for chunk in request.stream():
                body += chunk
                if len(body) > BODY_LIMIT_BYTES:
                    return await refuse(request, None)
            replayed = False

            async def replay() -> dict[str, Any]:
                nonlocal replayed
                if replayed:
                    return {"type": "http.disconnect"}
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            return await handler(Request(request.scope, replay))

        return bounded


router = APIRouter(route_class=BoundedRoute)

#: The routes, as `contract/routes.json` spells them. The media route is the
#: Library's own template, so the URL a manifest names and the route that answers
#: it are one string.
CLIENT_ROUTE: Final[str] = "/client"
CLIENT_HEARTBEAT_ROUTE: Final[str] = "/client/heartbeat"
MANIFEST_MAJOR_ROUTE: Final[str] = "/walls/{wall_id}/manifest/v{major}"
MEDIA_ROUTE: Final[str] = MEDIA_PATH_TEMPLATE
HEARTBEAT_ROUTE: Final[str] = "/walls/{wall_id}/heartbeat"
LABEL_ROUTE: Final[str] = "/labels/{label_id}"

_SHA256: Final[re.Pattern[str]] = re.compile(r"[0-9a-f]{64}")

#: Media never changes under its name, so a Player or anything between it and
#: here may keep it for as long as it likes.
_IMMUTABLE: Final[str] = "public, max-age=31536000, immutable"


def _services(request: Request) -> Services:
    return request.app.state.services


def _token(request: Request) -> str | None:
    """The bearer token, or None when the header is absent or not a bearer credential."""
    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return None
    return credential.strip() or None


def _remember_too_large(services: Services, token: str | None, size: int | None) -> None:
    """Remember a too-large client heartbeat against the Player its token names, if it names one."""
    if token is None:
        return
    presenting = services.access.identify(token)
    if presenting is not None:
        services.clients.refused(presenting.id, too_large_problem(size))


class Refused(Exception):
    """A presented token that does not open what it asked for, as the access service judged it."""

    def __init__(self, admission: Admission) -> None:
        super().__init__(admission.value)
        self.admission = admission


def refusal(admission: Admission) -> JSONResponse:
    """`401` for no valid client token, `403` for a wall or label output not the client's. None names the token."""
    if admission is Admission.NOT_ITS_WALL:
        return JSONResponse(status_code=403, content={"error": "That wall is not assigned to this client."})
    if admission is Admission.NOT_ITS_LABEL:
        return JSONResponse(status_code=403, content={"error": "That label output is not this client's."})
    return JSONResponse(
        status_code=401,
        content={"error": "A valid client token is required."},
        headers={"WWW-Authenticate": "Bearer"},
    )


def _presenting_client(request: Request) -> Client:
    """The client whose token this is. A dependency, so a refusal never reaches the handler."""
    presenting = _services(request).access.identify(_token(request))
    if presenting is None:
        raise Refused(Admission.UNKNOWN)
    return presenting


def _admitted_to_the_wall(request: Request, wall_id: str) -> None:
    """The token's client is the one this wall is assigned to."""
    admission = _services(request).access.admit(wall_id, _token(request))
    if admission is not Admission.ADMITTED:
        raise Refused(admission)


def _admitted_to_the_label(request: Request, label_id: str) -> None:
    """The token's client holds this label output."""
    admission = _services(request).access.admit_label(label_id, _token(request))
    if admission is not Admission.ADMITTED:
        raise Refused(admission)


def _admitted_to_media(request: Request) -> None:
    """The token is any client's, which is all media asks: a hash names nothing secret."""
    admission = _services(request).access.admit_any(_token(request))
    if admission is not Admission.ADMITTED:
        raise Refused(admission)


def _etagged(request: Request, body: bytes) -> Response:
    """The body with its hash as the ETag, or `304` when the caller already holds it."""
    etag = f'"{hashlib.sha256(body).hexdigest()}"'
    headers = {"ETag": etag, "Cache-Control": "no-cache"}
    if etag in _entity_tags(request.headers.get("if-none-match")):
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


@router.get(CLIENT_ROUTE, include_in_schema=False)
def client(request: Request, presenting: Annotated[Client, Depends(_presenting_client)]) -> Response:
    """The presenting client and the walls assigned to it, each with the output it is shown on."""
    return _etagged(request, _services(request).clients.client_document(presenting.id))


@router.post(CLIENT_HEARTBEAT_ROUTE, status_code=204, include_in_schema=False)
async def client_heartbeat(request: Request, presenting: Annotated[Client, Depends(_presenting_client)]) -> Response:
    """What a client says about its outputs, kept where the curator's client listing reads it."""
    services = _services(request)
    try:
        document = json.loads(await request.body())
    except ValueError:
        # Remembered and journalled as any refused report is, so the Player
        # reads as one whose reports are refused, not one never heard from.
        await run_in_threadpool(services.clients.refused, presenting.id, NOT_JSON)
        return JSONResponse(status_code=400, content={"error": "A client heartbeat is a JSON object, and this body is not JSON."})
    await run_in_threadpool(services.clients.record_heartbeat, presenting.id, document)
    return Response(status_code=204)


@router.get(MANIFEST_MAJOR_ROUTE, include_in_schema=False, dependencies=[Depends(_admitted_to_the_wall)])
def wall_manifest_at_major(request: Request, wall_id: str, major: str) -> Response:
    """The wall's feed at one manifest major, with its hash as the ETag.

    Major 2 is the only major published. Any other spelling answers 404, which is
    how a Player learns to step down a major (`player-contract.md` § The cutover),
    and so does a wall with nothing hung on it yet, which the contract classes as
    a configuration error. The match is on the exact string, so `02` is not a
    second URL for major 2.
    """
    if major == str(MANIFEST_MAJOR):
        body = _services(request).display.published_manifest_v2(wall_id)
        if body is not None:
            return _etagged(request, body)
    return JSONResponse(status_code=404, content={"error": f"No manifest major {major} is published for this wall."})


@router.get(LABEL_ROUTE, include_in_schema=False, dependencies=[Depends(_admitted_to_the_label)])
def label(request: Request, label_id: str) -> Response:
    """The label document: the state of the wall this label output captions, and its text, with its hash as the ETag."""
    body = _services(request).clients.label_document(label_id)
    if body is None:
        # Its client was told of no such label (`GET /client` lists only label
        # outputs that caption a wall), so asking is a configuration error.
        return JSONResponse(status_code=404, content={"error": "This label output captions no wall."})
    return _etagged(request, body)


@router.get(MEDIA_ROUTE, include_in_schema=False, dependencies=[Depends(_admitted_to_media)])
def media(request: Request, sha256: str) -> Response:
    """A render's bytes, by the hash of those bytes. Any client's token opens it."""
    found = _services(request).catalogue.read_media(sha256) if _SHA256.fullmatch(sha256) else None
    if found is None:
        return JSONResponse(status_code=404, content={"error": "No render with that hash is held."})
    rendition, data = found
    content_type = CONTENT_TYPES.get(PurePosixPath(rendition.relative_path).suffix.lower(), "application/octet-stream")
    return Response(content=data, media_type=content_type, headers={"Cache-Control": _IMMUTABLE})


@router.post(HEARTBEAT_ROUTE, status_code=204, include_in_schema=False, dependencies=[Depends(_admitted_to_the_wall)])
async def heartbeat(request: Request, wall_id: str) -> Response:
    """What a Player says about one wall, kept where the health panel reads it.

    The raw body is read, as the client heartbeat's is, so a body that is not a
    JSON object is refused with `400` in the error shape. Until contract 1.3.0
    the framework refused it first, with `422` in its own body.
    """
    try:
        document = json.loads(await request.body())
    except ValueError:
        document = None
    if not isinstance(document, dict):
        return JSONResponse(status_code=400, content={"error": "A wall heartbeat is a JSON object, and this body is not one."})
    await run_in_threadpool(_services(request).display.record_heartbeat, wall_id, document)
    return Response(status_code=204)


def _entity_tags(header: str | None) -> set[str]:
    """The tags an `If-None-Match` header lists. `*` is not honoured: a Player always sends a tag."""
    if not header:
        return set()
    return {tag.strip().removeprefix("W/") for tag in header.split(",")}
