"""The Cleveland Museum of Art as an image source, driven through the real client against recorded answers.

Every file under `tests/fixtures/cleveland/` is an answer Cleveland's API gave on
2026-12-22 (`cleveland-api-findings.md`). Records are trimmed to the keys the
plugin reads and a few beside them (`id`, `accession_number`, `url`, `title`,
`type`, `share_license_status`, `copyright`, `creators` without their biography,
`images`, `external_resources`, `tombstone`); a whole record runs to 30 KB of
provenance and citations. A record changed by hand for a falsifying case is
changed in the test that uses it, by `changed`.
"""

import json
import logging
from pathlib import Path

import httpx
import pytest
from fakes import FakeRegistry

from arrt.config import DEFAULT_QUALITY_MINIMUM_PX
from arrt.library.discovery.images import ImageQuery, ImageQueryUnanswerable, ImageSearchFailure
from arrt.library.discovery.phase_two import CONFIDENT, PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.registry import ItemId, WorkPage
from arrt.library.services.quality import QualityProfile
from arrt.library.sources import LocatorKind, OutgoingRequest, SourceContext, SourceParts, TellFetch, TellSearch, cleveland
from arrt.library.sources.cleveland import PLUGIN, ClevelandFinder, ClevelandReader, claims, record_url, tells
from arrt.persistence.discovery_records import UnresolvedReason
from arrt.persistence.records import AcquisitionMethod, RecordFacts, RightsStatus, SourceClass, TextCredit

FIXTURES = Path(__file__).parent.parent / "fixtures" / "cleveland"

API = "https://openaccess-api.clevelandart.org/api/artworks/"
CDN = "https://openaccess-cdn.clevelandart.org/"

STAG, LA_VIE, HOLY_FAMILY = "1922.1133", "1945.24", "1922.81"
STAG_PRINT = f"{CDN}1922.1133/1922.1133_print.jpg"
STAG_WEB = f"{CDN}1922.1133/1922.1133_web.jpg"

#: Accession → the recorded answer for its record.
RECORDS = {
    STAG: "record_1922.1133_bellows_stag_at_sharkeys.json",
    LA_VIE: "record_1945.24_picasso_la_vie_in_copyright.json",
    HOLY_FAMILY: "record_1922.81_durer_holy_family.json",
}

#: (title, artists) → the recorded search answer. Any other search finds nothing.
SEARCHES = {
    ("Stag at Sharkey's", "George Bellows"): "search_bellows_stag_at_sharkeys.json",
}

STAG_ITEM = ItemId("Q3425144")
OTHER_ITEM = ItemId("Q90000001")
WEB_PAGE = "https://www.clevelandart.org/art/1922.1133"

#: The longest accession the plugin reads: 40 characters.
LONGEST = "1922." + "1" * 35

PROFILE = QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX)


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def changed(name: str, change) -> httpx.Response:
    """A recorded answer, changed in place by `change`: a falsifying member, edited by hand."""
    answer = fixture(name)
    change(answer)
    return httpx.Response(200, json=answer)


def recorded(request: httpx.Request, *, records=None, searches=None, image=None) -> httpx.Response:
    """Cleveland as it answered: records by accession, searches by title and maker, images on its CDN."""
    url = request.url
    if url.host == "openaccess-cdn.clevelandart.org":
        return image(request) if image else httpx.Response(200, content=b"\xff\xd8preview")
    assert url.host == "openaccess-api.clevelandart.org", f"asked a host the plugin must not: {url}"
    assert request.headers["Accept"] == "application/json"
    if url.path == "/api/artworks/":
        asked = (url.params["title"], url.params["artists"])
        if searches and asked in searches:
            return searches[asked]
        return httpx.Response(200, json=fixture(SEARCHES.get(asked, "search_nothing.json")))
    accession = url.path.removeprefix("/api/artworks/")
    if records and accession in records:
        return records[accession]
    if accession in RECORDS:
        return httpx.Response(200, json=fixture(RECORDS[accession]))
    return httpx.Response(404, json=fixture("record_not_found.json"))


def a_transport(asked: list | None = None, **kwargs) -> httpx.MockTransport:
    """The recorded Cleveland, under the plugin's own client policy: a test passes a transport, never a client."""

    def handler(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request)
        return recorded(request, **kwargs)

    return httpx.MockTransport(handler)


def a_finder(registry=None, asked=None, **kwargs) -> ClevelandFinder:
    return ClevelandFinder(user_agent="arrt-tests/0", registry=registry, transport=a_transport(asked, **kwargs))


def a_reader(asked=None, **kwargs) -> ClevelandReader:
    return ClevelandReader(user_agent="arrt-tests/0", transport=a_transport(asked, **kwargs))


def pages(*urls: str, qid: ItemId = STAG_ITEM) -> FakeRegistry:
    return FakeRegistry(pages={qid: [WorkPage(u) for u in urls]})


