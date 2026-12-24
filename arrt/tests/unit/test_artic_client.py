"""The client reads what the Art Institute actually sends.

Every fixture here is a response shape **measured** against the real API
(`.prawduct/artifacts/artic-api-findings.md`), not one invented to match the
parser. That is the whole value: a fixture written from the parser's assumptions
would pass forever while the client mis-read the live collection from its first
call.

Driven through `httpx.MockTransport`, so the code under test is the real client
with its real request-building — only the socket is replaced.
"""

import json
from pathlib import Path

import httpx
import pytest

from arrt.config import DEFAULT_QUALITY_MINIMUM_PX
from arrt.library.discovery.images import ImageQuery, ImageSearchFailure
from arrt.library.discovery.phase_two import CONFIDENT, UNATTRIBUTED_RECORD, PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.services.quality import QualityProfile
from arrt.library.sources.artic import PROVIDER, ArticFinder, ArticReader
from arrt.library.sources.reading import FetchLocator, JpegTiles, LocatorKind
from arrt.persistence.records import AcquisitionMethod, RecordFacts, RightsStatus, SourceClass, TextCredit

USER_AGENT = "arrt (test@example.org)"

#: The real record for artwork 6565, field for field as the API returned it. The
#: dimensions on `thumbnail` are the master's — verified equal to the IIIF
#: `info.json` for the same `image_id` — which is why no second request is made
#: to learn how big the picture is.
AMERICAN_GOTHIC = {
    "_score": 196.23375,
    "id": 6565,
    "api_link": "https://api.artic.edu/api/v1/artworks/6565",
    "title": "American Gothic",
    "thumbnail": {"lqip": "data:image/gif;base64,R0lGOD", "width": 6949, "height": 8400, "alt_text": "Painting of…"},
    "date_display": "1930",
    "artist_display": "Grant Wood (American, 1891–1942)",
    "artist_title": "Grant Wood",
    "image_id": "b272df73-a965-ac37-4172-be4e99483637",
    "is_public_domain": False,
}

#: The same title by a different painter, which the live collection really does
#: hold. It is the reason an artist disagreement has to disqualify rather than
#: merely deduct.
AMERICAN_GOTHIC_BY_LAYTON = {
    "_score": 87.8095,
    "id": 223426,
    "api_link": "https://api.artic.edu/api/v1/artworks/223426",
    "title": "American Gothic",
    "thumbnail": {"lqip": "data:image/gif;base64,R0lGOD", "width": 2380, "height": 3000, "alt_text": "A work made of…"},
    "date_display": "1978",
    "artist_title": "Elizabeth Layton",
    "image_id": "ce38cdf4-1c94-d143-c726-d8dc22e360ec",
    "is_public_domain": True,
}

#: What a query for a work the museum does not hold actually returns: real works,
#: real artists, comfortable scores, and not one of them the painting asked for.
NEAR_MISSES = [
    {
        "_score": 110.56,
        "id": 99790,
        "api_link": "https://api.artic.edu/api/v1/artworks/99790",
        "title": "Ann-In Memory",
        "artist_title": "Joseph Cornell",
        "thumbnail": {"width": 1949, "height": 2250},
        "image_id": "aaaaaaaa-0000-0000-0000-000000000001",
        "is_public_domain": False,
    },
    {
        "_score": 91.24,
        "id": 199002,
        "api_link": "https://api.artic.edu/api/v1/artworks/199002",
        "title": "In Memory of My Father",
        "artist_title": "Sylvia Plimack Mangold",
        "thumbnail": {"width": 6221, "height": 2595},
        "image_id": "aaaaaaaa-0000-0000-0000-000000000002",
        "is_public_domain": True,
    },
]

#: A garbage query does not return an empty list — it returns the collection at
#: score zero, with `pagination.total` reporting the collection size regardless.
ZERO_SCORED = {
    "_score": 0.0,
    "id": 11,
    "api_link": "https://api.artic.edu/api/v1/artworks/11",
    "title": "Self-Portrait",
    "artist_title": "Some Painter",
    "thumbnail": {"width": 2000, "height": 2500},
    "image_id": "aaaaaaaa-0000-0000-0000-000000000003",
    "is_public_domain": True,
}


def _body(*records):
    return {
        "preference": None,
        "pagination": {"total": 132630, "limit": 10, "offset": 0, "total_pages": 13263, "current_page": 1},
        "data": list(records),
        "info": {"license_text": "…", "license_links": ["…"], "version": "1.14"},
        "config": {"iiif_url": "https://www.artic.edu/iiif/2", "website_url": "http://www.artic.edu"},
    }


