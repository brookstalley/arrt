"""Each wall's card leads with what its screen is doing, in a real browser.

What the card holds, in order, is `information-architecture.md`'s Walls row
(the owner's rulings of 2026-10-27, `ia-proposal.md`). `labels-and-surfaces.md`
§ Display state: when the screen is not showing art, the card says what it is
doing instead, in words.

**The heartbeat is real.** Each test records the wall's heartbeat through
`record_heartbeat`, the path a Player's POST takes, so the card reads the
`display_state` the server derives from it rather than a stub's idea of it, and a
Skip's new work arrives the way a Player's next report does. `report` writes a
heartbeat as a Player before minor 3 does (`current_work_id` alone);
`report_state` writes minor 3's `display_state`.

**The wall is assigned to a client output**, because a wall no client shows is
`unassigned` whatever its heartbeat file says.
"""

import json
import re
from datetime import timedelta

import pytest
from fixed_instant import A_FIXED_NOON

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from hang_sheet import hang_button, open_sheet
from playwright.sync_api import expect

from arrt import clock as ambient
from arrt.persistence.records import ArtworkStatus, MatMethod, RenditionKind
from arrt.programming.manifest.heartbeat import RECEIVED_AT_KEY


@pytest.fixture
def the_wall(services):
    wall = services.display.survey_walls()[0].wall
    hall = services.clients.add_client(name="Hall Pi")
    services.access.issue(hall.id)
    services.clients.assign_wall(wall.id, client_id=hall.id, output="hdmi-a-1")
    return services.display.get_wall(wall.id)


@pytest.fixture
def a_displayable_work(work_with_an_image, service, settings, decodable_jpeg):
    """A work that reaches a wall: image on disk, a mat, and a presentation master."""

    def _work(title):
        artwork = work_with_an_image(title=title)
        service.record_mat_color(artwork_id=artwork.id, hex_rgb="#27285b", method=MatMethod.VISION_MODEL)
        presented = f"presentation/{artwork.id}.jpg"
        decodable_jpeg(settings.art_root / presented, width=400, height=300)
        service.record_rendition(
            artwork_id=artwork.id, kind=RenditionKind.PRESENTATION_MASTER, target_width=7680, target_height=7680, path=presented
        )
        return artwork

    return _work


@pytest.fixture
def two_works(a_displayable_work):
    return a_displayable_work("Nighthawks"), a_displayable_work("Automat")


@pytest.fixture
def winter(services, the_wall, two_works):
    """Two works in Winter, hung on the wall."""
    theme = services.display.add_theme(name="Winter")
    for work in two_works:
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=the_wall.id)
    return theme


def report(services, wall, work_id, *, ago=timedelta(seconds=5), now=None):
    """What the wall's Player says it is showing, as of `ago` before `now` (the machine's)."""
    services.display.record_heartbeat(
        wall.id,
        {"reported_at": ((now or ambient.now()) - ago).isoformat(timespec="seconds"), "current_work_id": work_id},
    )


def report_state(services, wall, state, work_id=None, *, since="2026-10-08T19:30:00+00:00", ago=timedelta(seconds=5), now=None):
    """What a minor 3 Player says its wall's screen is doing, as of `ago` before `now` (the machine's)."""
    services.display.record_heartbeat(
        wall.id,
        {
            "reported_at": ((now or ambient.now()) - ago).isoformat(timespec="seconds"),
            "current_work_id": "not-what-the-card-reads",
            "schema": {"major": 1, "minor": 3},
            "display_state": {"state": state, "work_id": work_id, "since": since},
        },
    )


def heard(wall_settings, wall, *, ago, now=None):
    """Make the wall's kept report one the server received `ago` before `now` (the machine's).

    The server ages a report by when it received it (`heartbeat.RECEIVED_AT_KEY`),
    so a report from hours ago is one received then: its receipt is written into
    the file the server reads, as the server writes it.
    """
    path = wall_settings.heartbeat_path(wall.id)
    kept = json.loads(path.read_text(encoding="utf-8"))
    kept[RECEIVED_AT_KEY] = ((now or ambient.now()) - ago).isoformat()
    path.write_text(json.dumps(kept), encoding="utf-8")


def card(ui, wall):
    return ui.page.locator(f"section.wall[data-wall='{wall.id}']")


def open_edit(ui, wall):
    """The wall's Edit… dialog, which holds its settings since ruling 4 of
    2026-10-27 (they were the card's *How {wall} is set up* disclosure)."""
    card(ui, wall).get_by_role("button", name=f"Edit {wall.name}…").click()
    dialog = ui.page.locator("dialog.panel-dialog")
    dialog.wait_for()
    return dialog


def open_walls(ui):
    ui.open("#walls")
    ui.page.wait_for_selector("section.wall .wall-controls")


def _skip(ui, wall):
    """Press Skip and wait for the step's own answer, as `test_walls_last_and_next.py` does.

    So a red says which link broke: no POST at all is the click lost, an
    answer that is not ok is the server refusing, and an ok answer with no
    "Skipped." after it is the card.
    """

    def is_the_step(response):
        return response.request.method == "POST" and response.url.endswith(f"/api/walls/{wall.id}/next")

    with ui.page.expect_response(is_the_step) as answered:
        ui.page.get_by_role("button", name=f"Skip the work on {wall.name}").click()
    return answered.value


