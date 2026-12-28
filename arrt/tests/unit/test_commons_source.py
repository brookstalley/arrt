"""Commons as an image source, driven through the real client against recorded answers.

Every file under `tests/fixtures/commons/` is an answer Commons gave, on
2026-10-02 or, for the reproductions of a work (P6243), on 2026-12-22
(`wikidata-findings.md` § Commons), so a parser written from its own
assumptions cannot pass here. Two of the 2026-12-22 requests asked for several
files at once; `still_life_3840.json`, `cardiff_3840.json`, `still_life_960.json`
and `cardiff_960.json` are those answers cut to the pages of one work, each page
as Commons sent it.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest
from fakes import FakeFinder, FakeRegistry, an_image

from arrt.config import DEFAULT_QUALITY_MINIMUM_PX
from arrt.library.discovery import images
from arrt.library.discovery.images import ImageQuery, ImageQueryUnanswerable, ImageSearchFailure
from arrt.library.discovery.phase_two import PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.registry import CommonsFile, ItemId, RegistryCreator, RegistryText, RegistryWork
from arrt.library.services.quality import QualityProfile
from arrt.library.sources.commons import DOWNLOAD_WIDTH, PREVIEW_WIDTH, REPRODUCTIONS_ASKED, CommonsFinder
from arrt.persistence.records import AcquisitionMethod, RightsStatus

FIXTURES = Path(__file__).parent.parent / "fixtures" / "commons"

STARRY = "Van Gogh - Starry Night - Google Art Project.jpg"
DELAUNAY = (
    "Robert Delaunay, 1912, Les Fenêtres simultanée sur la ville (Simultaneous Windows on the City), "
    "40 x 46 cm, Kunsthalle Hamburg.jpg"
)
LICENSED = "020B-020A Macau Light Rapid Transit Taipa Line compartment 06-06-2024.jpg"
SVG = "Commons-logo.svg"
#: Still Life with a Parrot (Q28065502): its image (P18), which Commons also marks
#: as a reproduction of it (P6243), and a photograph marked the same way.
STILL_LIFE = "Robert Delaunay Nature morte au perroquet.jpg"
STILL_LIFE_PHOTO = "Robert Delaunay, Nature morte au perroquet.jpg"
#: L'Équipe de Cardiff (Q3205427): an image, and no file marked as its reproduction.
CARDIFF = "Robert Delaunay, 1913, L'Équipe de Cardiff, oil on canvas, 326 × 208 cm, Musée d'Art Moderne de la ville de Paris.jpg"

#: Which recorded answer stands for which file and rendering width.
ANSWERS = {
    (STARRY, DOWNLOAD_WIDTH): "starry_night_3840.json",
    (STARRY, PREVIEW_WIDTH): "starry_night_960.json",
    (DELAUNAY, DOWNLOAD_WIDTH): "delaunay_3840.json",
    (LICENSED, DOWNLOAD_WIDTH): "cc_by_sa_3840.json",
    (SVG, DOWNLOAD_WIDTH): "svg_3840.json",
    (STILL_LIFE, DOWNLOAD_WIDTH): "still_life_3840.json",
    (CARDIFF, DOWNLOAD_WIDTH): "cardiff_3840.json",
    (CARDIFF, PREVIEW_WIDTH): "cardiff_960.json",
}

#: Answers to one request naming several files, by the names in the order asked.
BATCHES = {((STILL_LIFE, STILL_LIFE_PHOTO), PREVIEW_WIDTH): "still_life_960.json"}

#: Commons' answer to the search for the files marked as each item's reproduction
#: (P6243). `p6243_none.json` is the bare answer it gave for Q3205427, which no
#: file is marked as representing, and stands for every item below that has none.
SEARCHES = {
    "Q28065502": "p6243_still_life_3840.json",
    "Q3205427": "p6243_none.json",
    "Q45585": "p6243_none.json",
    "Q19861807": "p6243_none.json",
    "Q1": "p6243_none.json",
}


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def recorded(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    if "gsrsearch" in params:
        # Only the search the source is built to make has an answer here.
        assert (params["generator"], params["gsrnamespace"], params["iiurlwidth"]) == ("search", "6", str(DOWNLOAD_WIDTH))
        return httpx.Response(200, json=_fixture(SEARCHES[params["gsrsearch"].removeprefix("haswbstatement:P6243=")]))
    names = tuple(title.removeprefix("File:") for title in params["titles"].split("|"))
    width = int(params["iiurlwidth"])
    if (names, width) in BATCHES:
        return httpx.Response(200, json=_fixture(BATCHES[(names, width)]))
    (name,) = names
    return httpx.Response(200, json=_fixture(ANSWERS.get((name, width), "missing.json")))


def a_work(qid: str, file: str | None, *, title: str = "The Starry Night", creator: str = "Vincent van Gogh") -> RegistryWork:
    return RegistryWork(
        qid=ItemId(qid),
        title=RegistryText(title),
        sitelinks=100,
        image=None if file is None else CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(file)}"),
        creators=(RegistryCreator(qid=ItemId("Q5582"), name=RegistryText(creator)),),
    )


def a_source(registry: FakeRegistry, handler=recorded, *, asked: list | None = None) -> CommonsFinder:
    def recording(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request)
        return handler(request)

    return CommonsFinder(
        registry=registry,
        user_agent="arrt-tests/0",
        client=httpx.Client(transport=httpx.MockTransport(recording), follow_redirects=False),
    )


def find(registry: FakeRegistry, qid: str = "Q45585", **kwargs):
    return a_source(registry, **kwargs).find_images(ImageQuery(title="The Starry Night", qid=ItemId(qid)))


@pytest.mark.parametrize(
    ("header", "wait"),
    [
        ("120", timedelta(minutes=2)),
        (" 5 ", timedelta(seconds=5)),
        ("Thu, 24 Dec 2026 12:30:00 GMT", timedelta(minutes=30)),
        ("9" * 30, timedelta(days=30)),
        ("0", None),
        ("Thu, 24 Dec 2026 11:00:00 GMT", None),
        ("-5", None),
        ("soon", None),
        (None, None),
    ],
)
def test_when_commons_refuses_it_says_how_long_to_leave_it(monkeypatch, header, wait):
    monkeypatch.setattr(images.ambient, "now", lambda: datetime(2026, 12, 24, 12, 0, tzinfo=UTC))
    headers = {} if header is None else {"Retry-After": header}

    with pytest.raises(ImageSearchFailure, match="HTTP 429") as failure:
        find(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}), handler=lambda _: httpx.Response(429, headers=headers))

    assert failure.value.retry_after == wait


def test_a_file_too_large_to_fetch_whole_is_offered_as_its_widest_rendering():
    (image,) = find(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}))

    assert image.provider == "commons"
    assert image.acquisition_method is AcquisitionMethod.DIRECT_HTTP
    assert image.url == (
        "https://thumb.wikimedia.org/wikipedia/commons/thumb/e/ea/"
        "Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg/3840px-Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg"
    )
    assert (image.estimated_width, image.estimated_height) == (3840, 3041)
    assert image.preview_url.endswith("/960px-Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg")
    assert (image.title, image.artist) == ("The Starry Night", "Vincent van Gogh")
    assert image.rights_status is RightsStatus.PUBLIC_DOMAIN


def test_a_file_no_wider_than_a_rendering_is_offered_whole_at_its_own_size():
    """Commons reports a 3840 rendering of a 1,229 px file, and serves the original for it."""
    (image,) = find(FakeRegistry(works={"Q19861807": a_work("Q19861807", DELAUNAY)}), qid="Q19861807")

    assert image.url.startswith("https://upload.wikimedia.org/wikipedia/commons/")
    assert "?" not in image.url, "Commons' tracking parameters are not part of the file's address"
    assert (image.estimated_width, image.estimated_height) == (1229, 1335)


def test_a_licensed_file_is_recorded_as_in_copyright():
    (image,) = find(FakeRegistry(works={"Q1": a_work("Q1", LICENSED)}), qid="Q1")

    assert image.rights_status is RightsStatus.IN_COPYRIGHT


def test_a_file_whose_size_commons_does_not_give_carries_no_size():
    def sizeless(request: httpx.Request) -> httpx.Response:
        answer = recorded(request).json()
        if "query" in answer:
            info = answer["query"]["pages"][0]["imageinfo"][0]
            del info["width"], info["height"]
        return httpx.Response(200, json=answer)

    (image,) = find(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}), handler=sizeless)

    assert (image.estimated_width, image.estimated_height) == (None, None)


@pytest.mark.parametrize(
    "works",
    [
        pytest.param({}, id="an item the registry does not have"),
        pytest.param({"Q45585": a_work("Q45585", None)}, id="an item with no image"),
        pytest.param({"Q45585": a_work("Q45585", "No such file anywhere 7f3a.jpg")}, id="a file Commons does not have"),
        pytest.param({"Q45585": a_work("Q45585", SVG)}, id="a file that is not a raster image"),
    ],
)
def test_nothing_to_offer_is_an_empty_answer(works):
    assert find(FakeRegistry(works=works)) == ()


def test_a_query_without_an_item_is_one_commons_cannot_answer_and_asks_nobody():
    """Not "holds nothing": nothing was looked up, so the source says it cannot answer."""
    registry = FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)})
    asked: list = []

    with pytest.raises(ImageQueryUnanswerable):
        a_source(registry, asked=asked).find_images(ImageQuery(title="The Starry Night"))
    assert (registry.works_asked, asked) == ([], [])


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(lambda request: httpx.Response(503, text="unwell"), id="a server error"),
        pytest.param(
            lambda request: httpx.Response(301, headers={"Location": "http://127.0.0.1/"}), id="a redirect, not followed"
        ),
        pytest.param(lambda request: httpx.Response(200, text="<html>"), id="an answer that is not JSON"),
        pytest.param(
            lambda request: httpx.Response(302, json=recorded(request).json(), headers={"Location": "https://elsewhere/"}),
            id="a redirect carrying an answer that parses",
        ),
        # Constructed: a query whose page list is empty is no page for the file asked about.
        pytest.param(
            lambda request: httpx.Response(200, json={"batchcomplete": True, "query": {"pages": []}}), id="no page at all"
        ),
    ],
)
def test_a_commons_that_cannot_be_asked_raises_rather_than_answering_empty(answer):
    with pytest.raises(ImageSearchFailure):
        find(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}), handler=answer)


@pytest.mark.parametrize(
    "page",
    [
        pytest.param({"title": "File:Starry.jpg"}, id="a page with no imageinfo and no missing flag"),
        pytest.param({"title": "File:Starry.jpg", "imageinfo": []}, id="an empty imageinfo"),
        pytest.param({"title": "File:Starry.jpg", "imageinfo": ["not a record"]}, id="an imageinfo that is not a record"),
        pytest.param("not a record", id="a page that is not a record"),
    ],
)
def test_a_page_commons_does_not_describe_could_not_be_asked_rather_than_holds_nothing(page):
    """Only Commons' own `missing` says it has no such file. A page record in any
    other unexpected shape is a page this source does not recognise, which the
    corpus rules "could not be asked", never "holds nothing" (`procurement-corpus.md`
    § Gaps, 5): read as empty, it would report a work absent because the answer
    changed shape."""

    def unrecognised(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"batchcomplete": True, "query": {"pages": [page]}})

    with pytest.raises(ImageSearchFailure):
        find(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}), handler=unrecognised)


def test_a_registry_that_cannot_be_asked_raises_rather_than_answering_empty():
    with pytest.raises(ImageSearchFailure):
        find(FakeRegistry(failing=True))


def test_a_preview_is_read_against_its_ceiling():
    source = CommonsFinder(
        registry=FakeRegistry(),
        user_agent="arrt-tests/0",
        preview_max_bytes=10,
        client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * 11))),
    )

    assert source.fetch_preview("https://thumb.wikimedia.org/p.jpg") is None


def test_a_preview_at_the_ceiling_arrives_whole_from_several_chunks():
    body = [b"a" * 4, b"b" * 4, b"c" * 2]

    def chunked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=_Chunks(body))

    source = CommonsFinder(
        registry=FakeRegistry(),
        user_agent="arrt-tests/0",
        preview_max_bytes=10,
        client=httpx.Client(transport=httpx.MockTransport(chunked)),
    )

    assert source.fetch_preview("https://thumb.wikimedia.org/p.jpg") == b"aaaabbbbcc"


def test_a_preview_whose_transport_fails_is_absent_rather_than_raised():
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection reset", request=request)

    assert a_source(FakeRegistry(), handler=broken).fetch_preview("https://thumb.wikimedia.org/p.jpg") is None


def test_a_preview_rendering_commons_cannot_describe_leaves_the_image_found():
    """Only the 960 px question fails; the image is still offered, without a preview."""

    def preview_fails(request: httpx.Request) -> httpx.Response:
        if request.url.params["iiurlwidth"] == str(PREVIEW_WIDTH):
            return httpx.Response(503, text="unwell")
        return recorded(request)

    (image,) = find(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}), handler=preview_fails)

    assert (image.estimated_width, image.preview_url) == (DOWNLOAD_WIDTH, None)


def test_a_file_too_large_to_fetch_with_no_rendering_offered_raises():
    def no_rendering(request: httpx.Request) -> httpx.Response:
        answer = recorded(request).json()
        if "query" in answer:
            del answer["query"]["pages"][0]["imageinfo"][0]["thumburl"]
        return httpx.Response(200, json=answer)

    with pytest.raises(ImageSearchFailure, match="rendering"):
        find(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}), handler=no_rendering)


class _Chunks(httpx.SyncByteStream):
    """A body served in the pieces given, so a reader that keeps only the last piece shows."""

    def __init__(self, pieces: list[bytes]) -> None:
        self._pieces = pieces

    def __iter__(self):
        yield from self._pieces


def test_a_preview_that_is_not_served_is_absent():
    source = a_source(FakeRegistry(), handler=lambda request: httpx.Response(404))

    assert source.fetch_preview("https://thumb.wikimedia.org/p.jpg") is None


# -- the files Commons marks as a work's reproductions (P6243) ---------------------


def still_life(file: str | None = STILL_LIFE) -> FakeRegistry:
    work = a_work("Q28065502", file, title="Still Life with a Parrot", creator="Robert Delaunay")
    return FakeRegistry(works={"Q28065502": work})


def test_each_file_marked_as_the_works_reproduction_is_offered_once_after_its_image():
    """Two files are marked as the work's; one is its image, which is offered first and only once."""
    asked: list = []
    images = a_source(still_life(), asked=asked).find_images(
        ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502"))
    )

    assert [(image.estimated_width, image.estimated_height) for image in images] == [(812, 1024), (3648, 2736)]
    assert [image.url for image in images] == [
        "https://upload.wikimedia.org/wikipedia/commons/b/b4/Robert_Delaunay_Nature_morte_au_perroquet.jpg",
        "https://upload.wikimedia.org/wikipedia/commons/2/21/Robert_Delaunay%2C_Nature_morte_au_perroquet.jpg",
    ]
    assert [image.rights_status for image in images] == [RightsStatus.PUBLIC_DOMAIN, RightsStatus.IN_COPYRIGHT]
    assert [image.preview_url for image in images] == [
        "https://upload.wikimedia.org/wikipedia/commons/b/b4/Robert_Delaunay_Nature_morte_au_perroquet.jpg",
        (
            "https://thumb.wikimedia.org/wikipedia/commons/thumb/2/21/Robert_Delaunay%2C_Nature_morte_au_perroquet.jpg/"
            "960px-Robert_Delaunay%2C_Nature_morte_au_perroquet.jpg"
        ),
    ]
    assert {(image.title, image.artist, image.from_registry) for image in images} == {
        ("Still Life with a Parrot", "Robert Delaunay", True)
    }
    assert len(asked) == 3, "the image, the search, and one request for every preview"


