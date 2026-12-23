"""The Work page: the picture, the title, where the work hangs, and Hang….

S1 is the scenario this page exists for: from a work's page, hang it on a wall.
Its evidence is read back from the API — the wall's own record of what hangs on
it — as well as from the page's strip, because a strip that repainted from its
own idea of what it asked for would agree with itself whatever the server did.
Two walls appear wherever a wall is named, since with one wall "the wall it is
on" and "some wall" look the same.
"""

import re

import httpx
import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

from arrt.persistence.records import MatMethod, RenditionKind


@pytest.fixture
def hangable(work_with_an_image, service, settings, decodable_jpeg):
    """A work with its image on disk, a mat and a presentation master: one a wall can show."""

    def _hangable(title="Nighthawks"):
        work = work_with_an_image(title)
        service.record_mat_color(artwork_id=work.id, hex_rgb="#27285b", method=MatMethod.VISION_MODEL)
        decodable_jpeg(settings.art_root / f"presentation/{work.id}.jpg", width=400, height=300)
        service.record_rendition(
            artwork_id=work.id,
            kind=RenditionKind.PRESENTATION_MASTER,
            target_width=7680,
            target_height=7680,
            path=f"presentation/{work.id}.jpg",
        )
        return work

    return _hangable


@pytest.fixture
def api(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


def first_wall(services):
    return services.display.survey_walls()[0].wall


def open_work(ui, work, *, debug=False):
    ui.open(f"{'?debug' if debug else ''}#work/{work.id}")
    ui.page.wait_for_selector(".state-strip dl")


# The page's acts are in its toolbar, under the title (ruling 8 of 2026-10-27):
# Hang… and Add to theme… on its face, the rarer acts behind ⋯.
HANG = ".page-toolbar button:text-is('Hang…')"
ADD = ".page-toolbar button:text-is('Add to theme…')"
MORE = ".page-toolbar .action-menu-trigger"


def more(ui, item):
    """Choose `item` from ⋯, as a pointer does."""
    ui.page.click(MORE)
    ui.page.click(f".toolbar-menu [role='menuitem']:text-is('{item}')")


def strip_value(ui, term):
    """The strip's value for `term`, for `expect(...).to_have_text(..., use_inner_text=True)`."""
    return ui.page.locator(f".state-strip dt:text-is('{term}') + dd")


def hanging_on(api, wall_id):
    """What the server says hangs on a wall: its theme, and that theme's works."""
    wall = next(wall for wall in api.get("/api/walls").json()["walls"] if wall["wall_id"] == wall_id)
    if wall["theme"] is None:
        return None, []
    detail = api.get(f"/api/themes/{wall['theme']['theme_id']}").json()
    return wall["theme"], [work["artwork_id"] for work in detail["works"]]


# -- anatomy -------------------------------------------------------------------


def test_the_title_is_the_one_h1_and_the_picture_is_the_largest_thing(ui, hangable):
    work = hangable("Automat")

    open_work(ui, work)
    ui.page.wait_for_function("() => document.querySelector('img.work-picture')?.complete")

    expect(ui.page.locator("h1")).to_have_text(["Automat"], use_inner_text=True)
    # A landscape work spans its column, however few pixels the copy served
    # has: the thumbnail is smaller than the column on any desktop. What spans
    # it is the work in its mat, as a wall shows it (the owner, 2026-10-07):
    # the picture alone sits inside the mat's margins (`test_the_mat.py`).
    spans = ui.page.evaluate("""() => {
        const matted = document.querySelector('.work-hero .mat-surround');
        const column = document.querySelector('.work-picture-button');
        const style = getComputedStyle(column);
        const inner = column.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        return matted.getBoundingClientRect().width / inner;
    }""")
    assert spans > 0.95
    largest = ui.page.evaluate("""() => {
        const area = (node) => { const box = node.getBoundingClientRect(); return box.width * box.height; };
        const picture = area(document.querySelector('img.work-picture'));
        const others = [...document.querySelectorAll(
            '#view h1, #view dl, #view table, #view p, #view button:not(.work-picture-button), #view img:not(.work-picture)')];
        return others.every((node) => area(node) < picture);
    }""")
    assert largest


def test_hang_is_the_one_filled_act_and_archive_is_behind_more(ui, hangable):
    """Ruling 8: Hang is the page's one filled act, Add to theme beside it, then
    the quiet Edit… a work's setting opens, and Archive and Match on Wikidata
    behind ⋯, named for the work, never the glyph."""
    work = hangable("Automat")

    open_work(ui, work)

    acts = ui.page.locator(".page-toolbar-actions > button, .page-toolbar-actions > .toolbar-menu-wrap > button")
    expect(acts).to_have_text(["Hang…", "Add to theme…", "Edit…", "⋯"], use_inner_text=True)
    expect(ui.page.locator(".page-toolbar button.action:not(.quiet)")).to_have_text(["Hang…"], use_inner_text=True)
    expect(ui.page.locator(MORE)).to_have_attribute("aria-label", "More acts on Automat")
    expect(ui.page.locator("#view button:has-text('Archive')")).to_have_count(0)
    ui.page.click(MORE)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']")).to_have_text(
        ["Archive…", "Match on Wikidata…"], use_inner_text=True
    )


