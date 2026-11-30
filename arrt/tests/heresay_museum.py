"""A museum for the Heresay tap's tests: the Art Institute plugin, built as the host builds it, on a tap over a mock.

Shared by the tap's tests and the `heresay` command's, so both read a queue the
tap really wrote through the plugin's own calls.
"""

from datetime import UTC, datetime
from pathlib import Path

import httpx

from arrt.library.heresay.tap import TellingTransport
from arrt.library.sources import SourceContext, artic
from arrt.persistence.heresay_outbox import Outbox

FIXTURES = Path(__file__).parent / "fixtures" / "artic"
#: A real answer to the reader's lookup, recorded 2026-11-26 from the museum.
RECORD = (FIXTURES / "object_27992_record.json").read_bytes()
RECORD_URL = "https://api.artic.edu/api/v1/artworks/27992"
PAGE_URL = "https://www.artic.edu/artworks/27992/a-sunday-on-la-grande-jatte-1884"
#: The image service's answer, which the reader asks after the record and which is told of nothing.
INFO_JSON = (FIXTURES.parent / "iiif" / "info_v2_artic.json").read_bytes()
INSTANT = datetime(2026, 11, 26, 5, 0, tzinfo=UTC)


def with_image_service(handler):
    """`handler`, with the image host's `info.json` answered as the museum does, so a handler says only what is told."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.artic.edu" and request.url.path.endswith("/info.json"):
            return httpx.Response(200, content=INFO_JSON, headers={"content-type": "application/json"})
        return handler(request)

    return answer


def plugin_on(outbox: Outbox, handler, *, label=artic.tells, monotonic=None):
    """The Art Institute's parts, as the host builds them, on a tap over `handler`."""
    tap = TellingTransport(
        source="artic",
        label=label,
        outbox=outbox,
        inner=httpx.MockTransport(with_image_service(handler)),
        now=lambda: INSTANT,
        **({} if monotonic is None else {"monotonic": monotonic}),
    )
    parts = artic.PLUGIN.create(
        SourceContext(
            environ={"ARTIC_USER_AGENT": "arrt-test (test@example.org)"},
            user_agent="unused",
            preview_max_bytes=1 << 20,
            transport=tap,
        )
    )
    assert not isinstance(parts, artic.Declined)
    return parts


class Chunked(httpx.SyncByteStream):
    """A body in small chunks, as a museum's arrives, so a copy that decoded or cut
    only whole bodies, or split a character across two chunks, would show."""

    def __init__(self, body: bytes, size: int = 7) -> None:
        self._body = body
        self._size = size

    def __iter__(self):
        for start in range(0, len(self._body), self._size):
            yield self._body[start : start + self._size]


def answering(body: bytes, *, status: int = 200, headers: dict[str, str] | None = None, size: int = 7):
    """A museum that streams `body`, as a real transport's response does: unread until the client reads it."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, stream=Chunked(body, size), headers={"content-type": "application/json", **(headers or {})})

    return handler