def search(title: str, artist: str | None, **kwargs):
    return a_finder(**kwargs).find_images(ImageQuery(title=title, artist=artist))


def engine_over(finder: ClevelandFinder, registry=None) -> PhaseTwoEngine:
    return PhaseTwoEngine(ImageSourcePool([finder]), profile=PROFILE, registry=registry)


def stag_with(change) -> httpx.Response:
    """The Stag record, its `data` changed by hand by `change`: a constructed answer, not a recorded one."""
    return changed(RECORDS[STAG], lambda record: change(record["data"]))


def found_through_the_item(change) -> list:
    """What the item naming the Stag's page finds, the record changed by hand by `change`."""
    finder = a_finder(pages(WEB_PAGE), records={STAG: stag_with(change)})
    return list(finder.find_images(ImageQuery(title="x", qid=STAG_ITEM)))


# -- claims ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        f"{API}1922.1133",
        "https://www.clevelandart.org/art/1922.1133",
        "https://clevelandart.org/art/1922.1133",
        "http://www.clevelandart.org/art/1922.1133",
        "https://clevelandart.org/art/1922.1133/",
        f"{API}1916.1975.a-b",
        f"{API}{LONGEST}",
        f"https://clevelandart.org/art/{LONGEST}",
    ],
)
def test_the_plugin_claims_a_record_and_a_web_page_of_an_accession(url):
    assert claims(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://openaccess-api.clevelandart.org/api/artworks/1922.1133",
        "https://openaccess-api.clevelandart.org:8443/api/artworks/1922.1133",
        "https://user@openaccess-api.clevelandart.org/api/artworks/1922.1133",
        "https://openaccess-api.clevelandart.org/api/artworks/1922.1133?indent=1",
        "https://openaccess-api.clevelandart.org/api/artworks/1922.1133#top",
        "https://openaccess-api.clevelandart.org/api/artworks/1922.1133/extra",
        "https://openaccess-api.clevelandart.org/api/artworks/",
        "https://openaccess-api.clevelandart.org/api/artworks/92937",
        "https://openaccess-api.clevelandart.org/api/artworks/1922..1133",
        f"{API}{LONGEST}1",
        f"{API}3922.1133",
        f"{API}1922-1133",
        "https://:secret@openaccess-api.clevelandart.org/api/artworks/1922.1133",
        "https://openaccess-api.clevelandart.org:https/api/artworks/1922.1133",
        "https://[openaccess-api.clevelandart.org/api/artworks/1922.1133",
        "ftp://clevelandart.org/art/1922.1133",
        "https://openaccess-api.clevelandart.org/art/1922.1133",
        "https://www.clevelandart.org/art/1922.1133/../../etc",
        "https://www.clevelandart.org/art/1922.1133?x=1",
        "https://clevelandart.org.example.com/art/1922.1133",
        "https://example.com/api/artworks/1922.1133",
        STAG_PRINT,
        "not a url at all",
    ],
)
def test_the_plugin_refuses_another_host_a_look_alike_and_another_shape(url):
    assert not claims(url)


# -- finding by Wikidata item ------------------------------------------------------------


def test_a_work_whose_item_names_its_page_is_read_from_that_record_under_the_page_as_spelt():
    asked: list[httpx.Request] = []
    registry = pages("https://www.moma.org/collection/works/1", WEB_PAGE)

    (image,) = a_finder(registry, asked).find_images(ImageQuery(title="x", qid=STAG_ITEM))

    assert image.url == WEB_PAGE
    assert (image.provider, image.title, image.artist) == ("cleveland", "Stag at Sharkey's", "George Bellows")
    assert (image.estimated_width, image.estimated_height) == (3400, 2542)
    assert image.preview_url == STAG_WEB
    assert image.rights_status is RightsStatus.PUBLIC_DOMAIN
    assert image.acquisition_method is AcquisitionMethod.DIRECT_HTTP
    assert [str(r.url) for r in asked] == [record_url(STAG)]


def test_the_page_as_the_item_spells_it_identifies_the_work_through_the_identity_check():
    """Driven through phase 2, the caller that reads the link: the asked title differs, and the link settles it."""
    registry = pages(WEB_PAGE)

    resolution = engine_over(a_finder(registry), registry).resolve(
        ImageQuery(title="Club Night", artist="George Bellows", qid=STAG_ITEM)
    )

    (entry,) = resolution.instances
    assert entry.found.url == WEB_PAGE
    assert entry.confidence == CONFIDENT


def test_another_artists_record_linked_by_mistake_is_refused_by_the_identity_check():
    """An item naming Bellows' painting for a Hopper: the link stands, the artist does not."""
    registry = pages(WEB_PAGE, qid=OTHER_ITEM)

    resolution = engine_over(a_finder(registry), registry).resolve(
        ImageQuery(title="Nighthawks", artist="Edward Hopper", qid=OTHER_ITEM)
    )

    assert list(resolution.instances) == []
    assert UnresolvedReason.IDENTITY_REFUSED in resolution.refusals


