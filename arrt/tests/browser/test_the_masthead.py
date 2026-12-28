"""The front of the house, in a real browser: four places, their pages, and Manage.

`information-architecture.md` § Direction is the norm this file is the executed half
of, with `test_the_sidebar.py` for what is behind Manage: the four places and their
order, the pages listed under each, the page the product opens on, which of the two
frames a page is shown in, the bar a phone gets, and what the masthead says when the
appliance needs somebody. What the pages hold is their own files' business.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

#: The four places, in order. The whole list is asserted wherever it is read,
#: because addition is the failure: a fifth needs an owner's ruling.
PLACES = ["Today", "Discover", "Collection", "Walls"]

#: Each place's own pages, on the line under the masthead. Today and Walls are one
#: page each, so they have no line.
LINES = {
    "discover": ["Wander", "Ask", "Topics"],
    "collection": ["Works", "Artists", "Themes", "New arrivals"],
}

#: Every page at the front: its address, the place it is in, and its heading.
FRONT_PAGES = [
    ("today", "Today", "Today"),
    ("discover", "Discover", "Wander"),
    ("ask", "Discover", "Ask"),
    ("topics", "Discover", "Topics"),
    ("collection", "Collection", "Works"),
    ("artist", "Collection", "Artists"),
    ("theme", "Collection", "Themes"),
    ("to_review", "Collection", "New arrivals"),
    ("walls", "Walls", "Walls"),
]

PHONE = {"width": 390, "height": 844}


def on(ui, heading: str) -> None:
    """Wait for the page of that name. Its heading is all of its text, so *Works* is not *16 works*."""
    ui.page.locator("#view h1", has_text=re.compile(rf"^\s*{re.escape(heading)}\s*$")).first.wait_for()


def boxes(ui, selector: str) -> list[dict]:
    """Where each of them is on the screen, in the order of the page."""
    return [one.bounding_box() for one in ui.page.locator(selector).all()]  # one-shot: geometry, once the page has painted


def frame(ui) -> str:
    return ui.page.evaluate("() => document.body.dataset.frame")


# -- the four places and their pages ---------------------------------------------------


def test_the_front_is_four_places_and_no_more(ui, seeded_service):
    ui.open()

    expect(ui.page.locator("#front a")).to_have_text(PLACES, use_inner_text=True)
    expect(ui.page.locator("nav.sidebar")).to_be_hidden()


@pytest.mark.parametrize(("view", "place", "heading"), FRONT_PAGES)
def test_each_front_page_is_reached_by_clicking_and_says_where_it_landed(ui, seeded_service, view, place, heading):
    """Through its place, then its line, the way a person gets to it.

    One link in the page says "you are on this page", and it is the page's own; the
    place above it says only that it is the current one.
    """
    ui.open("#walls" if view != "walls" else "#today")
    ui.page.click(f"#front a:has-text('{place}')")
    line = ui.page.locator(f".section-line a[data-view='{view}']")
    if view not in ("today", "walls"):
        line.click()
    on(ui, heading)

    expect(ui.page.locator("[aria-current='page']")).to_have_text([re.compile(rf"^{heading}\b")])
    expect(ui.page.locator("#front a[aria-current]")).to_have_text([place], use_inner_text=True)
    assert ui.page.evaluate("() => location.hash") == f"#{view}"


@pytest.mark.parametrize(("view", "place", "heading"), FRONT_PAGES)
def test_each_front_page_is_addressable_and_lists_its_place_s_pages_only(ui, seeded_service, view, place, heading):
    ui.open(f"#{view}")
    on(ui, heading)

    expect(ui.page.locator("#front a[aria-current]")).to_have_text([place], use_inner_text=True)
    expected = LINES.get(place.lower(), [])
    shown = ui.page.locator(".section-line:visible .label")
    expect(shown).to_have_text(expected, use_inner_text=True)


def test_the_front_links_are_real_addresses(ui, seeded_service):
    """Links rather than buttons, so a page opens in a new tab."""
    ui.open("#collection")
    on(ui, "Works")

    for view, _place, _heading in FRONT_PAGES:
        link = ui.page.locator(f".masthead a[data-view='{view}']").first
        expect(link).to_have_attribute("href", f"#{view}")


def test_a_place_pressed_on_its_own_filtered_page_clears_the_filter(ui, seeded_service):
    """The link is the page's address and no more, so what was asked of the page goes."""
    ui.open("#collection?q=Nighthawks")
    ui.page.wait_for_selector("#view .narrowed-word:text-is('“Nighthawks”')")

    ui.page.click("#front a[data-view='collection']")

    ui.page.wait_for_function("() => location.hash === '#collection'")
    expect(ui.page.locator("#view .hang li")).to_have_count(3)
    expect(ui.page.locator("#view .narrowed-word")).to_have_count(0)


