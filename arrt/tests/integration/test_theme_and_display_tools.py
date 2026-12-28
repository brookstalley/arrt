"""The curator's whole loop, driven by a real MCP client over real HTTP.

Entered through the tool surface rather than the service on purpose. Every
behaviour here has service-level tests that pass with the binding deleted — the
question this file answers is whether anything actually calls them, which is the
shape of defect where a fully tested feature does nothing at all.

The arguments carry values no default could produce for the same reason: an
assertion pinned at a value that is also the default proves nothing about the
path that produced it.
"""

import json
from datetime import datetime

import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from serving import SUITE_REQUEST_SECONDS

from arrt import clock as ambient
from arrt.persistence.records import (
    AcquisitionMethod,
    FetchStatus,
    MatMethod,
    RenditionKind,
    RightsStatus,
    SourceClass,
)


async def call(server_url: str, tool: str, **arguments) -> tuple[dict, bool]:
    """Call a tool over real HTTP; return its payload and the protocol's error flag."""
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool(tool, arguments)
    return json.loads(result.content[0].text), bool(result.isError)


@pytest.fixture
async def wall(server_url):
    """The wall this deployment has, obtained the way a caller must obtain it.

    Through `art_display(action='walls')` rather than out of the store: every act
    against a wall names one, so a test that reached around the surface for the id
    would be exercising a call no MCP client could make.
    """
    payload, _ = await call(server_url, "art_display", action="walls")
    return payload["walls"][0]["wall_id"]


async def _a_theme(server_url, name="American Modernists"):
    payload, _ = await call(server_url, "art_theme", action="create", name=name)
    return payload["theme"]["theme_id"]


async def _the_works(server_url):
    payload, _ = await call(server_url, "art_catalogue", action="list")
    return {work["title"]: work["artwork_id"] for work in payload["artworks"]}


# -- themes ---------------------------------------------------------------------


async def test_a_theme_can_be_created_and_read_back_through_the_surface(server_url):
    payload, errored = await call(server_url, "art_theme", action="create", name="American Modernists")

    assert errored is False
    assert payload["theme"]["name"] == "American Modernists"

    listed, _ = await call(server_url, "art_theme", action="list")
    assert [theme["name"] for theme in listed["themes"]] == ["American Modernists"]
    # It hangs nowhere until somebody hangs it. The listing says so rather than
    # leaving a caller to infer it from an absent field.
    assert listed["themes"][0]["hanging_on"] == []


async def test_works_can_be_placed_in_a_theme_and_come_back_in_curated_order(server_url):
    theme_id = await _a_theme(server_url)
    works = await _the_works(server_url)

    # Positions chosen so the curated order is not the alphabetical one the
    # catalogue listing would have produced on its own.
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=works["Nighthawks"], position=0)
    await call(
        server_url,
        "art_theme",
        action="add",
        theme_id=theme_id,
        artwork_id=works["I Saw the Figure 5 in Gold"],
        position=1,
    )

    payload, errored = await call(server_url, "art_theme", action="get", theme_id=theme_id)

    assert errored is False
    assert [work["title"] for work in payload["works"]] == ["Nighthawks", "I Saw the Figure 5 in Gold"]


async def test_reordering_moves_a_work_through_the_surface(server_url):
    theme_id = await _a_theme(server_url)
    works = await _the_works(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=works["Nighthawks"], position=0)
    await call(
        server_url,
        "art_theme",
        action="add",
        theme_id=theme_id,
        artwork_id=works["I Saw the Figure 5 in Gold"],
        position=1,
    )

    # Moved past the other rather than onto its position: positions are not
    # required to be unique, so "swap by claiming the same number" is not what
    # this action does, and asserting it would be asserting the tie-break.
    await call(server_url, "art_theme", action="reorder", theme_id=theme_id, artwork_id=works["Nighthawks"], position=7)

    payload, _ = await call(server_url, "art_theme", action="get", theme_id=theme_id)
    assert [work["title"] for work in payload["works"]] == ["I Saw the Figure 5 in Gold", "Nighthawks"]