def test_the_work_the_heartbeat_names_leads_the_card(ui, services, the_wall, winter, two_works):
    _, automat = two_works
    report(services, the_wall, automat.id)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    lead.wait_for()
    expect(lead.locator(".wall-now-when")).to_have_text("On the wall now", use_inner_text=True)
    # The work named, not the theme's first: the fixture puts Nighthawks first.
    title = lead.get_by_role("link", name="Automat")
    expect(title).to_have_attribute("href", re.compile("^" + re.escape(f"#work/{automat.id}")))
    expect(lead.locator("h3")).to_have_text("Automat", use_inner_text=True)
    expect(lead.get_by_alt_text("Automat")).to_have_count(1)
    expect(lead).not_to_contain_text("Nighthawks", use_inner_text=True)
    # And it leads: the first thing in the card after the wall's name.
    expect(card(ui, the_wall).locator("> *").nth(1)).to_have_attribute("class", "wall-now")
    # What it hangs, by name, which is the way to the theme; and the act that
    # hangs something else is its own, beside it.
    hanging = card(ui, the_wall).locator(".wall-hanging")
    expect(hanging.get_by_role("link", name="Winter")).to_have_attribute("href", re.compile(f"^#theme/{re.escape(winter.id)}"))
    expect(hang_button(ui, the_wall.name)).to_have_text("Hang something else", use_inner_text=True)
    expect(card(ui, the_wall)).not_to_contain_text("until changed", use_inner_text=True)


@pytest.mark.at_a_fixed_instant(A_FIXED_NOON)
def test_an_old_heartbeat_still_leads_with_its_work_under_when_it_was_last_heard_from(
    ui, services, the_wall, winter, two_works, shared_clock, wall_settings
):
    """The last report is the best answer to what is on the wall, but not a claim about now.

    Reworded from "Last reported 5 hours ago, so it may have changed since" when
    the server began calling such a wall `silent`: the card now says when the wall
    was last heard from, with the time (`core/dates.js`) and the age, and where
    its reading is, which is the way to find out why.
    """
    now = shared_clock()
    report(services, the_wall, two_works[0].id, ago=timedelta(hours=5), now=now)
    heard(wall_settings, the_wall, ago=timedelta(hours=5), now=now)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    when = lead.locator(".wall-now-when")
    expect(when).to_have_text(re.compile(r"^Not heard from since "), use_inner_text=True)
    expect(when).to_have_text(
        re.compile(re.escape("(5 hours ago), so this may have changed. Its reading is on Status.") + "$"), use_inner_text=True
    )
    expect(when.get_by_role("link", name=f"Status, for {the_wall.name}'s reading")).to_have_attribute("href", "#health")
    expect(card(ui, the_wall)).not_to_contain_text("On the wall now", use_inner_text=True)
    expect(lead.get_by_role("link", name="Nighthawks")).to_have_count(1)


@pytest.mark.parametrize(
    ("chosen", "words"),
    [(1, r"Hanging Nighthawks by itself\."), (2, r"Hanging a selection of 2 works, a new work every 3 minutes, .+\.")],
)
def test_a_selection_is_drawn_from_as_a_selection(ui, services, the_wall, two_works, chosen, words):
    """A selection's theme has a made-up name, and the curator never gave it one.

    One work hung alone is called by the name it has; several are a selection.
    """
    services.display.hang_selection([work.id for work in two_works[:chosen]], wall_id=the_wall.id)
    report(services, the_wall, two_works[0].id)
    open_walls(ui)

    expect(card(ui, the_wall).locator(".wall-hanging")).to_have_text(re.compile(f"^{words}$"), use_inner_text=True)
    expect(card(ui, the_wall)).not_to_contain_text("until changed", use_inner_text=True)
    # textContent, as it was: the theme's made-up name hidden from view counts too.
    expect(ui.view).not_to_contain_text("Selection for")


def test_a_wall_hanging_a_selection_is_offered_the_themes_and_told_none_of_them_hangs_now(
    ui, services, the_wall, winter, two_works
):
    services.display.hang_selection([two_works[0].id], wall_id=the_wall.id)
    report(services, the_wall, two_works[0].id)
    open_walls(ui)

    sheet = open_sheet(ui, the_wall.name)
    expect(sheet.locator(".hang-themes .hang-choice-title")).to_have_text(["Winter"], use_inner_text=True)
    expect(sheet.locator(".hang-choice-now")).to_have_count(0)
    expect(sheet).not_to_contain_text("Selection for")
    expect(ui.view).not_to_contain_text("Selection for")


def test_the_sheet_offers_themes_and_never_a_selection_and_marks_the_one_hanging(ui, services, the_wall, winter, two_works):
    other = services.display.add_wall(name="Study")
    services.display.hang_selection([two_works[0].id], wall_id=other.id)
    open_walls(ui)

    # Whichever wall is hanging a selection, no wall is offered it.
    sheet = open_sheet(ui, the_wall.name)
    expect(sheet.locator(".hang-themes .hang-choice-title")).to_have_text(["Winter"], use_inner_text=True)
    expect(sheet.locator(".hang-themes .hang-choice-now")).to_have_text(["hanging now"], use_inner_text=True)
    sheet.get_by_role("button", name="Cancel").click()
    expect(ui.page.locator("dialog")).to_have_count(0)

    study = open_sheet(ui, other.name)
    expect(study.locator(".hang-themes .hang-choice-title")).to_have_text(["Winter"], use_inner_text=True)
    expect(study.locator(".hang-themes .hang-choice-now")).to_have_count(0)


def test_skip_republishes_the_wall_and_the_card_shows_the_next_work_once_reported(ui, services, the_wall, winter, two_works):
    nighthawks, automat = two_works
    report(services, the_wall, nighthawks.id)
    before = services.display.published_manifest_v2(the_wall.id)
    open_walls(ui)

    step = _skip(ui, the_wall)
    assert step.ok, f"the step was answered {step.status}: {step.text()}"  # one-shot: the response's body, not the page
    said = card(ui, the_wall).locator(".wall-said")
    # Asserted rather than waited for, and on the whole card first, so a red
    # prints everything the card says, a failure beside Skip included.
    expect(card(ui, the_wall)).to_contain_text("Skipped.", use_inner_text=True)
    expect(said).to_contain_text("Skipped.", use_inner_text=True)
    assert services.display.published_manifest_v2(the_wall.id) != before
    # Until the Player reports, the card still leads with what it last said: the
    # report below is what the watch waits for, and it has not been written.
    expect(card(ui, the_wall).locator(".wall-now h3")).to_have_text("Nighthawks", use_inner_text=True)

    report(services, the_wall, automat.id)
    # As long as any assertion here waits: the watch asks every two seconds and
    # goes on for minutes, so ten seconds was a bound on the runner, not the claim.
    expect(said).to_contain_text(f"{the_wall.name} now shows Automat.", use_inner_text=True)
    expect(card(ui, the_wall).locator(".wall-now h3")).to_have_text("Automat", use_inner_text=True)
    expect(card(ui, the_wall).locator(".wall-now .wall-now-when")).to_have_text("On the wall now", use_inner_text=True)