def test_the_product_opens_on_today(ui, seeded_service):
    ui.open()
    on(ui, "Today")

    expect(ui.page.locator("#front a[aria-current='page']")).to_have_text(["Today"], use_inner_text=True)
    expect(ui.page).to_have_title("Today - Arrt")


def test_an_address_naming_nothing_lands_on_today(ui, seeded_service):
    ui.open("#nonsense")
    on(ui, "Today")

    expect(ui.page.locator("#front a[aria-current='page']")).to_have_text(["Today"], use_inner_text=True)


# -- the two frames ------------------------------------------------------------------------


def test_manage_opens_status_in_the_other_frame(ui, seeded_service):
    ui.open("#walls")
    on(ui, "Walls")
    ui.page.click("#manage")
    on(ui, "Status")

    expect(ui.page.locator("nav.sidebar")).to_be_visible()
    expect(ui.page.locator("#manage")).to_have_attribute("aria-current", "true")
    expect(ui.page.locator("#front a[aria-current]")).to_have_count(0)

    # And back: the front is one press away, and the sidebar goes with the machinery.
    ui.page.click("#front a[data-view='walls']")
    on(ui, "Walls")
    expect(ui.page.locator("nav.sidebar")).to_be_hidden()
    expect(ui.page.locator("#manage[aria-current]")).to_have_count(0)


def test_changing_frames_leaves_nothing_of_the_page_before(ui, seeded_service):
    """Held back until read, so a slow Status is what is seen: the page being left
    would otherwise stand beside the sidebar for as long as it took."""
    ui.open("#walls")
    on(ui, "Walls")
    held = []

    def hold(route) -> None:
        held.append(route)

    ui.page.route("**/api/health", hold)
    ui.page.click("#manage")

    expect(ui.page.locator("nav.sidebar")).to_be_visible()
    expect(ui.page.locator("#view h1:text-is('Walls')")).to_have_count(0)
    for route in held:
        route.continue_()


def test_a_work_is_at_the_front_wherever_it_was_opened_from(ui, service, seeded_service):
    """A picture is a picture, opened from the queue or not; its way back still names the queue."""
    work = service.list_artworks(limit=1).entries[0].artwork
    ui.open(f"#work/{work.id}?from=queue")

    expect(ui.page.locator("#view a.back-link")).to_have_text("← Queue", use_inner_text=True)
    expect(ui.page.locator("nav.sidebar")).to_be_hidden()
    expect(ui.page.locator("#front a[aria-current]")).to_have_text(["Collection"], use_inner_text=True)
    # Its place, and no line of siblings: the way back is the breadcrumb.
    expect(ui.page.locator(".section-line:visible")).to_have_count(0)


@pytest.mark.parametrize(
    "address",
    ["#search?q=adam", "#search?q=adam&from=today", "#work/Q500242", "#work/Q500242?from=search/adam", "#artist/Q5592"],
)
def test_the_bar_marks_no_place_for_what_is_in_none_of_them(ui, seeded_service, address):
    """It said *Collection* over a work that is not in it, and over a search of everything there is."""
    ui.open(address)
    ui.page.wait_for_selector("#view h1")

    assert frame(ui) == "front"
    expect(ui.page.locator("#front a")).to_have_count(4)
    expect(ui.page.locator("header.masthead [aria-current]")).to_have_count(0)


@pytest.mark.parametrize(
    ("opener", "place"),
    [("?from=today", ["Today"]), ("?from=discover", ["Discover"]), ("?from=topic/Q1311", ["Discover"]), ("?from=collection", [])],
)
def test_a_work_not_in_the_collection_is_in_the_place_it_was_met(ui, seeded_service, opener, place):
    ui.open(f"#work/Q500242{opener}")
    ui.page.wait_for_selector("#view h1")

    expect(ui.page.locator("#front a[aria-current]")).to_have_text(place, use_inner_text=True)