def _reader(handler) -> ArticReader:
    return ArticReader(user_agent=USER_AGENT, client=httpx.Client(transport=httpx.MockTransport(handler)))


def _client(handler, *, preview_max_bytes: int | None = None) -> ArticFinder:
    ceiling = {} if preview_max_bytes is None else {"preview_max_bytes": preview_max_bytes}
    return ArticFinder(user_agent=USER_AGENT, client=httpx.Client(transport=httpx.MockTransport(handler)), **ceiling)


def _serving(*records, capture: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if capture is not None:
            capture.append(request)
        return httpx.Response(200, json=_body(*records))

    return handler


def test_a_search_result_becomes_an_instance_carrying_the_masters_dimensions():
    """The size the wall gets is read from the search response, not a second call."""
    found = _client(_serving(AMERICAN_GOTHIC)).find_images(ImageQuery(title="American Gothic", artist="Grant Wood"))

    assert len(found) == 1
    instance = found[0]
    assert instance.title == "American Gothic"
    assert instance.artist == "Grant Wood"
    assert instance.provider == PROVIDER
    assert instance.source_class is SourceClass.INSTITUTIONAL
    # Tiles, because every simple size request is capped at 843 pixels wide.
    assert instance.acquisition_method is AcquisitionMethod.DEZOOMIFY
    assert (instance.estimated_width, instance.estimated_height) == (6949, 8400)
    assert instance.url == "https://api.artic.edu/api/v1/artworks/6565"


def test_the_preview_url_is_built_at_the_only_size_the_service_serves():
    """843 is not a tuning knob: every other size redirects here and returns identical bytes."""
    found = _client(_serving(AMERICAN_GOTHIC)).find_images(ImageQuery(title="American Gothic"))

    assert found[0].preview_url == ("https://www.artic.edu/iiif/2/b272df73-a965-ac37-4172-be4e99483637/full/843,/0/default.jpg")


def test_the_iiif_path_is_read_from_the_response_rather_than_hardcoded():
    """Every measured response carries `config.iiif_url`, so a path move needs no release here."""
    moved = _body(AMERICAN_GOTHIC)
    moved["config"]["iiif_url"] = "https://www.artic.edu/iiif/3"

    found = _client(lambda request: httpx.Response(200, json=moved)).find_images(ImageQuery(title="American Gothic"))

    assert found[0].preview_url.startswith("https://www.artic.edu/iiif/3/")


@pytest.mark.parametrize(
    "advertised",
    [
        "https://images.example.org/iiif/3",
        "http://www.artic.edu/iiif/2",
        "https://www.artic.edu.evil.test/iiif/2",
        "file:///etc",
    ],
)
def test_an_unexpected_iiif_host_is_ignored_in_favour_of_the_known_one(advertised):
    """This value builds a URL the process then fetches and writes to disk.

    Read from the response so a path move needs no release; checked so a
    malformed or tampered response cannot point the fetcher somewhere else. The
    plain-HTTP case is refused for the same reason as the foreign hosts — it is
    not the endpoint this client was measured against.
    """
    redirected = _body(AMERICAN_GOTHIC)
    redirected["config"]["iiif_url"] = advertised

    found = _client(lambda request: httpx.Response(200, json=redirected)).find_images(ImageQuery(title="American Gothic"))

    assert found[0].preview_url.startswith("https://www.artic.edu/iiif/2/")


def test_a_response_with_no_config_block_still_yields_a_preview_url():
    """The fallback is for the field going absent, which is not a failure."""
    bare = _body(AMERICAN_GOTHIC)
    del bare["config"]

    found = _client(lambda request: httpx.Response(200, json=bare)).find_images(ImageQuery(title="American Gothic"))

    assert found[0].preview_url.startswith("https://www.artic.edu/iiif/2/")


def test_the_public_domain_flag_becomes_a_rights_status_that_distinguishes_false_from_absent():
    """`false` is `in_copyright`; a missing field is `unknown`. Different facts."""
    absent = {key: value for key, value in AMERICAN_GOTHIC.items() if key != "is_public_domain"}

    in_copyright = _client(_serving(AMERICAN_GOTHIC)).find_images(ImageQuery(title="American Gothic"))
    public = _client(_serving(AMERICAN_GOTHIC_BY_LAYTON)).find_images(ImageQuery(title="American Gothic"))
    unchecked = _client(_serving(absent)).find_images(ImageQuery(title="American Gothic"))

    assert in_copyright[0].rights_status is RightsStatus.IN_COPYRIGHT
    assert public[0].rights_status is RightsStatus.PUBLIC_DOMAIN
    assert unchecked[0].rights_status is RightsStatus.UNKNOWN


def test_a_zero_scored_result_is_dropped_because_it_matched_no_term():
    """The behaviour is unchanged; the reason it was worth having is not.

    Named for a garbage query, which the live API no longer scores zero — so this
    no longer guards that case and the identity comparison is what does. It is kept because the claim still holds
    on its own terms: a record matching no term cannot be the work.
    """
    found = _client(_serving(ZERO_SCORED, AMERICAN_GOTHIC)).find_images(ImageQuery(title="American Gothic"))

    assert [instance.title for instance in found] == ["American Gothic"]


@pytest.mark.parametrize(
    ("missing", "why"),
    [
        ("image_id", "the museum holds the object but publishes no image of it"),
        ("thumbnail", "nothing says how big the picture is"),
    ],
)
def test_a_record_that_cannot_become_an_instance_is_dropped(missing, why):
    """Each disqualification is a fact about the record, not a judgement about the work."""
    incomplete = {key: value for key, value in AMERICAN_GOTHIC.items() if key != missing}

    assert _client(_serving(incomplete)).find_images(ImageQuery(title="American Gothic")) == [], why


def test_a_thumbnail_without_dimensions_is_dropped_rather_than_sized_at_zero():
    """An instance recorded without dimensions is indistinguishable from one that clears the floor."""
    sizeless = {**AMERICAN_GOTHIC, "thumbnail": {"lqip": "data:image/gif;base64,R0lGOD", "alt_text": "…"}}

    assert _client(_serving(sizeless)).find_images(ImageQuery(title="American Gothic")) == []


def test_the_artist_is_kept_out_of_the_query_and_left_to_the_identity_gate():
    """The artist's tokens compete with the title's for the ten places a result has.

    This replaces a contract that said the artist "narrows" the query text, which
    the live API refuted: over eight Ellsworth Kelly paintings the museum holds,
    the title alone retrieved all eight and the title with the artist appended
    retrieved six, never doing better on any title (measured 2026-08-04). A field
    filter is not the alternative and never was — it returns nothing for a name
    the museum spells its own way. The artist still decides the outcome, above
    this seam, where a near miss is visible instead of silently unranked.
    """
    sent: list[httpx.Request] = []
    _client(_serving(AMERICAN_GOTHIC, capture=sent)).find_images(ImageQuery(title="American Gothic", artist="Grant Wood"))

    assert len(sent) == 1
    assert "q=American%20Gothic&" in str(sent[0].url)
    assert "Grant" not in str(sent[0].url)
    # Explicit rather than the default projection, which omits both of the fields
    # an instance cannot be recorded without.
    assert "image_id" in str(sent[0].url)
    assert "thumbnail" in str(sent[0].url)


def test_the_artist_still_reaches_the_judgement_that_refuses_a_near_match():
    """The half that must not be lost with the query change.

    Removing the artist from retrieval would be a quiet loosening if nothing
    downstream still applied it — the same painting under another painter would
    then be found *and* kept.
    """
    layton = {**AMERICAN_GOTHIC, "artist_title": "Elizabeth Layton"}
    profile = QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX)
    engine = PhaseTwoEngine(ImageSourcePool([_client(_serving(layton))]), profile=profile)

    assert engine.resolve(ImageQuery(title="American Gothic", artist="Grant Wood")).instances == []


