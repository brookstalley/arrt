"""A wall is drawn as it hangs in the room, and changed in one act, in a real browser.

`experience-vision.md` § Walls. What is held here is what a drawing can get wrong
and still read well: a frame of the wrong shape, a work laid out as no Player lays
it, a label card the room has not got, a floor below the fold, a lit room in its
dark hours. The words for each state are `test_walls_lead_with_the_work.py`'s and
`test_walls_last_and_next.py`'s; how a hang is said is `test_the_walls.py`'s.
"""

import json
import re
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from arrt_contract import root
from hang_sheet import choice, hang, hang_button, open_sheet
from playwright.sync_api import expect

from arrt import clock as ambient
from arrt.persistence.discovery_records import InitiatedBy
from arrt.persistence.records import MatMethod, RenditionKind

WIDE = (1440, 900)
PHONE = (390, 844)

LANDSCAPE = (3840, 2160)
PORTRAIT = (2160, 3840)

#: The mats a Player that does not know its screen's density draws, which is what
#: the page can know: no report carries a density.
LAYOUTS = [
    vector
    for vector in json.loads((root() / "vectors" / "mat-geometry.json").read_text(encoding="utf-8"))["vectors"]
    if vector["input"]["pixels_per_inch"] is None
]


@pytest.fixture
def shown(work_with_an_image, service, settings, decodable_jpeg):
    """A work a wall can show: its image on disk, a mat colour, and a presentation master."""

    def _work(title, *, width=1600, height=1200):
        work = work_with_an_image(title=title, width=width, height=height)
        service.record_mat_color(artwork_id=work.id, hex_rgb="#27285b", method=MatMethod.VISION_MODEL)
        presented = f"presentation/{work.id}.jpg"
        decodable_jpeg(settings.art_root / presented, width=400, height=300)
        service.record_rendition(
            artwork_id=work.id, kind=RenditionKind.PRESENTATION_MASTER, target_width=7680, target_height=7680, path=presented
        )
        return work

    return _work


@pytest.fixture
def a_theme_of(services):
    def _theme(name, *works):
        theme = services.display.add_theme(name=name)
        for work in works:
            services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
        return theme

    return _theme


@pytest.fixture
def the_wall(services, a_player_shows):
    wall = services.display.survey_walls()[0].wall
    a_player_shows(wall.id)
    return services.display.get_wall(wall.id)


def report(services, wall, state, work=None, *, screen=LANDSCAPE, since=timedelta(minutes=5)):
    """The wall's Player saying what its screen is doing, and how big that screen is."""
    now = ambient.now()
    services.display.record_heartbeat(
        wall.id,
        {
            "reported_at": now.isoformat(timespec="seconds"),
            "current_work_id": work.id if work else None,
            "schema": {"major": 1, "minor": 3},
            "display_state": {
                "state": state,
                "work_id": work.id if work else None,
                "since": (now - since).isoformat(timespec="seconds"),
            },
            "capabilities": {
                "screen": {"width_px": screen[0], "height_px": screen[1]},
                "backend": "framebuffer",
                "label_modes": ["none"],
                "manifest_majors": [2, 1],
            },
        },
    )


def section(ui, name):
    return ui.page.locator("section.wall", has=ui.page.get_by_role("heading", name=name, exact=True))


def open_walls(ui):
    ui.open("#walls")
    ui.page.locator("section.wall .wall-controls").first.wait_for()


def box(locator):
    """Where it is drawn now, once it is."""
    expect(locator).to_be_visible()
    return locator.evaluate("n => { const b = n.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }")


# -- the drawing ---------------------------------------------------------------------