def test_a_work_of_theirs_found_by_a_search_is_in_the_collection(ui, service, seeded_service):
    work = service.list_artworks(limit=1).entries[0].artwork
    ui.open(f"#work/{work.id}?from=search/adam")
    ui.page.wait_for_selector("#view h1")

    expect(ui.page.locator("#front a[aria-current]")).to_have_text(["Collection"], use_inner_text=True)


@pytest.mark.parametrize(("opener", "expected"), [("?from=to_review", "front"), ("?from=queue", "manage"), ("", "manage")])
def test_a_get_is_in_the_frame_of_whatever_opened_it(ui, seeded_service, opener, expected):
    """It has no half of its own, so it takes its opener's, and Queue's from a bookmark."""
    ui.open(f"#get/not-a-real-id{opener}")
    ui.page.wait_for_selector("#view h1")

    assert frame(ui) == expected


# -- the old addresses --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "heading"),
    [
        ("#collection?q=Nighthawks", "Works"),
        ("#works", "Works"),
        ("#to_review", "New arrivals"),
        ("#discovery", "Ask"),
        ("#discover?term=winter%20light", "Ask"),
        ("#discover", "Wander"),
        ("#themes", "Themes"),
        ("#manifest", "Walls"),
        ("#health", "Status"),
        ("#clients", "Players"),
    ],
)
def test_an_address_from_the_old_layout_opens_its_screen_or_its_successor(ui, seeded_service, old, heading):
    ui.open(old)
    on(ui, heading)


def test_an_old_address_that_asked_something_asks_it_still(ui, seeded_service):
    ui.open("#discover?term=winter%20light")

    expect(ui.page.locator("#ask-words")).to_have_value("winter light")
    ui.page.wait_for_function("() => location.hash === '#ask?term=winter%20light'")


# -- how the appliance is -------------------------------------------------------------------------


def test_the_front_says_nothing_while_all_is_well(ui, seeded_service, a_health_reading):
    ui.serve("**/api/health", a_health_reading())
    ui.open("#walls")
    ui.page.wait_for_selector("#status[data-state='well']", state="attached")

    expect(ui.page.locator("#status")).to_be_hidden()
    expect(ui.page.locator("#manage")).to_be_visible()


@pytest.mark.parametrize(
    ("walls", "state", "word", "sentence"),
    [
        ({"name": "The study", "absent": True}, "unwell", "Unwell", "The study has not reported"),
        ({"name": "The hall", "absent": True, "shown": False}, "setup", "Setting up", "The hall has no Player yet"),
    ],
)
@pytest.mark.parametrize("size", [{"width": 1280, "height": 800}, PHONE], ids=["wide", "phone"])
def test_the_front_says_in_a_word_when_something_wants_doing(
    ui, seeded_service, a_health_reading, a_wall_reading, walls, state, word, sentence, size
):
    """A glyph and a word for the eye, whole and not cut; the sentence for a screen
    reader and as the title. Colour carries none of it."""
    ui.page.set_viewport_size(size)
    ui.serve("**/api/health", a_health_reading(walls=[a_wall_reading(**walls)]))
    ui.open("#walls")
    indicator = ui.page.locator(f"#status[data-state='{state}']")
    expect(indicator).to_be_visible()

    expect(indicator.locator(".status-short")).to_be_visible()
    expect(indicator.locator(".status-short")).to_have_text(word, use_inner_text=True)
    expect(indicator.locator(".glyph")).to_be_visible()
    expect(indicator).to_have_attribute("title", re.compile(re.escape(sentence)))
    # The sentence is in the page, not only in the title, and takes no room.
    expect(indicator).to_contain_text(sentence)
    assert indicator.evaluate("(node) => node.scrollWidth <= node.clientWidth + 1"), "the word is cut"

    indicator.click()
    on(ui, "Status")


