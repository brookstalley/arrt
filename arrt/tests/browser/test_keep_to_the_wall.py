"""Keep, followed from the press to its end, and from there to the wall, in a real browser.

A Keep answers at once and is found behind the page. What is held here is that the place
it was pressed says plainly which end it came to, whoever is looking and whether or not
they stayed: it is theirs, and can be hung with one press that one more undoes; it waits
in New arrivals, and why; or nothing was found, and what can be done. The search is the
test's own (`Finding`); the work, the walls and the hanging are the real server's.
"""

import json
import re
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakeRegistry
from hang_sheet import hung_words, the_walls, wall_to_press
from payloads import a_candidate, a_card, a_finds_answer, a_run, a_run_view, an_instance, an_offered_work
from pictures import a_jpeg, on_a_page
from playwright.sync_api import expect
from wall_page import LANDSCAPE, PORTRAIT, report

from arrt.library.registry import ItemId, RegistryCreator, RegistryText, RegistryWork

QID = "Q45585"
OFFERED = {"qid": QID, "title": "Sunset", "state": "image_found", "in_review": None}

#: Longer than the first few askings, which are what every end here takes.
ASKED = 15_000

DRAWN = """
  const { keepControl } = await import("/static/core/keeping.js");
  const { el } = await import("/static/core/render.js");
  return given.map((offered) => el("section", { class: "offered" }, [
    el("h2", { text: offered.title }), keepControl(offered),
  ]));
"""

#: The same works as pictures in rows, with a Keep under each.
HUNG = """
  const { keepControl } = await import("/static/core/keeping.js");
  const { hang } = await import("/static/core/hang.js");
  return [hang(given, { name: "Offered", height: 10, act: (work) => keepControl(work) })];
"""


@pytest.fixture
def registry():
    maker = RegistryCreator(qid=ItemId("Q5582"), name=RegistryText("Vincent van Gogh"))
    return FakeRegistry(works={QID: RegistryWork(qid=ItemId(QID), title=RegistryText("Sunset"), sitelinks=9, creators=(maker,))})


@pytest.fixture
def the_wall(services, a_player_shows):
    wall = services.display.survey_walls()[0].wall
    a_player_shows(wall.id)
    return services.display.get_wall(wall.id)


@pytest.fixture
def winter(services, the_wall, shown):
    """A theme hanging on the wall, which is what a hang there takes the place of."""
    theme = services.display.add_theme(name="Winter")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=shown("Snow").id)
    services.display.activate_theme(theme.id, wall_id=the_wall.id)
    return theme


