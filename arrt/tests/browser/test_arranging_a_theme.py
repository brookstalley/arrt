"""*Arrange*, the light table a show is made on, in a real browser.

The keyboard, a mouse, a finger and a number each move a work, and end in the same place;
the acts and the wording are `test_the_theme_screen.py`'s. Here is what the hands do: which
picture has the keyboard, what a drag marks and where it lands, what a finger may lift,
what a refusal puts back, the cover, and works joining from the collection.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from theme_page import TILE, box, done, expect_table, open_arrange, open_show, said, serve_theme, tile

PHONE = {"width": 390, "height": 844}

TITLES = ("Autumn Rhythm", "Blue Poles", "Convergence", "Number 1")


@pytest.fixture
def winter(services, service):
    """A theme of four works in a known order, hanging nowhere."""
    theme = services.display.add_theme(name="Winter")
    for position, title in enumerate(TITLES):
        work = service.add_artwork(title=title)
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    return theme


def _middle(ui, title, across=0.5):
    """A point on a work's picture, `across` its tile."""
    face = tile(ui, title)
    expect(face).to_be_visible()
    face.scroll_into_view_if_needed()
    at = face.bounding_box()  # one-shot: geometry, measured once the tile is on the table
    return at["x"] + at["width"] * across, at["y"] + at["height"] / 3


# -- keeping itself in order ---------------------------------------------------


@pytest.fixture
def dated(services, service):
    """A theme of three dated works, two in a movement, standing in no order of year. The suite's own three have none."""
    theme = services.display.add_theme(name="Winter")
    for title, date, movement in (("Late", "1950", "Pop art"), ("Early", "1890", "Impressionism"), ("Middle", "1920", None)):
        work = service.add_artwork(title=title, date_created=date)
        if movement:
            service.record_facet(
                artwork_id=work.id, kind="movement", value=movement, derivation="sourced", source_note="Wikidata"
            )
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    return theme


def test_an_order_is_chosen_and_nothing_moves_by_hand_until_by_hand_is(ui, dated):
    open_arrange(ui, dated.id)
    expect_table(ui, ["Late", "Early", "Middle"])

    order = ui.page.get_by_label("Order", exact=True)
    order.select_option(label="By year")

    expect_table(ui, ["Early", "Middle", "Late"])
    expect(ui.page.locator("#view .arrange-order [role='status']")).to_have_text("It keeps itself in this order.")

    # The keyboard, the buttons and the mouse: three ways to move a work, none of which does.
    box(ui, "Late").check()
    expect(ui.page.locator("#view .tray-one")).to_be_visible()
    for name in ("Move Late earlier", "Move Late later"):
        expect(ui.page.get_by_role("button", name=name)).to_have_count(0)
    box(ui, "Late").press("Shift+Home")
    expect(said(ui)).to_have_text("Winter keeps itself in order. Choose By hand to move a work.")
    ui.page.mouse.move(*_middle(ui, "Late"))
    ui.page.mouse.down()
    ui.page.mouse.move(*_middle(ui, "Early", 0.1), steps=6)
    expect(ui.page.locator(".table-ghost")).to_have_count(0)
    ui.page.mouse.up()
    assert ui.requests_matching("/position") == []
    expect_table(ui, ["Early", "Middle", "Late"])

    order.select_option(label="By hand")
    expect(ui.page.locator("#view .arrange-order [role='status']")).to_have_text("This is the order of the show.")
    box(ui, "Late").press("Shift+Home")
    expect(said(ui)).to_have_text("Late, now first of three.")
    expect_table(ui, ["Late", "Early", "Middle"])


def test_an_order_the_server_refuses_leaves_the_one_there_was(ui, dated):
    open_arrange(ui, dated.id)
    ui.page.route(f"**/api/themes/{dated.id}", lambda route: route.fulfill(status=500, json={"error": "the disk is full"}))

    ui.page.get_by_label("Order", exact=True).select_option(label="By year")

    expect(ui.page.get_by_label("Order", exact=True)).to_have_value("")
    expect_table(ui, ["Late", "Early", "Middle"])


