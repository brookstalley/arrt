"""How Works is arranged: its order, what narrows it, and the list, in a real browser.

`information-architecture.md` § Collection: *Works* gives the toolbar's order, *Sort* then
*Narrow* then *Select* on its right. Which way the works are seen is chosen above it, in
the page's head. The order and the narrowing are addressable state, so each is asserted in
the address as well as on the page.

The seeded catalogue orders three different ways — by title, by artist, and with
the unattributed work last — so a sort that did nothing, or did the wrong thing,
fails rather than passing on a fixture that could not tell.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

BY_TITLE = ["I Saw the Figure 5 in Gold", "Nighthawks", "The Persistence of Memory"]
#: By surname: Dalí before Demuth, though Charles sorts before Salvador.
BY_ARTIST = ["The Persistence of Memory", "I Saw the Figure 5 in Gold", "Nighthawks"]


def choose(ui, menu: str, item: str) -> None:
    ui.page.click(f"button.menu-button-trigger:has-text('{menu}')")
    ui.page.click(f"[role='menuitemradio']:has-text('{item}')")


def table_titles(ui):
    """The table's title cells, for `expect(...).to_have_text([...], use_inner_text=True)`."""
    return ui.page.locator("table.work-table tbody .row-title")


def wait_for_table(ui, expected: list[str]) -> None:
    """Until the table holds exactly these titles, in this order.

    A sort is a navigation that repaints, so the old table is on the page until
    the new one replaces it; waiting for "a table" finds the old one.
    """
    ui.page.wait_for_function(
        "(want) => [...document.querySelectorAll('table.work-table .row-title')]"
        ".map((e) => e.textContent).join('|') === want.join('|')",
        arg=expected,
    )


def test_works_has_sort_narrow_and_select_on_its_toolbar(ui, seeded_service):
    """In the one order every list's toolbar has (`core/toolbar.js`). View was the first
    of them, a menu; the ways of seeing the works are five links in the page's head."""
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")

    controls = ui.page.locator(".page-toolbar-controls")
    expect(controls.locator("button:visible")).to_have_text([re.compile("^Sort: Title"), "Narrow", "Select"], use_inner_text=True)
    # Shut until it is asked for, and it says so to a screen reader.
    expect(controls.locator("button", has_text="Narrow")).to_have_attribute("aria-expanded", "false")
    expect(ui.page.locator("#view nav.views a")).to_have_text(
        ["Hung", "True scale", "By year", "By colour", "List"], use_inner_text=True
    )


def test_the_list_has_every_work_and_opens_one(ui, seeded_service):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")

    ui.page.click("#view nav.views a:text-is('List')")
    ui.page.wait_for_selector("table.work-table")

    expect(ui.page).to_have_url(re.compile("view=list"))
    expect(table_titles(ui)).to_have_count(len(BY_TITLE))
    # The claim is the set of works, not the order the default sort gives them,
    # and a set has no retrying form: read once the table holds all its rows.
    assert sorted(table_titles(ui).all_inner_texts()) == sorted(BY_TITLE)  # one-shot: set equality, after the rows are all drawn
    expect(ui.page.locator(".hang")).to_have_count(0)
    ui.page.click("table.work-table .row-title:has-text('Nighthawks')")
    ui.page.wait_for_selector("#view h1:has-text('Nighthawks')")


def test_an_older_address_for_the_list_still_opens_it(ui, seeded_service):
    """`density=table` is in bookmarks from when the list was one density of a grid."""
    ui.open("#collection?density=table&sort=artist")
    ui.page.wait_for_selector("table.work-table")

    expect(table_titles(ui)).to_have_text(BY_ARTIST, use_inner_text=True)


def test_the_ways_of_seeing_name_the_one_on_and_are_keyboard_driven(ui, seeded_service):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    views = ui.page.locator("#view nav.views a")
    expect(ui.page.locator("#view nav.views a[aria-current='true']")).to_have_text("Hung", use_inner_text=True)

    views.first.focus()
    for _ in range(4):
        ui.page.keyboard.press("Tab")
    ui.page.keyboard.press("Enter")
    ui.page.wait_for_selector("table.work-table")

    expect(ui.page).to_have_url(re.compile("view=list"))
    expect(ui.page.locator("#view nav.views a[aria-current='true']")).to_have_text("List", use_inner_text=True)
    # The page was drawn again under the keyboard, which is where it was.
    assert ui.page.evaluate("() => document.activeElement.textContent") == "List"


