"""What the host's transport tells Heresay's queue, driven through the Art Institute plugin's own calls.

Each test builds the plugin the way the host does, from its factory with a
`SourceContext` carrying the tap, and asks it what a run or the fetcher would:
`read` for a record, `find_images` for a search, `fetch_preview` for an image.
The museum is an `httpx.MockTransport` under the tap. What is checked is the
queue the tap wrote and the answer the plugin gave, never the tap alone, so a
plugin that stops building on the host's transport fails here.
"""

import gzip
import json
import logging
import sqlite3
import urllib.request
import zlib
from compression import zstd
from datetime import UTC, datetime

import httpx
import pytest
from heresay_museum import INSTANT, PAGE_URL, RECORD, RECORD_URL, Chunked, answering, plugin_on

from arrt.library.heresay.tap import TEXT_CAP_BYTES, EnvironmentProxies, TellingTransport
from arrt.library.sources import ImageQuery, ImageSearchFailure, OutgoingRequest, TellFetch, TellSearch, artic
from arrt.persistence.heresay_outbox import FORMAT, Counts, Kind, LinkedSearch, Outbox, Put, SearchState, Unusable


@pytest.fixture
def outbox(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: INSTANT)
    yield box
    box.close()


def queued(outbox: Outbox) -> list:
    return list(outbox.next_waiting(100))


# -- a record is told --------------------------------------------------------------


def test_a_record_the_reader_reads_is_queued_with_its_urls_text_and_audience(outbox):
    parts = plugin_on(
        outbox,
        answering(RECORD, headers={"etag": '"v1"', "last-modified": "Tue, 24 Nov 2026 10:00:00 GMT"}),
    )

    locator = parts.reader.read(PAGE_URL)

    assert locator.url == "https://www.artic.edu/iiif/2/2d484387-2509-5e8e-2c43-22f9981972eb"
    [item] = queued(outbox)
    assert (item.kind, item.source, item.search_key) == (Kind.FETCH, "artic", None)
    assert item.payload == {
        "reader": "arrt-artic",
        "witness_audience": "world",
        "url_requested": RECORD_URL,
        "url_final": RECORD_URL,
        "retrieved_at": "2026-11-26T05:00:00Z",
        "outcome": "read",
        "reason": None,
        "chars_read": None,
        "chars_total": None,
        "search": None,
        "published_at": None,
        "etag": '"v1"',
        "last_modified": "2026-11-24T10:00:00Z",
        "document": {"text": RECORD.decode("utf-8"), "sha256": None, "mime_type": "application/json"},
    }


@pytest.mark.parametrize(
    ("encoding", "encode"),
    [
        ("gzip", gzip.compress),
        ("deflate", zlib.compress),
        ("deflate", lambda body: zlib.compress(body, wbits=-zlib.MAX_WBITS)),
        ("zstd", zstd.compress),
    ],
    ids=["gzip", "deflate-zlib", "deflate-raw", "zstd"],
)
def test_a_compressed_record_is_told_as_its_text(outbox, encoding, encode):
    parts = plugin_on(outbox, answering(encode(RECORD), headers={"content-encoding": encoding}))

    parts.reader.read(PAGE_URL)

    [item] = queued(outbox)
    assert item.payload["document"]["text"] == RECORD.decode("utf-8")


@pytest.mark.parametrize("step", [5, 7])
def test_the_copy_decodes_zstd_frame_after_frame(step):
    # This httpx cannot read a body of several zstd frames, so the plugin's read
    # fails and nothing is told; the copy decodes them all, so it never queues a
    # cut text as whole should httpx learn to. The first frame is 5,410 bytes:
    # steps of 5 end it at a step's end, steps of 7 inside one.
    from arrt.library.heresay import tap

    half = len(RECORD) // 2
    body = zstd.compress(RECORD[:half]) + zstd.compress(RECORD[half:])
    unzstd = tap._Unzstd()

    assert len(zstd.compress(RECORD[:half])) == 5410
    assert b"".join(unzstd.decompress(body[i : i + step]) for i in range(0, len(body), step)) == RECORD