@pytest.mark.parametrize("scope", ["theme", "every_wall"])
def test_not_this_one_again_asks_where_and_does_that(ui, services, the_wall, winter, two_works, scope):
    """From this theme leaves the theme; from every wall keeps it off every wall and in the library."""
    nighthawks, _ = two_works
    report(services, the_wall, nighthawks.id)
    open_walls(ui)

    # Named Remove… by the owner's ruling 2 of 2026-10-27 ("Not this one again"
    # was too cute and too close to Skip); the question is now a dialog.
    opener = ui.page.get_by_role("button", name=f"Remove the work on {the_wall.name}…")
    expect(opener).to_have_text("Remove…", use_inner_text=True)
    expect(opener).to_have_attribute("aria-haspopup", "dialog")
    opener.click()
    choice = ui.page.locator("dialog.panel-dialog")
    expect(choice.locator("h2")).to_have_text(f"Remove Nighthawks from {the_wall.name}", use_inner_text=True)

    if scope == "theme":
        choice.locator("button", has_text="Take it out of Winter").click()
        card(ui, the_wall).locator(".wall-said", has_text="Nighthawks is out of Winter.").wait_for()
        assert nighthawks.id not in services.display.theme_work_ids(winter.id)
        assert services.display.excluded_works() == []
    else:
        choice.locator("button", has_text="Keep it off every wall").click()
        card(ui, the_wall).locator(".wall-said", has_text="Nighthawks is kept off every wall.").wait_for()
        assert [each.artwork_id for each in services.display.excluded_works()] == [nighthawks.id]
        assert nighthawks.id in services.display.theme_work_ids(winter.id)
    # Neither is Archive.
    assert services.catalogue.get_artwork(nighthawks.id).artwork.status is ArtworkStatus.ACCEPTED


def test_not_this_one_again_is_not_offered_without_a_work_named(ui, services, the_wall, winter):
    """A display that has not said what it shows gives the act nothing to be about."""
    services.display.record_heartbeat(the_wall.id, {"reported_at": ambient.now().isoformat(timespec="seconds")})
    open_walls(ui)

    # The sentence first: it is what shows the card has painted, so the absence
    # after it is not met by a card still on its way.
    expect(card(ui, the_wall)).to_contain_text("has not said which work it is showing", use_inner_text=True)
    expect(ui.page.get_by_role("button", name=f"Remove the work on {the_wall.name}…")).to_have_count(0)


def test_the_walls_history_opens_from_its_card(ui, services, the_wall, winter, two_works):
    report(services, the_wall, two_works[0].id)
    open_walls(ui)

    history = card(ui, the_wall).get_by_role("link", name=f"History of {the_wall.name}")
    expect(history).to_have_attribute("href", f"#history?wall={the_wall.id}")
    history.click()
    ui.page.wait_for_selector(f"#view h1:text-is('History of {the_wall.name}')")
    expect(ui.view).to_contain_text(f"Hung Winter on {the_wall.name}", use_inner_text=True)


def test_a_lead_whose_image_cannot_be_loaded_says_so(ui, services, the_wall, winter, two_works):
    """A blank box where the work should be is the silence this product refuses."""
    report(services, the_wall, two_works[0].id)
    ui.page.route("**/thumbnail*", lambda route: route.fulfill(status=404, body="gone"))
    ui.open("#walls")
    ui.page.wait_for_selector(".wall-now .card-image-absent")

    expect(ui.view).to_contain_text("Its image could not be loaded just now.", use_inner_text=True)
    expect(ui.page.locator(".wall-now img")).to_have_count(0)


def test_the_lead_asks_for_the_large_bare_work_not_the_tile(ui, services, the_wall, winter, two_works):
    """Drawn up to 48rem wide, the 480 px tile is soft on a 2x screen; the canvas would show the mat."""
    report(services, the_wall, two_works[0].id)
    open_walls(ui)
    image = card(ui, the_wall).locator(".wall-now img")
    image.wait_for()
    expect(image).to_have_attribute("src", f"/api/works/{two_works[0].id}/thumbnail?size=large")


def test_a_lead_whose_image_loads_keeps_its_picture(ui, services, the_wall, winter, two_works):
    report(services, the_wall, two_works[0].id)
    ui.open("#walls")
    ui.page.wait_for_selector(".wall-now img")
    ui.page.wait_for_function(
        "() => [...document.querySelectorAll('.wall-now img')].every((i) => i.complete && i.naturalWidth > 0)"
    )

    expect(ui.view).not_to_contain_text("Its image could not be loaded just now.", use_inner_text=True)


