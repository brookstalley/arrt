"""The viewer, in a real browser: a picture as large as the window, and into it.

`core/looking.js` is a dialog over the page. Held here by the keyboard, by the pointer
and by its buttons: what each does, where it stops, and that nothing of it is left when
it closes, the focus above all.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, on_a_page, serve_pictures
from playwright.sync_api import expect

WORKS = [
    a_pictured_work("w0", 4000, 3000, title="Nighthawks", mat="#203028"),
    a_pictured_work("w1", 3000, 1000, title="Frieze", mat="#d9cfb8"),
    a_pictured_work("w2", 1000, 2200, title="Scroll", mat=None),
]

VIEWER = "dialog.looking[open]"
PICTURE = f"{VIEWER} img.looking-picture"

LOOK = """
  const { look } = await import("/static/core/looking.js");
  const { el } = await import("/static/core/render.js");
  return given.works.map((work, at) => {
    const onclick = () => look(given.works, at, { title: given.title });
    return el("button", { type: "button", class: "opener", text: work.title, onclick });
  });
"""


def box(ui) -> dict:
    """Where the picture is on the screen, and how far in it is.

    Found and measured in one step: the full copy takes the thumbnail's place at a
    moment of its own, and an element found just before that has no size just after.
    """
    return ui.page.evaluate(
        "(at) => { const b = document.querySelector(at).getBoundingClientRect();"
        " return { x: b.x, y: b.y, width: b.width, height: b.height }; }",
        PICTURE,
    )


def looking(ui, at: int = 0, *, works=WORKS, full: int = 200, title: str | None = "At night") -> None:
    ui.page.emulate_media(reduced_motion="reduce")
    serve_pictures(ui, works, full=full)
    on_a_page(ui, LOOK, {"works": works, "title": title})
    ui.page.locator("button.opener").nth(at).click()
    ui.page.locator(VIEWER).wait_for()
    settled(ui)


def settled(ui) -> None:
    """The picture showing has loaded and been given its place."""
    ui.page.wait_for_function(
        "(at) => { const i = document.querySelector(at); return i && i.complete && i.naturalWidth && i.style.transform; }",
        arg=PICTURE,
    )


def named(ui, title: str) -> None:
    expect(ui.page.locator(f"{VIEWER} .label-title")).to_have_text(title, use_inner_text=True)


# -- opening --------------------------------------------------------------------------


def test_it_opens_on_the_work_asked_for_whole_and_in_its_own_room(ui):
    looking(ui, 1)
    named(ui, "Frieze")

    expect(ui.page.locator(f"{VIEWER} .looking-count")).to_have_text("2 of 3", use_inner_text=True)
    expect(ui.page.locator(f"{VIEWER} .label-kicker")).to_have_text("At night", use_inner_text=True)
    expect(ui.page.locator(VIEWER)).to_have_css("background-color", "rgb(217, 207, 184)")
    # The large thumbnail, which the page usually has already, and the whole of it.
    expect(ui.page.locator(PICTURE)).to_have_attribute("src", re.compile(r"/thumbnail\?size=large$"))
    at, window = box(ui), ui.page.viewport_size
    assert at["x"] >= 0
    assert at["y"] >= 0
    assert at["x"] + at["width"] <= window["width"]
    bar = ui.page.locator(".looking-bar").evaluate("(n) => n.getBoundingClientRect().top")
    assert at["y"] + at["height"] <= bar + 1
    assert at["width"] / at["height"] == pytest.approx(3, rel=0.01)


# -- the keyboard ------------------------------------------------------------------------


def test_the_keys_go_in_and_out_and_the_arrows_move_over_it(ui):
    looking(ui)
    whole = box(ui)
    ui.page.keyboard.press("+")
    ui.page.keyboard.press("+")
    near = box(ui)
    assert near["width"] == pytest.approx(whole["width"] * 1.6**2, rel=0.01)

    ui.page.keyboard.press("ArrowRight")
    moved = box(ui)
    assert moved["x"] < near["x"], "the right arrow did not move over the picture"
    named(ui, "Nighthawks")

    ui.page.keyboard.press("0")
    assert box(ui) == pytest.approx(whole)
    ui.page.keyboard.press("+")
    ui.page.keyboard.press("-")
    assert box(ui) == pytest.approx(whole)


def test_the_arrows_turn_to_the_next_work_when_the_whole_is_showing(ui):
    looking(ui)
    ui.page.keyboard.press("ArrowRight")
    named(ui, "Frieze")
    settled(ui)
    ui.page.keyboard.press("ArrowLeft")
    named(ui, "Nighthawks")
    # Round past the first to the last.
    ui.page.keyboard.press("ArrowLeft")
    named(ui, "Scroll")
    expect(ui.page.locator(f"{VIEWER} .looking-count")).to_have_text("3 of 3", use_inner_text=True)


def test_the_label_goes_and_comes_back(ui):
    looking(ui)
    words = ui.page.locator(f"{VIEWER} .looking-label")
    expect(words).to_be_visible()
    ui.page.keyboard.press("l")
    expect(words).to_be_hidden()
    expect(ui.page.locator(VIEWER).get_by_role("button", name="Label")).to_have_attribute("aria-pressed", "false")
    ui.page.keyboard.press("l")
    expect(words).to_be_visible()


@pytest.mark.parametrize("way", ["escape", "button"])
def test_closing_gives_the_focus_back_and_leaves_nothing(ui, way):
    looking(ui, 1)
    if way == "escape":
        ui.page.keyboard.press("Escape")
    else:
        ui.page.locator(VIEWER).get_by_role("button", name="Close", exact=True).click()

    expect(ui.page.locator("dialog.looking")).to_have_count(0)
    assert ui.page.evaluate("() => document.activeElement.textContent") == "Frieze"
    # Its keys went with it.
    ui.page.keyboard.press("ArrowRight")
    ui.page.keyboard.press("+")
    expect(ui.page.locator("dialog.looking")).to_have_count(0)


def test_it_closes_when_the_browser_goes_somewhere_else(ui):
    looking(ui)
    ui.page.evaluate("() => { window.location.hash = '#walls'; }")
    ui.page.wait_for_selector("#view h1:text-is('Walls')")

    expect(ui.page.locator("dialog.looking")).to_have_count(0)
    # The new page's own focus, and not a control of the page left behind.
    assert not ui.page.evaluate("() => document.activeElement.matches('.opener')")


# -- how far in it goes ----------------------------------------------------------------------


def test_it_takes_the_full_copy_once_somebody_goes_in_and_not_before(ui):
    looking(ui)
    assert not ui.requests_matching("/api/works/w0/picture"), "the full copy was fetched to show the whole"

    before = None
    ui.page.keyboard.press("+")
    before = box(ui)
    ui.page.locator(f"{PICTURE}[data-full]").wait_for()

    expect(ui.page.locator(PICTURE)).to_have_attribute("src", re.compile(r"/api/works/w0/picture$"))
    # Swapped where it stood: nothing on the screen moves.
    assert box(ui) == pytest.approx(before, abs=1)


def test_it_never_shows_a_pixel_larger_than_two(ui):
    looking(ui)
    for _ in range(12):
        ui.page.keyboard.press("+")
    ui.page.locator(f"{PICTURE}[data-full]").wait_for()
    for _ in range(12):
        ui.page.keyboard.press("+")

    finest = 2 / ui.page.evaluate("() => window.devicePixelRatio")
    assert box(ui)["width"] == pytest.approx(4000 * finest, rel=0.01)
    closer = ui.page.locator(VIEWER).get_by_role("button", name="Closer")
    expect(closer).to_have_attribute("aria-disabled", "true")


@pytest.mark.parametrize("status", [400, 404, 500])
def test_with_no_full_copy_the_thumbnail_stays_and_is_the_limit(ui, status):
    """On any failure at all, because which one it was changes nothing here."""
    looking(ui, full=status)
    with ui.page.expect_response("**/api/works/w0/picture"):
        ui.page.keyboard.press("+")
    for _ in range(12):
        ui.page.keyboard.press("+")

    finest = 2 / ui.page.evaluate("() => window.devicePixelRatio")
    ui.page.wait_for_function(
        "([at, most]) => Math.abs(document.querySelector(at).getBoundingClientRect().width - most) < 2",
        arg=[PICTURE, 1536 * finest],
    )
    expect(ui.page.locator(PICTURE)).to_have_attribute("src", re.compile(r"/thumbnail\?size=large$"))


def test_a_picture_that_will_not_load_says_so_and_can_be_left(ui):
    serve_pictures(ui, WORKS)
    on_a_page(ui, LOOK, {"works": WORKS, "title": None})
    ui.page.route("**/api/works/w0/thumbnail*", lambda route: route.abort())
    ui.page.locator("button.opener").first.click()

    expect(ui.page.locator(f"{VIEWER} .looking-absent")).to_have_text("The picture could not be loaded.", use_inner_text=True)
    ui.page.keyboard.press("ArrowRight")
    named(ui, "Frieze")


# -- the pointer -------------------------------------------------------------------------------


def test_the_wheel_goes_in_at_the_point_looked_at(ui):
    """What was under the pointer is still under it."""
    looking(ui)
    whole = box(ui)
    x, y = whole["x"] + whole["width"] * 0.7, whole["y"] + whole["height"] * 0.4
    ui.page.mouse.move(x, y)
    ui.page.mouse.wheel(0, -500)
    ui.page.wait_for_function(
        "([at, was]) => document.querySelector(at).getBoundingClientRect().width > was + 10", arg=[PICTURE, whole["width"]]
    )

    near = box(ui)
    assert (x - near["x"]) / near["width"] == pytest.approx(0.7, abs=0.01)
    assert (y - near["y"]) / near["height"] == pytest.approx(0.4, abs=0.01)


def test_a_drag_moves_over_it_and_stops_at_its_edge(ui):
    looking(ui)
    window = ui.page.viewport_size
    middle = (window["width"] / 2, window["height"] / 2)
    ui.page.mouse.dblclick(*middle)
    near = box(ui)
    assert near["width"] > window["width"], "a double tap did not go in"

    ui.page.mouse.move(*middle)
    ui.page.mouse.down()
    ui.page.mouse.move(middle[0] - 60, middle[1] - 40, steps=4)
    ui.page.mouse.up()
    dragged = box(ui)
    assert dragged["x"] == pytest.approx(near["x"] - 60, abs=1)
    assert dragged["y"] == pytest.approx(near["y"] - 40, abs=1)

    for _ in range(6):
        ui.page.mouse.move(5, 5)
        ui.page.mouse.down()
        ui.page.mouse.move(window["width"] - 5, window["height"] - 5, steps=4)
        ui.page.mouse.up()
    held = box(ui)
    assert (held["x"], held["y"]) == pytest.approx((0, 0), abs=0.5), "dragged past the picture's own edge"


def test_each_thing_a_key_does_has_a_button(ui):
    looking(ui)
    viewer = ui.page.locator(VIEWER)
    whole = box(ui)
    viewer.get_by_role("button", name="Closer").click()
    assert box(ui)["width"] > whole["width"]
    viewer.get_by_role("button", name="Further away").click()
    assert box(ui) == pytest.approx(whole)
    viewer.get_by_role("button", name="Closer").click()
    viewer.get_by_role("button", name="Whole picture").click()
    assert box(ui) == pytest.approx(whole)
    viewer.get_by_role("button", name="Label").click()
    expect(viewer.locator(".looking-label")).to_be_hidden()
    viewer.get_by_role("button", name="Label").click()
    viewer.get_by_role("button", name="Next").click()
    named(ui, "Frieze")
    viewer.get_by_role("button", name="Previous").click()
    named(ui, "Nighthawks")


def test_the_buttons_fade_only_for_a_mouse_at_rest(ui):
    """Never for a keyboard, whose only sight of the controls is the controls."""
    ui.page.clock.install()
    looking(ui)
    ui.page.emulate_media(reduced_motion="no-preference")
    viewer = ui.page.locator("dialog.looking")
    ui.page.keyboard.press("l")
    ui.page.clock.run_for(20_000)
    expect(viewer).not_to_have_attribute("data-resting", "")

    # The focus is Close's until a press elsewhere, and a control with the keyboard on it stays.
    ui.page.mouse.click(300, 200)
    ui.page.mouse.move(310, 210)
    ui.page.clock.run_for(20_000)
    expect(viewer).to_have_attribute("data-resting", "")
    ui.page.mouse.move(330, 230)
    expect(viewer).not_to_have_attribute("data-resting", "")

    ui.page.emulate_media(reduced_motion="reduce")
    ui.page.mouse.move(350, 250)
    ui.page.clock.run_for(20_000)
    expect(viewer).not_to_have_attribute("data-resting", "")


def test_the_pictures_change_by_themselves_only_once_asked(ui):
    ui.page.clock.install()
    looking(ui)
    ui.page.clock.run_for(60_000)
    named(ui, "Nighthawks")

    ui.page.locator(VIEWER).get_by_role("button", name="Slideshow").click()
    ui.page.clock.run_for(22_000)
    named(ui, "Frieze")
    settled(ui)
    # Somebody looking into a picture keeps it.
    ui.page.keyboard.press("+")
    ui.page.clock.run_for(60_000)
    named(ui, "Frieze")

    ui.page.keyboard.press("0")
    ui.page.locator(VIEWER).get_by_role("button", name="Slideshow").click()
    ui.page.clock.run_for(60_000)
    named(ui, "Frieze")


# -- a phone ---------------------------------------------------------------------------------------


def test_on_a_phone_every_control_is_on_the_screen(ui):
    ui.page.set_viewport_size({"width": 390, "height": 844})
    looking(ui)

    buttons = ui.page.locator(f"{VIEWER} button").evaluate_all(
        "(all) => all.map((n) => { const b = n.getBoundingClientRect(); return [n.textContent, b.left, b.right, b.bottom]; })"
    )
    assert len(buttons) >= 8
    for name, left, right, bottom in buttons:
        assert left >= 0, name
        assert right <= 390, name
        assert bottom <= 844, name
    assert ui.page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")


# -- a run that opens and closes with a card -------------------------------------------------------

WITH_CARDS = """
  const { look } = await import("/static/core/looking.js");
  const { el } = await import("/static/core/render.js");
  const card = (name, mat, act) => ({
    name,
    mat,
    draw: (hands) => el("div", { class: "card-under-test" }, [
      el("h2", { text: name }),
      ...given.lines.map((line) => el("p", { text: line })),
      el("button", { type: "button", text: act, onclick: () => hands[act === "Begin" ? "next" : "close"]() }),
    ]),
  });
  const cards = { opening: card("The way in", "#7a2f2a", "Begin"), closing: card("The way out", "#20304a", "Leave") };
  const onclick = () => look(given.works, given.index, { title: "At night", ...cards });
  return [el("button", { type: "button", class: "opener", text: "Walk", onclick })];
