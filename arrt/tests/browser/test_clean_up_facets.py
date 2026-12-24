"""Works' clean-up choices under *Narrow*: *Size*, *Not on any wall* and *Last shown*.

The server's half — the counts, the composition, the seam — is
`tests/integration/test_clean_up_facet_routes.py`. This is what the panel does with
them: offers each option with its count, narrows the works at the server when
one is chosen, keeps the choice in the address, and says it in words over the works,
the more so when it leaves none.
"""

import json
from datetime import timedelta

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

from arrt import clock as ambient
from arrt.persistence.records import AcquisitionMethod, FetchStatus, RightsStatus, Showing, SourceClass


def _with_master(service, title, width, height):
    artwork = service.add_artwork(title=title)
    source = service.add_source(
        artwork_id=artwork.id,
        url=f"https://museum.example/{artwork.id}",
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        rights_status=RightsStatus.PUBLIC_DOMAIN,
        is_primary=True,
    )
    service.record_original(
        artwork_id=artwork.id,
        source_id=source.id,
        path=f"raw/{artwork.id}.jpg",
        width=width,
        height=height,
        byte_size=1000,
        content_hash=f"hash-{artwork.id}",
        fetch_status=FetchStatus.OK,
    )
    return artwork


@pytest.fixture
def sized(seeded_service):
    """Beside the three seeded works, which hold no master: one large scan and one tiny one."""
    return {
        "large": _with_master(seeded_service, "A large scan", 12000, 8000),
        "tiny": _with_master(seeded_service, "A tiny scan", 120, 80),
    }


@pytest.fixture
def hung(services, sized):
    """The large scan in a theme hanging on a wall."""
    wall = services.display.add_wall(name="The hall")
    theme = services.display.add_theme(name="On show")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=sized["large"].id)
    services.display.activate_theme(theme.id, wall_id=wall.id)
    return wall


def option(ui, text):
    return ui.page.locator("aside.rails button.facet-option", has_text=text)


def card_titles(ui):
    """The works' titles, for `expect(...).to_have_text([...], use_inner_text=True)`."""
    return ui.page.locator(".hang li .hang-title")


def test_size_offers_each_band_with_its_count(ui, sized):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    group = ui.page.locator("aside.rails .rail", has=ui.page.locator("h2:text-is('Size')"))
    expect(group.locator("button.facet-option")).to_have_text(
        [
            "Meets minimum (1)",
            "Below minimum (1)",
            "No size known (3)",
        ],
        use_inner_text=True,
    )


def test_choosing_a_band_narrows_at_the_server_and_is_in_the_address(ui, sized):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    option(ui, "Below minimum").click()
    ui.page.wait_for_function("() => document.querySelectorAll('.hang li').length === 1")

    expect(card_titles(ui)).to_have_text(["A tiny scan"], use_inner_text=True)
    assert "fit=below_minimum" in ui.page.evaluate("() => window.location.hash")
    expect(option(ui, "Below minimum")).to_have_attribute("aria-pressed", "true")
    assert any("fit=below_minimum" in url for url in ui.requests_matching("/api/works?"))


def test_not_on_any_wall_leaves_out_what_a_wall_plays(ui, hung):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()
    expect(option(ui, "Not on any wall")).to_have_text("Not on any wall (4)", use_inner_text=True)

    option(ui, "Not on any wall").click()
    ui.page.wait_for_function("() => document.querySelectorAll('.hang li').length === 4")

    # A membership claim has no retrying form; the grid is read once it holds
    # the four cards the filter leaves.
    assert (
        "A large scan" not in card_titles(ui).all_inner_texts()
    )  # one-shot: absence from a set, after the grid holds its four cards
    assert "wall=none" in ui.page.evaluate("() => window.location.hash")
    expect(option(ui, "Not on any wall")).to_have_attribute("aria-pressed", "true")


def test_not_on_any_wall_is_not_offered_before_anything_hangs(ui, sized):
    """Every work is on no wall then, so the option would select them all: a control with nothing behind it."""
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    # The rail is drawn (its Size options are there), so a missing option is
    # missing from a drawn rail.
    expect(option(ui, "Meets minimum")).to_be_visible()
    expect(option(ui, "Not on any wall")).to_have_count(0)


def test_a_clean_up_filter_that_empties_the_grid_is_named(ui, hung):
    ui.open("#collection?wall=none&fit=meets_minimum")
    ui.page.wait_for_selector("#view .empty")

    expect(ui.view).to_contain_text("Nothing you have matches.", use_inner_text=True)
    expect(ui.page.locator(".narrowed-word")).to_have_text(["Size: meets minimum", "Not on any wall"], use_inner_text=True)
    # Still undoable from the panel too, since the chosen options stay offered.
    expect(option(ui, "Meets minimum")).to_have_attribute("aria-pressed", "true")


def test_a_clean_up_choice_is_said_with_narrow_shut_and_taken_off_there(ui, hung):
    ui.open("#collection?wall=none")
    expect(ui.page.locator(".hang li")).to_have_count(4)
    expect(ui.page.locator("aside.rails")).to_be_hidden()

    ui.page.click(".narrowed-word:text-is('Not on any wall')")

    expect(ui.page.locator(".hang li")).to_have_count(5)
    assert "wall=" not in ui.page.evaluate("() => window.location.hash")


# -- Last shown ----------------------------------------------------------------


