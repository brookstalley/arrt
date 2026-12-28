"""Walls with the screen off, and what comes next.

`ia-proposal.md` § Walls, ruling 3 of 2026-10-11: with the screen off, Walls shows
the last-shown work, large, and the next three from the wall's schedule. Ruling 1:
port names only with `?debug`. And the screen being off is said once, in words.

**The record is real.** Each test reports the wall's screen through
`record_heartbeat`, the path a Player's POST takes, so the last-shown work is the
server's log of showings (`programming/showings.py`) and the next three are the
schedule hanging a theme published.
"""

import json
import re
from datetime import timedelta

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from hang_sheet import hang_button
from playwright.sync_api import expect

from arrt import clock as ambient
from arrt.persistence.records import MatMethod, RenditionKind
from arrt.programming.manifest import heartbeat

#: Each work's slot: long enough that no test crosses one while it runs.
SLOT = 900


@pytest.fixture
def hall(services):
    hall = services.clients.add_client(name="Hall Pi")
    # A Player reports only with a token, and the server's state for one with
    # none is "No token yet" whatever its report says (`player_state.py`).
    services.access.issue(hall.id)
    return hall


@pytest.fixture
def the_wall(services, hall):
    wall = services.display.survey_walls()[0].wall
    services.clients.assign_wall(wall.id, client_id=hall.id, output="hdmi-a-1")
    return services.display.get_wall(wall.id)


@pytest.fixture
def works(work_with_an_image, service, settings, decodable_jpeg):
    """Four works that reach a wall, so the next three are three different works."""
    made = []
    for title in ("Nighthawks", "Automat", "Gas", "Chop Suey"):
        artwork = work_with_an_image(title=title)
        service.record_mat_color(artwork_id=artwork.id, hex_rgb="#27285b", method=MatMethod.VISION_MODEL)
        presented = f"presentation/{artwork.id}.jpg"
        decodable_jpeg(settings.art_root / presented, width=400, height=300)
        service.record_rendition(
            artwork_id=artwork.id, kind=RenditionKind.PRESENTATION_MASTER, target_width=7680, target_height=7680, path=presented
        )
        made.append(artwork)
    return made


@pytest.fixture
def hopper(services, the_wall, works):
    """The four, in order, hung on the wall."""
    theme = services.display.add_theme(name="Hopper")
    for position, work in enumerate(works):
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    services.display.set_playback(the_wall.id, rotation_interval_seconds=SLOT, shuffle=False)
    services.display.activate_theme(theme.id, wall_id=the_wall.id)
    return theme


def report_state(services, wall, state, work_id=None, *, since, at=None):
    """What a minor 3 Player says its wall's screen is doing."""
    at = at or ambient.now()
    services.display.record_heartbeat(
        wall.id,
        {
            "reported_at": at.isoformat(timespec="seconds"),
            "schema": {"major": 1, "minor": 3},
            "display_state": {"state": state, "work_id": work_id, "since": since.isoformat(timespec="seconds")},
        },
    )


def received(settings, wall, at):
    """Set the wall's kept report as received `at`: the instant the server ages a report by."""
    path = settings.heartbeat_path(wall.id)
    kept = json.loads(path.read_text(encoding="utf-8"))
    assert heartbeat.RECEIVED_AT_KEY in kept, "the kept report names no receipt, so this would age nothing"
    path.write_text(json.dumps({**kept, heartbeat.RECEIVED_AT_KEY: at.isoformat()}), encoding="utf-8")


def screen_off_on(services, hall):
    """The client reports nothing plugged into the wall's output: what made the walk read "off" twice."""
    services.clients.record_heartbeat(
        hall.id,
        {
            "reported_at": ambient.now().isoformat(timespec="seconds"),
            "outputs": [{"name": "hdmi-a-1", "kind": "framebuffer", "connected": False, "screen": None}],
            "label_outputs": [{"name": "epd-0", "kind": "epaper", "connected": True, "size": [800, 480]}],
        },
    )