def test_a_work_with_no_picture_offers_hang_disabled_and_says_why(ui, service, hangable):
    """On a work with no picture *Hang…* must not be left out of the
    toolbar with nothing to say why. It stays, disabled, with its reason under it
    and tied to it for a screen reader. The pictured work beside it is the case
    that keeps the reason from being said where Hang… can be pressed."""
    bare = service.add_artwork(title="Untitled, unfetched", date_created="1950")

    open_work(ui, bare)
    hang = ui.page.locator(HANG)
    expect(hang).to_have_count(1)
    expect(hang).to_be_disabled()
    expect(hang).to_have_attribute("aria-describedby", re.compile(r"\S"))
    reason = ui.page.locator(
        f"#{hang.get_attribute('aria-describedby')}"
    )  # one-shot: the id of the reason, read once Hang… carries one
    expect(reason).to_have_text("No picture yet, so there is nothing to show on a wall.")
    expect(reason).to_be_visible()
    # Still the one filled act, and the toolbar's other acts are as on any work.
    expect(ui.page.locator(".page-toolbar button.action:not(.quiet)")).to_have_text(["Hang…"])
    expect(ui.page.locator(ADD)).to_be_enabled()

    pictured = hangable("Automat")
    open_work(ui, pictured)
    expect(ui.page.locator(HANG)).to_be_enabled()
    expect(ui.page.locator(".page-toolbar .act-caption")).to_have_count(0)


def test_the_page_opens_with_its_title_a_line_of_facts_and_its_toolbar(ui, hangable, service):
    """Ruling 1's page head, in order, with the mat a fact that is its own control."""
    work = hangable("Automat")

    open_work(ui, work)
    ui.page.wait_for_selector(".work-facts .mat-trigger:not(:disabled)")

    order = ui.page.evaluate("""() => [...document.querySelectorAll('#view > *')].slice(0, 4).map((node) =>
        node.matches('h1') ? 'title'
        : node.matches('.work-facts') ? 'facts'
        : node.matches('.page-toolbar') ? 'toolbar'
        : node.querySelector('a') ? 'back' : node.className)""")
    assert order == ["back", "title", "facts", "toolbar"]
    expect(ui.page.locator(".work-facts .mat-trigger")).to_have_text(re.compile(r"▾\s*$"), use_inner_text=True)


@pytest.mark.parametrize("width", [390, 1280], ids=["phone", "desktop"])
def test_the_mat_fact_keeps_its_word_and_sits_on_the_line(ui, hangable, width):
    """ "Mat" never wraps away from its value, and the value's middle is the text's,
    within two pixels (three without the rule): found by photograph, both faults
    invisible to the DOM."""
    work = hangable("Automat")
    ui.page.set_viewport_size({"width": width, "height": 900})

    open_work(ui, work)
    ui.page.wait_for_selector(".work-facts .mat-trigger:not(:disabled)")

    word, value = ui.page.evaluate("""() => {
        const box = (node) => { const b = node.getBoundingClientRect(); return [b.top, b.bottom]; };
        return [box(document.querySelector('.fact-with-control > span')), box(document.querySelector('.mat-trigger'))];
    }""")
    assert value[0] <= (word[0] + word[1]) / 2 <= value[1], "Mat wrapped away from its value"
    assert abs((value[0] + value[1]) / 2 - (word[0] + word[1]) / 2) <= 2


def test_the_line_of_facts_says_who_when_what_how_big_and_the_mat(ui, service, settings, decodable_jpeg):
    """The facts under the title, read as a sighted curator reads them: the artist
    with nationality and life as a label gives them, then date, medium, size, and
    the mat's visible value (ruling 8 of 2026-10-27)."""
    hopper = service.add_artist(name="Edward Hopper", nationality="American", lifespan_text="1882–1967")
    work = service.add_artwork(
        title="Automat", artist_id=hopper.id, date_created="1927", medium="Oil on canvas", dimensions="71.4 × 91.4 cm"
    )

    open_work(ui, work)
    ui.page.wait_for_selector(".work-facts")

    expect(ui.page.locator(".work-facts")).to_have_text(
        "Edward Hopper (American, 1882–1967) · 1927 · Oil on canvas · 71.4 × 91.4 cm", use_inner_text=True
    )
    expect(ui.page.locator(".work-facts a")).to_have_attribute("href", re.compile("^" + re.escape(f"#artist/{hopper.id}")))


