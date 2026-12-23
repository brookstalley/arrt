"""Artworks' clean-up facets: *Size* and *Not on any wall*.

Both are counted by the
server like the existing facets — each option's count is what choosing it
would select given every other filter, its own selection dropped — and both
compose with the search, the theme and the other facets.

**The two cross the seam in opposite directions and neither side of the seam reaches the
other.** The fit band is the Library's (`SurveyService.fit_bands`, the verdict a
card shows); which works a wall plays now is Programming's
(`DisplayService.work_ids_on_walls`). The bindings meet them as id sets and hand
the Library the result as the `within` restriction it already lists theme
slices by.

*Not on any wall* is the owner's ruling of 2026-10-08: works no wall plays now,
through any hung theme or selection. What walls have *shown* is *Last
shown*'s (`test_last_shown_facet.py`).
"""

import json

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from arrt.library.services.survey import FIT_BANDS
from arrt.persistence.records import (
    AcquisitionMethod,
    FacetDerivation,
    FetchStatus,
    RightsStatus,
    SourceClass,
    VocabularyKind,
)

#: Three masters, one meeting the test deployment's quality minimum and two
#: below it. The fixture asserts that they do, so a minimum that changed under
#: the test fails there rather than making the counts below mean something else.
SIZES = {
    "A large scan": (12000, 8000),
    "A middling scan": (900, 600),
    "A tiny scan": (120, 80),
}
EXPECTED = {"A large scan": "meets_minimum", "A middling scan": "below_minimum", "A tiny scan": "below_minimum"}


def _with_master(service, title, width, height):
    artwork = service.add_artwork(title=title)
    source = service.add_source(
        artwork_id=artwork.id,
        url=f"https://museum.example/{artwork.id}",
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        rights_status=RightsStatus.PUBLIC_DOMAIN,
        is_primary=True,
    )
    service.record_original(
        artwork_id=artwork.id,
        source_id=source.id,
        path=f"raw/{artwork.id}.jpg",
        width=width,
        height=height,
        byte_size=1000,
        content_hash=f"hash-{artwork.id}",
        fetch_status=FetchStatus.OK,
    )
    return artwork


@pytest.fixture
def sized(seeded_service, settings):
    """The three seeded works, which hold no master, and three that do, across both bands."""
    works = {title: _with_master(seeded_service, title, *size) for title, size in SIZES.items()}
    for title, (width, height) in SIZES.items():
        band = str(settings.quality_profile.judge(width=width, height=height))
        assert band == EXPECTED[title], f"{title} is {band} at this minimum, so the fixture no longer spans the bands"
    return works


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


def _fits(page):
    return {option["value"]: (option["count"], option["selected"], option["disabled"]) for option in page["fits"]}


def _titles(page):
    return sorted(work["title"] for work in page["works"])


class TestSize:
    def test_every_band_is_offered_in_order_and_counted(self, http, sized):
        page = http.get("/api/works").json()

        assert [option["value"] for option in page["fits"]] == list(FIT_BANDS)
        assert _fits(page) == {
            "meets_minimum": (1, False, False),
            "below_minimum": (2, False, False),
            # The seeded three hold no master, and are a band of their own
            # rather than left out, so the bands add up to the works.
            "unknown": (3, False, False),
        }

    def test_a_band_narrows_the_works_and_its_own_counts_ignore_it(self, http, sized):
        page = http.get("/api/works", params={"fit": "below_minimum"}).json()

        assert _titles(page) == ["A middling scan", "A tiny scan"]
        assert page["total"] == 2
        # The other bands keep their counts, so the curator can change their mind.
        assert _fits(page)["meets_minimum"] == (1, False, False)
        assert _fits(page)["below_minimum"] == (2, True, False)

    def test_two_bands_mean_either(self, http, sized):
        page = http.get("/api/works", params=[("fit", "meets_minimum"), ("fit", "unknown")]).json()

        assert len(_titles(page)) == 4
        assert "A large scan" in _titles(page)
        assert "A tiny scan" not in _titles(page)

    def test_a_band_composes_with_the_search(self, http, sized):
        page = http.get("/api/works", params={"q": "scan", "fit": "unknown"}).json()

        # "scan" selects only works with a master, so no work is both.
        assert page["total"] == 0
        assert _fits(page)["unknown"] == (0, True, False)
        assert _fits(page)["meets_minimum"] == (1, False, False)

    def test_a_band_that_would_select_nothing_is_offered_disabled_not_dropped(self, http, sized):
        """Disabled at zero, not hidden, as every facet option is: a band that
        vanished would leave the rail a different shape on every search."""
        page = http.get("/api/works", params={"q": "tiny"}).json()

        assert _titles(page) == ["A tiny scan"]
        assert _fits(page)["meets_minimum"] == (0, False, True)
        assert _fits(page)["below_minimum"] == (1, False, False)

    def test_a_band_narrows_the_other_facets_counts(self, http, sized, seeded_service):
        for title in ("A large scan", "A tiny scan"):
            seeded_service.record_facet(
                artwork_id=sized[title].id, kind=VocabularyKind.MOVEMENT, value="Realism", derivation=FacetDerivation.INFERRED
            )

        page = http.get("/api/works", params={"fit": "meets_minimum"}).json()

        movement = next(group for group in page["facets"] if group["kind"] == "movement")
        assert {option["value"]: option["count"] for option in movement["options"]} == {"Realism": 1}

    @pytest.mark.parametrize("band", ["huge", "matted_small", "native", "below_floor"])
    def test_an_unknown_band_is_refused_by_name(self, http, sized, band):
        """A retired band included: a bookmark from before the quality profile is
        refused by name rather than read as no filter at all."""
        answer = http.get("/api/works", params={"fit": band})

        assert answer.status_code == 400
        assert f"'{band}'" in answer.json()["error"]


