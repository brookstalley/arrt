"""Bounded reads of a holder's images: a preview whole, and an image's head for its size (1.9).

**A plugin's own reads are its own to check** (`docs/source-plugins.md` § What
Arrt does for you): the host checks the locators a reader returns, never the
preview a finder fetches. Every built-in plugin's `fetch_preview` is one call to
`read_preview`, so the rules below hold in one place and a new plugin gets them
by calling it rather than by copying a loop correctly:

- **the URL must pass the plugin's own host predicate**, before any request. The
  predicate is required: a plugin names the one image host its previews come
  from, and a URL its holder's JSON pointed anywhere else is not read;
- **no redirect is followed**, whatever the client's own policy. A redirect would
  take the read to a host the predicate never saw; a holder whose preview
  redirects is answered as one more preview that did not arrive. The Art
  Institute's preview URL, the one size its image service serves without a
  redirect, answers in place (`artic-api-findings.md` § The preview URL answers
  in place);
- **a body past the ceiling is refused, never truncated**: half a JPEG is not a
  smaller preview but a corrupt one nothing downstream can tell from a whole one,
  and reading in chunks means an endless body costs the ceiling, not the box;
- **every outcome is logged with one set of fields** for every plugin: `event`,
  `provider`, `museum` and `preview_url`, which is the address without
  credentials, query or fragment, because a private plugin's holder may take
  its key there. A
  failure adds `reason` (`off_host`, `status` with the `status` answered, or
  `transport` with the `error`), and a refusal past the ceiling adds
  `ceiling_bytes`.

`read_image_size` is the same discipline for the other read a finder makes of an
image, the head of an original read for its pixel size, and `jpeg_size` reads the
size out of the bytes.

Imports nothing from `arrt` but the interface's failure types, from where Arrt
keeps them: this module is part of the interface, re-exported by the package.
"""

import logging
from collections.abc import Callable, Mapping
from typing import Final
from urllib.parse import urlsplit, urlunsplit

import httpx

from arrt.library.discovery.images import ImageSearchFailure

log = logging.getLogger(__name__)

#: The most of an image `read_image_size` reads to find its size. Generous against
#: the 40,798 bytes measured before the frame of a Met original, because the
#: metadata ahead of the frame varies by photograph.
IMAGE_HEAD_BYTES: Final[int] = 256 * 1024

#: What an image host answers for an image it no longer has.
_GONE: Final[frozenset[int]] = frozenset({httpx.codes.NOT_FOUND, httpx.codes.GONE})

#: Start-of-frame markers: every SOFn except DHT (C4), JPG (C8) and DAC (CC),
#: which share the range and carry no frame size.
_START_OF_FRAME: Final[frozenset[int]] = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}

#: Markers that stand alone, with no length after them.
_STANDALONE: Final[frozenset[int]] = frozenset({0x01, *range(0xD0, 0xD9)})

#: The byte every marker starts with, and that may repeat as fill before one.
_MARKER: Final[int] = 0xFF

#: A segment's length counts its own two length bytes, so none is shorter.
_SHORTEST_SEGMENT: Final[int] = 2

#: A frame header's precision byte, then its height and width, two bytes each.
_FRAME_HEADER: Final[int] = 5


class ImageGone(ImageSearchFailure):
    """The image host answered 404 or 410 for an image `read_image_size` was asked to size.

    A subclass of `ImageSearchFailure`, so a plugin that does not tell a gone
    image apart reads it as could-not-be-asked, as it reads every other refusal.
    One that does, as the Met's does, catches this first: a record that names an
    image its host no longer has offers nothing, and the rest of the search
    stands. It is not `LinkGone`, which says the holder's page is gone.
    """