@pytest.fixture
def went_dark(services, the_wall, hopper, works, hall):
    """Automat was up, then the screen went off."""
    now = ambient.now()
    automat = works[1]
    report_state(services, the_wall, "showing_art", automat.id, since=now - timedelta(minutes=10), at=now - timedelta(minutes=2))
    report_state(services, the_wall, "dark", since=now - timedelta(minutes=1), at=now)
    screen_off_on(services, hall)
    return automat


def card(ui, wall):
    return ui.page.locator(f"section.wall[data-wall='{wall.id}']")


def setup_line(ui, wall, kind):
    """A line of the wall's Edit… dialog, opened first: which Player and screen
    show it, and which label captions it, moved off the card by ruling 4 of
    2026-10-27."""
    if not ui.page.locator("dialog.panel-dialog[open]").count():  # one-shot: open it only if a line before opened none
        card(ui, wall).get_by_role("button", name=f"Edit {wall.name}…").click()
    dialog = ui.page.locator("dialog.panel-dialog")
    dialog.wait_for()
    return dialog.locator(kind)


def open_walls(ui, *, debug=False):
    ui.open(f"{'?debug' if debug else ''}#walls")
    ui.page.wait_for_selector("section.wall .wall-controls")


def test_with_the_screen_off_the_card_shows_the_last_shown_work_large(ui, the_wall, went_dark):
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    last = lead.locator("figure.wall-last")
    last.wait_for()
    # "Screen off" is the card's badge; the lead says since when (ruling 6 of
    # 2026-10-27, which also dims the work: it is not on the wall now).
    expect(lead.locator(".wall-now-state")).to_have_text(re.compile(r"^Off since "), use_inner_text=True)
    expect(lead).to_have_attribute("class", re.compile(re.escape("wall-dim")))
    expect(last.locator(".wall-now-when")).to_have_text(re.compile(r"^Last on the wall, until "), use_inner_text=True)
    expect(last.get_by_alt_text("Automat")).to_have_count(1)
    expect(last.get_by_role("link", name="Automat")).to_have_attribute(
        "href", re.compile("^" + re.escape(f"#work/{went_dark.id}"))
    )
    expect(last.locator("img")).to_have_attribute("src", re.compile(re.escape("size=large")))


def test_a_wall_that_has_shown_nothing_leads_with_the_next_work_dimmed(ui, services, the_wall, hopper):
    """Ruling 6 of 2026-10-27: with nothing logged, the work that comes on when the
    screen does. Renamed from *…leads with its state alone*, which the ruling replaced."""
    upcoming = services.display.get_wall_view(the_wall.id).upcoming
    assert upcoming, "the fixture must schedule works, or there is no next work to lead with"
    report_state(services, the_wall, "dark", since=ambient.now() - timedelta(minutes=1))
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    lead.wait_for()
    expect(lead.locator(".wall-now-state")).to_have_text(re.compile(r"^Off since "), use_inner_text=True)
    figure = lead.locator("figure.wall-last")
    expect(figure.locator(".wall-now-when")).to_have_text(re.compile(r"^Next, when the screen comes on"), use_inner_text=True)
    expect(figure.locator("a")).to_have_attribute("href", re.compile("^" + re.escape(f"#work/{upcoming[0].work_id}")))
    # The row under it starts at the second, so the first is not drawn twice:
    # neither its link nor its picture, the two places the row names a work.
    # (This read the row's markup once, and markup has no retrying form.)
    nxt = card(ui, the_wall).locator(".wall-next")
    expect(nxt.locator("h3")).to_have_text("Then", use_inner_text=True)
    expect(nxt.locator(f"[href*='{upcoming[0].work_id}'], [src*='{upcoming[0].work_id}']")).to_have_count(0)


def test_a_next_work_that_cannot_be_read_leads_nothing_and_stays_in_the_row(ui, services, the_wall, hopper):
    """The lead and the row decide together which work the lead drew: one that
    could not be read is not drawn, so the row keeps it with its failure."""
    upcoming = services.display.get_wall_view(the_wall.id).upcoming
    first = upcoming[0].work_id
    assert len({slot.work_id for slot in upcoming[:3]}) > 1, "the row must hold another work"
    report_state(services, the_wall, "dark", since=ambient.now() - timedelta(minutes=1))
    ui.page.route(f"**/api/works/{first}", lambda route: route.fulfill(status=500, json={"error": "the catalogue is busy"}))
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    lead.wait_for()
    expect(lead.locator(".wall-now-state")).to_have_text(re.compile(r"^Off since "), use_inner_text=True)
    expect(lead.locator("figure")).to_have_count(0)
    nxt = card(ui, the_wall).locator(".wall-next")
    expect(nxt.locator("h3")).to_have_text("Up next", use_inner_text=True)
    expect(nxt.locator("li").first).to_have_text(re.compile(r"^A work that could not be read"), use_inner_text=True)


