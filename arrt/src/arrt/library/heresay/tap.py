"""The host's HTTP transport for a plugin: it copies what the plugin's label marks into Heresay's queue.

One copy point, in the host, and a label in each plugin (owner, 2026-11-25,
"how Arrt tells Heresay (#451)"). A plugin builds its `httpx.Client` on the
transport the host hands it (`SourceContext.transport`); every request goes to
the museum unchanged, and every response comes back unchanged. When the
plugin's `tells` label marks a request, the transport copies the response body
**as the plugin reads it**, and queues it when the body ends.

What it holds to:

- **A tell never slows or fails a fetch.** The copy rides the plugin's own read;
  the queue write is local, and its failure is counted by the queue, never
  raised. A label that raises, a body the copy cannot decode, or any fault of the
  copy's own tells nothing about that request and leaves it alone: one guard
  where the tap meets the request, and one where the copy meets the body.
- **Only text is told** (JSON, XML, HTML, `text/*`). An image, a tile or a
  preview never is, whatever the label says.
- **What is told is a read, or a record the museum says is gone.** A 2xx text
  body is `read`. A 404 or 410 on a labelled request is `failed`, with the
  status as Arrt's own reason, since Heresay has no outcome for "not there".
  Other failures (timeouts, 5xx, refusals) say more about the network than the
  record, and are not told. *That line is the builder's.*
- **A body read only in part is not told**: nobody can say what the rest held.
- **Only a GET is told as a fetch.** A told fetch carries the address it was
  asked at and nothing of the request's body, so the answer to a POST would
  reach Heresay without what asked for it. A label that marks one is wrong, and
  that request is not told.
- **At most 2 MiB of a document's text is kept**, Heresay's limit. A longer one is
  queued cut, with the characters kept and the characters it had.

**Searches.** A request the label marks `TellSearch` is told as a Search, never
as a fetch: a record inside a search's response is a search result. What the
museum was asked is read off the request as it goes out (the URL parameter the
label names, the other parameters or the JSON body as the scope), so the query
is told exactly as the museum received it. What it returned is read off its
response by the label's `results`, request by request, so a call that searches
several times tells each search with its own results, and nothing is split by
guesswork. A search the museum answered with an error status, or that failed
on the way (a timeout, a refused connection, a body that broke while it
arrived), is told with that error and no results, because Heresay keeps a failed search apart from one that found
nothing. Nothing else about the call goes: not why it was asked, nor the work,
run or request it was asked for, since none of it is on the request. A search
is told only to Arrt's own audience (`Search.wire()` says `product`).

A record read while the host's search call runs is linked to the latest search
that call queued (`arrt.library.heresay.calls`).

**A page's read.** Every request, marked or not, is noted as it goes out, and a
marked one again when its answer is queued (`arrt.library.heresay.reads`), which is
how the backfill knows whether a page whose reader failed had its record told.

**Redirects.** httpx follows a redirect by sending the next request through the
same transport, and nothing on that request says it is a redirect. So a labelled
request answered with a redirect is remembered by the address it points to, and
the request to that address is told under the first one's label, with the first
address as `url_requested` and its own as `url_final`.

**Proxies.** An `httpx.Client` built on a transport of its own reads no proxy
from the environment, so a plugin handed this one would lose the proxy its own
client honoured. When no transport is given beneath it, the tap sends each
request direct, or through the proxy the environment names for its scheme
(`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, as the standard library reads them),
with `NO_PROXY`'s hosts sent direct by httpx's rules for it.

**Content encoding.** A transport sees the body before httpx decodes it, so the
copy decodes it itself, with the standard library: gzip and deflate (`zlib`),
and zstd (`compression.zstd`), the encodings this httpx asks for. A body in any
other encoding is not told.
"""

import codecs
import json
import logging
import threading
import time
import urllib.request
import zlib
from collections.abc import Callable, Iterator, Sequence
from compression import zstd
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import Message
from email.utils import parsedate_to_datetime
from typing import Any, Final, Protocol

import httpx
from heresay_client import Document, Fetch, Search, SearchResult

