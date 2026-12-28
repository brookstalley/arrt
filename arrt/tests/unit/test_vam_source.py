"""The V&A as an image source, driven through the real client against recorded answers.

Every file under `tests/fixtures/vam/` is an answer the V&A's API or image server
gave on 2026-12-22 (`vam-api-findings.md`), as served, except `search_nothing.json`,
which is written by hand to the recorded search's shape and says so in its
`_fixture` key: no search answering nothing was recorded. A record changed by hand
for a falsifying case is changed in the test that uses it, by `changed`. An object
these tests did not record answers as O45648, an object with no image, does.
"""

import json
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
from arrt.library.sources import LocatorKind, OutgoingRequest, SourceContext, SourceParts, TellFetch, TellSearch, vam
from arrt.library.sources.vam import PLUGIN, VamFinder, VamReader, claims, record_url, tells
from arrt.persistence.discovery_records import UnresolvedReason
from arrt.persistence.records import AcquisitionMethod, RecordFacts, RightsStatus

FIXTURES = Path(__file__).parent.parent / "fixtures" / "vam"

IMAGES = "https://framemark.vam.ac.uk/collections/"
SALISBURY, HOMAGE, RAINBOW, CHALICE = "O56227", "O117459", "O45648", "O128864"
SALISBURY_SERVICE = f"{IMAGES}2015HW5093"

#: System number → the recorded answer for its record.
RECORDS = {
    SALISBURY: "record_O56227_constable_salisbury.json",
    HOMAGE: "record_O117459_grant_homage.json",
    RAINBOW: "record_O45648_after_constable_no_image.json",
}
#: Image service → the recorded `info.json`.
INFOS = {
    SALISBURY_SERVICE: "info_2015HW5093_constable_salisbury.json",
    f"{IMAGES}2009BX4005": "info_2009BX4005_grant_homage.json",
}
#: (q, q_actor) → the recorded search answer. Any other search finds nothing.
SEARCHES = {("Salisbury Cathedral from the Bishop's Grounds", "John Constable"): "search_constable_salisbury.json"}

ASKED_TITLE, ASKED_MAKER = "Salisbury Cathedral from the Bishop's Grounds", "John Constable"
SALISBURY_ITEM = ItemId("Q7404913")
OTHER_ITEM = ItemId("Q90000001")
WEB_PAGE = "https://collections.vam.ac.uk/item/O56227"

PROFILE = QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX)


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def changed(name: str, change) -> httpx.Response:
    """A recorded answer, changed in place by `change`: a falsifying member, edited by hand."""
    answer = fixture(name)
    change(answer)
    return httpx.Response(200, json=answer)


def recorded(request: httpx.Request, *, records=None, searches=None, infos=None, image=None) -> httpx.Response:
    """The V&A as it answered: records by number, searches by title and maker, image services on its IIIF server."""
    url = request.url
    if url.host == "framemark.vam.ac.uk":
        return on_image_server(request, infos=infos, image=image)
    assert url.host == "api.vam.ac.uk", f"asked a host the plugin must not: {url}"
    assert request.headers["Accept"] == "application/json"
    if url.path == "/v2/objects/search":
        asked = (url.params["q"], url.params["q_actor"])
        if searches and asked in searches:
            return searches[asked]
        return httpx.Response(200, json=fixture(SEARCHES.get(asked, "search_nothing.json")))
    number = url.path.removeprefix("/v2/object/")
    if records and number in records:
        return records[number]
    if number in RECORDS:
        return httpx.Response(200, json=fixture(RECORDS[number]))
    unrecorded = fixture(RECORDS[RAINBOW])
    unrecorded["record"]["systemNumber"] = number
    return httpx.Response(200, json=unrecorded)


def on_image_server(request: httpx.Request, *, infos=None, image=None) -> httpx.Response:
    """Image services by their base; anything else on the server is an image."""
    if not request.url.path.endswith("/info.json"):
        return image(request) if image else httpx.Response(200, content=b"\xff\xd8preview")
    service = str(request.url).removesuffix("/info.json")
    if infos and service in infos:
        return infos[service]
    return httpx.Response(200, json=fixture(INFOS[service]))


