"""What the tap tells Heresay of a museum's searches, driven through the Art Institute plugin and the host's containment.

A search is told with the query exactly as the museum received it, and with
what the museum's response returned (owner, 2026-11-25: "query and response are
fine"). So each test compares what was queued against the request the mock
museum received, never against the `ImageQuery` Arrt asked the plugin with, and
spells the payload out rather than building it with the client's own `wire()`.
The calls go through `SourceRoster.of`, the host's containment, wherever the
link between a search and the records read for it is the claim, because only the
host knows where a search call begins and ends.
"""

import json
import logging
import threading
from urllib.parse import quote

import httpx
import pytest
from fakes import a_decodable_jpeg
from heresay_museum import INSTANT, PAGE_URL, RECORD, RECORD_URL, answering, plugin_on, with_image_service

from arrt.library.discovery.browse import BrowseQuery, OfferedGroup
from arrt.library.discovery.engine import ProposedWork, WorkList
from arrt.library.discovery.images import ImageQuery, ImageSearchFailure
from arrt.library.discovery.phase_two import PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.heresay.tap import QUERY_CAP_CHARS, RESULTS_CAP, TellingTransport
from arrt.library.services.pictures import PictureStore
from arrt.library.services.previews import PreviewCache
from arrt.library.services.runner import DiscoveryRunner
from arrt.library.sources import TellSearch, artic
from arrt.library.sources.loading import Deadlines, SourceRoster
from arrt.persistence.discovery_records import InitiatedBy
from arrt.persistence.heresay_outbox import Kind, Outbox, Put

SEARCH_URL = "https://api.artic.edu/api/v1/artworks/search"
FIELDS = (
    "id,title,artist_title,artist_display,date_display,medium_display,dimensions,description,"
    "image_id,is_public_domain,thumbnail,api_link"
)
TITLE = "A Sunday on La Grande Jatte"


@pytest.fixture
def outbox(tmp_path):
    box = WatchedOutbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: INSTANT)
    yield box
    box.close()


class WatchedOutbox(Outbox):
    """The queue, saying when an item lands: a search past its deadline is queued on the plugin's own thread."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.landed = threading.Event()

    def put(self, *args, **kwargs):
        try:
            return super().put(*args, **kwargs)
        finally:
            self.landed.set()


def queued(outbox: Outbox) -> list:
    return list(outbox.next_waiting(500))


class Ticks:
    """A monotonic clock that moves a quarter of a second each time it is read."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        self.now += 0.25
        return self.now


def entry(identifier: int, title: str | None, *, score: float = 40.0) -> dict:
    """One record as the Art Institute's search returns it."""
    record = {
        "id": identifier,
        "artist_title": "Georges Seurat",
        "image_id": f"image-{identifier}",
        "is_public_domain": True,
        "thumbnail": {"width": 3000, "height": 2000},
        "api_link": f"https://api.artic.edu/api/v1/artworks/{identifier}",
        "_score": score,
    }
    if title is not None:
        record["title"] = title
    return record


def search_answer(*entries: dict) -> bytes:
    return json.dumps({"config": {"iiif_url": "https://www.artic.edu/iiif/2"}, "data": list(entries)}).encode()


class Museum:
    """A mock Art Institute that keeps every request it received, and answers by address."""

    def __init__(self, answer) -> None:
        self.received: list[httpx.Request] = []
        self._answer = answer

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.received.append(request)
        return self._answer(request)


def json_response(body: bytes, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=body, headers={"content-type": "application/json"})


# -- a search is told as the museum received it ------------------------------------


