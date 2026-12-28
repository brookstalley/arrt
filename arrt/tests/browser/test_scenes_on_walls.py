"""The Scene on Walls, in a real browser, against a real server.

The owner's first use (2026-10-26): two walls switching together to works picked
by hand. Picked here, a work per wall, then applied, released, and refused; what
each act does to the feeds is `tests/unit/test_scenes.py`'s, and here it is the
screen: that each control names its wall, that Apply asks first naming each wall
and its work, and that the section says what the walls did.
"""

import re

import pytest

from arrt import clock as ambient

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect


@pytest.fixture
def two_walls(services, ready_work, wall_id):
    """The wall and the study, each hanging a theme of its own, and two works to pick that neither holds."""
    display = services.display
    study = display.add_wall(name="Study").id
    for wall, title in ((wall_id, "Automat"), (study, "Chop Suey")):
        theme = display.add_theme(name=f"{title}'s theme")
        display.add_to_theme(theme_id=theme.id, artwork_id=ready_work(title).id)
        display.activate_theme(theme.id, wall_id=wall)
    return {"The wall": wall_id, "Study": study}, ready_work("Persistence"), ready_work("Golconda")


#: Where a scene is assembled: the Scene… dialog, opened from Walls' toolbar
#: (ruling 5 of 2026-10-27; it was a section above the cards). A live scene is
#: still `section.scene`, the one line above them.
BUILDER = "dialog.panel-dialog"


def _open_scene(ui):
    ui.page.get_by_role("button", name="Scene…").click()
    ui.page.locator(BUILDER).wait_for()


def _pick(ui, wall_name, words, title):
    row = ui.page.locator(f"{BUILDER} .scene-wall:has(.scene-wall-name:text-is('{wall_name}'))")
    # The search says what it searches (ruling 5 of 2026-10-27); it was "Find a work".
    row.get_by_role("searchbox", name=f"Search your collection for {wall_name}").fill(words)
    row.get_by_role("button", name=f"Search your collection for {wall_name}").click()
    row.get_by_role("button", name=f"Pick {title} for {wall_name}").click()
    ui.page.locator(
        f"{BUILDER} .scene-wall:has(.scene-wall-name:text-is('{wall_name}')) .scene-pick:has-text('{title}')"
    ).wait_for()


def test_two_walls_are_picked_applied_together_and_released(ui, two_walls, services):
    walls, persistence, golconda = two_walls
    ui.open("#walls")
    _open_scene(ui)

    _pick(ui, "The wall", "Persistence", "Persistence")
    _pick(ui, "Study", "Golconda", "Golconda")
    expect(ui.page.locator(BUILDER)).to_contain_text("Preparing the walls", use_inner_text=True)

    ui.page.get_by_role("button", name="Apply the scene").click()
    dialog = ui.page.locator("dialog.confirm[open]")
    dialog.wait_for()
    expect(dialog).to_contain_text("Persistence on The wall", use_inner_text=True)
    expect(dialog).to_contain_text("Golconda on Study", use_inner_text=True)
    expect(dialog).to_contain_text("for 20 minutes", use_inner_text=True)
    dialog.get_by_role("button", name="Apply").click()

    ui.page.locator("section.scene .scene-span").wait_for()
    section = ui.page.locator("section.scene")
    # Each as a pattern or a string of its own: "Scene until " ends in a space,
    # which a string would trim, so it is a pattern, matched against the raw text.
    expect(section).to_contain_text(re.compile("Scene until "), use_inner_text=True)
    expect(section).to_contain_text("Persistence on The wall", use_inner_text=True)
    expect(section).to_contain_text("Golconda on Study", use_inner_text=True)
    expect(section).to_contain_text("The wall has not shown it yet", use_inner_text=True)
    live = services.display.live_scene()
    assert {pin.wall_id: pin.work_id for pin in live.pins} == {walls["The wall"]: persistence.id, walls["Study"]: golconda.id}
    # Each wall's card says the scene is up there, beside Skip.
    card = ui.page.locator(f"section.wall[data-wall='{walls['Study']}'] .wall-scene")
    expect(card).to_contain_text(re.compile("A scene shows Golconda here until "), use_inner_text=True)

    release = ui.page.get_by_role("button", name=re.compile(r"^Release the scene on "))
    # Both walls, in the order their cards are in.
    expect(release).to_have_attribute("aria-label", "Release the scene on Study and The wall")
    release.click()
    ui.page.locator("section.scene .scene-span").wait_for(state="detached")
    assert services.display.live_scene() is None
    expect(ui.page.locator(".wall-scene")).to_have_count(0)
    # The line above the cards is gone, and the dialog starts afresh.
    expect(ui.page.locator("section.scene")).to_be_hidden()
    _open_scene(ui)
    expect(ui.page.locator(f"{BUILDER} .scene-pick")).to_have_text(["Nothing picked.", "Nothing picked."], use_inner_text=True)