async def test_works_sharing_a_position_fall_back_to_the_order_they_were_added(server_url):
    """Positions are curator-defined and not required to be unique.

    Two works can legitimately hold the same one, and the order then has to come
    from somewhere. Insertion order is the answer that does not surprise anyone,
    and pinning it here means it stays an answer rather than becoming whatever
    the storage layer happens to return.
    """
    theme_id = await _a_theme(server_url)
    works = await _the_works(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=works["Nighthawks"], position=3)
    await call(
        server_url,
        "art_theme",
        action="add",
        theme_id=theme_id,
        artwork_id=works["I Saw the Figure 5 in Gold"],
        position=3,
    )

    payload, _ = await call(server_url, "art_theme", action="get", theme_id=theme_id)

    assert [work["title"] for work in payload["works"]] == ["Nighthawks", "I Saw the Figure 5 in Gold"]


async def test_a_work_returned_to_unplaced_sorts_after_the_placed_ones(server_url):
    theme_id = await _a_theme(server_url)
    works = await _the_works(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=works["Nighthawks"], position=0)
    await call(
        server_url,
        "art_theme",
        action="add",
        theme_id=theme_id,
        artwork_id=works["I Saw the Figure 5 in Gold"],
        position=1,
    )

    # Omitting `position` is how a caller says "unplaced" — the curator has
    # expressed no order for this one, which is a real state and not an error.
    await call(server_url, "art_theme", action="reorder", theme_id=theme_id, artwork_id=works["Nighthawks"])

    payload, _ = await call(server_url, "art_theme", action="get", theme_id=theme_id)
    assert [work["title"] for work in payload["works"]] == ["I Saw the Figure 5 in Gold", "Nighthawks"]


async def test_removing_a_work_from_a_theme_leaves_the_work_in_the_catalogue(server_url, seeded_titles):
    theme_id = await _a_theme(server_url)
    works = await _the_works(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=works["Nighthawks"])

    _payload, errored = await call(server_url, "art_theme", action="remove", theme_id=theme_id, artwork_id=works["Nighthawks"])

    assert errored is False
    theme, _ = await call(server_url, "art_theme", action="get", theme_id=theme_id)
    assert theme["works"] == []
    catalogue, _ = await call(server_url, "art_catalogue", action="list")
    assert {work["title"] for work in catalogue["artworks"]} == set(seeded_titles)


async def test_a_walls_rotation_survives_the_round_trip(server_url, wall):
    """Values no default could produce, so a field dropped in the binding would show."""
    payload, errored = await call(
        server_url, "art_display", action="set_playback", wall_id=wall, rotation_interval_seconds=931, shuffle="in_order"
    )

    assert errored is False
    assert (payload["wall"]["rotation_interval_seconds"], payload["wall"]["shuffle"]) == (931, False)
    listed, _ = await call(server_url, "art_display", action="walls")
    assert (listed["walls"][0]["rotation_interval_seconds"], listed["walls"][0]["shuffle"]) == (931, False)


async def test_choosing_one_rotation_setting_leaves_the_other(server_url, wall):
    """The sentinel's whole reason: absent cannot mean "the default"."""
    await call(server_url, "art_display", action="set_playback", wall_id=wall, rotation_interval_seconds=931)

    payload, _ = await call(server_url, "art_display", action="set_playback", wall_id=wall, shuffle="shuffled")

    assert (payload["wall"]["rotation_interval_seconds"], payload["wall"]["shuffle"]) == (931, True)


async def test_the_deployment_default_is_said_in_words(server_url, wall):
    """This surface drops a null argument, so "the default" has to be something a caller can send."""
    await call(server_url, "art_display", action="set_playback", wall_id=wall, rotation_interval_seconds=931, shuffle="shuffled")

    payload, _ = await call(
        server_url, "art_display", action="set_playback", wall_id=wall, default_interval=True, shuffle="default"
    )

    assert (payload["wall"]["rotation_interval_seconds"], payload["wall"]["shuffle"]) == (None, None)


async def test_a_walls_shapes_survive_the_round_trip_and_any_removes_a_bound(server_url, wall):
    """`any` is the word for no limit, because this surface drops a null argument."""
    await call(server_url, "art_display", action="set_playback", wall_id=wall, rotation_interval_seconds=931)

    payload, errored = await call(server_url, "art_display", action="set_playback", wall_id=wall, tallest="4:5", widest="1:1")
    reopened, _ = await call(server_url, "art_display", action="set_playback", wall_id=wall, widest="any")

    assert errored is False
    assert (payload["wall"]["tallest"], payload["wall"]["widest"], payload["wall"]["shapes"]) == (
        "4:5",
        "1:1",
        "works from 4:5 to 1:1",
    )
    assert (reopened["wall"]["tallest"], reopened["wall"]["widest"]) == ("4:5", None)
    # The pace was not named, so it stayed.
    assert reopened["wall"]["rotation_interval_seconds"] == 931


