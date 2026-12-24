"""Every built-in plugin's preview is read through `read_preview`, and the read holds its three rules.

One row per `arrt.sources` entry point, the symbol that names the set, so a plugin
added there without a row fails here by name. Each built-in is built from its own
factory with a `SourceContext` whose transport is a mock museum, as the host
builds it, and its finder's `fetch_preview` is asked of a URL of the shape that
finder records: a body at the ceiling arrives whole, one byte more is refused
with the ceiling logged, a redirect is not followed, and a URL off the plugin's
image host is never requested. A static rule beside it holds that no built-in's
`fetch_preview` reads a body itself. The helper's own rules, which no built-in's
answer reaches, are tested on the helper at the end.
"""

import ast
import functools
import importlib
import importlib.metadata
import logging
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
import pytest
from fakes import FakeRegistry

from arrt.library import sources as interface
from arrt.library.acquisition import urls
from arrt.library.sources import (
    ImageGone,
    ImageSearchFailure,
    SourceContext,
    SourceParts,
    SourcePlugin,
    check_fetchable,
    nga,
    read_image_size,
    read_preview,
)
from arrt.library.sources import previews as previews_module

SOURCES = Path(__file__).resolve().parents[2] / "src" / "arrt" / "library" / "sources"

ENTRY_POINTS = {entry.name: entry for entry in importlib.metadata.entry_points(group="arrt.sources")}

ENVIRON = {"ARTIC_USER_AGENT": "arrt-tests/0", "WIKIDATA_USER_AGENT": "arrt-tests/0", "SMITHSONIAN_API_KEY": "arrt-tests-key"}

#: The preview ceiling every plugin below is built with. Small, so a body past it is cheap to serve.
CEILING = 64

#: A preview URL of the shape each built-in's finder records, on its own image host.
#: `None` for a plugin whose finder offers no images, and so reads no preview.
PREVIEW_URLS: Mapping[str, str | None] = {
    "artic": "https://www.artic.edu/iiif/2/2d484387-2509-5e8e-2c43-22f9981972eb/full/843,/0/default.jpg",
    "cleveland": "https://openaccess-cdn.clevelandart.org/1922.1133/1922.1133_web.jpg",
    "commons": (
        "https://thumb.wikimedia.org/wikipedia/commons/thumb/e/ea/Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg/"
        "960px-Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg"
    ),
    "getty": "https://media.getty.edu/iiif/image/8c255d80-7382-46db-9fa8-892c0d37247e/full/!400,400/0/default.jpg",
    "met": "https://images.metmuseum.org/CRDImages/ep/web-large/DP-42549-001.jpg",
    "navigart": "https://images.navigart.fr/400/5E/76/5E76440.JPG",
    "nga": "https://api.nga.gov/iiif/099e8599-3242-46f4-bf5d-1a2e6032eb13/full/!400,400/0/default.jpg",
    "rijksmuseum": "https://iiif.micr.io/NYkLJ/full/!400,400/0/default.jpg",
    "smithsonian": "https://ids.si.edu/ids/deliveryService?id=SAAM-1977.107.1_2",
    "smk": "https://iip-thumb.smk.dk/iiif/jp2/5712m747g_KMS8010.tif.jp2/full/!1024,/0/default.jpg",
    "vam": "https://framemark.vam.ac.uk/collections/2015HW5093/full/!400,400/0/default.jpg",
    "wikidata": None,
    "yale": "https://images.collections.yale.edu/iiif/2/yuag:3b072179-2fc7-42bc-87cc-9ee4d782b270/full/!400,400/0/default.jpg",
}

READS_PREVIEWS = sorted(name for name, url in PREVIEW_URLS.items() if url is not None)
READS_NONE = sorted(name for name, url in PREVIEW_URLS.items() if url is None)


class Museum:
    """A mock museum answering every request with `answer`, keeping each URL it was asked."""

    def __init__(self, answer) -> None:
        self._answer = answer
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        return self._answer(request)