def test_an_item_whose_accession_cleveland_does_not_have_holds_nothing():
    asked: list[httpx.Request] = []

    found = a_finder(pages("https://clevelandart.org/art/1922.99999"), asked).find_images(
        ImageQuery(title="Stag at Sharkey's", artist="George Bellows", qid=STAG_ITEM)
    )

    assert found == []
    assert [r.url.path for r in asked] == ["/api/artworks/1922.99999"], "a page the item names is not searched past"


def test_an_item_naming_no_cleveland_page_is_searched_for():
    found = a_finder(pages("https://www.moma.org/collection/works/1")).find_images(
        ImageQuery(title="Stag at Sharkey's", artist="George Bellows", qid=STAG_ITEM)
    )

    assert [image.url for image in found] == [record_url(STAG), record_url("1921.909")]


def test_two_spellings_of_one_page_read_the_record_once_under_the_first_the_registry_gives():
    asked: list[httpx.Request] = []
    registry = pages("https://clevelandart.org/art/1922.1133", WEB_PAGE)

    (image,) = a_finder(registry, asked).find_images(ImageQuery(title="x", qid=STAG_ITEM))

    assert image.url == "https://clevelandart.org/art/1922.1133"
    assert len(asked) == 1


def test_a_registry_that_cannot_be_asked_is_a_search_that_could_not_be_asked():
    with pytest.raises(ImageSearchFailure, match="Wikidata could not be asked"):
        a_finder(FakeRegistry(failing=True)).find_images(ImageQuery(title="x", qid=STAG_ITEM))


def test_an_item_naming_more_pages_than_the_limit_has_only_the_first_ten_read():
    asked: list[httpx.Request] = []
    named = [f"https://clevelandart.org/art/1930.{n}" for n in range(100, 112)]

    a_finder(pages(*named), asked).find_images(ImageQuery(title="x", qid=STAG_ITEM))

    assert [r.url.path for r in asked] == [f"/api/artworks/1930.{n}" for n in range(100, 110)]


def test_a_finder_with_no_registry_searches_for_a_work_that_has_an_item():
    found = a_finder(None).find_images(ImageQuery(title="Stag at Sharkey's", artist="George Bellows", qid=STAG_ITEM))

    assert [image.url for image in found] == [record_url(STAG), record_url("1921.909")]


def test_how_a_work_was_found_is_logged_with_how_many_images_were_usable(caplog):
    caplog.set_level(logging.INFO, logger=cleveland.__name__)

    a_finder(pages(WEB_PAGE)).find_images(ImageQuery(title="x", qid=STAG_ITEM))
    search("Stag at Sharkey's", "George Bellows")

    searched = [(r.by, r.instances_usable) for r in caplog.records if getattr(r, "event", None) == "phase_two.searched"]
    assert searched == [("wikidata", 1), ("title and artist", 2)]


# -- finding by search -------------------------------------------------------------------


def test_a_work_is_searched_for_by_its_title_and_maker_among_artworks_with_an_image():
    asked: list[httpx.Request] = []

    found = search("Stag at Sharkey's", "George Bellows", asked=asked)

    assert [(image.url, image.title) for image in found] == [
        (record_url(STAG), "Stag at Sharkey's"),
        (record_url("1921.909"), "A Stag at Sharkey's"),
    ]
    (searched,) = asked
    assert dict(searched.url.params) == {
        "title": "Stag at Sharkey's",
        "artists": "George Bellows",
        "has_image": "1",
        "limit": "10",
    }


def test_a_search_finding_another_makers_near_title_is_refused_by_the_identity_check():
    """Bonheur's *Stag Lying Down*, answered for a Bellows of that title: the title matches, the maker does not."""
    stags = httpx.Response(200, json=fixture("search_title_stag.json"))
    finder = a_finder(searches={("Stag Lying Down", "George Bellows"): stags})

    resolution = engine_over(finder).resolve(ImageQuery(title="Stag Lying Down", artist="George Bellows"))

    assert list(resolution.instances) == []
    assert UnresolvedReason.IDENTITY_REFUSED in resolution.refusals


def test_the_same_record_asked_for_by_its_own_maker_is_kept():
    """The counterpart of the refusal above, so that refusal is the maker's and not something else's."""
    stags = httpx.Response(200, json=fixture("search_title_stag.json"))
    finder = a_finder(searches={("Stag Lying Down", "Rosa Bonheur"): stags})

    resolution = engine_over(finder).resolve(ImageQuery(title="Stag Lying Down", artist="Rosa Bonheur"))

    assert [entry.found.url for entry in resolution.instances] == [record_url("1977.3")]