async def test_a_walls_dark_hours_survive_the_round_trip_once_the_household_has_a_time_zone(server_url, wall):
    """Refused by the setting's name until it is set; then set, read back on the walls answer, and cleared by word."""
    refused, refused_flag = await call(
        server_url, "art_display", action="set_dark_hours", wall_id=wall, dark_from="21:00", dark_until="07:00"
    )
    await call(server_url, "art_settings", action="set", key="time_zone", value="Europe/London")

    payload, errored = await call(
        server_url, "art_display", action="set_dark_hours", wall_id=wall, dark_from="21:00", dark_until="07:00"
    )
    listed, _ = await call(server_url, "art_display", action="walls")
    cleared, _ = await call(server_url, "art_display", action="set_dark_hours", wall_id=wall, clear=True)

    assert refused_flag is True
    assert "TIME_ZONE" in refused["error"]
    assert errored is False
    hours = {"dark_from": "21:00", "dark_until": "07:00", "time_zone": "Europe/London", "not_applied": None}
    assert payload["wall"]["dark_hours"] == hours
    assert listed["walls"][0]["dark_hours"] == hours
    assert cleared["wall"]["dark_hours"] is None


@pytest.mark.parametrize(
    ("arguments", "said"),
    [
        ({"dark_from": "21:00"}, "Give both dark_from and dark_until"),
        ({"dark_from": "21:00", "dark_until": "07:00", "clear": True}, "not both"),
    ],
)
async def test_dark_hours_half_given_or_given_with_clear_are_refused(server_url, wall, arguments, said):
    await call(server_url, "art_settings", action="set", key="time_zone", value="Europe/London")

    payload, errored = await call(server_url, "art_display", action="set_dark_hours", wall_id=wall, **arguments)

    assert errored is True
    assert said in payload["error"]


async def test_an_interval_and_the_default_interval_together_are_refused(server_url, wall):
    await call(server_url, "art_display", action="set_playback", wall_id=wall, rotation_interval_seconds=931)

    payload, errored = await call(
        server_url, "art_display", action="set_playback", wall_id=wall, rotation_interval_seconds=47, default_interval=True
    )

    assert errored is True
    assert "not both" in payload["error"]
    walls, _ = await call(server_url, "art_display", action="walls")
    assert walls["walls"][0]["rotation_interval_seconds"] == 931


async def test_a_theme_takes_no_pace(server_url):
    """A theme has an order and is never shuffled; the refusal is what a caller still sending these meets."""
    theme_id = await _a_theme(server_url)

    payload, errored = await call(server_url, "art_theme", action="update", theme_id=theme_id, shuffle=False)

    assert errored is True
    assert "does not take 'shuffle'" in payload["error"]
    theme, _ = await call(server_url, "art_theme", action="update", theme_id=theme_id, name="Precisionists")
    assert not {"shuffle", "rotation_interval_seconds"} & set(theme["theme"])


async def test_renaming_a_theme_does_not_clear_its_description(server_url):
    """The sentinel's whole reason: null is meaningful, so absent cannot mean null."""
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_theme", action="update", theme_id=theme_id, description="Hopper and after")

    payload, _ = await call(server_url, "art_theme", action="update", theme_id=theme_id, name="Precisionists")

    assert payload["theme"]["name"] == "Precisionists"
    assert payload["theme"]["description"] == "Hopper and after"


async def test_activating_a_theme_puts_it_on_the_wall_rather_than_arming_a_later_sync(server_url, wall_settings, wall):
    """A curator who chose a theme and saw nothing happen would think this was broken."""
    first = await _a_theme(server_url, name="American Modernists")
    second = await _a_theme(server_url, name="Surrealists")

    payload, errored = await call(server_url, "art_display", action="activate", theme_id=second, wall_id=wall)

    assert errored is False
    # The result names the wall, so a caller reporting back can say which room.
    assert payload["wall"]["wall_id"] == wall

    listed, _ = await call(server_url, "art_theme", action="list")
    hung = {theme["theme_id"]: [entry["wall_id"] for entry in theme["hanging_on"]] for theme in listed["themes"]}
    assert hung[second] == [wall]
    assert hung[first] == []

    # The feed is what the wall reads, so this is where "on the wall" is true.
    assert json.loads(wall_settings.manifest_v2_path(wall).read_text())["playlist"]["id"] == second


