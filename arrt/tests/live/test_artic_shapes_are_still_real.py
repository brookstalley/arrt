"""The recorded ARTIC findings, as a test rather than as prose.

`artic-api-findings.md` is a snapshot of a live probe, and three of its
measurements are load-bearing in the client: that the search response carries the
*master's* dimensions, that every IIIF response is 843 pixels wide, and that a
query matching nothing still returns the whole collection rather than an empty
page. A document nobody re-runs quietly stops describing the API, so the durable
form of those measurements is a test that fails when one stops holding.

**The third one has already earned its keep.** It was recorded as "the whole
collection, *at score zero*", and that is no longer true: the scores are ordinary
relevance scores now, so the client's zero-score pre-filter no longer empties a
garbage query and the identity comparison is the sole defence. This suite is
where that arrived, in the form of a red test rather than of a wrong belief.

**Deselected by default**, like its OpenRouter sibling — but for a different
reason, and the difference is why it carries a **different marker**. That suite
is deselected because it *costs money*. This one costs nothing: the Art
Institute's API is open and unmetered. It is deselected because it needs the
**network**, and a suite whose job is to be green cannot depend on a third party
being up. Run deliberately:

    uv run pytest -m live_museum

**Not `-m live_api`** — that selector also runs both OpenRouter suites, so a file
arguing at length that it is free would have been instructing the reader to spend
real credit.

Each test names the client behaviour that would break if its fact changed, so a
failure reads as "the museum moved, and here is what now mis-parses" rather than
as an unexplained red.
"""

import json
import struct
from pathlib import Path

import httpx
import pytest

from arrt.config import DEFAULT_QUALITY_MINIMUM_PX
from arrt.library.discovery.images import ImageQuery, ImageSearchFailure
from arrt.library.discovery.phase_two import CONFIDENT, PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.services.quality import QualityProfile
from arrt.library.sources.artic import PROVIDER, ArticReader, build_image_search
from arrt.persistence.records import AcquisitionMethod, SourceClass

pytestmark = pytest.mark.live_museum

INFO_JSON = Path(__file__).parent.parent / "fixtures" / "iiif" / "info_v2_artic.json"

#: A real identifier, as the API asks for: the project, never a person. The suite identifies itself honestly
#: rather than borrowing a string, which is the same reason there is no default.
USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt)"

#: A work the Art Institute genuinely holds, and one it genuinely does not — *The
#: Persistence of Memory* is MoMA's. The second is the whole reason the identity
#: comparison exists, so it belongs in the live suite rather than only in fixtures.
HELD = ("American Gothic", "Grant Wood")
NOT_HELD = ("The Persistence of Memory", "Salvador Dalí")


@pytest.fixture
def museum():
    return build_image_search(user_agent=USER_AGENT)


@pytest.fixture
def engine(museum):
    # The default quality minimum rather than a deployment's, so the verdicts
    # mean something against a known number and stay stable when a deployment
    # value changes.
    return PhaseTwoEngine(ImageSourcePool([museum]), profile=QualityProfile(minimum_long_edge_px=DEFAULT_QUALITY_MINIMUM_PX))


