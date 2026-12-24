"""The Smithsonian's art museums as an image source, driven through the real client against recorded answers.

Every JSON file under `tests/fixtures/smithsonian/` is an answer the Open Access
API gave on 2026-12-23 (`smithsonian-api-findings.md`). The `.bin` files are
image heads as recorded, cut just past each start-of-frame:
`original_hmsg_83_96_head.bin` from the open-access bucket, the two `delivery_`
heads from the delivery service. `download_redirects.json` is the status and
`Location` the download route answered for two originals.

**Members edited by hand, each marked where it is made:** downloads that were not
recorded answer with the measured redirect pattern; the SAAM original's head,
which was not read, is the delivery service's head of the same image; and the
1,024-pixel original is a recorded head with its frame's size rewritten.
"""

import json
import logging
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
from fakes import FakeRegistry

from arrt.config import DEFAULT_QUALITY_MINIMUM_PX
from arrt.library.discovery.images import ImageQuery, ImageQueryUnanswerable, ImageSearchFailure
from arrt.library.discovery.phase_two import CONFIDENT, PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.registry import ItemId, WorkPage
from arrt.library.services.quality import QualityProfile
from arrt.library.sources import (
    Declined,
    LocatorKind,
    OutgoingRequest,
    SourceContext,
    SourceParts,
    TellFetch,
    TellSearch,
    jpeg_size,
    smithsonian,
)
from arrt.library.sources.smithsonian import (
    KEY_VARIABLE,
    PLUGIN,
    SmithsonianFinder,
    SmithsonianReader,
    claims,
    page_url,
    search_query,
    tells,
)
from arrt.persistence.discovery_records import UnresolvedReason
from arrt.persistence.records import AcquisitionMethod, RecordFacts, RightsStatus

FIXTURES = Path(__file__).parent.parent / "fixtures" / "smithsonian"
PROFILE = QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX)

#: A key no request's address may carry.
KEY = "test-key-5b1e9c"

