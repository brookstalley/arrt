"""Wikipedia asked for one paragraph: one host, one title, bounded, and only about the work it was asked for.

The answer's shape is the API's own of 2026-12-23. The article's title comes from
Wikidata, which anyone can edit, so half of these are titles and answers a
stranger could arrange.
"""

import json

import httpx
import pytest

from arrt.library.registry import RegistryUnavailable
from arrt.library.registry.wikipedia import MAX_BYTES, ArticleOpening, WikipediaClient

NIGHT = "Q45585"
LEAD = "The Starry Night, often called simply Starry Night, is an oil-on-canvas painting by Vincent van Gogh."


def _page(**changes) -> dict:
    return {"pageid": 1, "ns": 0, "title": "The Starry Night", "extract": LEAD, "pageprops": {"wikibase_item": NIGHT}, **changes}


def _answer(page: dict) -> httpx.Response:
    return httpx.Response(200, json={"batchcomplete": True, "query": {"pages": [page]}})


def _client(answer, asked: list | None = None) -> WikipediaClient:
    def handler(request):
        if asked is not None:
            asked.append(request)
        return answer(request) if callable(answer) else answer

    return WikipediaClient(user_agent="arrt test (+https://example.org)", transport=httpx.MockTransport(handler))


def test_it_asks_one_address_for_one_title_under_the_deployments_name():
    asked: list[httpx.Request] = []

    opening = _client(_answer(_page()), asked).opening("The Starry Night", about=NIGHT)

    assert opening == ArticleOpening(text=LEAD, url="https://en.wikipedia.org/wiki/The_Starry_Night")
    (request,) = asked
    assert (request.url.scheme, request.url.host, request.url.path) == ("https", "en.wikipedia.org", "/w/api.php")
    assert request.url.params["titles"] == "The Starry Night"
    assert request.headers["User-Agent"] == "arrt test (+https://example.org)"
    # A wiki redirect resolved would answer about a page the item does not link.
    assert "redirects" not in request.url.params


def test_a_title_is_only_ever_a_title():
    """What would ask for two pages, a section or a template is not sent at all."""
    asked: list[httpx.Request] = []
    client = _client(_answer(_page()), asked)

    for title in ("A|B", "Page#Section", "{{Template}}", "[[Link]]", "<b>", "a\nb", "  ", "é" * 128):
        assert client.opening(title, about=NIGHT) is None

    assert asked == []


def test_the_pages_address_is_built_from_its_title():
    answer = _answer(_page(title='Nu? "Yes" & 100% (Gauguin)'))

    opening = _client(answer).opening("Nu", about=NIGHT)

    assert opening.url == "https://en.wikipedia.org/wiki/Nu%3F_%22Yes%22_%26_100%25_(Gauguin)"


@pytest.mark.parametrize(
    "page",
    [
        _page(pageprops={"wikibase_item": "Q999"}),
        _page(pageprops={}),
        {"ns": 0, "title": "The Starry Night", "missing": True},
        _page(pageprops={"wikibase_item": NIGHT, "disambiguation": ""}),
        _page(extract=""),
        _page(extract="The Starry Night may refer to:\nA painting"),
        _page(extract="word " * 1_000),
        {"title": "The Starry Night", "pageprops": {"wikibase_item": NIGHT}},
    ],
    ids=[
        "another-item",
        "no-item",
        "no-such-page",
        "disambiguation",
        "nothing-written",
        "a-list",
        "no-paragraph",
        "no-extract",
    ],
)
def test_an_article_that_is_not_about_the_work_says_nothing(page):
    assert _client(_answer(page)).opening("The Starry Night", about=NIGHT) is None


@pytest.mark.parametrize(
    ("extract", "text"),
    [
        ("\n\nFirst.\nSecond.", "First."),
        ("The Kiss (; German: Der Kuss) is  a painting.", "The Kiss (German: Der Kuss) is a painting."),
        ("The Kiss ( ; ) is a painting.", "The Kiss is a painting."),
        ("A <b>bold</b> & free text.", "A <b>bold</b> & free text."),
    ],
)
def test_the_first_paragraph_is_given_as_the_text_it_is(extract, text):
    assert _client(_answer(_page(extract=extract))).opening("The Starry Night", about=NIGHT).text == text


def test_a_redirect_is_refused_and_never_followed():
    asked: list[httpx.Request] = []
    elsewhere = httpx.Response(302, headers={"Location": "https://internal.example/w/api.php"})

    with pytest.raises(RegistryUnavailable, match="HTTP 302"):
        _client(elsewhere, asked).opening("The Starry Night", about=NIGHT)

    assert [request.url.host for request in asked] == ["en.wikipedia.org"]


def test_an_answer_past_the_ceiling_is_given_up_on_while_it_is_read():
    """Streamed, so a body with no length and no end costs the ceiling and not the memory of the machine."""
    sent = []

    def endless():
        for _ in range(100):
            sent.append(64 * 1024)
            yield b" " * 64 * 1024

    with pytest.raises(RegistryUnavailable, match="ran past"):
        _client(httpx.Response(200, content=endless())).opening("The Starry Night", about=NIGHT)

    assert sum(sent) <= MAX_BYTES + 2 * 64 * 1024


def test_an_answer_that_trickles_past_the_time_limit_is_given_up_on(monkeypatch):
    """Each read is quick, so the client's own timeout, which is per read, never fires."""
    seconds = iter(range(0, 1_000, 4))
    monkeypatch.setattr("arrt.library.registry.wikipedia.time.monotonic", lambda: next(seconds))
    body = json.dumps({"query": {"pages": [_page()]}}).encode()

    with pytest.raises(RegistryUnavailable, match="longer than"):
        _client(httpx.Response(200, content=(body[i : i + 8] for i in range(0, len(body), 8)))).opening("x", about=NIGHT)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(429),
        httpx.Response(200, content=b"<html>"),
        httpx.Response(200, json={"error": {"code": "maxlag"}}),
        httpx.Response(200, json={"query": {"pages": []}}),
        httpx.Response(200, json=[]),
    ],
    ids=["refused", "not-json", "an-error", "no-page", "a-list"],
)
def test_an_answer_of_another_shape_is_an_outage(answer):
    with pytest.raises(RegistryUnavailable):
        _client(answer).opening("The Starry Night", about=NIGHT)


def test_a_host_that_cannot_be_reached_is_an_outage():
    def down(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(RegistryUnavailable, match="could not be reached"):
        _client(down).opening("The Starry Night", about=NIGHT)