def finder_of(name: str, museum: Museum, tmp_path: Path, monkeypatch):
    """The finder the plugin `name` builds from its own factory, on a transport over `museum`."""
    plugin = ENTRY_POINTS[name].load()
    assert isinstance(plugin, SourcePlugin)
    if name == "nga":
        # The copy of the open data is kept by a timer and dated by a clock; both are
        # held still, so building the catalogue arms nothing.
        monkeypatch.setattr(
            nga, "NgaCatalogue", functools.partial(nga.NgaCatalogue, clock=lambda: 1.8e9, schedule=lambda d, c: None)
        )
    parts = plugin.create(
        SourceContext(
            environ=ENVIRON,
            user_agent="arrt-tests/0",
            preview_max_bytes=CEILING,
            registry=FakeRegistry(),
            data_dir=tmp_path / "sources" / name,
            transport=httpx.MockTransport(museum),
        )
    )
    assert isinstance(parts, SourceParts), parts
    assert parts.finder is not None, f"{name} built no finder"
    return parts.finder


def events(caplog, event: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if getattr(record, "event", None) == event]


def elsewhere(url: str) -> str:
    """`url` with its host swapped for one no plugin reads from, its path and the rest unchanged."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, "images.elsewhere.example", parts.path, parts.query, parts.fragment))


# -- every built-in ---------------------------------------------------------------


def test_every_built_in_has_a_preview_url_here():
    assert set(PREVIEW_URLS) == set(ENTRY_POINTS)


@pytest.mark.parametrize("name", READS_PREVIEWS)
def test_a_preview_at_the_ceiling_arrives_whole_from_the_plugins_own_transport(name, tmp_path, monkeypatch):
    """The happy path, so the refusals below are refusals and not a transport never reached."""
    url = PREVIEW_URLS[name]
    museum = Museum(lambda request: httpx.Response(200, content=b"x" * CEILING))

    assert finder_of(name, museum, tmp_path, monkeypatch).fetch_preview(url) == b"x" * CEILING
    assert museum.asked == [url]


@pytest.mark.parametrize("name", READS_PREVIEWS)
def test_a_preview_one_byte_past_the_ceiling_is_refused_with_the_ceiling_logged(name, tmp_path, monkeypatch, caplog):
    url = PREVIEW_URLS[name]
    museum = Museum(lambda request: httpx.Response(200, content=b"x" * (CEILING + 1)))

    with caplog.at_level(logging.WARNING):
        assert finder_of(name, museum, tmp_path, monkeypatch).fetch_preview(url) is None

    (refused,) = events(caplog, "phase_two.preview_too_large")
    said = (refused.provider, refused.museum, refused.ceiling_bytes, refused.preview_url)
    # The log names the address without its query, where a holder's key may travel;
    # for a preview whose address has no query, that is the URL itself.
    address = urlunsplit(urlsplit(url)._replace(query="", fragment=""))
    assert said == (name, importlib.import_module(ENTRY_POINTS[name].module).MUSEUM, CEILING, address)


@pytest.mark.parametrize("name", READS_PREVIEWS)
def test_a_preview_that_redirects_is_not_followed(name, tmp_path, monkeypatch, caplog):
    """The redirect stays on the plugin's own host, so only a follower could have read the body behind it."""
    url = PREVIEW_URLS[name]
    moved = urlunsplit((*urlsplit(url)[:2], "/moved.jpg", "", ""))

    def answer(request: httpx.Request) -> httpx.Response:
        if str(request.url) == url:
            return httpx.Response(302, headers={"location": moved})
        return httpx.Response(200, content=b"followed")

    museum = Museum(answer)

    with caplog.at_level(logging.WARNING):
        assert finder_of(name, museum, tmp_path, monkeypatch).fetch_preview(url) is None

    assert museum.asked == [url]
    (failed,) = events(caplog, "phase_two.preview_failed")
    assert (failed.provider, failed.reason, failed.status) == (name, "status", 302)