@pytest.fixture
def shown_once(store, seeded_service, sized):
    """Five works last shown at five different distances, so every period counts differently and none counts them all.

    The large scan ten days ago, the tiny one forty, two seeded works 200 and 400
    days ago, and the third seeded work never: *Never shown* 1, *Not in the last
    month* 4, *Not in 3 months* 3, *Not in a year* 2.
    """
    seeded = [
        entry.artwork.id
        for entry in seeded_service.list_artworks().entries
        if entry.artwork.id not in {work.id for work in sized.values()}
    ]
    now = ambient.now()
    for work_id, days in ((sized["large"].id, 10), (sized["tiny"].id, 40), (seeded[0], 200), (seeded[1], 400)):
        seen = now - timedelta(days=days)
        store.save_showing(
            Showing(wall_id="the-hall", work_id=work_id, started_at=seen - timedelta(minutes=3), last_seen_at=seen)
        )
    return sized


def _last_shown(ui):
    return ui.page.locator("aside.rails .rail", has=ui.page.locator("h2:text-is('Last shown')"))


def test_last_shown_offers_each_period_with_its_count(ui, shown_once):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    expect(_last_shown(ui).locator("button.facet-option")).to_have_text(
        [
            "Never shown (1)",
            "Not in the last month (4)",
            "Not in 3 months (3)",
            "Not in a year (2)",
        ],
        use_inner_text=True,
    )


def test_choosing_never_shown_narrows_at_the_server_and_is_in_the_address(ui, shown_once):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    option(ui, "Never shown").click()
    ui.page.wait_for_function("() => document.querySelectorAll('.hang li').length === 1")

    # A membership claim has no retrying form; the grid is read once it holds
    # the one card the filter leaves.
    assert (
        "A large scan" not in card_titles(ui).all_inner_texts()
    )  # one-shot: absence from a set, after the grid holds its one card
    assert "shown=never" in ui.page.evaluate("() => window.location.hash")
    expect(option(ui, "Never shown")).to_have_attribute("aria-pressed", "true")
    expect(option(ui, "Not in a year")).to_have_attribute("aria-pressed", "false")
    assert any("shown=never" in url for url in ui.requests_matching("/api/works?"))


def test_choosing_the_chosen_period_again_clears_it(ui, shown_once):
    ui.open("#collection?shown=never")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    option(ui, "Never shown").click()
    ui.page.wait_for_function("() => document.querySelectorAll('.hang li').length === 5")

    assert "shown=" not in ui.page.evaluate("() => window.location.hash")


def test_last_shown_is_not_offered_before_any_wall_has_shown_anything(ui, sized):
    """Every work is never shown then, so each option would select them all."""
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    # The rail is drawn (its Size options are there), so a missing group is
    # missing from a drawn rail.
    expect(option(ui, "Meets minimum")).to_be_visible()
    expect(_last_shown(ui)).to_have_count(0)


def test_a_last_shown_filter_that_empties_the_grid_is_named(ui, shown_once):
    ui.open("#collection?shown=never&fit=meets_minimum")
    ui.page.wait_for_selector("#view .empty")

    expect(ui.page.locator(".narrowed-word")).to_have_text(["Size: meets minimum", "Never shown"], use_inner_text=True)
    expect(option(ui, "Never shown")).to_have_attribute("aria-pressed", "true")


def test_select_all_under_last_shown_sends_it_and_reaches_only_its_works(ui, services, shown_once):
    """*Select all* sends the filter, not the ids, so a filter body without `shown` would reach the work shown too."""
    theme = services.display.add_theme(name="Never up")
    sent: list[dict] = []
    ui.page.on("request", lambda request: sent.append(json.loads(request.post_data)) if "/works/bulk" in request.url else None)
    ui.open("#collection?shown=never")
    ui.page.wait_for_selector(".hang li")
    ui.page.click("button.select-toggle")

    ui.page.click(".selection button.select-all")
    ui.page.click("button.selection-add")
    ui.page.select_option("#add-to-theme", theme.id)
    ui.page.click("dialog button.add-confirm")
    ui.page.wait_for_selector(".selection-status:has-text('Added 1 work to Never up.')")

    assert sent[0]["filter"]["shown"] == "never"
    assert shown_once["large"].id not in services.display.theme_work_ids(theme.id)


@pytest.mark.parametrize(
    ("label", "value", "count"),
    [
        ("Never shown", "never", 1),
        ("Not in the last month", "month", 4),
        ("Not in 3 months", "quarter", 3),
        ("Not in a year", "year", 2),
    ],
)
def test_each_period_narrows_the_grid_to_its_count(ui, shown_once, label, value, count):
    ui.open("#collection")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    option(ui, label).click()
    ui.page.wait_for_function(f"() => document.querySelectorAll('.hang li').length === {count}")

    assert f"shown={value}" in ui.page.evaluate("() => window.location.hash")
    expect(option(ui, label)).to_have_attribute("aria-pressed", "true")


def test_the_period_counts_move_with_a_search(ui, shown_once):
    """Counted over every other filter: searching for the work shown forty days ago leaves only the month counting it."""
    ui.open("#collection?q=tiny")
    ui.page.wait_for_selector(".hang li")
    ui.open_narrow()

    expect(_last_shown(ui).locator("button.facet-option")).to_have_text(
        [
            "Never shown (0)",
            "Not in the last month (1)",
            "Not in 3 months (0)",
            "Not in a year (0)",
        ],
        use_inner_text=True,
    )