class Finding:
    """The Get a Keep starts, and how it goes: `is_now` says what the next asking hears."""

    def __init__(self, ui, qid=QID):
        self.ui, self.qid = ui, qid
        self.kept: list[dict] = []
        self.looked_again: list[dict] = []
        self.asked = 0
        self.view: dict | tuple = {}
        #: What one run answers where it is not `view`, by its id.
        self.of: dict[str, dict] = {}
        self.is_now()
        ui.page.route("**/api/gets", self._get)
        ui.page.route("**/api/runs/resolve", self._again)
        ui.page.route(re.compile(r"/api/runs/run-\d$"), self._run)

    def is_now(self, *, over=False, **work):
        """What is known of the work now; nothing said is that it is still being looked for."""
        found = {"work_id": f"c-{self.qid}", "wikidata_qid": self.qid, "title": "Sunset", "keep": True}
        looking = {"resolution_status": "pending"}
        candidate = a_candidate(**{**found, **looking, **work})
        self.view = a_run_view(a_run(is_terminal=over, status="complete" if over else "resolving_images"), [candidate])

    def found(self, work):
        self.is_now(over=True, resolution_status="resolved", verdict="accepted", artwork_id=work.id)

    def _json(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def _get(self, route):
        self.kept.append(json.loads(route.request.post_data))
        self._json(route, {"run": {"run_id": "run-1"}, "skipped": []})

    def _again(self, route):
        self.looked_again.append(json.loads(route.request.post_data))
        self._json(route, a_run(run_id="run-2", kind="resolve").model_dump(mode="json"))

    def _run(self, route):
        self.asked += 1
        view = self.of.get(route.request.url.rpartition("/")[2], self.view)
        status, body = view if isinstance(view, tuple) else (200, view)
        self._json(route, body, status)


def keep_button(ui, title="Sunset"):
    return ui.page.locator("section.offered", has_text=title).locator(".keep button").first


def status(ui):
    return ui.page.locator(".keep-status").first


def the_offer(ui):
    return ui.page.locator(".offer")


def heard(ui) -> None:
    """Remember what the Keep's region is given, each time it is given anything: the same words again count again."""
    status(ui).evaluate("""(node) => {
      window.heard = [];
      new MutationObserver((given) => {
        for (const { addedNodes } of given) {
          if (addedNodes.length) window.heard.push([...addedNodes].map((one) => one.textContent).join(""));
        }
      }).observe(node, { childList: true });
    }""")


def the_server_says(ui, **facts):
    """Wikidata's page of the work, as the server answers it with these facts changed."""
    page = ui.page.request.get(f"{ui.base_url}/api/registry/works/{QID}").json()
    ui.serve(f"**/api/registry/works/{QID}", {**page, **facts})


def hang_it(ui):
    return the_offer(ui).get_by_role("button", name=re.compile("^Hang .* on "))


def hung_on(services, wall):
    theme = services.display.hanging_on(wall.id)
    return services.display.theme_work_ids(theme.id) if theme else []


def keep_until_offered(ui, finding, work, *, script=DRAWN, offered=(OFFERED,)):
    finding.found(work)
    on_a_page(ui, script, list(offered))
    ui.page.get_by_role("button", name="Keep Sunset", exact=True).click()
    expect(the_offer(ui)).to_be_visible(timeout=ASKED)


# -- it is yours --------------------------------------------------------------------------


def test_a_keep_that_ends_well_says_it_is_yours_and_shows_it_on_a_wall(ui, shown, the_wall, winter):
    """The wall is drawn as Walls draws it, with the work in its frame and what hangs there now beside it."""
    work, finding = shown(), Finding(ui)
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()
    expect(status(ui)).to_contain_text("Keeping it.")
    expect(the_offer(ui)).to_have_count(0)

    finding.found(work)

    expect(keep_button(ui)).to_have_text("Kept", timeout=ASKED)
    expect(status(ui)).to_contain_text("It's yours.")
    expect(status(ui).get_by_role("link", name="It's yours.")).to_have_attribute("href", re.compile(f"^#work/{work.id}"))
    offer = the_offer(ui)
    expect(offer.locator(".wall-now .wall-frame img")).to_have_attribute("src", re.compile(f"/api/works/{work.id}/thumbnail"))
    expect(offer.locator(".wall-mat")).to_be_visible()
    expect(offer).to_contain_text(f"On {the_wall.name}")
    expect(offer).to_contain_text("Hanging there now: Winter.")
    # One thing to do, and nothing hung until it is done.
    expect(offer.get_by_role("button")).to_have_count(1)
    assert finding.kept == [{"qids": [QID], "keep": True}]


def test_one_press_hangs_it_and_one_more_puts_back_what_was_there(ui, services, shown, the_wall, winter):
    work = shown()
    keep_until_offered(ui, Finding(ui), work)

    hang_it(ui).click()

    said = the_offer(ui).get_by_role("status").first
    expect(said).to_have_text(hung_words("Sunset", the_wall.name), use_inner_text=True)
    expect(said).to_contain_text("The wall changes when its Player next reports")
    assert hung_on(services, the_wall) == [work.id]

    the_offer(ui).get_by_role("button", name=f"Put Winter back on {the_wall.name}").click()

    expect(said).to_have_text(hung_words("Winter", the_wall.name), use_inner_text=True)
    assert services.display.hanging_on(the_wall.id).id == winter.id
    # As it was offered, and over what the wall holds again.
    expect(hang_it(ui)).to_be_visible()
    expect(the_offer(ui)).to_contain_text("Hanging there now: Winter.")


#: The pictures with nothing after them and a page before, so *Hang it* can stand at the foot of the window.
AT_THE_FOOT = """
  const { keepControl } = await import("/static/core/keeping.js");
  const { el } = await import("/static/core/render.js");
  const room = () => el("div", { style: "height: 1500px" });
  const offers = given.map((offered) => el("section", { class: "offered" }, [
    el("h2", { text: offered.title }), keepControl(offered),
  ]));
  return [room(), ...offers, room()];
"""


def test_on_a_phone_what_was_hung_is_said_clear_of_the_bar(ui_in_a_hand, shown, the_wall, winter):
    """The sentence is longer than the button it replaces, and pushes the way back down behind the bar."""
    ui = ui_in_a_hand
    keep_until_offered(ui, Finding(ui), shown(), script=AT_THE_FOOT)
    foot = "document.querySelector('.front').getBoundingClientRect().top"
    hang_it(ui).evaluate(f"(node) => window.scrollBy(0, node.getBoundingClientRect().bottom - {foot} + 2)")

    hang_it(ui).tap()

    back = the_offer(ui).get_by_role("button", name=f"Put Winter back on {the_wall.name}")
    expect(back).to_be_visible()
    ui.page.wait_for_function(
        f"() => [...document.querySelectorAll('.offer :is(.hung-said, .hung-acts)')]"
        f".every((node) => node.textContent && node.getBoundingClientRect().bottom <= {foot})"
    )


def test_where_nothing_hung_one_more_press_takes_it_down(ui, services, shown, the_wall):
    work = shown()
    keep_until_offered(ui, Finding(ui), work)
    expect(the_offer(ui)).to_contain_text("Nothing hangs there now.")
    hang_it(ui).click()

    the_offer(ui).get_by_role("button", name=f"Take Sunset down from {the_wall.name}").click()

    said = the_offer(ui).get_by_role("status").first
    expect(said).to_contain_text(f"Nothing hangs on {the_wall.name} now.")
    assert services.display.hanging_on(the_wall.id) is None
    expect(hang_it(ui)).to_be_visible()


@pytest.mark.parametrize("by", ["two quick presses", "a key held down"])
def test_a_press_made_twice_hangs_it_once(ui, services, shown, the_wall, winter, by):
    """The way back takes the place of the press, so the second of a double press would take it down again."""
    work = shown()
    keep_until_offered(ui, Finding(ui), work)
    button = hang_it(ui)
    back = the_offer(ui).get_by_role("button", name=re.compile("^Put Winter back"))

    if by == "a key held down":
        button.focus()
        ui.page.keyboard.down("Enter")
        expect(back).to_be_focused()
        asked = len(ui.requests_matching("/api/walls"))
        ui.page.keyboard.down("Enter")
        ui.page.keyboard.up("Enter")
    else:
        button.click()
        expect(back).to_be_visible()
        back.hover()
        asked = len(ui.requests_matching("/api/walls"))
        # The second click of a double one, which the browser counts, whatever it lands on.
        ui.page.mouse.down(click_count=2)
        ui.page.mouse.up(click_count=2)

    # The server is asked nothing by the second: a hang begins by asking what hangs there, in the press.
    ui.page.evaluate("() => fetch('/api/health').then((answer) => answer.ok)")
    assert len(ui.requests_matching("/api/walls")) == asked
    expect(back).to_be_visible()
    assert hung_on(services, the_wall) == [work.id]


def test_it_is_heard_and_takes_no_focus_and_the_keyboard_does_all_of_it(ui, services, shown, the_wall, winter):
    """The Keep keeps the keyboard; what became of it is said in the region the page already had; and
    *Hang it* is the next thing along, whose place the way back takes with the keyboard on it."""
    work, finding = shown(), Finding(ui)
    on_a_page(ui, DRAWN, [OFFERED])
    status(ui).evaluate("(node) => { window.region = node; }")
    keep_button(ui).focus()
    ui.page.keyboard.press("Enter")
    expect(keep_button(ui)).to_have_text("Keeping")
    finding.found(work)

    expect(the_offer(ui)).to_be_visible(timeout=ASKED)
    expect(keep_button(ui)).to_be_focused()
    expect(status(ui)).to_have_text(f"It's yours. It can be hung on {the_wall.name}, just after this.")
    assert status(ui).evaluate("(node) => node === window.region && node.getAttribute('aria-live') === 'polite'")
    expect(ui.page.get_by_role("region", name="Hang Sunset")).to_have_count(1)

    ui.page.keyboard.press("Tab")  # the way to the work, in the sentence
    ui.page.keyboard.press("Tab")
    expect(hang_it(ui)).to_be_focused()
    ui.page.keyboard.press("Enter")
    back = the_offer(ui).get_by_role("button", name=f"Put Winter back on {the_wall.name}")
    expect(back).to_be_focused()
    assert hung_on(services, the_wall) == [work.id]
    ui.page.keyboard.press("Enter")
    expect(hang_it(ui)).to_be_focused()
    assert services.display.hanging_on(the_wall.id).id == winter.id


@pytest.mark.parametrize("house", ["no wall", "no screen"])
def test_with_nowhere_anybody_would_see_it_nothing_is_offered(ui, services, shown, house):
    wall = services.display.survey_walls()[0].wall
    if house == "no wall":
        services.display.delete_wall(wall.id)
    work, finding = shown(), Finding(ui)
    finding.found(work)
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()

    expect(status(ui)).to_have_text("It's yours.", timeout=ASKED)
    # The walls have been read, which is all an offer waits for.
    ui.page.wait_for_function("() => performance.getEntriesByType('resource').some((read) => read.name.endsWith('/api/clients'))")
    ui.page.evaluate("() => fetch('/api/health').then((answer) => answer.ok)")
    expect(the_offer(ui)).to_have_count(0)
    expect(status(ui).get_by_role("link")).to_have_attribute("href", re.compile(f"^#work/{work.id}"))


def test_the_wall_it_suits_best_is_offered_and_another_is_a_press_away(ui, services, a_player_shows, shown, the_wall):
    """A wide picture is offered the wide screen of the two, and hung on the other when that is chosen."""
    # Last of the two however walls are listed, by name or by when they were added.
    upstairs = services.display.add_wall(name="Upstairs")
    a_player_shows(upstairs.id, name="Wide Pi")
    report(services, the_wall, "dark", screen=PORTRAIT)
    report(services, upstairs, "dark", screen=LANDSCAPE)
    for wall in (the_wall, upstairs):
        services.display.hang_selection([shown(f"There {wall.name}").id], wall_id=wall.id)
    work = shown(width=6000, height=3000)
    keep_until_offered(ui, Finding(ui), work)
    expect(the_offer(ui).locator(".offer-where")).to_have_text("On Upstairs")
    # Hung by itself, a work is what the wall holds, by its own name.
    expect(the_offer(ui)).to_contain_text("Hanging there now: There Upstairs.")

    the_offer(ui).get_by_role("button", name="Hang Sunset on another wall…").click()
    expect(the_walls(ui).locator(".wall-choices button")).to_have_count(1)
    wall_to_press(ui, the_wall.name).click()

    expect(the_offer(ui).locator(".offer-where")).to_have_text(f"On {the_wall.name}")
    expect(the_offer(ui).get_by_role("button", name=re.compile(f"^Put There {the_wall.name} back"))).to_be_visible()
    assert hung_on(services, the_wall) == [work.id]
    assert hung_on(services, upstairs) != [work.id]


def test_one_that_would_be_small_there_says_so_before_it_is_hung(ui, services, shown, the_wall):
    report(services, the_wall, "dark", screen=LANDSCAPE)
    services.display.hang_selection([shown("Snow").id], wall_id=the_wall.id)
    small = shown(width=900, height=600)

    keep_until_offered(ui, Finding(ui), small)

    expect(the_offer(ui)).to_contain_text("Small for this wall: it fills less than half of the space inside the mat.")
    drawn = (
        the_offer(ui)
        .locator(".wall-now-picture")
        .evaluate("(frame) => frame.querySelector('img').getBoundingClientRect().width / frame.getBoundingClientRect().width")
    )
    assert drawn < 0.3, f"drawn at {drawn:.2f} of the screen, and it covers 900 of 3,840 pixels"


def test_in_a_wall_of_pictures_it_stands_under_the_row_and_moves_none_above(ui, shown, the_wall):
    """Between the rows, so a drawing of a wall has room to be one, and next after its picture for the keyboard."""
    ui.page.set_viewport_size({"width": 1280, "height": 900})
    works = [{**OFFERED, "qid": f"Q{at}", "title": f"Study {at}", "shape": 1.4} for at in range(9)]
    works[1] = {**OFFERED, "shape": 1.4}
    places = """() => [...document.querySelectorAll('.hang li:not(.hang-beneath)')]
      .map((tile) => Math.round(tile.getBoundingClientRect().top))"""
    finding = Finding(ui)
    on_a_page(ui, HUNG, works)
    ui.page.wait_for_function("() => document.querySelector('.hang li').style.width")
    before = ui.page.evaluate(places)
    finding.found(shown())
    ui.page.get_by_role("button", name="Keep Sunset", exact=True).click()
    expect(the_offer(ui)).to_be_visible(timeout=ASKED)

    after = ui.page.evaluate(places)
    first_row = [top for top in before if top == before[0]]
    assert len(first_row) > 2, before
    assert after[: len(first_row)] == first_row, "the row it was pressed in moved"
    offer = the_offer(ui).bounding_box()  # one-shot: it is up, and its row is drawn
    tile = ui.page.locator(".hang li:not(.hang-beneath)").first.bounding_box()  # one-shot: as above
    assert offer["width"] > 2 * tile["width"], "it is squeezed into its picture's place"
    tiles = ui.page.locator(".hang li:not(.hang-beneath) .hang-link").evaluate_all(
        "(all) => all.map((n) => n.getBoundingClientRect()).map((b) => [b.top, b.bottom])"
    )
    assert max(bottom for _, bottom in tiles[: len(first_row)]) <= offer["y"]
    assert min(top for top, _ in tiles[len(first_row) :]) >= offer["y"] + offer["height"]
    ui.page.get_by_role("link", name="It's yours.").focus()
    ui.page.keyboard.press("Tab")
    expect(hang_it(ui)).to_be_focused()


def test_a_second_keep_s_offer_takes_the_place_of_the_first(ui, services, shown, the_wall):
    """Keeping several in a row is ordinary, and a stack of walls would push the pictures away."""
    first, second = shown(), shown("Harbour")
    finding = Finding(ui)
    keep_until_offered(ui, finding, first, offered=[OFFERED, {**OFFERED, "qid": "Q2", "title": "Harbour"}])
    finding.qid = "Q2"
    finding.found(second)

    keep_button(ui, "Harbour").click()

    expect(ui.page.get_by_role("region", name="Hang Harbour")).to_be_visible(timeout=ASKED)
    expect(the_offer(ui)).to_have_count(1)
    # The first is theirs all the same, and says so.
    expect(status(ui)).to_contain_text("It's yours.")


# -- it waits, or was not found -------------------------------------------------------------


def test_one_arrt_is_unsure_of_says_why_it_waits_and_the_way_there(ui, the_wall):
    finding = Finding(ui)
    finding.is_now(over=True, resolution_status="resolved", not_kept_because="doubtful_match")
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()

    expect(status(ui)).to_have_text("It waits in New arrivals. The scan that was found may not be of this work.", timeout=ASKED)
    expect(status(ui).get_by_role("link", name="New arrivals")).to_have_attribute(
        "href", re.compile(rf"^#to_review\?.*work=c-{QID}")
    )
    expect(keep_button(ui)).to_have_attribute("aria-disabled", "true")
    expect(the_offer(ui)).to_have_count(0)


def test_one_nobody_holds_says_so_and_can_be_looked_for_again(ui, shown, the_wall):
    finding = Finding(ui)
    finding.is_now(over=True, resolution_status="unresolved", unresolved_reason="not_held", not_kept_because="not_found")
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()
    expect(status(ui)).to_have_text("No copy of it could be found.", timeout=ASKED)
    expect(keep_button(ui)).to_have_text("Try again")

    finding.found(shown())
    ui.page.get_by_role("button", name="Try again to keep Sunset").click()

    # Searched for as the work already proposed: a second Get would answer that it waits.
    expect(status(ui)).to_contain_text("It's yours.", timeout=ASKED)
    assert finding.looked_again == [{"work_ids": [f"c-{QID}"]}]
    assert len(finding.kept) == 1
    expect(the_offer(ui)).to_be_visible()


def test_one_not_every_museum_was_asked_about_names_them_and_promises_nothing(ui, the_wall):
    """The server leaves a work pending when any museum could not be asked, whatever the rest answered. It
    is not said that nobody holds it, and another try is not spoken of where the server makes none."""
    finding = Finding(ui)
    finding.is_now(over=True, not_kept_because="not_asked", not_asked_of=["commons", "artic"])
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()

    expect(status(ui)).to_have_text("Wikimedia Commons and Art Institute of Chicago could not be asked.", timeout=ASKED)
    expect(keep_button(ui)).to_have_text("Try again")
    expect(ui.page.get_by_role("button", name="Add Sunset to Wanted")).to_be_visible()


def test_when_the_server_asks_again_is_said_and_what_came_of_it_is_shown_then(ui, shown, the_wall):
    """The sentence is the server's own time for it, and nobody has to press anything or load the page again."""
    finding = Finding(ui)
    on_a_page(ui, DRAWN, [OFFERED])
    again_at = (datetime.now(UTC) + timedelta(seconds=5)).isoformat()
    finding.is_now(over=True, not_kept_because="not_asked", not_asked_of=["commons"], asked_again_at=again_at)
    keep_button(ui).click()

    clock = ui.page.evaluate("async (at) => (await import('/static/core/dates.js')).clockTime(at)", again_at)
    expect(status(ui)).to_have_text(
        f"Wikimedia Commons could not be asked just now. Arrt asks again by itself at about {clock}.", timeout=ASKED
    )
    expect(ui.page.get_by_role("button", name="Try again to keep Sunset")).to_be_enabled()

    # The time has come: the first search is over and promises no more, and there is another.
    finding.is_now(over=True, not_kept_because="not_asked", not_asked_of=["commons"])
    finding.of["run-1"] = finding.view
    the_server_says(ui, asked={"run_id": "run-2", "work_id": f"c-{QID}"})
    finding.found(shown())

    expect(status(ui)).to_contain_text("It's yours.", timeout=ASKED)
    expect(the_offer(ui)).to_be_visible()
    assert (len(finding.kept), finding.looked_again) == (1, [])


def test_a_small_copy_is_said_with_its_size_and_can_be_kept_as_it_is(ui, services, shown, the_wall):
    """Whatever museum could not be asked: the copy is there, and the person can act on it today."""
    report(services, the_wall, "dark", screen=LANDSCAPE)
    services.display.hang_selection([shown("Snow").id], wall_id=the_wall.id)
    finding, sent = Finding(ui), []
    finding.is_now(over=True, not_kept_because="below_minimum", not_asked_of=["commons"])
    small = an_instance(image_id="small", work_id=f"c-{QID}", width=601, height=500, is_selected=False)
    ui.serve(f"**/api/candidates/c-{QID}", a_card(a_candidate(work_id=f"c-{QID}"), small).model_dump(mode="json"))
    work = shown(width=601, height=500)

    def decided(route):
        sent.append((route.request.url.partition("/api/")[2], json.loads(route.request.post_data)))
        route.fulfill(content_type="application/json", body=json.dumps({"artwork_id": work.id}))

    ui.page.route(re.compile(r"/api/(candidate-images/[^/]+/select|candidates/[^/]+/verdict)$"), decided)
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()

    expect(status(ui)).to_have_text("The best copy found is 601 × 500 px, too small for a wall.", timeout=ASKED)
    whole = "601\u00a0×\u00a0500\u00a0px"
    expect(status(ui), "no line ends inside the size").to_have_js_property(
        "textContent", f"The best copy found is {whole}, too small for a wall."
    )
    expect(ui.page.get_by_role("button", name="Add Sunset to Wanted")).to_be_visible()
    anyway = ui.page.get_by_role("button", name="Keep it anyway: Sunset")
    expect(anyway).to_have_text("Keep it anyway")
    anyway.focus()
    ui.page.keyboard.press("Enter")

    expect(status(ui)).to_contain_text("It's yours.", timeout=ASKED)
    assert sent == [("candidate-images/small/select", {}), (f"candidates/c-{QID}/verdict", {"verdict": "accepted"})]
    expect(keep_button(ui)).to_have_text("Kept")
    expect(keep_button(ui)).to_be_focused()
    expect(ui.page.get_by_role("button", name="Add Sunset to Wanted")).to_have_count(0)
    # And the wall it is offered says for itself how small it hangs there.
    expect(the_offer(ui)).to_contain_text("Small for this wall")


def test_a_screen_reader_hears_each_thing_that_becomes_of_it_once(ui, the_wall):
    """The press, the follower and every asking after say the same of it, and the region is given it once."""
    finding = Finding(ui)
    on_a_page(ui, DRAWN, [OFFERED])
    heard(ui)
    keep_button(ui).click()
    expect(status(ui)).to_contain_text("Keeping it.")
    ui.page.wait_for_function(
        "() => performance.getEntriesByType('resource').filter((r) => r.name.endsWith('/runs/run-1')).length > 2"
    )

    finding.is_now(over=True, resolution_status="unresolved", unresolved_reason="not_held", not_kept_because="not_found")
    expect(status(ui)).to_have_text("No copy of it could be found.", timeout=ASKED)

    assert ui.page.evaluate("() => window.heard") == [
        "Keeping it. It joins your collection when a good copy is found, or waits in New arrivals if there is a doubt.",
        "No copy of it could be found.",
    ]


def test_one_nobody_holds_can_be_put_on_the_wanted_list(ui, the_wall):
    finding = Finding(ui)
    finding.is_now(over=True, resolution_status="unresolved", unresolved_reason="not_held", not_kept_because="not_found")
    wanted = []
    ui.page.route(
        f"**/api/candidates/c-{QID}/want",
        lambda route: (
            wanted.append(json.loads(route.request.post_data)),
            route.fulfill(status=200, content_type="application/json", body="{}"),
        ),
    )
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()
    want = ui.page.get_by_role("button", name="Add Sunset to Wanted")
    expect(want).to_be_visible(timeout=ASKED)
    want.focus()
    ui.page.keyboard.press("Enter")

    expect(status(ui)).to_have_text("It waits in Wanted for a copy.")
    assert wanted == [{}]
    expect(want).to_have_count(0)
    # Its button is gone, and the keyboard is on the one beside it.
    expect(keep_button(ui)).to_be_focused()


def test_a_server_that_stops_answering_is_not_a_keep_that_failed(ui, shown, the_wall):
    finding = Finding(ui)
    finding.view = (500, {"error": "Something broke."})
    on_a_page(ui, DRAWN, [OFFERED])
    keep_button(ui).click()
    expect(status(ui)).to_contain_text("The keeping goes on without this page", timeout=ASKED)
    expect(keep_button(ui)).to_have_text("Keeping")

    finding.found(shown())

    expect(status(ui)).to_contain_text("It's yours.", timeout=ASKED)


# -- on the work's own page -------------------------------------------------------------------


def a_page_with_a_picture(ui, work):
    """The page of the work before it is held, with Wikidata's picture of it."""
    image = "https://commons.wikimedia.org/wiki/Special:FilePath/Sunset.jpg"
    page = ui.page.request.get(f"{ui.base_url}/api/registry/works/{QID}").json()
    ui.page.route(
        f"**/api/registry/works/{QID}",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({**page, "image": image, "image_width": 3200, "image_height": 2400}),
        ),
    )
    ui.serve_image("**/Special:FilePath/**")