def test_the_mat_fact_shows_its_value_in_words(ui, hangable):
    work = hangable("Automat")

    open_work(ui, work)
    ui.page.wait_for_selector(".work-facts .mat-trigger:not(:disabled)")

    # Spaces normalised: the value's swatch and words are laid out inside the button.
    expect(ui.page.locator(".work-facts")).to_have_text(
        re.compile(r"·\s+Mat\s+Chosen\s+by\s+the\s+vision\s+model\s+▾\s*$"), use_inner_text=True
    )


# -- absences --------------------------------------------------------------------


def test_there_is_no_rights_fact_and_edit_is_in_the_toolbar_not_the_menu(ui, service):
    """Ruling 8: no rights, "good database info but not useful in the home". And
    Edit…, which waited for a work to have a setting (the owner, 2026-10-29), is
    in the toolbar now that its commentary is one, and not behind ⋯ as well."""
    work = service.add_artwork(title="Automat", rights="Public domain in the United States")

    open_work(ui, work)

    # The page is drawn (the work is titled and its toolbar is there), so what
    # is missing is missing from a drawn page.
    expect(ui.page.locator("#view h1")).to_have_text("Automat", use_inner_text=True)
    expect(ui.page.locator(MORE)).to_be_visible()
    expect(ui.view).not_to_contain_text("Public domain in the United States", use_inner_text=True)
    expect(ui.page.locator("#view dt:text-is('Rights')")).to_have_count(0)
    expect(ui.page.locator("#view .page-toolbar-actions > button:text-is('Edit…')")).to_have_count(1)
    expect(ui.page.locator("#view button:has-text('Edit')")).to_have_count(1)
    ui.page.click(MORE)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']:has-text('Archive')")).to_have_count(1)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']:has-text('Edit')")).to_have_count(0)


def test_a_work_not_kept_off_says_nothing_about_being_kept_off(ui, hangable):
    work = hangable("Automat")

    open_work(ui, work)

    # The page is drawn (the work is titled and its toolbar is there), so what
    # is missing is missing from a drawn page.
    expect(ui.page.locator("#view h1")).to_have_text("Automat", use_inner_text=True)
    expect(ui.page.locator(MORE)).to_be_visible()
    expect(ui.page.locator(".state-strip .kept-off")).to_have_count(0)
    expect(ui.view).not_to_contain_text("Kept off", use_inner_text=True)


# -- the state strip -----------------------------------------------------------


def test_the_strip_names_real_themes_and_a_selection_as_its_wall(ui, services, hangable):
    work = hangable("Automat")
    other = hangable("Chop Suey")
    hall = first_wall(services)
    study = services.display.add_wall(name="Study")
    late = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=late.id, artwork_id=work.id)
    services.display.add_to_theme(theme_id=late.id, artwork_id=other.id)
    services.display.activate_theme(late.id, wall_id=hall.id)
    unhung = services.display.add_theme(name="Quiet")
    services.display.add_to_theme(theme_id=unhung.id, artwork_id=work.id)
    without = services.display.add_theme(name="Without it")
    services.display.add_to_theme(theme_id=without.id, artwork_id=other.id)
    services.display.hang_selection([work.id], wall_id=study.id)

    open_work(ui, work)

    expect(strip_value(ui, "Walls")).to_have_text(f"{hall.name}, Study", use_inner_text=True)
    expect(strip_value(ui, "Themes")).to_have_text(f"Late night (on {hall.name}); Quiet", use_inner_text=True)
    expect(ui.page.locator(".state-strip a:text-is('Quiet')")).to_have_attribute(
        "href", re.compile("^" + re.escape(f"#theme/{unhung.id}"))
    )
    expect(ui.page.locator(".state-strip")).not_to_contain_text("Selection", use_inner_text=True)


def test_an_old_selection_hanging_nowhere_is_not_said(ui, services, hangable):
    work = hangable("Automat")
    other = hangable("Chop Suey")
    wall = first_wall(services)
    services.display.hang_selection([work.id], wall_id=wall.id)
    services.display.hang_selection([other.id], wall_id=wall.id)

    open_work(ui, work)

    expect(strip_value(ui, "Walls")).to_have_text("Not hanging on any wall.", use_inner_text=True)
    expect(strip_value(ui, "Themes")).to_have_text("In no theme.", use_inner_text=True)


