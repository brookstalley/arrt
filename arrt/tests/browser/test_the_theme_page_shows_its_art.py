"""A theme's page opens as an exhibition does, and is walked through as one.

The cover's room, the title very large, the words on the wall, then the works in order; and
*Walk through*, full screen, between a title card and a card to end on. The awkward shows are
here: a title of a hundred and twenty characters, no words, no pictures, one work, the whole
collection, and more works than a page should draw at once.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from theme_page import SHOWN, expect_count, expect_shown, open_show, serve_theme

PHONE = {"width": 390, "height": 844}
DESK = {"width": 1440, "height": 900}

RED, BLUE = "#7a2f2a", "#20304a"
RED_CSS, BLUE_CSS = "rgb(122, 47, 42)", "rgb(32, 48, 74)"

SIXTY = "What the light was doing on the afternoons nobody wrote down"
#: Few letters for a title and many for a word, which cannot be broken to fit.
ONE_WORD = "Donaudampfschifffahrtsgesellschaft"
#: Past any title somebody means, with a word as long as one line of a phone.
LONGEST = (
    "Donaudampfschifffahrtsgesellschaft and what the light was doing on the afternoons nobody wrote down, in rooms by the sea"
)

WORDS = "Skies, water and rooms.\n\nNone of them says where it was."


@pytest.fixture
def evening(services, service, work_with_an_image):
    """A theme of three: one with its master on disk, two with none, two by an artist."""
    hopper = service.add_artist(name="Edward Hopper", born=1882, died=1967)
    pictured = work_with_an_image(title="Gas")
    automat = service.add_artwork(title="Automat", artist_id=hopper.id)
    office = service.add_artwork(title="Office at Night", artist_id=hopper.id)
    theme = services.display.add_theme(name="Evening")
    for position, work in enumerate([pictured, automat, office]):
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    return theme, (pictured, automat, office)


@pytest.fixture
def a_show(ui):
    """Serve a show of three pictures, or of the works given, and answer its id."""

    def _show(works=None, **facts):
        if works is None:
            works = [
                a_pictured_work("first", 1600, 1200, mat=BLUE, title="Seascape"),
                a_pictured_work("second", 900, 1980, mat=RED, title="Cranes"),
                a_pictured_work("third", 3000, 1000, mat=None, title="Horizon"),
            ]
        serve_pictures(ui, [work for work in works if work.get("picture")])
        return serve_theme(ui, works, **facts)

    return _show


# -- the way in ----------------------------------------------------------------


def test_the_page_opens_on_the_cover_s_room_with_the_title_and_the_words(ui, a_show):
    """The second work is the cover, so a page that took the first is told apart by its colour."""
    open_show(ui, a_show(cover_work_id="second", description=WORDS))
    entrance = ui.page.locator("#view > .show")

    expect(entrance).to_have_css("background-color", RED_CSS)
    # The masthead is in the same room, so the page opens on one wall and not under a bar.
    expect(ui.page.locator(".masthead")).to_have_css("background-color", RED_CSS)
    expect(entrance.locator("h1")).to_have_text("Winter", use_inner_text=True)
    expect(entrance.locator(".show-cover img")).to_have_attribute("alt", re.compile("^Cranes"))
    # Its line breaks are the writer's. As the property, since `to_have_text` reads a break as a space.
    expect(entrance.locator(".theme-description")).to_have_js_property("innerText", WORDS)
    expect(entrance.locator(".show-acts :is(a, button)")).to_have_text(
        ["Walk through", "Hang on…", "Arrange", "⋯"], use_inner_text=True
    )
    expect_count(ui, "3 works")


@pytest.mark.parametrize("chosen", [None, "bare"], ids=["none-chosen", "one-with-no-picture-chosen"])
def test_with_no_cover_to_show_it_is_the_first_work_with_a_picture(ui, a_show, chosen):
    works = [
        {**a_pictured_work("bare", title="Lost"), "picture": None, "image": {"available": False, "note": "None held."}},
        a_pictured_work("held", mat=RED, title="Cranes"),
        a_pictured_work("other", mat=BLUE, title="Seascape"),
    ]
    open_show(ui, a_show(works, cover_work_id=chosen))

    expect(ui.page.locator("#view .show-cover img")).to_have_attribute("alt", re.compile("^Cranes"))
    expect(ui.page.locator("#view > .show")).to_have_css("background-color", RED_CSS)


def test_a_show_with_no_picture_in_it_is_still_opened(ui, services, service):
    """No room to stand in and nothing to walk past; the title and the works' own words are the page."""
    theme = services.display.add_theme(name="Unseen")
    work = service.add_artwork(title="Lost")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=0)
    open_show(ui, theme.id)

    expect(ui.page.locator("#view h1")).to_have_text("Unseen", use_inner_text=True)
    expect_shown(ui, ["Lost"])
    expect(ui.page.locator("#view .show-cover")).to_have_count(0)
    expect(ui.page.get_by_role("button", name="Walk through")).to_have_count(0)