API = "https://api.si.edu/openaccess/api/v1.0"
BUCKET = "https://smithsonian-open-access.s3-us-west-2.amazonaws.com"
SIERRA, WRESTLERS, HARRY = "saam_1977.107.1", "hmsg_83.96", "hmsg_83.64"
SIERRA_ORIGINAL = "https://ids.si.edu/ids/download?id=SAAM-1977.107.1_2.jpg"
SIERRA_DELIVERY = "https://ids.si.edu/ids/deliveryService?id=SAAM-1977.107.1_2"
WRESTLERS_ORIGINAL = "https://ids.si.edu/ids/download?id=HMSG-83.96-000001.jpg"
SIERRA_ITEM, OTHER_ITEM = ItemId("Q1000001"), ItemId("Q1000002")


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def head(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def resized(recorded: bytes, width: int, height: int) -> bytes:
    """`recorded` with its start-of-frame's size rewritten: a falsifying member made by hand."""
    position = 2
    while True:
        marker, length = recorded[position + 1], int.from_bytes(recorded[position + 2 : position + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            frame = position + 5
            edited = recorded[:frame] + height.to_bytes(2, "big") + width.to_bytes(2, "big") + recorded[frame + 4 :]
            assert jpeg_size(edited) == (width, height)
            return edited
        position += 2 + length


#: (the search's `q`) → its recorded answer. Any other search answers as one finding nothing.
SEARCHES = {
    search_query(
        title="Among the Sierra Nevada, California", artist="Albert Bierstadt"
    ): "search_saam_among_the_sierra_nevada.json",
    search_query(title="Among the Sierra Nevada, California", artist="Thomas Moran"): "search_saam_among_the_sierra_nevada.json",
    search_query(title="Wrestlers", artist="Thomas Eakins"): "search_hmsg_fsg_eakins.json",
    search_query(title="Bierstadt", artist="Albert Bierstadt"): "search_any_unit_bierstadt.json",
    search_query(title="Waiting for a Bite", artist="Winslow Homer"): "search_chndm_winslow_homer.json",
}

#: Record id → the recorded content answer.
RECORDS = {WRESTLERS: "content_hmsg_83_96_wrestlers.json"}

REDIRECTS = {url: answer for url, answer in fixture("download_redirects.json").items() if not url.startswith("_")}

#: An original in the bucket → its head. The SAAM original's head was not read:
#: this is the delivery service's head of the same image, standing in for it.
#: The 1,024-pixel original's is a recorded head with its size rewritten.
ORIGINALS = {
    f"{BUCKET}/media/hmsg/HMSG-83.96-000001.jpg": head("original_hmsg_83_96_head.bin"),
    f"{BUCKET}/media/saam/SAAM-1977.107.1_2.jpg": head("delivery_saam_1977_107_1_head.bin"),
    f"{BUCKET}/media/hmsg/HMSG-HMSG-83.64.jpg": resized(head("original_hmsg_83_96_head.bin"), 1024, 554),
}


def sierra_record() -> dict:
    """*Among the Sierra Nevada* as the content route answers: the search row, under the record's envelope."""
    (row,) = fixture("search_saam_among_the_sierra_nevada.json")["response"]["rows"]
    return {"status": 200, "responseCode": 1, "response": row}


def the_api(url: httpx.URL, *, records=None, searches=None) -> httpx.Response:
    """Searches by `q`, any other answering as one finding nothing; records by id, any other as not held."""
    if url.path == "/openaccess/api/v1.0/search":
        q = url.params["q"]
        if searches and q in searches:
            return searches[q]
        return httpx.Response(200, json=fixture(SEARCHES.get(q, "search_saam_nothing.json")))
    record_id = url.path.rsplit("edanmdm:", 1)[1] if "edanmdm:" in url.path else None
    if records and record_id in records:
        return records[record_id]
    if record_id == SIERRA:
        return httpx.Response(200, json=sierra_record())
    if record_id in RECORDS:
        return httpx.Response(200, json=fixture(RECORDS[record_id]))
    return httpx.Response(404, json=fixture("content_not_found.json"))


def the_download(url: httpx.URL, *, downloads=None) -> httpx.Response:
    """The download route's redirect to the bucket, as recorded where it was."""
    if downloads and str(url) in downloads:
        return downloads[str(url)]
    if str(url) in REDIRECTS:
        answer = REDIRECTS[str(url)]
        return httpx.Response(answer["status"], headers={"Location": answer["location"]})
    # Not recorded: the measured pattern, applied by hand.
    ids_id = url.params["id"].removesuffix(".jpg")
    unit = ids_id.split("-", 1)[0].lower()
    return httpx.Response(307, headers={"Location": f"{BUCKET}/media/{unit}/{ids_id}.jpg"})


def recorded(request: httpx.Request, *, records=None, downloads=None, originals=None, searches=None) -> httpx.Response:
    """The Smithsonian as it answered: searches by `q`, records by id, downloads by redirect, images by their head."""
    url = request.url
    if url.host == "api.si.edu":
        return the_api(url, records=records, searches=searches)
    if url.host == "ids.si.edu" and url.path == "/ids/download":
        return the_download(url, downloads=downloads)
    if url.host == "ids.si.edu" and url.path == "/ids/deliveryService":
        return httpx.Response(206, content=head("delivery_saam_1977_107_1_head.bin"))
    if str(url).startswith(BUCKET):
        if originals and str(url) in originals:
            return originals[str(url)]
        return httpx.Response(206, content=ORIGINALS.get(str(url), head("delivery_saam_1977_107_1_head.bin")))
    return httpx.Response(599, text="a host this plugin must never ask")


def a_transport(asked: list | None = None, **kwargs) -> httpx.MockTransport:
    """The recorded Smithsonian, under the plugin's own client policy: a test passes a transport, never a client."""

    def handler(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request)
        return recorded(request, **kwargs)

    return httpx.MockTransport(handler)


def a_finder(registry=None, asked=None, **kwargs) -> SmithsonianFinder:
    return SmithsonianFinder(key=KEY, user_agent="arrt-tests/0", registry=registry, transport=a_transport(asked, **kwargs))


def a_reader(asked=None, **kwargs) -> SmithsonianReader:
    return SmithsonianReader(key=KEY, user_agent="arrt-tests/0", transport=a_transport(asked, **kwargs))


def search(title: str, artist: str | None, asked=None, **kwargs):
    return a_finder(asked=asked, **kwargs).find_images(ImageQuery(title=title, artist=artist))


def pages(*urls: str, qid: ItemId = SIERRA_ITEM) -> FakeRegistry:
    return FakeRegistry(pages={qid: [WorkPage(u) for u in urls]})


# -- claims ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        page_url(SIERRA),
        "https://www.si.edu/object/among-sierra-nevada-california:saam_1977.107.1",
        "https://www.si.edu/object/npg_NPG.76.106",
        "https://www.si.edu/object/chndm_1912-12-204-b",
        # As Wikidata's formatter spells it: the bare host.
        "https://si.edu/object/saam_1999.27.81",
    ],
)
def test_the_plugin_claims_an_art_units_object_page(url):
    assert claims(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://www.si.edu/object/saam_1977.107.1",
        "https://www.si.edu:8443/object/saam_1977.107.1",
        "https://user:pw@www.si.edu/object/saam_1977.107.1",
        "https://www.si.edu/object/saam_1977.107.1?x=1",
        "https://www.si.edu/object/saam_1977.107.1#top",
        "https://www.si.edu/object/saam_1977.107.1/more",
        "https://www.si.edu.example.com/object/saam_1977.107.1",
        "https://collections.si.edu/object/saam_1977.107.1",
        "https://www.si.edu/object/nmah_825961",
        "https://www.si.edu/object/nmnhbotany_13088560",
        "https://npg.si.edu/object/npg_NPG.76.106",
        f"{API}/content/edanmdm:saam_1977.107.1",
        SIERRA_ORIGINAL,
        "not a url at all",
    ],
    ids=[
        "http",
        "port",
        "credentials",
        "query",
        "fragment",
        "longer-path",
        "look-alike-host",
        "bare-domain",
        "history-unit",
        "botany-unit",
        "units-own-host",
        "api-record",
        "image",
        "not-a-url",
    ],
)
def test_the_plugin_claims_nothing_else(url):
    assert not claims(url)


