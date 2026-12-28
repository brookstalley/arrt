"""The real HTTP transport for `direct_http` sources.

Separate from `direct.py` for the reason every foreign dependency in the server is
separated: the fetch logic — ceilings, staging, the zero-byte guard — is the part
worth testing exhaustively, and it cannot be if reaching it requires a network.
This module is the thin part that is exercised live instead.
"""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Final, Never

import httpx

from arrt.library.acquisition.direct import (
    BodyUndecodable,
    HttpRefused,
    RedirectRefused,
    SourceUnreachable,
    StreamOpener,
)
from arrt.library.acquisition.urls import check_fetchable
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: How long a single image may take. Longer than a metadata call — these are
#: multi-megabyte bodies from institutions that throttle deliberately — and
#: bounded per operation rather than per byte, so a stalled connection cannot
#: hold a slot forever.
CONNECT_TIMEOUT_SECONDS: Final[float] = 10.0
READ_TIMEOUT_SECONDS: Final[float] = 120.0

#: Read in chunks rather than at once. The ceiling in `direct_fetch` can only be
#: enforced on a body that arrives in pieces — asked for whole, an oversized
#: response is already in memory by the time anyone could refuse it.
CHUNK_BYTES: Final[int] = 64 * 1024

#: How many redirects one fetch may follow before it is treated as a loop. Museums
#: chain at most a couple — a longer chain is a misconfigured site or a source
#: trying to exhaust the follower.
MAX_REDIRECTS: Final[int] = 5

#: The policy each hop is put through. A parameter so the redirect handling can be
#: exercised without a resolver, for the same reason the service takes one.
UrlCheck = Callable[[str], str]


@contextmanager
def _faults_as_the_opener_promises() -> Iterator[None]:
    """httpx's own errors, raised as what a `StreamOpener` promises: unreachable, or a body that would not decode.

    The fetch logic names a failure's kind by what the opener raised and imports
    no HTTP client, so the client's errors are translated here, where the client
    is. The message keeps the client's own name for the fault, which is what a
    person reading the queue's detail searches for.
    """
    try:
        yield
    except httpx.TransportError as exc:
        raise SourceUnreachable(f"{type(exc).__name__}: {exc}") from exc
    except httpx.DecodingError as exc:
        raise BodyUndecodable(f"{type(exc).__name__}: {exc}") from exc


def _as_the_opener_promises(chunks: Iterator[bytes]) -> Iterator[bytes]:
    """The body, with a fault met while reading it raised as the opener promises."""
    with _faults_as_the_opener_promises():
        yield from chunks


def http_stream(user_agent: str, *, check: UrlCheck = check_fetchable) -> StreamOpener:
    """Build a stream opener that identifies itself as this deployment asked.

    **Redirects are followed one hop at a time, and every hop is re-checked.**
    Museums move images, so a 301 to the new path is ordinary and refusing to
    follow redirects would break real sources. But the fetch policy ran against
    the URL the catalogue recorded, and `follow_redirects=True` would let a source
    answer a checked public URL with a `Location:` pointing at `127.0.0.1` — which
    hands back exactly the reach into the operator's own network the policy exists
    to deny, through the one door it does not watch. So the following is done here
    rather than by the client, and each `Location` goes through the same check as
    the original.
    """

    @contextmanager
    def open_stream(url: str) -> Iterator[Iterator[bytes]]:
        with _faults_as_the_opener_promises():
            timeout = httpx.Timeout(READ_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS)
            with httpx.Client(timeout=timeout, follow_redirects=False) as client:
                target = url
                for _ in range(MAX_REDIRECTS + 1):
                    with client.stream("GET", target, headers={"User-Agent": user_agent}) as response:
                        if response.is_redirect:
                            location = response.headers.get("location")
                            if not location:
                                raise RedirectRefused(f"the source answered HTTP {response.status_code} with no location")
                            # Resolved against the URL it came from, because a
                            # `Location` may be relative — and a relative one that
                            # went unresolved would be checked as a different string
                            # than the one actually requested.
                            try:
                                joined = response.url.join(location)
                            except httpx.InvalidURL as exc:
                                raise RedirectRefused(f"the source redirected to {location!r}, which is not an address") from exc
                            target = check(str(joined))
                            continue
                        if response.status_code >= httpx.codes.BAD_REQUEST:
                            # Read as a refusal rather than raised as a transport
                            # fault: the caller records it against the source, which
                            # is where a 404 from a museum that reorganised its site
                            # belongs.
                            raise HttpRefused(response.status_code)
                        yield _as_the_opener_promises(response.iter_bytes(CHUNK_BYTES))
                        return
                raise RedirectRefused(f"the source redirected more than {MAX_REDIRECTS} times")

    return open_stream


def no_transport(_url: str) -> Never:
    """The default when nothing wired a transport, and it says so.

    A deployment that reaches this has a wiring mistake rather than a bad source,
    so it must not look like a source failure — which a silently empty stream
    would. `direct_fetch` names no kind for a `ServiceError`, so it is recorded
    as `FailureKind.UNEXPECTED`, never as the source's.
    """
    raise ServiceError("No HTTP transport is wired for direct fetches; the server was assembled without one.")