def test_a_search_that_matches_nothing_finds_nothing():
    assert search("Wheat Field with Cypresses", "Vincent van Gogh") == []


@pytest.mark.parametrize("artist", [None, "", "   "])
def test_a_work_with_no_maker_is_not_searched_for(artist):
    asked: list[httpx.Request] = []
    with pytest.raises(ImageQueryUnanswerable, match="maker"):
        search("Stag at Sharkey's", artist, asked=asked)
    assert asked == []


def test_a_blank_title_is_not_searched_for():
    with pytest.raises(ImageQueryUnanswerable, match="title"):
        search("  ", "George Bellows")


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, json={"error": "maintenance"}),
        httpx.Response(200, json={"info": {"total": "2"}, "data": []}),
        httpx.Response(200, json={"info": {"total": True}, "data": []}),
        httpx.Response(200, json={"info": {"total": 2}, "data": {"1922.1133": {}}}),
        httpx.Response(200, json=[]),
        httpx.Response(200, json=[{"info": {"total": 0}, "data": []}]),
        httpx.Response(200, text="<html>This site is unavailable</html>"),
        httpx.Response(503),
    ],
    ids=[
        "another-object",
        "total-a-string",
        "total-a-boolean",
        "data-not-a-list",
        "a-list",
        "a-list-of-pages",
        "not-json",
        "unavailable",
    ],
)
def test_a_search_answer_that_is_not_a_page_of_records_could_not_be_asked(answer):
    with pytest.raises(ImageSearchFailure):
        search("Stag at Sharkey's", "George Bellows", searches={("Stag at Sharkey's", "George Bellows"): answer})


def test_a_redirect_from_the_api_is_not_followed():
    asked: list[httpx.Request] = []
    away = httpx.Response(301, headers={"Location": "https://example.com/moved"})

    with pytest.raises(ImageSearchFailure, match="HTTP 301"):
        search("Stag at Sharkey's", "George Bellows", asked=asked, searches={("Stag at Sharkey's", "George Bellows"): away})
    assert len(asked) == 1


def test_a_network_failure_could_not_be_asked():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    finder = ClevelandFinder(user_agent="t", transport=httpx.MockTransport(handler))
    with pytest.raises(ImageSearchFailure, match="Could not search"):
        finder.find_images(ImageQuery(title="Stag at Sharkey's", artist="George Bellows"))


def test_an_answer_that_is_not_json_says_so():
    """The operator reads why: not a JSON object, rather than the shape check that would also refuse it."""
    page = httpx.Response(200, text="<html>This site is unavailable</html>")

    with pytest.raises(ImageSearchFailure, match="not a JSON object"):
        search("Stag at Sharkey's", "George Bellows", searches={("Stag at Sharkey's", "George Bellows"): page})
    with pytest.raises(ImageSearchFailure, match="not a JSON object"):
        a_reader(records={STAG: page}).read(record_url(STAG))


def test_a_404_that_does_not_say_cleveland_has_no_such_artwork_says_so():
    """Not "HTTP 404" alone: the 404 is Cleveland's answer for no artwork, and this one did not say that."""
    with pytest.raises(ImageSearchFailure, match="without saying it has none"):
        a_reader(records={STAG: httpx.Response(404, text="<html>Not Found</html>")}).read(record_url(STAG))


def test_a_search_hit_that_is_not_a_record_is_skipped_and_the_rest_stand():
    def with_a_bare_number(answer):
        answer["data"].insert(0, "1922.1133")

    found = search(
        "Stag at Sharkey's",
        "George Bellows",
        searches={("Stag at Sharkey's", "George Bellows"): changed("search_bellows_stag_at_sharkeys.json", with_a_bare_number)},
    )

    assert [image.url for image in found] == [record_url(STAG), record_url("1921.909")]


@pytest.mark.parametrize("accession", [1922.1133, "../../1922.1133", "1922.1133?x=1"], ids=["a-number", "a-path", "a-query"])
def test_a_search_hit_whose_accession_is_not_one_is_skipped_logged_and_never_read(accession, caplog):
    asked: list[httpx.Request] = []

    def odd(answer):
        answer["data"][0]["accession_number"] = accession

    found = search(
        "Stag at Sharkey's",
        "George Bellows",
        asked=asked,
        searches={("Stag at Sharkey's", "George Bellows"): changed("search_bellows_stag_at_sharkeys.json", odd)},
    )

    assert [image.url for image in found] == [record_url("1921.909")]
    assert len(asked) == 1, "a search hit is the whole record: nothing is read after it"
    assert "cleveland.unexpected_artwork" in [getattr(r, "event", None) for r in caplog.records]


# -- what a record yields ----------------------------------------------------------------


def test_an_in_copyright_record_offers_no_image():
    registry = pages("https://www.clevelandart.org/art/1945.24")

    assert a_finder(registry).find_images(ImageQuery(title="La Vie", qid=STAG_ITEM)) == []