def test_a_work_commons_marks_no_reproduction_of_offers_its_image_alone():
    registry = FakeRegistry(works={"Q3205427": a_work("Q3205427", CARDIFF, title="L'Équipe de Cardiff")})

    (image,) = a_source(registry).find_images(ImageQuery(title="L'Équipe de Cardiff", qid=ItemId("Q3205427")))

    assert (image.estimated_width, image.estimated_height, image.from_registry) == (2593, 4059, True)
    assert image.preview_url is not None
    assert "960px-" in image.preview_url


def test_an_item_with_no_image_still_offers_the_files_marked_as_its_reproductions_in_commons_order():
    """Commons lists the search's pages out of rank; `index` is the rank, and it is the order offered."""
    images = a_source(still_life(file=None)).find_images(ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502")))

    assert [image.estimated_width for image in images] == [812, 3648]


def test_a_reproduction_the_search_names_but_commons_lacks_is_passed_over_and_the_rest_stand():
    """The recorded search answer, its photograph's page edited by hand to `missing`, as a file deleted after indexing reads."""
    answer = _fixture("p6243_still_life_3840.json")
    for page in answer["query"]["pages"]:
        if page["title"] == f"File:{STILL_LIFE_PHOTO}":
            page.pop("imageinfo")
            page["missing"] = True

    def one_missing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answer) if "gsrsearch" in request.url.params else recorded(request)

    images = a_source(still_life(file=None), handler=one_missing).find_images(
        ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502"))
    )

    assert [image.url for image in images] == [
        "https://upload.wikimedia.org/wikipedia/commons/b/b4/Robert_Delaunay_Nature_morte_au_perroquet.jpg"
    ]


