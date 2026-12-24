"""The Themes index, each theme as its poster, and *New theme…*, in a real browser.

`#theme` hangs every theme as a poster: its cover on its own mat, its title set large, a
line for how many works and where it hangs. The whole collection, *All works*, is not a
show anybody made and stands apart from them. *New theme…* begins with a name or with
pictures, whichever there is first.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from theme_page import choice, expect_shown

PHONE = {"width": 390, "height": 844}

TITLES = ("Autumn Rhythm", "Blue Poles", "Convergence", "Number 1")

#: As long as a title is likely to get, with a word as long as one line of a phone.
LONG = (
    "What the light was doing on the afternoons nobody wrote down, and Donaudampfschifffahrtsgesellschaft posters besides, 1890"
)
#: Few letters for a title and many for a word.
ONE_WORD = "Donaudampfschifffahrtsgesellschaft"


@pytest.fixture
def winter(services, service):
    """A theme of four works in a known order, none with a picture, hanging nowhere."""
    theme = services.display.add_theme(name="Winter")
    for position, title in enumerate(TITLES):
        work = service.add_artwork(title=title)
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    return theme


@pytest.fixture
def evenings(services, work_with_an_image):
    """Two works with pictures, hanging on one wall."""
    works = [work_with_an_image(title) for title in ("Gas", "Automat")]
    theme = services.display.add_theme(name="Evenings")
    for position, work in enumerate(works):
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    services.display.activate_theme(theme.id, wall_id=services.display.survey_walls()[0].wall.id)
    return theme, works


def _poster(ui, theme):
    return ui.page.locator(f"li.poster[data-theme='{theme.id}']")


# -- the posters ---------------------------------------------------------------


def test_a_poster_says_what_the_theme_is_and_links_to_it(ui, evenings, winter):
    """Title, how many works and where it hangs; the title is the link."""
    theme, _works = evenings
    ui.open("#theme")
    poster = _poster(ui, theme)

    expect(poster.locator("h2 a")).to_have_text("Evenings", use_inner_text=True)
    expect(poster.locator("h2 a")).to_have_attribute("href", f"#theme/{theme.id}")
    expect(poster.locator(".poster-line")).to_have_text("2 works · Hanging on The wall", use_inner_text=True)
    expect(ui.page.locator("li.poster", has_text="Hanging on")).to_have_count(1)


def test_a_poster_shows_the_work_chosen_as_the_cover(ui, evenings, services):
    """The second of two, so the first with a picture is not what makes this pass; then that one, with none chosen."""
    theme, (first, second) = evenings
    image = _poster(ui, theme).locator(".poster-picture img")
    services.display.update_theme(theme.id, cover_work_id=second.id)
    ui.open("#theme")
    expect(image).to_have_count(1)
    expect(image).to_have_attribute("src", re.compile(re.escape(f"/api/works/{second.id}/thumbnail")))

    services.display.update_theme(theme.id, cover_work_id=None)
    ui.open("#theme")
    expect(image).to_have_attribute("src", re.compile(re.escape(f"/api/works/{first.id}/thumbnail")))


@pytest.mark.parametrize("known", [True, False])
def test_a_poster_stands_on_its_cover_s_mat_and_stands_without_it(ui, evenings, known):
    """The colour is read from the work, one read a poster, and only the colour is lost when that fails."""
    theme, (first, _second) = evenings
    work = a_pictured_work(first.id, mat="#7a2f2a")
    ui.serve(re.compile(rf"/api/works/{first.id}$"), {"work": work} if known else (500, {"error": "It could not be read."}))
    ui.open("#theme")
    poster = _poster(ui, theme)

    expect(poster.locator("h2")).to_be_visible()
    expect(poster.locator(".poster-picture img")).to_be_visible()
    if known:
        expect(poster).to_have_css("background-color", "rgb(122, 47, 42)")
    else:
        ui.page.wait_for_load_state("networkidle")
        expect(poster).not_to_have_css("background-color", "rgb(122, 47, 42)")
        expect(ui.page.locator("#error")).to_be_hidden()


def test_a_poster_is_one_tab_stop_and_pressed_anywhere(ui, winter, services):
    """Two themes, so arriving at the one pressed is not arriving at the only one."""
    services.display.add_theme(name="Late night")
    ui.open("#theme")
    poster = _poster(ui, winter)

    expect(poster.locator("a, button, [tabindex]")).to_have_count(1)
    expect(poster.locator(".poster-picture")).to_have_attribute("aria-hidden", "true")
    # Not on the title: on the ground of the poster, below it.
    poster.locator(".poster-picture").click(force=True)
    ui.page.wait_for_selector("#view h1:has-text('Winter')")

    assert ui.page.evaluate("() => window.location.hash") == f"#theme/{winter.id}"
    expect_shown(ui, TITLES)


def test_a_poster_s_wall_opens_the_wall_and_not_the_theme(ui, evenings):
    theme, _works = evenings
    ui.open("#theme")

    _poster(ui, theme).get_by_role("link", name="The wall").click()

    ui.page.wait_for_selector("#view h1:has-text('Walls')")


def test_the_index_offers_no_act_on_a_theme(ui, winter):
    """Naming, deleting, hanging and what is in it are the theme page's, and only creating is here."""
    ui.open("#theme")
    ui.page.wait_for_selector("li.poster")

    expect(ui.page.locator("#view button")).to_have_text(["New theme…"], use_inner_text=True)
    expect(ui.page.locator("#view :is(input, select, table)")).to_have_count(0)