# -- S1: hang one work ---------------------------------------------------------


def test_s1_hanging_a_work_from_its_page_puts_it_on_the_wall(ui, api, services, hangable):
    work = hangable("Automat")
    hangable("Chop Suey")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.activate_theme(theme.id, wall_id=wall.id)

    open_work(ui, work)
    ui.page.click(HANG)
    ui.page.wait_for_selector("dialog.confirm[open]")

    expect(ui.page.locator(".confirm-title")).to_have_text(f"Hang Automat on {wall.name}?", use_inner_text=True)
    expect(ui.page.locator(".confirm-consequence")).to_contain_text("in place of Late night", use_inner_text=True)
    ui.page.click(".confirm-actions button:text-is('Hang')")
    ui.page.wait_for_selector(f".state-strip .strip-said:text-is('Hung on {wall.name}.')")

    hung, works = hanging_on(api, wall.id)
    assert hung["hidden"] is True
    assert works == [work.id]
    expect(strip_value(ui, "Walls")).to_have_text(wall.name, use_inner_text=True)
    # The keyboard is back on the control that stands where the pressed one did.
    assert ui.page.evaluate("() => document.activeElement.textContent") == "Hang…"


def test_declining_the_question_hangs_nothing(ui, api, services, hangable):
    work = hangable("Automat")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.activate_theme(theme.id, wall_id=wall.id)

    open_work(ui, work)
    ui.page.click(HANG)
    ui.page.wait_for_selector("dialog.confirm[open]")
    ui.page.click(".confirm-actions button:text-is('Cancel')")
    ui.page.wait_for_selector("dialog.confirm", state="detached")

    hung, _ = hanging_on(api, wall.id)
    assert hung["theme_id"] == theme.id


def test_with_two_walls_hang_asks_which_and_hangs_only_there(ui, api, services, hangable):
    work = hangable("Automat")
    hall = first_wall(services)
    study = services.display.add_wall(name="Study")

    open_work(ui, work)
    ui.page.click(HANG)
    # A dialog of walls, in place of the row of buttons beside the strip (ruling 8).
    ui.page.wait_for_selector("dialog.panel-dialog[open] .wall-choices")
    expect(ui.page.locator(".wall-choices button")).to_have_count(2)
    # The two walls are the claim, not the order they are offered in, and a set has no retrying form.
    assert sorted(ui.page.locator(".wall-choices button").all_inner_texts()) == sorted(
        [hall.name, "Study"]
    )  # one-shot: set equality, once both walls are drawn
    ui.page.click(".wall-choices button:text-is('Study')")
    ui.page.wait_for_selector("dialog.confirm[open]")

    expect(ui.page.locator("dialog.panel-dialog[open]")).to_have_count(0)
    expect(ui.page.locator(".confirm-title")).to_have_text("Hang Automat on Study?", use_inner_text=True)
    ui.page.click(".confirm-actions button:text-is('Hang')")
    ui.page.wait_for_selector(".state-strip .strip-said:text-is('Hung on Study.')")

    assert hanging_on(api, study.id)[1] == [work.id]
    assert hanging_on(api, hall.id) == (None, [])
    expect(strip_value(ui, "Walls")).to_have_text("Study", use_inner_text=True)


def test_a_work_hung_that_cannot_be_shown_yet_says_why(ui, services, work_with_an_image):
    """No presentation master yet: the hang lands, and the build says the work is not on the wall."""
    work = work_with_an_image("Automat")
    wall = first_wall(services)

    open_work(ui, work)
    ui.page.click(HANG)
    ui.page.click(".confirm-actions button:text-is('Hang')")
    ui.page.wait_for_selector(".state-strip .strip-said:has-text('cannot be shown yet')")

    expect(ui.page.locator(".state-strip .strip-said")).to_have_text(
        re.compile("^" + re.escape(f"Hung on {wall.name}, but it cannot be shown yet: ")), use_inner_text=True
    )


def test_cancel_and_escape_in_the_walls_dialog_hang_nothing(ui, api, services, hangable):
    work = hangable("Automat")
    hall = first_wall(services)
    study = services.display.add_wall(name="Study")

    open_work(ui, work)
    for close in ("Cancel", "Escape"):
        ui.page.click(HANG)
        ui.page.wait_for_selector("dialog.panel-dialog[open] .wall-choices")
        if close == "Escape":
            ui.page.keyboard.press("Escape")
        else:
            ui.page.click("dialog.panel-dialog[open] button:text-is('Cancel')")
        ui.page.wait_for_selector("dialog[open]", state="detached")
        assert ui.focused() == "Hang…"

    expect(ui.page.locator("dialog.confirm")).to_have_count(0)
    assert hanging_on(api, study.id) == (None, [])
    assert hanging_on(api, hall.id) == (None, [])