@pytest.mark.parametrize("window", [WIDE, PHONE], ids=["wide", "phone"])
@pytest.mark.parametrize("screen", [LANDSCAPE, PORTRAIT], ids=["landscape", "portrait"])
def test_the_wall_its_frame_its_label_and_the_floor_fit_the_first_screenful(
    ui, services, the_wall, shown, a_theme_of, window, screen
):
    """Seen together before anything is scrolled, with the wall's name showing under the floor.

    With a title too long for its label, which is what pushes a floor off a page.
    And large enough to look at: a frame that fits because it is a stamp is the
    other way to get this wrong.
    """
    work = shown(
        "Composition with Large Red Plane, Yellow, Black, Gray, and Blue, after a Drawing Made in a Garden at Night, in 1921"
    )
    services.display.activate_theme(a_theme_of("Winter", work).id, wall_id=the_wall.id)
    report(services, the_wall, "showing_art", work, screen=screen)
    ui.page.set_viewport_size({"width": window[0], "height": window[1]})
    open_walls(ui)

    lead = section(ui, the_wall.name).locator(".wall-now")
    left, _, width, height = box(lead.locator(".wall-frame"))
    assert left >= 0
    assert left + width <= window[0]
    # On a phone the bar of rooms covers the foot of the window.
    foot = window[1] if window == WIDE else box(ui.page.locator("nav.front"))[1]
    for part in (lead.locator(".wall-frame"), lead.locator(".wall-now-label"), lead, section(ui, the_wall.name).locator("h2")):
        _, part_top, _, part_height = box(part)
        assert part_top + part_height <= foot, f"{part} ends at {part_top + part_height}, under {foot}"
    assert max(width / window[0], height / window[1]) >= 0.4, f"the frame is {width} by {height}"
    assert ui.page.evaluate("document.documentElement.scrollWidth") <= window[0]