# httpx's own NO_PROXY patterns, so a request the tap carries goes where httpx's client would send it.
from httpx._utils import URLPattern, is_ipv4_hostname, is_ipv6_hostname

from arrt import clock as ambient
from arrt.library.heresay import calls, reads
from arrt.library.sources.plugin import OutgoingRequest, SearchHit, TellFetch, TellSearch
from arrt.persistence.heresay_outbox import Kind, Outbox, Put

log = logging.getLogger(__name__)

#: The most of one document's text Heresay keeps, in bytes of UTF-8. Past it a
#: document is sent cut, and Heresay marks it so and never reads it as the record.
TEXT_CAP_BYTES: Final[int] = 2 * 1024 * 1024

#: The longest query Heresay keeps, in characters. A longer one is not told,
#: since a query cut short is a query the museum never received.
QUERY_CAP_CHARS: Final[int] = 2000

#: The most results one told search carries, Heresay's limit. Past it the rest
#: are dropped, and the search says so in its `degradation`.
RESULTS_CAP: Final[int] = 100

#: The statuses on a labelled request that mean the museum says the record is gone.
_GONE: Final[frozenset[int]] = frozenset({404, 410})

#: How long a redirect's label waits for the request that follows it, and how
#: many are remembered at once. httpx sends that request at once, so these only
#: bound what an abandoned redirect leaves behind.
_REDIRECT_WAIT_SECONDS: Final[float] = 60.0
_REDIRECTS_REMEMBERED: Final[int] = 256


class Label(Protocol):
    def __call__(self, request: OutgoingRequest, /) -> TellFetch | TellSearch | None: ...


@dataclass(frozen=True, slots=True)
class _Asked:
    """A labelled search as it went out: what the museum was asked, and when."""

    label: TellSearch
    query: str
    scope: dict[str, Any]
    retrieved_at: datetime
    #: The monotonic clock when it went out, for its duration.
    started: float


class _NotTold(Exception):
    """A labelled search the tap cannot tell as the museum received it."""


def _asked_of(request: OutgoingRequest, label: TellSearch, *, streamed: bool) -> tuple[str, dict[str, Any]]:
    """The query and the scope, read off the request exactly as it was sent."""
    if streamed:
        raise _NotTold("the request's body is a stream, so what it asked cannot be read as it was sent")
    url = httpx.URL(request.url)
    params: dict[str, Any] = {}
    for name in url.params:
        values = url.params.get_list(name)
        params[name] = values[0] if len(values) == 1 else values
    query = ""
    if label.query_param is not None:
        found = params.pop(label.query_param, None)
        if not isinstance(found, str):
            raise _NotTold(f"the request carries no single {label.query_param!r} parameter")
        query = found
    if request.body:
        if params:
            raise _NotTold("the request carries both a body and parameters, so no one of them is its scope")
        try:
            body = json.loads(request.body)
        except ValueError as exc:
            raise _NotTold(f"the request's body is not JSON ({exc})") from None
        if not isinstance(body, dict):
            raise _NotTold(f"the request's body is a JSON {type(body).__name__}, not an object")
        params = body
    if len(query) > QUERY_CAP_CHARS:
        raise _NotTold(f"the query is {len(query)} characters, past Heresay's {QUERY_CAP_CHARS}")
    return query, params


def is_text(content_type: str | None) -> bool:
    """Whether a response of this content type is a document Heresay keeps."""
    if not content_type:
        return False
    media = content_type.split(";", 1)[0].strip().lower()
    kind, _, subtype = media.partition("/")
    if kind == "text":
        return True
    return kind == "application" and (subtype in {"json", "xml"} or subtype.endswith(("+json", "+xml")))


def _charset(content_type: str) -> str:
    message = Message()
    message["content-type"] = content_type
    charset = message.get_param("charset")
    if isinstance(charset, str):
        try:
            name = codecs.lookup(charset).name
        except LookupError:
            return "utf-8"
        # Python's codec registry also holds bytes-to-bytes codecs (`hex`,
        # `base64`), which a header may name and which decode to no text.
        probe: object = codecs.getincrementaldecoder(name)().decode(b"")
        if isinstance(probe, str):
            return name
    return "utf-8"