def test_a_search_with_results_is_told_with_the_query_and_scope_the_museum_received(outbox):
    museum = Museum(lambda request: json_response(search_answer(entry(27992, "A Sunday on La Grande Jatte — 1884"))))
    parts = plugin_on(outbox, museum, monotonic=Ticks())

    found = parts.finder.find_images(ImageQuery(title=TITLE, artist="Georges Seurat"))

    assert [image.url for image in found] == ["https://api.artic.edu/api/v1/artworks/27992"]
    [sent] = museum.received
    [item] = queued(outbox)
    assert (item.kind, item.source, item.search_key) == (Kind.SEARCH, "artic", None)
    # Read off the request the museum received: its `q`, and every other parameter as the scope.
    assert item.payload["query"] == sent.url.params["q"]
    assert item.payload["scope"] == {name: value for name, value in sent.url.params.items() if name != "q"}
    assert item.payload == {
        "reader": "arrt-artic",
        "audience": "product",
        "provider": "artic",
        "query": "A Sunday on La Grande Jatte",
        "scope": {"limit": "10", "fields": FIELDS},
        "retrieved_at": "2026-11-26T05:00:00Z",
        "duration_ms": 250,
        "result_count": 1,
        "error": None,
        "degradation": None,
        "results": [
            {
                "rank": 0,
                "url": "https://api.artic.edu/api/v1/artworks/27992",
                "title": "A Sunday on La Grande Jatte — 1884",
                "snippet": None,
                "score": 40.0,
            }
        ],
    }


def test_a_search_that_found_nothing_is_told_with_no_results_and_no_error(outbox):
    parts = plugin_on(outbox, answering(search_answer()))

    assert list(parts.finder.find_images(ImageQuery(title=TITLE))) == []

    [item] = queued(outbox)
    assert (item.payload["query"], item.payload["result_count"], item.payload["results"], item.payload["error"]) == (
        TITLE,
        0,
        [],
        None,
    )


def test_a_search_the_museum_failed_is_told_with_its_status_as_the_error(outbox):
    parts = plugin_on(outbox, Museum(lambda request: json_response(b'{"error": "down"}', status=503)))

    with pytest.raises(ImageSearchFailure):
        parts.finder.find_images(ImageQuery(title=TITLE))

    [item] = queued(outbox)
    assert (item.kind, item.payload["query"], item.payload["results"], item.payload["error"]) == (
        Kind.SEARCH,
        TITLE,
        [],
        "HTTP 503 Service Unavailable",
    )


def test_a_search_that_failed_on_the_way_is_told_with_the_failure_and_the_failure_still_reaches_the_plugin(outbox):
    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    parts = plugin_on(outbox, refused)

    with pytest.raises(ImageSearchFailure, match="connection refused"):
        parts.finder.find_images(ImageQuery(title=TITLE))

    [item] = queued(outbox)
    assert (item.payload["query"], item.payload["results"], item.payload["error"]) == (
        TITLE,
        [],
        "ConnectError: connection refused",
    )


def test_a_search_answered_past_its_deadline_is_still_told_with_what_the_museum_returned(outbox):
    release = threading.Event()

    def slow(request: httpx.Request) -> httpx.Response:
        assert release.wait(10), "the test never released the museum"
        return json_response(search_answer(entry(27992, "A Sunday on La Grande Jatte — 1884")))

    parts = plugin_on(outbox, slow)
    roster = SourceRoster.of(finders=[parts.finder], deadlines=Deadlines(finder=0.05))

    with pytest.raises(ImageSearchFailure, match="could not be asked"):
        list(roster.finders[0].find_images(ImageQuery(title=TITLE)))
    assert queued(outbox) == []
    release.set()

    assert outbox.landed.wait(10), "the late answer was never queued"
    [item] = queued(outbox)
    assert (item.payload["query"], [result["url"] for result in item.payload["results"]]) == (
        TITLE,
        ["https://api.artic.edu/api/v1/artworks/27992"],
    )


def test_a_query_longer_than_heresay_keeps_is_not_told_and_never_cut(outbox, caplog):
    museum = Museum(lambda request: json_response(search_answer()))
    parts = plugin_on(outbox, museum)
    title = "x" * (QUERY_CAP_CHARS + 1)

    with caplog.at_level(logging.INFO, logger="arrt.library.heresay.tap"):
        assert list(parts.finder.find_images(ImageQuery(title=title))) == []

    assert museum.received[0].url.params["q"] == title
    assert queued(outbox) == []
    assert [record.event for record in caplog.records if getattr(record, "event", "").startswith("heresay.")] == [
        "heresay.search_not_told"
    ]