async def test_activating_publishes_exactly_the_readiness_filtered_theme(
    server_url, wall_settings, service, wall, decodable_jpeg
):
    """The acceptance criterion, end to end: a switch is a filtered publish.

    One work made displayable and two left short, so the feed and the report
    have to disagree with the membership list in exactly the way the design says.
    """
    theme_id = await _a_theme(server_url)
    works = await _the_works(server_url)
    for artwork_id in works.values():
        await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=artwork_id)

    ready = works["Nighthawks"]
    source = service.add_source(
        artwork_id=ready,
        url="https://museum.example/nighthawks",
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        rights_status=RightsStatus.PUBLIC_DOMAIN,
        is_primary=True,
    )
    service.record_original(
        artwork_id=ready,
        source_id=source.id,
        path="raw/nighthawks.tif",
        width=6000,
        height=4000,
        byte_size=90_000_000,
        content_hash="hash-1",
        fetch_status=FetchStatus.OK,
    )
    service.record_mat_color(artwork_id=ready, hex_rgb="#27285b", method=MatMethod.VISION_MODEL)
    decodable_jpeg(wall_settings.art_root / "masters/nighthawks.jpg", width=400, height=300)
    service.record_rendition(
        artwork_id=ready,
        kind=RenditionKind.PRESENTATION_MASTER,
        target_width=7680,
        target_height=7680,
        path="masters/nighthawks.jpg",
    )

    payload, errored = await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)

    assert errored is False
    assert [entry["artwork_id"] for entry in payload["on_the_wall"]] == [ready]
    assert len(payload["not_on_the_wall"]) == 2
    assert payload["considered"] == 3
    # Exact-match, not a substring: this sentence is the only place a caller is
    # told how much of the theme is missing, and a substring assertion is blind
    # to exactly the drift that matters — a clause added, dropped, or doubled.
    assert payload["notice"] == (
        "1 of 3 works in this theme is on the wall; 2 are not currently displayable. See not_on_the_wall for each one and why."
    )

    # And the feed the wall reads carries exactly that one work.
    document = json.loads(wall_settings.manifest_v2_path(wall).read_text())
    assert list(document["works"]) == [ready]
    assert document["works"][ready]["label"]["title"] == "Nighthawks"


async def test_deleting_a_theme_that_is_hanging_somewhere_is_refused_and_names_the_wall(server_url, wall):
    """A wall losing its picture has to be a choice, and the curator has to know which wall.

    Refused whether or not another theme exists — that clause went with the
    promotion it guarded against. What the refusal owes instead is the room's own
    name, so a curator with three walls knows which one is in the way.
    """
    hanging = await _a_theme(server_url, name="American Modernists")
    await _a_theme(server_url, name="Surrealists")
    await call(server_url, "art_display", action="activate", theme_id=hanging, wall_id=wall)

    payload, errored = await call(server_url, "art_theme", action="delete", theme_id=hanging)

    assert errored is True
    walls, _ = await call(server_url, "art_display", action="walls")
    assert walls["walls"][0]["name"] in payload["error"]
    listed, _ = await call(server_url, "art_theme", action="list")
    assert len(listed["themes"]) == 2


async def test_a_theme_taken_down_becomes_deletable(server_url, wall):
    """The route out of the refusal, exercised through the surface that offers it.

    Deleting the last theme used to be permitted *because* nothing could take one
    down. `unhang` is what pays for the refusal being absolute, so it has to work
    from the same place the tip points at.
    """
    only = await _a_theme(server_url, name="American Modernists")
    await call(server_url, "art_display", action="activate", theme_id=only, wall_id=wall)

    _, refused = await call(server_url, "art_theme", action="delete", theme_id=only)
    assert refused is True

    _, errored = await call(server_url, "art_display", action="unhang", wall_id=wall)
    assert errored is False

    _, errored = await call(server_url, "art_theme", action="delete", theme_id=only)
    assert errored is False
    listed, _ = await call(server_url, "art_theme", action="list")
    assert listed["themes"] == []