def test_a_theme_with_works_and_no_pictures_says_so(ui, winter):
    """An empty poster on a theme of four works must not read as an empty theme."""
    ui.open("#theme")

    expect(_poster(ui, winter).locator(".poster-line")).to_have_text("4 works · no pictures yet", use_inner_text=True)
    expect(_poster(ui, winter).locator("img")).to_have_count(0)


def test_an_empty_theme_does_not_claim_its_pictures_are_missing(ui, services):
    """The paired negative: no works is no pictures, and saying both is saying it twice."""
    quiet = services.display.add_theme(name="Quiet")
    ui.open("#theme")

    expect(_poster(ui, quiet).locator(".poster-line")).to_have_text("Nothing in it yet", use_inner_text=True)


@pytest.mark.parametrize("wider_type", [False, True], ids=["this-machine's-fonts", "wider-fonts"])
@pytest.mark.parametrize("name", [LONG, ONE_WORD], ids=["many-words", "one-word"])
def test_a_long_title_stays_inside_its_poster_on_a_phone(ui, services, name, wider_type):
    """Again with every letter spaced a tenth of an em wider, because CI's fonts set wider
    than this Mac's: a fit that holds only for the fonts it was measured with is luck."""
    theme = services.display.add_theme(name=name)
    ui.page.set_viewport_size(PHONE)
    ui.open("#theme")
    title = _poster(ui, theme).locator("h2 a")
    expect(title).to_have_text(name, use_inner_text=True)
    if wider_type:
        ui.page.add_style_tag(content="* { letter-spacing: 0.1em !important; }")

    assert title.evaluate("""(node) => {
          const range = document.createRange();
          range.selectNodeContents(node);
          const poster = node.closest('.poster').getBoundingClientRect();
          return [...range.getClientRects()].every((line) => line.left >= poster.left && line.right <= poster.right + 1)
            && document.documentElement.scrollWidth <= window.innerWidth;
        }""")
    if name == ONE_WORD:
        lines = title.evaluate("""(node) => {
              const range = document.createRange();
              range.selectNodeContents(node);
              return range.getClientRects().length;
            }""")
        assert lines == 1, "a word was broken to fit"


# -- the page's head, and the collection itself --------------------------------------


def test_the_index_opens_with_its_name_its_facts_and_its_one_act(ui, services, winter):
    """The page rules: the name, one line of facts with the act beside them, then the posters."""
    all_works = services.display.add_theme(name="All works")
    services.display.make_default(all_works.id)
    ui.open("#theme")
    ui.page.wait_for_selector("li.poster")

    order = ui.page.locator("#view").evaluate("(node) => [...node.children].map((child) => child.className || child.tagName)")
    assert order == ["H1", "themes-line", "posters", "whole-collection"]
    expect(ui.page.locator("#view .themes-line .page-facts")).to_have_text(
        "2 themes · All works is the default", use_inner_text=True
    )
    expect(ui.page.locator("#view .themes-line").get_by_role("button", name="New theme…")).to_be_visible()