# -- the key -----------------------------------------------------------------------------


def test_without_a_key_the_plugin_declines_naming_its_variable():
    for environ in ({}, {KEY_VARIABLE: ""}, {KEY_VARIABLE: "   "}):
        answer = PLUGIN.create(SourceContext(environ=environ, user_agent="t", preview_max_bytes=1))
        assert isinstance(answer, Declined), environ
        assert "SMITHSONIAN_API_KEY is unset" in answer.reason


def test_a_key_that_cannot_travel_in_a_header_is_declined_too():
    answer = PLUGIN.create(SourceContext(environ={KEY_VARIABLE: "two words"}, user_agent="t", preview_max_bytes=1))

    assert isinstance(answer, Declined)
    assert "SMITHSONIAN_API_KEY" in answer.reason


def test_the_key_goes_to_the_api_in_its_header_and_to_no_address_and_no_image_host():
    asked: list[httpx.Request] = []

    search("Among the Sierra Nevada, California", "Albert Bierstadt", asked)

    assert {r.url.host for r in asked} == {"api.si.edu", "ids.si.edu", "smithsonian-open-access.s3-us-west-2.amazonaws.com"}
    for request in asked:
        assert KEY not in str(request.url), request.url
        sent = request.headers.get("X-Api-Key")
        assert sent == (KEY if request.url.host == "api.si.edu" else None), request.url


@pytest.mark.parametrize(
    "url",
    [
        f"{API}/search?q=Nighthawks&api_key={KEY}",
        f"{API}/search?api_key={KEY}&q=Nighthawks",
        f"{API}/content/edanmdm:saam_1977.107.1?api_key={KEY}",
        f"{API}/search?q=Nighthawks&API_KEY={KEY}",
    ],
)
def test_an_address_carrying_a_key_is_never_told(url):
    assert tells(OutgoingRequest(method="GET", url=url)) is None


