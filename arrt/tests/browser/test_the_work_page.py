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

from hang_sheet import hung_words, the_walls, wall_to_press
from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from work_page import serve_a_work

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
    ui.page.wait_for_selector(".state-strip .in-themes")


# The page's acts are on its label, beside the picture: Hang…, Look closely and
# Add to theme… on its face, the rarer acts under More.
ACTS = ".work-room .label-acts"
HANG = f"{ACTS} button:text-is('Hang…')"
ADD = f"{ACTS} button:text-is('Add to theme…')"
MORE = f"{ACTS} .action-menu-trigger"

#: What the last act did, said under the acts.
SAID = ".work-room .strip-said"

#: Under them too, what became of a hang, over the button that undoes it.
HUNG = ".work-room .hung-said"


def more(ui, item):
    """Choose `item` from More, as a pointer does."""
    ui.page.click(MORE)
    ui.page.click(f".toolbar-menu [role='menuitem']:text-is('{item}')")


def on_walls(ui):
    """The sentence saying where the work hangs, under *With you*."""
    return ui.page.locator(".state-strip .on-walls")


def in_themes(ui):
    """The sentence naming the themes that hold it, under *With you*."""
    return ui.page.locator(".state-strip .in-themes")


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
    ui.page.wait_for_function("() => document.querySelector('.work-room > .picture img')?.complete")

    expect(ui.page.locator("h1")).to_have_text(["Automat"], use_inner_text=True)
    largest = ui.page.evaluate("""() => {
        const area = (node) => { const box = node.getBoundingClientRect(); return box.width * box.height; };
        const picture = area(document.querySelector('.work-room > .picture img'));
        const others = [...document.querySelectorAll(
            '#view h1, #view dl, #view table, #view p, #view button, #view svg, #view img')]
            .filter((node) => !node.matches('.work-room > .picture img'));
        return others.length > 5 && others.every((node) => area(node) < picture);
    }""")
    assert largest


@pytest.mark.parametrize("size", [(3000, 1000), (1600, 1200), (1000, 2200)], ids=["3 to 1", "4 to 3", "1 to 2.2"])
def test_the_picture_is_as_large_as_its_room_allows(ui, size):
    """Whatever its shape it fills its column or the height the window has for it, and
    all of it is in the window as the page opens, with every act beside it."""
    work = a_pictured_work("w1", *size)
    serve_a_work(ui, work)
    serve_pictures(ui, [work])
    ui.page.set_viewport_size({"width": 1440, "height": 900})

    ui.open("#work/w1")
    ui.page.wait_for_function("() => document.querySelector('.work-room > .picture img')?.complete")

    across, tall, foot, acts = ui.page.evaluate("""() => {
        const room = document.querySelector('.work-room');
        const picture = room.querySelector(':scope > .picture').getBoundingClientRect();
        const column = parseFloat(getComputedStyle(room).gridTemplateColumns);
        return [picture.width / column, picture.height / (0.74 * innerHeight), picture.bottom,
                room.querySelector('.label-acts').getBoundingClientRect().bottom];
    }""")
    assert max(across, tall) > 0.97, "the picture is smaller than its room allows"
    assert across < 1.01
    assert foot <= 900
    assert acts <= 900


def test_hang_is_the_one_filled_act_and_archive_is_behind_more(ui, hangable):
    """Hang is the page's one filled act, Look closely and Add to theme beside it, and
    everything done rarely is under More, a word and named for the work."""
    work = hangable("Automat")

    open_work(ui, work)

    acts = ui.page.locator(f"{ACTS} > button, {ACTS} > .toolbar-menu-wrap > button")
    expect(acts).to_have_text(["Hang…", "Look closely", "Add to theme…", "More"], use_inner_text=True)
    # The one filled act on the whole page, not only on its label.
    expect(ui.page.locator("#view .action:not(.quiet):visible")).to_have_text(["Hang…"], use_inner_text=True)
    expect(ui.page.locator(MORE)).to_have_attribute("aria-label", "More acts on Automat")
    expect(ui.page.locator("#view button:has-text('Archive')")).to_have_count(0)
    ui.page.click(MORE)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']")).to_have_text(
        ["Edit…", "Change the mat…", "Look for a better scan", "Match on Wikidata…", "Archive…"], use_inner_text=True
    )