def test_a_charset_that_names_no_text_codec_is_read_as_utf8(outbox):
    parts = plugin_on(outbox, answering(RECORD, headers={"content-type": "application/json; charset=hex"}))

    parts.reader.read(PAGE_URL)

    [item] = queued(outbox)
    assert item.payload["document"]["text"] == RECORD.decode("utf-8")


def test_a_fault_of_the_copys_own_never_reaches_the_read(outbox, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="arrt.library.heresay.tap")
    from arrt.library.heresay import tap

    def broken(self, chunk):
        raise RuntimeError("the copy's own bug")

    monkeypatch.setattr(tap._Copy, "feed", broken)
    parts = plugin_on(outbox, answering(RECORD))

    assert parts.reader.read(PAGE_URL).url.endswith("2d484387-2509-5e8e-2c43-22f9981972eb")
    assert queued(outbox) == []
    assert [r for r in caplog.records if getattr(r, "event", None) == "heresay.not_copied"]


def test_a_redirect_with_a_malformed_location_fails_the_read_as_it_would_untapped(outbox):
    def handler(request):
        # An address httpx's URL parser refuses (an unclosed IPv6 host).
        return httpx.Response(301, headers={"location": "https://[::1"})

    parts = plugin_on(outbox, handler)

    # httpx refuses the location as a protocol error, which the plugin reports as
    # a lookup it could not make: the same with the tap as without it.
    with pytest.raises(ImageSearchFailure):
        parts.reader.read(PAGE_URL)
    assert queued(outbox) == []


def test_a_record_in_an_encoding_the_copy_cannot_read_is_read_and_not_told(outbox):
    # An encoding httpx does not decode either is a failure of the read itself.
    # So the museum sends a body httpx decodes, in two encodings, which the copy
    # refuses by name.
    parts = plugin_on(outbox, answering(gzip.compress(gzip.compress(RECORD)), headers={"content-encoding": "gzip, gzip"}))

    assert parts.reader.read(PAGE_URL).url.endswith("2d484387-2509-5e8e-2c43-22f9981972eb")
    assert queued(outbox) == []


def test_a_redirected_record_is_told_from_where_it_was_asked_to_where_it_came_from(outbox):
    moved = "https://api.artic.edu/api/v1/artworks/27992/moved"

    def handler(request):
        if str(request.url) == RECORD_URL:
            return httpx.Response(301, headers={"location": "/api/v1/artworks/27992/moved"})
        return httpx.Response(200, content=RECORD, headers={"content-type": "application/json"})

    parts = plugin_on(outbox, handler)

    parts.reader.read(PAGE_URL)

    [item] = queued(outbox)
    assert (item.payload["url_requested"], item.payload["url_final"]) == (RECORD_URL, moved)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def redirecting(outbox, clock, *, targets=1):
    """A tap whose museum sends record N to `/moved/N`, an address the label does not mark."""

    def handler(request):
        if "/moved/" in request.url.path:
            return httpx.Response(200, stream=Chunked(RECORD), headers={"content-type": "application/json"})
        return httpx.Response(301, headers={"location": f"/api/v1/artworks/moved/{request.url.path.rsplit('/', 1)[1]}"})

    return TellingTransport(source="artic", label=artic.tells, outbox=outbox, inner=httpx.MockTransport(handler), monotonic=clock)


def test_a_redirect_followed_past_its_wait_is_not_told_under_the_first_label(outbox):
    clock = Clock()
    with httpx.Client(transport=redirecting(outbox, clock)) as client:
        assert client.get(RECORD_URL).status_code == 301
        clock.now = 61.0
        client.get("https://api.artic.edu/api/v1/artworks/moved/27992").read()
        assert queued(outbox) == []

        assert client.get(RECORD_URL).status_code == 301
        clock.now = 61.0 + 59.0
        client.get("https://api.artic.edu/api/v1/artworks/moved/27992").read()
    [item] = queued(outbox)
    assert item.payload["url_requested"] == RECORD_URL