@pytest.mark.parametrize("name", ["All works", "all works"])
def test_the_whole_collection_is_not_offered_as_a_show(ui, services, winter, name):
    """Nobody chose it: it has a line under the posters and no poster of its own."""
    whole = services.display.add_theme(name=name)
    ui.open("#theme")

    expect(ui.page.locator("li.poster h2")).to_have_text(["Winter"], use_inner_text=True)
    line = ui.page.locator(f"section.whole-collection[data-theme='{whole.id}']")
    expect(line.locator("h2 a")).to_have_attribute("href", f"#theme/{whole.id}")
    expect(line).to_contain_text("Nothing in it yet", use_inner_text=True)


# -- New theme… -------------------------------------------------------------------------


def _new_theme(ui):
    ui.open("#theme")
    ui.page.get_by_role("button", name="New theme…").click()
    dialog = ui.page.locator("dialog.panel-dialog[open]")
    dialog.wait_for()
    return dialog


def _made(services, name):
    [theme] = [theme for theme in services.display.list_themes() if theme.name == name]
    return theme


def test_new_theme_from_a_name_creates_it_and_opens_it(ui, services):
    dialog = _new_theme(ui)
    dialog.get_by_label("Name", exact=True).fill("  Late night  ")
    dialog.get_by_role("button", name="Create", exact=True).click()
    dialog.wait_for(state="detached")

    ui.page.wait_for_selector("#view h1:has-text('Late night')")
    made = _made(services, "Late night")
    assert made.description is None
    assert ui.page.evaluate("() => window.location.hash") == f"#theme/{made.id}"


def test_new_theme_from_pictures_hangs_them_in_the_order_they_were_chosen(ui, services, work_with_an_image):
    """Newest first is how they are offered and not how they are chosen, so the two orders differ."""
    works = {title: work_with_an_image(title) for title in ("Automat", "Gas")}
    dialog = _new_theme(ui)
    expect(dialog.locator(".choice-title").first).to_have_text("Gas", use_inner_text=True)
    for title in ("Automat", "Gas"):
        choice(dialog, title).click()
    expect(dialog.locator(".choice[data-chosen] .choice-place")).to_have_text(["2", "1"], use_inner_text=True)
    dialog.get_by_label("Name", exact=True).fill("Evenings")
    dialog.get_by_role("button", name="Create with 2 works").click()
    dialog.wait_for(state="detached")

    expect_shown(ui, ["Automat", "Gas"])
    assert list(services.display.theme_work_ids(_made(services, "Evenings").id)) == [works["Automat"].id, works["Gas"].id]


@pytest.mark.parametrize(("taken", "given"), [((), "Untitled"), (("Untitled", "Untitled 2"), "Untitled 3")])
def test_pictures_with_no_name_yet_are_kept_and_the_title_is_next(ui, services, work_with_an_image, taken, given):
    for name in taken:
        services.display.add_theme(name=name)
    work_with_an_image("Automat")
    dialog = _new_theme(ui)
    choice(dialog, "Automat").click()
    dialog.get_by_role("button", name="Create with 1 work").click()
    dialog.wait_for(state="detached")

    title = ui.page.get_by_label("Title", exact=True)
    expect(title).to_have_value(given)
    expect(title).to_be_focused()
    assert len(services.display.theme_work_ids(_made(services, given).id)) == 1