def a_transport(asked: list | None = None, **kwargs) -> httpx.MockTransport:
    """The recorded V&A, under the plugin's own client policy: a test passes a transport, never a client."""

    def handler(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request)
        return recorded(request, **kwargs)

    return httpx.MockTransport(handler)


def a_finder(registry=None, asked=None, **kwargs) -> VamFinder:
    return VamFinder(user_agent="arrt-tests/0", registry=registry, transport=a_transport(asked, **kwargs))


def a_reader(asked=None, **kwargs) -> VamReader:
    return VamReader(user_agent="arrt-tests/0", transport=a_transport(asked, **kwargs))


def pages(*urls: str, qid: ItemId = SALISBURY_ITEM) -> FakeRegistry:
    return FakeRegistry(pages={qid: [WorkPage(u) for u in urls]})


def search(title: str = ASKED_TITLE, artist: str | None = ASKED_MAKER, **kwargs):
    return a_finder(**kwargs).find_images(ImageQuery(title=title, artist=artist))


def engine_over(finder: VamFinder, registry=None) -> PhaseTwoEngine:
    return PhaseTwoEngine(ImageSourcePool([finder]), profile=PROFILE, registry=registry)


def records_read(asked: list[httpx.Request]) -> list[str]:
    return [r.url.path.removeprefix("/v2/object/") for r in asked if r.url.path.startswith("/v2/object/")]


def with_an_image(answer: dict) -> None:
    """O45648, given the painting's image by hand, so what its makers say reaches the identity check."""
    answer["meta"]["images"] = {"_iiif_image": f"{SALISBURY_SERVICE}/", "imageResolution": "high"}


# -- claims ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        record_url(SALISBURY),
        WEB_PAGE,
        "https://collections.vam.ac.uk/item/O56227/",
        "http://collections.vam.ac.uk/item/O56227",
        "https://collections.vam.ac.uk/item/O56227/salisbury-cathedral-from-the-bishops-oil-painting-constable-john/",
        "https://collections.vam.ac.uk/item/O56227/salisbury-cathedral",
    ],
)
def test_the_plugin_claims_a_record_and_a_web_page_of_an_object(url):
    assert claims(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://api.vam.ac.uk/v2/object/O56227",
        "https://api.vam.ac.uk:8443/v2/object/O56227",
        "https://user@api.vam.ac.uk/v2/object/O56227",
        "https://api.vam.ac.uk/v2/object/O56227?response_format=csv",
        "https://api.vam.ac.uk/v2/object/O56227#top",
        "https://api.vam.ac.uk/v2/object/O56227/extra",
        "https://api.vam.ac.uk/v2/museumobject/O56227",
        "https://api.vam.ac.uk/v2/object/56227",
        "https://api.vam.ac.uk/v2/object/O056227",
        "https://api.vam.ac.uk/v2/objects/search",
        "https://collections.vam.ac.uk/item/O56227/../../etc",
        "https://collections.vam.ac.uk/item/O56227/Slug_With_Capitals/",
        "https://collections.vam.ac.uk/item/O56227?q=1",
        "https://collections.vam.ac.uk.example.com/item/O56227",
        "https://www.vam.ac.uk/item/O56227",
        "https://example.com/v2/object/O56227",
        f"{SALISBURY_SERVICE}/full/full/0/default.jpg",
        "not a url at all",
    ],
)
def test_the_plugin_refuses_another_host_a_look_alike_and_another_shape(url):
    assert not claims(url)


# -- finding by search -------------------------------------------------------------------


def test_a_work_is_searched_for_by_its_title_and_maker_among_objects_with_an_image():
    asked: list[httpx.Request] = []

    found = search(asked=asked)

    (searched,) = [r for r in asked if r.url.path == "/v2/objects/search"]
    assert dict(searched.url.params) == {"q": ASKED_TITLE, "q_actor": ASKED_MAKER, "images_exist": "1", "page_size": "20"}
    assert [(image.url, image.title, image.artist) for image in found] == [
        (record_url(SALISBURY), "Salisbury Cathedral from the Bishop's Ground", "John Constable"),
        (record_url(HOMAGE), "Salisbury - Homage to Constable", "Duncan Grant"),
    ]


