"""What a hang would do, said before it is done and where it is done, in a real browser.

Three things a person used to find out afterwards, on Walls, or never: that a work is too
small for a wall, that a wall will not follow the order they put a theme in, and that a
lone work has nothing after it. The server is the real one throughout.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from hang_sheet import choice, hang, open_sheet, the_walls, wall_to_press
from playwright.sync_api import expect
from wall_page import LANDSCAPE, open_walls, report, section

from arrt.programming.adequacy import too_small

SMALL = "Small for this wall: it fills less than half of the space inside the mat."


@pytest.fixture
def the_wall(services, a_player_shows):
    wall = services.display.survey_walls()[0].wall
    a_player_shows(wall.id)
    return services.display.get_wall(wall.id)


@pytest.fixture
def a_wide_wall(services, the_wall, shown):
    """The wall with a work on it, whose Player has said its screen is a 4K television's."""
    services.display.hang_selection([shown("Snow").id], wall_id=the_wall.id)
    report(services, the_wall, "dark", screen=LANDSCAPE)
    return the_wall


# -- too small -------------------------------------------------------------------------


def test_the_page_draws_the_line_where_the_server_does(ui):
    """The page judges a work on a wall it is not on yet, and the server judges it once it is there."""
    screens = [(3840, 2160), (2160, 3840), (1920, 1080), (1920, 1200), (1080, 1920)]
    works = [(w, h) for w in (300, 939, 940, 1000, 1789, 1790, 4000) for h in (300, 700, 889, 890, 939, 940, 3000)]
    cases = [[screen, work] for screen in screens for work in works]
    ui.open("#walls")
    said = ui.page.evaluate(
        """async (cases) => {
          const { smallOn } = await import("/static/core/mat.js");
          const size = ([width, height]) => ({ width, height });
          return cases.map(([screen, work]) => smallOn(size(screen), size(work)));
        }""",
        cases,
    )
    judged = [too_small(tuple(screen), tuple(work)) for screen, work in cases]
    assert said == judged
    assert {True, False} == set(judged)


def test_the_walls_a_work_can_hang_on_say_which_it_would_be_small_on(ui, services, a_player_shows, a_wide_wall, shown):
    study = services.display.add_wall(name="Study")
    a_player_shows(study.id, name="Study Pi")
    report(services, study, "dark", screen=(1280, 720))
    services.display.hang_selection([shown("Rain").id], wall_id=study.id)
    small = shown("Postcard", width=900, height=600)
    ui.open(f"#work/{small.id}")
    ui.page.locator(".label-acts").get_by_role("button", name="Hang…").click()

    expect(wall_to_press(ui, a_wide_wall.name)).to_contain_text(SMALL)
    expect(wall_to_press(ui, "Study")).to_be_visible()
    expect(wall_to_press(ui, "Study")).not_to_contain_text("Small for this wall")
    # Heard with the wall, and seen: the work is drawn at the size it would be.
    expect(the_walls(ui).get_by_role("button", name=re.compile(f"on {a_wide_wall.name}.*less than half"))).to_have_count(1)
    share = """(button) => {
      const across = (part) => button.querySelector(part).getBoundingClientRect().width;
      return across("img") / across(".wall-now-picture");
    }"""
    assert wall_to_press(ui, a_wide_wall.name).evaluate(share) < 0.3
    assert wall_to_press(ui, "Study").evaluate(share) > 0.6


def test_a_wall_s_own_sheet_says_it_of_each_work(ui, a_wide_wall, shown):
    shown("Postcard", width=900, height=600)
    shown("Mural", width=6000, height=4000)
    open_walls(ui)
    sheet = open_sheet(ui, a_wide_wall.name)

    expect(choice(sheet, "Postcard")).to_contain_text("small for this wall")
    expect(choice(sheet, "Postcard")).to_have_accessible_name(re.compile("small for this wall$"))
    expect(choice(sheet, "Mural")).to_be_visible()
    expect(choice(sheet, "Mural")).not_to_contain_text("small for this wall")


def test_a_theme_s_page_says_how_many_of_its_works_would_be(ui, services, a_player_shows, a_wide_wall, shown, a_theme_of):
    study = services.display.add_wall(name="Study")
    a_player_shows(study.id, name="Study Pi")
    report(services, study, "dark", screen=(1280, 720))
    services.display.hang_selection([shown("Rain").id], wall_id=study.id)
    theme = a_theme_of("Cards", shown("Postcard", width=900, height=600), shown("Mural", width=6000, height=4000))
    ui.open(f"#theme/{theme.id}")
    ui.page.get_by_role("button", name=re.compile("^Hang")).first.click()
    dialog = ui.page.locator("dialog[open]")

    on_it = dialog.get_by_role("checkbox", name=a_wide_wall.name)
    expect(on_it).to_have_accessible_description(re.compile("1 of its works is small there"))
    expect(dialog.get_by_role("checkbox", name="Study")).not_to_have_accessible_description(re.compile("small there"))
    # The question that follows says it too, of the wall it is so of.
    dialog.get_by_text(a_wide_wall.name, exact=True).click()
    dialog.get_by_role("button", name="Hang", exact=True).click()
    expect(ui.page.locator("dialog[open]")).to_contain_text("1 of its works is small there")