def test_a_search_rank_that_is_not_a_number_leaves_the_pages_in_the_order_commons_listed_them():
    """The recorded search answer with each `index` edited by hand into a string, which ranks nothing."""
    answer = _fixture("p6243_still_life_3840.json")
    for page in answer["query"]["pages"]:
        page["index"] = str(page["index"])

    def unranked(request: httpx.Request) -> httpx.Response:
        if "gsrsearch" in request.url.params:
            return httpx.Response(200, json=answer)
        # The previews are asked in the order offered, the recorded batch's reversed; its pages answer by title.
        return httpx.Response(200, json=_fixture(BATCHES[((STILL_LIFE, STILL_LIFE_PHOTO), PREVIEW_WIDTH)]))

    images = a_source(still_life(file=None), handler=unranked).find_images(
        ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502"))
    )

    assert [image.estimated_width for image in images] == [3648, 812]


def test_a_reproduction_commons_gives_no_address_for_is_passed_over():
    """The recorded search answer with the photograph's `url` removed by hand; the work's image still stands."""
    answer = _fixture("p6243_still_life_3840.json")
    for page in answer["query"]["pages"]:
        if page["title"] == f"File:{STILL_LIFE_PHOTO}":
            del page["imageinfo"][0]["url"]

    def addressless(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answer) if "gsrsearch" in request.url.params else recorded(request)

    images = a_source(still_life(file=None), handler=addressless).find_images(
        ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502"))
    )

    assert [image.estimated_width for image in images] == [812]