def test_a_query_exactly_as_long_as_heresay_keeps_is_told_whole(outbox):
    title = "x" * QUERY_CAP_CHARS
    parts = plugin_on(outbox, answering(search_answer()))

    parts.finder.find_images(ImageQuery(title=title))

    [item] = queued(outbox)
    assert item.payload["query"] == title


def raising(answer: object) -> list:
    raise KeyError("data")


@pytest.mark.parametrize(
    ("label", "response", "reason"),
    [
        (TellSearch(results=raising, query_param="q"), json_response(search_answer()), None),
        (TellSearch(results=artic._search_results, query_param="query"), json_response(search_answer()), "no single 'query'"),
        (TellSearch(results=artic._search_results, query_param="q"), json_response(b"<html>busy</html>"), "not JSON"),
        (
            TellSearch(results=artic._search_results, query_param="q"),
            httpx.Response(200, content=b"\xff\xd8", headers={"content-type": "image/jpeg"}),
            "not a document",
        ),
    ],
    ids=["results-reader-raises", "query-parameter-missing", "answer-not-json", "answer-not-text"],
)
def test_a_labelled_search_that_cannot_be_told_as_received_is_not_told_and_the_search_goes_on(
    outbox, caplog, label, response, reason
):
    museum = Museum(lambda request: response)
    client = httpx.Client(
        transport=TellingTransport(
            source="artic", label=lambda request: label, outbox=outbox, inner=httpx.MockTransport(museum), now=lambda: INSTANT
        )
    )

    with caplog.at_level(logging.INFO, logger="arrt.library.heresay.tap"):
        answered = client.get(f"{SEARCH_URL}?q={quote(TITLE)}")

    assert answered.content == response.content
    assert queued(outbox) == []
    [said] = [record for record in caplog.records if getattr(record, "event", "").startswith("heresay.")]
    if reason is None:
        assert said.event == "heresay.label_failed"
    else:
        assert (said.event, reason in said.reason) == ("heresay.search_not_told", True)


# -- what a told search carries, and what it never does ---------------------------


def test_a_result_with_no_title_is_left_out_and_counted_and_the_rest_keep_their_places(outbox, caplog):
    parts = plugin_on(outbox, answering(search_answer(entry(1, None), entry(27992, "A Sunday on La Grande Jatte — 1884"))))

    with caplog.at_level(logging.INFO, logger="arrt.library.heresay.tap"):
        parts.finder.find_images(ImageQuery(title=TITLE))

    [item] = queued(outbox)
    assert [(result["rank"], result["url"]) for result in item.payload["results"]] == [
        (1, "https://api.artic.edu/api/v1/artworks/27992")
    ]
    assert item.payload["result_count"] == 1
    assert item.payload["degradation"] == {"arrt_left_out": {"returned": 2, "untitled": 1}}
    [left_out] = [record for record in caplog.records if getattr(record, "event", None) == "heresay.results_left_out"]
    assert left_out.untitled == 1


def test_results_past_the_hundred_heresay_takes_are_left_out_and_said_so(outbox):
    entries = [entry(index, f"Study {index}") for index in range(RESULTS_CAP + 2)]
    parts = plugin_on(outbox, answering(search_answer(*entries)))

    parts.finder.find_images(ImageQuery(title=TITLE))

    [item] = queued(outbox)
    assert [result["rank"] for result in item.payload["results"]] == list(range(RESULTS_CAP))
    assert item.payload["degradation"] == {"arrt_left_out": {"returned": RESULTS_CAP + 2, "past_limit": 2}}


def test_the_raw_search_response_is_never_queued_as_a_fetch(outbox):
    parts = plugin_on(outbox, answering(search_answer(entry(27992, "A Sunday on La Grande Jatte — 1884"))))

    parts.finder.find_images(ImageQuery(title=TITLE))

    assert [item.kind for item in queued(outbox)] == [Kind.SEARCH]