def test_the_front_does_not_speak_of_what_waits_behind_manage(ui, seeded_service, a_health_reading, a_backup_reading):
    """No backup keeps no picture from anybody, so it is not said beside one; behind Manage it is, and is counted."""
    ui.serve("**/api/health", a_health_reading(backup=a_backup_reading(absent=True)))
    ui.open("#walls")
    indicator = ui.page.locator("#status")
    expect(indicator).to_have_attribute("data-state", "well")
    expect(indicator).to_be_hidden()

    ui.page.click("#manage")

    expect(indicator).to_be_visible()
    expect(indicator).to_contain_text("The Library has never been backed up", use_inner_text=True)
    expect(ui.page.locator("nav.sidebar a[data-view='health'] .status-count")).to_have_text("1", use_inner_text=True)

    ui.page.click("#front a[data-view='walls']")
    expect(indicator).to_have_attribute("data-state", "well")
    expect(indicator).to_be_hidden()


def test_a_wall_s_trouble_is_said_at_the_front_without_the_rest(
    ui, seeded_service, a_health_reading, a_wall_reading, a_backup_reading
):
    """The word is there for the wall, and the sentence behind it names the wall alone."""
    reading = a_health_reading(walls=[a_wall_reading(name="The study", absent=True)], backup=a_backup_reading(absent=True))
    assert len(reading["troubles"]) == 2
    ui.serve("**/api/health", reading)
    ui.open("#walls")

    indicator = ui.page.locator("#status[data-state='unwell']")
    expect(indicator.locator(".status-short")).to_be_visible()
    expect(indicator).to_have_attribute("title", re.compile("The study has not reported"))
    expect(indicator).not_to_contain_text("backed up")


def test_the_word_changes_with_the_frame_and_not_with_the_next_answer(ui, seeded_service, a_health_reading, a_backup_reading):
    """Behind Manage at once, from what was last read: "Well" there while the server is asked again would be untrue."""
    reading, held = a_health_reading(backup=a_backup_reading(absent=True)), []
    ui.serve("**/api/health", reading)
    ui.open("#walls")
    expect(ui.page.locator("#status")).to_have_attribute("data-state", "well")

    def hold(route):
        held.append(route)

    ui.page.route("**/api/health", hold)

    ui.page.click("#manage")

    expect(ui.page.locator("#status .status-words")).to_have_text("The Library has never been backed up", use_inner_text=True)
    assert held, "the server was not asked again"


def test_behind_manage_the_whole_sentence_is_shown(ui, seeded_service, a_health_reading, a_wall_reading):
    ui.serve("**/api/health", a_health_reading(walls=[a_wall_reading(name="The study", absent=True)]))
    ui.open("#logs")

    words = ui.page.locator("#status[data-state='unwell'] .status-words")
    expect(words).to_have_text("The study has not reported", use_inner_text=True)
    assert words.evaluate("(node) => node.getBoundingClientRect().width") > 100
    expect(ui.page.locator("#status .status-short")).to_be_hidden()


# -- the search -------------------------------------------------------------------------------------


def test_the_search_is_compact_until_used_and_moves_nothing_when_it_opens(ui, seeded_service):
    ui.page.set_viewport_size({"width": 1280, "height": 800})
    ui.open("#walls")
    on(ui, "Walls")
    field = ui.page.locator("#search")
    where = (
        "() => [...document.querySelectorAll('.brand, #front a, #manage')].map((n) => Math.round(n.getBoundingClientRect().left))"
    )
    before = ui.page.evaluate(where)
    at_rest = field.evaluate("(node) => node.getBoundingClientRect().width")
    assert at_rest < 130, f"{at_rest}px of field with nobody using it"
    # Compact, and still a word: the placeholder is not cut.
    assert field.evaluate("(node) => node.scrollWidth <= node.clientWidth")

    field.click()

    assert field.evaluate("(node) => node.getBoundingClientRect().width") > 2 * at_rest
    assert ui.page.evaluate(where) == before


def test_a_press_on_the_magnifier_opens_the_field(ui, seeded_service):
    """Pressed as a mouse presses it, where the picture of it is: the field grows to
    the left, so a button that took the press would leave before it was let go."""
    ui.page.set_viewport_size({"width": 1280, "height": 800})
    ui.open("#walls")
    on(ui, "Walls")
    box = boxes(ui, ".search-submit svg")[0]
    ui.page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    ui.page.wait_for_function("() => document.activeElement.id === 'search'")