@pytest.mark.parametrize("size", [PHONE, DESK], ids=["phone", "desk"])
@pytest.mark.parametrize("title", ["Winter", ONE_WORD, SIXTY, LONGEST], ids=["short", "one-word", "sixty", "longest"])
@pytest.mark.parametrize("wider_type", [False, True], ids=["this-machine's-fonts", "wider-fonts"])
def test_a_title_of_any_length_stays_in_its_place(ui, a_show, size, title, wider_type):
    """Large while it is short, and stepped down so that a long one is set and not spilled:
    no line of it outside its column, no more than five lines on a desk, and nothing sideways.

    Again with every letter spaced a twentieth of an em wider, because CI's fonts set wider
    than this Mac's: a fit that holds only for the fonts it was measured with is luck."""
    ui.page.set_viewport_size(size)
    open_show(ui, a_show(name=title))
    heading = ui.page.locator("#view h1")
    expect(heading).to_have_text(title, use_inner_text=True)
    if wider_type:
        ui.page.add_style_tag(content="#view h1 { letter-spacing: 0.05em !important; }")

    report = heading.evaluate("""(node) => {
          const range = document.createRange();
          range.selectNodeContents(node);
          const lines = [...range.getClientRects()];
          return {
            size: parseFloat(getComputedStyle(node).fontSize),
            lines: new Set(lines.map((line) => Math.round(line.top))).size,
            outside: lines.filter((line) => line.right > node.parentElement.getBoundingClientRect().right + 1).length,
            sideways: document.documentElement.scrollWidth > window.innerWidth,
          };
        }""")
    assert (report["outside"], report["sideways"]) == (0, False), report
    assert report["lines"] <= (5 if size == DESK else 8), report
    if title == ONE_WORD:
        assert report["lines"] == 1, f"a word was broken to fit: {report}"
    if title == "Winter":
        assert report["size"] >= (96 if size == DESK else 48), report


def test_a_show_with_no_words_invites_some_and_only_here(ui, a_show):
    """For the person whose show it is: nowhere on *Walk through*, which is for whoever is looking."""
    open_show(ui, a_show())
    invitation = ui.page.get_by_role("link", name="Write a few words for the wall")
    expect(invitation).to_be_visible()

    ui.page.get_by_role("button", name="Walk through").click()
    viewer = ui.page.locator("dialog.looking[open]")
    expect(viewer.locator(".looking-card h2")).to_have_text("Winter", use_inner_text=True)
    expect(viewer).not_to_contain_text("words", use_inner_text=True)
    ui.page.keyboard.press("Escape")

    invitation.click()
    expect(ui.page.get_by_label("Words on the wall", exact=True)).to_be_focused()


# -- the works in order --------------------------------------------------------


def test_every_work_is_hung_in_order_with_its_place_its_picture_and_its_link(ui, evening):
    """And one with no picture says so in its place, and is not asked for."""
    theme, works = evening
    open_show(ui, theme.id)

    items = ui.page.locator(SHOWN)
    expect(ui.page.locator("#view .show-works .hang ol")).to_have_count(1)
    expect(items.locator(".hang-place")).to_have_text(["1", "2", "3"], use_inner_text=True)
    for at, work in enumerate(works):
        link = items.nth(at).locator(f"a[href^='#work/{work.id}']")
        expect(link).to_have_count(1)
        expect(link.locator(".hang-title")).to_have_text(work.title, use_inner_text=True)
    expect(items.nth(0).locator("img")).to_have_count(1)
    for at in (1, 2):
        expect(items.nth(at).locator(".hang-byline")).to_have_text("Edward Hopper", use_inner_text=True)
        expect(items.nth(at)).to_contain_text("No picture", use_inner_text=True)
        expect(items.nth(at).locator("img")).to_have_count(0)
    ui.page.wait_for_load_state("networkidle")
    assert ui.requests_matching(f"/api/works/{works[1].id}/thumbnail") == []