# -- a record no named person made ------------------------------------------------

_ARTIC_FIXTURES = Path(__file__).parent.parent / "fixtures" / "artic"
#: The two ways the museum records a work no named person made, each recorded.
MAKERLESS = json.loads((_ARTIC_FIXTURES / "makerless_japan_111380.json").read_text())
CULTURE_AS_MAKER = json.loads((_ARTIC_FIXTURES / "culture_as_maker_moche_9090.json").read_text())


def _projecting(*records, capture: list | None = None):
    """The search as the API answers it: only the fields the request names come back.

    So a field left out of the projection is absent from the answer, as it is
    live, rather than present because the fixture holds it.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if capture is not None:
            capture.append(request)
        fields = set(request.url.params["fields"].split(","))
        return httpx.Response(200, json=_body(*({k: v for k, v in r.items() if k in fields or k == "_score"} for r in records)))

    return handler


@pytest.mark.parametrize(
    ("printed", "culture"),
    [
        # Each as the museum's API answered it for a record with no `artist_title`.
        pytest.param("Japan", "Japan", id="one line"),
        pytest.param("India\nNagapattinam, Tamil Nadu", "India", id="the place after it is not the culture"),
        pytest.param("Central Ethiopia\nEastern and Southern Africa", "Central Ethiopia", id="two lines of place"),
        # Constructed, each edited by hand from the recorded record.
        pytest.param("India \nNagapattinam, Tamil Nadu", "India", id="constructed: space before the line break"),
        pytest.param("", None, id="constructed: printed nothing"),
        pytest.param("  ", None, id="constructed: printed only spaces"),
        pytest.param(None, None, id="constructed: null"),
    ],
)
def test_a_makerless_record_carries_what_the_museum_prints_in_the_makers_place(printed, culture):
    """`artist_title` is null and `artist_display` leads with the attribution, on its first line."""
    record = {**MAKERLESS["hit"], "artist_display": printed}

    (instance,) = _client(_projecting(record)).find_images(ImageQuery(title="Seated Bodhisattva"))

    assert (instance.artist, instance.culture) == (None, culture)


def test_a_culture_the_museum_names_as_the_maker_arrives_as_the_maker():
    """The museum keeps "Moche" as an agent, so it is the record's `artist_title` and no culture is read beside it."""
    (instance,) = _client(_projecting(CULTURE_AS_MAKER["hit"])).find_images(ImageQuery(title="Jar in the Form of a Phallus"))

    assert (instance.artist, instance.culture) == ("Moche", None)