@pytest.mark.parametrize("name", READS_PREVIEWS)
def test_a_preview_off_the_plugins_image_host_is_never_requested(name, tmp_path, monkeypatch, caplog):
    museum = Museum(lambda request: httpx.Response(200, content=b"x"))

    with caplog.at_level(logging.WARNING):
        assert finder_of(name, museum, tmp_path, monkeypatch).fetch_preview(elsewhere(PREVIEW_URLS[name])) is None

    assert museum.asked == []
    (failed,) = events(caplog, "phase_two.preview_failed")
    assert (failed.provider, failed.reason) == (name, "off_host")


@pytest.mark.parametrize("name", READS_NONE)
def test_a_plugin_that_offers_no_images_reads_no_preview(name, tmp_path, monkeypatch):
    museum = Museum(lambda request: httpx.Response(200, content=b"x"))
    finder = finder_of(name, museum, tmp_path, monkeypatch)

    assert getattr(finder, "offers_images", True) is False
    assert finder.fetch_preview(PREVIEW_URLS["met"]) is None
    assert museum.asked == []


# -- no built-in reads a preview itself ---------------------------------------------


def _built_in_modules() -> list[str]:
    """The file of every plugin this distribution registers, read from its installed entry points."""
    modules = [
        point.value.split(":")[0]
        for point in ENTRY_POINTS.values()
        if point.dist is not None and point.dist.name == "arrt" and point.value.startswith("arrt.library.sources.")
    ]
    return sorted(f"{module.rsplit('.', 1)[1]}.py" for module in modules)


#: Calls that read a body, or send a request that would, which a `fetch_preview` makes only through `read_preview`.
_READS: frozenset[str] = frozenset({"stream", "iter_bytes", "iter_raw", "read", "get", "request", "send"})


def _only_returns_none(function: ast.FunctionDef) -> bool:
    body = function.body
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    return (
        len(body) == 1
        and isinstance(body[0], ast.Return)
        and isinstance(body[0].value, ast.Constant)
        and body[0].value.value is None
    )


def _called(function: ast.FunctionDef) -> set[str]:
    """The names `function` calls, as a bare name or as the last part of an attribute."""
    return {
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name | ast.Attribute)
    }


def _preview_offences(module: str, source: str) -> list[str]:
    """How the `fetch_preview` methods in `source` read a preview other than through `read_preview`.

    A `fetch_preview` calls `read_preview`, or a function of its own module that
    calls it and reads nothing itself (a plugin's client class keeps its one image
    read there), or answers `None` without reading at all.
    """
    functions = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef)]
    readers = {function.name for function in functions if "read_preview" in _called(function)}
    readers -= {function.name for function in functions if _called(function) & _READS}
    offences = []
    for function in functions:
        if function.name != "fetch_preview" or _only_returns_none(function):
            continue
        called = _called(function)
        if not called & (readers | {"read_preview"}):
            offences.append(f"{module}:{function.lineno} fetch_preview does not call read_preview")
        offences += [f"{module}:{function.lineno} fetch_preview calls {name} itself" for name in sorted(called & _READS)]
    return offences


def test_every_built_in_module_is_read_by_the_rule_below():
    """An empty list would let the rule pass over nothing."""
    modules = _built_in_modules()

    assert len(modules) == len(ENTRY_POINTS)
    for module in modules:
        assert "def fetch_preview" in (SOURCES / module).read_text(encoding="utf-8"), module


def test_no_built_in_reads_a_preview_outside_the_helper():
    offences = []
    for module in _built_in_modules():
        offences += _preview_offences(module, (SOURCES / module).read_text(encoding="utf-8"))

    assert offences == []


#: A `fetch_preview` that streams its own body.
_OWN_LOOP = """
class F:
    def fetch_preview(self, url):
        with self._http.stream("GET", url) as r:
            return b"".join(r.iter_bytes())
"""

#: One that hands the read to a client method of the old kind, which reads without the helper.
_OWN_METHOD = """
class F:
    def fetch_preview(self, url):
        return self._api.image(url)
"""

#: One that calls the helper and then reads the body anyway.
_BOTH = """
class F:
    def fetch_preview(self, url):
        read_preview(self._http, url)
        return self._http.get(url).content
"""

