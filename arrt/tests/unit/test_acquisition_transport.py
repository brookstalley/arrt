"""Redirect following, which is where the fetch policy would otherwise have a hole.

The policy runs against the URL the catalogue recorded. A client left to follow
redirects itself would let a checked public URL answer with a `Location:` pointing
at the operator's own network — so the following happens in the transport, and
every hop is re-checked.
"""

import httpx
import pytest

from arrt.library.acquisition.direct import (
    BodyUndecodable,
    HttpRefused,
    RedirectRefused,
    SourceUnreachable,
    direct_fetch,
)
from arrt.library.acquisition.transport import MAX_REDIRECTS, http_stream
from arrt.library.acquisition.urls import UrlRefused
from arrt.persistence.records import FailureKind
from arrt.services.errors import ServiceError


class _Response:
    def __init__(self, status, *, url, location=None, body=b""):
        self.status_code = status
        self.url = _Url(url)
        self.headers = {} if location is None else {"location": location}
        self._body = body

    @property
    def is_redirect(self):
        return self.status_code in (301, 302, 303, 307, 308)

    def iter_bytes(self, _size):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Url(str):
    __slots__ = ()

    def join(self, other):
        from urllib.parse import urljoin

        return _Url(urljoin(str(self), other))


class _Client:
    """Answers a scripted sequence, recording every URL it was actually asked for."""

    def __init__(self, script):
        self._script = script
        self.requested = []

    def stream(self, _method, url, **_kwargs):
        self.requested.append(url)
        return self._script[url]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def patched(monkeypatch):
    def install(script):
        client = _Client(script)
        monkeypatch.setattr("arrt.library.acquisition.transport.httpx.Client", lambda **_kw: client)
        return client

    return install


def _checks_everything(seen):
    def check(url):
        seen.append(url)
        if "127.0.0.1" in url or "192.168." in url:
            raise UrlRefused(f"{url} is not a public address.")
        return url

    return check


def test_a_direct_answer_streams_its_body(patched):
    patched({"https://m.example.com/a.jpg": _Response(200, url="https://m.example.com/a.jpg", body=b"bytes")})
    with http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks:
        assert b"".join(chunks) == b"bytes"


def test_a_redirect_is_followed_and_its_target_streamed(patched):
    patched(
        {
            "https://m.example.com/a.jpg": _Response(
                302, url="https://m.example.com/a.jpg", location="https://cdn.example.com/a.jpg"
            ),
            "https://cdn.example.com/a.jpg": _Response(200, url="https://cdn.example.com/a.jpg", body=b"moved"),
        }
    )
    with http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks:
        assert b"".join(chunks) == b"moved"


def test_every_hop_goes_through_the_policy(patched):
    seen = []
    patched(
        {
            "https://m.example.com/a.jpg": _Response(
                302, url="https://m.example.com/a.jpg", location="https://cdn.example.com/a.jpg"
            ),
            "https://cdn.example.com/a.jpg": _Response(200, url="https://cdn.example.com/a.jpg", body=b"ok"),
        }
    )
    with http_stream("ua", check=_checks_everything(seen))("https://m.example.com/a.jpg") as chunks:
        b"".join(chunks)
    assert seen == ["https://cdn.example.com/a.jpg"]


def test_a_redirect_to_a_private_host_is_refused_before_it_is_requested(patched):
    # The hole this exists to close: the first URL passes the policy, and the
    # source answers it with a pointer at the operator's own network.
    client = patched(
        {
            "https://m.example.com/a.jpg": _Response(
                302, url="https://m.example.com/a.jpg", location="http://127.0.0.1:8080/admin"
            ),
        }
    )
    with pytest.raises(UrlRefused), http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks:
        b"".join(chunks)
    assert client.requested == ["https://m.example.com/a.jpg"], "the private target must never be requested"


def test_a_relative_location_is_resolved_before_it_is_checked(patched):
    # An unresolved relative location would be checked as a different string than
    # the one actually requested.
    seen = []
    patched(
        {
            "https://m.example.com/art/a.jpg": _Response(301, url="https://m.example.com/art/a.jpg", location="../full/a.jpg"),
            "https://m.example.com/full/a.jpg": _Response(200, url="https://m.example.com/full/a.jpg", body=b"ok"),
        }
    )
    with http_stream("ua", check=_checks_everything(seen))("https://m.example.com/art/a.jpg") as chunks:
        assert b"".join(chunks) == b"ok"
    assert seen == ["https://m.example.com/full/a.jpg"]


def test_a_redirect_with_no_location_is_a_refusal(patched):
    patched({"https://m.example.com/a.jpg": _Response(302, url="https://m.example.com/a.jpg")})
    with (
        pytest.raises(RedirectRefused, match="no location"),
        http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks,
    ):
        b"".join(chunks)