def test_a_dark_wall_with_nothing_scheduled_leads_with_its_state_alone(ui, services, the_wall):
    report_state(services, the_wall, "dark", since=ambient.now() - timedelta(minutes=1))
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    lead.wait_for()
    expect(lead.locator(".wall-now-state")).to_have_text(re.compile(r"^Off since "), use_inner_text=True)
    expect(lead.locator("figure")).to_have_count(0)


def test_the_screen_being_off_is_said_once(ui, the_wall, went_dark):
    open_walls(ui)
    card(ui, the_wall).locator("figure.wall-last").wait_for()

    # Once, in the badge (ruling 6 of 2026-10-27 put the state there): the
    # card's words hold "screen off" exactly once, in any case.
    exactly_once = re.compile(r"^(?:(?!screen off).)*screen off(?:(?!screen off).)*$", re.IGNORECASE | re.DOTALL)
    expect(card(ui, the_wall)).to_have_text(exactly_once, use_inner_text=True)
    expect(card(ui, the_wall)).not_to_contain_text("screen is off", use_inner_text=True)
    expect(card(ui, the_wall)).not_to_contain_text("no screen is detected", use_inner_text=True)
    expect(setup_line(ui, the_wall, ".wall-client")).to_have_text("Assigned to Hall Pi", use_inner_text=True)


def test_no_port_is_named_without_debug(ui, services, the_wall, went_dark, hall):
    services.clients.add_label(the_wall.id, client_id=hall.id, output="epd-0")
    open_walls(ui)
    card(ui, the_wall).locator("figure.wall-last").wait_for()

    expect(card(ui, the_wall)).not_to_contain_text("hdmi-a-1", use_inner_text=True)
    expect(card(ui, the_wall)).not_to_contain_text("epd-0", use_inner_text=True)
    expect(setup_line(ui, the_wall, ".wall-labels")).to_have_text(
        re.compile("^" + re.escape("Captioned by a label on Hall Pi.")), use_inner_text=True
    )


def test_debug_names_the_ports(ui, services, the_wall, went_dark, hall):
    services.clients.add_label(the_wall.id, client_id=hall.id, output="epd-0")
    open_walls(ui, debug=True)
    card(ui, the_wall).locator("figure.wall-last").wait_for()

    expect(setup_line(ui, the_wall, ".wall-client")).to_have_text("Assigned to Hall Pi on hdmi-a-1", use_inner_text=True)
    expect(setup_line(ui, the_wall, ".wall-labels")).to_have_text(
        re.compile("^" + re.escape("Captioned by epd-0 on Hall Pi.")), use_inner_text=True
    )


def test_the_next_three_are_the_schedules_next_three(ui, services, the_wall, hopper, went_dark):
    upcoming = services.display.get_wall_view(the_wall.id).upcoming
    open_walls(ui)

    nxt = card(ui, the_wall).locator(".wall-next")
    nxt.locator("li").first.wait_for()
    links = nxt.locator("li a")
    expect(links).to_have_count(3)
    # Each link's second path segment, up to any query, is the slot's work:
    # what `href.split("/")[1].split("?")[0]` read, as a pattern per link.
    for at, slot in enumerate(upcoming):
        expect(links.nth(at)).to_have_attribute("href", re.compile(r"^[^/]*/" + re.escape(slot.work_id) + r"(\?[^/]*)?(/|$)"))
    expect(nxt.locator(".wall-next-when")).to_have_text([re.compile(r"^From ")] * 3, use_inner_text=True)