#: One whose client method calls the helper and also streams, so it is no reader of the helper's.
_METHOD_ALSO_STREAMS = """
class Api:
    def preview(self, url):
        read_preview(self._http, url)
        with self._http.stream("GET", url) as r:
            return r.read()

class F:
    def fetch_preview(self, url):
        return self._api.preview(url)
"""

_THROUGH_THE_HELPER = """
class F:
    def fetch_preview(self, url):
        return read_preview(self._http, url, max_bytes=1)
"""

_THROUGH_A_METHOD_THAT_CALLS_IT = """
class Api:
    def preview(self, url):
        return read_preview(self._http, url, max_bytes=1)

class F:
    def fetch_preview(self, url):
        return self._api.preview(url)
"""

_NOT_AT_ALL = """
class F:
    def fetch_preview(self, url):
        \"\"\"None.\"\"\"
        return None
"""


@pytest.mark.parametrize(
    ("planted", "said"),
    [
        (_OWN_LOOP, "does not call read_preview"),
        (_OWN_LOOP, "calls stream itself"),
        (_OWN_METHOD, "does not call read_preview"),
        (_BOTH, "calls get itself"),
        (_METHOD_ALSO_STREAMS, "does not call read_preview"),
    ],
)
def test_a_preview_read_another_way_is_an_offence(planted, said):
    offences = _preview_offences("planted.py", planted)
    assert [offence for offence in offences if said in offence], offences


@pytest.mark.parametrize("fine", [_THROUGH_THE_HELPER, _THROUGH_A_METHOD_THAT_CALLS_IT, _NOT_AT_ALL])
def test_a_preview_read_through_the_helper_or_not_at_all_is_not_an_offence(fine):
    assert _preview_offences("fine.py", fine) == []


# -- the helper's own rules ------------------------------------------------------------


def _client(answer) -> tuple[httpx.Client, Museum]:
    museum = Museum(answer)
    return httpx.Client(transport=httpx.MockTransport(museum)), museum


def _anywhere(url: str) -> bool:
    return True


def test_the_helper_logs_no_query_string_and_no_credentials(caplog):
    """A private plugin's holder may take its key in the address it serves a preview from."""
    client, _ = _client(lambda request: httpx.Response(200, content=b"x" * 11))
    url = "https://user:secret@images.example/p.jpg?key=secret#part"

    with caplog.at_level(logging.WARNING):
        assert read_preview(client, url, max_bytes=10, allowed=_anywhere, provider="p", museum="M") is None

    (refused,) = events(caplog, "phase_two.preview_too_large")
    assert refused.preview_url == "https://images.example/p.jpg"
    assert "secret" not in caplog.text


def test_a_transport_failure_is_absent_with_its_error_and_no_query_string(caplog):
    url = "https://images.example/p.jpg?key=secret"

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"could not reach {url}", request=request)

    client, _ = _client(broken)

    with caplog.at_level(logging.WARNING):
        assert read_preview(client, url, max_bytes=10, allowed=_anywhere, provider="p", museum="M") is None

    (failed,) = events(caplog, "phase_two.preview_failed")
    assert (failed.reason, failed.error) == ("transport", "could not reach https://images.example/p.jpg")


def test_the_helper_follows_no_redirect_whatever_the_clients_own_policy():
    museum = Museum(
        lambda request: (
            httpx.Response(301, headers={"location": "https://images.example/b.jpg"})
            if request.url.path == "/a.jpg"
            else httpx.Response(200, content=b"followed")
        )
    )
    client = httpx.Client(transport=httpx.MockTransport(museum), follow_redirects=True)

    assert (
        read_preview(client, "https://images.example/a.jpg", max_bytes=100, allowed=_anywhere, provider="p", museum="M") is None
    )
    assert museum.asked == ["https://images.example/a.jpg"]