def test_what_a_wall_will_not_do_with_a_work_is_said_under_it(ui, a_show):
    """Only where there is something to say: too small for a wall it hangs on, or archived."""
    works = [a_pictured_work("small", title="Small"), a_pictured_work("plain", title="Plain")]
    gone = {**a_pictured_work("gone", title="Gone"), "status": "archived"}
    theme_id = a_show([*works, gone])
    held = {}

    def with_a_judgement(route):
        body = {"theme": held["theme"], "works": [*works, gone], "too_small_for": {"small": ["The study"]}}
        route.fulfill(status=200, json=body)

    open_show(ui, theme_id)
    held.update(ui.page.evaluate("(id) => fetch(`/api/themes/${id}`).then((answer) => answer.json())", theme_id))
    ui.page.route(re.compile(rf"/api/themes/{theme_id}$"), with_a_judgement)
    open_show(ui, theme_id)

    expect(ui.page.locator(SHOWN).nth(0).locator(".hang-why")).to_have_text("Too small for The study")
    expect(ui.page.locator(SHOWN).nth(1).locator(".hang-why")).to_have_count(0)
    expect(ui.page.locator(SHOWN).nth(2).locator(".hang-why")).to_have_text("Archived, so no wall shows it")


def test_a_long_show_is_hung_as_it_is_reached_and_back_returns_to_the_same_place(ui, a_show):
    """Sixty at first; more by the scroll or by *Show more*; and as many again when Back returns."""
    works = [a_pictured_work(f"work-{at}", title=f"Study {at + 1}") for at in range(150)]
    open_show(ui, a_show(works))
    expect(ui.page.locator(SHOWN)).to_have_count(60)
    expect(ui.page.locator("#view .show-more-row p")).to_have_text("60 of 150 shown")

    ui.page.get_by_role("button", name="Show more").focus()
    ui.page.keyboard.press("Enter")
    expect(ui.page.locator(SHOWN).nth(119)).to_be_attached()
    ui.page.locator(SHOWN).last.scroll_into_view_if_needed()
    expect(ui.page.locator(SHOWN)).to_have_count(150)
    expect(ui.page.locator("#view .show-more-row")).to_have_count(0)

    last = ui.page.locator(f"{SHOWN} a").last
    last.scroll_into_view_if_needed()
    last.click()
    ui.page.wait_for_function("() => window.location.hash.startsWith('#work/')")
    ui.page.go_back()
    expect(ui.page.locator(SHOWN)).to_have_count(150)
    expect(ui.page.locator(SHOWN).last).to_be_in_viewport()


# -- what may be slow, or fail ---------------------------------------------------


@pytest.mark.parametrize("listing", ["slow", "failed"])
def test_the_show_does_not_wait_for_where_it_hangs(ui, evening, listing):
    """The theme's own answer is all it needs: the listing adds a line when it comes, and nothing when it does not."""
    theme, _works = evening
    held = []

    def answer(route):
        if listing == "failed":
            route.fulfill(status=500, json={"error": "It could not be read."})
        else:
            held.append(route)

    ui.page.route(re.compile(r"/api/themes$"), answer)
    open_show(ui, theme.id)

    expect_shown(ui, ["Gas", "Automat", "Office at Night"])
    expect_count(ui, "3 works")
    expect(ui.page.locator("#error")).to_be_hidden()
    expect(ui.page.locator("#view .no-default")).to_have_count(0)
    if listing == "slow":
        held[0].continue_()
        expect(ui.page.locator("#view .no-default")).to_have_count(1)


# -- walking through -------------------------------------------------------------


def _walk(ui):
    ui.page.get_by_role("button", name="Walk through", exact=True).click()
    viewer = ui.page.locator("dialog.looking[open]")
    viewer.wait_for()
    return viewer


def test_walking_through_goes_from_the_title_past_each_work_to_an_end(ui, a_show):
    """The cards stand in the cover's room and each work in its own; the order is the show's."""
    open_show(ui, a_show(cover_work_id="second", description=WORDS))
    viewer = _walk(ui)
    card = viewer.locator(".looking-card")

    expect(card.locator("h2")).to_have_text("Winter", use_inner_text=True)
    expect(card.locator(".show-words")).to_have_js_property("innerText", WORDS)
    expect(viewer).to_have_css("background-color", RED_CSS)
    card.get_by_role("button", name="Begin").click()
    expect(viewer.locator(".looking-label")).to_contain_text("Seascape", use_inner_text=True)
    expect(viewer.locator(".looking-count")).to_have_text("1 of 3")
    expect(viewer).to_have_css("background-color", BLUE_CSS)
    ui.page.keyboard.press("ArrowRight")
    expect(viewer.locator(".looking-label")).to_contain_text("Cranes", use_inner_text=True)
    ui.page.keyboard.press("ArrowRight")
    expect(viewer.locator(".looking-label")).to_contain_text("Horizon", use_inner_text=True)
    ui.page.keyboard.press("ArrowRight")

    expect(card).to_contain_text("You have seen all 3 works.", use_inner_text=True)
    expect(viewer).to_have_css("background-color", RED_CSS)
    expect(card.locator("button")).to_have_text(["Hang on…", "Walk through again", "Back to the theme"], use_inner_text=True)
    card.get_by_role("button", name="Walk through again").click()
    expect(ui.page.locator("dialog.looking")).to_have_count(1)
    expect(card.get_by_role("button", name="Begin")).to_be_focused()