def test_a_search_reads_only_its_two_dimensional_hits_never_the_chalice_among_them():
    """The recorded page holds a chalice of no named maker: the type filter, not the identity check, leaves it unread."""
    asked: list[httpx.Request] = []

    search(asked=asked)

    read = records_read(asked)
    assert CHALICE not in read
    assert read == [
        SALISBURY,
        "O82677",
        "O93453",
        HOMAGE,
        "O126192",
        "O134699",
        "O128807",
        "O125920",
        "O125483",
    ], "the oil painting, the drawings, the print and the oil sketch, in the V&A's order"


@pytest.mark.parametrize(
    ("object_type", "kept"),
    [
        ("Oil painting", True),
        ("Woodblock print", True),
        ("drawing", True),
        ("Watercolour drawing", True),
        ("Posters", True),
        ("Photograph", True),
        ("Oil", True),
        ("Etching", True),
        ("Chalice", False),
        ("Photographic negative", False),
        ("Fashion design", False),
        ("Oil lamp", False),
        (None, False),
    ],
)
def test_the_type_filter_keeps_the_wall_arts_and_nothing_else(object_type, kept):
    def typed(answer):
        answer["records"] = [{**answer["records"][0], "objectType": object_type}]

    asked: list[httpx.Request] = []
    search(asked=asked, searches={(ASKED_TITLE, ASKED_MAKER): changed("search_constable_salisbury.json", typed)})

    assert (records_read(asked) == [SALISBURY]) is kept


def test_a_search_reads_at_most_ten_of_its_kept_hits():
    def many(answer):
        answer["records"] = [{**answer["records"][0], "systemNumber": f"O{n}", "objectType": "Print"} for n in range(100, 120)]

    asked: list[httpx.Request] = []
    search(asked=asked, searches={(ASKED_TITLE, ASKED_MAKER): changed("search_constable_salisbury.json", many)})

    assert records_read(asked) == [f"O{n}" for n in range(100, 110)]


def answered_for(title: str, artist: str) -> dict:
    """The recorded Constable search, answered for another question."""
    return {(title, artist): httpx.Response(200, json=fixture(SEARCHES[(ASKED_TITLE, ASKED_MAKER)]))}


def test_the_identity_check_keeps_the_work_asked_for_and_leaves_the_other_titles():
    title = "Salisbury Cathedral from the Bishop's Ground"
    resolution = engine_over(a_finder(searches=answered_for(title, ASKED_MAKER))).resolve(
        ImageQuery(title=title, artist=ASKED_MAKER)
    )

    (entry,) = resolution.instances
    assert entry.found.url == record_url(SALISBURY)
    assert entry.confidence == CONFIDENT


def test_another_makers_record_of_the_title_asked_is_refused_by_the_identity_check():
    """Duncan Grant's *Salisbury - Homage to Constable*, answered for a Constable of that title."""
    finder = a_finder(searches=answered_for("Salisbury - Homage to Constable", ASKED_MAKER))

    resolution = engine_over(finder).resolve(ImageQuery(title="Salisbury - Homage to Constable", artist=ASKED_MAKER))

    assert list(resolution.instances) == []
    assert UnresolvedReason.IDENTITY_REFUSED in resolution.refusals


def test_a_print_after_the_master_is_the_copyists_and_is_refused_as_the_masters():
    """O45648 names Constable with the note "After", and David Lucas as its printmaker."""

    def one(answer):
        answer["records"] = [{**answer["records"][0], "systemNumber": RAINBOW, "objectType": "Print"}]

    finder = a_finder(
        searches={("The Rainbow: Salisbury Cathedral", ASKED_MAKER): changed("search_constable_salisbury.json", one)},
        records={RAINBOW: changed(RECORDS[RAINBOW], with_an_image)},
    )

    (image,) = finder.find_images(ImageQuery(title="The Rainbow: Salisbury Cathedral", artist=ASKED_MAKER))
    assert image.artist == "David Lucas after John Constable"
    resolution = engine_over(finder).resolve(ImageQuery(title="The Rainbow: Salisbury Cathedral", artist=ASKED_MAKER))
    assert list(resolution.instances) == []
    assert UnresolvedReason.IDENTITY_REFUSED in resolution.refusals