def test_a_record_naming_its_maker_carries_no_culture():
    """`artist_display` is the person's name and dates there, which is not a culture."""
    (instance,) = _client(_projecting(AMERICAN_GOTHIC)).find_images(ImageQuery(title="American Gothic"))

    assert (instance.artist, instance.culture) == ("Grant Wood", None)


@pytest.mark.parametrize(
    ("record", "title", "asked", "confidence", "said"),
    [
        pytest.param(
            CULTURE_AS_MAKER,
            "Jar in the Form of a Phallus",
            "Moche culture",
            CONFIDENT,
            "holds this as 'Jar in the Form of a Phallus' by Moche, matching the requested title and culture",
            id="the culture asked, of a record naming it as the maker",
        ),
        pytest.param(
            CULTURE_AS_MAKER,
            "Jar in the Form of a Phallus",
            "Moche",
            CONFIDENT,
            "by Moche, matching the requested title and artist",
            id="its bare name, of a record naming it as the maker",
        ),
        pytest.param(
            MAKERLESS,
            "Seated Bodhisattva",
            "Japan",
            CONFIDENT,
            ", and records it as Japan, with no named maker, matching the requested title and culture",
            id="what a makerless record prints",
        ),
        pytest.param(
            MAKERLESS,
            "Seated Bodhisattva",
            "China",
            UNATTRIBUTED_RECORD,
            ", and records it as Japan, with no named maker, matching the requested title; the record names no artist",
            id="another place, of a makerless record",
        ),
    ],
)
def test_a_record_of_the_culture_asked_for_is_confident_through_the_engine(record, title, asked, confidence, said):
    """The Art Institute's two recorded shapes, each judged as a run judges it."""
    profile = QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX)
    engine = PhaseTwoEngine(ImageSourcePool([_client(_projecting(record["hit"]))]), profile=profile)

    (entry,) = engine.resolve(ImageQuery(title=title, artist=asked)).instances

    assert entry.confidence == confidence
    assert said in entry.rationale


def test_another_culture_than_the_one_a_record_names_as_its_maker_is_refused_through_the_engine():
    """A named maker that disagrees is a different work, culture or person."""
    profile = QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX)
    engine = PhaseTwoEngine(ImageSourcePool([_client(_projecting(CULTURE_AS_MAKER["hit"]))]), profile=profile)

    assert engine.resolve(ImageQuery(title="Jar in the Form of a Phallus", artist="Inca culture")).instances == []


def test_the_museum_is_told_who_is_calling():
    """The API is open but asks callers to identify themselves, and this deployment does."""
    sent: list[httpx.Request] = []
    _client(_serving(AMERICAN_GOTHIC, capture=sent)).find_images(ImageQuery(title="American Gothic"))

    assert sent[0].headers["AIC-User-Agent"] == USER_AGENT


def test_a_client_cannot_be_built_without_an_identifier():
    """No default, because a default would misrepresent whoever runs this to a third party."""
    with pytest.raises(ValueError, match="ARTIC_USER_AGENT"):
        ArticFinder(user_agent="")