# -- the states that are not a work -------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "words"),
    [
        ("in_use", "Somebody is using the screen"),
        ("no_screen", "No screen"),
        ("unreachable", "Not known"),
        # A state from a later minor, which the server reads as unreachable.
        ("dimmed", "Not known"),
    ],
)
def test_a_screen_not_showing_art_leads_with_what_it_is_doing(ui, services, the_wall, winter, two_works, state, words):
    """Not the work: a Frame somebody is watching television on is not showing Nighthawks.

    A dark screen is not among these: it leads with the last-shown work, or the
    next, dimmed (ruling 6 of 2026-10-27), which
    `test_walls_last_and_next.py` holds.
    """
    report_state(services, the_wall, state)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    expect(lead).to_have_attribute("data-state", "unreachable" if state == "dimmed" else state)
    expect(lead.locator(".wall-now-state")).to_have_text(words, use_inner_text=True)
    expect(lead).to_contain_text("Since ", use_inner_text=True)
    # The sentence for a Player before display state is not said of one that
    # reports state: an unreachable Frame has lost its set, not its words.
    expect(lead).not_to_contain_text("has not said which work it is showing", use_inner_text=True)
    # The server reads a state it has no name for as unreachable, so the
    # sentence is one true of both: never "cannot reach its screen", which
    # would be false of a screen in a state this server cannot name.
    if state in ("unreachable", "dimmed"):
        expect(lead).to_contain_text("cannot say what its screen is showing", use_inner_text=True)
    expect(lead).not_to_contain_text("cannot reach its screen", use_inner_text=True)
    expect(lead.locator("img")).to_have_count(0)
    expect(lead).not_to_contain_text("On the wall now", use_inner_text=True)
    # The lead still leads the card.
    expect(card(ui, the_wall).locator("> *").nth(1)).to_have_attribute("class", "wall-now")
    # Nothing on screen to be tired of.
    expect(ui.page.get_by_role("button", name=f"Remove the work on {the_wall.name}…")).to_have_count(0)


def test_minor_3_is_read_over_current_work_id(ui, services, the_wall, winter, two_works):
    """The card reads the state, never `current_work_id` alone: here it names a work and the screen is in use."""
    services.display.record_heartbeat(
        the_wall.id,
        {
            "reported_at": ambient.now().isoformat(timespec="seconds"),
            "current_work_id": two_works[0].id,
            "schema": {"major": 1, "minor": 3},
            "display_state": {"state": "in_use", "work_id": None, "since": "2026-10-08T19:30:00+00:00"},
        },
    )
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    expect(lead.locator(".wall-now-state")).to_have_text("Somebody is using the screen", use_inner_text=True)
    expect(lead).not_to_contain_text("Nighthawks", use_inner_text=True)


def test_a_minor_3_wall_showing_a_work_leads_with_it(ui, services, the_wall, winter, two_works):
    _, automat = two_works
    report_state(services, the_wall, "showing_art", automat.id)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    expect(lead.locator(".wall-now-when")).to_have_text("On the wall now", use_inner_text=True)
    expect(lead.locator("h3")).to_have_text("Automat", use_inner_text=True)


def test_a_picture_this_wall_did_not_put_there_reads_as_one(ui, services, the_wall, winter):
    """A remote-control change to art the wall cannot name: showing art, and not one of ours."""
    report_state(services, the_wall, "showing_art", None)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    expect(lead.locator(".wall-now-when")).to_have_text("On the wall now", use_inner_text=True)
    expect(lead.locator(".wall-now-state")).to_have_text(f"A picture {the_wall.name} did not put there", use_inner_text=True)
    expect(lead.locator("img")).to_have_count(0)
    expect(ui.page.get_by_role("button", name=f"Remove the work on {the_wall.name}…")).to_have_count(0)


def test_a_wall_no_client_shows_leads_with_that_whatever_its_heartbeat_says(ui, services, the_wall, winter, two_works):
    report(services, the_wall, two_works[0].id)
    services.clients.unassign_wall(the_wall.id)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    expect(lead).to_have_attribute("data-state", "unassigned")
    # The state is said once, in the badge, and the wall is drawn as it would hang,
    # with the way to give it a Player beside it. Nothing says when, as it does of
    # a screen: neither what it reported nor what it showed last.
    expect(lead.locator(".wall-pencilled")).to_have_count(0)
    expect(lead.locator(".wall-says").get_by_role("button", name=f"Choose the Player for {the_wall.name}…")).to_have_count(1)
    expect(lead.locator(".wall-frame img")).to_have_count(1)
    expect(lead.locator(".wall-now-when")).to_have_count(0)
    expect(lead).not_to_contain_text("On now", use_inner_text=True)
    expect(card(ui, the_wall).locator(".wall-badge[data-state='unassigned']")).to_have_text(
        re.compile(r"No Player yet\s*$"), use_inner_text=True
    )
    expect(card(ui, the_wall)).not_to_contain_text("Not assigned to a screen", use_inner_text=True)
    expect(card(ui, the_wall).get_by_role("button", name=f"Choose the Player for {the_wall.name}…")).to_have_count(1)


@pytest.mark.at_a_fixed_instant(A_FIXED_NOON)
def test_a_silent_wall_says_when_it_was_last_heard_from_and_what_it_said(
    ui, services, the_wall, winter, shared_clock, wall_settings
):
    now = shared_clock()
    report_state(services, the_wall, "dark", ago=timedelta(hours=2), now=now)
    heard(wall_settings, the_wall, ago=timedelta(hours=2), now=now)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    expect(lead).to_have_attribute("data-state", "silent")
    when = lead.locator(".wall-now-when")
    expect(when).to_have_text(re.compile(r"^Not heard from since "), use_inner_text=True)
    expect(when).to_have_text(re.compile(re.escape("(2 hours ago)") + "$"), use_inner_text=True)
    expect(lead).to_contain_text("When it last reported: Its screen is off.", use_inner_text=True)