def read_preview(
    client: httpx.Client,
    url: str,
    *,
    max_bytes: int,
    allowed: Callable[[str], bool],
    provider: str,
    museum: str,
    headers: Mapping[str, str] | None = None,
) -> bytes | None:
    """The preview's bytes, or `None` when they could not be got; never raises for the holder's answer.

    `client` is the plugin's own, built on `context.transport` so the host's tap
    sees the read. `max_bytes` is `context.preview_max_bytes`, and a body of
    exactly that many bytes is served. `allowed` is the plugin's static host
    predicate, asked of `url` before any request. `provider` and `museum` name
    the plugin in the log; `headers` go with the request, as the holder asks.

    A missing preview degrades a review card rather than invalidating an image,
    so every way one does not arrive is the same `None` (`Finder.fetch_preview`),
    and the log line is where they differ.
    """
    said = {"provider": provider, "museum": museum, "preview_url": _address(url)}
    if not allowed(url):
        log.warning(
            "refused a preview off its plugin's image host",
            extra={"event": "phase_two.preview_failed", **said, "reason": "off_host"},
        )
        return None
    try:
        with client.stream("GET", url, headers=dict(headers or {}), follow_redirects=False) as response:
            if response.status_code != httpx.codes.OK:
                # A redirect lands here too: none is followed.
                log.warning(
                    "could not cache a preview; the review card will fall back to the source URL",
                    extra={"event": "phase_two.preview_failed", **said, "reason": "status", "status": response.status_code},
                )
                return None
            chunks: list[bytes] = []
            received = 0
            for chunk in response.iter_bytes():
                received += len(chunk)
                if received > max_bytes:
                    log.warning(
                        "a preview exceeded the size ceiling and was refused; "
                        "the review card will fall back to the source URL",
                        extra={"event": "phase_two.preview_too_large", **said, "ceiling_bytes": max_bytes},
                    )
                    return None
                chunks.append(chunk)
    except httpx.HTTPError as exc:
        log.warning(
            "could not cache a preview; the review card will fall back to the source URL",
            extra={
                "event": "phase_two.preview_failed",
                **said,
                "reason": "transport",
                "error": str(exc).replace(url, said["preview_url"]),
            },
        )
        return None
    return b"".join(chunks)


def read_image_size(
    client: httpx.Client,
    url: str,
    *,
    allowed: Callable[[str], bool],
    headers: Mapping[str, str] | None = None,
    max_bytes: int = IMAGE_HEAD_BYTES,
) -> tuple[int, int] | None:
    """An image's (width, height) from the first `max_bytes` of it, or `None` when they hold no JPEG frame.

    Asked with a `Range` header for those bytes, which a host may honour (206) or
    ignore (200); either way no more than `max_bytes` is read, and the read stops
    at the frame. No redirect is followed.

    Raises `ImageGone` for a 404 or 410, and `ImageSearchFailure` for a URL
    `allowed` refuses (before any request), any other answer, or a transport
    failure: the image was named and nothing was learned about it, which is
    could-not-be-asked.
    """
    if not allowed(url):
        raise ImageSearchFailure(f"{_address(url)!r} is not on this plugin's image host, so it is not read.")
    asked = {**(headers or {}), "Range": f"bytes=0-{max_bytes - 1}"}
    head = bytearray()
    try:
        with client.stream("GET", url, headers=asked, follow_redirects=False) as response:
            if response.status_code in _GONE:
                raise ImageGone(f"The image host answered HTTP {response.status_code} for {_address(url)}.")
            if response.status_code not in (httpx.codes.OK, httpx.codes.PARTIAL_CONTENT):
                raise ImageSearchFailure(f"The image host answered HTTP {response.status_code} for {_address(url)}.")
            for chunk in response.iter_bytes():
                head.extend(chunk[: max_bytes - len(head)])
                size = jpeg_size(bytes(head))
                if size is not None or len(head) >= max_bytes:
                    return size
    except httpx.HTTPError as exc:
        raise ImageSearchFailure(f"Could not read the head of {_address(url)}: {exc}") from exc
    return jpeg_size(bytes(head))


def jpeg_size(head: bytes) -> tuple[int, int] | None:
    """The (width, height) in a JPEG's start-of-frame segment, or `None` when `head` holds none.

    `None` covers a body that is not a JPEG and a head cut short before the
    frame, which the caller cannot tell apart and need not: either way the size
    is unknown.
    """
    if head[:2] != b"\xff\xd8":
        return None
    position = 2
    while position + 4 <= len(head):
        if head[position] != _MARKER:
            return None
        marker = head[position + 1]
        if marker == _MARKER:
            # Fill bytes before a marker are allowed.
            position += 1
            continue
        if marker in _STANDALONE:
            position += 2
            continue
        length = int.from_bytes(head[position + 2 : position + 4], "big")
        if length < _SHORTEST_SEGMENT:
            return None
        if marker in _START_OF_FRAME:
            frame = head[position + 4 : position + 4 + _FRAME_HEADER]
            if len(frame) < _FRAME_HEADER:
                return None
            height = int.from_bytes(frame[1:3], "big")
            width = int.from_bytes(frame[3:5], "big")
            return (width, height) if width and height else None
        position += 2 + length
    return None


def _address(url: str) -> str:
    """`url` without credentials, query or fragment, for a log line or a message: a holder's key may travel in either."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url.partition("?")[0].partition("#")[0]
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", ""))