def test_a_small_image_is_reported_at_the_size_served_and_held_below_the_floor():
    """Duncan Grant's 1976 print is served at 768 px: kept as a placeholder, never counted as meeting the floor."""
    homage, salisbury = "Salisbury - Homage to Constable", "Salisbury Cathedral from the Bishop's Ground"
    finder = a_finder(searches={**answered_for(homage, "Duncan Grant"), **answered_for(salisbury, ASKED_MAKER)})

    (entry,) = engine_over(finder).resolve(ImageQuery(title=homage, artist="Duncan Grant")).instances
    assert (entry.found.estimated_width, entry.found.estimated_height) == (768, 594)
    assert entry.below_minimum
    (whole,) = engine_over(finder).resolve(ImageQuery(title=salisbury, artist=ASKED_MAKER)).instances
    assert not whole.below_minimum


def test_a_search_that_matches_nothing_finds_nothing():
    assert search("Wheat Field with Cypresses", "Vincent van Gogh") == []


@pytest.mark.parametrize("artist", [None, "", "   "])
def test_a_work_with_no_maker_is_not_searched_for(artist):
    asked: list[httpx.Request] = []
    with pytest.raises(ImageQueryUnanswerable, match="maker"):
        search(artist=artist, asked=asked)
    assert asked == []


def test_a_blank_title_is_not_searched_for():
    with pytest.raises(ImageQueryUnanswerable, match="title"):
        search("  ")


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, json={"detail": "maintenance"}),
        httpx.Response(200, json={"info": {"record_count": "2"}, "records": []}),
        httpx.Response(200, json={"info": {"record_count": 2}, "records": {"O56227": {}}}),
        httpx.Response(200, json=[]),
        httpx.Response(200, text="<html>This site is unavailable</html>"),
        httpx.Response(503),
    ],
    ids=["another-object", "count-a-string", "records-not-a-list", "a-list", "not-json", "unavailable"],
)
def test_a_search_answer_that_is_not_a_page_of_records_could_not_be_asked(answer):
    with pytest.raises(ImageSearchFailure):
        search(searches={(ASKED_TITLE, ASKED_MAKER): answer})


def test_a_search_hit_with_no_system_number_is_skipped_and_the_rest_stand():
    def broken(answer):
        del answer["records"][0]["systemNumber"]

    found = search(searches={(ASKED_TITLE, ASKED_MAKER): changed("search_constable_salisbury.json", broken)})

    assert [image.url for image in found] == [record_url(HOMAGE)]


def test_a_redirect_from_the_api_is_not_followed():
    asked: list[httpx.Request] = []
    away = httpx.Response(301, headers={"Location": "https://example.com/moved"})

    with pytest.raises(ImageSearchFailure, match="HTTP 301"):
        search(asked=asked, searches={(ASKED_TITLE, ASKED_MAKER): away})
    assert len(asked) == 1


def test_a_network_failure_could_not_be_asked():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    finder = VamFinder(user_agent="t", transport=httpx.MockTransport(handler))
    with pytest.raises(ImageSearchFailure, match="Could not search"):
        finder.find_images(ImageQuery(title=ASKED_TITLE, artist=ASKED_MAKER))


# -- finding by Wikidata item ------------------------------------------------------------


def test_a_work_whose_item_names_its_page_is_read_under_the_page_as_spelt_and_not_searched():
    asked: list[httpx.Request] = []
    registry = pages("https://www.moma.org/collection/works/1", WEB_PAGE)

    (image,) = a_finder(registry, asked).find_images(ImageQuery(title="x", qid=SALISBURY_ITEM))

    assert image.url == WEB_PAGE
    assert (image.provider, image.artist) == ("vam", "John Constable")
    assert (image.estimated_width, image.estimated_height) == (2500, 1942)
    assert image.preview_url == f"{SALISBURY_SERVICE}/full/!400,400/0/default.jpg"
    assert image.rights_status is RightsStatus.UNKNOWN
    assert image.acquisition_method is AcquisitionMethod.DIRECT_HTTP
    assert [str(r.url) for r in asked] == [record_url(SALISBURY), f"{SALISBURY_SERVICE}/info.json"]