def test_a_skip_watched_through_a_minor_3_report(ui, services, the_wall, winter, two_works):
    """The watch after Skip reads the state too: a report naming the next work replaces the lead."""
    nighthawks, automat = two_works
    report_state(services, the_wall, "showing_art", nighthawks.id)
    open_walls(ui)

    step = _skip(ui, the_wall)
    assert step.ok, f"the step was answered {step.status}: {step.text()}"  # one-shot: the response's body, not the page
    said = card(ui, the_wall).locator(".wall-said")
    # Asserted rather than waited for, and on the whole card first, so a red
    # prints everything the card says, a failure beside Skip included.
    expect(card(ui, the_wall)).to_contain_text("Skipped.", use_inner_text=True)
    expect(said).to_contain_text("Skipped.", use_inner_text=True)
    report_state(services, the_wall, "showing_art", automat.id)
    expect(said).to_contain_text(f"{the_wall.name} now shows Automat.", use_inner_text=True)
    expect(card(ui, the_wall).locator(".wall-now h3")).to_have_text("Automat", use_inner_text=True)


def test_the_mat_is_chosen_from_the_cards_setup_and_handed_back_to_the_player(ui, services, the_wall, winter):
    open_walls(ui)
    setup = open_edit(ui, the_wall)
    picker = setup.get_by_label(f"Mat on {the_wall.name}", exact=True)
    expect(picker.locator("option")).to_have_text(
        [
            "Player's own choice",
            "Mat around the work",
            "Mat to the edges",
            "No mat",
        ],
        use_inner_text=True,
    )
    expect(picker).to_have_value("")
    button = setup.get_by_role("button", name=f"Set the mat on {the_wall.name}")
    said = setup.locator(".wall-said")

    picker.select_option("full")
    button.click()
    said.filter(has_text=f"Mat on {the_wall.name}: to the edges.").wait_for()
    assert services.display.get_wall(the_wall.id).mat_mode == "full"
    expect(setup, "the panel stays open after setting the mat").to_have_attribute("open")

    picker.select_option("")
    button.click()
    said.filter(has_text=f"Mat on {the_wall.name}: left to its Player.").wait_for()
    assert services.display.get_wall(the_wall.id).mat_mode is None


def test_a_chosen_mat_is_the_one_the_picker_shows(ui, services, the_wall, winter):
    services.display.set_mat_mode(the_wall.id, "none")
    open_walls(ui)
    setup = open_edit(ui, the_wall)

    expect(setup.get_by_label(f"Mat on {the_wall.name}", exact=True)).to_have_value("none")


def test_the_rotation_is_chosen_from_the_cards_setup(ui, services, the_wall, winter):
    """Minutes on the screen, seconds in the store; the facts are read back from the server's build."""
    open_walls(ui)
    setup = open_edit(ui, the_wall)
    minutes = setup.get_by_label(f"Minutes each work stays up on {the_wall.name}", exact=True)
    order = setup.get_by_label(f"Order on {the_wall.name}", exact=True)
    expect(order.locator("option")).to_have_text(["Default", "As curated", "Shuffled"], use_inner_text=True)
    expect(minutes).to_have_value("")
    expect(order).to_have_value("")
    button = setup.get_by_role("button", name=f"Set the rotation on {the_wall.name}")
    said = setup.locator(".wall-said")

    # 1.5 minutes: a value that is not whole minutes, so a lost factor of 60 or a
    # rounding to minutes shows.
    minutes.fill("1.5")
    order.select_option("false")
    button.click()
    said.filter(has_text=f"Rotation on {the_wall.name}: each work for 90 seconds, as curated.").wait_for()
    wall = services.display.get_wall(the_wall.id)
    assert (wall.rotation_interval_seconds, wall.shuffle) == (90, False)
    expect(setup.locator("dl.facts").first).to_contain_text("90 seconds", use_inner_text=True)
    expect(setup, "the panel stays open after setting the rotation").to_have_attribute("open")

    minutes.fill("")
    order.select_option("")
    button.click()
    said.filter(has_text=f"Rotation on {the_wall.name}: each work for 3 minutes,").wait_for()
    wall = services.display.get_wall(the_wall.id)
    assert (wall.rotation_interval_seconds, wall.shuffle) == (None, None)


def test_a_rotation_of_no_minutes_is_refused_in_words_and_nothing_is_sent(ui, services, the_wall, winter):
    services.display.set_playback(the_wall.id, rotation_interval_seconds=931)
    open_walls(ui)
    setup = open_edit(ui, the_wall)

    setup.get_by_label(f"Minutes each work stays up on {the_wall.name}", exact=True).fill("0")
    setup.get_by_role("button", name=f"Set the rotation on {the_wall.name}").click()

    setup.locator(".wall-said").filter(has_text="Minutes must be more than zero").wait_for()
    assert services.display.get_wall(the_wall.id).rotation_interval_seconds == 931


def test_minutes_that_are_not_a_number_are_not_read_as_the_default(ui, services, the_wall, winter):
    """A number field holding "e" reports an empty value; sent, that would reset the wall to the default."""
    services.display.set_playback(the_wall.id, rotation_interval_seconds=931)
    open_walls(ui)
    setup = open_edit(ui, the_wall)
    field = setup.get_by_label(f"Minutes each work stays up on {the_wall.name}", exact=True)

    field.fill("")
    field.press_sequentially("e")
    setup.get_by_role("button", name=f"Set the rotation on {the_wall.name}").click()

    setup.locator(".wall-said").filter(has_text="Minutes must be a number").wait_for()
    assert services.display.get_wall(the_wall.id).rotation_interval_seconds == 931


@pytest.mark.parametrize(("seconds", "shown"), [(600, "10"), (931, "15.52")])
def test_a_chosen_rotation_is_the_one_the_fields_show(ui, services, the_wall, winter, seconds, shown):
    """To two places: 931 seconds is not shown as 15.516666666666667."""
    services.display.set_playback(the_wall.id, rotation_interval_seconds=seconds, shuffle=True)
    open_walls(ui)
    setup = open_edit(ui, the_wall)
    expect(setup.get_by_label(f"Minutes each work stays up on {the_wall.name}", exact=True)).to_have_value(shown)
    expect(setup.get_by_label(f"Order on {the_wall.name}", exact=True)).to_have_value("true")