def test_hold_asks_naming_each_wall_and_has_no_end(ui, two_walls, services):
    ui.open("#walls")
    _open_scene(ui)
    _pick(ui, "Study", "Golconda", "Golconda")

    ui.page.get_by_role("button", name="Hold the scene until released").click()
    dialog = ui.page.locator("dialog.confirm[open]")
    dialog.wait_for()
    expect(dialog).to_contain_text("Golconda on Study, until you release it.", use_inner_text=True)
    dialog.get_by_role("button", name="Hold").click()

    ui.page.locator("section.scene .scene-span").wait_for()
    expect(ui.page.locator("section.scene .scene-span")).to_have_text("Scene, held until released", use_inner_text=True)
    assert services.display.live_scene().scene.until is None


def test_a_refused_pick_says_why_beside_that_wall_and_keeps_the_other(ui, two_walls, ready_work, services):
    walls, _, golconda = two_walls
    ready_work("Unprepared", master=False)
    ui.open("#walls")
    _open_scene(ui)
    _pick(ui, "Study", "Golconda", "Golconda")

    row = ui.page.locator(f"{BUILDER} .scene-wall:has(.scene-wall-name:text-is('The wall'))")
    row.get_by_role("searchbox", name="Search your collection for The wall").fill("Unprepared")
    row.get_by_role("button", name="Search your collection for The wall").click()
    row.get_by_role("button", name="Pick Unprepared for The wall").click()

    failure = row.locator(".act-failure")
    failure.wait_for()
    expect(failure).to_contain_text("cannot be shown on the wall", use_inner_text=True)
    assert {pin.wall_id: pin.work_id for pin in services.display.scene_draft().pins} == {walls["Study"]: golconda.id}
    study_pick = ui.page.locator(f"{BUILDER} .scene-wall:has(.scene-wall-name:text-is('Study')) .scene-pick")
    expect(study_pick).to_contain_text("Golconda", use_inner_text=True)


def test_a_wall_somebody_is_watching_television_on_says_it_is_waiting(ui, two_walls, services):
    walls, persistence, _ = two_walls
    display = services.display
    # On a client's output, as a real wall is: a wall on no screen is unassigned, not in use.
    client = services.clients.add_client(name="Hall Pi")
    services.access.issue(client.id)
    services.clients.assign_wall(walls["The wall"], client_id=client.id, output="hdmi-a-1")
    draft = display.draft_scene().scene
    display.pin_scene(draft.id, walls["The wall"], persistence.id)
    display.apply_scene(draft.id, lifetime="hold")
    now = ambient.now().isoformat()
    display.record_heartbeat(
        walls["The wall"],
        {
            "schema": {"major": 1, "minor": 3},
            "reported_at": now,
            "current_work_id": None,
            "scene_id": None,
            "display_state": {"state": "in_use", "work_id": None, "since": now},
        },
    )

    ui.open("#walls")
    ui.page.locator("section.scene .scene-span").wait_for()

    expect(ui.page.locator("section.scene")).to_contain_text(
        "The wall is waiting for the television to be free.", use_inner_text=True
    )


def test_discard_forgets_the_picks(ui, two_walls, services):
    ui.open("#walls")
    _open_scene(ui)
    _pick(ui, "Study", "Golconda", "Golconda")

    ui.page.get_by_role("button", name="Discard the scene being assembled").click()
    ui.page.locator(f"{BUILDER} .scene-pick:has-text('Golconda')").wait_for(state="detached")

    assert services.display.scene_draft() is None
    # The button that had focus is gone; focus is on the dialog's own lead, not lost to the page.
    assert ui.page.evaluate("document.activeElement && document.activeElement.id") == "scene-title"


def test_a_draft_assembled_elsewhere_after_the_page_painted_is_what_scene_opens(ui, two_walls, services):
    """*Scene…* reads the scene when opened, not from the page's last paint.

    The draft is assembled through the service the MCP tools call, after Walls
    painted and with no repaint since (this page does not poll): a dialog drawn
    from that paint would offer an empty builder and lose the pick.
    """
    walls, _, golconda = two_walls
    ui.open("#walls")
    ui.page.locator("section.wall .wall-controls").first.wait_for()
    draft = services.display.draft_scene()
    services.display.pin_scene(draft.scene.id, walls["Study"], golconda.id)

    _open_scene(ui)

    ui.page.locator(f"{BUILDER} .scene-wall:has(.scene-wall-name:text-is('Study')) .scene-pick:has-text('Golconda')").wait_for()


def test_a_wall_added_after_the_page_painted_is_offered_in_scene(ui, two_walls, services):
    ui.open("#walls")
    ui.page.locator("section.wall .wall-controls").first.wait_for()
    services.display.add_wall(name="Landing")

    _open_scene(ui)

    # Three names, in whatever order the dialog lists them (the read sorted them):
    # each of the three is the whole text of one. The filter is a pattern on the
    # raw text, which a name element holds plainly.
    names = ui.page.locator(f"{BUILDER} .scene-wall-name")
    expect(names).to_have_count(3)
    for name in ("Landing", "Study", "The wall"):
        expect(names.filter(has_text=re.compile("^" + re.escape(name) + "$"))).to_have_count(1)