def test_the_print_and_its_stated_size_are_reported_never_the_web_image_or_the_tiff():
    """A small print, edited by hand: the size reported is the print's, and phase 2 holds it below the floor."""

    def small(record):
        record["data"]["images"]["print"].update(width="800", height="598")

    registry = pages(WEB_PAGE)
    finder = a_finder(registry, records={STAG: changed(RECORDS[STAG], small)})

    (image,) = finder.find_images(ImageQuery(title="x", qid=STAG_ITEM))
    assert (image.estimated_width, image.estimated_height) == (800, 598)
    (entry,) = engine_over(finder, registry).resolve(ImageQuery(title="Stag at Sharkey's", qid=STAG_ITEM)).instances
    assert entry.below_minimum
    (whole,) = engine_over(a_finder(registry), registry).resolve(ImageQuery(title="Stag at Sharkey's", qid=STAG_ITEM)).instances
    assert not whole.below_minimum


@pytest.mark.parametrize(
    ("change", "what"),
    [
        (lambda images: images["print"].update(url="https://example.com/1922.1133_print.jpg"), "a print off the CDN"),
        (lambda images: images["print"].update(url="http://openaccess-cdn.clevelandart.org/x.jpg"), "a print over http"),
        (lambda images: images["print"].update(width="wide"), "a width that is not a number"),
        (lambda images: images["print"].update(height="0"), "a height of nothing"),
        (lambda images: images["print"].update(width="³⁴⁰⁰"), "a width in digits that are not ASCII"),
        (lambda images: images["print"].update(width=True), "a width that is a boolean"),
        (
            lambda images: images["print"].update(url="https://openaccess-cdn.clevelandart.org.example.com/x.jpg"),
            "a print on a look-alike host",
        ),
    ],
)
def test_a_record_whose_print_is_not_the_shape_measured_is_not_offered_or_read(change, what, caplog):
    asked: list[httpx.Request] = []
    finder = a_finder(pages(WEB_PAGE), asked, records={STAG: changed(RECORDS[STAG], lambda r: change(r["data"]["images"]))})

    assert finder.find_images(ImageQuery(title="x", qid=STAG_ITEM)) == [], what
    assert [r.url.host for r in asked] == ["openaccess-api.clevelandart.org"]
    assert "cleveland.unexpected_artwork" in [getattr(r, "event", None) for r in caplog.records]


def test_a_preview_off_the_cdn_is_not_offered():
    def elsewhere(record):
        record["data"]["images"]["web"]["url"] = "https://example.com/1922.1133_web.jpg"

    (image,) = a_finder(pages(WEB_PAGE), records={STAG: changed(RECORDS[STAG], elsewhere)}).find_images(
        ImageQuery(title="x", qid=STAG_ITEM)
    )

    assert image.preview_url is None


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(404, text="<html>Not Found</html>"),
        httpx.Response(404, json=["Artwork not found"]),
        httpx.Response(200, json=fixture(RECORDS[HOLY_FAMILY])),
        httpx.Response(200, json={"data": []}),
        httpx.Response(200, text="<html>challenge</html>"),
        httpx.Response(503),
    ],
    ids=["unrecognised-404", "a-404-list", "another-records-answer", "data-not-a-record", "not-json", "unavailable"],
)
def test_a_record_answer_that_is_not_the_record_asked_for_could_not_be_asked(answer):
    with pytest.raises(ImageSearchFailure):
        a_finder(pages(WEB_PAGE), records={STAG: answer}).find_images(ImageQuery(title="x", qid=STAG_ITEM))


@pytest.mark.parametrize(
    ("status", "rights"),
    [("CC0", RightsStatus.PUBLIC_DOMAIN), ("Copyrighted", RightsStatus.IN_COPYRIGHT), ("Other", RightsStatus.UNKNOWN)],
)
def test_the_records_license_status_is_read_for_what_it_says(status, rights):
    def stated(record):
        record["data"]["share_license_status"] = status

    (image,) = a_finder(pages(WEB_PAGE), records={STAG: changed(RECORDS[STAG], stated)}).find_images(
        ImageQuery(title="x", qid=STAG_ITEM)
    )

    assert image.rights_status is rights


def test_a_qualifier_is_kept_before_the_makers_name_and_a_record_of_no_maker_names_none():
    stags = httpx.Response(200, json=fixture("search_title_stag.json"))

    found = a_finder(searches={("Stag", "x"): stags}).find_images(ImageQuery(title="Stag", artist="x"))

    artists = {image.url.rsplit("/", 1)[1]: image.artist for image in found}
    assert artists["1993.1"] == "attributed to Bisenzio Class"
    assert artists["1975.13"] is None
    assert artists["1977.3"] == "Rosa Bonheur"