def test_the_page_as_the_item_spells_it_identifies_the_work_through_the_identity_check():
    """Driven through phase 2, the caller that reads the link: the asked title differs, and the link settles it."""
    registry = pages(WEB_PAGE)

    resolution = engine_over(a_finder(registry), registry).resolve(
        ImageQuery(title="Salisbury Cathedral from the Bishop's Grounds", artist=ASKED_MAKER, qid=SALISBURY_ITEM)
    )

    (entry,) = resolution.instances
    assert entry.found.url == WEB_PAGE
    assert entry.confidence == CONFIDENT


def test_another_artists_object_linked_by_mistake_is_refused_by_the_identity_check():
    registry = pages(WEB_PAGE, qid=OTHER_ITEM)

    resolution = engine_over(a_finder(registry), registry).resolve(
        ImageQuery(title="Nighthawks", artist="Edward Hopper", qid=OTHER_ITEM)
    )

    assert list(resolution.instances) == []
    assert UnresolvedReason.IDENTITY_REFUSED in resolution.refusals


def test_an_object_the_va_does_not_have_holds_nothing_and_is_not_searched_past():
    asked: list[httpx.Request] = []
    gone = httpx.Response(404, json=fixture("record_not_found.json"))

    found = a_finder(pages(WEB_PAGE), asked, records={SALISBURY: gone}).find_images(
        ImageQuery(title=ASKED_TITLE, artist=ASKED_MAKER, qid=SALISBURY_ITEM)
    )

    assert found == []
    assert [r.url.path for r in asked] == ["/v2/object/O56227"]


def test_an_object_with_no_image_holds_nothing():
    registry = pages("https://collections.vam.ac.uk/item/O45648/")

    assert a_finder(registry).find_images(ImageQuery(title="x", qid=SALISBURY_ITEM)) == []


def test_an_item_whose_object_is_not_two_dimensional_is_read_all_the_same():
    """The type filter is the search's: an item's link is a claim the identity check judges."""

    def a_vase(answer):
        answer["record"]["objectType"] = "Vase"

    (image,) = a_finder(pages(WEB_PAGE), records={SALISBURY: changed(RECORDS[SALISBURY], a_vase)}).find_images(
        ImageQuery(title="x", qid=SALISBURY_ITEM)
    )

    assert image.url == WEB_PAGE


def test_two_spellings_of_one_page_read_the_record_once_under_the_first_the_registry_gives():
    asked: list[httpx.Request] = []
    registry = pages("https://collections.vam.ac.uk/item/O56227/", WEB_PAGE)

    first = FakeRegistry(pages=dict(registry.pages)).pages_about(SALISBURY_ITEM)[0]

    (image,) = a_finder(registry, asked).find_images(ImageQuery(title="x", qid=SALISBURY_ITEM))

    assert image.url == first
    assert records_read(asked) == [SALISBURY]


def test_a_registry_that_cannot_be_asked_is_a_search_that_could_not_be_asked():
    with pytest.raises(ImageSearchFailure, match="Wikidata could not be asked"):
        a_finder(FakeRegistry(failing=True)).find_images(ImageQuery(title="x", qid=SALISBURY_ITEM))