class _Undecodable(Exception):
    """A body the copy cannot turn into text."""


def _decompressor(encoding: str) -> Callable[[bytes], bytes] | None:
    """A function that decodes a body's chunks in turn, or `None` for identity."""
    names = [name.strip().lower() for name in encoding.split(",") if name.strip()]
    if not names or names == ["identity"]:
        return None
    if len(names) > 1:
        raise _Undecodable(f"the body has more than one content encoding ({encoding})")
    name = names[0]
    if name in {"gzip", "x-gzip"}:
        gzip = zlib.decompressobj(zlib.MAX_WBITS | 16)
        return gzip.decompress
    if name == "deflate":
        return _Inflate().decompress
    if name == "zstd":
        return _Unzstd().decompress
    raise _Undecodable(f"the body's content encoding is {encoding}")


class _Inflate:
    """Deflate, which servers send both with and without the zlib header, as httpx
    itself allows for: the header is tried on the first chunk, then raw deflate."""

    def __init__(self) -> None:
        self._inflate: zlib._Decompress | None = None

    def decompress(self, chunk: bytes) -> bytes:
        if self._inflate is None:
            self._inflate = zlib.decompressobj()
            try:
                return self._inflate.decompress(chunk)
            except zlib.error:
                self._inflate = zlib.decompressobj(-zlib.MAX_WBITS)
        return self._inflate.decompress(chunk)


class _Unzstd:
    """Zstandard, frame after frame, as httpx itself decodes it: a body may hold
    several frames, and one decompressor reads only one."""

    def __init__(self) -> None:
        self._frame = zstd.ZstdDecompressor()

    def decompress(self, chunk: bytes) -> bytes:
        out = []
        while True:
            out.append(self._frame.decompress(chunk))
            if not self._frame.eof:
                break
            chunk = self._frame.unused_data
            self._frame = zstd.ZstdDecompressor()
            if not chunk:
                break
        return b"".join(out)


class _Copy:
    """One labelled response's text, as the plugin reads it."""

    def __init__(self, *, content_type: str, encoding: str) -> None:
        self._decompress = _decompressor(encoding)
        self._decoder = codecs.getincrementaldecoder(_charset(content_type))(errors="replace")
        self._kept: list[str] = []
        self._kept_bytes = 0
        self._kept_chars = 0
        self._total_chars = 0
        self._full = False
        self.ended = False

    def feed(self, chunk: bytes) -> None:
        data = self._decompress(chunk) if self._decompress else chunk
        self._take(self._decoder.decode(data))

    def end(self) -> None:
        self._take(self._decoder.decode(b"", final=True))
        self.ended = True

    def _take(self, text: str) -> None:
        self._total_chars += len(text)
        # Once full, the rest of a long body is only counted: the room check below
        # would keep none of it either, and this spares encoding it.
        if self._full or not text:
            return
        encoded = text.encode("utf-8")
        room = TEXT_CAP_BYTES - self._kept_bytes
        if len(encoded) > room:
            # Cut at a character, never inside one.
            text = encoded[:room].decode("utf-8", errors="ignore")
            encoded = text.encode("utf-8")
            self._full = True
        self._kept.append(text)
        self._kept_bytes += len(encoded)
        self._kept_chars += len(text)

    @property
    def text(self) -> str:
        return "".join(self._kept)

    @property
    def cut(self) -> bool:
        return self._kept_chars < self._total_chars

    @property
    def chars(self) -> tuple[int, int]:
        return self._kept_chars, self._total_chars