def test_the_search_sent_with_nothing_typed_asks_for_words(ui, seeded_service):
    """Never a results page for no words, which is what submitting an empty form asks for."""
    ui.open("#walls")
    on(ui, "Walls")
    ui.page.focus(".search-submit")
    ui.page.keyboard.press("Enter")

    ui.page.wait_for_function("() => document.activeElement.id === 'search'")
    assert ui.page.evaluate("() => location.hash") == "#walls"


# -- a phone --------------------------------------------------------------------------------------------


@pytest.fixture
def phone(ui):
    ui.page.set_viewport_size(PHONE)
    return ui


@pytest.mark.parametrize("address", ["#walls", "#logs"], ids=["front", "manage"])
def test_on_a_phone_the_four_places_are_a_bar_at_the_foot(phone, seeded_service, address):
    phone.open(address)
    phone.page.wait_for_selector("#view h1")

    bar = boxes(phone, "#front a")
    assert len(bar) == len(PLACES)
    for name, box in zip(PLACES, bar, strict=True):
        assert box["height"] >= 44, f"{name} is {box['height']}px tall"
        assert box["width"] >= 44, f"{name} is {box['width']}px wide"
        assert box["y"] > PHONE["height"] / 2, f"{name} is not at the foot"
    # Fixed there, and not merely last on a short page.
    phone.page.evaluate("() => window.scrollTo(0, 99999)")
    assert [box["y"] for box in boxes(phone, "#front a")] == [box["y"] for box in bar]
    # The name, the search and Manage (or what stands in its place) stay at the top.
    top = "#manage" if address == "#walls" else "button.menu-button"
    for control in (".brand a", "#search", top):
        assert boxes(phone, control)[0]["y"] < 80, control


@pytest.mark.parametrize("address", ["#to_review", "#logs", "#collection"])
def test_the_bar_covers_nothing_at_the_end_of_a_page(phone, seeded_service, address):
    phone.open(address)
    phone.page.wait_for_selector("#view h1")
    phone.page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")

    foot, bar = phone.page.evaluate("""() => {
        const drawn = [...document.querySelectorAll('#view *')].filter((n) => n.checkVisibility() && n.getClientRects().length);
        const foot = Math.max(...drawn.map((n) => n.getBoundingClientRect().bottom));
        return [foot, document.querySelector('.front').getBoundingClientRect().top];
      }""")
    assert foot <= bar, f"the page's last {foot - bar:.0f}px are under the bar"


def test_the_search_opens_over_the_phone_s_masthead_and_gives_it_back(phone, seeded_service):
    """At rest a magnifier a finger can press, and the press is on the field itself,
    which is what brings up a phone's keyboard."""
    phone.open("#walls")
    on(phone, "Walls")
    rest = boxes(phone, "#search")[0]
    assert (rest["width"], rest["height"]) >= (44, 44)
    hit = phone.page.evaluate(
        "([x, y]) => document.elementFromPoint(x, y).id", [rest["x"] + rest["width"] / 2, rest["y"] + rest["height"] / 2]
    )
    assert hit == "search"

    phone.page.mouse.click(rest["x"] + rest["width"] / 2, rest["y"] + rest["height"] / 2)
    assert boxes(phone, "#search")[0]["width"] > PHONE["width"] * 0.8

    phone.page.fill("#search", "Hopper")
    phone.page.press("#search", "Escape")
    phone.page.evaluate("() => document.activeElement.blur()")
    assert boxes(phone, "#search")[0]["width"] == rest["width"]
    expect(phone.page.locator("#manage")).to_be_visible()


@pytest.mark.parametrize(("view", "place", "heading"), FRONT_PAGES)
def test_no_front_page_scrolls_sideways_on_a_phone(phone, seeded_service, view, place, heading):
    phone.open(f"#{view}")
    on(phone, heading)

    wide = phone.page.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    assert wide[0] <= wide[1], f"{view} is {wide[0]}px of page in a {wide[1]}px window"


def test_the_section_s_pages_stay_in_reach_on_a_phone(phone, seeded_service):
    phone.open("#collection")
    on(phone, "Works")
    phone.page.click(".section-line a[data-view='theme']")
    on(phone, "Themes")