def test_a_creator_with_no_name_is_read_from_its_description_without_the_dates():
    def described(record):
        del record["data"]["creators"][0]["name"]

    (image,) = a_finder(pages(WEB_PAGE), records={STAG: changed(RECORDS[STAG], described)}).find_images(
        ImageQuery(title="x", qid=STAG_ITEM)
    )

    assert image.artist == "George Bellows"


def test_a_search_hit_with_no_accession_is_skipped_and_the_rest_stand(caplog):
    def broken(answer):
        del answer["data"][0]["accession_number"]

    found = search(
        "Stag at Sharkey's",
        "George Bellows",
        searches={("Stag at Sharkey's", "George Bellows"): changed("search_bellows_stag_at_sharkeys.json", broken)},
    )

    assert [image.url for image in found] == [record_url("1921.909")]


# Each case below is constructed, not recorded: a recorded record changed by hand,
# for a shape Cleveland was not seen to answer but this plugin decides on.


def test_a_record_with_no_web_image_is_offered_with_no_preview():
    (image,) = found_through_the_item(lambda data: data["images"].pop("web"))

    assert image.preview_url is None
    assert (image.estimated_width, image.estimated_height) == (3400, 2542)


def test_a_size_stated_as_a_number_is_read_as_that_number():
    """Cleveland states sizes as strings; one stated as a JSON number means the same."""
    (image,) = found_through_the_item(lambda data: data["images"]["print"].update(width=3400, height=2542))

    assert (image.estimated_width, image.estimated_height) == (3400, 2542)


@pytest.mark.parametrize(
    ("change", "what"),
    [
        (lambda data: data.update(images=None), "images null"),
        (lambda data: data.update(images=[]), "images a list"),
        (lambda data: data["images"].update(print="1922.1133_print.jpg"), "a print that is a bare name"),
    ],
)
def test_a_record_whose_images_are_not_files_offers_nothing_and_reads_as_none(change, what):
    assert found_through_the_item(change) == [], what
    assert a_reader(records={STAG: stag_with(change)}).read(record_url(STAG)).kind is LocatorKind.NONE, what


def test_a_record_with_no_title_is_not_offered_and_a_spaced_title_is_written_plainly():
    assert found_through_the_item(lambda data: data.pop("title")) == []
    (image,) = found_through_the_item(lambda data: data.update(title=" Stag  at\nSharkey's "))
    assert image.title == "Stag at Sharkey's"


def test_an_image_is_institutional_and_a_licence_status_of_another_shape_is_unknown():
    (image,) = found_through_the_item(lambda data: data.update(share_license_status=["CC0"]))

    assert image.source_class is SourceClass.INSTITUTIONAL
    assert image.rights_status is RightsStatus.UNKNOWN


@pytest.mark.parametrize(
    ("change", "artist"),
    [
        (lambda creator: creator.update(name="  "), "George Bellows"),
        (lambda creator: (creator.pop("name"), creator.pop("description")), None),
        (lambda creator: creator.update(name=" George\n Bellows "), "George Bellows"),
        (lambda creator: creator.update(name="Unknown American"), None),
        (lambda creator: creator.update(qualifier=""), "George Bellows"),
        (lambda creator: creator.update(qualifier="  "), "George Bellows"),
        (lambda creator: creator.update(qualifier=" attributed\tto "), "attributed to George Bellows"),
    ],
    ids=[
        "blank-name",
        "no-name-or-description",
        "spaced-name",
        "unknown-hand",
        "empty-qualifier",
        "blank-qualifier",
        "spaced-qualifier",
    ],
)
def test_the_makers_name_and_qualifier_are_read_for_what_they_say(change, artist):
    (image,) = found_through_the_item(lambda data: change(data["creators"][0]))

    assert image.artist == artist


@pytest.mark.parametrize("creators", [None, "George Bellows", ["George Bellows"]], ids=["null", "a-string", "no-objects"])
def test_a_record_whose_creators_are_not_a_list_of_objects_names_no_maker(creators):
    (image,) = found_through_the_item(lambda data: data.update(creators=creators))

    assert image.artist is None


def test_the_maker_is_the_creator_credited_as_artist_wherever_it_stands_and_else_the_first():
    def printer_first(data):
        data["creators"].insert(0, {"role": "printer", "name": "Ignatz Printer", "qualifier": None})

    def none_as_artist(data):
        printer_first(data)
        data["creators"][1]["role"] = "maker"

    (credited,), (first,) = found_through_the_item(printer_first), found_through_the_item(none_as_artist)

    assert credited.artist == "George Bellows"
    assert first.artist == "Ignatz Printer"


# -- previews ----------------------------------------------------------------------------