def test_sorting_by_artist_orders_the_works_and_is_in_the_address(ui, seeded_service):
    ui.open("#collection?view=list")
    ui.page.wait_for_selector("table.work-table")
    expect(table_titles(ui)).to_have_text(BY_TITLE, use_inner_text=True)

    choose(ui, "Sort", "Artist")
    wait_for_table(ui, BY_ARTIST)

    assert "sort=artist" in ui.page.evaluate("() => window.location.hash")
    expect(table_titles(ui), "unattributed works go last, after the named ones").to_have_text(BY_ARTIST, use_inner_text=True)


def test_sorting_by_title_again_leaves_the_default_out_of_the_address(ui, seeded_service):
    ui.open("#collection?view=list&sort=artist")
    ui.page.wait_for_selector("table.work-table")

    choose(ui, "Sort", "Title")
    wait_for_table(ui, BY_TITLE)

    assert "sort=" not in ui.page.evaluate("() => window.location.hash")


def test_narrow_opens_what_can_be_chosen_and_shuts_it(ui, seeded_service):
    """Shut, so the first thing on the page is works; the address says nothing of it, since
    it is how the page is held and not which works they are."""
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    narrow = ui.page.locator("button.narrow-toggle")
    expect(ui.page.locator("aside.rails")).to_be_hidden()
    across = ui.page.locator(".hang").bounding_box()["width"]  # one-shot: geometry, read once the works hang

    narrow.click()

    expect(ui.page.locator("aside.rails")).to_be_visible()
    expect(narrow).to_have_attribute("aria-expanded", "true")
    # Beside the works and not over them.
    panel = ui.page.locator("aside.rails").bounding_box()  # one-shot: geometry, read once the panel is open
    beside = ui.page.locator(".hang").bounding_box()  # one-shot: geometry, read once the panel is open
    assert panel["x"] + panel["width"] <= beside["x"]
    assert beside["width"] < across

    ui.page.keyboard.press("Escape")

    expect(ui.page.locator("aside.rails")).to_be_hidden()
    expect(narrow).to_have_attribute("aria-expanded", "false")
    expect(narrow).to_be_focused()
    assert ui.page.evaluate("() => window.location.hash") == "#collection"


def test_the_view_the_order_and_the_narrowing_survive_a_reload(ui, seeded_service):
    ui.open("#collection?view=list&sort=artist&q=the")
    ui.page.wait_for_selector("table.work-table")
    ui.page.reload()
    ui.page.wait_for_selector("table.work-table")

    # "the" leaves Nighthawks out, and by artist Dalí is before Demuth.
    expect(table_titles(ui)).to_have_text(BY_ARTIST[:2], use_inner_text=True)
    expect(ui.page.locator("button.menu-button-trigger", has_text="Sort")).to_have_text(
        re.compile("^Sort: Artist"), use_inner_text=True
    )


def test_showing_everything_keeps_how_the_page_is_shown(ui, seeded_service):
    """A reset of the narrowing, not of the view the curator chose."""
    ui.open("#collection?q=nothingmatchesthis&view=list&sort=artist")
    ui.page.wait_for_selector("#view .empty")

    ui.page.click("#view a:has-text('Show everything')")
    ui.page.wait_for_selector("table.work-table")

    hash_now = ui.page.evaluate("() => window.location.hash")
    assert "q=" not in hash_now
    assert "view=list" in hash_now
    assert "sort=artist" in hash_now


def test_a_theme_filtered_here_is_in_the_sort_menus_order(ui, services, seeded_service):
    """A theme is one more filter on Works (the owner's ruling), so Sort applies to it.

    Replaces "a theme is shown in its own order, so sort is not offered": that
    was true while the rail's theme showed the theme's curated order. The
    curated order is now the theme's own page's, and here the theme's slice
    follows the Sort menu like any other filter's.
    """
    theme = services.display.add_theme(name="Late night")
    for entry in seeded_service.list_artworks().entries:
        services.display.add_to_theme(theme_id=theme.id, artwork_id=entry.artwork.id)
    ui.open(f"#collection?theme={theme.id}&view=list")
    wait_for_table(ui, BY_TITLE)

    choose(ui, "Sort", "Artist")
    wait_for_table(ui, BY_ARTIST)

    assert f"theme={theme.id}" in ui.page.evaluate("() => window.location.hash")


