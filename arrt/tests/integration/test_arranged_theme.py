"""A theme that keeps itself in order: made whole, joined by what is accepted, and put right as facts arrive.

Driven through the services the container wires, because the claim is that the
Library's announcements reach the theme and the wall: a test of the rule alone
(`tests/unit/test_arranging.py`) would pass with nothing subscribed.
"""

import json
from dataclasses import replace
from itertools import pairwise

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from arrt.library.movements import _SAYS_NOTHING
from arrt.library.services.catalogue import FacetClaim
from arrt.persistence.records import ArrangedBy, ArtworkStatus, FacetDerivation, RecordFacts, VocabularyKind
from arrt.programming.manifest.v2 import read_published
from arrt.services.errors import ServiceError

#: Movements no two pictures share anything by being in, as the Library lists them.
NAMES_SAYING_NOTHING = sorted(_SAYS_NOTHING.values())


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


@pytest.fixture
def made(service, ready_work, store):
    """A ready work with this title and year, and these movements."""

    def _made(title: str, year: str | None, *movements: str):
        work = ready_work(title)
        _redate(store, work.id, year)
        for movement in movements:
            _is(service, work.id, movement)
        return work.id

    return _made


def _redate(store, work_id: str, year: str | None) -> None:
    with store.transaction():
        store.update_artwork(replace(store.get_artwork(work_id), date_created=year))


def _is(service, work_id: str, movement: str):
    return service.record_facet(
        artwork_id=work_id,
        kind=VocabularyKind.MOVEMENT,
        value=movement,
        derivation=FacetDerivation.SOURCED,
        source_note="Wikidata",
    )


def order(display, theme) -> list[str]:
    return list(display.theme_work_ids(theme.id))


class TestMakingOne:
    def test_it_holds_the_whole_collection_in_order_and_archived_works_not(self, display, service, made):
        late, early, gone = made("Late", "1950"), made("Early", "1890"), made("Gone", "1800")
        service.archive_artwork(gone)

        theme = display.add_theme(name="Through time", arranged_by="year")

        assert order(display, theme) == [early, late]
        assert (theme.arranged_by, theme.holds_all) == (ArrangedBy.YEAR, True)

    def test_what_is_proposed_is_what_is_made_and_proposing_writes_nothing(self, display, made):
        a, b, c = made("A", "1930", "Surrealism"), made("B", "1880", "Impressionism"), made("C", "1965")
        placings = [f"Pop art: {c}"]

        proposed = display.propose_arrangement("school", placings=placings)
        assert display.list_themes() == []
        theme = display.add_theme(name="By school", arranged_by="school", placings=placings)

        assert list(proposed.arrangement.order) == order(display, theme) == [b, a, c]
        assert display.arrangement_of(theme.id) == proposed.arrangement

    def test_a_placing_is_the_theme_s_and_never_the_work_s(self, display, service, made):
        work = made("C", "1965")

        display.add_theme(name="By school", arranged_by="school", placings=[f"Pop art: {work}"])

        assert [facet.value for facet in service.facets_for(work)] == []
        assert display.propose_arrangement("school").arrangement.unplaced == (work,)

    def test_a_work_archived_since_it_was_placed_is_only_left_out(self, display, service, made):
        kept, gone = made("A", "1900"), made("B", "1901")
        service.archive_artwork(gone)

        theme = display.add_theme(name="Themes", arranged_by="subject", placings=[f"Night: {kept}, {gone}"])

        assert order(display, theme) == [kept]

    def test_a_work_archived_since_it_was_named_can_be_placed_by_its_short_name(self, display, service, made):
        """The name was given while the work was in the collection, so nobody copied it wrongly."""
        kept, gone = made("A", "1900"), made("B", "1901")
        short = display.propose_arrangement("subject").refs
        service.archive_artwork(gone)

        proposed = display.propose_arrangement("subject", placings=[f"Night: {short[kept]}, {short[gone]}"])

        assert proposed.arrangement.order == (kept,)
        assert proposed.placings == (f"Night: {kept}, {gone}",)
        theme = display.add_theme(name="Themes", arranged_by="subject", placings=[f"Night: {short[kept]}, {short[gone]}"])
        assert order(display, theme) == [kept]

    @pytest.mark.parametrize(
        ("arguments", "said"),
        [
            ({"arranged_by": "colour"}, "arranged_by"),
            ({"placings": ["Night: x"]}, "need arranged_by"),
            ({"arranged_by": "year", "placings": ["Night: x"]}, "no groups"),
            ({"arranged_by": "school", "placings": ["Night: x"]}, "The Library holds no work with the id x"),
        ],
    )
    def test_what_cannot_be_made_is_refused_and_leaves_no_theme(self, display, made, arguments, said):
        made("A", "1930")

        with pytest.raises(ServiceError, match=said):
            display.add_theme(name="Bad", **arguments)

        assert display.list_themes() == []