def test_the_label_tells_a_record_and_the_search_and_nothing_else():
    record = tells(OutgoingRequest(method="GET", url=f"{API}/content/edanmdm:saam_1977.107.1"))
    searched = tells(OutgoingRequest(method="GET", url=f"{API}/search?q=x&rows=10"))

    assert record == TellFetch(audience="world")
    assert isinstance(searched, TellSearch)
    assert searched.query_param == "q"
    for method, url in [
        ("POST", f"{API}/search?q=x"),
        ("GET", f"{API}/content/saam_1977.107.1"),
        ("GET", f"{API}/content/edanmdm:nmah_825961"),
        ("GET", SIERRA_ORIGINAL),
        ("GET", SIERRA_DELIVERY),
        ("GET", f"{BUCKET}/media/saam/SAAM-1977.107.1_2.jpg"),
        ("GET", "https://api.si.edu.example.com/openaccess/api/v1.0/search?q=x"),
    ]:
        assert tells(OutgoingRequest(method=method, url=url)) is None, url


def test_a_told_search_names_each_row_by_its_page_and_title():
    answer = fixture("search_any_unit_bierstadt.json")

    hits = searched_hits(answer)

    assert hits[2] is not None
    assert (hits[2].url, hits[2].title) == (page_url("npg_NPG.76.106"), "Albert Bierstadt")
    assert hits[7] is not None
    assert hits[7].url == page_url(SIERRA)
    # Another unit's row is a place the search filled with something this plugin does not read.
    assert hits[0] is None


def searched_hits(answer):
    label = tells(OutgoingRequest(method="GET", url=f"{API}/search?q=x"))
    assert isinstance(label, TellSearch)
    return label.results(answer)


# -- finding by search -------------------------------------------------------------------


def test_a_search_finds_the_original_sized_from_its_head_in_the_bucket():
    asked: list[httpx.Request] = []

    (image,) = search("Among the Sierra Nevada, California", "Albert Bierstadt", asked)

    assert image.url == page_url(SIERRA)
    assert (image.provider, image.title, image.artist) == (
        "smithsonian",
        "Among the Sierra Nevada, California",
        "Albert Bierstadt",
    )
    assert (image.estimated_width, image.estimated_height) == (2999, 1799)
    assert image.preview_url == SIERRA_DELIVERY
    assert image.rights_status is RightsStatus.PUBLIC_DOMAIN
    assert image.acquisition_method is AcquisitionMethod.DIRECT_HTTP
    images = [str(r.url) for r in asked if r.url.host != "api.si.edu"]
    assert images == [SIERRA_ORIGINAL, f"{BUCKET}/media/saam/SAAM-1977.107.1_2.jpg"]
    assert asked[-1].headers["Range"] == "bytes=0-262143"


def test_the_search_names_the_title_the_makers_last_word_the_art_units_and_an_image():
    asked: list[httpx.Request] = []

    search('The "Wrestlers"', "Thomas Eakins", asked)

    (sent,) = [r for r in asked if r.url.path.endswith("/search")]
    assert parse_qs(sent.url.query.decode())["q"] == [
        '"The Wrestlers" AND "Eakins" AND unit_code:(SAAM OR NPG OR HMSG OR FSG OR CHNDM) AND online_media_type:Images'
    ]
    assert sent.url.params["rows"] == "10"


def test_the_original_is_the_records_and_not_the_size_it_states():
    """*Wrestlers* states 8000 x 4842; its original measured 8232 x 4982."""
    (wrestlers,) = [i for i in search("Wrestlers", "Thomas Eakins") if i.url == page_url(WRESTLERS)]

    assert (wrestlers.estimated_width, wrestlers.estimated_height) == (8232, 4982)


def test_a_small_original_is_reported_at_its_own_size_for_phase_two_to_judge():
    (harry,) = [i for i in search("Wrestlers", "Thomas Eakins") if i.url == page_url(HARRY)]

    assert (harry.estimated_width, harry.estimated_height) == (1024, 554)