def test_the_oldest_remembered_redirect_is_forgotten_past_the_bound(outbox):
    clock = Clock()
    with httpx.Client(transport=redirecting(outbox, clock)) as client:
        for n in range(257):
            client.get(f"https://api.artic.edu/api/v1/artworks/{n}")
        client.get("https://api.artic.edu/api/v1/artworks/moved/0").read()
        assert queued(outbox) == []
        client.get("https://api.artic.edu/api/v1/artworks/moved/256").read()
    [item] = queued(outbox)
    assert item.payload["url_requested"] == "https://api.artic.edu/api/v1/artworks/256"


@pytest.mark.parametrize(("status", "reason"), [(404, "HTTP 404 Not Found"), (410, "HTTP 410 Gone")])
def test_a_record_the_museum_says_is_gone_is_told_as_failed_with_the_status(outbox, status, reason):
    parts = plugin_on(outbox, answering(b'{"status":404}', status=status))

    with pytest.raises(ImageSearchFailure):
        parts.reader.read(PAGE_URL)

    [item] = queued(outbox)
    assert (item.payload["outcome"], item.payload["reason"], item.payload["document"]) == ("failed", reason, None)


@pytest.mark.parametrize("status", [500, 503, 403, 429])
def test_any_other_failure_of_a_record_is_not_told(outbox, status):
    parts = plugin_on(outbox, answering(b"{}", status=status))

    with pytest.raises(ImageSearchFailure):
        parts.reader.read(PAGE_URL)

    assert queued(outbox) == []


# -- a long record is cut -----------------------------------------------------------


def test_a_record_over_the_cap_is_queued_cut_with_what_was_kept_and_what_it_had(outbox):
    # A real record's shape, made long with text of two-byte characters, so a cut
    # that counted bytes as characters, or split one, would show.
    padding = "é" * TEXT_CAP_BYTES
    body = json.dumps({"data": {"id": 27992, "image_id": "abc", "note": padding}}, ensure_ascii=False).encode("utf-8")
    # An odd chunk size, so chunks end inside a two-byte character.
    parts = plugin_on(outbox, answering(body, size=65_537))

    assert parts.reader.read(PAGE_URL).url.endswith("/abc")

    [item] = queued(outbox)
    text = item.payload["document"]["text"]
    assert len(text.encode("utf-8")) <= TEXT_CAP_BYTES
    assert body.decode("utf-8").startswith(text)
    assert item.payload["chars_read"] == len(text)
    assert item.payload["chars_total"] == len(body.decode("utf-8"))
    assert item.payload["chars_read"] < item.payload["chars_total"]


def test_a_record_exactly_at_the_cap_is_whole(outbox):
    head = b'{"data":{"id":27992,"image_id":"abc","note":"'
    tail = b'"}}'
    body = head + b"x" * (TEXT_CAP_BYTES - len(head) - len(tail)) + tail
    parts = plugin_on(outbox, answering(body, size=65_537))

    parts.reader.read(PAGE_URL)

    [item] = queued(outbox)
    assert (item.payload["chars_read"], item.payload["chars_total"]) == (None, None)
    assert item.payload["document"]["text"] == body.decode("utf-8")


# -- what is never told -------------------------------------------------------------

SEARCH_ANSWER = json.dumps(
    {
        "config": {"iiif_url": "https://www.artic.edu/iiif/2"},
        "data": [
            {
                "id": 27992,
                "title": "A Sunday on La Grande Jatte — 1884",
                "artist_title": "Georges Seurat",
                "image_id": "2d484387-2509-5e8e-2c43-22f9981972eb",
                "is_public_domain": True,
                "thumbnail": {"width": 3000, "height": 2000},
                "api_link": "https://api.artic.edu/api/v1/artworks/27992",
                "_score": 50.0,
            }
        ],
    }
).encode()


def test_a_search_and_its_response_are_told_as_a_search_and_never_as_a_fetch(outbox):
    parts = plugin_on(outbox, answering(SEARCH_ANSWER))

    found = parts.finder.find_images(ImageQuery(title="A Sunday on La Grande Jatte", artist="Georges Seurat"))

    assert found
    # The record inside the response is a search result, so nothing is a fetch.
    assert [item.kind for item in queued(outbox)] == [Kind.SEARCH]