def open_setup(ui, wall):
    open_walls(ui)
    return open_edit(ui, wall)


def test_the_shapes_are_chosen_from_the_cards_setup(ui, services, the_wall, winter):
    """Both works are 4:3: landscape-and-square keeps them, portrait-and-square darkens the wall, and the panel says so."""
    setup = open_setup(ui, the_wall)
    picker = setup.get_by_label(f"Shapes on {the_wall.name}", exact=True)
    tallest = setup.get_by_label(f"Tallest on {the_wall.name}, as width:height", exact=True)
    widest = setup.get_by_label(f"Widest on {the_wall.name}, as width:height", exact=True)
    expect(picker.locator("option")).to_have_text(
        ["Any shape", "Portrait and square", "Landscape and square", "Custom"], use_inner_text=True
    )
    expect(picker).to_have_value("any")
    expect(tallest).to_have_value("")
    expect(widest).to_have_value("")
    expect(setup.locator("dl.facts").nth(1)).to_contain_text("has not said its size", use_inner_text=True)
    button = setup.get_by_role("button", name=f"Set the shapes on {the_wall.name}")
    said = setup.locator(".wall-said")

    picker.select_option("landscape")
    expect(tallest).to_have_value("1:1")
    expect(widest).to_have_value("")
    button.click()
    said.filter(has_text=f"{the_wall.name} shows nothing taller than 1:1. All 2 works in this theme are on the wall.").wait_for()
    wall = services.display.get_wall(the_wall.id)
    assert (wall.min_aspect_ratio, wall.max_aspect_ratio) == (1.0, None)

    picker.select_option("portrait")
    button.click()
    said.filter(has_text="2 are outside this wall's shapes, so the wall is dark.").wait_for()
    wall = services.display.get_wall(the_wall.id)
    assert (wall.min_aspect_ratio, wall.max_aspect_ratio) == (None, 1.0)
    expect(setup.locator("dl.facts").nth(1)).to_contain_text("nothing wider than 1:1", use_inner_text=True)
    expect(setup, "the panel stays open after setting the shapes").to_have_attribute("open")


def test_typing_a_bound_makes_the_picker_say_custom(ui, the_wall, winter):
    setup = open_setup(ui, the_wall)

    setup.get_by_label(f"Widest on {the_wall.name}, as width:height", exact=True).fill("4:5")

    expect(setup.get_by_label(f"Shapes on {the_wall.name}", exact=True)).to_have_value("custom")
    setup.get_by_label(f"Widest on {the_wall.name}, as width:height", exact=True).fill("1:1")
    expect(setup.get_by_label(f"Shapes on {the_wall.name}", exact=True)).to_have_value("portrait")


def test_setting_the_rotation_after_the_shapes_keeps_the_shapes(ui, services, the_wall, winter):
    """The two panels write one body: the second Set must send what the first one set, not the card as first drawn."""
    setup = open_setup(ui, the_wall)
    said = setup.locator(".wall-said")
    setup.get_by_label(f"Shapes on {the_wall.name}", exact=True).select_option("landscape")
    setup.get_by_role("button", name=f"Set the shapes on {the_wall.name}").click()
    said.filter(has_text="shows nothing taller than 1:1").wait_for()

    setup.get_by_label(f"Minutes each work stays up on {the_wall.name}", exact=True).fill("10")
    setup.get_by_role("button", name=f"Set the rotation on {the_wall.name}").click()
    said.filter(has_text="each work for 10 minutes").wait_for()

    wall = services.display.get_wall(the_wall.id)
    assert (wall.rotation_interval_seconds, wall.min_aspect_ratio) == (600, 1.0)


def test_a_shape_that_is_not_one_is_refused_in_the_servers_words(ui, services, the_wall, winter):
    services.display.set_playback(the_wall.id, widest="16:9")
    setup = open_setup(ui, the_wall)

    setup.get_by_label(f"Widest on {the_wall.name}, as width:height", exact=True).fill("wide")
    setup.get_by_role("button", name=f"Set the shapes on {the_wall.name}").click()

    setup.locator(".act-failure").filter(has_text="width:height").wait_for()
    assert services.display.get_wall(the_wall.id).max_aspect_ratio == pytest.approx(16 / 9)


def test_chosen_shapes_are_the_ones_the_fields_show(ui, services, the_wall, winter):
    services.display.set_playback(the_wall.id, tallest="4:5", widest="16:9")
    setup = open_setup(ui, the_wall)

    expect(setup.get_by_label(f"Shapes on {the_wall.name}", exact=True)).to_have_value("custom")
    expect(setup.get_by_label(f"Tallest on {the_wall.name}, as width:height", exact=True)).to_have_value("4:5")
    expect(setup.get_by_label(f"Widest on {the_wall.name}, as width:height", exact=True)).to_have_value("16:9")
    expect(setup.locator("dl.facts").nth(1)).to_contain_text("works from 4:5 to 16:9", use_inner_text=True)


def test_the_screens_own_shape_is_shown_beside_the_walls_as_a_hint(ui, services, the_wall, winter, two_works):
    report_with_screen(services, the_wall, two_works[0].id, width=1080, height=1920)
    setup = open_setup(ui, the_wall)

    expect(setup.locator("dl.facts").nth(1)).to_contain_text("9:16", use_inner_text=True)
    # A hint only: nothing was set from it.
    assert services.display.get_wall(the_wall.id).max_aspect_ratio is None


