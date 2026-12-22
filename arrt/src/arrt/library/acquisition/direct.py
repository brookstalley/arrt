"""Fetching an image that is served whole, over one HTTP request.

This is the `direct_http` path — the contemporary-web half of the source model,
where a gallery or portfolio serves a single JPEG rather than a tile pyramid.
Everything it has to be careful about comes from the same fact as the tiled path:
the URL came from web discovery, so the response is not to be trusted either.

**The response is streamed and bounded.** A source that serves an endless body
would otherwise fill the disk this deployment's top operational risk is about, and
the free-space guard runs *before* a fetch rather than during one. So the ceiling
is enforced here, on the way in, and a body that exceeds it is a failed fetch
rather than a partial file.

**This never writes the destination.** It fetches to a staging file beside it and
hands that back; promoting it over whatever the work already holds is the caller's
step, taken only once the bytes have been proved to be a readable image. The rule
is one rule in one place because both fetch paths need it and the failure it
prevents is the same either way — a failed *re*-fetch must not cost a work the
image it was already displaying, and `Original` must never name a file that is not
there.
"""

import hashlib
import logging
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from arrt import atomic
from arrt.library.acquisition.urls import UrlRefused
from arrt.persistence.records import FailureKind
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: Opens a URL and yields its body in chunks. A seam rather than a direct httpx
#: call so this module can be tested without a network, and so the transport can
#: be shared with whatever else needs one.
StreamOpener = Callable[[str], AbstractContextManager[Iterator[bytes]]]


class HttpRefused(ServiceError):
    """What a `StreamOpener` raises when the source answers with an HTTP error status, which `status` holds.

    Declared beside the seam rather than in the transport, because it is part of
    what an opener promises its caller: the status is what the recorded failure's
    kind is read from, where the message alone would have to be parsed.
    """

    def __init__(self, status: int) -> None:
        super().__init__(f"the source answered HTTP {status}")
        self.status = status


@dataclass(frozen=True, slots=True)
class DirectResult:
    """What arrived, or why nothing did."""

    path: Path | None
    byte_size: int
    content_hash: str | None
    detail: str
    #: What kind of failure it was (`FailureKind`), for one that holds no image.
    kind: FailureKind | None = None

    @property
    def usable(self) -> bool:
        return self.path is not None


#: The HTTP statuses that say nothing is at the address: gone, not refused.
_NOTHING_THERE: Final = frozenset({404, 410})

#: The first HTTP status that is the server's own failure rather than a refusal.
_SERVER_ERRORS_FROM: Final = 500


def _kind_of(exc: Exception) -> FailureKind:
    """What a transport's exception says of the source: an HTTP error by its status, a refused hop, or no answer."""
    if isinstance(exc, HttpRefused):
        if exc.status in _NOTHING_THERE:
            return FailureKind.HTTP_MISSING
        return FailureKind.HTTP_SERVER if exc.status >= _SERVER_ERRORS_FROM else FailureKind.HTTP_REFUSED
    if isinstance(exc, UrlRefused):
        # A redirect to an address the fetch policy refuses.
        return FailureKind.URL_REFUSED
    return FailureKind.UNREACHABLE


def direct_fetch(
    url: str,
    *,
    destination: Path,
    open_stream: StreamOpener,
    max_bytes: int,
) -> DirectResult:
    """Fetch `url` beside `destination`, bounded at `max_bytes`.

    Returns the **staged** path, not `destination`; see the module docstring for
    why nothing here promotes it.

    `url` must already have passed the fetch policy. The hash is computed while
    the bytes stream past rather than by re-reading the file afterwards: the file
    is potentially very large, and re-reading it to hash it is a second pass over
    the slowest device in the deployment.
    """
    # A staging file of its own per attempt, so two fetches of one work never
    # write into each other; what a killed attempt left is cleared once stale.
    atomic.sweep_stale(destination)
    digest = hashlib.sha256()
    written = 0
    over_ceiling = False

    try:
        # Synced on a clean exit and removed on any exception, by `staged`, so
        # the two handlers below have nothing of their own to discard.
        with open_stream(url) as chunks, atomic.staged(destination) as (staging, handle):
            for chunk in chunks:
                if not chunk:
                    continue
                written += len(chunk)
                if written > max_bytes:
                    # Refused rather than truncated: a half-image recorded as
                    # an original is a worse outcome than no image, because
                    # nothing downstream can tell it is half. Stopping here
                    # also stops reading, so an endless body costs the
                    # ceiling and not the disk.
                    over_ceiling = True
                    break
                digest.update(chunk)
                handle.write(chunk)
    except OSError as exc:
        if exc.errno in atomic.DISK_FAULT_ERRNOS:
            # A full or read-only disk is no fault of this work's: it would fail
            # every fetch behind it the same way, so it goes to the queue, which
            # pauses on it rather than counting it against each work in turn.
            raise
        # Otherwise either end: a file that could not be written here, or a
        # transport that raised while streaming. Both mean no image, and the
        # message says which.
        return DirectResult(
            path=None, byte_size=0, content_hash=None, detail=f"the fetch failed: {exc}", kind=FailureKind.UNREACHABLE
        )
    except Exception as exc:  # prawduct:allow prawduct/broad-except -- a source fault must not end the run
        # The transport seam is free to raise anything — an httpx URL error is
        # not an `OSError` and not an `HTTPError` either — and one bad source
        # must degrade to a recorded fetch failure rather than ending an
        # acquisition pass over the works behind it.
        kind = _kind_of(exc)
        log.warning(
            "direct fetch of %s raised %s",
            url,
            type(exc).__name__,
            exc_info=True,
            extra={"event": "acquisition.direct_raised", "error": type(exc).__name__, "failure_kind": str(kind)},
        )
        return DirectResult(
            path=None,
            byte_size=0,
            content_hash=None,
            detail=f"the source raised {type(exc).__name__}: {exc}",
            kind=kind,
        )

    if over_ceiling:
        _discard(staging)
        return DirectResult(
            path=None,
            byte_size=0,
            content_hash=None,
            detail=f"the source served more than the {max_bytes} byte ceiling for a single image",
            kind=FailureKind.TOO_LARGE,
        )

    if written <= 0:
        # The zero-byte failure the catalogue refuses to record, caught before it
        # can be offered: a served-but-empty body is a real observed outcome and
        # is indistinguishable from a good file by name alone.
        _discard(staging)
        return DirectResult(
            path=None, byte_size=0, content_hash=None, detail="the source returned no bytes", kind=FailureKind.EMPTY
        )

    return DirectResult(
        path=staging,
        byte_size=written,
        content_hash=digest.hexdigest(),
        detail=f"{written} bytes arrived",
    )


def _discard(path: Path) -> None:
    """Remove a staged file so no later step can mistake it for a finished one."""
    try:
        if path.exists():
            path.unlink()
    except OSError as exc:
        # A stranded staging file is never read — its name is hidden and nothing
        # looks for it — and the next attempt sweeps it once it is stale, so
        # this is worth a line in the journal and nothing more.
        log.warning(
            "could not remove the staged file at %s: %s",
            path,
            exc,
            extra={"event": "acquisition.cleanup_failed", "file": path.name, "errno": exc.errno},
        )