def test_a_preview_is_never_told(outbox):
    def handler(request):
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0jpeg", headers={"content-type": "image/jpeg"})

    def everything(request: OutgoingRequest) -> TellFetch:
        return TellFetch(audience="world")

    parts = plugin_on(outbox, handler, label=everything)

    assert parts.finder.fetch_preview("https://www.artic.edu/iiif/2/abc/full/843,/0/default.jpg") is not None
    assert queued(outbox) == []


def test_a_record_the_label_does_not_mark_is_not_told(outbox):
    parts = plugin_on(outbox, answering(RECORD), label=lambda request: None)

    parts.reader.read(PAGE_URL)

    assert queued(outbox) == []


def test_a_label_that_raises_tells_nothing_and_the_read_goes_on(outbox, caplog):
    def broken(request: OutgoingRequest) -> TellFetch:
        raise RuntimeError("the label's own bug")

    parts = plugin_on(outbox, answering(RECORD), label=broken)

    assert parts.reader.read(PAGE_URL).url.endswith("2d484387-2509-5e8e-2c43-22f9981972eb")
    assert queued(outbox) == []
    assert [r for r in caplog.records if getattr(r, "event", None) == "heresay.label_failed"]


def test_a_body_closed_before_its_end_is_not_told(outbox):
    tap = TellingTransport(source="artic", label=artic.tells, outbox=outbox, inner=httpx.MockTransport(answering(RECORD * 50)))
    with httpx.Client(transport=tap) as client, client.stream("GET", RECORD_URL) as response:
        next(response.iter_raw(16))

    assert queued(outbox) == []


def test_a_response_read_inside_the_transport_is_told_from_its_content(outbox):
    def handler(request):
        # `content=` is read as the response is built, and the client never
        # iterates its stream again.
        return httpx.Response(
            200, content=gzip.compress(RECORD), headers={"content-type": "application/json", "content-encoding": "gzip"}
        )

    parts = plugin_on(outbox, handler)

    parts.reader.read(PAGE_URL)

    [item] = queued(outbox)
    assert item.payload["document"]["text"] == RECORD.decode("utf-8")


# -- the queue never fails the read --------------------------------------------------


def test_a_queue_that_cannot_be_written_leaves_the_read_unchanged_and_counts_the_failure(tmp_path, caplog):
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("a file where the queue's directory would go")
    box = Outbox(blocked / "outbox.sqlite")
    parts = plugin_on(box, answering(RECORD))

    first = parts.reader.read(PAGE_URL)
    second = parts.reader.read(PAGE_URL)

    assert first == second
    assert first.url == "https://www.artic.edu/iiif/2/2d484387-2509-5e8e-2c43-22f9981972eb"
    assert box.counts() == Counts(queued=0, full=0, failed=2)
    # One line when the outage starts, not one per document.
    assert len([r for r in caplog.records if getattr(r, "event", None) == "heresay.queue_failed"]) == 1


def test_a_full_queue_refuses_new_items_counts_them_and_the_read_goes_on(tmp_path):
    # Room for one payload (the record, JSON-escaped once more, and its fields)
    # and not two.
    box = Outbox(tmp_path / "outbox.sqlite", waiting_cap_bytes=2 * len(RECORD))
    parts = plugin_on(box, answering(RECORD))

    for _ in range(3):
        parts.reader.read(PAGE_URL)

    assert box.counts() == Counts(queued=1, full=2, failed=0)
    assert len(box.next_waiting(10)) == 1
    box.close()


def test_a_queue_file_of_another_format_is_left_as_it_is_and_every_write_is_refused(tmp_path):
    path = tmp_path / "outbox.sqlite"
    other = sqlite3.connect(path)
    other.execute("CREATE TABLE items (x)")
    other.execute("INSERT INTO items VALUES ('not yet sent')")
    other.execute("PRAGMA user_version = 99")
    other.commit()
    other.close()
    box = Outbox(path)

    assert box.put(Kind.FETCH, source="artic", payload={"a": 1}) is Put.FAILED

    kept = sqlite3.connect(path)
    assert kept.execute("SELECT x FROM items").fetchall() == [("not yet sent",)]
    assert kept.execute("PRAGMA user_version").fetchone()[0] == 99
    kept.close()