def test_another_units_rows_are_left_out_and_a_sitter_is_not_the_artist():
    found = search("Bierstadt", "Albert Bierstadt")

    assert [image.url for image in found] == [page_url("npg_NPG.76.106"), page_url(SIERRA), page_url("npg_NPG.77.165")]
    assert found[0].artist == "Napoleon Sarony"
    assert found[2].artist == "Harroun & Bierstadt and Gilbert K. Harroun and Edward Bierstadt"


def test_another_units_row_is_left_out_even_with_an_image():
    """NMAH's proof of *The Rocky Mountains*, edited by hand to carry SAAM's image: its unit, not its media, leaves it out."""
    answer = fixture("search_any_unit_bierstadt.json")
    history = answer["response"]["rows"][0]
    assert history["unitCode"] == "NMAH"
    history["content"]["descriptiveNonRepeating"]["online_media"] = sierra_record()["response"]["content"][
        "descriptiveNonRepeating"
    ]["online_media"]
    answer["response"]["rows"] = [history]
    q = search_query(title="The Rocky Mountains", artist="Albert Bierstadt")

    assert search("The Rocky Mountains", "Albert Bierstadt", searches={q: httpx.Response(200, json=answer)}) == []


def test_a_formerly_attributed_maker_is_not_credited():
    (reynolds,) = [i for i in search("Wrestlers", "Thomas Eakins") if i.title == "John Reynolds"]

    assert reynolds.artist == "Susan MacDowell Eakins"


def test_cooper_hewitt_offers_its_prints_and_drawings_and_not_its_other_kinds():
    found = search("Waiting for a Bite", "Winslow Homer")

    titles = [image.title for image in found]
    assert "The Yankees Are Coming" in titles
    assert "Waiting for a Bite, from Harper's Weekly, August 22, 1874, p. 693" in titles
    assert "Chestnutting" not in titles, "a row of Cooper Hewitt's that is neither a print, a drawing nor a poster"


def test_a_print_after_a_painter_credits_its_engraver_after_him():
    found = {image.title: image.artist for image in search("Waiting for a Bite", "Winslow Homer")}

    assert found["Waiting for a Bite, from Harper's Weekly, August 22, 1874, p. 693"] == "Edward Lagarde after Winslow Homer"
    assert found["Gloucester Harbor, from Harper's Weekly, September 27, 1873, p. 844"] == "after Winslow Homer"
    assert found["The Yankees Are Coming"] == "Winslow Homer"


def test_a_search_that_matches_nothing_finds_nothing():
    assert search("Cape Cod Morning", "Edward Hopper") == []


def test_no_maker_or_no_title_is_a_work_this_plugin_cannot_search_for():
    with pytest.raises(ImageQueryUnanswerable, match="maker"):
        search("Among the Sierra Nevada, California", None)
    with pytest.raises(ImageQueryUnanswerable, match="maker"):
        search("Among the Sierra Nevada, California", ' " ')
    with pytest.raises(ImageQueryUnanswerable, match="title"):
        search('""', "Albert Bierstadt")


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, text="<html>Please verify you are a human</html>"),
        httpx.Response(200, json={"status": 200, "response": {"message": "content found"}}),
        httpx.Response(200, json=["not", "the", "api"]),
        httpx.Response(403, json={"error": {"code": "API_KEY_INVALID"}}),
        httpx.Response(302, headers={"Location": "http://10.0.0.1/"}),
        httpx.Response(503),
    ],
    ids=["challenge-page", "no-rows", "a-list", "key-refused", "redirect", "unavailable"],
)
def test_a_search_answer_that_is_not_the_apis_could_not_be_asked(answer):
    q = search_query(title="Among the Sierra Nevada, California", artist="Albert Bierstadt")

    with pytest.raises(ImageSearchFailure):
        search("Among the Sierra Nevada, California", "Albert Bierstadt", searches={q: answer})