@pytest.fixture
def hung(services, sized):
    """*A large scan* in a theme hanging on a wall; *A middling scan* in a theme that hangs nowhere."""
    wall = services.display.add_wall(name="The hall")
    on_show = services.display.add_theme(name="On show")
    services.display.add_to_theme(theme_id=on_show.id, artwork_id=sized["A large scan"].id)
    services.display.activate_theme(on_show.id, wall_id=wall.id)
    resting = services.display.add_theme(name="Resting")
    services.display.add_to_theme(theme_id=resting.id, artwork_id=sized["A middling scan"].id)
    return wall, on_show, resting


class TestNotOnAnyWall:
    def test_it_counts_every_work_no_hung_theme_holds(self, http, hung):
        page = http.get("/api/works").json()

        assert page["not_on_wall"] == {"value": "not_on_wall", "count": 5, "selected": False, "disabled": False}

    def test_it_leaves_out_what_a_hung_theme_holds_and_keeps_an_unhung_themes(self, http, hung):
        page = http.get("/api/works", params={"not_on_wall": "true"}).json()

        assert "A large scan" not in _titles(page)
        # In a theme, but one no wall hangs: not on any wall.
        assert "A middling scan" in _titles(page)
        assert page["total"] == 5
        assert page["not_on_wall"]["selected"] is True

    def test_a_hung_selection_counts_as_on_a_wall(self, http, services, hung, sized):
        wall, _, _ = hung
        services.display.hang_selection([sized["A tiny scan"].id], wall_id=wall.id)

        page = http.get("/api/works", params={"not_on_wall": "true"}).json()

        assert "A tiny scan" not in _titles(page)
        # The selection replaced the theme on the hall, so the large scan is off it now.
        assert "A large scan" in _titles(page)

    def test_a_work_kept_off_every_wall_is_not_on_one(self, http, services, hung, sized):
        services.display.exclude_work(sized["A large scan"].id)

        page = http.get("/api/works", params={"not_on_wall": "true"}).json()

        assert "A large scan" in _titles(page)

    def test_it_composes_with_a_band_both_ways(self, http, hung):
        page = http.get("/api/works", params={"not_on_wall": "true", "fit": "meets_minimum"}).json()

        # The only work meeting the minimum is on the wall.
        assert page["total"] == 0
        assert _fits(page)["meets_minimum"] == (0, True, False)
        assert _fits(page)["below_minimum"] == (2, False, False)
        # And counted under the band, *Not on any wall* says it would select none.
        assert page["not_on_wall"]["count"] == 0

    def test_a_theme_option_is_counted_under_it(self, http, hung):
        page = http.get("/api/works", params={"not_on_wall": "true"}).json()

        counts = {option["name"]: (option["count"], option["disabled"]) for option in page["themes"]}
        assert counts["On show"] == (0, True)
        assert counts["Resting"] == (1, False)