def test_a_work_with_no_picture_offers_hang_disabled_and_says_why(ui, service, hangable):
    """On a work with no picture *Hang…* must not be left out of the
    acts with nothing to say why. It stays, disabled, with its reason under it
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
    # Still the one filled act, and the other acts are as on any work, but for the two
    # that are about a picture: there is none to look at, and none to put a mat round.
    expect(ui.page.locator(f"{ACTS} button.action:not(.quiet)")).to_have_text(["Hang…"])
    expect(ui.page.locator(f"{ACTS} button:text-is('Look closely')")).to_have_count(0)
    expect(ui.page.locator(ADD)).to_be_enabled()

    pictured = hangable("Automat")
    open_work(ui, pictured)
    expect(ui.page.locator(HANG)).to_be_enabled()
    expect(ui.page.locator(f"{ACTS} .act-caption")).to_have_count(0)


def test_the_page_opens_on_the_way_back_the_picture_and_its_label(ui, hangable):
    """In the order they are read: the way back, the picture, then the label with its
    acts last, all in the one room and before anything else on the page."""
    work = hangable("Automat")

    open_work(ui, work)

    order = ui.page.evaluate("""() => [...document.querySelector('#view > .work-room').children].map((node) =>
        node.matches('.wall-label') ? 'label'
        : node.matches('.picture') ? 'picture'
        : node.matches('.mat-place') ? 'mat'
        : node.querySelector('a.back-link') ? 'back' : node.className)""")
    assert order == ["back", "picture", "label", "mat"]
    assert ui.page.evaluate("() => document.querySelector('#view').firstElementChild.matches('.work-room')")


def test_the_label_says_who_when_what_and_how_big(ui, service):
    """The label as a sighted person reads it, a fact to a line: the artist, with where
    they were from and when they lived, the title, then date, medium and size."""
    hopper = service.add_artist(name="Edward Hopper", nationality="American", lifespan_text="1882–1967")
    work = service.add_artwork(
        title="Automat", artist_id=hopper.id, date_created="1927", medium="Oil on canvas", dimensions="71.4 × 91.4 cm"
    )

    open_work(ui, work)

    label = ui.page.locator(".work-room .wall-label")
    expect(label.locator(".label-artist, .label-life, .label-title, .label-facts span")).to_have_text(
        ["Edward Hopper", "American, 1882–1967", "Automat", "1927", "Oil on canvas", "28.1 × 36 in"], use_inner_text=True
    )
    expect(label.locator(".label-artist a")).to_have_attribute("href", re.compile("^" + re.escape(f"#artist/{hopper.id}")))


def test_a_fact_nobody_knows_leaves_no_trace(ui):
    """No date, medium, size, description or maker: no empty line, no dash, and no part of
    the page about something there is nothing to say of."""
    work = a_pictured_work("w1", date_created=None, year=None)
    serve_a_work(ui, work)
    serve_pictures(ui, [work])

    ui.open("#work/w1")

    expect(ui.page.locator(".work-room h1")).to_have_text("Study w1")
    expect(ui.page.locator("#view h2")).to_have_text(
        ["With you", "Like it, in your collection", "Elsewhere", "Where it came from"], use_inner_text=True
    )
    expect(ui.page.locator(".work-room .wall-label > p:visible")).to_have_count(0)
    # Nor an empty one, which is seen only as a gap.
    expect(ui.page.locator(".work-room .wall-label > p[class^='label-']")).to_have_count(0)
    for word in ("unknown", "undefined", "null", "Unknown"):
        expect(ui.view).not_to_contain_text(word, use_inner_text=True)


# -- absences --------------------------------------------------------------------


def test_there_is_no_rights_fact_and_edit_is_offered_once(ui, service):
    """No rights: "good database info but not useful in the home" (the owner). And
    Edit… is under More, and nowhere else on the page."""
    work = service.add_artwork(title="Automat", rights="Public domain in the United States")

    open_work(ui, work)

    # The page is drawn (the work is titled and its acts are there), so what
    # is missing is missing from a drawn page.
    expect(ui.page.locator("#view h1")).to_have_text("Automat", use_inner_text=True)
    expect(ui.page.locator(MORE)).to_be_visible()
    expect(ui.view).not_to_contain_text("Public domain in the United States", use_inner_text=True)
    expect(ui.page.locator("#view dt:text-is('Rights')")).to_have_count(0)
    expect(ui.page.locator("#view button:has-text('Edit')")).to_have_count(0)
    ui.page.click(MORE)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']:has-text('Archive')")).to_have_count(1)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']:has-text('Edit')")).to_have_count(1)


def test_a_work_not_kept_off_says_nothing_about_being_kept_off(ui, hangable):
    work = hangable("Automat")

    open_work(ui, work)

    # The page is drawn (the work is titled and its acts are there), so what
    # is missing is missing from a drawn page.
    expect(ui.page.locator("#view h1")).to_have_text("Automat", use_inner_text=True)
    expect(ui.page.locator(MORE)).to_be_visible()
    expect(ui.page.locator("#view .kept-off")).to_have_count(0)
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

    expect(on_walls(ui)).to_have_text(f"Hangs on {hall.name}, Study.", use_inner_text=True)
    expect(in_themes(ui)).to_have_text(f"In Late night (on {hall.name}); Quiet.", use_inner_text=True)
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

    expect(on_walls(ui)).to_have_text("Not hanging on any wall.", use_inner_text=True)
    expect(in_themes(ui)).to_have_text("In no theme.", use_inner_text=True)


# -- S1: hang one work ---------------------------------------------------------


def test_s1_hanging_a_work_from_its_page_puts_it_on_the_wall(ui, api, services, hangable):
    work = hangable("Automat")
    hangable("Chop Suey")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.activate_theme(theme.id, wall_id=wall.id)

    open_work(ui, work)
    ui.page.click(HANG)

    expect(the_walls(ui).locator(".confirm-title")).to_have_text(f"Hang Automat on {wall.name}", use_inner_text=True)
    expect(wall_to_press(ui, wall.name)).to_contain_text("Hanging there now: Late night.", use_inner_text=True)
    wall_to_press(ui, wall.name).click()
    expect(ui.page.locator(HUNG)).to_have_text(hung_words("Automat", wall.name), use_inner_text=True)

    hung, works = hanging_on(api, wall.id)
    assert hung["hidden"] is True
    assert works == [work.id]
    expect(on_walls(ui)).to_have_text(f"Hangs on {wall.name}.", use_inner_text=True)
    # The keyboard is back on the control that stands where the pressed one did.
    assert ui.page.evaluate("() => document.activeElement.textContent") == "Hang…"


def test_one_press_puts_back_what_the_work_was_hung_over(ui, api, services, hangable):
    """No question was asked, so what was there is one press away, by the name a person knows it by."""
    work = hangable("Automat")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.activate_theme(theme.id, wall_id=wall.id)
    open_work(ui, work)
    ui.page.click(HANG)
    wall_to_press(ui, wall.name).click()

    back = ui.page.get_by_role("button", name=f"Put Late night back on {wall.name}")
    back.press("Enter")

    expect(ui.page.locator(HUNG)).to_have_text(hung_words("Late night", wall.name), use_inner_text=True)
    expect(back).to_have_count(0)
    hung, _ = hanging_on(api, wall.id)
    assert hung["theme_id"] == theme.id
    expect(on_walls(ui)).to_have_text("Not hanging on any wall.", use_inner_text=True)
    # The button pressed is gone, and the keyboard is on what it did.
    expect(ui.page.locator(HUNG)).to_be_focused()


def test_a_work_hung_where_nothing_was_comes_down_again(ui, api, services, hangable):
    work = hangable("Automat")
    wall = first_wall(services)
    open_work(ui, work)
    ui.page.click(HANG)
    wall_to_press(ui, wall.name).click()

    ui.page.get_by_role("button", name=f"Take Automat down from {wall.name}").click()

    expect(ui.page.locator(HUNG)).to_have_text(re.compile(rf"^Nothing hangs on {wall.name} now\."), use_inner_text=True)
    assert hanging_on(api, wall.id) == (None, [])
    expect(on_walls(ui)).to_have_text("Not hanging on any wall.", use_inner_text=True)


def test_closing_the_sheet_of_walls_hangs_nothing(ui, api, services, hangable):
    work = hangable("Automat")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.activate_theme(theme.id, wall_id=wall.id)

    open_work(ui, work)
    ui.page.click(HANG)
    the_walls(ui).get_by_role("button", name="Cancel").click()
    expect(ui.page.locator("dialog")).to_have_count(0)

    hung, _ = hanging_on(api, wall.id)
    assert hung["theme_id"] == theme.id


def test_with_two_walls_both_are_shown_and_it_hangs_only_where_it_was_pressed(ui, api, services, hangable):
    work = hangable("Automat")
    hall = first_wall(services)
    study = services.display.add_wall(name="Study")

    open_work(ui, work)
    ui.page.click(HANG)
    ui.page.wait_for_selector("dialog.panel-dialog[open] .wall-choices")
    expect(ui.page.locator(".wall-choices button")).to_have_count(2)
    # The two walls are the claim, not the order they are offered in, and a set has no retrying form.
    assert sorted(ui.page.locator(".wall-choices .wall-choice-name").all_inner_texts()) == sorted(
        [hall.name, "Study"]
    )  # one-shot: set equality, once both walls are drawn
    wall_to_press(ui, "Study").click()

    # Pressing a wall is the answer: nothing more is asked.
    expect(ui.page.locator("dialog")).to_have_count(0)
    expect(ui.page.locator(HUNG)).to_have_text(hung_words("Automat", "Study"), use_inner_text=True)

    assert hanging_on(api, study.id)[1] == [work.id]
    assert hanging_on(api, hall.id) == (None, [])
    expect(on_walls(ui)).to_have_text("Hangs on Study.", use_inner_text=True)


def test_a_work_hung_that_cannot_be_shown_yet_says_why(ui, services, work_with_an_image):
    """No presentation master yet: the hang lands, and the build says the work is not on the wall."""
    work = work_with_an_image("Automat")
    wall = first_wall(services)

    open_work(ui, work)
    ui.page.click(HANG)
    wall_to_press(ui, wall.name).click()

    said = ui.page.locator(HUNG)
    expect(said).to_have_text(hung_words("Automat", wall.name), use_inner_text=True)
    expect(said).to_contain_text("It cannot be shown yet: No mat colour has been chosen", use_inner_text=True)
    expect(said).not_to_contain_text("The wall changes when", use_inner_text=True)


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
    """Add to theme…, the selection's dialog for this one work, read back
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
    ui.page.wait_for_selector(f"{SAID}:text-is('Added Automat to Quiet.')")

    assert theme_ids_holding(api, work.id) == {"Already", "Quiet"}
    expect(ui.page.locator("dialog[open]")).to_have_count(0)
    expect(in_themes(ui)).to_contain_text("Quiet", use_inner_text=True)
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
    said = ui.page.locator(SAID)
    expect(said).to_have_text("Made Rainy days, with Automat in it. Open Rainy days", use_inner_text=True)

    assert theme_ids_holding(api, work.id) == {"Rainy days"}
    assert [theme["theme"]["name"] for theme in api.get("/api/themes").json()["themes"]].count("Rainy days") == 1
    said.get_by_role("link", name="Open Rainy days").click()
    expect(ui.page.locator("h1.show-title")).to_have_text("Rainy days", use_inner_text=True)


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
    ui.page.wait_for_selector(f"{SAID}:text-is('Added Automat to Late night.')")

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