async def test_taking_down_does_not_republish_the_wall(server_url, wall, wall_settings):
    """Taking a theme down is not an instruction to the wall.

    The wall goes on showing what it was showing: publishing an empty feed
    would blank it as a side effect of tidying up.
    """
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    published = wall_settings.manifest_v2_path(wall).read_text()

    payload, errored = await call(server_url, "art_display", action="unhang", wall_id=wall)

    assert errored is False
    # Exact-match: this sentence is the only thing telling a caller the wall did
    # not go blank, and a substring check is blind to a clause being dropped.
    assert payload["notice"] == (
        "Nothing is hanging there now. The wall goes on showing what it was showing until a theme is hung."
    )
    assert wall_settings.manifest_v2_path(wall).read_text() == published
    after, _ = await call(server_url, "art_display", action="walls")
    assert after["walls"][0]["hanging"] is None


async def test_taking_down_a_wall_holding_nothing_is_refused(server_url, wall):
    payload, errored = await call(server_url, "art_display", action="unhang", wall_id=wall)

    assert errored is True
    assert "nothing to take down" in payload["error"]


async def test_a_step_on_one_wall_leaves_another_where_it_was(server_url, ready_work, wall, wall_settings):
    """A `next` aimed at the living room moves the living room's picture alone.

    The study hangs the same theme, so its slots to come are rebuilt beside the
    living room's (the owner, 2026-10-13); the work on it now, and since when, stay.
    """
    added, errored = await call(server_url, "art_display", action="add_wall", name="Study")
    assert errored is False
    study = added["wall"]["wall_id"]
    theme_id = await _a_theme(server_url)
    for title in ("Automat", "Chop Suey"):
        await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=ready_work(title).id)
    for room in (wall, study):
        await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=room)
    on_the_study = _slot_now(wall_settings, study)

    stepped, errored = await call(server_url, "art_display", action="next", wall_id=wall)

    assert errored is False
    assert stepped["wall_id"] == wall
    assert _slot_now(wall_settings, study) == on_the_study


def _slot_now(wall_settings, wall_id):
    """The work a wall's feed shows now and since when: its first slot, which a republish keeps."""
    first = json.loads(wall_settings.manifest_v2_path(wall_id).read_text())["schedule"]["slots"][0]
    return first["work_id"], first["from"]


async def test_two_walls_may_hang_the_same_theme(server_url, wall):
    """No duplication, which is the property the removed boolean could not have."""
    added, _ = await call(server_url, "art_display", action="add_wall", name="Study")
    study = added["wall"]["wall_id"]
    theme_id = await _a_theme(server_url)

    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=study)

    listed, _ = await call(server_url, "art_theme", action="list")
    assert len(listed["themes"]) == 1
    assert {entry["wall_id"] for entry in listed["themes"][0]["hanging_on"]} == {wall, study}


async def test_a_theme_that_is_not_on_the_wall_can_be_deleted(server_url):
    await _a_theme(server_url, name="American Modernists")
    spare = await _a_theme(server_url, name="Surrealists")

    _payload, errored = await call(server_url, "art_theme", action="delete", theme_id=spare)

    assert errored is False
    listed, _ = await call(server_url, "art_theme", action="list")
    assert [theme["name"] for theme in listed["themes"]] == ["American Modernists"]


async def test_deleting_the_last_theme_leaves_the_wall_showing_what_it_had(server_url, wall_settings, wall):
    """Tidying the catalogue must not blank the wall as a side effect.

    Same posture as the server being stopped entirely: a Player runs off the
    last feed it has, which is normal operation rather than degradation.
    Publishing an empty feed here would be the server reaching over and
    turning the art off.
    """
    theme_id = await _a_theme(server_url)
    # Hung, then taken down: a sync no longer takes a theme, so the theme gets its
    # feed by being hung, and deletable by being taken down (which leaves the feed).
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    await call(server_url, "art_display", action="unhang", wall_id=wall)
    before = wall_settings.manifest_v2_path(wall).read_text()

    _payload, errored = await call(server_url, "art_theme", action="delete", theme_id=theme_id)

    assert errored is False
    listed, _ = await call(server_url, "art_theme", action="list")
    assert listed["themes"] == []
    assert wall_settings.manifest_v2_path(wall).read_text() == before


async def test_deleting_a_theme_with_works_in_it_leaves_the_works_alone(server_url, seeded_titles):
    await _a_theme(server_url, name="American Modernists")
    spare = await _a_theme(server_url, name="Surrealists")
    works = await _the_works(server_url)
    await call(server_url, "art_theme", action="add", theme_id=spare, artwork_id=works["Nighthawks"])

    _, errored = await call(server_url, "art_theme", action="delete", theme_id=spare)

    assert errored is False
    catalogue, _ = await call(server_url, "art_catalogue", action="list")
    assert {work["title"] for work in catalogue["artworks"]} == set(seeded_titles)


