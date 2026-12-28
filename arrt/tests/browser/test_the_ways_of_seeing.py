"""The ways of seeing the collection: what each one tells a person, and that each is an address.

Hung, By year, By colour and the List here; the wall drawn to scale is
`test_true_scale.py`, and what narrows them is `test_the_collection.py`. The arithmetic
under each (which decade, which colour) is `tests/unit/test_the_years.py` and
`test_the_colours.py`; these hold that the page does as it says.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import a_facet_group, a_facet_option, a_listing
from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect

PHONE = {"width": 390, "height": 844}

#: Each view's name on its link, and what it has painted once it is there.
VIEWS = {
    "years": ("By year", "#view .years .stretch"),
    "colours": ("By colour", "#view .colours section.colour"),
    "list": ("List", "#view table.work-table tbody tr"),
    "scale": ("True scale", "#view .scale li[data-artwork]"),
}


def paged(ui, works, *, page=25, facets=()):
    """Answer `GET /api/works` as the server does, `limit` or `page` works at a time from `offset`."""

    def handler(route):
        def asked(name, usual):
            found = re.search(rf"[?&]{name}=(\d+)", route.request.url)
            return int(found.group(1)) if found else usual

        offset, limit = asked("offset", 0), asked("limit", page)
        some = works[offset : offset + limit]
        body = a_listing(some, total=len(works), truncated=offset + limit < len(works), offset=offset, facets=facets)
        body["limit"] = limit
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    ui.page.route("**/api/works?*", handler)


def many(count, **facts):
    """Works of three shapes in turn, which is what makes a row something to break."""
    shapes = [(1600, 1200), (1000, 1500), (1200, 1200)]
    return [a_pictured_work(f"w{at:03d}", *shapes[at % 3], title=f"Study {at:03d}", **facts) for at in range(count)]


# -- each is an address --------------------------------------------------------------------


@pytest.mark.parametrize("view", list(VIEWS))
def test_a_way_of_seeing_them_is_an_address_that_keeps_what_narrows_them(ui, view):
    """In the address, so a link, a reload and Back all land on it, with the narrowing and the order kept."""
    works = many(3, height_cm=60, width_cm=80, palette=["Blue"], year=1931)
    serve_pictures(ui, works)
    paged(ui, works)
    label, painted = VIEWS[view]
    ui.open("#collection?q=study&sort=artist")
    expect(ui.page.locator(".hang li")).to_have_count(3)

    ui.page.click(f"#view nav.views a:text-is('{label}')")

    expect(ui.page.locator(painted).first).to_be_visible()
    expect(ui.page.locator("#view nav.views a[aria-current='true']")).to_have_text(label, use_inner_text=True)
    assert ui.page.evaluate("() => location.hash") == f"#collection?q=study&sort=artist&view={view}"
    expect(ui.page.locator(".narrowed-word")).to_have_text(["“study”"], use_inner_text=True)

    ui.page.reload()
    expect(ui.page.locator(painted).first).to_be_visible()
    ui.page.go_back()
    expect(ui.page.locator("#view nav.views a[aria-current='true']")).to_have_text("Hung", use_inner_text=True)
    expect(ui.page.locator(".hang li")).to_have_count(3)


def test_a_way_nobody_offers_is_the_usual_one(ui, seeded_service):
    ui.open("#collection?view=sideways")

    expect(ui.page.locator(".hang li")).to_have_count(3)
    expect(ui.page.locator("#view nav.views a[aria-current='true']")).to_have_text("Hung", use_inner_text=True)
    expect(ui.page.locator("#error")).to_be_hidden()


# -- by year --------------------------------------------------------------------------------


def told(ui):
    """What By year says from the top down: its headings, and the lines between them."""
    return ui.page.locator("#view .years > .years-nothing, #view .years h2")


def test_by_year_says_which_decades_and_what_is_missing_between_them(ui, service, seeded_service):
    """Against the real server, whose order it is: decades since 1800, centuries before, what is
    missing said between two that are there, and the works with no year under the century their
    source gives, or last of all."""
    dates = ["1951", "1650", "17th century", "1931", "1935", None, "Edo period (1615–1868)", "1890", "19th century"]
    for number, date in enumerate(dates):
        service.add_artwork(title=f"Dated {number}", date_created=date)

    ui.open("#collection?q=dated&view=years")

    expect(told(ui)).to_have_text(
        [
            "17th century",
            "Nothing from the 18th century",
            "19th century",
            "1890s",
            "Nothing from 1900 to 1929",
            "1930s",
            "Nothing from the 1940s",
            "1950s",
            "Without a year",
        ],
        use_inner_text=True,
    )
    under = {
        heading: ui.page.locator("#view .stretch", has=ui.page.locator(f"h2:text-is('{heading}')")).locator(".hang-title")
        for heading in ("17th century", "1930s", "Without a year")
    }
    expect(under["17th century"]).to_have_text(["Dated 2", "Dated 1"], use_inner_text=True)
    expect(under["1930s"]).to_have_text(["Dated 3", "Dated 4"], use_inner_text=True)
    expect(under["Without a year"]).to_have_count(2)
    # A work that says only its period still says that much.
    expect(ui.page.locator(".hang-byline", has_text="Edo period")).to_be_visible()


def test_the_years_a_work_was_still_being_made_in_are_not_missing(ui, service, seeded_service):
    """Any of the works in a stretch may run on past it, not only the last one hung there."""
    for at, date in enumerate(["1931", "1932–45", "1938", "1961", "1982"]):
        service.add_artwork(title=f"Span {at}", date_created=date)

    ui.open("#collection?q=span&view=years")

    expect(ui.page.locator("#view .years > .years-nothing, #view .years h2")).to_have_text(
        ["1930s", "Nothing from the 1950s", "1960s", "Nothing from the 1970s", "1980s"], use_inner_text=True
    )


def test_a_work_dated_only_by_its_century_is_in_place_on_the_first_page(ui, service, seeded_service):
    """The server puts every work with no year after all that have one. Read a page at a time,
    a "17th century" would be the last thing on the page, or appear above the reader."""
    for number in range(60):
        service.add_artwork(title=f"Dated {number:02d}", date_created=str(1600 + 5 * number))
    service.add_artwork(title="Dated by its century", date_created="17th century")
    service.add_artwork(title="Dated by nobody")

    ui.open("#collection?q=dated&view=years")

    expect(ui.page.locator("#view .stretch h2").first).to_have_text("16th century", use_inner_text=True)
    seventeenth = ui.page.locator("#view .stretch").nth(1)
    expect(seventeenth.locator("h2")).to_have_text("17th century", use_inner_text=True)
    expect(seventeenth.locator(".hang-title").first).to_have_text("Dated by its century", use_inner_text=True)

    ui.show_more()

    expect(ui.page.locator(".hang li")).to_have_count(62)
    ids = ui.page.eval_on_selector_all(".hang li", "nodes => nodes.map((n) => n.dataset.artwork)")
    assert len(set(ids)) == 62, "a work was hung twice"
    expect(ui.page.locator("#view .stretch").last.locator(".hang-title")).to_have_text(["Dated by nobody"], use_inner_text=True)
    expect(ui.view).not_to_contain_text("not on this page", use_inner_text=True)


def test_a_decade_a_page_ends_in_is_one_decade(ui):
    """Thirty works of one decade arrive in two answers and hang under one heading."""
    works = many(30, year=1931, date_created="1931")
    serve_pictures(ui, works)
    paged(ui, works)
    ui.open("#collection?view=years")
    ui.show_more()

    expect(ui.page.locator(".hang li")).to_have_count(30)
    expect(ui.page.locator("#view .stretch h2")).to_have_text(["1930s"], use_inner_text=True)
    expect(ui.page.locator(".years-nothing")).to_have_count(0)


# -- by colour ----------------------------------------------------------------------------------


def test_by_colour_the_page_is_the_colour_of_what_hangs_on_it(ui):
    works = [
        a_pictured_work("night", title="Night", palette=["Black", "Blue"]),
        a_pictured_work("barn", title="Barn", palette=["Red"]),
        a_pictured_work("sea", title="Sea", palette=["Dark", "Blue"]),
        a_pictured_work("poppies", title="Poppies", palette=["Red", "Green"]),
        a_pictured_work("untold", title="Untold", palette=[]),
    ]
    serve_pictures(ui, works)
    paged(ui, works)

    ui.open("#collection?view=colours")

    rooms = ui.page.locator("#view .colours > section")
    expect(rooms.locator("h2")).to_have_text(["Red", "Blue", "Black", "No colour noted"], use_inner_text=True)
    expect(ui.page.locator("#view .hang-title")).to_have_text(["Barn", "Poppies", "Sea", "Night", "Untold"], use_inner_text=True)
    # Each room is its own ground, and begins as the one before it, so the page shifts as it is walked.
    grounds = rooms.evaluate_all(
        "rooms => rooms.map((r) => [r.style.getPropertyValue('--before'), r.style.getPropertyValue('--ground')])"
    )
    assert len({ground for _, ground in grounds}) == 4, f"rooms share a ground: {grounds}"
    assert [before for before, _ in grounds[1:]] == [ground for _, ground in grounds[:-1]]


def test_by_colour_two_thousand_works_are_drawn_as_they_are_reached(ui):
    works = many(300, palette=["Blue"])
    serve_pictures(ui, works)
    paged(ui, works)
    ui.open("#collection?view=colours")
    ui.page.wait_for_selector(".hang li")

    expect(ui.page.locator("#view .page-facts")).to_have_text("300 works", use_inner_text=True)
    drawn = ui.page.locator(".hang li").count()  # one-shot: how many are drawn before anybody scrolls
    assert drawn < 200, f"{drawn} works were drawn before anybody reached them"
    ui.show_more()
    expect(ui.page.locator(".hang li")).to_have_count(300)


# -- putting six pictures in a theme while looking at them ------------------------------------------


def test_a_press_on_a_picture_picks_it_while_selecting_and_opens_it_otherwise(ui, services, seeded_service):
    """The picture is what is being chosen, so it is what is pressed; the tick is a few pixels of it."""
    theme = services.display.add_theme(name="By the bed")
    works = {entry.artwork.title: entry.artwork.id for entry in seeded_service.list_artworks().entries}
    ui.open("#collection")
    ui.page.click("button.select-toggle")

    for title in ("Nighthawks", "The Persistence of Memory", "I Saw the Figure 5 in Gold"):
        ui.page.locator(".hang li", has_text=title).locator(".picture").click()
    expect(ui.page.locator(".selection-status")).to_have_text("3 selected.", use_inner_text=True)
    # A second press puts one back.
    ui.page.locator(".hang li", has_text="Nighthawks").locator(".picture").click()
    expect(ui.page.locator(".selection-status")).to_have_text("2 selected.", use_inner_text=True)
    assert ui.page.evaluate("() => location.hash") == "#collection"

    ui.page.click("button.selection-add")
    ui.page.click("dialog button.add-confirm")
    expect(ui.page.locator(".selection-status")).to_have_text("Added 2 works to By the bed. Open By the bed", use_inner_text=True)
    assert set(services.display.theme_work_ids(theme.id)) == set(works.values()) - {works["Nighthawks"]}

    ui.page.click("button.select-toggle")
    ui.page.locator(".hang li", has_text="Nighthawks").locator(".picture").click()
    ui.page.wait_for_selector("#view h1:text-is('Nighthawks')")


def test_while_selecting_the_keyboard_still_opens_a_work_and_ticks_it_at_the_next_stop(ui, seeded_service):
    """A link a screen reader has just called a link does what links do."""
    ui.open("#collection")
    ui.page.click("button.select-toggle")
    first = ui.page.locator(".hang li").first
    first.locator("a.hang-link").focus()

    ui.page.keyboard.press("Tab")
    ui.page.keyboard.press("Space")
    expect(ui.page.locator(".selection-status")).to_have_text("1 selected.", use_inner_text=True)
    expect(first.locator("input.tile-select")).to_be_checked()

    first.locator("a.hang-link").focus()
    ui.page.keyboard.press("Enter")
    ui.page.wait_for_function("() => location.hash.startsWith('#work/')")


@pytest.mark.parametrize("view", ["years", "colours", "list"])
def test_works_can_be_picked_in_every_view_that_draws_them_all_near_enough_to_press(ui, seeded_service, view):
    ui.open(f"#collection?view={view}")
    ui.page.click("button.select-toggle")

    expect(ui.page.locator("#view [data-artwork] input.tile-select:visible")).to_have_count(3)


# -- walking through them -----------------------------------------------------------------------------


@pytest.fixture
def three_dated(ui):
    works = [
        a_pictured_work("c", title="Coast", year=1890, date_created="1890"),
        a_pictured_work("a", title="Apples", year=1931, date_created="1931"),
        a_pictured_work("b", title="Bridge", year=None, date_created="17th century"),
    ]
    serve_pictures(ui, works)
    paged(ui, works)
    return works


@pytest.mark.parametrize(
    ("address", "order"),
    [("#collection", ["Coast", "Apples", "Bridge"]), ("#collection?view=years", ["Bridge", "Coast", "Apples"])],
    ids=["hung", "by year"],
)
def test_walk_through_takes_them_in_the_order_they_are_seen_in(ui, three_dated, address, order):
    ui.open(address)
    ui.page.click("button.walk-through")

    looking = ui.page.locator("dialog.looking")
    expect(looking).to_have_attribute("aria-label", "Your works")
    for at, title in enumerate(order):
        expect(looking.locator(".looking-count")).to_have_text(f"{at + 1} of 3", use_inner_text=True)
        expect(looking.locator("img.looking-picture").last).to_have_attribute("alt", re.compile(title))
        looking.get_by_role("button", name="Next").click()


def test_walk_through_reaches_every_work_of_a_narrowed_set_and_not_the_page_alone(ui):
    works = many(60)
    serve_pictures(ui, works)
    paged(ui, works)
    ui.open("#collection?q=study")
    ui.page.wait_for_selector(".hang li")

    ui.page.click("button.walk-through")

    looking = ui.page.locator("dialog.looking")
    expect(looking.locator(".looking-count")).to_have_text("1 of 60", use_inner_text=True)
    expect(looking).to_have_attribute("aria-label", "“study”")
    assert all("q=study" in url for url in ui.requests_matching("/api/works?"))


def test_with_no_picture_among_them_there_is_nothing_to_walk_through(ui, seeded_service):
    ui.open("#collection")
    expect(ui.page.locator(".hang li")).to_have_count(3)

    expect(ui.page.locator("button.walk-through")).to_have_count(0)


# -- coming back ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("view", "opener"),
    [
        ("hung", "a.hang-link"),
        ("years", "a.hang-link"),
        ("colours", "a.hang-link"),
        ("list", "a.row-title"),
    ],
)
def test_back_finds_the_work_where_it_was_in_the_window(ui, view, opener):
    """Far down, past the first answer. The pages are laid out by script once they are up, so a
    scroll restored before that would land at the end of a page with no height yet."""
    works = [{**work, "year": 1700 + 3 * at, "palette": ["Blue"] if at % 2 else ["Red"]} for at, work in enumerate(many(90))]
    serve_pictures(ui, works)
    paged(ui, works)
    ui.page.route(re.compile(r"/api/works/w\d+$"), lambda route: route.fulfill(status=404, json={"error": "Not here."}))
    ui.open(f"#collection?view={view}")
    ui.show_more(until=75)
    target = ui.page.locator("#view [data-artwork]").nth(69)
    target.scroll_into_view_if_needed()
    link = target.locator(opener)
    link.evaluate("(node) => window.scrollBy(0, node.getBoundingClientRect().top - 200)")
    before = link.evaluate("(node) => node.getBoundingClientRect().top")
    assert ui.page.evaluate("() => window.scrollY") > 1500, "the work is near the top, so nothing is proved"
    work_id = target.get_attribute("data-artwork")  # one-shot: the work to come back to

    link.click()
    ui.page.wait_for_function("() => location.hash.startsWith('#work/')")
    ui.page.wait_for_function("() => window.scrollY === 0")
    ui.page.go_back()

    ui.page.wait_for_function(
        "([id, top]) => { const on = document.activeElement.closest('[data-artwork]');"
        " return on && on.dataset.artwork === id && Math.abs(document.activeElement.getBoundingClientRect().top - top) < 3; }",
        arg=[work_id, before],
    )


def test_back_finds_the_choices_out_as_they_were_left(ui):
    works = many(3)
    serve_pictures(ui, works)
    paged(ui, works, facets=[a_facet_group("movement", [a_facet_option("Cubism", 2), a_facet_option("Dada", 1)])])
    ui.page.route(re.compile(r"/api/works/w\d+$"), lambda route: route.fulfill(status=404, json={"error": "Not here."}))
    ui.open("#collection")
    ui.open_narrow()

    ui.page.locator("a.hang-link").first.click()
    ui.page.wait_for_function("() => location.hash.startsWith('#work/')")
    expect(ui.page.locator("aside.rails")).to_have_count(0)
    ui.page.go_back()

    expect(ui.page.locator("aside.rails")).to_be_visible()
    # Another arrival is a new page, and it opens on works.
    ui.page.click("#view nav.views a:text-is('List')")
    ui.page.evaluate("() => { location.hash = '#walls'; }")
    expect(ui.page.locator("#view .collection")).to_have_count(0)
    ui.page.evaluate("() => { location.hash = '#collection'; }")
    expect(ui.page.locator(".hang li")).to_have_count(3)
    expect(ui.page.locator("aside.rails")).to_be_hidden()


# -- changing what is on the page while standing on it ----------------------------------------------------


def test_a_choice_made_far_down_is_answered_from_the_top_of_what_it_chose_and_said(ui):
    options = [a_facet_option("Cubism", 90)]
    works = many(90)
    serve_pictures(ui, works)
    paged(ui, works, facets=[a_facet_group("movement", options)])
    ui.open("#collection")
    ui.open_narrow()
    ui.page.evaluate("() => window.scrollTo(0, 900)")
    ui.page.wait_for_function("() => window.scrollY > 500")

    ui.page.locator("button.facet-option", has_text="Cubism").click()

    expect(ui.page.locator(".narrowed-word")).to_have_text(["Cubism"], use_inner_text=True)
    expect(ui.page.locator("#view .collection-main [aria-live='polite']").last).to_have_text("90 works")
    ui.page.wait_for_function(
        "() => { const { top } = document.querySelector('#view .page-toolbar').getBoundingClientRect();"
        " return top >= -1 && top < 300; }"
    )
    # The choices stay out, and the keyboard stays on the one that was pressed.
    expect(ui.page.locator("aside.rails")).to_be_visible()
    expect(ui.page.locator("button.facet-option", has_text="Cubism")).to_be_focused()


def test_two_choices_made_before_the_first_is_answered_are_both_kept(ui):
    works = many(3)
    serve_pictures(ui, works)
    paged(ui, works, facets=[a_facet_group("movement", [a_facet_option("Cubism", 2), a_facet_option("Dada", 1)])])
    ui.open("#collection")
    ui.open_narrow()

    ui.page.evaluate("() => document.querySelectorAll('#narrow-panel .facet-option').forEach((choice) => choice.click())")

    ui.page.wait_for_function("() => location.hash === '#collection?movement=Cubism%7CDada'")
    expect(ui.page.locator(".narrowed-word")).to_have_text(["Cubism", "Dada"], use_inner_text=True)


# -- on a phone --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("view", ["hung", "scale", "years", "colours", "list"])
def test_nothing_runs_off_a_phone_whatever_the_works_are(ui_in_a_hand, view):
    """The shapes and the words no seeded work has: 3 to 1, 1 to 2.2, a title of 120 letters, an
    artist with a long name, no picture, no date. The page itself never moves sideways; the wall
    drawn to scale and the table move inside their own edges."""
    ui = ui_in_a_hand
    long = (
        "An Allegory of the Four Seasons with the Labours of the Months, the Zodiac, and a View of the Harbour from the Old Mill"
    )
    works = [
        a_pictured_work("wide", 3000, 1000, title=long, height_cm=60, width_cm=180, palette=["Red"]),
        a_pictured_work("tall", 1000, 2200, height_cm=220, width_cm=100, palette=["Blue"], year=None, date_created=None),
        a_pictured_work("bare", mat=None, height_cm=20, width_cm=15, image={"available": False, "note": None}),
    ]
    serve_pictures(ui, works)
    paged(ui, works)
    ui.open(f"#collection?view={view}&q=study")
    expect(ui.page.locator("#view [data-artwork]").first).to_be_visible()

    assert ui.page.evaluate("() => document.documentElement.scrollWidth") <= PHONE["width"]
    # Everything that can be pressed over the works is large enough to press.
    small = ui.page.eval_on_selector_all(
        "#view :is(nav.views a, .page-toolbar button, .narrowed-by :is(button, a))",
        "nodes => nodes.filter((n) => n.offsetParent).map((n) => [n.textContent, Math.round(n.getBoundingClientRect().height)])"
        ".filter(([, height]) => height < 44)",
    )
    assert small == [], f"too small for a finger: {small}"


def test_an_unknown_date_medium_or_artist_leaves_no_trace(ui):
    works = [a_pictured_work("bare", title="Bare", year=None, date_created=None)]
    serve_pictures(ui, works)
    paged(ui, works)
    ui.open("#collection")

    hung = ui.page.locator(".hang li")
    expect(hung).to_have_text("Bare", use_inner_text=True)
    expect(hung.locator(".hang-byline")).to_have_count(0)
