"""The *arr page toolbar on Artworks, in a real browser.

`information-architecture.md` § The *arr layout: actions on the left, View, Sort
and Filter on the right. View offers Posters, Overview and Table; Sort is the
server's `WorkOrder`; Filter shows and hides the rails, which the owner ruled
stay beside the grid. Each is addressable state, so each is asserted in the
address as well as on the page.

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


def test_artworks_has_view_sort_and_filter_on_its_toolbar(ui, seeded_service):
    ui.open("#collection")
    ui.page.wait_for_selector("ul.grid")

    controls = ui.page.locator(".page-toolbar-controls")
    expect(controls.locator("button", has_text="View:")).to_have_count(1)
    expect(controls.locator("button", has_text="Sort:")).to_have_count(1)
    # Named for what pressing it does, where it was a *Filter* toggle
    # read by its pressed state; with the rails out, it puts them away.
    expect(controls.locator("button", has_text="Hide filters")).to_have_count(1)
    expect(controls.locator("button", has_text="Show filters")).to_have_count(0)


def test_the_table_view_lists_every_work_and_opens_one(ui, seeded_service):
    ui.open("#collection")
    ui.page.wait_for_selector("ul.grid")

    choose(ui, "View", "Table")
    ui.page.wait_for_selector("table.work-table")

    expect(ui.page).to_have_url(re.compile("density=table"))
    expect(table_titles(ui)).to_have_count(len(BY_TITLE))
    # The claim is the set of works, not the order the default sort gives them,
    # and a set has no retrying form: read once the table holds all its rows.
    assert sorted(table_titles(ui).all_inner_texts()) == sorted(BY_TITLE)  # one-shot: set equality, after the rows are all drawn
    expect(ui.page.locator("ul.grid")).to_have_count(0)
    ui.page.click("table.work-table .row-title:has-text('Nighthawks')")
    ui.page.wait_for_selector("#view h1:has-text('Nighthawks')")


def test_the_view_menu_names_its_choice_and_is_keyboard_driven(ui, seeded_service):
    ui.open("#collection?density=catalogue")
    ui.page.wait_for_selector("ul.grid")
    trigger = ui.page.locator("button.menu-button-trigger", has_text="View")
    expect(trigger).to_have_text(re.compile("^View: Overview"), use_inner_text=True)

    trigger.focus()
    ui.page.keyboard.press("ArrowDown")
    menu = ui.page.get_by_role("menu", name="View")
    expect(trigger).to_have_attribute("aria-expanded", "true")
    expect(menu.get_by_role("menuitemradio", name="Overview")).to_have_attribute("aria-checked", "true")

    ui.page.keyboard.press("Escape")
    expect(trigger).to_have_attribute("aria-expanded", "false")
    assert ui.page.evaluate("() => document.activeElement.classList.contains('menu-button-trigger')")

    ui.page.keyboard.press("ArrowDown")
    ui.page.keyboard.press("ArrowDown")
    ui.page.keyboard.press("Enter")
    ui.page.wait_for_selector("table.work-table")
    expect(ui.page).to_have_url(re.compile("density=table"))


def test_sorting_by_artist_orders_the_works_and_is_in_the_address(ui, seeded_service):
    ui.open("#collection?density=table")
    ui.page.wait_for_selector("table.work-table")
    expect(table_titles(ui)).to_have_text(BY_TITLE, use_inner_text=True)

    choose(ui, "Sort", "Artist")
    wait_for_table(ui, BY_ARTIST)

    assert "sort=artist" in ui.page.evaluate("() => window.location.hash")
    expect(table_titles(ui), "unattributed works go last, after the named ones").to_have_text(BY_ARTIST, use_inner_text=True)


def test_sorting_by_title_again_leaves_the_default_out_of_the_address(ui, seeded_service):
    ui.open("#collection?density=table&sort=artist")
    ui.page.wait_for_selector("table.work-table")

    choose(ui, "Sort", "Title")
    wait_for_table(ui, BY_TITLE)

    assert "sort=" not in ui.page.evaluate("() => window.location.hash")


def test_filter_puts_the_rails_away_and_brings_them_back(ui, seeded_service):
    ui.open("#collection")
    ui.page.wait_for_selector("aside.rails")

    ui.page.click(".page-toolbar-controls button:has-text('Hide filters')")
    ui.page.wait_for_function("() => window.location.hash.includes('filters=hidden')")
    # The rails going is the repaint; waiting on the grid would find the old one.
    ui.page.wait_for_selector("aside.rails", state="detached")
    ui.page.wait_for_selector("ul.grid")
    expect(ui.page.locator(".page-toolbar-controls button:has-text('Hide filters')")).to_have_count(0)

    ui.page.click(".page-toolbar-controls button:has-text('Show filters')")
    ui.page.wait_for_selector("aside.rails")
    assert "filters=" not in ui.page.evaluate("() => window.location.hash")


def test_view_sort_and_filter_survive_a_reload(ui, seeded_service):
    ui.open("#collection?density=table&sort=artist&filters=hidden")
    ui.page.wait_for_selector("table.work-table")

    expect(table_titles(ui)).to_have_text(BY_ARTIST, use_inner_text=True)
    expect(ui.page.locator("aside.rails")).to_have_count(0)
    expect(ui.page.locator("button.menu-button-trigger", has_text="Sort")).to_have_text(
        re.compile("^Sort: Artist"), use_inner_text=True
    )


def test_showing_everything_keeps_how_the_page_is_shown(ui, seeded_service):
    """A reset of the narrowing, not of the view the curator chose."""
    ui.open("#collection?q=nothingmatchesthis&density=table&sort=artist&filters=hidden")
    ui.page.wait_for_selector("#view .empty")

    ui.page.click("#view a:has-text('Show everything')")
    ui.page.wait_for_selector("table.work-table")

    hash_now = ui.page.evaluate("() => window.location.hash")
    assert "q=" not in hash_now
    assert "density=table" in hash_now
    assert "sort=artist" in hash_now
    assert "filters=hidden" in hash_now


def test_a_theme_filtered_here_is_in_the_sort_menus_order(ui, services, seeded_service):
    """A theme is one more filter on Artworks (the owner's ruling), so Sort applies to it.

    Replaces "a theme is shown in its own order, so sort is not offered": that
    was true while the rail's theme showed the theme's curated order. The
    curated order is now the theme's own page's, and here the theme's slice
    follows the Sort menu like any other filter's.
    """
    theme = services.display.add_theme(name="Late night")
    for entry in seeded_service.list_artworks().entries:
        services.display.add_to_theme(theme_id=theme.id, artwork_id=entry.artwork.id)
    ui.open(f"#collection?theme={theme.id}&density=table")
    wait_for_table(ui, BY_TITLE)

    choose(ui, "Sort", "Artist")
    wait_for_table(ui, BY_ARTIST)

    assert f"theme={theme.id}" in ui.page.evaluate("() => window.location.hash")


def test_the_table_carries_the_tick_in_select_mode_only(ui, services, seeded_service):
    """Was "…only when there is a theme to add to": a selection can now always
    make a new theme or archive (`core/selecting.js`), so the tick is offered
    with no theme at all, and the claim kept is that it is out of sight until
    *Select* is pressed."""
    ui.open("#collection?density=table")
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
    ui.page.wait_for_selector("aside.rails .rail-note")

    expect(ui.page.locator("aside.rails")).to_have_text(re.compile(r"^Nothing to filter by yet\."), use_inner_text=True)


def test_hidden_rails_say_so_when_they_are_still_narrowing(ui, services, seeded_service):
    """A theme narrowing the grid with its rail put away would read as the whole
    collection. The paired case below, with nothing narrowing, says nothing."""
    theme = services.display.add_theme(name="Late night")
    ui.open(f"#collection?theme={theme.id}&filters=hidden")
    ui.page.wait_for_selector(".filters-hidden-note")

    ui.page.click(".filters-hidden-note button:has-text('Show the filters')")
    ui.page.wait_for_selector("aside.rails")
    assert "filters=" not in ui.page.evaluate("() => window.location.hash")


def test_hidden_rails_with_nothing_narrowing_say_nothing(ui, seeded_service):
    ui.open("#collection?filters=hidden")
    ui.page.wait_for_selector("ul.grid")

    expect(ui.page.locator(".filters-hidden-note")).to_have_count(0)


def test_view_sort_and_filter_are_undone_by_browser_back(ui, seeded_service):
    """Promised as addressable state, so the browser's own back undoes each."""
    ui.open("#collection?density=table")
    ui.page.wait_for_selector("table.work-table")

    choose(ui, "Sort", "Artist")
    wait_for_table(ui, BY_ARTIST)
    ui.page.go_back()
    wait_for_table(ui, BY_TITLE)
    assert "sort=" not in ui.page.evaluate("() => window.location.hash")


def test_a_sort_this_client_does_not_offer_falls_back_rather_than_failing(ui, seeded_service):
    """A bookmark from a later or earlier version must not break the home page;
    an unknown density already falls back the same way."""
    ui.open("#collection?density=table&sort=colour")
    ui.page.wait_for_selector("table.work-table")

    expect(table_titles(ui)).to_have_text(BY_TITLE, use_inner_text=True)
    expect(ui.page.locator("#error:not([hidden])")).to_have_count(0)


def test_hidden_rails_say_so_when_a_facet_is_still_narrowing(ui, service, seeded_service):
    """The case the note exists for: a chosen facet, which unlike a theme the
    heading does not name, so with the rails away nothing else would say it."""
    work = service.list_artworks(q="Nighthawks").entries[0].artwork
    service.record_facet(artwork_id=work.id, kind="movement", value="Realism", derivation="sourced")
    ui.open("#collection?movement=Realism&filters=hidden")
    ui.page.wait_for_selector("ul.grid")

    expect(ui.page.locator("ul.grid li.card"), "the facet must actually narrow, or this tests nothing").to_have_count(1)
    expect(ui.page.locator(".filters-hidden-note")).to_have_count(1)