def test_a_wall_whose_work_was_kept_off_says_it_cannot_show_it(ui, two_walls, services):
    walls, persistence, golconda = two_walls
    display = services.display
    draft = display.draft_scene().scene
    display.pin_scene(draft.id, walls["The wall"], persistence.id)
    display.pin_scene(draft.id, walls["Study"], golconda.id)
    display.apply_scene(draft.id, lifetime="hold")
    display.exclude_work(persistence.id)

    ui.open("#walls")
    ui.page.locator("section.scene .scene-span").wait_for()

    line = ui.page.locator(f"section.scene li[data-wall='{walls['The wall']}']")
    expect(line).to_contain_text(
        "The wall cannot show it, so it shows its schedule. It is kept off every wall.", use_inner_text=True
    )
    # Its card has no scene to speak of; the study's still does. The study's first:
    # it is what shows the cards have painted, so the absence after it is not met
    # by cards still on their way.
    expect(ui.page.locator(f"section.wall[data-wall='{walls['Study']}'] .wall-scene")).to_have_count(1)
    expect(ui.page.locator(f"section.wall[data-wall='{walls['The wall']}'] .wall-scene")).to_have_count(0)


def test_a_wall_the_scene_reached_says_scene_in_its_badge_and_one_not_reached_does_not(ui, two_walls, services):
    """The Scene badge (the page rules of 2026-10-27): only on a wall whose own
    heartbeat reports the live scene, and gone once it is released."""
    walls, persistence, golconda = two_walls
    display = services.display
    client = services.clients.add_client(name="Hall Pi")
    services.access.issue(client.id)
    services.clients.assign_wall(walls["The wall"], client_id=client.id, output="hdmi-a-1")
    draft = display.draft_scene().scene
    display.pin_scene(draft.id, walls["The wall"], persistence.id)
    display.pin_scene(draft.id, walls["Study"], golconda.id)
    display.apply_scene(draft.id, lifetime="hold")
    now = ambient.now().isoformat()
    display.record_heartbeat(
        walls["The wall"],
        {
            "schema": {"major": 1, "minor": 3},
            "reported_at": now,
            "current_work_id": persistence.id,
            "scene_id": draft.id,
            "display_state": {"state": "showing_art", "work_id": persistence.id, "since": now},
        },
    )

    ui.open("#walls")
    ui.page.locator("section.scene .scene-span").wait_for()

    reached = ui.page.locator(f"section.wall[data-wall='{walls['The wall']}'] .wall-badge")
    expect(reached).to_have_text(re.compile(r"Scene\s*$"), use_inner_text=True)
    expect(reached).to_have_attribute("class", re.compile(re.escape("wall-badge-scene")))
    expect(ui.page.locator(f"section.wall[data-wall='{walls['Study']}'] .wall-badge-scene")).to_have_count(0)

    display.release_scene(draft.id)
    ui.page.reload()
    ui.page.wait_for_selector("section.wall .wall-controls")
    expect(ui.page.locator(".wall-badge-scene")).to_have_count(0)


def test_a_scene_on_three_walls_says_a_b_and_c(ui, two_walls, services, ready_work):
    """Three walls are listed as "A, B and C", in the confirmation and in the Release control's name.

    Two walls could not tell a joiner of "and" from one of a list: the
    confirmation joined its picks with commas (so three read "A on X, B on Y,
    C on Z, for 20 minutes") and the live scene's wall names with " and " alone
    ("A and B and C"). Red until the one joiner, `listed` (`core/counting.js`),
    said both.
    """
    hall = services.display.add_wall(name="Hall")
    theme = services.display.add_theme(name="Water Lilies's theme")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=ready_work("Water Lilies").id)
    services.display.activate_theme(theme.id, wall_id=hall.id)
    ready_work("Impression Sunrise")
    ui.open("#walls")
    _open_scene(ui)
    _pick(ui, "The wall", "Persistence", "Persistence")
    _pick(ui, "Study", "Golconda", "Golconda")
    _pick(ui, "Hall", "Impression Sunrise", "Impression Sunrise")

    ui.page.get_by_role("button", name="Apply the scene").click()
    dialog = ui.page.locator("dialog.confirm[open]")
    dialog.wait_for()
    # In the order the cards are in: Hall, Study, The wall.
    expect(dialog).to_contain_text(
        "Impression Sunrise on Hall, Golconda on Study and Persistence on The wall, for 20 minutes", use_inner_text=True
    )
    dialog.get_by_role("button", name="Apply").click()

    ui.page.locator("section.scene .scene-span").wait_for()
    release = ui.page.get_by_role("button", name=re.compile(r"^Release the scene on "))
    expect(release).to_have_attribute("aria-label", "Release the scene on Hall, Study and The wall")