def test_an_item_crediting_several_creators_is_offered_under_its_first():
    """Constructed: the Still Life item given a second creator after Delaunay; the identity check compares the first."""
    work = a_work("Q28065502", STILL_LIFE, title="Still Life with a Parrot", creator="Robert Delaunay")
    work = RegistryWork(
        qid=work.qid,
        title=work.title,
        sitelinks=work.sitelinks,
        image=work.image,
        creators=(*work.creators, RegistryCreator(qid=ItemId("Q123"), name=RegistryText("Sonia Delaunay"))),
    )

    images = a_source(FakeRegistry(works={"Q28065502": work})).find_images(
        ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502"))
    )

    assert {image.artist for image in images} == {"Robert Delaunay"}


def test_an_item_with_nothing_to_offer_asks_for_no_preview():
    """A vector image and no reproduction: the image and the search are asked, and no preview of nothing."""
    asked: list = []

    assert find(FakeRegistry(works={"Q45585": a_work("Q45585", SVG)}), asked=asked) == ()
    assert len(asked) == 2


def test_the_search_is_for_the_items_statement_among_files_and_bounded():
    asked: list = []

    a_source(still_life(), asked=asked).find_images(ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502")))

    (search,) = [request for request in asked if "gsrsearch" in request.url.params]
    assert search.url.params["gsrsearch"] == "haswbstatement:P6243=Q28065502"
    assert search.url.params["gsrnamespace"] == "6"
    assert search.url.params["gsrlimit"] == str(REPRODUCTIONS_ASKED) == "10"


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(httpx.Response(503, text="unwell"), id="a server error"),
        pytest.param(httpx.Response(200, json={"error": {"code": "srsearch-error"}}), id="an error answer"),
        pytest.param(httpx.Response(200, json={"batchcomplete": True, "query": {}}), id="a query with no pages"),
        # Constructed: neither a `query` nor the bare `batchcomplete` that says nothing matched.
        pytest.param(httpx.Response(200, json={"warnings": {"main": {"*": "x"}}}), id="no query and no batchcomplete"),
    ],
)
def test_a_search_for_reproductions_that_cannot_be_asked_is_could_not_be_asked_and_not_the_image_alone(answer):
    """The answer would be incomplete, and a work offered only its image would look settled."""

    def search_fails(request: httpx.Request) -> httpx.Response:
        return answer if "gsrsearch" in request.url.params else recorded(request)

    with pytest.raises(ImageSearchFailure):
        a_source(still_life(), handler=search_fails).find_images(
            ImageQuery(title="Still Life with a Parrot", qid=ItemId("Q28065502"))
        )