# -- the images --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "location",
    ["http://10.0.0.1/media/saam/x.jpg", "https://example.com/media/saam/x.jpg", "/media/saam/x.jpg", None],
    ids=["private-address", "another-host", "relative", "no-location"],
)
def test_a_download_redirecting_anywhere_but_the_bucket_is_not_followed(location):
    asked: list[httpx.Request] = []
    headers = {"Location": location} if location else {}
    downloads = {SIERRA_ORIGINAL: httpx.Response(307, headers=headers)}

    with pytest.raises(ImageSearchFailure, match="open-access bucket"):
        search("Among the Sierra Nevada, California", "Albert Bierstadt", asked, downloads=downloads)
    assert [r.url.host for r in asked if r.url.host not in ("api.si.edu", "ids.si.edu")] == []


def test_a_download_answering_in_place_is_not_the_redirect_measured_and_could_not_be_asked():
    downloads = {SIERRA_ORIGINAL: httpx.Response(200, content=head("delivery_saam_1977_107_1_head.bin"))}

    with pytest.raises(ImageSearchFailure, match="HTTP 200"):
        search("Among the Sierra Nevada, California", "Albert Bierstadt", downloads=downloads)


@pytest.mark.parametrize("status", [404, 410])
def test_an_original_the_host_says_is_gone_skips_that_record_and_keeps_the_rest(status, caplog):
    downloads = {WRESTLERS_ORIGINAL: httpx.Response(status)}

    with caplog.at_level(logging.WARNING, logger="arrt.library.sources.smithsonian"):
        found = search("Wrestlers", "Thomas Eakins", downloads=downloads)

    assert page_url(WRESTLERS) not in [image.url for image in found]
    assert len(found) == 4
    assert [getattr(r, "event", None) for r in caplog.records] == ["smithsonian.image_gone"]


def test_a_bucket_that_refuses_the_head_could_not_be_asked():
    originals = {f"{BUCKET}/media/saam/SAAM-1977.107.1_2.jpg": httpx.Response(403)}

    with pytest.raises(ImageSearchFailure, match="HTTP 403"):
        search("Among the Sierra Nevada, California", "Albert Bierstadt", originals=originals)


def test_a_record_with_no_original_is_read_from_its_delivery_copy():
    record = sierra_record()
    (medium,) = record["response"]["content"]["descriptiveNonRepeating"]["online_media"]["media"]
    medium["resources"] = [r for r in medium["resources"] if r["label"] != "High-resolution JPEG"]
    asked: list[httpx.Request] = []

    (image,) = a_finder(pages(page_url(SIERRA)), asked, records={SIERRA: httpx.Response(200, json=record)}).find_images(
        ImageQuery(title="x", qid=SIERRA_ITEM)
    )

    assert (image.estimated_width, image.estimated_height) == (2999, 1799)
    assert [str(r.url) for r in asked if r.url.host != "api.si.edu"] == [SIERRA_DELIVERY]


def test_an_image_named_off_the_image_host_is_not_read_or_offered():
    record = sierra_record()
    (medium,) = record["response"]["content"]["descriptiveNonRepeating"]["online_media"]["media"]
    medium["content"] = "https://example.com/deliveryService?id=x"
    for resource in medium["resources"]:
        resource["url"] = resource["url"].replace("ids.si.edu", "ids.si.edu.example.com")
    asked: list[httpx.Request] = []

    found = a_finder(pages(page_url(SIERRA)), asked, records={SIERRA: httpx.Response(200, json=record)}).find_images(
        ImageQuery(title="x", qid=SIERRA_ITEM)
    )

    assert found == []
    assert [r.url.host for r in asked] == ["api.si.edu"]


def test_a_preview_is_read_from_the_delivery_service_only_and_under_the_ceiling():
    body = lambda request: httpx.Response(200, content=b"x" * 100)  # noqa: E731 -- a one-line answer
    finder = SmithsonianFinder(key=KEY, user_agent="t", transport=httpx.MockTransport(body), preview_max_bytes=50)
    roomy = SmithsonianFinder(key=KEY, user_agent="t", transport=httpx.MockTransport(body))

    assert finder.fetch_preview(SIERRA_DELIVERY) is None
    assert roomy.fetch_preview(SIERRA_DELIVERY) == b"x" * 100
    for elsewhere in (SIERRA_ORIGINAL, "https://example.com/deliveryService?id=x", f"{BUCKET}/media/saam/x.jpg"):
        assert roomy.fetch_preview(elsewhere) is None, elsewhere