# -- More ------------------------------------------------------------------------


def test_more_opens_and_closes_from_the_keyboard(ui, hangable):
    """The menu's keyboard (`core/toolbar.js`): Enter opens on the first act,
    arrows move and wrap, Escape closes and hands the keyboard back to *More*."""
    work = hangable("Automat")

    open_work(ui, work)
    ui.page.focus(MORE)
    ui.page.keyboard.press("Enter")
    ui.page.wait_for_selector(".toolbar-menu[role='menu']:visible")
    expect(ui.page.locator(MORE)).to_have_attribute("aria-expanded", "true")
    assert ui.focused() == "Edit…"
    ui.page.keyboard.press("ArrowDown")
    assert ui.focused() == "Change the mat…"
    ui.page.keyboard.press("ArrowUp")
    ui.page.keyboard.press("ArrowUp")
    assert ui.focused() == "Archive…"
    ui.page.keyboard.press("ArrowDown")
    assert ui.focused() == "Edit…"
    ui.page.keyboard.press("Escape")

    expect(ui.page.locator(".toolbar-menu[role='menu']")).to_be_hidden()
    expect(ui.page.locator(MORE)).to_have_attribute("aria-expanded", "false")
    assert ui.page.evaluate("() => document.activeElement.getAttribute('aria-label')") == "More acts on Automat"