def test_a_preview_is_read_from_the_cdn_only_and_under_the_ceiling():
    asked: list[httpx.Request] = []
    body = lambda request: httpx.Response(200, content=b"x" * 100)  # noqa: E731 -- a one-line answer
    tight = ClevelandFinder(user_agent="t", transport=a_transport(asked, image=body), preview_max_bytes=50)

    assert tight.fetch_preview(STAG_WEB) is None
    assert tight.fetch_preview("https://example.com/1922.1133_web.jpg") is None
    assert [str(r.url) for r in asked] == [STAG_WEB]
    roomy = ClevelandFinder(user_agent="t", transport=a_transport(image=body))
    assert roomy.fetch_preview(STAG_WEB) == b"x" * 100


def test_a_preview_is_asked_for_as_an_image():
    asked: list[httpx.Request] = []

    a_finder(asked=asked).fetch_preview(STAG_WEB)

    (preview,) = asked
    assert preview.headers["Accept"] == "image/*"


# -- reading -----------------------------------------------------------------------------


@pytest.mark.parametrize("url", [record_url(STAG), WEB_PAGE, "https://clevelandart.org/art/1922.1133/"])
def test_the_reader_reads_a_record_or_a_page_to_its_print(url):
    asked: list[httpx.Request] = []

    locator = a_reader(asked).read(url)

    assert (locator.kind, locator.url) == (LocatorKind.DIRECT, STAG_PRINT)
    assert [str(r.url) for r in asked] == [record_url(STAG)]


def test_the_reader_says_none_for_an_in_copyright_record_and_an_accession_cleveland_does_not_have():
    assert a_reader().read(record_url(LA_VIE)).kind is LocatorKind.NONE
    assert a_reader().read(record_url("1922.99999")).kind is LocatorKind.NONE


def test_the_reader_refuses_a_url_it_does_not_claim_and_never_asks_for_it():
    asked: list[httpx.Request] = []
    with pytest.raises(ImageSearchFailure, match="not a Cleveland"):
        a_reader(asked).read("https://example.com/art/1922.1133")
    assert asked == []


def test_the_reader_refuses_a_print_off_the_cdn():
    def elsewhere(record):
        record["data"]["images"]["print"]["url"] = "https://example.com/print.jpg"

    with pytest.raises(ImageSearchFailure, match="off its image host"):
        a_reader(records={STAG: changed(RECORDS[STAG], elsewhere)}).read(record_url(STAG))


def test_the_reader_says_a_page_that_is_not_the_record_could_not_be_asked():
    with pytest.raises(ImageSearchFailure):
        a_reader(records={STAG: httpx.Response(200, text="<html>This site is unavailable</html>")}).read(WEB_PAGE)


# -- the label ---------------------------------------------------------------------------


def test_the_label_tells_a_record_as_a_fetch_and_the_search_as_a_search_and_nothing_else():
    assert tells(OutgoingRequest(method="GET", url=record_url(STAG))) == TellFetch(audience="world")
    searched = tells(OutgoingRequest(method="GET", url=f"{API}?title=Stag&artists=Bellows&has_image=1&limit=10"))
    assert isinstance(searched, TellSearch)
    assert searched.query_param == "title"
    hits = searched.results(fixture("search_bellows_stag_at_sharkeys.json"))
    assert [(hit.url, hit.title) for hit in hits if hit] == [
        (record_url(STAG), "Stag at Sharkey's"),
        (record_url("1921.909"), "A Stag at Sharkey's"),
    ]
    for untold in (STAG_PRINT, STAG_WEB, f"{record_url(STAG)}?indent=1", WEB_PAGE):
        assert tells(OutgoingRequest(method="GET", url=untold)) is None, untold
    assert tells(OutgoingRequest(method="POST", url=record_url(STAG))) is None


@pytest.mark.parametrize(
    "url",
    [
        "http://openaccess-api.clevelandart.org/api/artworks/1922.1133",
        "https://example.com/api/artworks/1922.1133",
        "https://example.com/api/artworks/?title=Stag",
        f"{record_url(STAG)}/images",
        "https://openaccess-api.clevelandart.org/api/creators/1",
        "https://[openaccess-api.clevelandart.org/api/artworks/1922.1133",
    ],
)
def test_the_label_tells_nothing_off_the_api_or_off_its_two_shapes(url):
    assert tells(OutgoingRequest(method="GET", url=url)) is None


def test_the_labels_search_results_keep_each_records_place_and_a_title_only_where_there_is_one():
    """Constructed: the recorded search with a hit of each shape the results refuse, and a blank title."""
    answer = fixture("search_bellows_stag_at_sharkeys.json")
    answer["data"][1]["title"] = "  "
    answer["data"] += ["1922.1133", {"accession_number": "../1922.1133"}, {"title": "no accession"}]
    results = tells(OutgoingRequest(method="GET", url=f"{API}?title=Stag")).results

    hits = results(answer)

    assert [(hit.url, hit.title) if hit else None for hit in hits] == [
        (record_url(STAG), "Stag at Sharkey's"),
        (record_url("1921.909"), None),
        None,
        None,
        None,
    ]
    assert results([answer]) == []
    assert results({"data": {"1922.1133": {}}}) == []