# -- finding by Wikidata item ------------------------------------------------------------


def test_a_work_whose_item_names_its_page_is_read_from_that_record_and_reported_under_it():
    asked: list[httpx.Request] = []
    spelled = "https://www.si.edu/object/among-sierra-nevada-california:saam_1977.107.1"
    registry = pages("https://www.moma.org/collection/works/1", spelled)

    (image,) = a_finder(registry, asked).find_images(ImageQuery(title="x", qid=SIERRA_ITEM))

    assert image.url == spelled
    assert image.title == "Among the Sierra Nevada, California"
    assert [r.url.path for r in asked if r.url.host == "api.si.edu"] == ["/openaccess/api/v1.0/content/edanmdm:saam_1977.107.1"]


def test_an_item_naming_a_record_the_smithsonian_does_not_hold_falls_back_to_search():
    asked: list[httpx.Request] = []
    registry = pages(page_url("saam_0000.0.0"))

    found = a_finder(registry, asked).find_images(
        ImageQuery(title="Among the Sierra Nevada, California", artist="Albert Bierstadt", qid=SIERRA_ITEM)
    )

    assert [image.url for image in found] == [page_url(SIERRA)]
    assert [r for r in asked if r.url.path.endswith("/search")]


def test_a_registry_that_cannot_be_asked_is_a_search_that_could_not_be_asked():
    with pytest.raises(ImageSearchFailure, match="Wikidata could not be asked"):
        a_finder(FakeRegistry(failing=True)).find_images(ImageQuery(title="x", qid=SIERRA_ITEM))


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(404, text="<html>Not Found</html>"),
        httpx.Response(200, json=fixture("content_hmsg_83_96_wrestlers.json")),
        httpx.Response(200, text="<html>challenge</html>"),
        httpx.Response(503),
    ],
    ids=["unrecognised-404", "another-records-answer", "not-json", "unavailable"],
)
def test_a_record_answer_that_is_not_the_record_asked_for_could_not_be_asked(answer):
    with pytest.raises(ImageSearchFailure):
        a_finder(pages(page_url(SIERRA)), records={SIERRA: answer}).find_images(ImageQuery(title="x", qid=SIERRA_ITEM))


def test_the_page_as_the_item_spells_it_identifies_the_work_through_the_identity_check():
    """Driven through phase 2, the caller that reads the link."""
    registry = pages(page_url(SIERRA))
    engine = PhaseTwoEngine(ImageSourcePool([a_finder(registry)]), profile=PROFILE, registry=registry)

    resolution = engine.resolve(ImageQuery(title="Among the Sierra Nevada", artist="Albert Bierstadt", qid=SIERRA_ITEM))

    (entry,) = resolution.instances
    assert entry.found.url == page_url(SIERRA)
    assert entry.confidence == CONFIDENT


def test_another_artists_record_is_refused_by_the_identity_check():
    """A search for a Moran answered with Bierstadt's painting of the same title: the title agrees, the artist does not."""
    engine = PhaseTwoEngine(ImageSourcePool([a_finder()]), profile=PROFILE, registry=FakeRegistry())

    resolution = engine.resolve(ImageQuery(title="Among the Sierra Nevada, California", artist="Thomas Moran"))

    assert list(resolution.instances) == []
    assert UnresolvedReason.IDENTITY_REFUSED in resolution.refusals


@pytest.mark.parametrize(("artist", "kept"), [("Winslow Homer", False), ("Edward Lagarde", True)])
def test_a_print_after_the_asked_painter_is_refused_as_not_his_and_kept_as_its_engravers(artist, kept):
    """The print's row alone, cut by hand from the recorded search, so its title agrees and only the credit decides."""
    title = "Waiting for a Bite, from Harper's Weekly, August 22, 1874, p. 693"
    answer = fixture("search_chndm_winslow_homer.json")
    answer["response"]["rows"] = [row for row in answer["response"]["rows"] if row["title"] == title]
    finder = a_finder(searches={search_query(title=title, artist=artist): httpx.Response(200, json=answer)})
    engine = PhaseTwoEngine(ImageSourcePool([finder]), profile=PROFILE, registry=FakeRegistry())

    resolution = engine.resolve(ImageQuery(title=title, artist=artist))

    assert [entry.found.title for entry in resolution.instances] == ([title] if kept else [])
    assert (UnresolvedReason.IDENTITY_REFUSED in resolution.refusals) is not kept