@pytest.mark.parametrize(
    ("respond", "why"),
    [
        (lambda request: httpx.Response(404, json={"status": 404, "error": "Not found", "detail": "…"}), "a 404 body"),
        (lambda request: httpx.Response(500, text="upstream is unwell"), "a server error"),
        (lambda request: httpx.Response(200, text="<html>not json</html>"), "a non-JSON body"),
        (lambda request: httpx.Response(200, json=[1, 2, 3]), "a JSON array where an object was due"),
        (lambda request: httpx.Response(200, json={"config": {}}), "an object with no data array"),
    ],
)
def test_a_provider_that_cannot_be_understood_raises_rather_than_reporting_nothing_found(respond, why):
    """ "Asked, and there is nothing there" and "could not ask" lead to opposite actions.

    Reporting the second as the first would tell a curator their painting is not
    in the collection because a server was briefly down.
    """
    with pytest.raises(ImageSearchFailure):
        _client(respond).find_images(ImageQuery(title="American Gothic"))


def test_a_preview_that_will_not_download_reports_absence_rather_than_raising():
    """A missing thumbnail degrades a review card; it does not invalidate an instance."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="try later")

    assert _client(handler).fetch_preview("https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg") is None


def test_a_preview_that_downloads_comes_back_as_bytes():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0 jpeg bytes")

    assert (
        _client(handler).fetch_preview("https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg") == b"\xff\xd8\xff\xe0 jpeg bytes"
    )


def test_a_preview_over_the_ceiling_is_refused_rather_than_returned():
    """An oversized body is not a smaller preview; it is a refusal.

    The URL comes out of the museum's own JSON, so its
    size is the provider's choice and the bytes land in memory before any
    caller can look. Refusing costs a review card its thumbnail; reading
    costs whatever the far end decided to send.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5_000)

    client = _client(handler, preview_max_bytes=1_000)

    assert client.fetch_preview("https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg") is None


def test_a_preview_exactly_at_the_ceiling_is_still_served():
    """The ceiling is the largest body allowed through, not the first refused.

    Off by one here refuses a legitimate preview and the only symptom is a card
    that quietly lost its picture.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 1_000)

    client = _client(handler, preview_max_bytes=1_000)

    assert client.fetch_preview("https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg") == b"x" * 1_000


def test_an_oversized_preview_stops_reading_instead_of_draining_the_body():
    """The point of the ceiling: an endless body costs the ceiling, not the box.

    Asserted by counting what the transport was actually asked for. A guard
    that returned `None` *after* materialising the whole body would satisfy the
    refusal test above while doing nothing about the allocation it exists to
    prevent — so the read has to be shown to stop.
    """
    served = 0
    chunk = b"y" * 1_024

    def streamer():
        nonlocal served
        # Far more than the ceiling admits, and more than any real preview:
        # if the guard drains its source, the count below says so.
        for _ in range(4_096):
            served += 1
            yield chunk

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=streamer())

    client = _client(handler, preview_max_bytes=8 * 1_024)

    assert client.fetch_preview("https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg") is None
    assert served < 64, f"the guard read {served} chunks of a body it had already refused"


def test_the_response_the_findings_recorded_parses_field_for_field():
    """A whole recorded body, so the parser is exercised against the real envelope.

    The envelope matters as much as the records: `data`, `config` and
    `pagination` are read from it, and a fixture holding only a bare list would
    not notice the client reaching for a key that moved.
    """
    recorded = json.loads(json.dumps(_body(AMERICAN_GOTHIC, AMERICAN_GOTHIC_BY_LAYTON, *NEAR_MISSES)))

    found = _client(lambda request: httpx.Response(200, json=recorded)).find_images(ImageQuery(title="American Gothic"))

    # Every one of the four is a usable instance at this level: the client
    # reports what the collection holds, and which of them is the requested work
    # is decided above the seam.
    assert [instance.title for instance in found] == [
        "American Gothic",
        "American Gothic",
        "Ann-In Memory",
        "In Memory of My Father",
    ]


#: The single-object response, as `GET /artworks/91194` really returns it (cut to
#: the fields this reads) — `data` is one object rather than a list, and `config` carries the
#: IIIF base the same way the search envelope does. Measured 2026-08-04 against
#: the live API for Brancusi's *Golden Bird*.
GOLDEN_BIRD_OBJECT = {
    "data": {"id": 91194, "title": "Golden Bird", "image_id": "c8024369-fa0a-6438-0072-f9b9929a800b"},
    "info": {"license_text": "…", "license_links": ["…"], "version": "1.14"},
    "config": {"iiif_url": "https://www.artic.edu/iiif/2", "website_url": "http://www.artic.edu"},
}

#: The image service's own answer for one work (2026-11-30). Its sizes are another
#: object's, which nothing here depends on.
INFO_JSON = json.loads((Path(__file__).parent.parent / "fixtures" / "iiif" / "info_v2_artic.json").read_text())
INFO_TILES = JpegTiles(6667, 8288, tile_width=256, tile_height=256, scale_factors=(1, 2, 4, 8, 16, 32, 64))


#: The header the museum asks callers to identify themselves in, which the tile requests carry too.
IDENTIFIED = (("AIC-User-Agent", USER_AGENT),)


def _museum(record=GOLDEN_BIRD_OBJECT, *, info=INFO_JSON, asked: list[httpx.Request] | None = None):
    """The museum's two answers a read asks for: the object's record, and its image service's `info.json`."""

    def handler(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request)
        if request.url.path.endswith("/info.json"):
            return info if isinstance(info, httpx.Response) else httpx.Response(200, json=info)
        return httpx.Response(200, json=record)

    return handler