def test_enter_on_an_item_runs_its_act(ui, hangable):
    work = hangable("Automat")

    open_work(ui, work)
    ui.page.focus(MORE)
    ui.page.keyboard.press("Enter")
    # Past *Change the mat…* and *Look for a better scan*.
    for _ in range(3):
        ui.page.keyboard.press("ArrowDown")
    ui.page.keyboard.press("Enter")

    ui.page.wait_for_selector("dialog.panel-dialog[open] .identity")
    expect(ui.page.locator("dialog[open] .confirm-title")).to_have_text("Match Automat on Wikidata", use_inner_text=True)
    expect(ui.page.locator(".toolbar-menu[role='menu']")).to_be_hidden()
    # The menu closed onto More before the act opened its dialog, so closing the
    # dialog hands the keyboard back to More, not to a menu item that is hidden.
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

    # An exception, quiet: one line under the acts, its undo a quiet act, and
    # Hang… gone from them while every wall is told to keep it down.
    expect(ui.page.locator(".work-room .kept-off")).to_have_text(re.compile("^Kept off every wall since "), use_inner_text=True)
    expect(on_walls(ui)).to_have_count(0)
    expect(ui.page.locator(HANG)).to_be_hidden()
    undo = ui.page.locator(".work-room .kept-off button:text-is('Allow on walls again')")
    expect(undo).to_have_attribute("class", "action quiet")
    undo.click()
    ui.page.wait_for_selector(f"{HANG}:visible")

    assert api.get("/api/exclusions").json()["exclusions"] == []
    expect(on_walls(ui)).to_have_text(f"Hangs on {wall.name}.", use_inner_text=True)
    expect(ui.page.locator(SAID)).to_have_text(
        "It goes back into the rotation of every wall hanging a theme that holds it.", use_inner_text=True
    )
    assert ui.page.evaluate("() => document.activeElement.textContent") == "Hang…"