def test_select_all_by_a_clean_up_filter_acts_on_exactly_its_works(http, services, hung, sized):
    target = services.display.add_theme(name="To look at")

    answer = http.post(
        f"/api/themes/{target.id}/works/bulk", json={"filter": {"not_on_wall": True, "fit": ["meets_minimum", "below_minimum"]}}
    )

    # The large scan is on the wall; the seeded three hold no master.
    assert answer.json() == {"added": 2, "already": 0}
    assert set(services.display.theme_work_ids(target.id)) == {sized["A middling scan"].id, sized["A tiny scan"].id}


# -- the rail's theme counts agree with the grid, on both surfaces ---------------


@pytest.fixture
def themed(services, seeded_service):
    """Two themes over the seeded works, with narrowings that tell the themes' members apart.

    Theme *A* holds the Demuth and the Dali; theme *B* holds the Nighthawks and the
    Demuth. Nighthawks is archived, and only the Demuth carries a subject, so each
    narrowing below changes at least one theme's count.
    """
    works = {entry.artwork.title: entry.artwork for entry in seeded_service.list_artworks().entries}
    figure, dali, nighthawks = works["I Saw the Figure 5 in Gold"], works["The Persistence of Memory"], works["Nighthawks"]
    seeded_service.record_facet(
        artwork_id=figure.id, kind=VocabularyKind.SUBJECT, value="Industrial", derivation=FacetDerivation.SOURCED
    )
    seeded_service.archive_artworks([nighthawks.id])
    a = services.display.add_theme(name="A")
    b = services.display.add_theme(name="B")
    for theme, members in ((a, (figure, dali)), (b, (nighthawks, figure))):
        for member in members:
            services.display.add_to_theme(theme_id=theme.id, artwork_id=member.id)
    return {"a": a, "b": b, "dali_artist_id": dali.artist_id}


#: One narrowing per case, so a hand-copied list that forgets one fails exactly its own case.
NARROWINGS = {
    "q": lambda themed: {"q": "figure"},
    "a facet": lambda themed: {"subject": ["Industrial"]},
    "status": lambda themed: {"status": "accepted"},
    "artist_id": lambda themed: {"artist_id": themed["dali_artist_id"]},
}


async def _mcp_list(server_url, **arguments):
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("art_catalogue", {"action": "list", **arguments})
    return json.loads(result.content[0].text)


def _counts(options):
    return {option["name"]: option["count"] for option in options}


@pytest.mark.parametrize("case", NARROWINGS)
async def test_the_rails_theme_counts_are_what_the_grid_holds_under_each_theme(http, server_url, themed, case):
    narrowing = NARROWINGS[case](themed)
    mcp_arguments = dict(narrowing)

    page = http.get("/api/works", params=narrowing).json()
    counts = _counts(page["themes"])
    for theme in (themed["a"], themed["b"]):
        under = http.get("/api/works", params={**narrowing, "theme": theme.id}).json()
        held = under["total"]
        assert counts[theme.name] == held, f"{case}: the rail says {counts}, the grid under {theme.name} holds {held}"

    mcp_page = await _mcp_list(server_url, **mcp_arguments)
    assert _counts(mcp_page["themes"]) == counts
    assert {option["theme_id"]: option["count"] for option in mcp_page["themes"]} == {
        option["theme_id"]: option["count"] for option in page["themes"]
    }
    # The case must bite: each narrowing moves at least one theme's count off the unnarrowed one.
    unnarrowed = _counts(http.get("/api/works").json()["themes"])
    assert counts != unnarrowed, f"{case} changes no count, so it cannot catch a copy that forgets it"


def test_a_works_facets_name_no_row_id(http, services, seeded_service):
    """No route removes a facet, so its row id is not a handle a client holds."""
    work = next(entry.artwork for entry in seeded_service.list_artworks().entries if entry.artwork.title == "Nighthawks")
    seeded_service.record_facet(
        artwork_id=work.id, kind=VocabularyKind.SUBJECT, value="Diner", derivation=FacetDerivation.SOURCED
    )

    facets = http.get(f"/api/works/{work.id}").json()["facets"]

    assert facets, "the work holds a facet, so the dossier must list it"
    assert all("facet_id" not in facet for facet in facets)
    assert {frozenset(facet) for facet in facets} == {frozenset({"kind", "value", "derivation", "source_note", "value_qid"})}