# -- what a record yields ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("makers", "artist"),
    [
        ([("Constable, John (RA)", "")], "John Constable"),
        ([("Grant, Duncan", "")], "Duncan Grant"),
        ([("Wilson, E.M.", "")], "E.M. Wilson"),
        ([("Carl Norman & Co.", "")], "Carl Norman & Co."),
        ([("Smith, John, the Younger", "")], "Smith, John, the Younger"),
        ([("Unknown", ""), ("Grant, Duncan", "")], "Duncan Grant"),
        ([("Unknown", "")], None),
        ([("Constable, John (RA)", "After")], "after John Constable"),
        ([("Constable, John (RA)", "Attributed to")], "Attributed to John Constable"),
    ],
)
def test_the_maker_is_the_vas_in_reading_order_with_its_note(makers, artist):
    def made(answer):
        answer["record"]["artistMakerPerson"] = [
            {"name": {"text": name, "id": "A1"}, "association": {"text": "artist", "id": "AAT1"}, "note": note}
            for name, note in makers
        ]

    (image,) = a_finder(pages(WEB_PAGE), records={SALISBURY: changed(RECORDS[SALISBURY], made)}).find_images(
        ImageQuery(title="x", qid=SALISBURY_ITEM)
    )

    assert image.artist == artist


def test_an_organisation_is_the_maker_where_no_person_is_named():
    def firm(answer):
        answer["record"]["artistMakerPerson"] = []
        answer["record"]["artistMakerOrganisations"] = [
            {"name": {"text": "Carl Norman & Co.", "id": "A2"}, "association": {"text": "photographer", "id": "AAT2"}, "note": ""}
        ]

    (image,) = a_finder(pages(WEB_PAGE), records={SALISBURY: changed(RECORDS[SALISBURY], firm)}).find_images(
        ImageQuery(title="x", qid=SALISBURY_ITEM)
    )

    assert image.artist == "Carl Norman & Co."


def test_an_untitled_object_is_reported_with_no_title_never_one_made_up():
    def untitled(answer):
        answer["record"]["titles"] = []

    (image,) = a_finder(pages(WEB_PAGE), records={SALISBURY: changed(RECORDS[SALISBURY], untitled)}).find_images(
        ImageQuery(title="x", qid=SALISBURY_ITEM)
    )

    assert image.title == ""


def test_an_original_larger_than_the_declared_cap_is_found_as_tiles():
    def large(answer):
        answer.update(width=5000, height=3884)

    infos = {SALISBURY_SERVICE: changed(INFOS[SALISBURY_SERVICE], large)}

    (image,) = a_finder(pages(WEB_PAGE), infos=infos).find_images(ImageQuery(title="x", qid=SALISBURY_ITEM))
    assert image.acquisition_method is AcquisitionMethod.DEZOOMIFY
    assert (image.estimated_width, image.estimated_height) == (5000, 3884)
    locator = a_reader(infos=infos).read(WEB_PAGE)
    assert (locator.kind, locator.url) == (LocatorKind.TILES, f"{SALISBURY_SERVICE}/info.json")


@pytest.mark.parametrize(
    "service",
    [
        "https://example.com/collections/2015HW5093/",
        "http://framemark.vam.ac.uk/collections/2015HW5093/",
        "https://framemark.vam.ac.uk.example.com/collections/2015HW5093/",
    ],
)
def test_an_image_service_named_off_the_image_server_is_not_offered_or_read(service, caplog):
    asked: list[httpx.Request] = []

    def elsewhere(answer):
        answer["meta"]["images"]["_iiif_image"] = service

    finder = a_finder(pages(WEB_PAGE), asked, records={SALISBURY: changed(RECORDS[SALISBURY], elsewhere)})

    assert finder.find_images(ImageQuery(title="x", qid=SALISBURY_ITEM)) == []
    assert [r.url.host for r in asked] == ["api.vam.ac.uk"]
    assert "vam.unexpected_object" in [getattr(r, "event", None) for r in caplog.records]