def test_an_archived_work_offers_no_hang(ui, service, hangable):
    work = hangable("Automat")
    service.archive_artwork(work.id)

    open_work(ui, work)

    # An archived work cannot hang, so Restore takes the filled place.
    # The acts are drawn and hold Restore, so what is missing is missing from a drawn page.
    expect(ui.page.locator(f"{ACTS} button.action:not(.quiet)")).to_have_text(["Restore"], use_inner_text=True)
    expect(ui.page.locator(".state-strip button")).to_have_count(0)
    expect(on_walls(ui)).to_have_count(0)
    expect(ui.page.locator("#view button:has-text('Hang')")).to_have_count(0)
    ui.page.click(MORE)
    expect(ui.page.locator(".toolbar-menu [role='menuitem']")).to_have_text(
        ["Edit…", "Change the mat…", "Match on Wikidata…"], use_inner_text=True
    )


def test_restoring_a_work_kept_off_every_wall_puts_the_keyboard_on_add(ui, service, services, hangable):
    """An archive leaves the exclusion as it was, so after Restore Hang… is there
    but hidden: the keyboard goes to the first act the label shows."""
    work = hangable("Automat")
    wall = first_wall(services)
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=wall.id)
    services.display.exclude_work(work.id, wall_id=wall.id)

    open_work(ui, work)
    more(ui, "Archive…")
    ui.page.click(".confirm-actions button:text-is('Archive')")
    ui.page.wait_for_selector(f"{ACTS} button:text-is('Restore')")
    ui.page.click(f"{ACTS} button:text-is('Restore')")
    ui.page.click(".confirm-actions button:text-is('Restore')")
    ui.page.wait_for_selector(f"{ACTS} button:text-is('Restore')", state="detached")

    assert service.get_artwork(work.id).artwork.status == "accepted"
    # The restored page is drawn (Add to theme… is on it), so a hidden Hang… is hidden on a drawn page.
    expect(ui.page.locator(ADD)).to_be_visible()
    expect(ui.page.locator(HANG)).to_be_hidden()
    assert ui.focused() == "Add to theme…"


def test_restoring_puts_the_keyboard_on_hang(ui, service, hangable):
    work = hangable("Automat")
    service.archive_artwork(work.id)

    open_work(ui, work)
    ui.page.click(f"{ACTS} button:text-is('Restore')")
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
    description = ui.page.locator(".work-story > .described")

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


# -- the page's layout ---------------------------------------------------------

RECORD = ["Picture", "Where it can be obtained", "What has been rendered", "Mat colour"]


def _layout(ui):
    return ui.page.evaluate("""() => {
          const room = document.querySelector('.work-room');
          const hero = room.querySelector(':scope > .picture, :scope > .picture-awaited').getBoundingClientRect();
          const label = room.querySelector(':scope > .wall-label').getBoundingClientRect();
          const record = document.querySelector('.work-record');
          const parts = [...record.querySelectorAll('.work-record-parts > section')];
          return {
            side_by_side: label.left >= hero.right && label.top < hero.bottom,
            stacked: label.top >= hero.bottom,
            headings: parts.map((part) => part.querySelector('h3')?.textContent),
            boxed: parts.some((part) => getComputedStyle(part).borderLeftStyle !== 'none'),
            ruled: getComputedStyle(record).borderTopStyle === 'solid',
          };
        }""")