# -- a browse ----------------------------------------------------------------------

#: The museum's answers to a browse, by the aggregation its body asks for.
HOLDINGS = {
    "Georges Seurat": {
        "doc_count": 5,
        "top": {"hits": {"hits": [{"_score": None, "_source": entry(27992, "A Sunday on La Grande Jatte — 1884")}]}},
    },
    "Wassily Kandinsky": {"doc_count": 0, "top": {"hits": {"hits": []}}},
}
SURNAMES = {"Wassily Kandinsky": {"who": {"buckets": [{"key": "vasily kandinsky", "doc_count": 24}]}}}
RECOVERED = {
    "Wassily Kandinsky": {
        "doc_count": 24,
        "top": {"hits": {"hits": [{"_score": None, "_source": entry(8624, "Improvisation No. 30 (Cannons)")}]}},
    }
}


def browse_museum(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    if "by_surname" in body["aggs"]:
        buckets = {"by_surname": {"buckets": SURNAMES}}
    elif "Georges Seurat" in body["aggs"]["by_facet"]["filters"]["filters"]:
        buckets = {"by_facet": {"buckets": HOLDINGS}}
    else:
        buckets = {"by_facet": {"buckets": RECOVERED}}
    return json_response(json.dumps({"config": {"iiif_url": "https://www.artic.edu/iiif/2"}, "aggregations": buckets}).encode())


def test_a_browse_tells_each_search_it_made_with_its_own_body_and_its_own_results(outbox):
    museum = Museum(browse_museum)
    parts = plugin_on(outbox, museum)
    roster = SourceRoster.of(collection=parts.collection)

    groups = roster.collection.browse([BrowseQuery("Georges Seurat"), BrowseQuery("Wassily Kandinsky")], per_query=2)

    assert [group.matched for group in groups] == [5, 24]
    holdings, surnames, recovered = museum.received
    searches = queued(outbox)
    # The surname check asks for names, not records, so it is not told; nothing is a fetch.
    assert [item.kind for item in searches] == [Kind.SEARCH, Kind.SEARCH]
    for item, sent in zip(searches, (holdings, recovered), strict=True):
        assert item.payload["query"] == ""
        assert item.payload["scope"] == json.loads(sent.content)
    assert [[(result["url"], result["title"]) for result in item.payload["results"]] for item in searches] == [
        [("https://api.artic.edu/api/v1/artworks/27992", "A Sunday on La Grande Jatte — 1884")],
        [("https://api.artic.edu/api/v1/artworks/8624", "Improvisation No. 30 (Cannons)")],
    ]
    assert "by_surname" in json.loads(surnames.content)["aggs"]


# -- a record read for a search is linked to it ------------------------------------


class SearchThenRead:
    """A museum plugin whose search reads each record it finds, as one whose search returns ids does."""

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    @property
    def provider(self) -> str:
        return "artic"

    def find_images(self, query: ImageQuery) -> list:
        self._client.get(f"{SEARCH_URL}?q={quote(query.title)}")
        self._client.get(RECORD_URL)
        return []

    def fetch_preview(self, url: str) -> bytes | None:
        return None


def record_or_search(record_status: int = 200):
    """The museum: a search that finds the record, and the record, or its status when it is gone."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return json_response(search_answer(entry(27992, "A Sunday on La Grande Jatte — 1884")))
        if record_status != 200:
            return json_response(b'{"detail": "gone"}', status=record_status)
        return json_response(RECORD)

    return handler


def test_a_record_read_inside_a_search_call_is_linked_to_it_and_one_read_after_is_not(outbox):
    tap = TellingTransport(
        source="artic",
        label=artic.tells,
        outbox=outbox,
        inner=httpx.MockTransport(with_image_service(record_or_search())),
        now=lambda: INSTANT,
    )
    client = httpx.Client(transport=tap)
    reader = artic.ArticReader(user_agent="arrt-test (test@example.org)", client=client)
    roster = SourceRoster.of(finders=[SearchThenRead(client)], readers={"artic": (artic.claims, reader)})

    list(roster.finders[0].find_images(ImageQuery(title=TITLE)))
    roster.route(PAGE_URL).reader.read(PAGE_URL)

    search, during, after = queued(outbox)
    assert (search.kind, during.kind, after.kind) == (Kind.SEARCH, Kind.FETCH, Kind.FETCH)
    assert during.search_key == search.key
    assert after.search_key is None


def test_a_record_the_museum_says_is_gone_inside_a_search_call_is_linked_to_it(outbox):
    tap = TellingTransport(
        source="artic", label=artic.tells, outbox=outbox, inner=httpx.MockTransport(record_or_search(410)), now=lambda: INSTANT
    )
    roster = SourceRoster.of(finders=[SearchThenRead(httpx.Client(transport=tap))])

    list(roster.finders[0].find_images(ImageQuery(title=TITLE)))

    search, gone = queued(outbox)
    assert (gone.kind, gone.payload["outcome"], gone.search_key) == (Kind.FETCH, "failed", search.key)


class SearchTwiceThenRead:
    """A plugin whose call searches twice and then reads a record: the second search is the one the record is for."""

    def __init__(self, client: httpx.Client, second: str) -> None:
        self._client = client
        self._second = second

    @property
    def provider(self) -> str:
        return "artic"

    def find_images(self, query: ImageQuery) -> list:
        self._client.get(f"{SEARCH_URL}?q={quote(query.title)}")
        self._client.get(f"{SEARCH_URL}?q={quote(self._second)}")
        self._client.get(RECORD_URL)
        return []

    def fetch_preview(self, url: str) -> bytes | None:
        return None


def test_a_record_read_after_a_search_that_was_not_told_is_linked_to_no_search_rather_than_an_earlier_one(outbox):
    """The second search's query is past Heresay's limit, so it is not told; the record was read for it, not the first."""
    tap = TellingTransport(
        source="artic",
        label=artic.tells,
        outbox=outbox,
        inner=httpx.MockTransport(with_image_service(record_or_search())),
        now=lambda: INSTANT,
    )
    roster = SourceRoster.of(finders=[SearchTwiceThenRead(httpx.Client(transport=tap), "x" * (QUERY_CAP_CHARS + 1))])

    list(roster.finders[0].find_images(ImageQuery(title=TITLE)))

    first, fetch = queued(outbox)
    assert (first.kind, first.payload["query"]) == (Kind.SEARCH, TITLE)
    assert (fetch.kind, fetch.search_key) == (Kind.FETCH, None)


def test_a_record_read_after_a_search_the_queue_could_not_take_is_linked_to_no_search(tmp_path):
    """A full queue refuses the second search; the record after it still lands in neither's name."""

    class FullForTheSecondSearch(Outbox):
        searches = 0

        def put(self, kind, **kwargs):
            if kind is Kind.SEARCH:
                self.searches += 1
                if self.searches == 2:
                    return Put.FULL
            return super().put(kind, **kwargs)

    box = FullForTheSecondSearch(tmp_path / "outbox.sqlite", now=lambda: INSTANT)
    tap = TellingTransport(
        source="artic",
        label=artic.tells,
        outbox=box,
        inner=httpx.MockTransport(with_image_service(record_or_search())),
        now=lambda: INSTANT,
    )
    roster = SourceRoster.of(finders=[SearchTwiceThenRead(httpx.Client(transport=tap), "Seurat")])

    list(roster.finders[0].find_images(ImageQuery(title=TITLE)))

    first, fetch = queued(box)
    assert first.kind is Kind.SEARCH
    assert (fetch.kind, fetch.search_key) == (Kind.FETCH, None)
    box.close()


class BrowseThenRead:
    """A collection whose browse reads a record it found, on the same tapped client."""

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    @property
    def provider(self) -> str:
        return "artic"

    def browse(self, queries, *, per_query: int):
        self._client.get(f"{SEARCH_URL}?q={quote(queries[0].artist)}")
        self._client.get(RECORD_URL)
        return tuple(OfferedGroup(query=query, matched=0, works=()) for query in queries)


def test_a_record_read_inside_a_browse_is_linked_to_its_search(outbox):
    tap = TellingTransport(
        source="artic",
        label=artic.tells,
        outbox=outbox,
        inner=httpx.MockTransport(with_image_service(record_or_search())),
        now=lambda: INSTANT,
    )
    roster = SourceRoster.of(collection=BrowseThenRead(httpx.Client(transport=tap)))

    roster.collection.browse([BrowseQuery("Georges Seurat")], per_query=2)

    search, fetch = queued(outbox)
    assert (search.kind, fetch.kind, fetch.search_key) == (Kind.SEARCH, Kind.FETCH, search.key)


def test_a_record_read_by_a_search_called_outside_the_host_is_not_linked(outbox):
    # The link is the host's: only its containment knows where a search call begins and ends.
    tap = TellingTransport(
        source="artic",
        label=artic.tells,
        outbox=outbox,
        inner=httpx.MockTransport(with_image_service(record_or_search())),
        now=lambda: INSTANT,
    )

    SearchThenRead(httpx.Client(transport=tap)).find_images(ImageQuery(title=TITLE))

    search, fetch = queued(outbox)
    assert (search.kind, fetch.kind, fetch.search_key) == (Kind.SEARCH, Kind.FETCH, None)


# -- a discovery run ------------------------------------------------------------------

MARKERS = {
    "intent": "MARKER-INTENT-why-it-was-asked",
    "rationale": "MARKER-RATIONALE-phase-one",
    "strategy": "MARKER-STRATEGY-phase-one",
    "citation": "https://example.org/MARKER-CITATION",
    "watch": "MARKER-WATCH-id",
    "artist": "MARKER-ARTIST",
}


def test_a_discovery_run_tells_one_search_per_work_asked_in_rank_order_and_nothing_of_why(services, engine, settings, outbox):
    titles = ("A Sunday on La Grande Jatte", "Bathers at Asnières")

    picture = a_decodable_jpeg()

    def museum(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.artic.edu":
            # A preview: an image, which is never told.
            return httpx.Response(200, content=picture, headers={"content-type": "image/jpeg"})
        asked = request.url.params["q"]
        return json_response(search_answer(entry(1, f"{asked} (study)", score=9.0), entry(2, asked, score=50.0)))

    parts = plugin_on(outbox, museum)
    pool = ImageSourcePool(list(SourceRoster.of(finders=[parts.finder]).finders))
    runner = DiscoveryRunner(
        services.discovery,
        services.spend,
        engine,
        settings.discovery_settings,
        images=PhaseTwoEngine(pool, profile=settings.quality_profile),
        previews=PreviewCache(PictureStore(settings.pictures_path, art_root=settings.art_root, sources=pool)),
        spawn=lambda work: work(),
        check_page=lambda url: url,
    )
    engine.result = WorkList(
        works=tuple(ProposedWork(title=title, artist=MARKERS["artist"], rationale=MARKERS["rationale"]) for title in titles),
        strategy=MARKERS["strategy"],
        citations=(MARKERS["citation"],),
    )

    runner.start(intent_text=MARKERS["intent"], initiated_by=InitiatedBy.MCP_CLIENT, watch_id=MARKERS["watch"])

    searches = queued(outbox)
    assert [(item.kind, item.payload["query"]) for item in searches] == [(Kind.SEARCH, title) for title in titles]
    for item, title in zip(searches, titles, strict=True):
        assert [(result["rank"], result["title"]) for result in item.payload["results"]] == [
            (0, f"{title} (study)"),
            (1, title),
        ]
    told = json.dumps([item.payload for item in searches])
    assert [name for name, marker in MARKERS.items() if marker in told] == []