# -- the wall -------------------------------------------------------------------


async def test_status_says_plainly_that_a_walls_player_has_never_reported(server_url, services):
    """A wall a Player shows that has never reported, and the honest answer is to say so.

    Not a zero, not a green light: both would read as a reading. It has to be
    legible rather than look like a healthy wall.

    **And it names the wall**, which is what one heartbeat per wall bought: with
    two rooms the useful sentence is "the study has not reported", and one shared
    file could only ever have said that *something* had not. The wall is given a
    Player first: one with none is a step of setting up, never named as silent
    (the next test). The Player holds a token and reports:
    one still being set up makes the wall wait for it, which is said as that.
    """
    [only] = services.display.survey_walls()
    pi = services.clients.add_client(name="The Pi in the hall")
    services.clients.assign_wall(only.wall.id, client_id=pi.id, output="hdmi-a-1")
    services.access.issue(pi.id)
    services.clients.record_heartbeat(
        pi.id,
        {
            "reported_at": ambient.now().isoformat(),
            "outputs": [{"name": "hdmi-a-1", "kind": "framebuffer", "connected": True, "screen": [1920, 1080]}],
        },
    )

    payload, errored = await call(server_url, "art_display", action="status")

    assert errored is False
    [reading] = payload["walls"]
    assert reading["has_reported"] is False
    assert "display_plane_has_reported" not in reading, "the name wave 2b retired came back"
    assert reading["age_seconds"] is None
    assert "no Player has reported for this wall yet" in reading["observation"]
    assert payload["observation"] == (
        f"{reading['wall_name']!r} has not reported. Each wall's own reading says whether nothing was ever "
        "written, what could not be read, or when it last reported."
    )


async def test_status_never_names_a_wall_no_player_shows_as_not_reporting(server_url):
    """A wall with no Player is a step not yet taken (`vocabulary.json`'s `unassigned`), not a silent wall.

    The sentence is the health panel's own (`describe_wall_status`, shared), so
    the two surfaces are held to one string rather than to two copies of it.
    """
    from async_http import request

    payload, errored = await call(server_url, "art_display", action="status")

    assert errored is False
    [reading] = payload["walls"]
    assert reading["wall_name"] not in payload["observation"]
    assert payload["observation"] == "No Player shows a wall yet, so there is no report to read."
    assert payload["observation"] == (await request("GET", f"{server_url}/api/health")).json()["description"]


async def test_status_and_the_health_panel_state_the_same_picture_store_count(server_url, services):
    """The store's size reaches both surfaces, end to end, as the store's own walk counted it.

    Two pictures kept are four files, one per size. The value-for-value check
    is `test_surface_parity.py`'s; this is that both bindings are wired to it.
    """
    import httpx
    from fakes import a_decodable_jpeg

    for name in ("one", "two"):
        services.pictures.put("artic", f"https://museum.example/{name}", a_decodable_jpeg())

    payload, errored = await call(server_url, "art_display", action="status")
    async with httpx.AsyncClient(base_url=server_url, timeout=SUITE_REQUEST_SECONDS) as client:
        panel = (await client.get("/api/health")).json()["pictures"]

    assert errored is False
    assert payload["pictures"]["pictures_files"] == panel["pictures_files"] == 4
    assert payload["pictures"]["pictures_bytes"] == panel["pictures_bytes"] == services.pictures.size().pictures_bytes > 0


async def test_sync_names_every_work_that_will_not_be_on_the_wall(server_url, wall):
    """The seeded works have no originals, so a sync puts none of them up.

    That is the whole design under test: membership in the manifest IS
    readiness, and the cost of it is that a work can sit in a theme and never
    appear. This is where the product refuses to be silent about that.
    """
    theme_id = await _a_theme(server_url)
    works = await _the_works(server_url)
    for artwork_id in works.values():
        await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=artwork_id)

    # Hung first: `sync` republishes what is hanging and takes no theme of its own.
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)

    payload, errored = await call(server_url, "art_display", action="sync", wall_id=wall)

    assert errored is False
    assert payload["on_the_wall"] == []
    assert payload["considered"] == 3
    assert {entry["reason"] for entry in payload["not_on_the_wall"]} == {"no_original"}
    assert {entry["title"] for entry in payload["not_on_the_wall"]} == set(works)
    assert payload["notice"] == (
        "0 of 3 works in this theme are on the wall; 3 are not currently displayable, so the wall is dark. "
        "See not_on_the_wall for each one and why."
    )