class _Teed(httpx.SyncByteStream):
    """The response body, passed through unchanged and copied on the way.

    Whatever the copy meets (a body it cannot decode, a fault of its own) drops
    the copy and never reaches the plugin, which reads on as if untapped.
    """

    def __init__(
        self,
        inner: httpx.SyncByteStream,
        copy: _Copy,
        ended: Callable[[_Copy], None],
        dropped: Callable[[Exception], None],
        broke: Callable[[httpx.TransportError], None],
    ) -> None:
        self._inner = inner
        self._copy: _Copy | None = copy
        self._ended = ended
        self._dropped = dropped
        self._broke = broke

    def __iter__(self) -> Iterator[bytes]:
        try:
            for chunk in self._inner:
                self._copying(_Copy.feed, chunk)
                yield chunk
        except httpx.TransportError as exc:
            # The body broke on the way (a read timeout, a dropped connection):
            # what it held is unknown, so no copy is kept, and the error goes on
            # to the plugin as it would untapped.
            if self._copy is not None:
                self._copy = None
                self._broke(exc)
            raise
        self._copying(_Copy.end)

    def close(self) -> None:
        try:
            self._inner.close()
        finally:
            if self._copy is not None and self._copy.ended:
                self._copying(self._ended)
            self._copy = None

    def _copying[*Args](self, step: Callable[[_Copy, *Args], None], *args: *Args) -> None:
        if self._copy is None:
            return
        try:
            step(self._copy, *args)
        except Exception as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- a copy's fault never reaches the read
            self._copy = None
            self._dropped(exc)


class EnvironmentProxies(httpx.BaseTransport):
    """Each request direct, or through the proxy the environment names for its scheme, as a plain client goes.

    `proxies` is what `urllib.request.getproxies()` reads (its `no` entry is
    `NO_PROXY`), and `through` makes the transport for one proxy; both are the
    environment's and httpx's unless a test gives its own.
    """

    def __init__(
        self,
        *,
        proxies: dict[str, str] | None = None,
        through: Callable[[str | None], httpx.BaseTransport] | None = None,
    ) -> None:
        self._proxies = urllib.request.getproxies() if proxies is None else proxies
        self._through = through if through is not None else _transport_through
        self._lock = threading.Lock()
        self._made: dict[str | None, httpx.BaseTransport] = {}

    def proxy_for(self, url: httpx.URL) -> str | None:
        """The proxy a request to `url` goes through, or `None` for direct."""
        proxy = self._proxies.get(url.scheme) or self._proxies.get("all")
        if not proxy or _bypassed(url, self._proxies.get("no", "")):
            return None
        return proxy if "://" in proxy else f"http://{proxy}"

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        proxy = self.proxy_for(request.url)
        with self._lock:
            transport = self._made.get(proxy)
            if transport is None:
                transport = self._made[proxy] = self._through(proxy)
        return transport.handle_request(request)

    def close(self) -> None:
        with self._lock:
            made, self._made = list(self._made.values()), {}
        for transport in made:
            transport.close()


def _bypassed(url: httpx.URL, no_proxy: str) -> bool:
    """Whether `NO_PROXY` sends `url` direct, by httpx's own patterns for it, so the tap goes where a plain client would.

    Each entry becomes the pattern `httpx._utils.get_environment_proxies` makes of
    it, matched with httpx's `URLPattern`: `*` is every host; `.example.org` its
    subdomains; `example.org` the name and its subdomains; an IPv4 or IPv6 address,
    or `localhost`, that host alone; an entry with a scheme as written; and any
    of them with a `:port`, that port alone.
    """
    for entry in (part.strip() for part in no_proxy.split(",")):
        if entry == "*":
            return True
        if entry and _no_proxy_pattern(entry).matches(url):
            return True
    return False


def _no_proxy_pattern(entry: str) -> URLPattern:
    if "://" in entry:
        return URLPattern(entry)
    if is_ipv4_hostname(entry) or entry.lower() == "localhost":
        return URLPattern(f"all://{entry}")
    if is_ipv6_hostname(entry):
        return URLPattern(f"all://[{entry}]")
    return URLPattern(f"all://*{entry}")


def _transport_through(proxy: str | None) -> httpx.BaseTransport:
    return httpx.HTTPTransport(proxy=proxy)