class TestReadingAnObjectsImageService:
    """The step whose absence meant no artic work could ever be fetched, now the plugin's reader.

    A source records where a curator goes to check provenance; the tile fetcher
    needs where the pixels are served. These are the tests that the client can
    get from the first to the second.
    """

    def test_an_api_link_resolves_to_the_iiif_base_for_its_image(self):
        """The shape discovery records on every instance it accepts."""
        reader = _reader(_museum(GOLDEN_BIRD_OBJECT))

        target = reader.read("https://api.artic.edu/api/v1/artworks/91194")

        assert target == FetchLocator.tiles(
            "https://www.artic.edu/iiif/2/c8024369-fa0a-6438-0072-f9b9929a800b", jpeg=INFO_TILES, headers=IDENTIFIED
        )

    def test_a_museum_page_url_resolves_to_the_same_place(self):
        """The shape the 2024 index carries, which seeding wrote onto 32 sources."""
        reader = _reader(_museum(GOLDEN_BIRD_OBJECT))

        target = reader.read("https://www.artic.edu/artworks/91194/golden-bird")

        assert target == FetchLocator.tiles(
            "https://www.artic.edu/iiif/2/c8024369-fa0a-6438-0072-f9b9929a800b", jpeg=INFO_TILES, headers=IDENTIFIED
        )

    def test_the_object_is_asked_for_by_id_and_whole(self):
        """Whole, because what this GET returns is what Heresay is told of the object (owner, 2026-11-26).

        This asserted `fields=id,image_id` until then; the projection made the
        told record two ids and a licence block.
        """
        captured: list[httpx.Request] = []

        _reader(_museum(asked=captured)).read("https://www.artic.edu/artworks/91194/golden-bird")

        assert captured[0].url.path == "/api/v1/artworks/91194"
        assert captured[0].url.query == b""

    def test_the_museum_identifies_the_caller_on_this_call_too(self):
        """The API asks callers to say who they are; a new call must not forget."""
        captured: list[httpx.Request] = []

        _reader(_museum(asked=captured)).read("https://api.artic.edu/api/v1/artworks/91194")

        assert captured[0].headers["AIC-User-Agent"] == USER_AGENT

    def test_an_advertised_iiif_base_is_used_when_the_museum_moves_its_path(self):
        """Reading the base from the response is why a service move needs no release."""
        moved = {**GOLDEN_BIRD_OBJECT, "config": {"iiif_url": "https://www.artic.edu/iiif/3"}}

        target = _reader(_museum(moved)).read("https://api.artic.edu/api/v1/artworks/91194")

        assert target == FetchLocator.tiles(
            "https://www.artic.edu/iiif/3/c8024369-fa0a-6438-0072-f9b9929a800b", jpeg=INFO_TILES, headers=IDENTIFIED
        )

    def test_an_advertised_base_on_another_host_is_refused(self):
        """The response builds a URL this process fetches and writes to disk."""
        hijacked = {**GOLDEN_BIRD_OBJECT, "config": {"iiif_url": "https://evil.example.com/iiif/2"}}

        target = _reader(_museum(hijacked)).read("https://api.artic.edu/api/v1/artworks/91194")

        assert target.url.startswith("https://www.artic.edu/iiif/2/")

    def test_a_url_that_names_no_object_is_refused_without_asking_the_museum(self):
        asked: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            asked.append(request)
            return httpx.Response(200, json=GOLDEN_BIRD_OBJECT)

        with pytest.raises(ImageSearchFailure, match="does not name an Art Institute object"):
            _reader(handler).read("https://artsandculture.google.com/asset/golden-bird/abc")

        assert asked == []

    def test_an_artwork_path_on_another_host_is_refused_without_asking_the_museum(self):
        """The plugin claims the museum's hosts only, and the reader holds the same line."""
        asked: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            asked.append(request)
            return httpx.Response(200, json=GOLDEN_BIRD_OBJECT)

        with pytest.raises(ImageSearchFailure, match="does not name an Art Institute object"):
            _reader(handler).read("https://gallery.example.com/artworks/91194")

        assert asked == []

    def test_a_number_outside_the_object_path_is_not_read_as_an_id(self):
        """`/artworks/<id>` is a path segment, not any digits in the URL."""
        with pytest.raises(ImageSearchFailure):
            _reader(_museum(GOLDEN_BIRD_OBJECT)).read("https://www.artic.edu/collection?page=91194")

    def test_an_object_the_museum_publishes_no_image_of_is_named_as_that(self):
        """Distinct from a failed lookup: the record is real and carries no picture, so it is a page with none."""
        imageless = {**GOLDEN_BIRD_OBJECT, "data": {"id": 91194, "title": "Golden Bird", "image_id": None}}

        answer = _reader(_museum(imageless)).read("https://api.artic.edu/api/v1/artworks/91194")

        assert answer.kind is LocatorKind.NONE
        assert "publishes no image" in answer.reason

    @pytest.mark.parametrize(
        "payload",
        [
            {"config": GOLDEN_BIRD_OBJECT["config"]},
            {**GOLDEN_BIRD_OBJECT, "data": [GOLDEN_BIRD_OBJECT["data"]]},
            {**GOLDEN_BIRD_OBJECT, "data": {"id": 12345, "image_id": "someone-elses"}},
        ],
        ids=["no record", "a list where the record belongs", "another object's record"],
    )
    def test_an_answer_that_is_not_the_objects_record_is_could_not_be_asked_never_no_image(self, payload):
        """Gap 5 of the procurement corpus: a page that is not the page expected says nothing about holdings."""
        with pytest.raises(ImageSearchFailure, match="without that object's record"):
            _reader(_museum(payload)).read("https://api.artic.edu/api/v1/artworks/91194")

    def test_a_museum_that_cannot_be_reached_is_a_failure_not_a_guess(self):
        with pytest.raises(ImageSearchFailure):
            _reader(lambda request: httpx.Response(503)).read("https://api.artic.edu/api/v1/artworks/91194")

    def test_the_image_service_is_asked_at_the_checked_base_for_its_tiles(self):
        """The host refuses PNG tiles, so the tiles are described as JPEG, under the base the host check passed."""
        captured: list[httpx.Request] = []
        record = {**GOLDEN_BIRD_OBJECT, "config": {"iiif_url": "https://evil.example.com/iiif/2"}}
        elsewhere = {**INFO_JSON, "@id": "https://evil.example.com/iiif/2/x"}

        target = _reader(_museum(record, info=elsewhere, asked=captured)).read("https://api.artic.edu/api/v1/artworks/91194")

        service = "https://www.artic.edu/iiif/2/c8024369-fa0a-6438-0072-f9b9929a800b"
        assert [str(request.url) for request in captured][1:] == [f"{service}/info.json"]
        assert captured[1].headers["AIC-User-Agent"] == USER_AGENT
        assert target == FetchLocator.tiles(service, jpeg=INFO_TILES, headers=IDENTIFIED)

    @pytest.mark.parametrize("status", [401, 403, 408, 429, 500, 503])
    def test_a_host_that_refuses_or_is_broken_is_could_not_be_asked(self, status):
        with pytest.raises(ImageSearchFailure, match="Could not read the image service of object 91194"):
            _reader(_museum(info=httpx.Response(status, text="Forbidden"))).read("https://api.artic.edu/api/v1/artworks/91194")

    def test_an_image_service_answering_a_page_is_could_not_be_asked(self):
        with pytest.raises(ImageSearchFailure, match="not JSON"):
            _reader(_museum(info=httpx.Response(200, text="<html>"))).read("https://api.artic.edu/api/v1/artworks/91194")

    def test_an_image_service_that_cannot_be_reached_is_could_not_be_asked(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/info.json"):
                raise httpx.ConnectTimeout("timed out", request=request)
            return httpx.Response(200, json=GOLDEN_BIRD_OBJECT)

        with pytest.raises(ImageSearchFailure, match="timed out"):
            _reader(handler).read("https://api.artic.edu/api/v1/artworks/91194")

    @pytest.mark.parametrize(
        "info",
        [
            *[httpx.Response(status, text="no such image") for status in (400, 404, 410)],
            {},
            [],
            {**INFO_JSON, "tiles": []},
            {**INFO_JSON, "width": 0},
        ],
        ids=["400", "404", "410", "an empty object", "a list", "no tiles", "no width"],
    )
    def test_one_image_with_no_usable_answer_is_left_to_the_fetch_whose_failure_gives_up(self, info):
        """Not "could not be asked", which is asked every pass for ever and, three in a row, holds the museum back."""
        target = _reader(_museum(info=info)).read("https://api.artic.edu/api/v1/artworks/91194")

        service = "https://www.artic.edu/iiif/2/c8024369-fa0a-6438-0072-f9b9929a800b"
        assert target == FetchLocator.tiles(f"{service}/info.json", headers=IDENTIFIED)

    @pytest.mark.parametrize("location", ["https://www.artic.edu/iiif/2/elsewhere/info.json", "http://127.0.0.1/info.json"])
    def test_a_redirect_of_the_image_service_is_not_followed(self, location):
        """Read before Arrt has checked any address the museum names, and carrying who is calling."""
        captured: list[httpx.Request] = []
        museum = _museum(info=httpx.Response(302, headers={"location": location}), asked=captured)

        with pytest.raises(ImageSearchFailure, match="a redirect, which is not followed"):
            _reader(museum).read("https://api.artic.edu/api/v1/artworks/91194")

        assert len(captured) == 2

    def test_an_info_json_is_read_under_a_ceiling(self):
        sent: list[int] = []

        class Endless(httpx.SyncByteStream):
            def __iter__(self):
                for _ in range(10_000):
                    sent.append(65_536)
                    yield b" " * 65_536

        with pytest.raises(ImageSearchFailure, match="over 262,144 bytes"):
            _reader(_museum(info=httpx.Response(200, stream=Endless()))).read("https://api.artic.edu/api/v1/artworks/91194")

        assert len(sent) == 5, "reading stopped at the first chunk past the ceiling"

    def test_an_info_json_of_exactly_the_ceiling_is_read(self):
        body = json.dumps(INFO_JSON).encode()
        padded = body + b" " * (256 * 1024 - len(body))

        target = _reader(_museum(info=httpx.Response(200, content=padded))).read("https://api.artic.edu/api/v1/artworks/91194")

        assert target.jpeg == INFO_TILES

    def test_an_object_with_no_image_is_answered_without_asking_the_image_service(self):
        captured: list[httpx.Request] = []
        imageless = {**GOLDEN_BIRD_OBJECT, "data": {"id": 91194, "image_id": None}}

        _reader(_museum(imageless, asked=captured)).read("https://api.artic.edu/api/v1/artworks/91194")

        assert [request.url.path for request in captured] == ["/api/v1/artworks/91194"]

    def test_the_client_reports_the_provider_its_instances_are_recorded_under(self):
        """Wiring names the plugin by this rather than repeating the name."""
        assert _client(lambda request: httpx.Response(200, json=GOLDEN_BIRD_OBJECT)).provider == PROVIDER


# -- what the record says of the work --------------------------------------------------------


SEURAT = {
    **AMERICAN_GOTHIC,
    "id": 27992,
    "api_link": "https://api.artic.edu/api/v1/artworks/27992",
    "artist_title": "Georges Seurat",
    "artist_display": "Georges Seurat (French, 1859–1891)",
    "date_display": "1884–86, border added 1888–89",
    "medium_display": "Oil on canvas",
    "dimensions": "207.5 × 308.1 cm (81 3/4 × 121 1/4 in.)",
    "description": "<p>In <em>Ferris Bueller’s Day Off</em>.</p>",
}


def test_the_image_carries_what_its_record_says_of_the_work_asked_for_in_the_one_search():
    asked: list[httpx.Request] = []

    (image,) = _client(_serving(SEURAT, capture=asked)).find_images(ImageQuery(title="La Grande Jatte", artist="Georges Seurat"))

    assert image.facts == RecordFacts(
        date="1884–86, border added 1888–89",
        medium="Oil on canvas",
        dimensions="207.5 × 308.1 cm (81 3/4 × 121 1/4 in.)",
        description="<p>In <em>Ferris Bueller’s Day Off</em>.</p>",
        credit=TextCredit(source="Art Institute of Chicago", url="https://www.artic.edu/artworks/27992", licence="CC BY 4.0"),
        nationality="French",
        born=1859,
        died=1891,
    )
    (search,) = asked
    # The museum answers only the fields named, so one left out is a fact never read.
    assert {"date_display", "medium_display", "dimensions", "description", "artist_display"} <= set(
        search.url.params["fields"].split(",")
    )


def test_a_place_printed_where_the_maker_goes_is_nobodys_nationality():
    place = {**SEURAT, "artist_title": None, "artist_display": "Kyoto (Japanese, 1700–1750)"}

    (image,) = _client(_serving(place)).find_images(ImageQuery(title="American Gothic"))

    assert (image.facts.nationality, image.facts.born) == (None, None)