@pytest.mark.parametrize("held", [True, False], ids=["held", "nothing-acquired"])
def test_the_picture_sits_beside_its_label_and_the_record_is_ruled_not_boxed(ui, hangable, service, held):
    """Wide: picture and label side by side. Narrow: the label stacks under the picture.
    The record is at the foot, every part of it in its order, set off by a rule rather
    than a box. A work with nothing acquired keeps every part but the file it has not
    got, which the picture's own place speaks for."""
    work = hangable("Automat") if held else service.add_artwork(title="Automat")
    ui.page.set_viewport_size({"width": 1280, "height": 900})
    # What this checks shows only in debug (ruling 1 of 2026-10-11).
    open_work(ui, work, debug=True)
    wide = _layout(ui)
    ui.page.set_viewport_size({"width": 800, "height": 900})
    narrow = _layout(ui)

    assert wide["side_by_side"]
    assert narrow["stacked"]
    assert wide["headings"] == (RECORD if held else RECORD[1:])
    assert not wide["boxed"]
    assert wide["ruled"]


def test_the_record_is_one_door_shut_until_it_is_asked_for(ui, hangable):
    """Sources, the file and Wikidata are machinery: one line at the foot of the page,
    opened from the keyboard, and everything still behind it."""
    open_work(ui, hangable("Automat"))

    table = ui.page.locator(".work-record table")
    expect(ui.page.locator(".work-record > summary")).to_have_text("Where it came from")
    expect(ui.page.locator(".work-record h3").first).to_be_hidden()
    ui.page.locator(".work-record > summary").focus()
    ui.page.keyboard.press("Enter")

    expect(ui.page.locator(".work-record h3")).to_have_text(["Picture", "Where it can be obtained"])
    expect(ui.page.locator(".work-record")).to_contain_text("Pixels", use_inner_text=True)
    expect(table.or_(ui.page.locator(".work-record p:text-is('No sources are recorded.')"))).to_be_visible()


def test_the_description_is_set_in_the_label_serif_at_a_reading_measure(ui, service):
    work = service.add_artwork(title="Untitled", description="A description. " * 80)
    # At this width the account has the page's whole width to itself, which is wider
    # than 68ch; on a wide screen its own column is narrower than the cap, so a check
    # there would pass without it.
    ui.page.set_viewport_size({"width": 959, "height": 900})
    open_work(ui, work)
    family, width, ch = ui.page.locator(".work-story > .described").evaluate("""(node) => {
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
    ui.page.click(".work-record > summary")
    came = ui.page.locator(".work-record dt:text-is('Came from') + dd")
    expect(came.get_by_role("link", name="Open the Get The Elephants came from")).to_have_attribute(
        "href", re.compile(rf"^#get/{candidate.discovery_run_id}(\?|$)")
    )
    expect(came).to_contain_text("accepted", use_inner_text=True)
    expect(ui.page.locator(".work-yours a:text-is('What has happened to it')")).to_have_attribute(
        "href", re.compile(rf"^#history\?(.*&)?artwork_id={brought}(&|$)")
    )

    open_work(ui, by_hand)
    expect(ui.page.locator(".work-yours a:text-is('What has happened to it')")).to_have_attribute(
        "href", re.compile(rf"^#history\?(.*&)?artwork_id={by_hand.id}(&|$)")
    )
    expect(ui.page.locator(".work-record dt:text-is('Came from')"), "a work that came another way named a Get").to_have_count(0)


def test_a_works_history_lists_what_happened_to_that_work_and_to_no_other(ui, api, hangable):
    """The page the link opens: this work's archive and restore, never another work's."""
    automat, nighthawks = hangable("Automat"), hangable("Nighthawks")
    for work in (automat, nighthawks):
        api.post(f"/api/works/{work.id}/archive")
    api.post(f"/api/works/{automat.id}/restore")

    open_work(ui, automat)
    ui.page.click(".work-yours a:text-is('What has happened to it')")

    ui.page.wait_for_selector("#view h1:text-is('History of Automat')")
    events = ui.page.locator("#view .history-events li")
    expect(events).to_have_count(2)
    expect(ui.page.locator("#view .history-events")).not_to_contain_text("Nighthawks", use_inner_text=True)
    expect(ui.page.locator("#view")).to_contain_text("Automat on its own page", use_inner_text=True)