def test_an_offered_reproduction_is_judged_with_the_image_and_says_no_museum_record_was_compared():
    engine = PhaseTwoEngine(ImageSourcePool([a_source(still_life())]), profile=PROFILE)

    resolution = engine.resolve(ImageQuery(title="Still Life with a Parrot", artist="Robert Delaunay", qid=ItemId("Q28065502")))

    assert len(resolution.instances) == 2
    for entry in resolution.instances:
        assert "Wikidata's item for this work is 'Still Life with a Parrot' by Robert Delaunay" in entry.rationale
        assert "no museum record was compared" in entry.rationale
        assert "holds this as" not in entry.rationale


# -- beside another source --------------------------------------------------------


#: The engine tests' 42" geometry.
PROFILE = QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX)


@pytest.mark.parametrize(
    ("museum_size", "winner"),
    [
        pytest.param((2000, 1584), "commons", id="a smaller museum scan loses to the Commons rendering"),
        pytest.param((8000, 6335), "artic", id="a larger museum scan beats the Commons rendering"),
    ],
)
def test_phase_two_picks_the_better_image_whichever_source_found_it(museum_size, winner):
    """Asked for one item, both sources answer, and resolution decides; neither source is preferred outright."""
    commons = a_source(FakeRegistry(works={"Q45585": a_work("Q45585", STARRY)}))
    museum = FakeFinder(
        holdings={
            "The Starry Night": (
                an_image("The Starry Night", artist="Vincent van Gogh", width=museum_size[0], height=museum_size[1]),
            )
        }
    )
    engine = PhaseTwoEngine(ImageSourcePool([commons, museum]), profile=PROFILE)

    resolution = engine.resolve(ImageQuery(title="The Starry Night", artist="Vincent van Gogh", qid=ItemId("Q45585")))

    assert next(entry.found.provider for entry in resolution.instances) == winner
    assert {entry.found.provider for entry in resolution.instances} == {"commons", "artic"}


def test_the_default_client_follows_no_redirect():
    """Every other test passes its own client, so only this one holds the default.

    The metadata endpoint is asked with no redirect followed, as the registry is,
    and image URLs are fetched later by the acquisition path's checked transport.
    """
    source = CommonsFinder(registry=FakeRegistry(), user_agent="arrt-tests/0")

    assert source._http.follow_redirects is False