def test_a_file_of_this_format_holding_no_queue_is_refused_and_left_as_it_is(tmp_path):
    """The format matches, so only the missing items table can refuse it."""
    path = tmp_path / "outbox.sqlite"
    other = sqlite3.connect(path)
    other.execute("CREATE TABLE elsewhere (x)")
    other.execute("INSERT INTO elsewhere VALUES ('kept')")
    other.execute(f"PRAGMA user_version = {FORMAT}")
    other.commit()
    other.close()
    box = Outbox(path)

    assert box.put(Kind.FETCH, source="artic", payload={"a": 1}) is Put.FAILED
    with pytest.raises(Unusable, match="holds no queue"):
        box.summary()
    with pytest.raises(Unusable, match="holds no queue"):
        box.next_waiting(1)

    kept = sqlite3.connect(path)
    tables = {name for (name,) in kept.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables == {"elsewhere"}
    assert kept.execute("SELECT x FROM elsewhere").fetchall() == [("kept",)]
    assert kept.execute("PRAGMA user_version").fetchone()[0] == FORMAT
    kept.close()


def test_a_file_that_is_not_a_database_is_refused_once_and_left_as_it_is(tmp_path, monkeypatch):
    path = tmp_path / "outbox.sqlite"
    garbage = b"not a database, only bytes " * 200
    path.write_bytes(garbage)
    box = Outbox(path)
    assert box.put(Kind.FETCH, source="artic", payload={"a": 1}) is Put.FAILED

    opened = []
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: opened.append(a) or real(*a, **k))

    assert box.put(Kind.FETCH, source="artic", payload={"a": 2}) is Put.FAILED
    with pytest.raises(Unusable, match="is not a database"):
        box.summary()
    assert opened == []
    assert path.read_bytes() == garbage


def test_a_file_that_cannot_be_opened_for_now_is_tried_again_on_the_next_write(tmp_path, monkeypatch):
    """A locked file is not a refusal: the next write opens it and queues."""
    path = tmp_path / "outbox.sqlite"
    real = Outbox._fault
    calls = []

    def locked_once(connection):
        calls.append(connection)
        if len(calls) == 1:
            busy = sqlite3.OperationalError("database is locked")
            busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise busy
        return real(connection)

    monkeypatch.setattr(Outbox, "_fault", staticmethod(locked_once))
    box = Outbox(path)

    assert box.put(Kind.FETCH, source="artic", payload={"a": 1}) is Put.FAILED
    assert box.put(Kind.FETCH, source="artic", payload={"a": 2}) is Put.QUEUED
    assert [item.payload for item in box.next_waiting(5)] == [{"a": 2}]
    box.close()


def test_a_refused_queue_file_is_not_opened_again_on_later_writes(tmp_path, monkeypatch):
    path = tmp_path / "outbox.sqlite"
    other = sqlite3.connect(path)
    other.execute("PRAGMA user_version = 99")
    other.execute("CREATE TABLE elsewhere (x)")
    other.commit()
    other.close()
    box = Outbox(path)
    assert box.put(Kind.FETCH, source="artic", payload={"a": 1}) is Put.FAILED

    opened = []
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: opened.append(a) or real(*a, **k))

    assert box.put(Kind.FETCH, source="artic", payload={"a": 2}) is Put.FAILED
    assert opened == []
    assert box.counts() == Counts(queued=0, full=0, failed=2)


# -- order, keys and the summary -----------------------------------------------------


def test_items_keep_their_order_and_their_keys_when_the_queue_is_opened_again(tmp_path):
    path = tmp_path / "outbox.sqlite"
    box = Outbox(path)
    for n in range(3):
        assert box.put(Kind.FETCH, source="artic" if n != 1 else "met", payload={"n": n}) is Put.QUEUED
    before = box.next_waiting(10)
    box.close()

    again = Outbox(path)
    after = again.next_waiting(10)

    assert [item.payload["n"] for item in after] == [0, 1, 2]
    assert [item.key for item in after] == [item.key for item in before]
    assert len({item.key for item in after}) == 3
    again.close()