# -- the order of the show ----------------------------------------------------------------


@pytest.fixture
def an_arranged_theme(services, shown, a_theme_of):
    works = [shown(title) for title in ("One", "Two", "Three")]
    theme = a_theme_of("The show", *works)
    services.display.move_in_theme(theme_id=theme.id, artwork_id=works[2].id, position=0)
    return theme


def test_an_arranged_theme_on_a_wall_that_shuffles_says_so_and_can_play_in_order(ui, services, the_wall, an_arranged_theme):
    open_walls(ui)
    hang(ui, the_wall.name, "The show")

    here = section(ui, the_wall.name)
    expect(here.locator(".hung-order-said")).to_have_text(f"You put The show in an order, and {the_wall.name} plays it shuffled.")
    # Nothing is changed for them: the setting is the wall's.
    assert services.display.get_wall(the_wall.id).shuffle is None
    ui.page.get_by_role("button", name=f"Play in order on {the_wall.name}").focus()
    ui.page.keyboard.press("Enter")

    expect(here.locator(".hung-order-said")).to_contain_text("plays what hangs on it in order now")
    expect(ui.page.get_by_role("button", name=f"Play in order on {the_wall.name}")).to_be_focused()
    assert services.display.get_wall(the_wall.id).shuffle is False


def test_a_theme_nobody_arranged_says_nothing_of_order(ui, services, the_wall, shown, a_theme_of):
    a_theme_of("As they came", shown("One"), shown("Two"))
    open_walls(ui)
    hang(ui, the_wall.name, "As they came")

    expect(section(ui, the_wall.name).locator(".wall-said")).to_contain_text("As they came is hung on")
    expect(ui.page.locator(".hung-order")).to_have_count(0)


def test_nor_does_a_wall_that_already_plays_in_order(ui, services, the_wall, an_arranged_theme):
    services.display.set_playback(the_wall.id, shuffle=False)
    open_walls(ui)
    hang(ui, the_wall.name, "The show")

    expect(section(ui, the_wall.name).locator(".wall-said")).to_contain_text("The show is hung on")
    expect(ui.page.locator(".hung-order")).to_have_count(0)


def test_a_theme_s_own_page_says_it_where_it_was_hung(ui, services, the_wall, an_arranged_theme):
    ui.open(f"#theme/{an_arranged_theme.id}")
    ui.page.get_by_role("button", name=re.compile("^Hang")).first.click()
    ui.page.locator("dialog[open]").get_by_role("button", name=re.compile("^Hang")).last.click()

    said = ui.page.locator("#view .show-hung")
    expect(said).to_contain_text(f"You put The show in an order, and {the_wall.name} plays it shuffled.")
    said.get_by_role("button", name=f"Play in order on {the_wall.name}").click()
    expect(said).to_contain_text("plays what hangs on it in order now")
    assert services.display.get_wall(the_wall.id).shuffle is False


# -- a lone work ----------------------------------------------------------------------------


def test_a_work_hung_alone_is_not_what_comes_after_itself(ui, services, the_wall, shown):
    lone = shown("Gas")
    services.display.hang_selection([lone.id], wall_id=the_wall.id)
    report(services, the_wall, "showing_art", lone)
    open_walls(ui)
    here = section(ui, the_wall.name)

    expect(here.locator(".wall-now img")).to_be_visible()
    expect(here.locator(".wall-next")).to_be_hidden()
    expect(here.get_by_text("Up next")).to_have_count(0)


def test_two_works_still_say_what_comes_next(ui, services, the_wall, shown):
    first, second = shown("Gas"), shown("Automat")
    services.display.hang_selection([first.id, second.id], wall_id=the_wall.id)
    report(services, the_wall, "showing_art", first)
    open_walls(ui)

    expect(section(ui, the_wall.name).locator(".wall-next")).to_contain_text("Automat")


# -- leaving ---------------------------------------------------------------------------------


def test_a_sheet_asked_for_and_left_behind_never_opens_on_the_next_page(ui, the_wall, shown):
    work = shown("Gas")
    ui.open(f"#work/{work.id}")
    hanging = ui.page.locator(".label-acts").get_by_role("button", name="Hang…")
    expect(hanging).to_be_enabled()
    walls = ui.hold("**/api/walls")
    hanging.click()
    ui.navigate("#collection")
    ui.page.locator("#view .hang").wait_for()
    with ui.page.expect_response("**/api/walls"):
        walls.let_go()
    # Asked after the walls are here, so the sheet has had its chance.
    ui.page.evaluate("() => fetch('/api/health').then((answer) => answer.ok)")
    expect(ui.page.locator("dialog")).to_have_count(0)