PICTURE_AT = """() => {
  const box = document.querySelector('.work-room > .picture').getBoundingClientRect();
  return [box.left + box.width / 2, box.top + box.height / 2].map(Math.round);
}"""


@pytest.mark.parametrize("size", [(1440, 900), (390, 844)], ids=["desk", "phone"])
def test_the_page_becomes_the_work_s_own_and_the_picture_stays_where_it_is(ui, service, shown, the_wall, winter, size):
    """No arrival, no scroll and no wait: the same page, whose work is theirs now, with the wall it can hang on."""
    ui.page.set_viewport_size({"width": size[0], "height": size[1]})
    work, finding = shown(width=3200, height=2400), Finding(ui)
    service.set_commentary(work.id, "Painted from the window of the house, over eleven evenings.")
    a_page_with_a_picture(ui, work)
    ui.open(f"#work/{QID}")
    keep = ui.page.locator(".work-room").get_by_role("button", name="Keep Sunset", exact=True)
    expect(ui.page.locator(".label-asking")).to_have_text("")
    ui.page.wait_for_function("() => document.querySelector('.work-room > .picture img').naturalWidth > 0")
    keep.focus()
    before = ui.page.evaluate(PICTURE_AT)
    scrolled = ui.page.evaluate("() => scrollY")
    entries = ui.page.evaluate("() => history.length")
    ui.page.keyboard.press("Enter")
    finding.found(work)

    expect(ui.page).to_have_url(re.compile(f"#work/{work.id}"), timeout=ASKED)
    # It was in no collection a moment ago, and the bar said so.
    expect(ui.page.locator("#front a[aria-current]")).to_have_text(["Collection"], use_inner_text=True)
    expect(ui.page.locator(".strip-said")).to_have_text(f"It's yours. It can be hung on {the_wall.name}.")
    expect(ui.page.locator(".label-kicker")).to_have_count(0)
    assert ui.page.evaluate(PICTURE_AT) == before
    assert ui.page.evaluate("() => scrollY") == scrolled
    assert ui.page.evaluate("() => history.length") == entries, "Back would lead to the page this one was"
    # The wall is where *Keep* was pressed, not below everything there is to read about the work.
    drawn = the_offer(ui).locator(".wall-frame").bounding_box()  # one-shot: the page is drawn, and nothing moves it
    assert drawn["y"] < size[1] - 100, f"the wall is drawn at {drawn['y']:.0f}, out of the window"
    words = ui.page.locator(".wall-label .label-words").bounding_box()  # one-shot: as above
    assert words["y"] > drawn["y"]
    # The keyboard is on the next thing to do, in the place of the button it was on.
    expect(hang_it(ui)).to_be_focused()
    expect(ui.page.locator(".work-room button.action:not(.quiet)")).to_have_count(1)

    ui.page.keyboard.press("Enter")
    expect(ui.page.locator(".on-walls")).to_have_text(f"Hangs on {the_wall.name}.")
    if size[0] > 832:
        assert ui.page.evaluate(PICTURE_AT) == before
        return
    # On a phone the answer would be behind the bar, and the keyboard with it: the page
    # moves as far as shows them, and no further (its own room above the bar is 24px).
    clear = """() => {
      const said = document.querySelector('.offer .hung-said');
      const foot = document.querySelector('.offer .hung-acts').getBoundingClientRect().bottom;
      const over = document.querySelector('.front').getBoundingClientRect().top - foot;
      return said.textContent !== '' && over >= 0 && over <= 24;
    }"""
    ui.page.wait_for_function(clear)
    expect(the_offer(ui).get_by_role("button", name=re.compile("^Put Winter back"))).to_be_focused()