def test_a_wall_with_no_feed_says_nothing_is_next(ui, the_wall):
    open_walls(ui)

    # The card is drawn (its controls are what `open_walls` waited for), and
    # its Next is there and empty, rather than missing because nothing drew.
    expect(card(ui, the_wall).locator(".wall-controls")).to_have_count(1)
    expect(card(ui, the_wall).locator(".wall-next")).to_have_count(1)
    expect(card(ui, the_wall).locator(".wall-next")).to_be_hidden()
    expect(card(ui, the_wall).locator(".wall-next li")).to_have_count(0)


def test_history_is_a_link_and_hanging_is_a_control(ui, the_wall, went_dark):
    """Hanging something else is an act, drawn as one with a border; History is a
    link with none, in the wall's last line."""
    open_walls(ui)
    history = card(ui, the_wall).locator("footer.wall-foot").get_by_role("link", name=f"History of {the_wall.name}")
    hangs = hang_button(ui, the_wall.name)

    expect(history).not_to_have_attribute("class", re.compile(re.escape("action")))

    def border(locator):
        return locator.evaluate("node => getComputedStyle(node).borderTopStyle")

    assert border(hangs) == "solid"
    assert border(history) == "none"


def test_a_wall_no_screen_shows_leads_with_what_it_would_show_and_not_with_what_it_showed(
    ui, services, the_wall, works, went_dark
):
    """The work its schedule has up now, as it would hang; never "Last shown", which was a screen it has no more."""
    services.clients.unassign_wall(the_wall.id)
    up_now = services.display.get_wall_view(the_wall.id).scheduled
    [title] = [work.title for work in works if work.id == up_now.work_id]
    assert title != went_dark.title, "the work it showed last must differ from the one it would show"
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    expect(lead).to_have_attribute("data-state", "unassigned")
    expect(lead.locator("figure").get_by_role("link", name=title)).to_have_count(1)
    expect(lead.get_by_role("button", name=f"Choose the Player for {the_wall.name}…")).to_have_count(1)
    expect(lead.locator(".wall-pencilled")).to_have_count(0)
    expect(lead).not_to_contain_text("Last shown", use_inner_text=True)


@pytest.mark.parametrize(("state", "words"), [("in_use", "Somebody is using the screen"), ("unreachable", "Not known")])
def test_a_screen_showing_nothing_of_ours_leads_with_the_last_shown_work(ui, services, the_wall, hopper, works, state, words):
    """Not only off: in use, or not known, the work last up is still the best picture of the room."""
    now = ambient.now()
    report_state(services, the_wall, "showing_art", works[2].id, since=now - timedelta(minutes=10), at=now - timedelta(minutes=2))
    report_state(services, the_wall, state, since=now - timedelta(minutes=1), at=now)
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    lead.locator("figure.wall-last").wait_for()
    expect(lead.locator(".wall-now-state")).to_have_text(words, use_inner_text=True)
    expect(lead.locator("figure.wall-last").get_by_role("link", name="Gas")).to_have_count(1)


def test_a_silent_wall_whose_last_report_named_no_work_leads_with_the_last_shown_work(
    ui, services, settings, the_wall, hopper, works
):
    """Its last report said the screen was off and arrived ten minutes ago: silent, and the work before that still leads.

    A report is aged by when the server received it, not by the time the
    Player wrote in it, so the kept report's receipt is what is set back here.
    """
    now = ambient.now()
    report_state(
        services, the_wall, "showing_art", works[3].id, since=now - timedelta(minutes=30), at=now - timedelta(minutes=20)
    )
    report_state(services, the_wall, "dark", since=now - timedelta(minutes=15), at=now - timedelta(minutes=10))
    received(settings, the_wall, now - timedelta(minutes=10))
    open_walls(ui)

    lead = card(ui, the_wall).locator(".wall-now")
    lead.locator("figure.wall-last").wait_for()
    expect(lead).to_have_attribute("data-state", "silent")
    expect(lead.locator("figure.wall-last").get_by_role("link", name="Chop Suey")).to_have_count(1)
    expect(lead.locator("figure.wall-last .wall-now-when")).to_have_text(
        re.compile(r"^Last on the wall, until "), use_inner_text=True
    )