def test_the_end_leads_back_to_the_theme_or_to_a_wall(ui, evening, services):
    """Two works have no picture, so they are passed by, and the end says how many were."""
    theme, _works = evening
    open_show(ui, theme.id)
    viewer = _walk(ui)
    ui.page.keyboard.press("ArrowRight")
    ui.page.keyboard.press("ArrowRight")
    expect(viewer.locator(".looking-card")).to_contain_text(
        "You have seen 1 of its 3 works. The other 2 have no picture to show.", use_inner_text=True
    )
    viewer.get_by_role("button", name="Back to the theme").click()
    expect(ui.page.locator("dialog.looking")).to_have_count(0)
    expect(ui.page.get_by_role("button", name="Walk through", exact=True)).to_be_focused()

    viewer = _walk(ui)
    ui.page.keyboard.press("ArrowRight")
    ui.page.keyboard.press("ArrowRight")
    viewer.get_by_role("button", name="Hang on…").click()
    expect(ui.page.locator("dialog.confirm[open] .confirm-title")).to_have_text("Hang Evening on The wall?")
    ui.page.click("dialog.confirm .confirm-actions button:has-text('Hang')")
    expect(ui.page.locator("#view .theme-facts")).to_contain_text("Hanging on The wall", use_inner_text=True)
    assert [wall.name for wall in services.display.walls_hanging(theme.id)] == ["The wall"]


def test_a_show_of_one_work_says_one(ui, a_show):
    open_show(ui, a_show([a_pictured_work("only", mat=RED, title="Alone")]))
    expect_count(ui, "1 work")
    viewer = _walk(ui)
    expect(viewer.locator(".show-facts")).to_have_text("1 work", use_inner_text=True)
    ui.page.keyboard.press("ArrowRight")
    ui.page.keyboard.press("ArrowRight")

    expect(viewer.locator(".looking-card")).to_contain_text("You have seen the one work in it.", use_inner_text=True)


def test_pressing_the_cover_begins_the_walk(ui, a_show):
    """To a pointer the picture is the way in; to a keyboard the button beside it is, and is the one stop."""
    open_show(ui, a_show())
    expect(ui.page.locator("#view .show-cover :is(a, button, [tabindex])")).to_have_count(0)

    ui.page.locator("#view .show-cover img").click()

    expect(ui.page.locator("dialog.looking[open] .looking-card h2")).to_have_text("Winter", use_inner_text=True)


# -- the collection itself ---------------------------------------------------------


@pytest.mark.parametrize("described", [None, WORDS])
def test_the_whole_collection_is_not_dressed_as_a_show(ui, a_show, described):
    """Nobody chose it or its order: no room, no numbers, no card, and no invitation to write
    of it. Words it has already are not hidden."""
    open_show(ui, a_show(name="All works", description=described))

    expect(ui.page.locator("#view h1")).to_have_text("All works", use_inner_text=True)
    expect(ui.page.locator(f"{SHOWN} .hang-title")).to_have_text(["Seascape", "Cranes", "Horizon"], use_inner_text=True)
    expect(ui.page.locator("#view .room, #view .hang-place, #view .show-cover")).to_have_count(0)
    expect(ui.page.locator("#view .show-works .hang ul")).to_have_count(1)
    expect(ui.page.get_by_role("link", name="Write a few words for the wall")).to_have_count(0)
    expect(ui.page.locator("#view .theme-description")).to_have_count(1 if described else 0)

    viewer = _walk(ui)
    expect(viewer.locator(".looking-label")).to_contain_text("Seascape", use_inner_text=True)
    expect(viewer.locator(".looking-card")).to_have_count(0)


def test_on_a_phone_every_act_is_reachable_without_a_sideways_scroll(ui, a_show):
    ui.page.set_viewport_size(PHONE)
    open_show(ui, a_show(name=SIXTY, description=WORDS))
    expect(ui.page.locator(SHOWN)).to_have_count(3)

    report = ui.page.evaluate("""() => {
          const controls = [...document.querySelectorAll('#view .show-acts :is(a, button)')];
          const acts = controls.map((node) => node.getBoundingClientRect());
          return {
            outside: acts.filter((at) => at.right > window.innerWidth || at.left < 0).length,
            short: acts.filter((at) => at.height < 44).length,
            sideways: document.documentElement.scrollWidth > window.innerWidth,
          };
        }""")
    assert report == {"outside": 0, "short": 0, "sideways": False}