def test_the_page_waits_for_somebody_reading_further_down(ui, shown, the_wall):
    """What is below the room is replaced with it, so it is not done under a person's eyes."""
    work, finding = shown(width=3200, height=2400), Finding(ui)
    a_page_with_a_picture(ui, work)
    ui.open(f"#work/{QID}")
    ui.page.get_by_role("button", name="Keep Sunset", exact=True).click()
    ui.page.locator("#look-heading").wait_for()
    ui.page.evaluate("() => { document.body.style.minHeight = '4000px'; scrollTo(0, 2400); }")
    finding.found(work)

    expect(ui.page.locator(".keep-status")).to_contain_text("It's yours.", timeout=ASKED)
    expect(ui.page).to_have_url(re.compile(f"#work/{QID}"))
    ui.page.evaluate("() => scrollTo(0, 0)")

    expect(ui.page).to_have_url(re.compile(f"#work/{work.id}"), timeout=ASKED)
    expect(the_offer(ui)).to_be_visible()


@pytest.mark.parametrize("ended", [False, True], ids=["still looking", "found meanwhile"])
def test_leaving_the_page_loses_nothing_and_coming_back_tells_the_truth(ui, shown, the_wall, ended):
    work, finding = shown(), Finding(ui)
    ui.open(f"#work/{QID}")
    ui.page.get_by_role("button", name="Keep Sunset", exact=True).click()
    expect(ui.page.locator(".keep-status")).to_contain_text("Keeping it.")
    ui.navigate("#collection")
    ui.page.locator("#view .hang").wait_for()
    if ended:
        finding.found(work)
        with ui.page.expect_response(re.compile(f"/api/works/{work.id}$"), timeout=ASKED):
            pass
        # Nothing opens over what they are doing now.
        expect(the_offer(ui)).to_have_count(0)

    ui.navigate(f"#work/{QID}")

    if ended:
        expect(ui.page).to_have_url(re.compile(f"#work/{work.id}"), timeout=ASKED)
        expect(hang_it(ui)).to_be_visible()
    else:
        expect(ui.page.locator(".keep button").first).to_have_text("Keeping")
        expect(ui.page.locator(".keep-status")).to_contain_text("Keeping it.")
        assert len(finding.kept) == 1