def _jpeg_size(blob: bytes) -> tuple[int, int]:
    """Width and height off the JPEG's own frame header, not off the URL."""
    index = 2
    while index < len(blob):
        if blob[index] != 0xFF:
            index += 1
            continue
        marker = blob[index + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack(">HH", blob[index + 5 : index + 9])
            return width, height
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        index += 2 + struct.unpack(">H", blob[index + 2 : index + 4])[0]
    raise AssertionError("no JPEG frame header found")


def _says(response: httpx.Response) -> str:
    """What the host answered, for a failure message: its status, its content type and the start of its body.

    A red from the Art Institute's image host has been a bare status in the run's log, which does not say whether the host
    refused this network outright or challenged the caller; the body does.
    """
    return f"HTTP {response.status_code} ({response.headers.get('content-type')}): {response.text[:600]!r}"


def _preview_of(museum, url: str) -> bytes:
    """The preview's bytes, or a failure that carries what the host says to the same request.

    `fetch_preview` answers `None` for every way a preview did not arrive, so a refusal is asked again, with the
    client and header the reader used, to read the refusing body.
    """
    preview = museum.fetch_preview(url)
    if preview is not None:
        return preview
    with museum._http.stream("GET", url, headers=museum._headers, follow_redirects=True) as response:
        if response.is_success:
            pytest.fail(
                f"the preview did not arrive, yet the host now answers HTTP {response.status_code} "
                f"({response.headers.get('content-type')}) to the same request: refused for its size or the connection"
            )
        response.read()
        pytest.fail(f"the preview did not arrive: the host answers {_says(response)}")


def test_a_held_work_still_comes_back_with_the_fields_an_instance_needs(museum):
    """If any of these went absent the client would record nothing at all."""
    found = museum.find_images(ImageQuery(title=HELD[0], artist=HELD[1]))

    assert found, "the collection no longer returns a usable instance for a work it holds"
    instance = next(image for image in found if image.title == HELD[0])
    assert instance.provider == PROVIDER
    assert instance.source_class is SourceClass.INSTITUTIONAL
    assert instance.acquisition_method is AcquisitionMethod.DEZOOMIFY
    assert instance.artist == HELD[1]
    assert instance.preview_url
    assert instance.preview_url.startswith("https://www.artic.edu/iiif/")
    assert instance.rights_status is not None


def test_the_search_response_still_carries_the_masters_dimensions_not_the_previews(museum):
    """The client sizes an instance from the search response and makes no IIIF call.

    If `thumbnail.width`/`height` ever started describing the *preview*, every
    instance would suddenly measure 843 pixels and land below the minimum — a
    silent collapse to "nothing is good enough", which is the failure shape this
    product is built around.
    """
    instance = next(image for image in museum.find_images(ImageQuery(title=HELD[0], artist=HELD[1])) if image.title == HELD[0])

    assert instance.estimated_width
    assert instance.estimated_height
    assert instance.estimated_width > 2000, "these are the master's dimensions, not a preview's"

    preview = _preview_of(museum, instance.preview_url)
    width, _height = _jpeg_size(preview)
    assert width < instance.estimated_width, "the preview is a derivative of the master these dimensions describe"


def test_every_iiif_response_is_still_843_pixels_wide(museum):
    """The preview URL is built at exactly this size because nothing else is served.

    A service that began honouring size requests would not break the client — it
    would just mean the preview could be a better size, and this test is where
    that news arrives.
    """
    instance = next(image for image in museum.find_images(ImageQuery(title=HELD[0], artist=HELD[1])) if image.title == HELD[0])

    width, _height = _jpeg_size(_preview_of(museum, instance.preview_url))

    assert width == 843


def test_a_nonsense_query_returns_real_paintings_and_the_identity_gate_refuses_them_all(museum, engine):
    """Emptiness is not how this API says no, and the score no longer says it either.

    **This test previously asserted the opposite half and the API moved under it**
    (measured 2026-08-04). A nonsense query used to come back at `_score` 0.0, so
    the client's zero-score pre-filter emptied the result and the recorded
    behaviour was "garbage in, nothing out". It now comes back with ten real works
    scoring in the fifties and sixties — *Nighthawks* among them — while
    `pagination.total` still reports the whole collection. The pre-filter fires on
    none of them.

    So the recorded measurement was rewritten to what the API does, and this test
    was re-aimed at the defence that actually holds: the identity comparison. Both
    halves are asserted because they fail for different reasons and both are worth
    hearing about — the client returning nothing again would mean the API changed
    back, and the engine keeping something would mean the only remaining guard
    between a garbage query and a real painting had stopped discriminating.
    """
    query = ImageQuery(title="zzzqqx nonexistent painting", artist="nobody at all")

    assert museum.find_images(query), "the collection came back empty; the API's way of saying no has changed again"
    assert engine.resolve(query).instances == []


def test_a_work_the_collection_does_not_hold_still_resolves_to_nothing(engine):
    """The measured near-match, live: real works, real artists, none of them the painting.

    This is the finding the whole judgement was designed around. If it ever
    returns an instance, either the museum acquired the painting or the identity
    comparison has stopped discriminating — and the two need telling apart by
    hand, which is why this fails loudly rather than being asserted away.
    """
    judged = engine.resolve(ImageQuery(title=NOT_HELD[0], artist=NOT_HELD[1])).instances

    assert judged == [], f"expected no credible instance, got {[entry.found.title for entry in judged]}"


def test_a_held_work_still_resolves_confidently_end_to_end(engine):
    """The other half: the judgement must not be so strict that nothing survives it."""
    judged = engine.resolve(ImageQuery(title=HELD[0], artist=HELD[1])).instances

    assert judged, "a work the collection holds resolved to nothing — the comparison is too strict"
    assert judged[0].confidence == CONFIDENT
    assert judged[0].below_minimum is False
    assert HELD[0] in judged[0].rationale


#: A vessel no named person made, which the museum holds under a culture it keeps as
#: an agent (`artic-api-findings.md` § A record no named person made), and the
#: words a curator would ask for it by.
CULTURE_AS_MAKER = ("Jar in the Form of a Phallus", "Moche", "Moche culture")

#: A work the museum names no maker for at all, by its record and what it prints
#: where a maker goes.
MAKERLESS = ("Seated Bodhisattva", "https://api.artic.edu/api/v1/artworks/111380", "Japan")


def test_a_culture_the_museum_keeps_as_an_agent_is_still_the_records_maker(museum, engine):
    """`artist_title` carries the culture itself, and asked for with "culture" after it the record still confirms it.

    If the museum stops naming the culture in `artist_title`, the record arrives
    with no maker and this vessel is judged by what `artist_display` leads with
    instead, which the makerless case below holds.
    """
    title, maker, asked = CULTURE_AS_MAKER
    found = [image for image in museum.find_images(ImageQuery(title=title)) if image.title == title]

    assert found, "the Art Institute no longer answers its Moche jar by its title"
    assert {(image.artist, image.culture) for image in found} == {(maker, None)}
    judged = engine.resolve(ImageQuery(title=title, artist=asked)).instances
    assert judged, "the Moche jar asked for as Moche culture resolved to nothing"
    assert judged[0].confidence == CONFIDENT
    assert f"by {maker}, matching the requested title and culture" in judged[0].rationale


def test_a_makerless_record_still_prints_its_attribution_where_the_maker_goes(museum, engine):
    """`artist_title` null and `artist_display` leading with the place or people, on its first line.

    If the museum moves it out of `artist_display`, nothing reaches the identity
    check and a work asked for by that attribution falls back to a record that
    cannot confirm its maker.
    """
    title, record, printed = MAKERLESS
    found = [image for image in museum.find_images(ImageQuery(title=title)) if image.url == record]

    assert found, "the Art Institute no longer answers its Seated Bodhisattva by its title"
    assert {(image.artist, image.culture) for image in found} == {(None, printed)}
    judged = [entry for entry in engine.resolve(ImageQuery(title=title, artist=printed)).instances if entry.found.url == record]
    assert judged, "the makerless work asked for by what the museum prints resolved to nothing"
    assert judged[0].confidence == CONFIDENT
    assert f"records it as {printed}, with no named maker" in judged[0].rationale


#: The object endpoint the fetch path resolves through, and a work whose page URL
#: shape matches what the 2024 index recorded on 32 seeded sources.
GOLDEN_BIRD_PAGE = "https://www.artic.edu/artworks/91194/golden-bird"
GOLDEN_BIRD_API = "https://api.artic.edu/api/v1/artworks/91194"


class _ImageHostStoodIn(httpx.BaseTransport):
    """The network, with the IIIF host's `info.json` answered from the recorded one.

    The reader asks two hosts, and the image host refuses some networks outright.
    What the collection's own API answers is asked through this, so that a probe
    of the API is not red for the image host.
    """

    def __init__(self) -> None:
        self._network = httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/info.json"):
            return httpx.Response(200, json=json.loads(INFO_JSON.read_text()))
        return self._network.handle_request(request)

    def close(self) -> None:
        self._network.close()


@pytest.fixture
def api_reader():
    with httpx.Client(transport=_ImageHostStoodIn(), timeout=20.0) as client:
        yield ArticReader(user_agent=USER_AGENT, client=client)


def test_the_object_endpoint_still_answers_with_an_image_id(api_reader):
    """Acquisition cannot fetch an artic work without this call succeeding.

    It is a *different* endpoint from the search every other test here uses —
    `/artworks/{id}` rather than `/artworks/search` — and the fetch path depends
    on it entirely. Nothing else in the suite would notice it moving.
    """
    target = api_reader.read(GOLDEN_BIRD_API).url

    assert target.startswith("https://www.artic.edu/iiif/2/")
    # An image_id after the base, not a bare base with nothing on the end.
    assert len(target.rsplit("/", 1)[1]) > 8


def test_both_recorded_url_shapes_still_resolve_to_the_same_image_service(api_reader):
    """The seeded corpus carries page URLs; discovery records api_links.

    Both are real shapes held in this product's catalogue right now, and a change
    to the museum's URL scheme that broke either would strand a third of the
    works with no signal until someone tried to fetch one.
    """
    assert api_reader.read(GOLDEN_BIRD_PAGE).url == api_reader.read(GOLDEN_BIRD_API).url


def test_the_resolved_image_service_is_really_a_iiif_endpoint(api_reader):
    """Proves the resolution lands somewhere dezoomify can read, not merely
    somewhere well-formed. `info.json` under the base is the contract the tile
    fetcher relies on, and it is checked against the live service rather than
    assumed from the URL's shape.

    The reader reports a refusal by its status alone, so when it fails the image host is asked
    again, and its body is in the message: which refusal it was is what the next red has to say.
    """
    try:
        target = reader().read(GOLDEN_BIRD_API).url
    except ImageSearchFailure as failure:
        service = api_reader.read(GOLDEN_BIRD_API).url
        asked = httpx.get(f"{service}/info.json", headers={"AIC-User-Agent": USER_AGENT}, timeout=20.0)
        pytest.fail(f"{failure}. Asked again for {service}/info.json, the host answers {_says(asked)}")

    response = httpx.get(f"{target}/info.json", timeout=20.0, follow_redirects=True)
    assert response.is_success, f"info.json is not served: the host answers {_says(response)}"
    payload = response.json()
    assert int(payload["width"]) > 0
    assert int(payload["height"]) > 0


def test_the_image_host_still_refuses_a_png_tile(api_reader):
    """Why the reader describes its tiles as JPEG: the service lists PNG, and the host answers 403 to it.

    Only a 200 means the museum serves what it lists again, and that the description can
    go: PNG loses nothing and JPEG does. Any other red says nothing of PNG. Asked without
    the image host's `info.json`, so a runner the host refuses outright is green here: it
    too is answered 403.
    """
    target = api_reader.read(GOLDEN_BIRD_API).url

    with httpx.Client(headers={"User-Agent": "arrt (contract test)"}, timeout=20.0) as client:
        assert client.get(f"{target}/0,0,512,512/256,256/0/default.png").status_code == 403


def test_the_image_host_still_serves_a_jpeg_tile_to_a_caller_that_says_who_it_is():
    """What every full-size fetch rests on, in a probe no known-blocked row lists.

    A User-Agent naming github.com, as a deployment's default does, is challenged unless
    the museum's own header comes with it. A host that refuses this runner outright is
    told apart by asking it for `info.json` with the header and without: that refusal is listed, with
    its expiry, on the probes that ask only for it, so here it is an expected failure.
    """
    service = json.loads(INFO_JSON.read_text())["@id"]
    who = {"AIC-User-Agent": "arrt (contract test)"}

    with httpx.Client(timeout=20.0) as client:
        # Both ways, so neither a host that refuses the header nor one that has come to require it
        # is read as a host that refuses this runner.
        asked = [
            client.get(f"{service}/info.json", headers={"User-Agent": "arrt (contract test)", **more}).status_code
            for more in ({}, who)
        ]
        if asked == [403, 403]:
            pytest.xfail("the image host refuses this runner outright (#110)")
        tile = client.get(
            f"{service}/0,0,512,512/256,256/0/default.jpg",
            headers={"User-Agent": "probe (+https://github.com/example/probe)", **who},
        )

    assert tile.status_code == 200, f"the tile is not served: the host answers {_says(tile)}"
    assert tile.headers["content-type"] == "image/jpeg"


# -- browsing the collection by artist ---------------------------------------
#
# The per-facet aggregation a browse depends on is a different API surface from
# the per-work search above, and it is the one every offered work rests on. The
# fixtures in `tests/unit/test_artic_browse.py` are shaped from these responses;
# these tests are what notice when the shape stops being real.


@pytest.fixture(scope="module")
def collection():
    """The real browse client, against the live collection. Free, like its sibling."""
    from arrt.library.sources.artic import build_collection_browse

    return build_collection_browse(user_agent=USER_AGENT)


def test_a_browse_still_returns_per_facet_buckets_with_their_own_works(collection):
    """One request, one group per artist, each carrying its own holdings.

    If the named `filters` aggregation stopped being supported, every facet would
    come back empty and a run would silently offer nothing — the failure mode
    that looks exactly like a collection holding nothing for the intent.
    """
    from arrt.library.discovery.browse import BrowseQuery

    groups = collection.browse([BrowseQuery(artist="Ellsworth Kelly"), BrowseQuery(artist="Morris Louis")], per_query=3)

    by_artist = {group.query.artist: group for group in groups}
    assert by_artist["Ellsworth Kelly"].matched > 10, "the collection's Kelly holdings vanished, or the aggregation did"
    assert by_artist["Morris Louis"].matched >= 1
    assert by_artist["Ellsworth Kelly"].works, "a facet reported matches but brought back no work"
    for work in by_artist["Ellsworth Kelly"].works:
        assert work.estimated_width, "a browse hit must carry the master's dimensions"
        assert work.estimated_height, "a browse hit must carry the master's dimensions"
        assert work.preview_url
        assert work.title


def test_the_surname_retry_still_recovers_a_name_the_museum_spells_its_own_way(collection):
    """ "Wassily Kandinsky" reaches the works filed under "Vasily Kandinsky".

    This is the whole of what the retry buys. If the museum renamed the artist to
    match the ordinary spelling, this test goes green for a new reason and the
    retry becomes dead weight — worth knowing either way.
    """
    from arrt.library.discovery.browse import BrowseQuery

    (group,) = collection.browse([BrowseQuery(artist="Wassily Kandinsky")], per_query=3)

    assert group.matched > 0, "the unambiguous-surname retry no longer recovers a differently-spelled name"
    assert group.works
    assert all("Kandinsky" in (work.artist or "") for work in group.works)


def test_a_surname_two_artists_share_is_still_refused(collection):
    """Antonio Martorell must never come back as Bernat Martorell.

    The collection holds one of each, and only Bernat's is a wall type — so a
    check scoped by the browse's own filters would see one artist and offer the
    wrong one. A failure here means that guard stopped holding against the live
    collection, whatever the unit fixtures say.
    """
    from arrt.library.discovery.browse import BrowseQuery

    (group,) = collection.browse([BrowseQuery(artist="Antonio Martorell")], per_query=3)

    assert group.works == (), f"offered work under a shared surname: {[w.artist for w in group.works]}"


def reader() -> ArticReader:
    """The Art Institute plugin's reader, against the live museum."""
    return ArticReader(user_agent=USER_AGENT)