# -- Add to theme… ---------------------------------------------------------------


def theme_ids_holding(api, work_id):
    placements = api.get(f"/api/works/{work_id}/placements").json()
    return {placement["theme"]["name"] for placement in placements["themes"]}


def test_add_to_theme_offers_the_themes_without_it_and_adds_it(ui, api, services, hangable):
    """Ruling 8: Add to theme…, the selection's dialog for this one work, read back
    from the server, into the second theme offered rather than the default first."""
    work = hangable("Automat")
    holding = services.display.add_theme(name="Already")
    services.display.add_to_theme(theme_id=holding.id, artwork_id=work.id)
    services.display.add_theme(name="Late night")
    services.display.add_theme(name="Quiet")

    open_work(ui, work)
    ui.page.click(ADD)
    ui.page.wait_for_selector("dialog.panel-dialog[open] #add-to-theme")

    # The options are drawn once the last of them is.
    expect(ui.page.locator("#add-to-theme option", has_text="New theme…")).to_have_count(1)
    # Membership of a set has no retrying form (docs/testing.md, hazard 10).
    offered = ui.page.locator(
        "#add-to-theme option"
    ).all_inner_texts()  # one-shot: the offered set, read once its last option is drawn
    assert "Already" not in offered
    assert {"Late night", "Quiet", "New theme…"} <= set(offered)
    ui.page.select_option("#add-to-theme", label="Quiet")
    expect(ui.page.locator("dialog[open] .add-confirm")).to_have_text("Add to Quiet", use_inner_text=True)
    ui.page.click("dialog[open] .add-confirm")
    ui.page.wait_for_selector(".state-strip .strip-said:text-is('Added Automat to Quiet.')")

    assert theme_ids_holding(api, work.id) == {"Already", "Quiet"}
    expect(ui.page.locator("dialog[open]")).to_have_count(0)
    expect(strip_value(ui, "Themes")).to_contain_text("Quiet", use_inner_text=True)
    assert ui.focused() == "Add to theme…"


def test_add_to_a_new_theme_makes_it_and_adds_the_work(ui, api, services, hangable):
    work = hangable("Automat")
    services.display.add_theme(name="Late night")

    open_work(ui, work)
    ui.page.click(ADD)
    ui.page.wait_for_selector("dialog.panel-dialog[open] #add-to-theme")
    ui.page.select_option("#add-to-theme", label="New theme…")
    expect(ui.page.locator("dialog[open] .add-confirm"), "a new theme needs its name").to_be_disabled()
    ui.page.fill("#add-to-theme-name", "Rainy days")
    ui.page.click("dialog[open] .add-confirm:text-is('Add to Rainy days')")
    ui.page.wait_for_selector(".state-strip .strip-said:text-is('Added Automat to Rainy days.')")

    assert theme_ids_holding(api, work.id) == {"Rainy days"}
    assert [theme["theme"]["name"] for theme in api.get("/api/themes").json()["themes"]].count("Rainy days") == 1


def test_a_new_theme_named_as_one_already_holding_it_joins_that_theme(ui, api, services, hangable):
    """The themes holding the work are not offered, but they are still themes: typed
    as a new one, in other capitals, the name joins the theme rather than making a
    second or being refused by the store."""
    work = hangable("Automat")
    holding = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=holding.id, artwork_id=work.id)

    open_work(ui, work)
    ui.page.click(ADD)
    ui.page.wait_for_selector("dialog.panel-dialog[open] #add-to-theme")
    ui.page.fill("#add-to-theme-name", "late NIGHT")
    ui.page.click("dialog[open] .add-confirm")
    ui.page.wait_for_selector(".state-strip .strip-said:text-is('Added Automat to Late night.')")

    assert [theme["theme"]["name"] for theme in api.get("/api/themes").json()["themes"]] == ["Late night"]
    assert theme_ids_holding(api, work.id) == {"Late night"}


def test_cancel_and_escape_in_add_to_theme_add_nothing(ui, api, services, hangable):
    work = hangable("Automat")
    services.display.add_theme(name="Late night")
    before = len(api.get("/api/themes").json()["themes"])

    open_work(ui, work)
    for close in ("Cancel", "Escape"):
        ui.page.click(ADD)
        ui.page.wait_for_selector("dialog.panel-dialog[open] #add-to-theme")
        ui.page.select_option("#add-to-theme", label="New theme…")
        ui.page.fill("#add-to-theme-name", "Not made")
        if close == "Escape":
            ui.page.keyboard.press("Escape")
        else:
            ui.page.click("dialog[open] button:text-is('Cancel')")
        ui.page.wait_for_selector("dialog[open]", state="detached")
        assert ui.focused() == "Add to theme…"

    assert theme_ids_holding(api, work.id) == set()
    assert len(api.get("/api/themes").json()["themes"]) == before