def test_after_a_reload_the_server_is_asked_how_it_stands(ui, the_wall):
    """Nothing here remembers across a reload, so the page is told which Get is looking."""
    finding = Finding(ui)
    finding.is_now(over=True, resolution_status="resolved", not_kept_because="another_picture")
    the_server_says(ui, asked={"run_id": "run-1", "work_id": f"c-{QID}"})
    # A run that is long over is asked about once, and *Keeping it* is not said first.
    ui.page.add_init_script("""
      window.heard = [];
      new MutationObserver(() => {
        const said = document.querySelector(".keep-status")?.textContent;
        if (said && said !== window.heard.at(-1)) window.heard.push(said);
      }).observe(document, { childList: true, subtree: true });
    """)

    ui.open(f"#work/{QID}")

    waits = "It waits in New arrivals. None of the copies found is surely this picture."
    expect(ui.page.locator(".keep-status")).to_have_text(waits, timeout=ASKED)
    assert ui.page.evaluate("() => window.heard") == [waits]
    assert finding.kept == []


def test_one_drawn_again_while_an_earlier_keep_is_being_read_does_not_say_it_is_looked_for(ui, the_wall):
    """Gone from and come back to before the answer: it is not known yet how the Keep went, and that is not *Keeping*."""
    finding, held = Finding(ui), []
    finding.is_now(over=True, resolution_status="resolved", not_kept_because="another_picture")

    def hold(route):
        held.append(route)

    ui.page.route("**/api/runs/run-1", hold)
    again = """
      const { keepControl } = await import("/static/core/keeping.js");
      const { el } = await import("/static/core/render.js");
      const drawn = (how) => el("section", { class: "offered" }, [el("h2", { text: given.title }), keepControl(given, how)]);
      window.drawnAgain = () => document.querySelector("#view").append(drawn({}));
      return [drawn({ asked: Promise.resolve({ run_id: "run-1", work_id: given.work_id }) })];
    """
    with ui.page.expect_request("**/api/runs/run-1"):
        on_a_page(ui, again, {**OFFERED, "work_id": f"c-{QID}"})

    ui.page.evaluate("() => window.drawnAgain()")

    expect(ui.page.locator(".offered .keep button")).to_have_text(["Keep", "Keep"])
    assert len(held) == 1, "the server has answered, so this measures nothing"
    held[0].fulfill(content_type="application/json", body=json.dumps(finding.view))
    waits = "It waits in New arrivals. None of the copies found is surely this picture."
    expect(ui.page.locator(".keep-status")).to_have_text([waits, waits])