async def test_an_empty_theme_syncs_and_says_so_rather_than_failing(server_url, wall):
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)

    payload, errored = await call(server_url, "art_display", action="sync", wall_id=wall)

    assert errored is False
    assert payload["on_the_wall"] == []
    assert payload["not_on_the_wall"] == []
    assert payload["considered"] == 0
    # The sentence this test's own name promises. Without it the empty case is
    # the one branch of the notice nothing reads — and it is the branch that
    # used to say "All 0 works in this theme are on the wall."
    assert payload["notice"] == "This theme holds no works yet, so nothing is on the wall."
    # No pointer at a field that is empty: there is nothing to look at.
    assert "not_on_the_wall" not in payload["notice"]


async def test_sync_reports_the_pace_the_wall_will_run_at(server_url, wall):
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_display", action="set_playback", wall_id=wall, rotation_interval_seconds=931, shuffle="in_order")
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)

    payload, _ = await call(server_url, "art_display", action="sync", wall_id=wall)

    assert payload["rotation"] == {"interval_seconds": 931, "shuffle": False, "arranged": False}


async def test_sync_writes_the_feed_a_player_reads(server_url, wall_settings, wall):
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    # Taken from under the wall, so what is read back is what the sync wrote.
    wall_settings.manifest_v2_path(wall).unlink()

    await call(server_url, "art_display", action="sync", wall_id=wall)

    document = json.loads(wall_settings.manifest_v2_path(wall).read_text())
    assert document["playlist"]["id"] == theme_id
    assert document["schema"]["major"] == 2


async def test_next_republishes_and_does_not_claim_the_wall_changed(server_url, ready_work, wall, wall_settings):
    theme_id = await _a_theme(server_url)
    for title in ("Automat", "Chop Suey"):
        await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=ready_work(title).id)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)

    payload, errored = await call(server_url, "art_display", action="next", wall_id=wall)

    assert errored is False
    feed = json.loads(wall_settings.manifest_v2_path(wall).read_text())
    assert payload["artwork_id"] == feed["schedule"]["slots"][0]["work_id"]
    assert "not a confirmation" in payload["notice"]


async def test_next_on_a_wall_with_nothing_hung_is_refused_by_name(server_url, wall):
    payload, errored = await call(server_url, "art_display", action="next", wall_id=wall)

    assert errored is True
    assert "Hang a theme there first" in payload["error"]


async def test_show_now_starts_the_wall_with_the_work_and_next_moves_on_from_it(server_url, ready_work, wall):
    theme_id = await _a_theme(server_url)
    for title in ("Automat", "Chop Suey"):
        await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=ready_work(title).id)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    work = ready_work("Nighthawks")

    first, _ = await call(server_url, "art_display", action="show_now", wall_id=wall, artwork_id=work.id)
    second, _ = await call(server_url, "art_display", action="next", wall_id=wall)

    assert first["artwork_id"] == work.id
    # A work from outside the theme is shown for one slot, so moving on leaves it.
    assert second["artwork_id"] != work.id


async def test_show_now_reaches_the_feed(server_url, wall_settings, ready_work, wall):
    """The one hop that makes it real: it has to be in the feed the Player polls."""
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=ready_work("Chop Suey").id)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    work = ready_work("Automat")

    await call(server_url, "art_display", action="show_now", wall_id=wall, artwork_id=work.id)

    feed = json.loads(wall_settings.manifest_v2_path(wall).read_text())
    assert feed["schedule"]["slots"][0]["work_id"] == work.id


async def test_a_theme_with_nothing_missing_says_so_in_full(server_url, service, ready_work, wall):
    """The clean branch of the notice, which nothing else reads.

    It exists precisely so that "12 of 12" is what makes "9 of 12" legible — a
    message that appeared only on trouble would train a reader to take its
    absence as reassurance. Pinned exact-match, and asserted to carry no pointer
    at an empty field.
    """
    theme_id = await _a_theme(server_url)
    for title in ("Automat", "Chop Suey"):
        work = ready_work(title)
        await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=work.id)

    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)

    payload, errored = await call(server_url, "art_display", action="sync", wall_id=wall)

    assert errored is False
    assert payload["not_on_the_wall"] == []
    assert payload["considered"] == 2
    assert payload["notice"] == "All 2 works in this theme are on the wall."
    assert "not_on_the_wall" not in payload["notice"]