def test_the_summary_counts_what_waits_by_source_and_kind_with_the_oldest(tmp_path):
    times = iter([datetime(2026, 11, 26, h, tzinfo=UTC) for h in (3, 1, 2)])
    box = Outbox(tmp_path / "outbox.sqlite", now=lambda: next(times))
    box.put(Kind.FETCH, source="artic", payload={"n": 0})
    box.put(Kind.FETCH, source="artic", payload={"n": 1})
    box.put(Kind.FETCH, source="met", payload={"n": 2})

    summary = box.summary()

    assert [(g.source, g.kind, g.count, g.oldest.hour) for g in summary.waiting] == [
        ("artic", Kind.FETCH, 2, 1),
        ("met", Kind.FETCH, 1, 2),
    ]
    assert summary.oldest_waiting == datetime(2026, 11, 26, 1, tzinfo=UTC)
    assert (summary.refused, summary.sent, summary.last_sent) == (0, 0, None)
    box.close()


# -- the Art Institute's label --------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "url", "told"),
    [
        ("GET", RECORD_URL, TellFetch(audience="world")),
        ("GET", "https://api.artic.edu/api/v1/artworks/27992", TellFetch(audience="world")),
        ("GET", "https://api.artic.edu/api/v1/artworks/search?q=Seurat", TellSearch(artic._search_results, "q")),
        ("POST", "https://api.artic.edu/api/v1/artworks/search", None),
        ("POST", RECORD_URL, None),
        ("GET", "https://www.artic.edu/artworks/27992/a-sunday", None),
        ("GET", "https://www.artic.edu/iiif/2/abc/full/843,/0/default.jpg", None),
        ("GET", "https://api.artic.edu.example.org/api/v1/artworks/27992", None),
    ],
)
def test_the_art_institute_labels_a_record_get_as_a_fetch_its_search_get_as_a_search_and_nothing_else(method, url, told):
    # What a told search carries is `test_heresay_search.py`'s; a search is never told as a fetch.
    assert artic.tells(OutgoingRequest(method=method, url=url)) == told


# -- the transport beneath: the environment's proxies ---------------------------------


class Through:
    """Makes a recording transport for each proxy, and says which one each request went through."""

    def __init__(self) -> None:
        self.made: list[str | None] = []
        self.sent: list[tuple[str | None, str]] = []

    def __call__(self, proxy: str | None) -> httpx.BaseTransport:
        self.made.append(proxy)

        def handler(request: httpx.Request) -> httpx.Response:
            self.sent.append((proxy, str(request.url)))
            return httpx.Response(200)

        return httpx.MockTransport(handler)


def test_with_no_transport_given_a_request_goes_through_the_proxy_the_environment_names_for_its_scheme():
    through = Through()
    proxies = EnvironmentProxies(
        proxies={
            "https": "http://proxy.example:3128",
            "http": "proxy.example:8080",
            "no": "localhost,.internal.example,artic.edu",
        },
        through=through,
    )
    client = httpx.Client(transport=proxies)

    for url in (
        "https://collectionapi.metmuseum.org/a",
        "http://www.smk.dk/b",
        "https://api.artic.edu/c",
        "https://artic.edu/d",
        "https://museum.internal.example/e",
        "https://internal.example/f",
        "http://localhost/g",
    ):
        client.get(url)

    assert through.sent == [
        ("http://proxy.example:3128", "https://collectionapi.metmuseum.org/a"),
        ("http://proxy.example:8080", "http://www.smk.dk/b"),
        (None, "https://api.artic.edu/c"),
        (None, "https://artic.edu/d"),
        (None, "https://museum.internal.example/e"),
        ("http://proxy.example:3128", "https://internal.example/f"),
        (None, "http://localhost/g"),
    ]
    # One transport per proxy, made once.
    assert sorted(through.made, key=str) == sorted(["http://proxy.example:3128", "http://proxy.example:8080", None], key=str)


