"""The host's HTTP transport for a plugin: it copies what the plugin's label marks into Hearsay's queue.

One copy point, in the host, and a label in each plugin (owner, 2026-11-25,
"how Arrt tells Hearsay (#451)"). A plugin builds its `httpx.Client` on the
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
  status as Arrt's own reason, since Hearsay has no outcome for "not there".
  Other failures (timeouts, 5xx, refusals) say more about the network than the
  record, and are not told. *That line is the builder's.*
- **A body read only in part is not told**: nobody can say what the rest held.
- **At most 2 MiB of a document's text is kept**, Hearsay's limit. A longer one is
  queued cut, with the characters kept and the characters it had.

**Redirects.** httpx follows a redirect by sending the next request through the
same transport, and nothing on that request says it is a redirect. So a labelled
request answered with a redirect is remembered by the address it points to, and
the request to that address is told under the first one's label, with the first
address as `url_requested` and its own as `url_final`.

**Content encoding.** A transport sees the body before httpx decodes it, so the
copy decodes it itself, with the standard library: gzip and deflate (`zlib`),
and zstd (`compression.zstd`), the encodings this httpx asks for. A body in any
other encoding is not told.
"""

import codecs
import logging
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from compression import zstd
from datetime import UTC, datetime
from email.message import Message
from email.utils import parsedate_to_datetime
from typing import Final, Protocol

import httpx
from hearsay_client import Document, Fetch

from arrt.library.sources.plugin import OutgoingRequest, TellFetch
from arrt.persistence.hearsay_outbox import Kind, Outbox

log = logging.getLogger(__name__)

#: The most of one document's text Hearsay keeps, in bytes of UTF-8. Past it a
#: document is sent cut, and Hearsay marks it so and never reads it as the record.
TEXT_CAP_BYTES: Final[int] = 2 * 1024 * 1024

#: The statuses on a labelled request that mean the museum says the record is gone.
_GONE: Final[frozenset[int]] = frozenset({404, 410})

#: How long a redirect's label waits for the request that follows it, and how
#: many are remembered at once. httpx sends that request at once, so these only
#: bound what an abandoned redirect leaves behind.
_REDIRECT_WAIT_SECONDS: Final[float] = 60.0
_REDIRECTS_REMEMBERED: Final[int] = 256


class Label(Protocol):
    def __call__(self, request: OutgoingRequest, /) -> TellFetch | None: ...


def is_text(content_type: str | None) -> bool:
    """Whether a response of this content type is a document Hearsay keeps."""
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
    ) -> None:
        self._inner = inner
        self._copy: _Copy | None = copy
        self._ended = ended
        self._dropped = dropped

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._inner:
            self._copying(_Copy.feed, chunk)
            yield chunk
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


class TellingTransport(httpx.BaseTransport):
    """One plugin's transport: the museum's, with what the plugin's label marks copied to the queue."""

    def __init__(
        self,
        *,
        source: str,
        label: Label,
        outbox: Outbox,
        inner: httpx.BaseTransport | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._reader = reader_name(source)
        self._label = label
        self._outbox = outbox
        self._inner = inner if inner is not None else httpx.HTTPTransport()
        self._now = now
        self._monotonic = monotonic
        self._lock = threading.Lock()
        # Where a labelled request's redirect points: (first address, label, when).
        self._redirects: dict[str, tuple[str, TellFetch, float]] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        followed = self._followed(url)
        url_requested, tell = followed if followed is not None else (url, self._labelled(request))
        response = self._inner.handle_request(request)
        if tell is not None:
            try:
                self._tap(request, response, url_requested, tell)
            except Exception as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- never fails the fetch
                self._dropped(exc)
        return response

    def _dropped(self, exc: Exception) -> None:
        """A labelled response the copy could not take: not told, and the fetch goes on."""
        log.info(
            "a response a plugin labels could not be copied, so it is not told",
            extra={"event": "hearsay.not_copied", "source": self._source, "error": repr(exc)},
        )

    def _tap(self, request: httpx.Request, response: httpx.Response, url_requested: str, tell: TellFetch) -> None:
        """Remember a redirect, queue a gone record, or copy a text body as it is read."""
        url = str(request.url)
        if response.is_redirect and "location" in response.headers:
            self._remember(str(request.url.join(response.headers["location"])), url_requested, tell)
            return
        if response.status_code in _GONE:
            self._queue_gone(url_requested, url, response.status_code, tell)
            return
        content_type = response.headers.get("content-type", "")
        if not (response.is_success and is_text(content_type)):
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
            self._queue_read(url_requested, url, read, media, tell, etag=etag, last_modified=last_modified)

        if read_already:
            copy.feed(response.content)
            copy.end()
            ended(copy)
        elif isinstance(response.stream, httpx.SyncByteStream):
            response.stream = _Teed(response.stream, copy, ended, self._dropped)

    def close(self) -> None:
        self._inner.close()

    # -- the label ------------------------------------------------------------

    def _labelled(self, request: httpx.Request) -> TellFetch | None:
        try:
            body = request.content
        except httpx.RequestNotRead:
            body = b""
        try:
            tell = self._label(OutgoingRequest(method=request.method, url=str(request.url), body=body))
        except Exception as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- a raising label is not told
            # A label is plugin code, asked of every request; its bug must not fail the museum fetch.
            log.warning(
                "a plugin's label raised, so its request is not told",
                extra={"event": "hearsay.label_failed", "source": self._source, "error": repr(exc)},
            )
            return None
        if tell is not None and not isinstance(tell, TellFetch):
            log.warning(
                "a plugin's label answered something other than a TellFetch, so its request is not told",
                extra={"event": "hearsay.label_failed", "source": self._source, "error": repr(tell)},
            )
            return None
        return tell

    def _remember(self, location: str, url_requested: str, tell: TellFetch) -> None:
        with self._lock:
            now = self._monotonic()
            for stale in [k for k, (_, _, at) in self._redirects.items() if now - at > _REDIRECT_WAIT_SECONDS]:
                del self._redirects[stale]
            while len(self._redirects) >= _REDIRECTS_REMEMBERED:
                del self._redirects[next(iter(self._redirects))]
            self._redirects[location] = (url_requested, tell, now)

    def _followed(self, url: str) -> tuple[str, TellFetch] | None:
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
    ) -> None:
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
        self._outbox.put(Kind.FETCH, source=self._source, payload=fetch.wire())

    def _queue_gone(self, url_requested: str, url_final: str, status: int, tell: TellFetch) -> None:
        fetch = Fetch(
            reader=self._reader,
            witness_audience=tell.audience,
            url_requested=url_requested,
            url_final=url_final,
            retrieved_at=self._now(),
            outcome="failed",
            reason=f"HTTP {status} {httpx.codes.get_reason_phrase(status)}",
        )
        self._outbox.put(Kind.FETCH, source=self._source, payload=fetch.wire())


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
    """The consumer reader a source's tells are made under: one per source module (Hearsay, 2026-11-25)."""
    return f"arrt-{source}"