def test_what_was_chosen_stays_chosen_while_the_search_changes(ui, services, work_with_an_image):
    for title in ("Office at Night", "Automat"):
        work_with_an_image(title)
    dialog = _new_theme(ui)
    choice(dialog, "Automat").click()

    search = dialog.get_by_label("Search your collection", exact=True)
    search.fill("Office")
    expect(dialog.locator(".choice-title")).to_have_text(["Office at Night"], use_inner_text=True)
    expect(dialog.get_by_role("button", name="Create with 1 work")).to_be_visible()
    choice(dialog, "Office at Night").click()
    search.fill("")
    expect(choice(dialog, "Automat").get_by_role("checkbox")).to_be_checked()
    expect(dialog.get_by_role("button", name="Create with 2 works")).to_be_visible()

    search.fill("nothing is called this")
    expect(dialog.locator(".choosing-said")).to_have_text("Nothing in your collection matches “nothing is called this”.")


def test_a_long_collection_is_offered_a_page_at_a_time(ui):
    """The second page as the end of the first comes near, asked for from where that one stopped."""
    works = [a_pictured_work(f"work-{at}") for at in range(150)]
    serve_pictures(ui, works)

    def a_page(route):
        offset = int(re.search(r"offset=(\d+)", route.request.url).group(1))
        part = works[offset : offset + 100]
        body = {
            "works": part,
            "total": 150,
            "limit": 100,
            "offset": offset,
            "truncated": offset + len(part) < 150,
            "facets": [],
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    ui.page.route(re.compile(r"/api/works\?"), a_page)
    dialog = _new_theme(ui)
    expect(dialog.locator(".choice")).to_have_count(100)
    assert not [url for url in ui.requests_matching("/api/works?") if "offset=100" in url]

    dialog.locator(".choice").last.scroll_into_view_if_needed()

    expect(dialog.locator(".choice")).to_have_count(150)
    expect(dialog.get_by_role("button", name="Show more")).to_be_hidden()


def test_a_collection_that_cannot_be_read_does_not_stop_a_name(ui, services):
    ui.serve(re.compile(r"/api/works\?"), [(503, {"error": "The Library is being mended."})])
    dialog = _new_theme(ui)
    expect(dialog.locator(".choosing-said")).to_contain_text("Your collection could not be read", use_inner_text=True)
    expect(dialog.get_by_role("button", name="Try again")).to_be_visible()

    dialog.get_by_label("Name", exact=True).fill("Late night")
    dialog.get_by_role("button", name="Create", exact=True).click()

    ui.page.wait_for_selector("#view h1:has-text('Late night')")


def test_works_that_could_not_be_added_to_a_new_theme_are_said_on_its_page(ui, services, work_with_an_image):
    """The theme was made, so it is opened, and what went wrong is said where opening it does not clear it."""
    work_with_an_image("Automat")
    ui.serve("**/api/themes/*/works/bulk", (503, {"error": "The Library is being mended."}))
    dialog = _new_theme(ui)
    dialog.get_by_label("Name", exact=True).fill("Late night")
    choice(dialog, "Automat").click()
    dialog.get_by_role("button", name="Create with 1 work").click()

    ui.page.wait_for_selector("#view h1:has-text('Late night')")
    expect(ui.page.locator("#failures-elsewhere p")).to_contain_text("Couldn't add 1 work to Late night: ", use_inner_text=True)


@pytest.mark.parametrize("leave", ["Cancel", "Escape"])
def test_leaving_new_theme_creates_nothing(ui, services, winter, leave):
    before = {theme.id for theme in services.display.list_themes()}
    dialog = _new_theme(ui)
    dialog.get_by_label("Name", exact=True).fill("Late night")
    if leave == "Escape":
        ui.page.keyboard.press("Escape")
    else:
        dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="detached")

    assert {theme.id for theme in services.display.list_themes()} == before
    assert ui.page.evaluate("() => document.activeElement.textContent") == "New theme…"


def test_a_refused_name_is_said_in_the_dialog_and_nothing_is_made(ui, services, winter):
    before = {theme.id for theme in services.display.list_themes()}
    dialog = _new_theme(ui)
    dialog.get_by_label("Name", exact=True).fill("   ")
    create = dialog.get_by_role("button", name="Create", exact=True)
    create.click()

    assert "Couldn't create the theme" in ui.said_beside(create)
    expect(dialog).to_be_visible()
    assert {theme.id for theme in services.display.list_themes()} == before