@pytest.mark.parametrize("vector", LAYOUTS, ids=[vector["name"] for vector in LAYOUTS])
def test_the_frame_is_the_screens_shape_and_the_work_lies_where_a_player_lays_it(
    ui, services, the_wall, shown, a_theme_of, vector
):
    """The contract's own layouts, measured on the page: a portrait screen drawn portrait, and the real mat.

    A wall that leaves its mat to its Player (`mat_mode` null) is the
    `proportional` ones, which is what a Player then draws.
    """
    given, expected = vector["input"], vector["expect"]
    screen = (given["screen"]["width_px"], given["screen"]["height_px"])
    size = (given["work"]["width_px"], given["work"]["height_px"])
    work = shown("Nighthawks", width=size[0] // 10, height=size[1] // 10)
    services.display.activate_theme(a_theme_of("Winter", work).id, wall_id=the_wall.id)
    services.display.set_mat_mode(the_wall.id, None if given["mat_mode"] == "proportional" else given["mat_mode"])
    report(services, the_wall, "showing_art", work, screen=screen)

    def as_large_as_the_vector(route):
        answered = route.fetch()
        body = answered.json()
        body["original"] |= {"width": size[0], "height": size[1]}
        route.fulfill(response=answered, json=body)

    ui.page.route(re.compile(rf"/api/works/{work.id}$"), as_large_as_the_vector)
    open_walls(ui)

    lead = section(ui, the_wall.name).locator(".wall-now")
    left, top, width, height = box(lead.locator(".wall-now-picture"))
    assert width / height == pytest.approx(screen[0] / screen[1], rel=0.01)
    for part, laid in ((".wall-now-picture img", expected["work"]), (".wall-now-picture .wall-mat", expected["mat"])):
        if laid is None:
            expect(lead.locator(part)).to_be_hidden()
            continue
        at = box(lead.locator(part))
        drawn = [(at[0] - left) / width, (at[1] - top) / height, at[2] / width, at[3] / height]
        told = [laid["left"] / screen[0], laid["top"] / screen[1], laid["width"] / screen[0], laid["height"] / screen[1]]
        assert drawn == pytest.approx(told, abs=0.004), part


def test_the_label_is_a_card_only_where_a_label_panel_shows_one_in_the_room(ui, services, the_wall, shown, a_theme_of):
    """The same words either way; a card drawn where there is none would be a claim about the room."""
    work = shown("Nighthawks")
    services.display.activate_theme(a_theme_of("Winter", work).id, wall_id=the_wall.id)
    report(services, the_wall, "showing_art", work)
    open_walls(ui)
    label = section(ui, the_wall.name).locator(".wall-now-label")
    expect(label).to_contain_text("Nighthawks", use_inner_text=True)
    expect(label.locator(".wall-card")).to_have_count(0)

    [player] = [view.client for view in services.clients.list_clients()]
    services.clients.add_label(the_wall.id, client_id=player.id, output="epd-0")
    ui.page.reload()
    expect(label.locator(".wall-card")).to_contain_text("Nighthawks", use_inner_text=True)


def test_a_dark_screen_is_drawn_dim_and_a_lit_one_is_not(ui, services, the_wall, shown, a_theme_of):
    """The work it showed last, dimmed, so it is not taken for what is there now."""
    work = shown("Nighthawks")
    services.display.activate_theme(a_theme_of("Winter", work).id, wall_id=the_wall.id)
    report(services, the_wall, "showing_art", work)
    open_walls(ui)
    picture = section(ui, the_wall.name).locator(".wall-now-picture img")
    expect(picture).to_have_css("opacity", "1")

    report(services, the_wall, "dark")
    ui.page.reload()
    expect(section(ui, the_wall.name).locator(".wall-now")).to_have_attribute("data-state", "dark")
    expect(picture).to_have_css("opacity", "0.4")


# -- dark hours, and a scene that meets them --------------------------------------------

#: Far from any runner's own zone, so a time written in the browser's zone is a different one.
FAR_EAST = "Pacific/Kiritimati"


def dark_hours(services, wall, *, starts, ends):
    """Dark hours that start and end that long from now; the two instants, to the minute."""
    services.settings.set("time_zone", FAR_EAST, surface=InitiatedBy.WEB_UI)
    local = ambient.now().astimezone(ZoneInfo(FAR_EAST)).replace(second=0, microsecond=0)
    begin, end = local + starts, local + ends
    services.display.set_dark_hours(wall.id, dark_from=f"{begin:%H:%M}", dark_until=f"{end:%H:%M}")
    return begin, end


def clock(ui, moment, zone=None):
    """The time of day the page writes for that instant."""
    return ui.page.evaluate(
        "([iso, zone]) => new Date(iso).toLocaleTimeString(undefined, {timeStyle: 'short', timeZone: zone || undefined})",
        [moment.isoformat(), zone],
    )


def ground(ui, wall):
    """How light the plaster behind the frame is, 0 to 255: the pixel the screen draws, not the rule that asks for it."""
    from io import BytesIO

    from PIL import Image

    left, top, _, _ = box(section(ui, wall.name).locator(".wall-now"))
    shot = Image.open(BytesIO(ui.page.screenshot(clip={"x": left + 4, "y": top + 160, "width": 4, "height": 4}))).convert("L")
    return shot.getpixel((1, 1))


def test_a_wall_in_its_dark_hours_is_drawn_in_low_light_and_a_lit_one_is_not(ui, services, the_wall, shown, a_theme_of):
    work = shown("Nighthawks")
    services.display.activate_theme(a_theme_of("Winter", work).id, wall_id=the_wall.id)
    report(services, the_wall, "showing_art", work)
    ui.page.emulate_media(color_scheme="light")
    open_walls(ui)
    lit = ground(ui, the_wall)

    dark_hours(services, the_wall, starts=timedelta(minutes=-30), ends=timedelta(hours=2))
    ui.page.reload()
    expect(section(ui, the_wall.name).locator(".wall-dark-by-schedule")).to_be_visible()
    low = ground(ui, the_wall)
    assert lit > 200, f"by day the plaster is {lit}"
    assert low < 90, f"in its dark hours the plaster is {low}"


@pytest.fixture
def a_scene_on(services):
    """A scene showing `work` on the wall for `minutes`; when it ends."""

    def _scene(wall, work, minutes):
        scene = services.display.draft_scene().scene
        services.display.pin_scene(scene.id, wall.id, work.id)
        return services.display.apply_scene(scene.id, lifetime="preview", minutes=minutes).scene.until

    return _scene


@pytest.mark.parametrize(
    ("starts", "ends", "minutes", "words"),
    [
        (30, 180, 60, "A scene shows Automat here until the wall goes dark at {dark}."),
        (90, 180, 60, "A scene shows Automat here until {end}."),
        (-30, 20, 60, "A scene shows Automat here from {lit}, when the wall lights again, until {end}."),
        (-30, 180, 60, None),
    ],
    ids=["dark-before-it-ends", "dark-after-it-ends", "dark-now-and-lit-before-it-ends", "dark-now-and-past-its-end"],
)
def test_a_scenes_line_never_names_an_end_after_the_wall_has_gone_dark(
    ui, services, the_wall, shown, a_theme_of, a_scene_on, starts, ends, minutes, words
):
    """A wall's dark hours are cut out of its scene, so the end said is whichever comes first on this wall."""
    hung, pinned = shown("Nighthawks"), shown("Automat")
    services.display.activate_theme(a_theme_of("Winter", hung).id, wall_id=the_wall.id)
    report(services, the_wall, "showing_art", hung)
    dark, lit = dark_hours(services, the_wall, starts=timedelta(minutes=starts), ends=timedelta(minutes=ends))
    until = a_scene_on(the_wall, pinned, minutes)
    open_walls(ui)

    line = section(ui, the_wall.name).locator(".wall-scene")
    if words is None:
        # The scene is live and above the walls, so its absence here is not a page still on its way.
        expect(ui.page.locator("section.scene .scene-span")).to_be_visible()
        expect(line).to_have_count(0)
        return
    said = words.format(dark=clock(ui, dark, FAR_EAST), lit=clock(ui, lit, FAR_EAST), end=clock(ui, until))
    expect(line).to_have_text(re.compile("^" + re.escape(said)), use_inner_text=True)


def test_a_live_scene_shows_the_work_on_each_wall_beside_its_words(ui, services, the_wall, shown, a_theme_of, a_scene_on):
    hung, pinned = shown("Nighthawks"), shown("Automat")
    services.display.activate_theme(a_theme_of("Winter", hung).id, wall_id=the_wall.id)
    a_scene_on(the_wall, pinned, 60)
    open_walls(ui)

    entry = ui.page.locator(f"section.scene li[data-wall='{the_wall.id}']")
    expect(entry.locator("img")).to_have_attribute("src", f"/api/works/{pinned.id}/thumbnail")
    expect(entry).to_contain_text("Automat on The wall", use_inner_text=True)


# -- hanging something else, and putting it back ---------------------------------------------


def test_a_theme_pressed_in_the_sheet_can_be_put_back_with_one_more_press(ui, services, the_wall, shown, a_theme_of):
    winter, spring = a_theme_of("Winter", shown("Nighthawks")), a_theme_of("Spring", shown("Automat"))
    services.display.activate_theme(winter.id, wall_id=the_wall.id)
    open_walls(ui)
    hanging = section(ui, the_wall.name).locator(".wall-hanging")

    hang(ui, the_wall.name, "Spring")
    expect(hanging).to_contain_text("Hanging Spring", use_inner_text=True)
    assert services.display.hanging_on(the_wall.id).id == spring.id
    # The keyboard is where it was, on the act that was pressed, which the page has drawn again.
    expect(hang_button(ui, the_wall.name)).to_be_focused()

    ui.page.get_by_role("button", name="Put Winter back on The wall").click()
    expect(hanging).to_contain_text("Hanging Winter", use_inner_text=True)
    assert services.display.hanging_on(the_wall.id).id == winter.id


def test_works_chosen_for_the_wall_can_be_put_back_after_a_theme_replaces_them(ui, services, the_wall, shown, a_theme_of):
    """The server forgets a selection no wall hangs, so which works they were is read before the hang."""
    chosen = [shown("Nighthawks"), shown("Automat")]
    services.display.hang_selection([work.id for work in chosen], wall_id=the_wall.id)
    a_theme_of("Spring", shown("Gas"))
    open_walls(ui)

    hang(ui, the_wall.name, "Spring")
    ui.page.get_by_role("button", name="Put the 2 works back on The wall").click()

    expect(section(ui, the_wall.name).locator(".wall-hanging")).to_contain_text(
        "Hanging a selection of 2 works", use_inner_text=True
    )
    hung = services.display.hanging_on(the_wall.id)
    assert list(services.display.theme_work_ids(hung.id)) == [work.id for work in chosen]


def test_nothing_is_offered_back_where_nothing_hung_before(ui, services, the_wall, shown, a_theme_of):
    """There is no act that takes a wall back to nothing, so none is offered."""
    a_theme_of("Spring", shown("Gas"))
    open_walls(ui)

    hang(ui, the_wall.name, "Spring")
    expect(section(ui, the_wall.name).locator(".wall-said")).to_contain_text("Spring is hung on The wall.", use_inner_text=True)
    expect(ui.page.get_by_role("button", name=re.compile(r"^Put .* back"))).to_have_count(0)


def test_one_work_is_found_in_the_sheet_and_hung_by_itself(ui, services, the_wall, shown):
    shown("Automat")
    gas = shown("Gas")
    open_walls(ui)

    sheet = open_sheet(ui, the_wall.name)
    # What arrived last is offered before anything is typed.
    expect(choice(sheet, "Automat")).to_have_count(1)
    sheet.get_by_label("Search your collection").fill("Gas")
    expect(choice(sheet, "Automat")).to_have_count(0)
    choice(sheet, "Gas").click()

    expect(section(ui, the_wall.name).locator(".wall-hanging")).to_have_text("Hanging Gas by itself.", use_inner_text=True)
    hung = services.display.hanging_on(the_wall.id)
    assert list(services.display.theme_work_ids(hung.id)) == [gas.id]


def test_a_slow_answer_to_words_since_typed_over_never_replaces_the_later_one(ui, the_wall, shown):
    shown("Automat")
    shown("Gas")
    open_walls(ui)
    sheet = open_sheet(ui, the_wall.name)
    expect(choice(sheet, "Automat")).to_have_count(1)
    held = []

    def hold(route):
        held.append(route)

    ui.page.route(re.compile(r"/api/works\?.*q=Automat"), hold)

    query = sheet.get_by_label("Search your collection")
    query.fill("Automat")
    query.press("Enter")
    query.fill("Gas")
    query.press("Enter")
    expect(choice(sheet, "Automat")).to_have_count(0)
    expect(choice(sheet, "Gas")).to_have_count(1)
    assert len(held) == 1, "the first search was never asked, so nothing was slow"
    with ui.page.expect_response(re.compile(r"/api/works\?.*q=Automat")):
        held[0].continue_()
    ui.page.wait_for_timeout(300)  # sleep: proves a late answer changes nothing, which no condition can be waited on for

    expect(choice(sheet, "Gas")).to_have_count(1)
    expect(choice(sheet, "Automat")).to_have_count(0)


# -- a change of work, and several walls ------------------------------------------------------


@pytest.mark.parametrize(("motion", "eases"), [("no-preference", "wall-changes"), ("reduce", "none")])
def test_a_change_of_work_eases_in_and_moves_neither_the_keyboard_nor_the_page(
    ui, services, the_wall, shown, a_theme_of, motion, eases
):
    ui.page.emulate_media(reduced_motion=motion)
    nighthawks, automat = shown("Nighthawks"), shown("Automat")
    services.display.activate_theme(a_theme_of("Winter", nighthawks, automat).id, wall_id=the_wall.id)
    report(services, the_wall, "showing_art", nighthawks)
    open_walls(ui)
    lead = section(ui, the_wall.name).locator(".wall-now")
    # The page as it opens moves nothing: only a change does.
    expect(lead.locator(".wall-now-picture img")).to_have_css("animation-name", "none")
    skip = ui.page.get_by_role("button", name=f"Skip the work on {the_wall.name}")
    skip.click()
    expect(section(ui, the_wall.name).locator(".wall-said")).to_contain_text("Skipped.", use_inner_text=True)
    before = ui.page.evaluate("scrollY")

    report(services, the_wall, "showing_art", automat)
    expect(lead.locator("h3")).to_have_text("Automat", use_inner_text=True)
    expect(lead.locator(".wall-now-picture img")).to_have_css("animation-name", eases)
    expect(skip).to_be_focused()
    assert ui.page.evaluate("scrollY") == before


def test_several_walls_are_named_at_the_top_and_a_name_goes_to_its_wall(ui, services, the_wall):
    """To the wall, which is drawn above its name: the top of the drawing is in the window, and its name has the keyboard."""
    open_walls(ui)
    names = ui.page.get_by_role("navigation", name="Your walls")
    expect(names).to_have_count(0)

    services.display.add_wall(name="Attic")
    services.display.add_wall(name="Study")
    ui.page.reload()
    expect(names.get_by_role("link")).to_have_text(["Attic", "Study", the_wall.name], use_inner_text=True)
    names.get_by_role("link", name="Study").click()

    study = section(ui, "Study")
    expect(study.locator("h2")).to_be_focused()
    _, top, _, height = box(study.locator(".wall-now"))
    assert -2 <= top <= 40, f"the wall starts at {top}"
    assert top + height < ui.page.viewport_size["height"]


def test_a_name_goes_to_the_top_of_a_wall_in_low_light_too(ui, services, the_wall, shown, a_theme_of):
    """A dark wall's words start clear of its floor, and that space is no reason to cut the top off its drawing."""
    work = shown("Nighthawks")
    services.display.activate_theme(a_theme_of("Winter", work).id, wall_id=the_wall.id)
    report(services, the_wall, "dark")
    dark_hours(services, the_wall, starts=timedelta(minutes=-30), ends=timedelta(hours=2))
    services.display.add_wall(name="Attic")
    services.display.add_wall(name="Zoo")
    open_walls(ui)
    ui.page.get_by_role("navigation", name="Your walls").get_by_role("link", name=the_wall.name).click()

    wall = section(ui, the_wall.name)
    expect(wall.locator("h2")).to_be_focused()
    expect(wall.locator(".wall-dark-by-schedule")).to_be_visible()
    _, top, _, _ = box(wall.locator(".wall-now"))
    assert -2 <= top <= 40, f"the wall starts at {top}"