class TestKeepingItself:
    def test_an_accepted_work_joins_it_beside_the_theme_it_was_sent_to(self, display, service, made):
        first = made("First", "1900")
        default = display.add_theme(name="All works")
        display.make_default(default.id)
        theme = display.add_theme(name="Through time", arranged_by="year")

        new = service.add_artwork(title="New", date_created="1850").id

        assert order(display, theme) == [new, first]
        assert order(display, default) == [new]

    def test_a_work_taken_out_by_hand_stays_out(self, display, service, made):
        first = made("First", "1900")
        theme = display.add_theme(name="Through time", arranged_by="year")
        second = made("Second", "1901")
        assert order(display, theme) == [first, second]
        display.remove_from_theme(theme_id=theme.id, artwork_id=second)

        service.archive_artwork(second)
        service.restore_artwork(second)

        assert order(display, theme) == [first]
        assert display.catch_up_offers() == [], "nor at the next start"

    @pytest.mark.parametrize("told", [True, False], ids=["as it is restored", "at the next start"])
    def test_a_work_archived_when_it_was_made_joins_when_it_is_back(self, display, services, service, store, made, told):
        first, gone = made("First", "1900"), made("Gone", "1800")
        service.archive_artwork(gone)
        theme = display.add_theme(name="Through time", arranged_by="year")
        assert order(display, theme) == [first]

        if told:
            service.restore_artwork(gone)
        else:
            with store.transaction():
                store.update_artwork(replace(store.get_artwork(gone), status=ArtworkStatus.ACCEPTED))
            services.reconcile()

        assert order(display, theme) == [gone, first]

    def test_a_theme_works_were_taken_out_of_can_still_be_deleted(self, display, made):
        first = made("First", "1900")
        theme = display.add_theme(name="Through time", arranged_by="year")
        display.remove_from_theme(theme_id=theme.id, artwork_id=first)

        display.delete_theme(theme.id)

        assert display.list_themes() == []

    def test_works_that_leave_can_move_the_group_they_left(self, display, made):
        """A school stands by its middle year, and these two were what put this one first."""
        gone = [made("A", "1870", "Impressionism"), made("B", "1875", "Impressionism")]
        late, other = made("C", "1900", "Impressionism"), made("D", "1880", "Realism")
        theme = display.add_theme(name="By school", arranged_by="school")
        assert order(display, theme) == [*gone, late, other]

        display.remove_works_from_theme(theme_id=theme.id, artwork_ids=gone)

        assert order(display, theme) == [other, late] == list(display.arrangement_of(theme.id).order)

    def test_a_subject_left_with_one_work_is_no_group(self, display, service, made):
        early, late, other = made("A", "1800"), made("B", "1810"), made("C", "1900")
        for work, subject in ((early, "Night"), (late, "Night"), (other, "Sea"), (made("D", "1901"), "Sea")):
            service.record_facet(
                artwork_id=work, kind=VocabularyKind.SUBJECT, value=subject, derivation=FacetDerivation.SOURCED, source_note="W"
            )
        theme = display.add_theme(name="Themes", arranged_by="subject")
        assert order(display, theme)[:2] == [early, late]

        display.remove_from_theme(theme_id=theme.id, artwork_id=early)

        assert order(display, theme)[-1] == late

    def test_a_date_that_arrives_later_moves_the_work(self, display, service, made):
        undated, dated = made("A", None), made("B", "1900")
        theme = display.add_theme(name="Through time", arranged_by="year")
        assert order(display, theme) == [dated, undated]

        service.fill_work(undated, RecordFacts(date="1850"))

        assert order(display, theme) == [undated, dated]

    def test_a_school_recorded_and_withdrawn_moves_the_work(self, display, service, made):
        cubist, other = made("A", "1912", "Cubism"), made("B", "1800")
        theme = display.add_theme(name="By school", arranged_by="school")
        assert order(display, theme) == [cubist, other]

        romantic = _is(service, other, "Romanticism")
        assert order(display, theme) == [other, cubist]

        service.remove_facet(artwork_id=other, facet_id=romantic.id)
        assert order(display, theme) == [cubist, other]

    def test_a_topic_sweep_s_answer_moves_the_work(self, display, service, made):
        cubist, other = made("A", "1912", "Cubism"), made("B", "1800")
        theme = display.add_theme(name="By school", arranged_by="school")

        service.replace_sourced_facets(
            other, source_note="Wikidata", claims=[FacetClaim(kind=VocabularyKind.MOVEMENT, value="Romanticism")]
        )

        assert order(display, theme) == [other, cubist]

    def test_a_start_puts_right_an_order_whose_announcement_was_lost(self, display, services, store, made):
        a, b = made("A", "1900"), made("B", "1910")
        theme = display.add_theme(name="Through time", arranged_by="year")
        _redate(store, b, "1800")
        assert order(display, theme) == [a, b], "the date was written behind the Library's back, so nothing was told"

        services.reconcile()

        assert order(display, theme) == [b, a]

    def test_a_movement_that_says_nothing_of_a_picture_is_no_school(self, display, made):
        """`library/movements.py` keeps the list: two works in one of these have nothing in common worth saying."""
        work = made("A", "1912", NAMES_SAYING_NOTHING[0])

        assert display.propose_arrangement("school").arrangement.unplaced == (work,)

    def test_a_theme_in_a_curator_s_order_is_never_touched(self, display, service, made):
        late, early = made("Late", "1950"), made("Early", "1890")
        theme = display.add_theme(name="Mine")
        for work in (late, early):
            display.add_to_theme(theme_id=theme.id, artwork_id=work)

        _is(service, early, "Impressionism")

        assert display.keep_in_order() == []
        assert order(display, theme) == [late, early]