@pytest.mark.parametrize("before", ["resolved", "unresolved"], ids=["with a scan on offer", "with only a small one"])
def test_a_keep_pressed_while_it_is_looked_for_again_is_followed_to_the_end_of_that(ui, shown, the_wall, before):
    """The work was settled by an earlier search, and what this one makes of it is not known: no reason is given yet."""
    work, finding = shown(), Finding(ui)
    finding.is_now(resolution_status=before, not_kept_because=None)
    the_server_says(ui, asked={"run_id": "run-1", "work_id": f"c-{QID}"})
    ui.page.route(
        "**/api/gets",
        lambda route: route.fulfill(
            content_type="application/json",
            body=json.dumps({"run": None, "skipped": [{"qid": QID, "reason": "being_got"}]}),
        ),
    )
    on_a_page(ui, DRAWN, [OFFERED])
    with ui.page.expect_response("**/api/runs/run-1"):
        keep_button(ui).click()

    expect(status(ui)).to_contain_text("Keeping it.")
    expect(keep_button(ui)).to_have_text("Keeping")
    finding.found(work)
    expect(status(ui)).to_contain_text("It's yours.", timeout=ASKED)


def test_a_picture_already_on_its_way_is_followed_from_where_it_is_shown(ui, shown, the_wall):
    """Today and Wander say *On its way* of a work asked for before the app was opened."""
    work, finding = shown(), Finding(ui)
    finding.found(work)
    page = ui.page.request.get(f"{ui.base_url}/api/registry/works/{QID}").json()
    ui.serve(f"**/api/registry/works/{QID}", {**page, "asked": {"run_id": "run-1", "work_id": f"c-{QID}"}})

    on_a_page(ui, DRAWN, [{**OFFERED, "state": "getting"}])

    expect(status(ui)).to_contain_text("It's yours.", timeout=ASKED)
    expect(the_offer(ui)).to_be_visible()
    assert finding.kept == []