def test_a_location_that_is_no_address_is_a_refusal(patched):
    answer = _Response(302, url="https://m.example.com/a.jpg", location="http://[::1")
    answer.url = httpx.URL("https://m.example.com/a.jpg")
    patched({"https://m.example.com/a.jpg": answer})
    with (
        pytest.raises(RedirectRefused, match="not an address"),
        http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks,
    ):
        b"".join(chunks)


def test_an_endless_redirect_chain_is_bounded(patched):
    patched(
        {"https://m.example.com/a.jpg": _Response(302, url="https://m.example.com/a.jpg", location="https://m.example.com/a.jpg")}
    )
    with (
        pytest.raises(RedirectRefused, match=f"more than {MAX_REDIRECTS}"),
        http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks,
    ):
        b"".join(chunks)


@pytest.mark.parametrize(
    "script",
    [
        {
            "https://m.example.com/a.jpg": _Response(
                302, url="https://m.example.com/a.jpg", location="https://m.example.com/a.jpg"
            )
        },
        {"https://m.example.com/a.jpg": _Response(302, url="https://m.example.com/a.jpg")},
    ],
    ids=["a-redirect-loop", "a-redirect-to-no-location"],
)
def test_a_redirect_the_transport_will_not_follow_is_a_refusal_through_the_fetch(patched, tmp_path, script):
    """Through `direct_fetch`, which words the failure on Activity › Queue: a refusal, never a connection that failed."""
    patched(script)

    result = direct_fetch(
        "https://m.example.com/a.jpg",
        destination=tmp_path / "work.jpg",
        open_stream=http_stream("ua", check=_checks_everything([])),
        max_bytes=1_000,
    )

    assert result.kind is FailureKind.REDIRECT_REFUSED


def test_an_error_status_is_reported_as_a_refusal_carrying_its_status(patched):
    patched({"https://m.example.com/a.jpg": _Response(404, url="https://m.example.com/a.jpg")})
    with (
        pytest.raises(HttpRefused, match="HTTP 404") as refused,
        http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks,
    ):
        b"".join(chunks)

    assert isinstance(refused.value, ServiceError)
    assert refused.value.status == 404


class _Faulty(_Response):
    """A 200 whose connection fails where it is told to: as it opens, while its body is read, or as it closes."""

    def __init__(self, where, fault):
        super().__init__(200, url="https://m.example.com/a.jpg", body=b"bytes")
        self._where = where
        self._fault = fault

    def __enter__(self):
        if self._where == "open":
            raise self._fault
        return self

    def iter_bytes(self, _size):
        yield b"by"
        if self._where == "read":
            raise self._fault

    def __exit__(self, *exc):
        if self._where == "close" and exc[0] is None:
            raise self._fault
        return False


#: The client's own faults, each where it can be met, and what an opener promises to call it.
CLIENT_FAULTS = [
    ("open", httpx.ConnectError("name or service not known"), SourceUnreachable, FailureKind.UNREACHABLE),
    ("open", httpx.ConnectTimeout("timed out"), SourceUnreachable, FailureKind.UNREACHABLE),
    ("read", httpx.ReadTimeout("timed out"), SourceUnreachable, FailureKind.UNREACHABLE),
    ("read", httpx.RemoteProtocolError("peer closed the connection"), SourceUnreachable, FailureKind.UNREACHABLE),
    ("close", httpx.ReadError("the connection was cut as it closed"), SourceUnreachable, FailureKind.UNREACHABLE),
    ("read", httpx.DecodingError("the gzip body is corrupt"), BodyUndecodable, FailureKind.UNREADABLE),
]
FAULT_IDS = [f"{type(fault).__name__}-at-{where}" for where, fault, _, _ in CLIENT_FAULTS]


@pytest.mark.parametrize(("where", "fault", "promised", "kind"), CLIENT_FAULTS, ids=FAULT_IDS)
def test_the_clients_own_fault_is_raised_as_what_an_opener_promises(patched, where, fault, promised, kind):
    """The fetch logic imports no HTTP client, so the transport says the client's faults in the opener's own types."""
    patched({"https://m.example.com/a.jpg": _Faulty(where, fault)})

    with (
        pytest.raises(promised, match=type(fault).__name__) as raised,
        http_stream("ua", check=_checks_everything([]))("https://m.example.com/a.jpg") as chunks,
    ):
        b"".join(chunks)

    assert raised.value.__cause__ is fault


@pytest.mark.parametrize(("where", "fault", "promised", "kind"), CLIENT_FAULTS, ids=FAULT_IDS)
def test_the_clients_own_fault_is_recorded_by_its_kind_through_the_fetch(patched, tmp_path, where, fault, promised, kind):
    """Through `direct_fetch`, which words the failure on Activity › Queue."""
    patched({"https://m.example.com/a.jpg": _Faulty(where, fault)})

    result = direct_fetch(
        "https://m.example.com/a.jpg",
        destination=tmp_path / "work.jpg",
        open_stream=http_stream("ua", check=_checks_everything([])),
        max_bytes=1_000,
    )

    assert result.kind is kind
    assert type(fault).__name__ in result.detail