def test_a_show_by_school_says_so_and_which_school_each_work_stands_in(ui, services, dated):
    middle = next(entry.artwork.id for entry in services.catalogue.list_artworks().entries if entry.artwork.title == "Middle")
    theme = services.display.add_theme(name="Schools", arranged_by="school", placings=[f"Cubism: {middle}"])

    open_show(ui, theme.id)

    expect(ui.page.locator("#view .theme-facts")).to_have_text("6 works · In order by school · Works you keep join it")
    expect(ui.page.locator("#view .show-works .hang-why")).to_have_text(
        ["Impressionism", "Cubism, placed by Ask", "Pop art"], use_inner_text=True
    )


# -- by keyboard ---------------------------------------------------------------


def test_home_and_end_take_a_work_to_either_end(ui, winter):
    """From the middle, so neither end is where the work already was."""
    open_arrange(ui, winter.id)

    box(ui, "Convergence").press("Shift+Home")
    expect(said(ui)).to_have_text("Convergence, now first of four.")
    expect_table(ui, ["Convergence", "Autumn Rhythm", "Blue Poles", "Number 1"])

    box(ui, "Autumn Rhythm").press("Shift+End")
    expect(said(ui)).to_have_text("Autumn Rhythm, now fourth of four.")

    # And the catalogue holds it, not just the table.
    open_arrange(ui, winter.id)
    expect_table(ui, ["Convergence", "Blue Poles", "Number 1", "Autumn Rhythm"])


def test_the_keyboard_stays_on_the_work_it_moves_and_hears_where_it_landed(ui, winter):
    """The focus goes with the picture, so the next press moves the same work, and the
    live region says where it landed."""
    open_arrange(ui, winter.id)
    number_1 = box(ui, "Number 1")

    number_1.focus()
    ui.page.keyboard.press("Shift+Home")
    expect(said(ui)).to_have_text("Number 1, now first of four.")
    expect(number_1).to_be_focused()

    ui.page.keyboard.press("Shift+ArrowRight")
    expect(said(ui)).to_have_text("Number 1, now second of four.")
    expect(number_1).to_be_focused()
    assert len(ui.requests_matching("/position")) == 2
    expect_table(ui, ["Autumn Rhythm", "Number 1", "Blue Poles", "Convergence"])


def test_the_table_is_one_tab_stop_and_the_arrows_go_through_it(ui, winter):
    """Without Shift they move the keyboard and nothing else, by a row as well as by one."""
    ui.page.set_viewport_size(PHONE)
    open_arrange(ui, winter.id)
    expect(ui.page.locator(f"{TILE} input[tabindex='0']")).to_have_count(1)

    box(ui, "Autumn Rhythm").focus()
    ui.page.keyboard.press("ArrowRight")
    expect(box(ui, "Blue Poles")).to_be_focused()
    ui.page.keyboard.press("ArrowLeft")
    # Three to a row at this width, so the one under the first is the fourth.
    ui.page.keyboard.press("ArrowDown")
    expect(box(ui, "Number 1")).to_be_focused()
    expect(box(ui, "Number 1")).to_have_attribute("tabindex", "0")
    expect(ui.page.locator(f"{TILE} input[tabindex='0']")).to_have_count(1)
    ui.page.keyboard.press("Space")
    expect(box(ui, "Number 1")).to_be_checked()

    assert ui.requests_matching("/position") == []


# -- by dragging ---------------------------------------------------------------


def test_dragging_a_picture_drops_it_where_the_mark_is(ui, winter):
    """By mouse, onto the first picture's near side: marked there before it is let go, and read back from the server."""
    open_arrange(ui, winter.id)
    start, target = _middle(ui, "Convergence"), _middle(ui, "Autumn Rhythm", 0.2)

    ui.page.mouse.move(*start)
    ui.page.mouse.down()
    ui.page.mouse.move(*target, steps=8)
    expect(tile(ui, "Autumn Rhythm")).to_have_attribute("data-drop", "before")
    expect(ui.page.locator(f"{TILE}[data-drop]")).to_have_count(1)
    expect(ui.page.locator(".table-ghost")).to_have_count(1)
    ui.page.mouse.up()

    expect(said(ui)).to_have_text("Convergence, now first of four.")
    expect(ui.page.locator(f".table-ghost, {TILE}[data-drop]")).to_have_count(0)
    open_arrange(ui, winter.id)
    expect_table(ui, ["Convergence", "Autumn Rhythm", "Blue Poles", "Number 1"])