class TellingTransport(httpx.BaseTransport):
    """One plugin's transport: the museum's, with what the plugin's label marks copied to the queue."""

    def __init__(
        self,
        *,
        source: str,
        label: Label,
        outbox: Outbox,
        inner: httpx.BaseTransport | None = None,
        now: Callable[[], datetime] = ambient.now,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._reader = reader_name(source)
        self._label = label
        self._outbox = outbox
        self._inner = inner if inner is not None else EnvironmentProxies()
        self._now = now
        self._monotonic = monotonic
        self._lock = threading.Lock()
        # Where a labelled request's redirect points: (first address, label, when).
        self._redirects: dict[str, tuple[str, TellFetch | _Asked, float]] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        noted = reads.asking()
        followed = self._followed(url)
        noted.marked = followed is not None
        url_requested, tell = followed if followed is not None else (url, self._labelled(request, noted))
        try:
            response = self._inner.handle_request(request)
        except httpx.TransportError as exc:
            # A search that failed on the way was still asked, and Heresay keeps
            # a failed search apart from one that found nothing. A record that
            # never arrived is not told (see the module's docstring).
            if isinstance(tell, _Asked):
                asked, error = tell, f"{type(exc).__name__}: {exc}"
                self._guarded(lambda: self._queue_search(asked, error=error))
            raise
        if tell is not None:
            try:
                self._tap(request, response, url_requested, tell, noted)
            except Exception as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- never fails the fetch
                self._dropped(exc)
        return response

    def _dropped(self, exc: Exception) -> None:
        """A labelled response the copy could not take: not told, and the fetch goes on."""
        log.info(
            "a response a plugin labels could not be copied, so it is not told",
            extra={"event": "heresay.not_copied", "source": self._source, "error": repr(exc)},
        )

    def _guarded(self, step: Callable[[], object]) -> None:
        try:
            step()
        except Exception as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- never fails the fetch
            self._dropped(exc)

    def _not_told(self, reason: str) -> None:
        """A labelled search that cannot be told as it was: not told, and the search goes on."""
        log.info(
            "a search a plugin labels cannot be told as the museum received it, so it is not told",
            extra={"event": "heresay.search_not_told", "source": self._source, "reason": reason},
        )

    def _tap(
        self,
        request: httpx.Request,
        response: httpx.Response,
        url_requested: str,
        tell: TellFetch | _Asked,
        noted: reads.Request,
    ) -> None:
        """Remember a redirect, queue a gone record or a failed search, or copy a text body as it is read."""
        url = str(request.url)
        if response.is_redirect and "location" in response.headers:
            self._remember(str(request.url.join(response.headers["location"])), url_requested, tell)
            return
        if isinstance(tell, _Asked) and not response.is_success:
            status = response.status_code
            self._queue_search(tell, error=f"HTTP {status} {httpx.codes.get_reason_phrase(status)}")
            return
        if isinstance(tell, TellFetch) and response.status_code in _GONE:
            put = self._queue_gone(url_requested, url, response.status_code, tell)
            noted.answered(reads.Telling.GONE, kept=put is Put.QUEUED)
            return
        content_type = response.headers.get("content-type", "")
        if not (response.is_success and is_text(content_type)):
            if isinstance(tell, _Asked):
                self._not_told(f"the museum answered with {content_type or 'no content type'}, not a document")
            return
        # A response already read inside the transport (a test's, or one a
        # wrapping transport read) is never iterated again by the client, and its
        # content is already decoded, so it is copied from that, now.
        read_already = response.is_stream_consumed
        encoding = "" if read_already else response.headers.get("content-encoding", "")
        copy = _Copy(content_type=content_type, encoding=encoding)
        media = content_type.split(";", 1)[0].strip().lower()

        etag = response.headers.get("etag")
        last_modified = _http_date(response.headers.get("last-modified"))

        def ended(read: _Copy) -> None:
            if isinstance(tell, _Asked):
                put = self._queue_answered(tell, read)
            else:
                put = self._queue_read(url_requested, url, read, media, tell, etag=etag, last_modified=last_modified)
            noted.answered(reads.Telling.READ, kept=put is Put.QUEUED)

        if read_already:
            copy.feed(response.content)
            copy.end()
            ended(copy)
        elif isinstance(response.stream, httpx.SyncByteStream):
            response.stream = _Teed(response.stream, copy, ended, self._dropped, lambda exc: self._broke(tell, exc))

    def _broke(self, tell: TellFetch | _Asked, exc: httpx.TransportError) -> None:
        """A labelled body that broke while it arrived: a search is told with its error, as one that failed
        before it was answered is; a record read in part is not told (see the module's docstring)."""
        if isinstance(tell, _Asked):
            error = f"{type(exc).__name__}: {exc}"
            self._guarded(lambda: self._queue_search(tell, error=error))

    def close(self) -> None:
        self._inner.close()

    # -- the label ------------------------------------------------------------

    def _labelled(self, request: httpx.Request, noted: reads.Request) -> TellFetch | _Asked | None:
        """What the plugin's label says of a request, or None for one that is not told.

        `noted` is marked for every request the label did not leave alone, a label
        that raised or that asks for what cannot be told included: whatever such a
        request was for, nobody can say its answer was not the record's.
        """
        try:
            body, streamed = request.content, False
        except httpx.RequestNotRead:
            # A body sent as a stream is read by the connection, never here, so
            # the label sees none.
            body, streamed = b"", True
        outgoing = OutgoingRequest(method=request.method, url=str(request.url), body=body)
        noted.marked = True
        try:
            tell = self._label(outgoing)
        except Exception as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- a raising label is not told
            # A label is plugin code, asked of every request; its bug must not fail the museum fetch.
            log.warning(
                "a plugin's label raised, so its request is not told",
                extra={"event": "heresay.label_failed", "source": self._source, "error": repr(exc)},
            )
            return None
        noted.marked = tell is not None
        if tell is not None and not isinstance(tell, TellFetch | TellSearch):
            log.warning(
                "a plugin's label answered something other than a TellFetch or a TellSearch, so its request is not told",
                extra={"event": "heresay.label_failed", "source": self._source, "error": repr(tell)},
            )
            return None
        if isinstance(tell, TellFetch) and request.method != "GET":
            # A told fetch carries only the address it was asked at, so a POST's
            # answer would reach Heresay without the body that asked for it.
            log.warning(
                "a plugin's label marks a %s as a fetch, and only a GET is told as one, so its request is not told",
                request.method,
                extra={"event": "heresay.label_failed", "source": self._source, "error": f"TellFetch for {request.method}"},
            )
            return None
        if isinstance(tell, TellSearch):
            # Before anything can refuse it, so a search not queued never
            # leaves an earlier search's link for the records read after it.
            calls.asked()
            try:
                query, scope = _asked_of(outgoing, tell, streamed=streamed)
            except _NotTold as reason:
                self._not_told(str(reason))
                return None
            return _Asked(label=tell, query=query, scope=scope, retrieved_at=self._now(), started=self._monotonic())
        return tell

    def _remember(self, location: str, url_requested: str, tell: TellFetch | _Asked) -> None:
        with self._lock:
            now = self._monotonic()
            for stale in [k for k, (_, _, at) in self._redirects.items() if now - at > _REDIRECT_WAIT_SECONDS]:
                del self._redirects[stale]
            while len(self._redirects) >= _REDIRECTS_REMEMBERED:
                del self._redirects[next(iter(self._redirects))]
            self._redirects[location] = (url_requested, tell, now)

    def _followed(self, url: str) -> tuple[str, TellFetch | _Asked] | None:
        with self._lock:
            remembered = self._redirects.pop(url, None)
        if remembered is None or self._monotonic() - remembered[2] > _REDIRECT_WAIT_SECONDS:
            return None
        return remembered[0], remembered[1]

    # -- queueing -------------------------------------------------------------

    def _queue_read(
        self,
        url_requested: str,
        url_final: str,
        copy: _Copy,
        media: str,
        tell: TellFetch,
        *,
        etag: str | None,
        last_modified: datetime | None,
    ) -> Put:
        kept, total = copy.chars
        fetch = Fetch(
            reader=self._reader,
            witness_audience=tell.audience,
            url_requested=url_requested,
            url_final=url_final,
            retrieved_at=self._now(),
            outcome="read",
            chars_read=kept if copy.cut else None,
            chars_total=total if copy.cut else None,
            etag=etag,
            last_modified=last_modified,
            document=Document(text=copy.text, mime_type=media),
        )
        return self._outbox.put(Kind.FETCH, source=self._source, payload=fetch.wire(), search_key=calls.linked())

    def _queue_gone(self, url_requested: str, url_final: str, status: int, tell: TellFetch) -> Put:
        fetch = Fetch(
            reader=self._reader,
            witness_audience=tell.audience,
            url_requested=url_requested,
            url_final=url_final,
            retrieved_at=self._now(),
            outcome="failed",
            reason=f"HTTP {status} {httpx.codes.get_reason_phrase(status)}",
        )
        return self._outbox.put(Kind.FETCH, source=self._source, payload=fetch.wire(), search_key=calls.linked())

    def _queue_answered(self, asked: _Asked, copy: _Copy) -> Put | None:
        """A search the museum answered: its results, read off the response by the label. None when it cannot be told."""
        if copy.cut:
            self._not_told(f"the museum's answer is past the {TEXT_CAP_BYTES}-byte cap, so its results cannot all be read")
            return None
        try:
            answer = json.loads(copy.text)
        except ValueError as exc:
            self._not_told(f"the museum's answer is not JSON ({exc})")
            return None
        try:
            hits = list(asked.label.results(answer))
        except Exception as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- a results reader is plugin code
            log.warning(
                "a plugin's search results could not be read, so its search is not told",
                extra={"event": "heresay.label_failed", "source": self._source, "error": repr(exc)},
            )
            return None
        return self._queue_search(asked, hits=hits)

    def _queue_search(self, asked: _Asked, *, hits: Sequence[SearchHit | None] = (), error: str | None = None) -> Put:
        """Queue one search with the results Heresay takes, and say what was left out."""
        results: list[SearchResult] = []
        unreadable = untitled = past_cap = 0
        for place, hit in enumerate(hits):
            if not isinstance(hit, SearchHit) or not hit.url:
                unreadable += 1
            elif not hit.title:
                untitled += 1
            elif len(results) >= RESULTS_CAP:
                past_cap += 1
            else:
                # The museum's own place for it, from 0, so a dropped result
                # leaves its gap rather than moving the ones after it up.
                results.append(SearchResult(rank=place, url=hit.url, title=hit.title, snippet=hit.snippet, score=hit.score))
        left_out = {
            name: count for name, count in (("unreadable", unreadable), ("untitled", untitled), ("past_limit", past_cap)) if count
        }
        if left_out:
            log.info(
                "some results a museum's search returned are not told, since Heresay takes none without a URL and a title, "
                "and at most %d",
                RESULTS_CAP,
                extra={"event": "heresay.results_left_out", "source": self._source, **left_out},
            )
        search = Search(
            reader=self._reader,
            provider=self._source,
            query=asked.query,
            scope=asked.scope,
            retrieved_at=asked.retrieved_at,
            results=results,
            duration_ms=max(0, round((self._monotonic() - asked.started) * 1000)),
            error=error,
            # Arrt's own note, under its own name, so a reader of the search
            # knows the museum returned more than the results kept.
            degradation={"arrt_left_out": {"returned": len(hits), **left_out}} if left_out else None,
        )
        key = ambient.new_id()
        put = self._outbox.put(Kind.SEARCH, source=self._source, payload=search.wire(), key=key)
        if put is Put.QUEUED:
            calls.told(key)
        return put


def _http_date(value: str | None) -> datetime | None:
    """A `Last-Modified` header as a time, or `None` when it is absent or not an HTTP date."""
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def reader_name(source: str) -> str:
    """The consumer reader a source's tells are made under: one per source module (Heresay, 2026-11-25)."""
    return f"arrt-{source}"