async def test_showing_an_archived_work_is_refused_rather_than_shown(server_url, service, wall):
    """An archived work is out of circulation, so a feed naming one would be wrong."""
    works = await _the_works(server_url)
    service.archive_artwork(works["Nighthawks"])

    payload, errored = await call(server_url, "art_display", action="show_now", wall_id=wall, artwork_id=works["Nighthawks"])

    assert errored is True
    assert "archived" in payload["error"]


# -- scenes ---------------------------------------------------------------------


async def test_an_agent_can_show_a_work_per_wall_together_and_release_it(server_url, wall_settings, ready_work, wall):
    """Every scene act through the tool surface, with a non-default length, ending at the feed the Player polls."""
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=ready_work("Chop Suey").id)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    dali = ready_work("Dalí")

    draft, _ = await call(server_url, "art_display", action="draft_scene")
    pinned, errored = await call(
        server_url, "art_display", action="pin_scene", scene_id=draft["scene_id"], wall_id=wall, artwork_id=dali.id
    )
    assert errored is False
    assert [(entry["wall_id"], entry["artwork_id"], entry["title"]) for entry in pinned["walls"]] == [(wall, dali.id, "Dalí")]
    feed = json.loads(wall_settings.manifest_v2_path(wall).read_text())
    assert feed["staging"] == [dali.id]

    applied, _ = await call(
        server_url, "art_display", action="apply_scene", scene_id=draft["scene_id"], lifetime="preview", minutes=7
    )
    assert (applied["status"], applied["lifetime"]) == ("live", "preview")
    # Seven, not the default twenty: the length reached the service through the binding.
    span = datetime.fromisoformat(applied["until"]) - datetime.fromisoformat(applied["starts_at"])
    assert span.total_seconds() == 7 * 60
    feed = json.loads(wall_settings.manifest_v2_path(wall).read_text())
    assert feed["scene"]["work_id"] == dali.id
    listed, _ = await call(server_url, "art_display", action="scenes")
    assert listed["live"]["scene_id"] == draft["scene_id"]
    assert listed["draft"] is None

    released, _ = await call(server_url, "art_display", action="release_scene", scene_id=draft["scene_id"])
    assert released["status"] == "ended"
    assert released["ended_at"] is not None
    assert "scene" not in json.loads(wall_settings.manifest_v2_path(wall).read_text())


async def test_a_scene_is_unpinned_and_discarded_through_the_surface(server_url, wall_settings, ready_work, wall):
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=ready_work("Chop Suey").id)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    draft, _ = await call(server_url, "art_display", action="draft_scene")
    await call(
        server_url, "art_display", action="pin_scene", scene_id=draft["scene_id"], wall_id=wall, artwork_id=ready_work("Dalí").id
    )

    unpinned, _ = await call(server_url, "art_display", action="unpin_scene", scene_id=draft["scene_id"], wall_id=wall)
    assert unpinned["walls"] == []
    discarded, _ = await call(server_url, "art_display", action="discard_scene", scene_id=draft["scene_id"])
    assert discarded["discarded"] == draft["scene_id"]
    listed, _ = await call(server_url, "art_display", action="scenes")
    assert (listed["live"], listed["draft"]) == (None, None)


async def test_a_scene_refusal_reaches_the_agent_in_the_services_words(server_url, ready_work, wall):
    theme_id = await _a_theme(server_url)
    await call(server_url, "art_theme", action="add", theme_id=theme_id, artwork_id=ready_work("Chop Suey").id)
    await call(server_url, "art_display", action="activate", theme_id=theme_id, wall_id=wall)
    draft, _ = await call(server_url, "art_display", action="draft_scene")
    plain = ready_work("Plain", master=False)

    pinned, _ = await call(
        server_url, "art_display", action="pin_scene", scene_id=draft["scene_id"], wall_id=wall, artwork_id=plain.id
    )
    released, _ = await call(server_url, "art_display", action="release_scene", scene_id=draft["scene_id"])

    assert pinned["success"] is False
    assert "cannot be shown on the wall" in pinned["error"]
    assert released["success"] is False
    assert "nothing to release" in released["error"]