class TestByHand:
    def test_a_place_chosen_by_hand_is_refused_until_the_order_is(self, display, made):
        a, b = made("A", "1900"), made("B", "1910")
        theme = display.add_theme(name="Through time", arranged_by="year")

        with pytest.raises(ServiceError, match="keeps itself in order by year"):
            display.move_in_theme(theme_id=theme.id, artwork_id=b, position=0)
        assert order(display, theme) == [a, b]

        display.update_theme(theme.id, arranged_by=None)
        display.move_in_theme(theme_id=theme.id, artwork_id=b, position=0)
        assert order(display, theme) == [b, a]

    def test_by_hand_new_works_stop_joining(self, display, service, made):
        a = made("A", "1900")
        theme = display.add_theme(name="Through time", arranged_by="year")

        by_hand = display.update_theme(theme.id, arranged_by=None)
        service.add_artwork(title="New", date_created="1850")

        assert (by_hand.arranged_by, by_hand.holds_all) == (None, False)
        assert order(display, theme) == [a]

    def test_an_order_chosen_for_a_curator_s_theme_adds_no_works_to_it(self, display, service, made):
        late, early = made("Late", "1950"), made("Early", "1890")
        made("Elsewhere", "1700")
        theme = display.add_theme(name="Mine")
        for work in (late, early):
            display.add_to_theme(theme_id=theme.id, artwork_id=work)

        arranged = display.update_theme(theme.id, arranged_by="year")
        service.add_artwork(title="New", date_created="1600")

        assert (arranged.arranged_by, arranged.holds_all) == (ArrangedBy.YEAR, False)
        assert order(display, theme) == [early, late]

    def test_a_work_added_by_hand_takes_its_place(self, display, made):
        late, early = made("Late", "1950"), made("Early", "1890")
        theme = display.add_theme(name="Mine")
        display.add_to_theme(theme_id=theme.id, artwork_id=late)
        display.update_theme(theme.id, arranged_by="year")

        joined = display.add_to_theme(theme_id=theme.id, artwork_id=early)

        assert joined.position == 0
        assert order(display, theme) == [early, late]

    def test_a_place_given_with_the_work_is_refused_too(self, display, made):
        a, b = made("A", "1900"), made("B", "1910")
        theme = display.add_theme(name="Mine")
        display.add_to_theme(theme_id=theme.id, artwork_id=a)
        display.update_theme(theme.id, arranged_by="year")

        with pytest.raises(ServiceError, match="By hand first"):
            display.add_to_theme(theme_id=theme.id, artwork_id=b, position=0)

        assert order(display, theme) == [a]

    def test_works_added_together_take_their_places(self, display, made):
        middle, late, early = made("Middle", "1920"), made("Late", "1950"), made("Early", "1890")
        theme = display.add_theme(name="Mine")
        display.add_to_theme(theme_id=theme.id, artwork_id=middle)
        display.update_theme(theme.id, arranged_by="year")

        display.add_works_to_theme(theme_id=theme.id, artwork_ids=[late, early])

        assert order(display, theme) == [early, middle, late]

    def test_another_order_forgets_the_last_one_s_groups(self, display, made):
        a = made("A", "1900")
        theme = display.add_theme(name="Themes", arranged_by="subject", placings=[f"Night: {a}"])

        display.update_theme(theme.id, arranged_by="school")

        assert display.arrangement_of(theme.id).unplaced == (a,)