# -- ⋯ ---------------------------------------------------------------------------


def test_more_opens_and_closes_from_the_keyboard(ui, hangable):
    """The menu's keyboard (`core/toolbar.js`): Enter opens on the first act,
    arrows move and wrap, Escape closes and hands the keyboard back to ⋯."""
    work = hangable("Automat")

    open_work(ui, work)
    ui.page.focus(MORE)
    ui.page.keyboard.press("Enter")
    ui.page.wait_for_selector(".toolbar-menu[role='menu']:visible")
    expect(ui.page.locator(MORE)).to_have_attribute("aria-expanded", "true")
    assert ui.focused() == "Archive…"
    ui.page.keyboard.press("ArrowDown")
    assert ui.focused() == "Match on Wikidata…"
    ui.page.keyboard.press("ArrowDown")
    assert ui.focused() == "Archive…"
    ui.page.keyboard.press("ArrowUp")
    assert ui.focused() == "Match on Wikidata…"
    ui.page.keyboard.press("Escape")

    expect(ui.page.locator(".toolbar-menu[role='menu']")).to_be_hidden()
    expect(ui.page.locator(MORE)).to_have_attribute("aria-expanded", "false")
    assert ui.page.evaluate("() => document.activeElement.getAttribute('aria-label')") == "More acts on Automat"


def test_enter_on_an_item_runs_its_act(ui, hangable):
    work = hangable("Automat")

    open_work(ui, work)
    ui.page.focus(MORE)
    ui.page.keyboard.press("Enter")
    ui.page.keyboard.press("ArrowDown")
    ui.page.keyboard.press("Enter")

    ui.page.wait_for_selector("dialog.panel-dialog[open] .identity")
    expect(ui.page.locator("dialog[open] .confirm-title")).to_have_text("Match Automat on Wikidata", use_inner_text=True)
    expect(ui.page.locator(".toolbar-menu[role='menu']")).to_be_hidden()
    # The menu closed onto ⋯ before the act opened its dialog, so closing the
    # dialog hands the keyboard back to ⋯, not to a menu item that is hidden.
    ui.page.keyboard.press("Escape")
    ui.page.wait_for_selector("dialog[open]", state="detached")
    assert ui.page.evaluate("() => document.activeElement.getAttribute('aria-label')") == "More acts on Automat"


# -- kept off every wall -------------------------------------------------------


def test_a_work_kept_off_every_wall_says_so_and_offers_the_undo(ui, api, services, hangable):
    work = hangable("Automat")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=wall.id)
    services.display.exclude_work(work.id, wall_id=wall.id)

    open_work(ui, work)

    # An exception, quiet: one muted line, its undo a quiet act (ruling 1), and
    # Hang… gone from the toolbar while every wall is told to keep it down.
    expect(ui.page.locator(".state-strip .kept-off")).to_have_text(re.compile("^Kept off every wall since "), use_inner_text=True)
    expect(ui.page.locator(".state-strip dt:text-is('Walls')")).to_have_count(0)
    expect(ui.page.locator(HANG)).to_be_hidden()
    undo = ui.page.locator(".state-strip .kept-off button:text-is('Allow on walls again')")
    expect(undo).to_have_attribute("class", "action quiet")
    undo.click()
    ui.page.wait_for_selector(f"{HANG}:visible")

    assert api.get("/api/exclusions").json()["exclusions"] == []
    expect(strip_value(ui, "Walls")).to_have_text(wall.name, use_inner_text=True)
    expect(ui.page.locator(".state-strip .strip-said")).to_have_text(
        "It goes back into the rotation of every wall hanging a theme that holds it.", use_inner_text=True
    )
    assert ui.page.evaluate("() => document.activeElement.textContent") == "Hang…"


def test_an_archived_work_offers_no_hang(ui, service, hangable):
    work = hangable("Automat")
    service.archive_artwork(work.id)

    open_work(ui, work)

    # Ruling 8: an archived work cannot hang, so Restore takes the filled place.
    # The toolbar is drawn and holds Restore, so what is missing is missing from a drawn page.
    expect(ui.page.locator(".page-toolbar button.action:not(.quiet)")).to_have_text(["Restore"], use_inner_text=True)
    expect(ui.page.locator(".state-strip button")).to_have_count(0)
    expect(ui.page.locator(".state-strip dt:text-is('Walls')")).to_have_count(0)
    expect(ui.page.locator("#view button:has-text('Hang')")).to_have_count(0)
    ui.page.click(MORE)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']")).to_have_text(["Match on Wikidata…"], use_inner_text=True)