# -- the pages behind them ------------------------------------------------------------------

FINDS = "#view .today-finds"


@pytest.fixture
def todays_finds(ui, winter):
    """Today, offering two pictures with a Keep on each, and the search behind the first."""
    finding = Finding(ui)
    scan = a_jpeg(400, 300)
    ui.page.route("https://commons.wikimedia.org/**", lambda route: route.fulfill(content_type="image/jpeg", body=scan))
    ui.serve("**/api/today/finds", a_finds_answer(an_offered_work(QID, title="Sunset"), an_offered_work("Q2", title="Irises")))
    ui.open("#today")
    expect(ui.page.locator(f"{FINDS} .keep")).to_have_count(2)
    return finding


def mark_the_page(ui):
    """Remember this page's Keeps, without being what keeps them."""
    ui.page.evaluate(
        "(at) => { window.drawnBefore = [...document.querySelectorAll(at)].map((node) => new WeakRef(node)); }", f"{FINDS} .keep"
    )


def still_held(ui) -> int:
    """How many of those this tab still holds, once everything nobody holds has been thrown away."""
    ui.page.context.new_cdp_session(ui.page).send("HeapProfiler.collectGarbage")
    return ui.page.evaluate("window.drawnBefore.filter((each) => each.deref()).length")


def test_a_page_left_is_let_go_of_with_every_keep_on_it(ui, todays_finds):
    """None was pressed, which is the ordinary case, and a tab is left open for weeks."""
    mark_the_page(ui)
    assert still_held(ui) == 2, "the page being looked at was thrown away, so this measures nothing"

    ui.navigate("#settings")
    expect(ui.page.locator("ul.settings-index")).to_be_visible()

    assert still_held(ui) == 0