"""

CARD = f"{VIEWER} .card-under-test"


def walking(ui, works=WORKS, *, lines=(), index=None) -> None:
    ui.page.emulate_media(reduced_motion="reduce")
    serve_pictures(ui, works)
    on_a_page(ui, WITH_CARDS, {"works": works, "lines": list(lines), "index": index})
    ui.page.get_by_role("button", name="Walk", exact=True).click()
    ui.page.locator(VIEWER).wait_for()


def test_a_run_with_cards_opens_on_one_and_ends_on_the_other(ui):
    """The cards stand in rooms of their own, are not counted, and nothing goes round past them."""
    walking(ui)
    viewer = ui.page.locator(VIEWER)
    previous, following = viewer.get_by_role("button", name="Previous"), viewer.get_by_role("button", name="Next")
    count = viewer.locator(".looking-count")

    expect(ui.page.locator(CARD)).to_contain_text("The way in", use_inner_text=True)
    expect(viewer).to_have_css("background-color", "rgb(122, 47, 42)")
    expect(count).to_have_text("", use_inner_text=True)
    # Nothing on a card to go into, and no label to put away.
    for name in ("Label", "Closer", "Further away", "Whole picture"):
        expect(viewer.get_by_role("button", name=name, include_hidden=True)).to_be_hidden()
    expect(previous).to_have_attribute("aria-disabled", "true")
    ui.page.keyboard.press("l")
    ui.page.keyboard.press("ArrowLeft")
    expect(ui.page.locator(CARD)).to_contain_text("The way in", use_inner_text=True)

    ui.page.keyboard.press("ArrowRight")
    named(ui, "Nighthawks")
    expect(count).to_have_text("1 of 3", use_inner_text=True)
    expect(ui.page.locator(CARD)).to_have_count(0)
    expect(viewer.get_by_role("button", name="Label")).to_have_attribute("aria-pressed", "true")
    expect(viewer.get_by_role("button", name="Closer")).to_be_visible()
    expect(previous).to_have_attribute("aria-disabled", "false")
    ui.page.keyboard.press("ArrowRight")
    ui.page.keyboard.press("ArrowRight")
    named(ui, "Scroll")
    expect(following).to_have_attribute("aria-disabled", "false")
    ui.page.keyboard.press("ArrowRight")
    expect(ui.page.locator(CARD)).to_contain_text("The way out", use_inner_text=True)
    expect(viewer).to_have_css("background-color", "rgb(32, 48, 74)")
    expect(following).to_have_attribute("aria-disabled", "true")
    ui.page.keyboard.press("ArrowRight")
    expect(ui.page.locator(CARD)).to_contain_text("The way out", use_inner_text=True)
    ui.page.keyboard.press("ArrowLeft")
    named(ui, "Scroll")


def test_a_card_s_own_controls_are_pressed_and_the_keyboard_is_not_lost_with_them(ui):
    """Begin goes with its card, and the arrow keys work on from the control that takes its place."""
    walking(ui)
    expect(ui.page.locator(CARD).get_by_role("button", name="Begin")).to_be_focused()
    ui.page.keyboard.press("Enter")
    named(ui, "Nighthawks")
    expect(ui.page.locator(VIEWER).get_by_role("button", name="Next")).to_be_focused()
    ui.page.keyboard.press("ArrowRight")
    named(ui, "Frieze")

    ui.page.keyboard.press("ArrowRight")
    named(ui, "Scroll")
    # From a control the card puts away, whose going would take the keys with it.
    ui.page.locator(VIEWER).get_by_role("button", name="Label").focus()
    ui.page.keyboard.press("ArrowRight")
    expect(ui.page.locator(VIEWER).get_by_role("button", name="Next")).to_be_focused()
    ui.page.locator(CARD).get_by_role("button", name="Leave").click()
    expect(ui.page.locator("dialog.looking")).to_have_count(0)
    expect(ui.page.get_by_role("button", name="Walk", exact=True)).to_be_focused()


def test_a_run_with_cards_can_open_on_a_work(ui):
    walking(ui, index=1)
    named(ui, "Frieze")


def test_a_slideshow_comes_to_rest_on_the_closing_card(ui):
    ui.page.clock.install()
    walking(ui, WORKS[:1])
    slideshow = ui.page.locator(VIEWER).get_by_role("button", name="Slideshow")
    slideshow.click()
    ui.page.clock.run_for(22_000)
    named(ui, "Nighthawks")
    settled(ui)
    ui.page.clock.run_for(22_000)
    expect(ui.page.locator(CARD)).to_contain_text("The way out", use_inner_text=True)
    expect(slideshow).to_have_attribute("aria-pressed", "false")
    ui.page.clock.run_for(60_000)
    expect(ui.page.locator(CARD)).to_contain_text("The way out", use_inner_text=True)


def test_a_card_longer_than_a_phone_scrolls_clear_of_the_controls(ui):
    ui.page.set_viewport_size({"width": 390, "height": 844})
    walking(ui, lines=["A line of the wall text, long enough to go on to a second."] * 30)
    heading = ui.page.locator(CARD).get_by_role("heading")
    begin = ui.page.locator(CARD).get_by_role("button", name="Begin")
    expect(heading).to_be_in_viewport()
    ui.page.mouse.move(195, 300)
    ui.page.mouse.wheel(0, 5_000)
    expect(heading).not_to_be_in_viewport()
    expect(begin).to_be_in_viewport(ratio=1)
    foot = begin.evaluate("(n) => n.getBoundingClientRect().bottom")
    bar = ui.page.locator(".looking-bar").evaluate("(n) => n.getBoundingClientRect().top")
    assert foot <= bar