def test_a_body_past_the_ceiling_is_not_read_to_its_end():
    """An endless body costs the ceiling, not the box."""
    served = []

    class Endless(httpx.SyncByteStream):
        """Far longer than the ceiling, and finite, so a reader that drains it fails rather than hangs."""

        def __iter__(self):
            for _ in range(10_000):
                served.append(1)
                yield b"x" * 10

    client, _ = _client(lambda request: httpx.Response(200, stream=Endless()))

    assert (
        read_preview(client, "https://images.example/p.jpg", max_bytes=100, allowed=_anywhere, provider="p", museum="M") is None
    )
    assert len(served) == 11


def test_the_headers_given_go_with_the_request():
    seen = []
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: seen.append(r.headers.get("aic-user-agent")) or httpx.Response(200))
    )

    read_preview(
        client,
        "https://images.example/p.jpg",
        max_bytes=10,
        allowed=_anywhere,
        provider="p",
        museum="M",
        headers={"AIC-User-Agent": "who"},
    )

    assert seen == ["who"]


#: The head of the Met's *Wheat Field with Cypresses*, whose frame sits past 40,000 bytes.
HEAD = (Path(__file__).parent.parent / "fixtures" / "met" / "wheat_field_head.bin").read_bytes()


def test_an_images_size_is_read_from_a_ranged_head():
    ranges = []

    def answer(request: httpx.Request) -> httpx.Response:
        ranges.append(request.headers.get("range"))
        return httpx.Response(206, content=HEAD)

    client, _ = _client(answer)

    assert read_image_size(client, "https://images.example/o.jpg", allowed=_anywhere, max_bytes=len(HEAD)) == (4000, 3184)
    assert ranges == [f"bytes=0-{len(HEAD) - 1}"]


def test_a_head_with_no_frame_within_the_bound_has_no_size_and_is_not_read_past_it():
    served = []

    class Endless(httpx.SyncByteStream):
        """Far longer than the bound, and finite, so a reader that drains it fails rather than hangs."""

        def __iter__(self):
            yield b"\xff\xd8"
            for _ in range(10_000):
                served.append(1)
                yield b"\xff\xe1\x00\x10" + b"\x00" * 14

    client, _ = _client(lambda request: httpx.Response(200, stream=Endless()))

    assert read_image_size(client, "https://images.example/o.jpg", allowed=_anywhere, max_bytes=180) is None
    assert len(served) == 10


@pytest.mark.parametrize(
    ("status", "kind"), [(404, ImageGone), (410, ImageGone), (403, ImageSearchFailure), (302, ImageSearchFailure)]
)
def test_a_head_the_host_will_not_serve_says_why(status, kind):
    client, museum = _client(lambda request: httpx.Response(status, headers={"location": "https://images.example/b.jpg"}))

    with pytest.raises(ImageSearchFailure) as raised:
        read_image_size(client, "https://images.example/o.jpg?key=secret", allowed=_anywhere)

    assert type(raised.value) is kind
    assert "secret" not in str(raised.value)
    assert museum.asked == ["https://images.example/o.jpg?key=secret"]


def test_a_head_off_the_host_is_refused_before_any_request():
    client, museum = _client(lambda request: httpx.Response(200, content=HEAD))

    with pytest.raises(ImageSearchFailure, match="not on this plugin's image host"):
        read_image_size(client, "https://images.example/o.jpg", allowed=lambda url: False)

    assert museum.asked == []


def test_a_head_whose_transport_fails_could_not_be_asked():
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client, _ = _client(broken)

    with pytest.raises(ImageSearchFailure) as raised:
        read_image_size(client, "https://images.example/o.jpg", allowed=_anywhere)

    assert type(raised.value) is ImageSearchFailure


def test_the_interface_exports_the_hosts_own_address_check():
    """A plugin composing `check_fetchable` into its predicate gets the check acquisition makes, not a copy."""
    assert (interface.check_fetchable, interface.UrlRefused) == (urls.check_fetchable, urls.UrlRefused)
    assert interface.read_preview is previews_module.read_preview
    with pytest.raises(interface.UrlRefused, match="not a fetchable scheme"):
        check_fetchable("ftp://images.example/p.jpg", resolve=lambda host: pytest.fail(f"{host} was looked up"))