def test_a_page_drawn_again_under_somebody_goes_on_following_its_keep(ui, todays_finds):
    """Drawn again where it stands, which is no navigation: the control in the pressed one's place is told how it ends."""
    ui.page.get_by_role("button", name="Keep Sunset", exact=True).click()
    expect(ui.page.locator(f"{FINDS} .keep-status").first).to_contain_text("Keeping it.")
    mark_the_page(ui)
    ui.page.evaluate("async () => (await import('/static/core/router.js')).refresh()")
    ui.page.wait_for_function("window.drawnBefore.every((each) => !each.deref() || !each.deref().isConnected)")
    expect(ui.page.locator(f"{FINDS} .keep-status").first).to_contain_text("Keeping it.")

    todays_finds.is_now(over=True, resolution_status="resolved", not_kept_because="not_found")

    expect(ui.page.locator(f"{FINDS} .keep-status").first).to_have_text("No copy of it could be found.", timeout=ASKED)
    assert len(todays_finds.kept) == 1


def test_coming_back_to_a_page_let_go_of_finds_its_keep_as_it_stands(ui, todays_finds):
    ui.page.get_by_role("button", name="Keep Sunset", exact=True).click()
    expect(ui.page.locator(f"{FINDS} .keep-status").first).to_contain_text("Keeping it.")
    ui.navigate("#settings")
    expect(ui.page.locator("ul.settings-index")).to_be_visible()
    asked = todays_finds.asked
    todays_finds.is_now(over=True, resolution_status="resolved", not_kept_because="not_found")
    with ui.page.expect_response(re.compile(r"/api/runs/run-1$"), timeout=ASKED):
        pass
    assert todays_finds.asked > asked, "nobody is drawing it, and it is still followed"

    ui.page.go_back()

    first = ui.page.locator(f"{FINDS} .keep").first
    expect(first.locator(".keep-status")).to_have_text("No copy of it could be found.")
    expect(first.get_by_role("button", name="Try again to keep Sunset")).to_be_enabled()
    expect(ui.page.locator(f"{FINDS} .keep").last.get_by_role("button", name="Keep Irises")).to_be_enabled()