# -- reading -----------------------------------------------------------------------------


def test_the_reader_reads_a_page_through_the_api_to_its_original():
    asked: list[httpx.Request] = []

    locator = a_reader(asked).read("https://www.si.edu/object/among-sierra-nevada-california:saam_1977.107.1")

    assert locator.kind is LocatorKind.DIRECT
    assert locator.url == SIERRA_ORIGINAL
    assert [str(r.url) for r in asked] == [f"{API}/content/edanmdm:saam_1977.107.1"]


def test_the_reader_says_none_for_a_record_the_smithsonian_does_not_hold_and_one_with_no_image():
    imageless = sierra_record()
    del imageless["response"]["content"]["descriptiveNonRepeating"]["online_media"]

    assert a_reader().read(page_url("saam_0000.0.0")).kind is LocatorKind.NONE
    assert a_reader(records={SIERRA: httpx.Response(200, json=imageless)}).read(page_url(SIERRA)).kind is LocatorKind.NONE


def test_the_reader_refuses_a_page_it_does_not_claim():
    with pytest.raises(ImageSearchFailure, match="not a Smithsonian"):
        a_reader().read("https://www.si.edu/object/nmah_825961")


# -- the factory -------------------------------------------------------------------------


def test_the_factory_wires_the_key_the_agent_the_registry_and_the_preview_ceiling():
    """Through the plugin's own factory, with values no default carries."""
    asked: list[httpx.Request] = []
    registry = pages(page_url(SIERRA))
    context = SourceContext(
        environ={KEY_VARIABLE: " deployment-key "},
        user_agent="deployment/7",
        preview_max_bytes=50,
        registry=registry,
        transport=a_transport(asked),
    )

    parts = PLUGIN.create(context)
    assert isinstance(parts, SourceParts)
    (image,) = parts.finder.find_images(ImageQuery(title="x", qid=SIERRA_ITEM))
    parts.reader.read(page_url(SIERRA))

    assert image.url == page_url(SIERRA)
    assert registry.pages_asked == [SIERRA_ITEM]
    assert {r.headers["User-Agent"] for r in asked} == {"deployment/7"}
    assert {r.headers.get("X-Api-Key") for r in asked if r.url.host == "api.si.edu"} == {"deployment-key"}
    assert parts.finder.provider == "smithsonian"
    assert parts.finder.fetch_preview(SIERRA_DELIVERY) is None, "the deployment's ceiling of 50 bytes"
    assert PLUGIN.claims is claims
    assert smithsonian.MUSEUM == "Smithsonian art museums"


# -- what the record says of the work --------------------------------------------------------


def test_the_image_carries_what_its_record_says_of_the_work():
    """Eakins's line places his birth in Philadelphia between his nationality and his years, so neither is read."""
    registry = pages(page_url(WRESTLERS), qid=ItemId("Q1"))

    (image,) = a_finder(registry).find_images(ImageQuery(title="Wrestlers", qid=ItemId("Q1")))

    assert image.facts == RecordFacts(date="c. 1899", medium="Platinum print on paper", dimensions="3 5/8 × 6 in. (9 × 15.2 cm)")


def test_a_makers_line_of_nationality_and_years_is_read():
    record = fixture(RECORDS[WRESTLERS])
    record["response"]["content"]["freetext"]["name"] = [{"label": "Artist", "content": "Winslow Homer, American, 1836–1910"}]
    registry = pages(page_url(WRESTLERS), qid=ItemId("Q1"))
    finder = a_finder(registry, records={WRESTLERS: httpx.Response(200, json=record)})

    (image,) = finder.find_images(ImageQuery(title="Wrestlers", qid=ItemId("Q1")))

    assert (image.facts.nationality, image.facts.born, image.facts.died) == ("American", 1836, 1910)