def test_a_wall_its_shapes_have_darkened_says_so_at_the_top_of_its_card(ui, services, the_wall, winter):
    services.display.set_playback(the_wall.id, widest="1:1")
    open_walls(ui)

    # The summary's own words: with its Player not yet reporting, the card says
    # that in the same notice, after it.
    warning = card(ui, the_wall).locator(".wall-dark .wall-dark-summary")
    expect(warning).to_have_text(
        re.compile(re.escape("2 are outside this wall's shapes, so the wall is dark.") + "$"), use_inner_text=True
    )
    # The works it cannot show open from the card's foot (the page rules of
    # 2026-10-27); they were a table in the setup disclosure.
    card(ui, the_wall).locator("button.wall-kept").click()
    reasons = ui.page.locator("dialog.panel-dialog table tbody tr")
    # Two rows, in either order, as the set they were compared as; each matched
    # whole as a pattern, so the tabs between its cells are matched as they are.
    expect(reasons).to_have_count(2)
    for title in ("Nighthawks", "Automat"):
        row = (
            f"{title}\tOutside this wall's shapes\tThis wall shows nothing wider than 1:1, and this work is 4:3. "
            "Change the wall's shapes on Walls to put it back."
        )
        expect(reasons.filter(has_text=title)).to_have_text(re.compile("^" + re.escape(row) + "$"), use_inner_text=True)


def test_a_wall_showing_works_carries_no_dark_warning(ui, the_wall, winter):
    open_walls(ui)

    # The card no longer repeats how much of the theme is on the wall when all of
    # it is (an exception stays quiet until it blocks, 2026-10-27); it says so
    # only when none of it is, and then as the dark warning.
    card(ui, the_wall).locator(".wall-controls").wait_for()
    expect(card(ui, the_wall).locator(".wall-dark")).to_have_count(0)
    expect(card(ui, the_wall).locator("button.wall-kept")).to_have_count(0)


@pytest.fixture
def with_master(service, settings, decodable_jpeg):
    """Give a work a presentation master of a size of its own, so the wall's feed carries it."""

    def _give(work, *, width, height):
        path = f"masters/{work.id}.jpg"
        decodable_jpeg(settings.art_root / path, width=width, height=height)
        service.record_rendition(
            artwork_id=work.id, kind=RenditionKind.PRESENTATION_MASTER, target_width=7680, target_height=7680, path=path
        )
        return work

    return _give


def report_with_screen(services, wall, work_id, *, width=3840, height=2160):
    """A minor 3 report that also says how big the wall's screen is (minor 2's capabilities)."""
    services.display.record_heartbeat(
        wall.id,
        {
            "reported_at": (ambient.now() - timedelta(seconds=5)).isoformat(timespec="seconds"),
            "current_work_id": work_id,
            "schema": {"major": 1, "minor": 3},
            "display_state": {"state": "showing_art", "work_id": work_id, "since": "2026-10-09T19:30:00+00:00"},
            "capabilities": {
                "screen": {"width_px": width, "height_px": height},
                "backend": "framebuffer",
                "label_modes": ["none"],
                "manifest_majors": [2, 1],
            },
        },
    )


@pytest.fixture
def small_and_large(services, the_wall, two_works, with_master):
    """Nighthawks with a small master and Automat with a large one, hung on the wall."""
    nighthawks, automat = two_works
    with_master(nighthawks, width=1000, height=700)
    with_master(automat, width=6000, height=4000)
    theme = services.display.add_theme(name="Sizes")
    for work in two_works:
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=the_wall.id)
    return theme


def test_a_work_too_small_for_the_walls_screen_says_so_under_it(ui, services, the_wall, two_works, small_and_large):
    nighthawks, _ = two_works
    report_with_screen(services, the_wall, nighthawks.id)
    open_walls(ui)

    note = card(ui, the_wall).locator(".wall-now .wall-now-small")
    expected = f"Too small for {the_wall.name}: it fills less than half of the space inside the mat. A larger scan would fix it."
    expect(note).to_have_text(expected, use_inner_text=True)


def test_a_work_large_enough_carries_no_note(ui, services, the_wall, two_works, small_and_large):
    _, automat = two_works
    report_with_screen(services, the_wall, automat.id)
    open_walls(ui)

    expect(card(ui, the_wall).locator(".wall-now h3")).to_have_text("Automat", use_inner_text=True)
    expect(card(ui, the_wall).locator(".wall-now-small")).to_have_count(0)


def test_the_theme_page_marks_a_work_too_small_for_the_wall_hanging_it(ui, services, the_wall, two_works, small_and_large):
    _, automat = two_works
    report_with_screen(services, the_wall, automat.id)
    ui.open(f"#theme/{small_and_large.id}")

    works = ui.page.locator("#view .show-works .hang li")
    small, large = works.filter(has_text="Nighthawks"), works.filter(has_text="Automat")
    expect(small.locator(".hang-why")).to_have_text(f"Too small for {the_wall.name}", use_inner_text=True)
    expect(large).to_have_count(1)
    expect(large.locator(".hang-why")).to_have_count(0)

    ui.open(f"#theme/{small_and_large.id}?arrange=order")
    tiles = ui.page.locator("#view .table-tile")
    small, large = tiles.filter(has_text="Nighthawks"), tiles.filter(has_text="Automat")
    expect(small.locator(".badge", has_text=f"too small for {the_wall.name}")).to_have_count(1)
    expect(large).to_have_count(1)
    expect(large.locator(".badge", has_text="too small")).to_have_count(0)


def test_the_walls_api_says_what_the_judgement_was_made_against(ui, services, the_wall, two_works, small_and_large):
    nighthawks, _ = two_works
    report_with_screen(services, the_wall, nighthawks.id, width=3840, height=2160)

    walls = ui.page.request.get(f"{ui.base_url}/api/walls").json()["walls"]

    wall = next(entry for entry in walls if entry["wall_id"] == the_wall.id)
    assert wall["too_small"] == [nighthawks.id]
    assert wall["sizes_judged_against"] == {"width_px": 3840, "height_px": 2160, "shape": "16:9"}
    assert wall["sizes_unjudged"] is None


# -- the state badge at the card's head (the page rules of 2026-10-27) ---------------------