def test_a_picture_dropped_on_the_far_side_goes_after(ui, winter):
    """The other direction, where the place asked for is one less than the gap it is dropped in."""
    open_arrange(ui, winter.id)
    start, target = _middle(ui, "Autumn Rhythm"), _middle(ui, "Convergence", 0.8)

    ui.page.mouse.move(*start)
    ui.page.mouse.down()
    ui.page.mouse.move(*target, steps=8)
    expect(tile(ui, "Convergence")).to_have_attribute("data-drop", "after")
    ui.page.mouse.up()

    expect(said(ui)).to_have_text("Autumn Rhythm, now third of four.")
    expect_table(ui, ["Blue Poles", "Convergence", "Autumn Rhythm", "Number 1"])


@pytest.mark.parametrize("end", ["let go where it started", "Escape"])
def test_a_drag_that_comes_to_nothing_sends_nothing(ui, winter, end):
    open_arrange(ui, winter.id)
    start, target = _middle(ui, "Blue Poles"), _middle(ui, "Number 1", 0.8)

    ui.page.mouse.move(*start)
    ui.page.mouse.down()
    ui.page.mouse.move(*target, steps=8)
    expect(ui.page.locator(f"{TILE}[data-drop]")).to_have_count(1)
    if end == "Escape":
        ui.page.keyboard.press("Escape")
        expect(ui.page.locator(".table-ghost")).to_have_count(0)
    else:
        ui.page.mouse.move(*start, steps=8)
        expect(ui.page.locator(f"{TILE}[data-drop]")).to_have_count(0)
    ui.page.mouse.up()
    ui.page.wait_for_timeout(300)  # sleep: nothing is sent, so only waiting shows it

    assert ui.requests_matching("/position") == []
    expect_table(ui, TITLES)
    # Let go over the picture it began on, which is a press only to somebody who has not moved.
    expect(box(ui, "Blue Poles")).not_to_be_checked()


def test_a_finger_lifts_only_a_picture_it_has_chosen(ui, winter):
    """A finger on any other scrolls the page, which is the only way down a long show on a phone."""
    ui.page.set_viewport_size(PHONE)
    open_arrange(ui, winter.id)
    drag = """([from, to]) => {
          const at = ([x, y]) => ({
            pointerType: 'touch', pointerId: 7, isPrimary: true, button: 0, bubbles: true, cancelable: true,
            clientX: x, clientY: y,
          });
          document.elementFromPoint(...from).dispatchEvent(new PointerEvent('pointerdown', at(from)));
          window.dispatchEvent(new PointerEvent('pointermove', at(to)));
          const lifted = document.querySelectorAll('.table-ghost').length;
          window.dispatchEvent(new PointerEvent('pointerup', at(to)));
          return lifted;
        }"""

    points = [_middle(ui, "Autumn Rhythm"), _middle(ui, "Convergence", 0.8)]
    assert ui.page.evaluate(drag, points) == 0
    expect(tile(ui, "Autumn Rhythm").locator("label")).not_to_have_css("touch-action", "none")

    box(ui, "Autumn Rhythm").check()
    expect(tile(ui, "Autumn Rhythm").locator("label")).to_have_css("touch-action", "none")
    points = [_middle(ui, "Autumn Rhythm"), _middle(ui, "Convergence", 0.8)]
    assert ui.page.evaluate(drag, points) == 1
    expect(said(ui)).to_have_text("Autumn Rhythm, now third of four.")


# -- refused -------------------------------------------------------------------


def test_a_refused_move_is_said_beside_its_picture_and_put_back(ui, winter):
    """The server refused it: the order is the last one the server gave, and the reason is
    said beside the picture that was moved (`core/acting.js`)."""
    open_arrange(ui, winter.id)
    ui.serve("**/api/themes/*/works/*/position", [(400, {"error": "That move was refused."})])

    box(ui, "Number 1").press("Shift+Home")

    assert ui.said_beside(tile(ui, "Number 1").locator("label")).startswith("Couldn't move Number 1: That move was refused.")
    assert len(ui.requests_matching("/position")) == 1
    expect_table(ui, TITLES)
    expect(said(ui)).to_have_text("")