def test_an_image_service_of_another_shape_on_the_image_server_could_not_be_asked():
    def deeper(answer):
        answer["meta"]["images"]["_iiif_image"] = f"{IMAGES}2015HW5093/../../other/"

    with pytest.raises(ImageSearchFailure, match="does not read"):
        a_finder(pages(WEB_PAGE), records={SALISBURY: changed(RECORDS[SALISBURY], deeper)}).find_images(
            ImageQuery(title="x", qid=SALISBURY_ITEM)
        )


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, text="<html>This site is unavailable</html>"),
        httpx.Response(200, json=fixture("info_2009BX4005_grant_homage.json")),
        httpx.Response(404),
    ],
    ids=["not-json", "another-images-info", "missing"],
)
def test_an_image_service_answer_that_is_not_this_images_could_not_be_asked(answer):
    with pytest.raises(ImageSearchFailure):
        a_finder(pages(WEB_PAGE), infos={SALISBURY_SERVICE: answer}).find_images(ImageQuery(title="x", qid=SALISBURY_ITEM))


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(404, text="<html>Not Found</html>"),
        httpx.Response(200, json=fixture(RECORDS[HOMAGE])),
        httpx.Response(200, json={"record": fixture(RECORDS[SALISBURY])["record"]}),
        httpx.Response(200, text="<html>challenge</html>"),
        httpx.Response(503),
    ],
    ids=["unrecognised-404", "another-objects-record", "no-meta", "not-json", "unavailable"],
)
def test_a_record_answer_that_is_not_the_record_asked_for_could_not_be_asked(answer):
    with pytest.raises(ImageSearchFailure):
        a_finder(pages(WEB_PAGE), records={SALISBURY: answer}).find_images(ImageQuery(title="x", qid=SALISBURY_ITEM))


# -- previews ----------------------------------------------------------------------------


def test_a_preview_is_read_from_the_image_server_only_and_under_the_ceiling():
    asked: list[httpx.Request] = []
    preview = f"{SALISBURY_SERVICE}/full/!400,400/0/default.jpg"
    body = lambda request: httpx.Response(200, content=b"x" * 100)  # noqa: E731 -- a one-line answer
    tight = VamFinder(user_agent="t", transport=a_transport(asked, image=body), preview_max_bytes=50)

    assert tight.fetch_preview(preview) is None
    assert tight.fetch_preview("https://example.com/collections/2015HW5093/full/!400,400/0/default.jpg") is None
    assert [str(r.url) for r in asked] == [preview]
    roomy = VamFinder(user_agent="t", transport=a_transport(image=body))
    assert roomy.fetch_preview(preview) == b"x" * 100


# -- reading -----------------------------------------------------------------------------


@pytest.mark.parametrize("url", [record_url(SALISBURY), WEB_PAGE, "https://collections.vam.ac.uk/item/O56227/salisbury/"])
def test_the_reader_reads_a_record_or_a_page_to_one_request_for_the_original(url):
    asked: list[httpx.Request] = []

    locator = a_reader(asked).read(url)

    assert (locator.kind, locator.url) == (LocatorKind.DIRECT, f"{SALISBURY_SERVICE}/full/full/0/default.jpg")
    assert [str(r.url) for r in asked] == [record_url(SALISBURY), f"{SALISBURY_SERVICE}/info.json"]


def test_the_reader_says_none_for_an_object_with_no_image_and_one_the_va_does_not_have():
    gone = httpx.Response(404, json=fixture("record_not_found.json"))

    assert a_reader().read(record_url(RAINBOW)).kind is LocatorKind.NONE
    assert a_reader(records={SALISBURY: gone}).read(record_url(SALISBURY)).kind is LocatorKind.NONE


def test_the_reader_refuses_a_url_it_does_not_claim_and_never_asks_for_it():
    asked: list[httpx.Request] = []
    with pytest.raises(ImageSearchFailure, match="not a V&A"):
        a_reader(asked).read("https://example.com/item/O56227")
    assert asked == []


def test_the_reader_refuses_an_image_service_off_the_image_server():
    def elsewhere(answer):
        answer["meta"]["images"]["_iiif_image"] = "https://example.com/collections/2015HW5093/"

    with pytest.raises(ImageSearchFailure, match="off its image server"):
        a_reader(records={SALISBURY: changed(RECORDS[SALISBURY], elsewhere)}).read(record_url(SALISBURY))


# -- the label ---------------------------------------------------------------------------