def test_a_wall_showing_art_says_so_in_its_badge(ui, services, the_wall, winter, two_works):
    report(services, the_wall, two_works[0].id)
    open_walls(ui)

    badge = card(ui, the_wall).locator("header.wall-head .wall-badge")
    expect(badge).to_have_text(re.compile(r"Showing\s*$"), use_inner_text=True)
    expect(card(ui, the_wall).locator(".wall-badge[data-state='unassigned']")).to_have_count(0)


def test_an_assigned_wall_carries_no_no_player_badge_and_an_unassigned_one_does(ui, services, the_wall, winter, two_works):
    """The conditional half: "No Player" only where no Player is assigned."""
    # `the_wall` is assigned to Hall Pi by its fixture; the study is assigned to nothing.
    study = services.display.add_wall(name="Study")
    assert services.display.get_wall(the_wall.id).display_id is not None, "the fixture must assign the wall"
    report(services, the_wall, two_works[0].id)
    open_walls(ui)

    # The study's badge first: the cards paint together, so it anchors the
    # absences on the other card.
    expect(card(ui, study).locator(".wall-badge[data-state='unassigned']")).to_have_text(
        re.compile(r"No Player yet\s*$"), use_inner_text=True
    )
    expect(card(ui, study).locator(".wall-problem")).to_have_text(
        re.compile(r"^No Player shows this wall yet\."), use_inner_text=True
    )
    expect(card(ui, the_wall).locator(".wall-badge[data-state='unassigned']")).to_have_count(0)
    expect(card(ui, the_wall).locator(".wall-problem")).to_have_count(0)


def test_a_wall_no_player_shows_is_a_step_and_not_coloured_as_a_fault(ui, services, the_wall, winter, two_works, wall_settings):
    """`unassigned`'s setup flag is true (`vocabulary.json`): drawn as a step, never in a fault's colour.

    Its badge carries the contract's word and the glyph for "there is none yet",
    and the colours every badge has; a silent wall's badge, beside it, is the
    warning's. Colour is the third carrier, so the word and glyph are asserted
    first.
    """
    study = services.display.add_wall(name="Study")
    report(services, the_wall, two_works[0].id, ago=timedelta(hours=2))
    heard(wall_settings, the_wall, ago=timedelta(hours=2))
    open_walls(ui)

    setup = card(ui, study).locator(".wall-badge[data-state='unassigned']")
    silent = card(ui, the_wall).locator(".wall-badge[data-state='silent']")
    expect(setup).to_have_text(re.compile(r"^○\s*No Player yet\s*$"), use_inner_text=True)
    expect(setup).to_have_class(re.compile(r"\bwall-badge-setup\b"))
    expect(silent).to_have_text(re.compile(r"^▲\s*Not reporting\s*$"), use_inner_text=True)
    colour = "(node) => getComputedStyle(node).color"
    plain = ui.page.evaluate(
        "() => { const b = document.createElement('span'); b.className = 'badge'; document.body.append(b);"
        " const c = getComputedStyle(b).color; b.remove(); return c; }"
    )
    assert setup.evaluate(colour) == plain, "a setup step's badge is coloured, as a fault's is"
    assert silent.evaluate(colour) != plain, "the fault beside it is not coloured, so this compares nothing"


def test_a_state_with_no_word_is_said_as_not_known_in_the_badge(ui, services, the_wall, winter):
    """A state from a later minor: the server reads it as unreachable, and the badge says its word, never blank."""
    report_state(services, the_wall, "dimmed")
    open_walls(ui)

    badge = card(ui, the_wall).locator("header.wall-head .wall-badge")
    expect(badge).to_have_text(re.compile(r"^\?\s*Not known\s*$"), use_inner_text=True)


# -- the keyboard ------------------------------------------------------------------------


def _tab_to(ui, name, limit=60):
    """Press Tab until the focused element's accessible name is `name`; fail past `limit`."""
    for _ in range(limit):
        ui.page.keyboard.press("Tab")
        label = ui.page.evaluate(
            "() => { const n = document.activeElement;"
            " return n && (n.getAttribute('aria-label') || n.textContent || '').trim(); }"
        )
        if label == name:
            return
    raise AssertionError(f"Tab never reached {name!r}")


@pytest.mark.parametrize(
    ("opener", "safe"),
    [("Remove the work on {wall}…", "Cancel"), ("Scene…", "Close")],
)
def test_each_dialog_opens_from_the_keyboard_starts_safe_and_closes_with_escape(
    ui, services, the_wall, winter, two_works, opener, safe
):
    nighthawks, _ = two_works
    report(services, the_wall, nighthawks.id)
    before = services.display.published_manifest_v2(the_wall.id)
    open_walls(ui)

    _tab_to(ui, opener.format(wall=the_wall.name))
    ui.page.keyboard.press("Enter")
    dialog = ui.page.locator("dialog.panel-dialog[open]")
    dialog.wait_for()
    # Wider than a confirmation's 32rem: it holds a choice or a list (`app.css`).
    assert dialog.evaluate("(node) => getComputedStyle(node).maxWidth") == "640px"
    # Focus starts on the answer that changes nothing, as `confirm.js`'s does.
    assert ui.page.evaluate("() => document.activeElement.textContent.trim()") == safe
    ui.page.keyboard.press("Escape")
    ui.page.locator("dialog.panel-dialog").wait_for(state="detached")

    assert services.display.published_manifest_v2(the_wall.id) == before
    assert services.display.excluded_works() == []
    assert services.display.scene_draft() is None


def test_the_pages_facts_count_the_walls_and_those_showing_art(ui, services, the_wall, winter, two_works):
    """The one line under the page's name (the page rules of 2026-10-27), counted
    from each wall's display state: two walls, one of them showing art."""
    services.display.add_wall(name="Study")
    report(services, the_wall, two_works[0].id)
    open_walls(ui)

    expect(ui.page.locator("#view .page-facts")).to_have_text("2 walls · 1 showing art now", use_inner_text=True)