def test_a_refusal_drops_the_moves_waiting_behind_it(ui, winter):
    """They were places in an order that never came to be."""
    held = []

    def hold(route):
        held.append(route)

    ui.page.route("**/api/themes/*/works/*/position", hold)
    open_arrange(ui, winter.id)
    with ui.page.expect_request("**/position"):
        box(ui, "Autumn Rhythm").press("Shift+ArrowRight")
    box(ui, "Autumn Rhythm").press("Shift+ArrowRight")
    expect_table(ui, ["Blue Poles", "Convergence", "Autumn Rhythm", "Number 1"])

    held[0].fulfill(status=409, json={"error": "That move was refused."})

    expect_table(ui, TITLES)
    ui.page.wait_for_timeout(300)  # sleep: the second is never sent, so only waiting shows it
    assert len(held) == 1


# -- the cover -----------------------------------------------------------------


def test_the_cover_is_chosen_and_let_go_of(ui, services, work_with_an_image):
    """Marked in a word on its picture, kept by the server, and what the show opens with."""
    works = [work_with_an_image(title) for title in ("Gas", "Automat")]
    theme = services.display.add_theme(name="Evenings")
    for position, work in enumerate(works):
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    open_arrange(ui, theme.id)
    expect(tile(ui, "Gas").locator(".badge-cover")).to_have_text("cover")

    box(ui, "Automat").check()
    ui.page.get_by_role("button", name="Make it the cover").click()
    expect(tile(ui, "Automat").locator(".badge-cover")).to_have_count(1)
    expect(tile(ui, "Gas").locator(".badge-cover")).to_have_count(0)
    expect(said(ui)).to_have_text("Automat is the cover.")
    assert services.display.get_theme(theme.id).cover_work_id == works[1].id

    done(ui)
    expect(ui.page.locator("#view .show-cover")).to_have_count(1)
    expect(ui.page.locator("#view .show-cover img")).to_have_attribute("alt", "Automat")

    open_arrange(ui, theme.id)
    box(ui, "Automat").check()
    ui.page.get_by_role("button", name="Let the first picture be the cover").click()
    expect(said(ui)).to_have_text("Gas is the cover.")
    assert services.display.get_theme(theme.id).cover_work_id is None


def test_a_work_with_no_picture_is_not_offered_as_the_cover(ui, winter):
    open_arrange(ui, winter.id)
    box(ui, "Blue Poles").check()

    expect(ui.page.get_by_role("button", name="Move Blue Poles later")).to_be_visible()
    expect(ui.page.get_by_role("button", name="Make it the cover")).to_have_count(0)
    expect(ui.page.locator(".badge-cover")).to_have_count(0)


# -- adding --------------------------------------------------------------------


def test_works_are_added_from_where_the_works_are(ui, winter):
    """The owner chose the way to Works over a picker here (2026-10-29): what narrows them and *Add to
    theme…* are there. Works opens knowing which theme it was asked for (`test_one_selection_model.py`)."""
    open_arrange(ui, winter.id)

    ui.page.locator("#view .arrange").get_by_role("link", name="Add works", exact=True).click()

    expect(ui.page).to_have_url(re.compile(rf"#collection\?add_to={re.escape(winter.id)}$"))


# -- what is said of a work ------------------------------------------------------


def test_a_picture_carries_a_mark_only_when_there_is_something_to_say(ui, services, service, work_with_an_image):
    """One far too small for any wall, one large enough, and one archived since it joined."""
    theme = services.display.add_theme(name="Mixed")
    works = {
        "Small": work_with_an_image("Small", width=800, height=600),
        "Large": work_with_an_image("Large", width=8000, height=6000),
        "Gone": work_with_an_image("Gone", width=8000, height=6000),
    }
    for position, work in enumerate(works.values()):
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    service.archive_artwork(works["Gone"].id)
    services.display.update_theme(theme.id, cover_work_id=works["Small"].id)
    open_arrange(ui, theme.id)

    expect(tile(ui, "Small").locator(".badge-below_minimum")).to_be_visible()
    expect(tile(ui, "Large").locator(".badge")).to_have_count(0)
    expect(tile(ui, "Gone").locator(".badge", has_text="archived")).to_be_visible()