# -- the factory -------------------------------------------------------------------------


def test_the_factory_wires_the_deployments_registry_agent_and_preview_ceiling(monkeypatch):
    """Through the plugin's own factory, with values no default carries."""
    asked: list[httpx.Request] = []
    real = cleveland._client
    body = lambda request: httpx.Response(200, content=b"x" * 100)  # noqa: E731 -- a one-line answer
    monkeypatch.setattr(cleveland, "_client", lambda transport: real(transport or a_transport(asked, image=body)))
    registry = pages(WEB_PAGE)

    parts = PLUGIN.create(SourceContext(environ={}, user_agent="deployment/7", preview_max_bytes=50, registry=registry))
    (image,) = parts.finder.find_images(ImageQuery(title="x", qid=STAG_ITEM))

    assert image.url == WEB_PAGE
    assert registry.pages_asked == [STAG_ITEM]
    assert {r.headers["User-Agent"] for r in asked} == {"deployment/7"}
    assert parts.finder.fetch_preview(STAG_WEB) is None
    roomy = PLUGIN.create(SourceContext(environ={}, user_agent="t", preview_max_bytes=1000, registry=None))
    assert roomy.finder.fetch_preview(STAG_WEB) == b"x" * 100


def test_the_factory_gives_the_reader_the_deployments_agent(monkeypatch):
    asked: list[httpx.Request] = []
    real = cleveland._client
    monkeypatch.setattr(cleveland, "_client", lambda transport: real(transport or a_transport(asked)))

    parts = PLUGIN.create(SourceContext(environ={}, user_agent="deployment/7", preview_max_bytes=50, registry=None))
    parts.reader.read(WEB_PAGE)

    assert [r.headers["User-Agent"] for r in asked] == ["deployment/7"]


def test_the_client_is_bounded_in_time_and_follows_no_redirect():
    """The policy `_client` states, read off the client it builds: a hung museum costs 5 s to connect and 20 s to answer."""
    client = cleveland._client(httpx.MockTransport(lambda request: httpx.Response(200)))

    assert client.timeout == httpx.Timeout(connect=5.0, read=20.0, write=20.0, pool=20.0)
    assert client.follow_redirects is False


def test_the_plugin_never_declines_and_searches_without_a_registry():
    for registry in (None, FakeRegistry()):
        parts = PLUGIN.create(SourceContext(environ={}, user_agent="t", preview_max_bytes=1, registry=registry))
        assert isinstance(parts, SourceParts)
        assert parts.finder is not None
        assert parts.finder.provider == "cleveland"
        assert parts.reader is not None
    assert PLUGIN.claims is claims
    assert PLUGIN.tells is tells


# -- what the record says of the work --------------------------------------------------------


#: What the live record says beside the fields the fixture kept (recorded 2026-12-23).
STAG_LABEL = {
    "creation_date": "1909",
    "technique": "oil on canvas",
    "measurements": "Framed: 110 x 140.5 x 8.5 cm (43 5/16 in.); Unframed: 92 x 122.6 cm (36 1/4 x 48 1/4 in.)",
    "description": "Public boxing was <em>illegal</em> in New York.",
}


def with_its_label(**changes):
    return lambda answer: answer["data"].update({**STAG_LABEL, **changes})


def test_the_image_carries_what_its_record_says_of_the_work():
    records = {"1922.1133": changed(RECORDS["1922.1133"], with_its_label())}

    (image,) = a_finder(pages(WEB_PAGE), records=records).find_images(ImageQuery(title="Stag", qid=STAG_ITEM))

    assert image.facts == RecordFacts(
        date="1909",
        medium="oil on canvas",
        dimensions="92 x 122.6 cm (36 1/4 x 48 1/4 in.)",
        description="Public boxing was <em>illegal</em> in New York.",
        credit=TextCredit(source="Cleveland Museum of Art", url="https://clevelandart.org/art/1922.1133", licence="CC0"),
        nationality="American",
        born=1882,
        died=1925,
    )


@pytest.mark.parametrize(
    "changes",
    [{"share_license_status": "Copyrighted"}, {"url": "https://evil.example/art/1922.1133"}, {"url": None}],
    ids=["not-cc0", "a-strangers-page", "no-page"],
)
def test_a_description_that_cannot_be_credited_to_the_museums_own_page_is_not_taken(changes):
    """The credit's page becomes a link in the curator's browser, and the record is outside text."""
    records = {"1922.1133": changed(RECORDS["1922.1133"], with_its_label(**changes))}

    (image,) = a_finder(pages(WEB_PAGE), records=records).find_images(ImageQuery(title="Stag", qid=STAG_ITEM))

    assert (image.facts.description, image.facts.credit) == (None, None)
    assert image.facts.date == "1909"