class TestOnAWall:
    @pytest.fixture
    def slots(self, wall_settings):
        """The works the wall's feed plays, one for each slot."""

        def _slots(wall_id: str) -> list[str]:
            return [slot.work_id for slot in read_published(wall_settings.manifest_v2_path(wall_id)).slots]

        return _slots

    def test_hanging_it_stops_the_wall_shuffling_and_plays_it_in_order(self, display, made, wall_id, slots):
        works = [made(f"W{year}", str(year)) for year in (1950, 1900, 1925, 1875)]
        display.set_playback(wall_id, shuffle=True)
        theme = display.add_theme(name="Through time", arranged_by="year")

        display.activate_theme(theme.id, wall_id=wall_id)

        assert display.get_wall(wall_id).shuffle is False
        assert slots(wall_id)[:4] == [works[3], works[1], works[2], works[0]]

    def test_hanging_a_curator_s_theme_leaves_the_shuffle_as_it_was(self, display, made, wall_id):
        display.set_playback(wall_id, shuffle=True)
        theme = display.add_theme(name="Mine")
        display.add_to_theme(theme_id=theme.id, artwork_id=made("A", "1900"))

        display.activate_theme(theme.id, wall_id=wall_id)

        assert display.get_wall(wall_id).shuffle is True

    def test_a_date_that_arrives_reaches_the_wall_and_keeps_the_work_on_it_now(self, display, service, made, wall_id, slots):
        a, b, undated = made("A", "1900"), made("B", "1910"), made("C", None)
        theme = display.add_theme(name="Through time", arranged_by="year")
        display.activate_theme(theme.id, wall_id=wall_id)
        assert slots(wall_id)[:3] == [a, b, undated]

        service.fill_work(undated, RecordFacts(date="1905"))

        assert slots(wall_id)[:3] == [a, undated, b]

    def test_a_work_that_leaves_by_the_wall_leaves_the_rest_in_order_on_it(self, display, made, wall_id, slots):
        gone, late = made("A", "1870", "Impressionism"), made("C", "1900", "Impressionism")
        second, third = made("D", "1880", "Realism"), made("E", "1890", "Romanticism")
        theme = display.add_theme(name="By school", arranged_by="school")
        display.activate_theme(theme.id, wall_id=wall_id)
        assert slots(wall_id)[:4] == [gone, late, second, third]

        display.leave_theme(gone, wall_id=wall_id)

        assert order(display, theme) == [second, third, late]
        playing = slots(wall_id)
        follows = {second: third, third: late, late: second}
        assert all(follows[before] == after for before, after in pairwise(playing))

    def test_a_work_restored_is_on_the_wall_at_once(self, display, service, made, wall_id, slots):
        first, gone = made("First", "1900"), made("Gone", "1800")
        service.archive_artwork(gone)
        theme = display.add_theme(name="Through time", arranged_by="year")
        display.activate_theme(theme.id, wall_id=wall_id)

        service.restore_artwork(gone)

        assert set(slots(wall_id)) == {first, gone}

    def test_a_wall_set_to_shuffle_again_is_not_dealt_anew_by_a_new_order(self, display, service, made, wall_id, wall_settings):
        undated = made("C", None)
        for year in range(1900, 1906):
            made(f"W{year}", str(year))
        theme = display.add_theme(name="Through time", arranged_by="year")
        display.activate_theme(theme.id, wall_id=wall_id)
        display.set_playback(wall_id, shuffle=True)
        published = wall_settings.manifest_v2_path(wall_id)
        before = published.stat().st_mtime_ns

        _redate(service._store, undated, "1800")
        assert display.keep_in_order() == [theme.id]

        assert published.stat().st_mtime_ns == before

    def test_a_wall_shuffling_it_is_said_to_leave_its_order(self, display, made, wall_id):
        """What the hang offers *Play in order* on: this order is in the rows from the start, so they alone would not say it."""
        made("A", "1900"), made("B", "1910")
        theme = display.add_theme(name="Through time", arranged_by="year")

        assert display.build_manifest(wall_id, theme.id).arranged is True