def test_the_table_carries_the_tick_in_select_mode_only(ui, services, seeded_service):
    """Was "…only when there is a theme to add to": a selection can now always
    make a new theme or archive (`core/selecting.js`), so the tick is offered
    with no theme at all, and the claim kept is that it is out of sight until
    *Select* is pressed."""
    ui.open("#collection?view=list")
    ui.page.wait_for_selector("button.select-toggle")
    # Drawn, and out of sight until *Select* is pressed — the tick column too.
    # The ticks being there, all three, is what makes their being out of sight
    # a claim about a drawn table rather than an unpainted one.
    expect(ui.page.locator("table.work-table input.tile-select")).to_have_count(3)
    expect(ui.page.locator("table.work-table input.tile-select:visible")).to_have_count(0)
    expect(ui.page.locator("table.work-table th.row-select:visible")).to_have_count(0)

    ui.page.click("button.select-toggle")
    expect(ui.page.locator("table.work-table input.tile-select:visible")).to_have_count(3)


def test_a_rail_with_nothing_to_filter_by_says_so(ui, nothing_to_filter_by):
    """No theme and no facet on any work: the rail says why it is empty rather than drawing nothing."""
    ui.open("#collection")
    ui.open_narrow()

    expect(ui.page.locator("aside.rails")).to_have_text(re.compile(r"^Nothing to narrow by yet\."), use_inner_text=True)


def test_what_narrows_the_works_is_said_with_the_choices_shut(ui, services, seeded_service):
    """A theme narrowing the works with *Narrow* shut would read as the whole
    collection. The paired case below, with nothing narrowing, says nothing."""
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=seeded_service.list_artworks().entries[0].artwork.id)
    ui.open(f"#collection?theme={theme.id}")
    expect(ui.page.locator(".hang li")).to_have_count(1)
    expect(ui.page.locator("aside.rails")).to_be_hidden()

    ui.page.get_by_role("button", name="Stop narrowing to Late night").click()

    expect(ui.page.locator(".hang li")).to_have_count(3)
    assert "theme=" not in ui.page.evaluate("() => window.location.hash")
    # The word that was pressed has gone, and the keyboard is on what it was a part of.
    expect(ui.page.locator("button.narrow-toggle")).to_be_focused()


def test_with_nothing_narrowing_nothing_is_said_of_it(ui, seeded_service):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")

    expect(ui.page.locator(".narrowed-by")).to_have_count(0)
    expect(ui.page.locator("#view a:has-text('Show everything')")).to_have_count(0)


def test_view_sort_and_filter_are_undone_by_browser_back(ui, seeded_service):
    """Promised as addressable state, so the browser's own back undoes each."""
    ui.open("#collection?view=list")
    ui.page.wait_for_selector("table.work-table")

    choose(ui, "Sort", "Artist")
    wait_for_table(ui, BY_ARTIST)
    ui.page.go_back()
    wait_for_table(ui, BY_TITLE)
    assert "sort=" not in ui.page.evaluate("() => window.location.hash")


def test_a_sort_this_client_does_not_offer_falls_back_rather_than_failing(ui, seeded_service):
    """A bookmark from a later or earlier version must not break the home page;
    an unknown density already falls back the same way."""
    ui.open("#collection?view=list&sort=colour")
    ui.page.wait_for_selector("table.work-table")

    expect(table_titles(ui)).to_have_text(BY_TITLE, use_inner_text=True)
    expect(ui.page.locator("#error:not([hidden])")).to_have_count(0)


def test_a_facet_that_narrows_the_works_is_said_with_the_choices_shut(ui, service, seeded_service):
    """Every kind of choice is said, not the theme alone."""
    work = service.list_artworks(q="Nighthawks").entries[0].artwork
    service.record_facet(artwork_id=work.id, kind="movement", value="Realism", derivation="sourced")
    ui.open("#collection?movement=Realism")
    ui.page.wait_for_selector(".hang li")

    expect(ui.page.locator(".hang li"), "the facet must actually narrow, or this tests nothing").to_have_count(1)
    expect(ui.page.locator(".narrowed-word")).to_have_text(["Realism"], use_inner_text=True)