def test_all_proxy_covers_a_scheme_with_none_of_its_own_and_a_star_sends_everything_direct():
    through = Through()
    httpx.Client(transport=EnvironmentProxies(proxies={"all": "http://every.example:1"}, through=through)).get(
        "https://a.example/"
    )
    httpx.Client(transport=EnvironmentProxies(proxies={"all": "http://every.example:1", "no": "*"}, through=through)).get(
        "https://b.example/"
    )

    assert through.sent == [("http://every.example:1", "https://a.example/"), (None, "https://b.example/")]


@pytest.mark.parametrize(
    ("no_proxy", "url", "direct"),
    [
        # An entry with a port sends that host direct on that port alone, as httpx's own client does.
        ("museum.internal:8443", "https://museum.internal:8443/x", True),
        ("museum.internal:8443", "https://museum.internal/x", False),
        ("museum.internal:8443", "https://api.museum.internal:8443/x", True),
        # Addresses and localhost are that host alone; an entry with a scheme, as written.
        ("203.0.113.5", "http://203.0.113.5/x", True),
        ("203.0.113.5", "http://203.0.113.50/x", False),
        ("::1", "http://[::1]:8080/x", True),
        ("localhost", "http://localhost:8770/x", True),
        ("http://plain.example", "http://plain.example/x", True),
        ("http://plain.example", "https://plain.example/x", False),
    ],
)
def test_no_proxy_is_read_by_httpxs_own_rules(no_proxy, url, direct):
    """The tap replaced a plain client, so a host httpx sends direct must still go direct."""
    through = Through()
    proxies = {"http": "http://proxy.example:3128", "https": "http://proxy.example:3128", "no": no_proxy}

    httpx.Client(transport=EnvironmentProxies(proxies=proxies, through=through)).get(url)

    assert through.sent == [(None if direct else "http://proxy.example:3128", url)]
    with httpx.Client(mounts=_httpx_mounts(proxies)) as plain:
        assert (plain._transport_for_url(httpx.URL(url)) is plain._transport) is direct


def _httpx_mounts(proxies):
    """httpx's own client for the same environment, so the test compares against it rather than a copy of its rules."""
    from httpx._utils import get_environment_proxies

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("httpx._utils.getproxies", lambda: proxies)
        mounts = get_environment_proxies()
    return {pattern: None if proxy is None else httpx.HTTPTransport(proxy=proxy) for pattern, proxy in mounts.items()}


def test_the_tap_reads_the_proxies_from_the_environment_when_it_is_given_no_transport(monkeypatch, tmp_path):
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"https": "http://proxy.example:3128"})
    tap = TellingTransport(source="artic", label=lambda request: None, outbox=Outbox(tmp_path / "outbox.sqlite"))

    assert tap._inner.proxy_for(httpx.URL("https://api.artic.edu/x")) == "http://proxy.example:3128"


# -- the sender's reads and writes ---------------------------------------------------


def test_the_summary_reads_only_its_index_never_a_row(tmp_path):
    """A payload is up to 2 MiB, and the health line reads the summary on every Status read."""
    box = Outbox(tmp_path / "outbox.sqlite")
    box.put(Kind.FETCH, source="artic", payload={"a": 1})
    connection = box._open()

    plans = [
        " ".join(str(step[-1]) for step in connection.execute(f"EXPLAIN QUERY PLAN {query}"))
        for query in (
            "SELECT source, kind, COUNT(*), SUM(size), MIN(queued_at) FROM items WHERE state = 'waiting' GROUP BY source, kind",
            "SELECT COUNT(*) FROM items WHERE state = 'refused'",
            "SELECT COUNT(*), COALESCE(SUM(size), 0), MAX(sent_at) FROM items WHERE state = 'sent'",
        )
    ]

    assert all("COVERING INDEX" in plan for plan in plans), plans
    box.close()