@pytest.mark.parametrize("on", ["show", "arrange"])
def test_nothing_speaks_of_shuffle_or_of_what_a_wall_shows_first(ui, services, winter, on):
    """A theme has an order and is never shuffled; that is the wall's setting.

    The wall shuffles here so the case where a stale sentence would say "shuffled" is the
    one exercised; and the order deciding what the wall shows first would be false of it.
    """
    wall = services.display.survey_walls()[0].wall
    services.display.set_playback(wall.id, shuffle=True)
    services.display.activate_theme(winter.id, wall_id=wall.id)
    if on == "show":
        open_show(ui, winter.id)
        expect(ui.page.locator("#view .show-works h2")).to_have_text("Works, in order")
    else:
        open_arrange(ui, winter.id)
        expect(ui.page.locator("#view .arrange-line p")).to_have_text("This is the order of the show.")

    expect(ui.page.locator("#view")).not_to_contain_text("shuffl", use_inner_text=True, ignore_case=True)


def test_the_table_is_laid_whatever_becomes_of_the_other_themes(ui, winter):
    """They are asked for so works can join them, which is all that is lost without them."""
    ui.serve(re.compile(r"/api/themes$"), (500, {"error": "They could not be read."}))
    open_arrange(ui, winter.id)

    expect_table(ui, TITLES)
    expect(ui.page.locator("#error")).to_be_hidden()
    box(ui, "Blue Poles").press("Shift+Home")
    expect(said(ui)).to_have_text("Blue Poles, now first of four.")


# -- on a phone, and very long ---------------------------------------------------


def test_on_a_phone_the_table_shows_several_to_a_row_and_nothing_goes_sideways(ui, winter):
    """Small enough to see the show and large enough to press: every tile and every control in the window."""
    ui.page.set_viewport_size(PHONE)
    open_arrange(ui, winter.id)
    box(ui, "Blue Poles").check()
    expect(ui.page.get_by_role("button", name="Move Blue Poles later")).to_be_visible()

    report = ui.page.evaluate("""() => {
          const tiles = [...document.querySelectorAll('#view .table-tile')].map((node) => node.getBoundingClientRect());
          const controls = [...document.querySelectorAll('#view :is(button, input, a, textarea)')];
          const shown = controls.filter((node) => node.checkVisibility());
          const words = [...document.querySelectorAll('#view .table-frame .picture span')];
          return {
            abreast: tiles.filter((tile) => Math.abs(tile.top - tiles[0].top) < 2).length,
            outside: shown.filter((node) => node.getBoundingClientRect().right > window.innerWidth).length,
            sideways: document.documentElement.scrollWidth > window.innerWidth,
            broken: words.filter((node) => node.scrollWidth > node.clientWidth + 1).length,
          };
        }""")
    assert report == {"abreast": 3, "outside": 0, "sideways": False, "broken": 0}


def test_two_thousand_works_are_moved_by_number_and_the_page_goes_there(ui):
    """The one way across a show this long that is not a journey: from the sixth to the fifteen-hundredth."""
    works = [a_pictured_work(f"work-{at}", title=f"Study {at + 1}") for at in range(2000)]
    theme_id = serve_theme(ui, works)
    serve_pictures(ui, works)

    def moved(route):
        order = [work for work in works if work["artwork_id"] != "work-5"]
        order.insert(route.request.post_data_json["position"], works[5])
        route.fulfill(status=200, json={"theme": detail["theme"], "works": order, "too_small_for": {}})

    ui.page.route("**/api/themes/*/works/*/position", moved)
    open_arrange(ui, theme_id)
    detail = ui.page.evaluate("(id) => fetch(`/api/themes/${id}`).then((answer) => answer.json())", theme_id)
    expect(ui.page.locator(TILE)).to_have_count(2000)

    box(ui, "Study 6").check()
    expect(ui.page.get_by_role("group", name="Chosen work")).to_contain_text("Study 6, 6 of 2,000", use_inner_text=True)
    ui.page.get_by_label("Move to", exact=True).fill("1500")
    ui.page.keyboard.press("Enter")

    expect(said(ui)).to_have_text("Study 6, now 1,500 of 2,000.")
    expect(tile(ui, "Study 6").locator(".table-place")).to_have_text("1,500")
    expect(tile(ui, "Study 6")).to_be_in_viewport()