async def call(server_url: str, **arguments) -> tuple[dict, bool]:
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("art_theme", arguments)
    return json.loads(result.content[0].text), bool(result.isError)


class TestForAnAgent:
    async def test_a_proposal_names_what_is_left_to_place_and_is_made_as_shown(self, server_url, display, made):
        a, b = made("A", "1930", "Surrealism"), made("B", "1965")

        first, _ = await call(server_url, action="propose", arranged_by="school")
        left = {work["ref"]: work for work in first["to_place"]}
        ref = b[:8]
        assert a[:8] not in left
        assert (left[ref]["title"], left[ref]["date"], left[ref]["now_in"]) == ("B", "1965", None)
        assert first["to_place_count"] == first["proposal"]["unplaced"] == len(left)

        by_ref = [f"Pop art: {', '.join(left)}"]
        second, _ = await call(server_url, action="propose", arranged_by="school", placings=by_ref, name="Schools")
        assert second["to_place"] == []
        # Given back by their whole ids, which is what makes the theme over HTTP.
        held = {work_id[:8]: work_id for work_id in display.propose_arrangement("school").arrangement.order}
        placings = [f"Pop art: {', '.join(held[each] for each in left)}"]
        assert second["proposal"]["placings"] == placings
        assert second["proposal"]["name"] == "Schools"
        assert [(group["name"], group["works"], group["placed"]) for group in second["proposal"]["groups"]] == [
            ("Surrealism", 1, 0),
            ("Pop art", len(left), len(left)),
        ]
        assert display.list_themes() == []

        created, _ = await call(server_url, action="create", arranged_by="school", placings=by_ref, name="Schools")
        read, _ = await call(server_url, action="get", theme_id=created["theme"]["theme_id"])
        assert [group["work_ids"] for group in read["arrangement"]["groups"]] == [
            [a],
            [work["artwork_id"] for work in read["works"]][1:],
        ]

    async def test_by_subject_every_work_is_offered_for_placing(self, server_url, service, made):
        works = [made("A", "1900"), made("B", "1901")]
        for work in works:
            service.record_facet(
                artwork_id=work,
                kind=VocabularyKind.SUBJECT,
                value="sea",
                derivation=FacetDerivation.SOURCED,
                source_note="Wikidata",
            )

        proposed, _ = await call(server_url, action="propose", arranged_by="subject")

        offered = {work["ref"]: work["now_in"] for work in proposed["to_place"]}
        assert {work: offered[work[:8]] for work in works} == dict.fromkeys(works, "Sea")

    async def test_by_hand_is_an_order_to_choose_and_none_to_propose(self, server_url, display, made):
        theme = display.add_theme(name="Through time", arranged_by="year")

        refused, errored = await call(server_url, action="propose", arranged_by="hand")
        assert errored
        assert "none to propose" in json.dumps(refused)

        ended, _ = await call(server_url, action="update", theme_id=theme.id, arranged_by="hand")
        assert ended["theme"]["arranged_by"] is None

        renamed, _ = await call(server_url, action="update", theme_id=theme.id, arranged_by="school")
        kept, _ = await call(server_url, action="update", theme_id=theme.id, name="Renamed")
        assert (renamed["theme"]["arranged_by"], kept["theme"]["arranged_by"]) == ("school", "school")


class TestOverHttp:
    def test_it_is_made_read_and_ended(self, http, made):
        a, b = made("A", "1930", "Surrealism"), made("B", "1965")

        def post(path: str, **body) -> dict:
            return http.post(f"/api/themes{path}", json=body).raise_for_status().json()

        theme = post("", name="By school", arranged_by="school", placings=[f"Pop art: {b}"])
        path = f"/{theme['theme_id']}"
        read = http.get(f"/api/themes{path}").raise_for_status().json()
        renamed = post(path, name="Schools")
        ended = post(path, name="Schools", arranged_by=None)

        assert (theme["arranged_by"], theme["holds_all"]) == ("school", True)
        assert [(g["name"], g["work_ids"], g["placed"]) for g in read["arrangement"]["groups"][:2]] == [
            ("Surrealism", [a], []),
            ("Pop art", [b], [b]),
        ]
        assert renamed["arranged_by"] == "school", "a body that says nothing of the order leaves it"
        assert (ended["arranged_by"], ended["holds_all"]) == (None, False)
        assert http.get(f"/api/themes{path}").json()["arrangement"] is None