def test_a_wall_whose_report_cannot_be_read_says_when_its_last_work_was_last_seen(
    ui, services, settings, the_wall, hopper, works
):
    """A showing with no end yet, and nothing readable about the screen: "last seen", not "until"."""
    now = ambient.now()
    report_state(services, the_wall, "showing_art", works[0].id, since=now - timedelta(minutes=5), at=now - timedelta(minutes=1))
    (settings.art_root / f"display-heartbeat-{the_wall.id}.json").write_text("{not json", encoding="utf-8")
    open_walls(ui)

    last = card(ui, the_wall).locator(".wall-now figure.wall-last")
    last.wait_for()
    expect(last.locator(".wall-now-when")).to_have_text(re.compile(r"^Last seen on the wall "), use_inner_text=True)
    expect(last.get_by_role("link", name="Nighthawks")).to_have_count(1)


def test_a_last_shown_work_that_cannot_be_read_is_said_to_be_one(ui, the_wall, went_dark):
    ui.serve(f"**/api/works/{went_dark.id}", (503, {"error": "the library is busy"}))
    open_walls(ui)

    last = card(ui, the_wall).locator(".wall-now .wall-last")
    last.wait_for()
    expect(last).to_contain_text("last showed a work that could not be read — the library is busy", use_inner_text=True)


def test_a_next_work_that_cannot_be_read_is_said_in_its_place(ui, services, the_wall, went_dark):
    first = services.display.get_wall_view(the_wall.id).upcoming[0]
    ui.serve(f"**/api/works/{first.work_id}", (503, {"error": "the library is busy"}))
    open_walls(ui)

    nxt = card(ui, the_wall).locator(".wall-next li")
    nxt.first.wait_for()
    expect(nxt).to_have_count(3)
    expect(nxt.first).to_have_text(
        re.compile("^" + re.escape("A work that could not be read — the library is busy")), use_inner_text=True
    )


def test_after_a_skip_next_is_redrawn_from_the_new_schedule(ui, services, the_wall, hopper, works):
    """The watch replaces the lead and Next together, so Next never names the work now up."""
    now = ambient.now()
    report_state(services, the_wall, "showing_art", works[0].id, since=now - timedelta(minutes=1), at=now)
    open_walls(ui)
    nxt = card(ui, the_wall).locator(".wall-next li a")
    nxt.first.wait_for()
    before = nxt.all_inner_texts()  # one-shot: Next as first drawn, which the skip must change

    # The step's answer is waited for by itself, so a red here says which link
    # broke: no POST at all is the click lost, an answer that is not ok
    # is the server refusing, and an ok answer with no "Skipped." below is the
    # card. 1,478 loaded runs on the pool did not reproduce it.
    def is_the_step(response):
        return response.request.method == "POST" and response.url.endswith(f"/api/walls/{the_wall.id}/next")

    with ui.page.expect_response(is_the_step) as answered:
        ui.page.get_by_role("button", name=f"Skip the work on {the_wall.name}").click()
    step = answered.value
    assert step.ok, f"the step was answered {step.status}: {step.text()}"  # one-shot: the response's body, not the page
    said = card(ui, the_wall).locator(".wall-said")
    # Asserted rather than waited for, and on the whole card first, so a red
    # prints everything the card says, a failure beside Skip included.
    expect(card(ui, the_wall)).to_contain_text("Skipped.", use_inner_text=True)
    expect(said).to_contain_text("Skipped.", use_inner_text=True)
    up = services.display.get_wall_view(the_wall.id).upcoming
    titles = {work.id: work.title for work in works}
    redrawn = [titles[slot.work_id] for slot in up]
    assert redrawn != before, "the skip left Next as it was, so a redraw could not be seen"
    report_state(services, the_wall, "showing_art", works[1].id, since=ambient.now())
    # As long as any assertion here waits: the watch asks every two seconds and
    # goes on for minutes, so ten seconds was a bound on the runner, not the claim.
    expect(said).to_contain_text(f"{the_wall.name} now shows Automat.", use_inner_text=True)

    # Read once, at the notice, and not retried: the claim is that Next is
    # replaced with the lead, in the same turn, so a list that caught up a
    # moment later must fail here. The watch writes both before the notice.
    after = nxt.all_inner_texts()  # one-shot: read at the notice, since the claim is that Next changed with it
    assert after == redrawn