def test_restoring_a_work_kept_off_every_wall_puts_the_keyboard_on_add(ui, service, services, hangable):
    """An archive leaves the exclusion as it was, so after Restore Hang… is there
    but hidden: the keyboard goes to the first act the toolbar shows."""
    work = hangable("Automat")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=wall.id)
    services.display.exclude_work(work.id, wall_id=wall.id)

    open_work(ui, work)
    more(ui, "Archive…")
    ui.page.click(".confirm-actions button:text-is('Archive')")
    ui.page.wait_for_selector(".page-toolbar button:text-is('Restore')")
    ui.page.click(".page-toolbar button:text-is('Restore')")
    ui.page.click(".confirm-actions button:text-is('Restore')")
    ui.page.wait_for_selector(".page-toolbar button:text-is('Restore')", state="detached")

    assert service.get_artwork(work.id).artwork.status == "accepted"
    # The restored page is drawn (Add to theme… is on it), so a hidden Hang… is hidden on a drawn page.
    expect(ui.page.locator(ADD)).to_be_visible()
    expect(ui.page.locator(HANG)).to_be_hidden()
    assert ui.focused() == "Add to theme…"


def test_restoring_puts_the_keyboard_on_hang(ui, service, hangable):
    work = hangable("Automat")
    service.archive_artwork(work.id)

    open_work(ui, work)
    ui.page.click(".page-toolbar button:text-is('Restore')")
    ui.page.click(".confirm-actions button:text-is('Restore')")
    ui.page.wait_for_selector(HANG)

    assert service.get_artwork(work.id).artwork.status == "accepted"
    assert ui.focused() == "Hang…"


# -- the description's emphasis ------------------------------------------------


def test_a_museum_description_shows_its_emphasis_and_no_tags(ui, service):
    work = service.add_artwork(
        title="Untitled",
        description="<em>Untitled</em> follows the <strong>format</strong> &amp; more.<p>Second paragraph.",
    )

    open_work(ui, work)
    description = ui.page.locator(".facts dd .described")

    expect(description.locator("i")).to_have_text("Untitled", use_inner_text=True)
    expect(description.locator("b")).to_have_text("format", use_inner_text=True)
    expect(description).to_contain_text("format & more.", use_inner_text=True)
    expect(description).not_to_contain_text("<", use_inner_text=True)
    expect(description).not_to_contain_text("&amp;", use_inner_text=True)
    # The paragraph break is the claim, so it is asked of the raw text: a string would be normalised.
    expect(description).to_contain_text(re.compile(r"\n"), use_inner_text=True)
    expect(description).to_have_text(re.compile(r"Second paragraph\.$"), use_inner_text=True)


@pytest.mark.parametrize(
    ("markup", "tags", "text"),
    [
        # Only the four tags become elements; everything else is its own characters.
        ('<img src=x onerror="alert(1)"><i>a</i>', ["I"], '<img src=x onerror="alert(1)">a'),
        ("&lt;i&gt;not emphasis&lt;/i&gt;", [], "<i>not emphasis</i>"),
        ("<i class=x>a</i>", [], "<i class=x>a</i>"),
        ("&nbsp;&#60;", [], "&nbsp;&#60;"),
        ("</b>stray<b>open", ["B"], "</b>strayopen"),
        ("<i><b>both</b></i>", ["I", "B"], "both"),
    ],
)
def test_the_tokeniser_builds_only_i_and_b(ui, service, markup, tags, text):
    ui.open("#")
    built = ui.page.evaluate(
        """async (markup) => {
            const { emphasised } = await import('/static/core/render.js');
            const node = emphasised(markup);
            return { tags: [...node.querySelectorAll('*')].map((child) => child.tagName), text: node.textContent };
        }""",
        markup,
    )

    assert built == {"tags": tags, "text": text}


# -- the wall label's layout -----------------------------------------------------

RECORD = ["Picture", "Where it can be obtained", "What has been rendered", "Mat colour"]


def _layout(ui):
    return ui.page.evaluate("""() => {
          const hero = document.querySelector('.work-head > .work-hero').getBoundingClientRect();
          const label = document.querySelector('.work-head > .work-label').getBoundingClientRect();
          const record = [...document.querySelectorAll('.work-record > .panel')];
          return {
            side_by_side: label.left >= hero.right && Math.abs(label.top - hero.top) < 2,
            stacked: label.top >= hero.bottom,
            headings: record.map((panel) => panel.querySelector('h2')?.textContent),
            boxed: record.some((panel) => getComputedStyle(panel).borderLeftStyle !== 'none'),
            ruled: record.every((panel) => getComputedStyle(panel).borderTopStyle === 'solid'),
          };
        }""")