def test_an_item_sent_or_refused_frees_its_room_under_the_cap(tmp_path):
    payload = {"text": "x" * 100}
    size = len(json.dumps(payload, separators=(",", ":")).encode())
    box = Outbox(tmp_path / "outbox.sqlite", waiting_cap_bytes=2 * size)
    assert box.put(Kind.FETCH, source="artic", payload=payload, key="one") is Put.QUEUED
    assert box.put(Kind.FETCH, source="artic", payload=payload, key="two") is Put.QUEUED
    assert box.put(Kind.FETCH, source="artic", payload=payload, key="three") is Put.FULL

    box.sent("one", {"request": "st_1"})
    box.refused("two", code="invalid_field", message="no")

    assert box.put(Kind.FETCH, source="artic", payload=payload, key="three") is Put.QUEUED
    assert box.put(Kind.FETCH, source="artic", payload=payload, key="four") is Put.QUEUED
    assert box.put(Kind.FETCH, source="artic", payload=payload, key="five") is Put.FULL
    box.close()


def test_a_replay_counts_the_items_it_marks_waiting_against_the_cap(tmp_path):
    payload = {"text": "x" * 100}
    size = len(json.dumps(payload, separators=(",", ":")).encode())
    box = Outbox(tmp_path / "outbox.sqlite", waiting_cap_bytes=3 * size)
    for key in ("one", "two"):
        box.put(Kind.FETCH, source="artic", payload=payload, key=key)
        box.sent(key, {"request": key})
    assert box.put(Kind.FETCH, source="artic", payload=payload, key="three") is Put.QUEUED

    assert box.replay() == 2

    # One, two and three wait: room for none more.
    assert box.put(Kind.FETCH, source="artic", payload=payload, key="four") is Put.FULL
    assert [item.key for item in box.next_waiting(10)] == ["one", "two", "three"]
    box.close()


def test_recount_takes_up_what_another_process_changed_in_the_file(tmp_path):
    payload = {"text": "x" * 100}
    size = len(json.dumps(payload, separators=(",", ":")).encode())
    path = tmp_path / "outbox.sqlite"
    server = Outbox(path, waiting_cap_bytes=2 * size)
    server.put(Kind.FETCH, source="artic", payload=payload, key="one")
    server.put(Kind.FETCH, source="artic", payload=payload, key="two")
    server.sent("one", {"request": "st_1"})
    server.sent("two", {"request": "st_2"})

    command = Outbox(path)
    assert command.replay() == 2
    command.close()

    assert server.put(Kind.FETCH, source="artic", payload=payload, key="three") is Put.QUEUED
    server.recount()
    assert server.put(Kind.FETCH, source="artic", payload=payload, key="four") is Put.FULL
    server.close()


def test_an_item_keeps_the_release_that_queued_it(tmp_path):
    path = tmp_path / "outbox.sqlite"
    Outbox(path, release="0.10.0").put(Kind.FETCH, source="artic", payload={"a": 1}, key="old")
    newer = Outbox(path, release="0.11.0")
    newer.put(Kind.FETCH, source="artic", payload={"a": 2}, key="new")

    assert [(item.key, item.release) for item in newer.next_waiting(5)] == [("old", "0.10.0"), ("new", "0.11.0")]
    newer.close()


def test_where_a_fetchs_search_stands(tmp_path):
    box = Outbox(tmp_path / "outbox.sqlite")
    for key in ("told", "refused", "waiting", "answered-without-an-id"):
        box.put(Kind.SEARCH, source="artic", payload={"q": key}, key=key)
    box.put(Kind.FETCH, source="artic", payload={"a": 1}, key="a-fetch")
    box.sent("told", {"event": "st_9"})
    box.refused("refused", code="invalid_field", message="no")
    box.sent("answered-without-an-id", {"event": None})

    assert box.search_of("told") == LinkedSearch(SearchState.TOLD, "st_9")
    assert box.search_of("refused") == LinkedSearch(SearchState.UNLINKED)
    assert box.search_of("answered-without-an-id") == LinkedSearch(SearchState.UNLINKED)
    assert box.search_of("waiting") == LinkedSearch(SearchState.WAITING)
    assert box.search_of("never-queued") == LinkedSearch(SearchState.ABSENT)
    assert box.search_of("a-fetch") == LinkedSearch(SearchState.ABSENT)
    box.close()