def test_the_label_tells_a_record_as_a_fetch_and_the_search_as_a_search_and_nothing_else():
    assert tells(OutgoingRequest(method="GET", url=record_url(SALISBURY))) == TellFetch(audience="world")
    searched = tells(OutgoingRequest(method="GET", url="https://api.vam.ac.uk/v2/objects/search?q=Salisbury&q_actor=Constable"))
    assert isinstance(searched, TellSearch)
    assert searched.query_param == "q"
    hits = searched.results(fixture("search_constable_salisbury.json"))
    assert [hit.url if hit else None for hit in hits][:2] == [record_url(SALISBURY), record_url("O82677")]
    chalice = hits[4]
    assert chalice is not None, "the chalice is a result"
    assert chalice.title is None, "the chalice has no title"
    for untold in (
        f"{SALISBURY_SERVICE}/info.json",
        f"{SALISBURY_SERVICE}/full/full/0/default.jpg",
        f"{record_url(SALISBURY)}?response_format=csv",
        WEB_PAGE,
        "https://api.vam.ac.uk/v2/objects/clusters/object_type/search?images_exist=1",
    ):
        assert tells(OutgoingRequest(method="GET", url=untold)) is None, untold
    assert tells(OutgoingRequest(method="POST", url=record_url(SALISBURY))) is None


# -- the factory -------------------------------------------------------------------------


def test_the_factory_wires_the_deployments_registry_agent_and_preview_ceiling(monkeypatch):
    """Through the plugin's own factory, with values no default carries."""
    asked: list[httpx.Request] = []
    real = vam._client
    body = lambda request: httpx.Response(200, content=b"x" * 100)  # noqa: E731 -- a one-line answer
    monkeypatch.setattr(vam, "_client", lambda transport: real(transport or a_transport(asked, image=body)))
    registry = pages(WEB_PAGE)
    preview = f"{SALISBURY_SERVICE}/full/!400,400/0/default.jpg"

    parts = PLUGIN.create(SourceContext(environ={}, user_agent="deployment/7", preview_max_bytes=50, registry=registry))
    (image,) = parts.finder.find_images(ImageQuery(title="x", qid=SALISBURY_ITEM))

    assert image.url == WEB_PAGE
    assert registry.pages_asked == [SALISBURY_ITEM]
    assert {r.headers["User-Agent"] for r in asked} == {"deployment/7"}
    assert parts.finder.fetch_preview(preview) is None
    roomy = PLUGIN.create(SourceContext(environ={}, user_agent="t", preview_max_bytes=1000, registry=None))
    assert roomy.finder.fetch_preview(preview) == b"x" * 100


def test_the_plugin_never_declines_and_searches_without_a_registry():
    for registry in (None, FakeRegistry()):
        parts = PLUGIN.create(SourceContext(environ={}, user_agent="t", preview_max_bytes=1, registry=registry))
        assert isinstance(parts, SourceParts)
        assert parts.finder is not None
        assert parts.finder.provider == "vam"
        assert parts.reader is not None
    assert PLUGIN.claims is claims
    assert PLUGIN.tells is tells


# -- what the record says of the work --------------------------------------------------------


def sized(*parts: tuple[str, str, str]):
    """The record's measurements: each a dimension, a value in centimetres, and what the V&A says it is of."""
    return lambda answer: answer["record"].update(
        dimensions=[{"dimension": name, "value": value, "unit": "cm", "part": part} for name, value, part in parts]
    )


@pytest.mark.parametrize(
    ("parts", "size"),
    [
        (
            [("Height", "87.6", ""), ("Width", "111.8", ""), ("Height", "110", "frame"), ("Width", "135", "frame")],
            "87.6 × 111.8 cm",
        ),
        ([("Height", "25.1", "estimate"), ("Width", "30.2", "estimate"), ("Height", "45", "frame")], None),
    ],
    ids=["own-and-frame", "an-estimate"],
)
def test_the_image_carries_what_its_record_says_of_the_work(parts, size):
    """No description, whose licence the V&A does not state, and no size it calls an estimate."""
    records = {"O56227": changed(RECORDS["O56227"], sized(*parts))}

    (image,) = a_finder(pages(WEB_PAGE), records=records).find_images(ImageQuery(title="Salisbury", qid=SALISBURY_ITEM))

    assert image.facts == RecordFacts(date="1823", medium="oil on canvas", dimensions=size)