@pytest.mark.parametrize("held", [True, False], ids=["held", "nothing-acquired"])
def test_the_picture_sits_beside_its_label_and_the_record_is_ruled_not_boxed(ui, hangable, service, held):
    """Wide: picture and label side by side, then every part of the record, in
    its order, set off by a rule rather than a box. Narrow: the label stacks
    under the picture. A work with nothing acquired keeps every section."""
    work = hangable("Automat") if held else service.add_artwork(title="Automat")
    ui.page.set_viewport_size({"width": 1280, "height": 900})
    # What this checks shows only in debug (ruling 1 of 2026-10-11).
    open_work(ui, work, debug=True)
    wide = _layout(ui)
    ui.page.set_viewport_size({"width": 800, "height": 900})
    narrow = _layout(ui)

    assert wide["side_by_side"]
    assert narrow["stacked"]
    assert [h for h in wide["headings"] if h in RECORD] == RECORD
    assert not wide["boxed"]
    assert wide["ruled"]


def test_the_description_is_set_in_the_label_serif_at_a_reading_measure(ui, service):
    work = service.add_artwork(title="Untitled", description="A description. " * 80)
    # Just under 60rem the label takes the main column's whole width, which is
    # a little wider than 68ch; on a wide screen the label's own column is
    # narrower than the cap, so a check there would pass without it.
    ui.page.set_viewport_size({"width": 959, "height": 900})
    open_work(ui, work)
    family, width, ch = ui.page.locator(".facts dd .described").evaluate("""(node) => {
          const probe = document.createElement('span');
          probe.textContent = '0';
          node.append(probe);
          const ch = probe.getBoundingClientRect().width;
          probe.remove();
          return [getComputedStyle(node).fontFamily, node.getBoundingClientRect().width, ch];
        }""")
    assert family.strip('"').startswith("Newsreader")
    assert width <= 68 * ch + 1


# -- where it came from, and what has happened to it ------------------------------


def test_a_work_accepted_from_a_get_links_to_it_and_every_work_links_to_its_history(ui, api, resolved_work, hangable):
    """The Work page's two ways back: the Get that brought the work, and its own History.

    `GET /api/works/{id}` says the Get (`get`, from the acceptance in the
    history; null for a work that came another way) and `GET /api/history`
    filters by work (`artwork_id`). The Get is a row only when there is one: a
    work added by hand says nothing of where it came from rather than guess.
    """
    candidate = resolved_work("The Elephants")
    brought = api.post(f"/api/candidates/{candidate.id}/verdict", json={"verdict": "accepted"}).json()["work"]["artwork_id"]
    by_hand = hangable("Automat")

    ui.open(f"#work/{brought}")
    ui.page.wait_for_selector("#view h1")
    came = ui.page.locator(".work-label dt:text-is('Came from') + dd")
    expect(came.get_by_role("link", name="Open the Get The Elephants came from")).to_have_attribute(
        "href", re.compile(rf"^#get/{candidate.discovery_run_id}(\?|$)")
    )
    expect(came).to_contain_text("accepted", use_inner_text=True)
    expect(ui.page.locator(".work-label dt:text-is('History') + dd a")).to_have_attribute(
        "href", re.compile(rf"^#history\?(.*&)?artwork_id={brought}(&|$)")
    )

    open_work(ui, by_hand)
    expect(ui.page.locator(".work-label dt:text-is('History') + dd a")).to_have_attribute(
        "href", re.compile(rf"^#history\?(.*&)?artwork_id={by_hand.id}(&|$)")
    )
    expect(ui.page.locator(".work-label dt:text-is('Came from')"), "a work that came another way named a Get").to_have_count(0)


def test_a_works_history_lists_what_happened_to_that_work_and_to_no_other(ui, api, hangable):
    """The page the link opens: this work's archive and restore, never another work's."""
    automat, nighthawks = hangable("Automat"), hangable("Nighthawks")
    for work in (automat, nighthawks):
        api.post(f"/api/works/{work.id}/archive")
    api.post(f"/api/works/{automat.id}/restore")

    open_work(ui, automat)
    ui.page.click(".work-label dt:text-is('History') + dd a")

    ui.page.wait_for_selector("#view h1:text-is('History of Automat')")
    events = ui.page.locator("#view .history-events li")
    expect(events).to_have_count(2)
    expect(ui.page.locator("#view .history-events")).not_to_contain_text("Nighthawks", use_inner_text=True)
    expect(ui.page.locator("#view")).to_contain_text("Automat on its own page", use_inner_text=True)
