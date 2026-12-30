"""Discover, wandering from a picture to a picture, in a real browser.

One picture in its room and five doors under it. What is held here is what a person does
with them: goes on, comes back, shares where they are, keeps what is not theirs, and
makes a theme of where they have been. Which picture stands at which door is
`tests/unit/test_the_wander.py`'s.

The library's answers and Wikidata's are the test's own, so a door can be held open to
see the page between the two: `World` answers every route the page reads.
"""

import json
import re
from urllib.parse import unquote

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from page_ui import Ui
from payloads import a_candidate, a_listing, a_run, a_run_view, a_theme, an_artist
from pictures import a_jpeg, a_pictured_work, answering
from playwright.sync_api import expect

from arrt.library.services.get import COULD_NOT_ASK, MAX_ITEMS_PER_GET

DOORS = "#view .doors a.door"
WAITING = "#view .doors .door-waiting"
NAME = "#view .room h1"
WALK = "#view .walk-steps a"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath"

#: Two pictures' mats, far enough apart that a room cannot be mistaken for the other's.
GREEN, WINE = "#3b4a3f", "#5a1f2b"

#: And the one read off a picture nobody here holds.
BLUE = "#22406e"


def because(kind: str, value: str | None = None) -> dict:
    return {"kind": kind, "value": value}


def held(key: str, *, mat: str = GREEN, artist: str | None = None, year: int = 1930) -> dict:
    by = an_artist(name=artist or f"Painter of {key}", artist_id=f"by-{key}")
    return a_pictured_work(key, mat=mat, title=key.capitalize(), artist=by, year=year, date_created=str(year))


def offered(qid: str, title: str, *reasons: dict, artist: str = "Lyonel Feininger", year: int = 1921, **facts) -> dict:
    return {
        "qid": qid,
        "title": title,
        "artist": artist,
        "artist_qid": "Q77",
        "year": year,
        "image": f"{COMMONS}/{qid}.jpg",
        "state": "image_found",
        "in_review": None,
        "reasons": list(reasons),
        **facts,
    }


class World:
    """A household's library and what Wikidata knows beside it, as Discover reads them."""

    def __init__(self, ui: Ui):
        self.ui = ui
        self.sunset = held("sunset", mat=WINE, artist="Paul Klee")
        self.harbour = held("harbour", mat=GREEN, artist="Arthur Dove", year=1929)
        self.works = [self.sunset, self.harbour, held("window"), held("cat", year=1989), held("wave", year=1834), held("poplars")]
        #: What each held work leads to: two others are always strangers to it.
        self.related: dict[str, list[tuple[dict, dict]]] = {
            "sunset": [
                (self.harbour, because("year", "1929")),
                (self.works[5], because("artist", "Paul Klee")),
                (self.works[4], because("subject", "sea")),
                (self.works[2], because("palette", "Blue")),
                (self.works[3], because("surprise")),
            ],
            "harbour": [
                (self.sunset, because("year", "1930")),
                (self.works[2], because("palette", "Grey")),
                (self.works[3], because("surprise")),
            ],
        }
        self.gelmeroda = offered("Q11", "Gelmeroda", because("movement", "Bauhaus"))
        self.fish = offered("Q12", "Fish Magic", because("artist", "Paul Klee"), artist="Paul Klee", year=1925)
        self.beyond: dict[str, dict] = {"sunset": self.said(self.fish, self.gelmeroda)}
        self.finds: list[dict] = []
        self.registry: dict[str, dict] = {}
        #: The mat the server reads off the picture of a work not held; one not here gives none.
        self.mats: dict[str, str] = {}
        self.ask = True
        self.themes: tuple[str, ...] = ()
        #: Kept back until `let_go`, by route: the page is then seen between two answers.
        self.holding: set[str] = set()
        self.kept_back: list = []
        self.broken: set[str] = set()
        self.asked: list[tuple[str, str]] = []
        self.posted: list[tuple[str, dict]] = []
        self.answers: dict[str, tuple[int, dict] | None] = {}
        #: Items no Get can be started for now: one that names any of them is refused, as the server does it, whole.
        self.unaskable: set[str] = set()
        ui.page.route(re.compile(r"/api/(works|registry/works|today/finds|ask$|themes|gets)"), self._answer)
        ui.page.route(re.compile(r"/api/works/[^/]+/(thumbnail|picture)"), self._picture)
        ui.page.route(f"{COMMONS}/**", lambda route: route.fulfill(content_type="image/jpeg", body=a_jpeg(400, 300)))

    def _picture(self, route) -> None:
        # Of the works as they are when it is asked for, which a test may have changed.
        answering(self.works)(route)

    @staticmethod
    def said(*offers: dict, complete: bool = True, state: str = "ready", reason: str | None = None) -> dict:
        return {"beyond": list(offers), "state": state, "reason": reason, "complete": complete}

    def hold(self, part: str) -> None:
        self.holding.add(part)

    def let_go(self, part: str) -> None:
        self.holding.discard(part)
        waiting, self.kept_back = self.kept_back, []
        for each in waiting:
            self._answer(each)

    def times(self, part: str) -> int:
        return sum(1 for method, path in self.asked if method == "GET" and path.endswith(part))

    def _answer(self, route) -> None:
        request = route.request
        path = unquote(request.url.partition("/api/")[2]).partition("?")[0]
        part = path.rpartition("/")[2]
        if part in self.holding:
            self.kept_back.append(route)
            return
        self.asked.append((request.method, path))
        if request.method == "POST":
            self._write(route, path, json.loads(request.post_data))
            return
        if part in self.broken or path in self.broken:
            route.fulfill(status=500, content_type="application/json", body='{"error": "Something broke."}')
            return
        body = self._read(path, part)
        if body is None:
            route.fulfill(status=404, content_type="application/json", body='{"error": "There is no such work."}')
            return
        route.fulfill(content_type="application/json", body=json.dumps(body))

    def _read(self, path: str, part: str) -> dict | None:
        """What the route answers, or None where it has no such work."""
        listed = {
            "works": {**a_listing([]), "works": self.works, "total": len(self.works)},
            "today/finds": {"finds": self.finds, "state": "ready", "reason": None},
            "ask": {"available": self.ask},
            "themes": {
                "themes": [{"theme": a_theme(name=name).model_dump(mode="json"), "works": 1} for name in self.themes],
                "total": 1,
            },
        }
        if path in listed:
            return listed[path]
        about = path.split("/")[-2]
        if part == "beyond":
            return self.beyond.get(about) or self.said()
        if part == "mat":
            return {"mat": self.mats.get(about)}
        if part == "related":
            return {"related": [{"work": work, "reasons": [reason]} for work, reason in self.related.get(about, [])]}
        if path.startswith("registry/"):
            return self.registry.get(part) or {"state": "not_found", "held_artwork_ids": [], "creators": []}
        return next(({"work": work} for work in self.works if work["artwork_id"] == part), None)

    def _write(self, route, path: str, body: dict) -> None:
        self.posted.append((path, body))
        answer = self.answers.get(path, (200, {}))
        if path == "themes" and answer == (200, {}):
            answer = (200, a_theme(theme_id="walked", name=body["name"]).model_dump(mode="json"))
        elif path == "gets" and answer == (200, {}):
            answer = self._get(body["qids"])
        status, said = answer
        route.fulfill(status=status, content_type="application/json", body=json.dumps(said))

    def _get(self, qids: list[str]) -> tuple[int, dict]:
        """As `GetService.start` answers: a list too long, or that Wikidata could not be asked about, starts nothing."""
        if len(qids) > MAX_ITEMS_PER_GET:
            return 400, {"error": f"A Get asks for at most {MAX_ITEMS_PER_GET} works, and this asked for {len(qids)}."}
        if self.unaskable.intersection(qids):
            return 400, {"error": COULD_NOT_ASK}
        return 200, {"run": None, "skipped": []}


@pytest.fixture
def world(ui) -> World:
    return World(ui)


def stand_at(ui, key: str, *, doors: int | None = 5) -> None:
    """Open Discover on one picture, and wait for what it leads to."""
    ui.open(f"#discover?at={key}")
    if doors is not None:
        expect(ui.page.locator(DOORS)).to_have_count(doors)
        expect(ui.page.locator(WAITING)).to_have_count(0)


def door(ui, title: str):
    return ui.page.locator(DOORS).filter(has=ui.page.locator(f".door-title:text-is('{title}')"))


def here(ui, key: str) -> None:
    expect(ui.page).to_have_url(re.compile(re.escape(f"#discover?at={key}") + "$"))


# -- one picture, and where it leads -----------------------------------------------------


def test_a_picture_stands_in_its_room_over_five_doors_each_with_its_reason(ui, world):
    stand_at(ui, "sunset")

    expect(ui.page.locator(NAME)).to_have_text("Sunset")
    expect(ui.page.locator("#view .room .label-artist")).to_have_text("Paul Klee")
    expect(ui.page.locator("#view .doors .door-reason")).to_have_text(
        ["Also by Paul Klee", "From the same few years: 1929", "Also Bauhaus", "In the same blue", "Something else entirely"]
    )
    expect(ui.page.locator("#view .doors .door-title")).to_have_text(["Fish Magic", "Harbour", "Gelmeroda", "Window", "Cat"])
    # Which are theirs is said on them, and by nothing on the rest.
    expect(ui.page.locator(f"{DOORS}:has-text('Yours')")).to_have_count(3)


def test_looking_spends_nothing_and_changes_nothing(ui, world):
    """No page spends by being opened, and a step is a page opened."""
    methods: list[str] = []
    ui.page.on("request", lambda request: methods.append(request.method) if "/api/" in request.url else None)
    stand_at(ui, "sunset")

    door(ui, "Harbour").click()
    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    expect(ui.page.locator(WAITING)).to_have_count(0)

    assert set(methods) == {"GET"}
    assert not [url for url in ui.requests if "/api/ask/" in url]


def test_a_door_makes_its_picture_the_one_in_the_room(ui, world):
    stand_at(ui, "sunset")
    room = ui.page.locator("#view .room")
    room.evaluate("(node) => { window.room = node; }")
    wine = room.evaluate("(node) => getComputedStyle(node).getPropertyValue('--ground')")
    ui.page.evaluate("() => window.scrollTo(0, 200)")

    door(ui, "Harbour").click()

    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    here(ui, "harbour")
    expect(ui.page).to_have_title(re.compile("^Harbour"))
    # The person moved, so their place is the new picture's name, at the top of the page.
    expect(ui.page.locator(NAME)).to_be_focused()
    assert ui.page.evaluate("() => window.scrollY") == 0
    # One room whose colour eases, not another that cuts, and the masthead with it.
    assert room.evaluate("(node) => node === window.room && 'eases' in node.dataset")
    green = room.evaluate("(node) => getComputedStyle(node).getPropertyValue('--ground')")
    assert green != wine
    masthead = ui.page.locator("header.masthead")
    assert masthead.evaluate("(node) => getComputedStyle(node).getPropertyValue('--ground')") == green
    # Its doors are its own.
    expect(ui.page.locator("#view .doors .door-title")).to_have_text(["Window", "Cat", "Sunset"], ignore_case=True)


def test_back_walks_back_to_the_same_doors_and_the_one_that_was_taken(ui, world):
    ui.page.set_viewport_size({"width": 1280, "height": 500})
    stand_at(ui, "sunset")
    before = ui.page.locator(DOORS).evaluate_all("(doors) => doors.map((door) => door.hash)")
    door(ui, "Harbour").scroll_into_view_if_needed()
    left_at = ui.page.evaluate("() => window.scrollY")
    assert left_at > 0
    door(ui, "Harbour").click()
    expect(ui.page.locator(NAME)).to_have_text("Harbour")

    ui.page.go_back()

    expect(ui.page.locator(NAME)).to_have_text("Sunset")
    here(ui, "sunset")
    expect(door(ui, "Harbour")).to_be_focused()
    assert ui.page.evaluate("() => window.scrollY") == left_at
    # Not chosen afresh round a walk that is now longer: these are the doors it had.
    assert ui.page.locator(DOORS).evaluate_all("(doors) => doors.map((door) => door.hash)") == before


def test_a_step_is_an_address_somebody_else_can_open(ui, world, context):
    stand_at(ui, "sunset")
    address = "#discover?at=harbour"
    expect(door(ui, "Harbour")).to_have_attribute("href", address)

    other = Ui(context.new_page(), ui.base_url)
    World(other)
    other.open(address)

    expect(other.page.locator(NAME)).to_have_text("Harbour")
    # They walked nowhere, so there is no walk to show them.
    expect(other.page.locator("#view .walk")).to_have_count(0)


def test_a_work_opened_from_here_comes_back_here(ui, world):
    stand_at(ui, "sunset")
    ui.page.get_by_role("link", name="More about Sunset").click()
    expect(ui.page).to_have_url(re.compile(r"#work/sunset\?from=discover"))

    ui.page.go_back()

    here(ui, "sunset")
    expect(ui.page.locator(NAME)).to_have_text("Sunset")


# -- the library at once, and the world as it answers ------------------------------------


def test_the_worlds_doors_take_their_places_and_move_none_that_was_up(ui, world):
    world.hold("beyond")
    ui.open("#discover?at=sunset")

    expect(ui.page.locator(DOORS)).to_have_count(3)
    expect(ui.page.locator(WAITING)).to_have_count(2)
    status = ui.page.locator("#view .wander-doors [role='status']")
    expect(status).to_have_text("Looking further, beyond your collection.")
    up = ui.page.locator(DOORS)
    # First, since focus scrolls the page to it.
    up.nth(1).focus()
    up.evaluate_all("(doors) => { window.up = doors.map((door) => [door, door.offsetLeft, door.getBoundingClientRect().top]); }")
    height = ui.page.locator("#view .room").evaluate("(node) => node.offsetHeight")

    world.let_go("beyond")

    expect(ui.page.locator(DOORS)).to_have_count(5)
    expect(ui.page.locator(WAITING)).to_have_count(0)
    expect(status).to_have_text("5 pictures lead on from here.")
    still = (
        "() => window.up.every(([door, left, top]) =>"
        " door.isConnected && door.offsetLeft === left && door.getBoundingClientRect().top === top)"
    )
    assert ui.page.evaluate(still), "a door that was up moved, or was drawn again"
    expect(door(ui, "Window")).to_be_focused()
    assert ui.page.locator("#view .room").evaluate("(node) => node.offsetHeight") == height


def test_an_answer_that_came_in_part_is_asked_for_the_rest(ui, world):
    ui.page.clock.install()
    world.beyond["sunset"] = world.said(world.gelmeroda, complete=False)
    ui.open("#discover?at=sunset")
    expect(ui.page.locator(DOORS)).to_have_count(4)
    expect(ui.page.locator(WAITING)).to_have_count(1)

    world.beyond["sunset"] = world.said(world.gelmeroda, world.fish)
    ui.page.clock.run_for(3000)

    expect(ui.page.locator("#view .doors .door-title")).to_have_text(["Fish Magic", "Harbour", "Gelmeroda", "Window", "Cat"])


def test_it_stops_asking_for_a_rest_that_never_comes(ui, world):
    ui.page.clock.install()
    world.beyond["sunset"] = world.said(world.gelmeroda, complete=False)
    ui.open("#discover?at=sunset")
    expect(ui.page.locator(DOORS)).to_have_count(4)

    for _ in range(6):
        ui.page.clock.run_for(3000)
        ui.page.evaluate("() => fetch('/api/health')")

    # The library's own at the last place, rather than a place that waits for ever.
    expect(ui.page.locator(DOORS)).to_have_count(5)
    assert world.times("sunset/beyond") == 4


def test_gone_from_a_picture_nobody_asks_for_the_rest_of_its_doors(ui, world):
    ui.page.clock.install()
    world.beyond["sunset"] = world.said(world.gelmeroda, complete=False)
    ui.open("#discover?at=sunset")
    expect(ui.page.locator(DOORS)).to_have_count(4)
    door(ui, "Harbour").click()
    expect(ui.page.locator(NAME)).to_have_text("Harbour")

    ui.page.clock.run_for(9000)
    ui.page.evaluate("() => fetch('/api/health')")

    assert world.times("sunset/beyond") == 1
    expect(ui.page.locator(f"{DOORS} .door-title", has_text="Gelmeroda")).to_have_count(0)


def test_with_wikidata_silent_their_own_five_stand_and_it_says_so(ui, world):
    world.beyond["sunset"] = world.said(state="unavailable", reason="registry_unavailable")
    stand_at(ui, "sunset")

    expect(ui.page.locator("#view .doors .door-title")).to_have_text(["Poplars", "Harbour", "Wave", "Window", "Cat"])
    expect(ui.page.locator("#view .wander-note")).to_have_text(
        "Nothing further could be looked up just now, so these are all yours."
    )
    expect(ui.page.locator("#error")).to_be_hidden()


def test_a_server_that_fails_is_not_said_to_be_wikidata(ui, world):
    """This page never heard from Wikidata either way, so it blames nobody, and says it where whoever looks will find it."""
    warned = []
    ui.page.on("console", lambda message: warned.append(message.text) if message.type == "warning" else None)
    world.broken.add("beyond")
    stand_at(ui, "sunset")

    expect(ui.page.locator("#view .doors .door-title")).to_have_text(["Poplars", "Harbour", "Wave", "Window", "Cat"])
    expect(ui.page.locator("#view .wander-note")).to_have_text("Looking further did not work just now, so these are all yours.")
    expect(ui.page.locator("#error")).to_be_hidden()
    assert any("Something broke." in words for words in warned)


def test_a_library_that_cannot_say_what_is_like_it_still_leads_somewhere(ui, world):
    world.broken.add("related")
    stand_at(ui, "sunset")

    expect(ui.page.locator(NAME)).to_have_text("Sunset")
    # From what the two works say of themselves, which needs nobody asked.
    reason = ui.page.locator("#view [data-place='time'] .door-reason")
    expect(reason).to_have_text(re.compile("^From the same few years: 19(29|30)$"))
    expect(ui.page.locator("#error")).to_be_hidden()


def test_a_picture_nothing_leads_from_says_so_and_offers_another_start(ui, world):
    world.works = [world.sunset]
    world.related, world.beyond = {}, {}
    stand_at(ui, "sunset", doors=0)

    expect(ui.page.locator("#view .wander-note")).to_have_text("Nothing leads on from this picture yet.")
    expect(ui.page.get_by_role("link", name="Start somewhere else")).to_be_visible()


# -- the keyboard, and what is heard -----------------------------------------------------


def test_arrows_move_along_the_doors_and_tab_reaches_each_in_order(ui, world):
    stand_at(ui, "sunset")
    ui.page.locator(DOORS).first.focus()

    def at() -> str:
        return ui.page.evaluate("() => document.activeElement.querySelector('.door-title').textContent")

    walked = []
    for key in ("ArrowRight", "ArrowRight", "ArrowLeft", "End", "ArrowRight", "Home", "ArrowLeft", "Tab", "Tab"):
        ui.page.keyboard.press(key)
        walked.append(at())

    assert walked == ["Harbour", "Gelmeroda", "Harbour", "Cat", "Cat", "Fish Magic", "Fish Magic", "Harbour", "Gelmeroda"]
    ui.page.keyboard.press("Enter")
    expect(ui.page.locator(NAME)).to_have_text("Gelmeroda")
    expect(ui.page.locator(NAME)).to_be_focused()


def test_what_a_screen_reader_finds(ui, world):
    world.hold("beyond")
    ui.open("#discover?at=sunset")
    expect(ui.page.locator(WAITING)).to_have_count(2)

    doors = ui.page.get_by_role("list", name="Go on from here")
    # A place still waiting is not a picture to go to, and is not counted as one.
    expect(doors.get_by_role("listitem")).to_have_count(3)
    expect(doors.get_by_role("link", name="From the same few years: 1929 Harbour Arthur Dove, 1929 Yours")).to_have_count(1)
    expect(ui.page.get_by_role("heading", level=1)).to_have_text(["Sunset"])
    expect(ui.page.get_by_role("heading", level=2, name="Go on from here")).to_have_count(1)


# -- theirs, and not yet theirs ----------------------------------------------------------


def test_the_act_on_a_picture_of_theirs_is_to_hang_it(ui, world):
    stand_at(ui, "sunset")

    acts = ui.page.locator("#view .room .label-acts")
    expect(acts.locator("button.action:not(.quiet)")).to_have_text(["Hang…"])
    expect(acts.get_by_role("button", name=re.compile("^Keep"))).to_have_count(0)
    acts.get_by_role("button", name="Hang Sunset…").click()
    expect(ui.page.get_by_role("dialog")).to_contain_text("Sunset")


def test_the_act_on_a_picture_that_is_not_is_to_keep_it(ui, world):
    stand_at(ui, "sunset")
    world.hold("Q12")
    door(ui, "Fish Magic").click()
    expect(ui.page.locator(NAME)).to_have_text("Fish Magic")
    here(ui, "Q12")

    acts = ui.page.locator("#view .room .label-acts")
    expect(acts.locator("button.action:not(.quiet)")).to_have_text(["Keep"])
    acts.get_by_role("button", name="Keep Fish Magic").click()
    expect(acts.get_by_role("button", name="Keeping Fish Magic")).to_be_focused()
    assert world.posted == [("gets", {"qids": ["Q12"], "keep": True})]

    # What Wikidata adds of it arrives under what was already said, and undoes no press.
    world.registry["Q12"] = {
        "state": "known", "qid": "Q12", "title": "Fish Magic", "held_artwork_ids": [], "creators": [],
        "media": ["canvas", "oil paint"], "height_cm": 77.2, "width_cm": 98.4, "image_width": None, "image_height": None,
    }  # fmt: skip
    world.let_go("Q12")
    expect(ui.page.locator("#view .room .label-facts > span")).to_have_text(["1925", "Canvas, oil paint", "30.4 × 38.7 in"])
    expect(acts.get_by_role("button", name="Keeping Fish Magic")).to_be_focused()


def on_wikidata(world, qid: str, **facts) -> None:
    """What the registry's page of a work says, a work nobody has asked for unless told otherwise."""
    world.registry[qid] = {
        "state": "known", "qid": qid, "title": "Fish Magic", "image": f"{COMMONS}/{qid}.jpg", "creators": [],
        "media": ["canvas"], "height_cm": 77.2, "width_cm": 98.4, "image_width": None, "image_height": None,
        "held_artwork_ids": [], "wanted": False, "asked": None,
        **facts,
    }  # fmt: skip


def a_search_that(ui, qid: str, **work) -> list:
    """The search behind a Keep, over, with this having become of the work; answers what was asked of it."""
    asked = []
    found = a_candidate(**{"work_id": f"c-{qid}", "wikidata_qid": qid, "keep": True, "resolution_status": "resolved", **work})

    def answer(route):
        asked.append(route.request.url)
        body = a_run_view(a_run(is_terminal=True, status="complete"), [found])
        route.fulfill(content_type="application/json", body=json.dumps(body))

    ui.page.route(re.compile(r"/api/runs/run-1$"), answer)
    return asked


ACTS = "#view .room .label-acts"
KEPT_SAID = "#view .room .keep-status"


def test_how_an_earlier_keep_went_is_said_after_a_reload(ui, world):
    """As the work's own page says it, for one question about the picture."""
    on_wikidata(world, "Q12")
    stand_at(ui, "sunset")
    walk_to(ui, "Fish Magic")
    expect(ui.page.locator(ACTS).get_by_role("button", name="Keep Fish Magic")).to_be_enabled()
    on_wikidata(world, "Q12", asked={"run_id": "run-1", "work_id": "c-Q12"})
    a_search_that(ui, "Q12", resolution_status="unresolved", unresolved_reason="not_held", not_kept_because="not_found")
    before = world.times("registry/works/Q12")

    ui.page.reload()

    expect(ui.page.locator(KEPT_SAID)).to_have_text("No copy of it could be found.")
    expect(ui.page.locator(ACTS).get_by_role("button", name="Try again to keep Fish Magic")).to_be_enabled()
    assert world.times("registry/works/Q12") == before + 1
    # And to another picture and back, which is one more visit and no more questions.
    door(ui, "Harbour").click()
    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    ui.page.go_back()
    expect(ui.page.locator(KEPT_SAID)).to_have_text("No copy of it could be found.")
    assert world.times("registry/works/Q12") == before + 1


def test_a_picture_come_to_by_its_address_is_asked_about_again_after_a_reload(ui, world):
    """Its page was read whole on the way in and is kept with the walk: what had been asked for then is not what is now."""
    on_wikidata(world, "Q12")
    ui.open("#discover?at=Q12")
    door(ui, "Harbour").click()
    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    ui.page.go_back()
    expect(ui.page.locator(ACTS).get_by_role("button", name="Keep Fish Magic")).to_be_enabled()
    on_wikidata(world, "Q12", asked={"run_id": "run-1", "work_id": "c-Q12"})
    a_search_that(ui, "Q12", resolution_status="unresolved", unresolved_reason="not_held", not_kept_because="not_found")

    ui.page.reload()

    expect(ui.page.locator(KEPT_SAID)).to_have_text("No copy of it could be found.")


def test_one_waiting_in_new_arrivals_says_why_it_waits(ui, world):
    """Its door says only that it waits. What is in doubt is the Keep's to say, and the room says it."""
    waiting = {"run_id": "run-1", "work_id": "c-Q12"}
    world.beyond["sunset"] = world.said({**world.fish, "state": "in_review", "in_review": waiting})
    on_wikidata(world, "Q12", asked={"run_id": "run-1", "work_id": "c-Q12"})
    a_search_that(ui, "Q12", not_kept_because="another_picture")
    stand_at(ui, "sunset", doors=None)

    door(ui, "Fish Magic").click()

    expect(ui.page.locator(KEPT_SAID)).to_have_text("It waits in New arrivals. None of the copies found is surely this picture.")


def test_one_on_the_wanted_list_says_so(ui, world):
    on_wikidata(world, "Q12", wanted=True)
    stand_at(ui, "sunset")

    door(ui, "Fish Magic").click()

    expect(ui.page.locator("#view .room .label-kicker")).to_have_text(
        "It is on your Wanted list. Pick any picture to go on from it."
    )


def test_one_that_became_theirs_meanwhile_is_theirs_where_it_stands(ui, world, services, a_player_shows):
    """Kept on another device, or found after the page was left: the walk still names it by Wikidata's item."""
    a_player_shows(services.display.survey_walls()[0].wall.id)
    on_wikidata(world, "Q12")
    stand_at(ui, "sunset")
    walk_to(ui, "Fish Magic")
    world.works.append({**held("fish"), "title": "Fish Magic", "wikidata_qid": "Q12"})
    on_wikidata(world, "Q12", held_artwork_ids=["fish"])

    ui.page.reload()

    expect(ui.page.locator(ACTS).get_by_role("button", name="Hang Fish Magic…")).to_be_visible()
    expect(ui.page.locator(KEPT_SAID)).to_have_text("It's yours.")
    here(ui, "fish")
    expect(ui.page.locator(WALK)).to_have_count(2)
    expect(ui.page.locator(f"{WALK}[aria-current='step']")).to_have_attribute("href", "#discover?at=fish")
    # It has been theirs a while, so no wall is offered for it as for one that has just come.
    ui.page.wait_for_load_state("networkidle")
    expect(ui.page.locator(".offer")).to_have_count(0)


def test_a_work_kept_here_offers_to_be_hung_as_every_other_of_theirs(ui, world, services, a_player_shows):
    """In the button's place and under the keyboard, with the doors it opened on still up."""
    a_player_shows(services.display.survey_walls()[0].wall.id)
    fish = {**held("fish"), "title": "Fish Magic", "wikidata_qid": "Q12"}
    on_wikidata(world, "Q12")
    world.beyond["Q12"] = world.said(world.gelmeroda)
    world.answers["gets"] = (200, {"run": {"run_id": "run-1"}, "skipped": []})
    stand_at(ui, "sunset")
    walk_to(ui, "Fish Magic")
    doors = ui.page.locator(f"{DOORS} .door-title").all_text_contents()  # one-shot: `walk_to` waits until these are up
    entries = ui.page.evaluate("() => history.length")
    a_search_that(ui, "Q12", verdict="accepted", artwork_id="fish")
    world.works.append(fish)

    ui.page.locator(ACTS).get_by_role("button", name="Keep Fish Magic").focus()
    ui.page.keyboard.press("Enter")

    hang = ui.page.locator(ACTS).get_by_role("button", name="Hang Fish Magic…")
    expect(hang).to_be_focused(timeout=10_000)
    expect(ui.page.locator(KEPT_SAID)).to_contain_text("It's yours.")
    expect(ui.page.locator(ACTS).get_by_role("button", name=re.compile("Kee?p"))).to_have_count(0)
    # A wall is offered for it, and *Hang…* beside it is the way to every other.
    offer = ui.page.locator(".offer")
    expect(offer.get_by_role("button", name=re.compile("^Hang Fish Magic on "))).to_be_visible()
    here(ui, "fish")
    assert ui.page.evaluate("() => history.length") == entries, "Back would lead to the picture it was"
    expect(ui.page.locator(f"{DOORS} .door-title")).to_have_text(doors)
    expect(ui.page.locator(f"{WALK}[aria-current='step']")).to_have_attribute("href", "#discover?at=fish")
    expect(ui.page.locator(ACTS).get_by_role("link", name="More about Fish Magic")).to_have_attribute(
        "href", re.compile("^#work/fish")
    )
    ui.page.keyboard.press("Enter")
    expect(ui.page.get_by_role("dialog")).to_contain_text("Fish Magic")

    # Gone on from and come back to, it is theirs.
    ui.page.keyboard.press("Escape")
    door(ui, "Gelmeroda").click()
    expect(ui.page.locator(NAME)).to_have_text("Gelmeroda")
    ui.page.go_back()
    expect(ui.page.locator(ACTS).get_by_role("button", name="Hang Fish Magic…")).to_be_visible()


def ground_for(ui, mat: str | None) -> re.Pattern:
    """The style of a room on this mat, or on none."""
    ground = ui.page.evaluate("async (mat) => (await import('/static/core/room.js')).roomFor(mat).ground", mat)
    return re.compile(re.escape(f"--ground: {ground};"))


def hear_the_mat(ui) -> None:
    """Have `matHeard` say when the page has acted on a mat's answer, so a test can say that nothing came of it."""
    ui.page.evaluate("""() => {
        const asking = window.fetch;
        window.fetch = async (...asked) => {
            const answer = await asking(...asked);
            if (!String(asked[0]).endsWith("/mat")) return answer;
            const read = answer.json.bind(answer);
            answer.json = async () => {
                const body = await read();
                // After everything the page does with the answer, which awaits nothing more.
                requestAnimationFrame(() => { window.matHeard = true; });
                return body;
            };
            return answer;
        };
    }""")


def test_a_picture_not_theirs_takes_a_room_of_its_own_once_it_is_there(ui, world):
    """The neutral room first, and then its own, eased; the masthead over it follows."""
    world.mats["Q12"] = BLUE
    world.hold("mat")
    stand_at(ui, "sunset")
    room = ui.page.locator("#view .room")
    door(ui, "Fish Magic").click()
    expect(ui.page.locator(NAME)).to_have_text("Fish Magic")
    expect(room).to_have_attribute("style", ground_for(ui, None))

    world.let_go("mat")

    expect(room).to_have_attribute("style", ground_for(ui, BLUE))
    expect(room).to_have_attribute("data-eases", "")
    expect(ui.page.locator("header.masthead")).to_have_attribute("style", ground_for(ui, BLUE))


def test_a_mat_that_comes_late_turns_no_other_pictures_room(ui, world):
    world.mats["Q12"] = BLUE
    world.hold("mat")
    stand_at(ui, "sunset")
    hear_the_mat(ui)
    room = ui.page.locator("#view .room")
    # Asked for once its picture is there, and left before the answer.
    with ui.page.expect_request("**/api/registry/works/Q12/mat"):
        door(ui, "Fish Magic").click()
    door(ui, "Harbour").click()
    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    expect(room).to_have_attribute("style", ground_for(ui, GREEN))

    world.let_go("mat")
    ui.page.wait_for_function("() => window.matHeard")

    assert ground_for(ui, GREEN).search(room.get_attribute("style"))  # one-shot: the late answer has been acted on by now
    # Its own room has it when they go back, with nothing asked again.
    ui.page.go_back()
    expect(ui.page.locator(NAME)).to_have_text("Fish Magic")
    expect(room).to_have_attribute("style", ground_for(ui, BLUE))
    assert world.times("/mat") == 1


def test_a_mat_that_cannot_be_had_leaves_the_neutral_room_and_says_nothing(ui, world):
    world.broken.add("mat")
    stand_at(ui, "sunset")
    hear_the_mat(ui)
    door(ui, "Fish Magic").click()
    expect(ui.page.locator(NAME)).to_have_text("Fish Magic")
    ui.page.wait_for_function("() => window.matHeard")

    expect(ui.page.locator("#view .room")).to_have_attribute("style", ground_for(ui, None))
    expect(ui.page.locator("#error")).to_be_hidden()


def test_a_picture_that_never_came_has_no_mat_to_ask_for(ui, world):
    ui.page.route(f"{COMMONS}/**", lambda route: route.abort())
    stand_at(ui, "sunset")
    door(ui, "Fish Magic").click()

    expect(ui.page.locator("#view .room .wander-centre .no-picture")).to_have_text("The picture could not be loaded")
    expect(door(ui, "Harbour")).to_have_count(1)
    assert world.times("/mat") == 0


def test_a_picture_not_theirs_stands_in_the_neutral_room_and_leads_on(ui, world):
    """Where its picture gives no mat."""
    world.beyond["Q12"] = world.said(offered("Q13", "Senecio", because("artist", "Paul Klee"), artist="Paul Klee", year=1922))
    stand_at(ui, "sunset")
    door(ui, "Fish Magic").click()
    expect(ui.page.locator(NAME)).to_have_text("Fish Magic")

    neutral = ui.page.evaluate("async () => (await import('/static/core/room.js')).roomFor(null).ground")
    expect(ui.page.locator("#view .room")).to_have_attribute("style", re.compile(re.escape(neutral)))
    # Its hand from the world, and strangers of theirs, each for a reason both works say.
    expect(door(ui, "Senecio").locator(".door-reason")).to_have_text("Also by Paul Klee")
    expect(door(ui, "Harbour").locator(".door-reason")).to_have_text("From the same few years: 1929")
    expect(door(ui, "Wave").locator(".door-reason")).to_have_text("Something else entirely")


def test_a_shared_address_of_a_work_that_is_theirs_by_now_opens_theirs(ui, world):
    world.registry["Q12"] = {"state": "known", "held_artwork_ids": ["harbour"], "creators": []}

    stand_at(ui, "Q12", doors=None)

    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    here(ui, "harbour")


@pytest.mark.parametrize(
    ("address", "registry", "said"),
    [
        ("gone", {}, "Nothing in your collection has this address."),
        ("Q404", {}, "Wikidata has no work at this address."),
        (
            "Q12",
            {"Q12": {"state": "unavailable", "held_artwork_ids": [], "creators": []}},
            "Wikidata, which knows it, did not answer.",
        ),
    ],
)
def test_an_address_with_no_picture_says_why_and_starts_somewhere_else(ui, world, address, registry, said):
    world.registry = registry
    ui.open(f"#discover?at={address}")

    expect(ui.view).to_contain_text(said)
    ui.page.get_by_role("link", name="Start somewhere else").click()
    expect(ui.page.locator("#view .room h1")).to_be_focused()


def test_a_work_with_no_picture_is_told_of_and_not_offered_to_look_at(ui, world):
    bare = {**held("bare"), "image": {"available": False, "note": "No image held."}, "picture": None}
    world.works.append(bare)
    stand_at(ui, "bare", doors=None)

    expect(ui.page.locator(NAME)).to_have_text("Bare")
    expect(ui.page.locator("#view .wander-centre .picture-absent")).to_be_visible()
    expect(ui.page.get_by_role("button", name="Look closely")).to_have_count(0)


# -- the walk ----------------------------------------------------------------------------


def walk_to(ui, *titles: str) -> None:
    for title in titles:
        door(ui, title).click()
        expect(ui.page.locator(NAME)).to_have_text(title)
        # The doors gone through stay up until the next ones are known, and a picture is never a door to itself.
        expect(door(ui, title)).to_have_count(0)
        expect(ui.page.locator(WAITING)).to_have_count(0)


def test_the_walk_is_kept_across_a_reload_and_each_step_is_a_way_back(ui, world):
    stand_at(ui, "sunset")
    expect(ui.page.locator("#view .walk")).to_have_count(0)
    walk_to(ui, "Harbour", "Cat")

    expect(ui.page.get_by_role("navigation", name="Your walk").get_by_role("listitem")).to_have_count(3)
    ui.page.reload()
    expect(ui.page.locator(WALK).locator("img")).to_have_count(3)
    assert ui.page.locator(f"{WALK} img").evaluate_all("(all) => all.map((each) => each.alt)") == [
        "Sunset, Paul Klee", "Harbour, Arthur Dove", "Cat, Painter of cat",
    ]  # fmt: skip
    expect(ui.page.locator(f"{WALK}[aria-current='step']")).to_have_attribute("href", "#discover?at=cat")

    ui.page.locator(WALK).nth(1).click()

    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    # Going back to a picture is not another step.
    expect(ui.page.locator(WALK)).to_have_count(3)
    expect(ui.page.locator(f"{WALK}[aria-current='step']")).to_have_attribute("href", "#discover?at=harbour")


def test_what_was_met_on_this_walk_gives_way_to_what_was_not(ui, world):
    stand_at(ui, "sunset")
    walk_to(ui, "Harbour")

    # Sunset is of Harbour's years, and is where they came from: it waits till last.
    expect(ui.page.locator("#view .doors .door-title").last).to_have_text("Sunset")


def test_a_walk_is_cleared_when_they_like(ui, world):
    stand_at(ui, "sunset")
    walk_to(ui, "Harbour")

    ui.page.get_by_role("button", name="Clear your walk").click()

    expect(ui.page.locator("#view .walk")).to_have_count(0)
    expect(ui.page.locator("#view .wander-doors [role='status']")).to_have_text("Your walk is cleared.")
    # The button is gone from under the keyboard, which stays where it was.
    expect(ui.page.get_by_role("link", name="Start somewhere else")).to_be_focused()
    ui.page.reload()
    expect(ui.page.locator(DOORS).first).to_be_visible()
    expect(ui.page.locator("#view .walk")).to_have_count(0)


# -- a theme of it -----------------------------------------------------------------------


def make_theme(ui):
    ui.page.get_by_role("button", name="Make a theme of it").click()
    return ui.page.get_by_role("dialog")


def test_a_walk_becomes_a_theme_of_what_is_theirs_and_what_is_kept_into_it(ui, world):
    world.themes = ("from paul klee to paul klee", "Paul Klee")
    stand_at(ui, "sunset")
    walk_to(ui, "Fish Magic")

    dialog = make_theme(ui)
    # Both are by one hand, and a theme of that name is there already.
    expect(dialog.get_by_label("Name")).to_have_value("Paul Klee 2")
    expect(dialog.get_by_label("Name")).to_be_focused()
    expect(dialog).to_contain_text(
        "1 work of yours joins it at once. 1 work you do not have is kept, and joins it when a good copy is found."
    )
    dialog.get_by_label("Name").fill("Klee, for the hall")
    ui.page.keyboard.press("Enter")

    expect(ui.page.get_by_role("dialog")).to_contain_text("Klee, for the hall is made")
    expect(ui.page.get_by_role("dialog")).to_contain_text("1 work is in it.")
    assert world.posted == [
        ("themes", {"name": "Klee, for the hall"}),
        ("themes/walked/works/bulk", {"artwork_ids": ["sunset"]}),
        ("gets", {"qids": ["Q12"], "theme_id": "walked", "keep": True}),
    ]
    ui.page.get_by_role("button", name="Open the theme").click()
    expect(ui.page).to_have_url(re.compile("#theme/walked"))


def test_a_theme_that_failed_half_way_is_finished_and_not_made_twice(ui, world):
    stand_at(ui, "sunset")
    walk_to(ui, "Fish Magic")
    world.answers["gets"] = (500, {"error": "Something broke."})

    dialog = make_theme(ui)
    make = dialog.get_by_role("button", name="Make theme")
    make.click()
    assert ui.said_beside(make).startswith("Couldn't make Paul Klee: the server failed while doing it")

    world.answers = {"gets": (200, {"run": None, "skipped": [{"qid": "Q12", "reason": "not_found"}]})}
    make.click()

    expect(ui.page.get_by_role("dialog")).to_contain_text("Paul Klee is made")
    # By name, and why: a walk of ten must not lose one in a count.
    expect(ui.page.get_by_role("dialog").get_by_role("listitem")).to_have_text(
        ["Fish Magic: Wikidata has no such work, so there is nothing to look for."]
    )
    assert [path for path, _ in world.posted] == ["themes", "themes/walked/works/bulk", "gets", "gets"]


LONGEST = 60


@pytest.fixture
def long_walk(ui, world) -> list[str]:
    """The longest walk there can be, none of it theirs: more works than one Get may ask for."""
    steps = [offered(f"Q{900 + at}", f"Step {at}") for at in range(LONGEST)]
    ui.open("#settings")
    ui.page.evaluate("(steps) => sessionStorage.setItem('arrt.walk', JSON.stringify(steps))", steps)
    stand_at(ui, "Q959", doors=None)
    expect(ui.page.locator(WALK)).to_have_count(LONGEST)
    return [step["qid"] for step in steps]


def asked_for(world) -> list[list[str]]:
    return [body["qids"] for path, body in world.posted if path == "gets"]


def test_the_longest_walk_becomes_a_theme_of_all_of_it(ui, world, long_walk):
    dialog = make_theme(ui)
    dialog.get_by_role("button", name="Make theme").click()

    expect(ui.page.get_by_role("dialog")).to_contain_text("is made")
    expect(ui.page.get_by_role("dialog")).to_contain_text(f"{LONGEST} works join when a good copy is found")
    assert asked_for(world) == [long_walk[:MAX_ITEMS_PER_GET], long_walk[MAX_ITEMS_PER_GET:]]
    assert all(body["theme_id"] == "walked" and body["keep"] for path, body in world.posted if path == "gets")


@pytest.mark.parametrize("refused", ["the first", "the last"])
def test_the_part_of_a_walk_that_was_refused_is_said_and_asked_for_again_alone(ui, world, long_walk, refused):
    """The rest is asked for whichever part it was, and what was taken is not asked for twice."""
    first, last = long_walk[:MAX_ITEMS_PER_GET], long_walk[MAX_ITEMS_PER_GET:]
    left = first if refused == "the first" else last
    world.unaskable = {left[3]}

    dialog = make_theme(ui)
    make = dialog.get_by_role("button", name="Make theme")
    make.click()
    assert ui.said_beside(make) == (
        f"Couldn't make Lyonel Feininger: the theme is there, and {LONGEST - len(left)} works join it when a good copy is "
        f"found, but {len(left)} works were not asked for: {COULD_NOT_ASK}"
    )
    assert asked_for(world) == [first, last]

    world.unaskable = set()
    make.click()
    expect(ui.page.get_by_role("dialog")).to_contain_text(f"{LONGEST} works join when a good copy is found")
    assert asked_for(world) == [first, last, left]
    assert [path for path, _ in world.posted].count("themes") == 1


def test_a_walk_none_of_which_could_be_asked_for_is_still_a_theme(ui, world):
    """Refused whole, after the theme was made: nothing says that nothing was changed."""
    stand_at(ui, "sunset")
    walk_to(ui, "Fish Magic")
    world.unaskable = {"Q12"}

    make = make_theme(ui).get_by_role("button", name="Make theme")
    make.click()

    assert ui.said_beside(make) == (f"Couldn't make Paul Klee: the theme is there, but 1 work was not asked for: {COULD_NOT_ASK}")


def test_a_refused_name_is_said_in_the_dialog_and_can_be_changed(ui, world):
    stand_at(ui, "sunset")
    walk_to(ui, "Harbour")
    world.answers["themes"] = (400, {"error": "There is already a theme called that."})

    dialog = make_theme(ui)
    make = dialog.get_by_role("button", name="Make theme")
    make.click()

    assert "There is already a theme called that. Nothing was changed." in ui.said_beside(make)
    expect(dialog.get_by_label("Name")).to_be_editable()


# -- where it starts ---------------------------------------------------------------------


def test_a_visit_starts_on_a_picture_and_a_reload_keeps_it(ui, world):
    ui.open("#discover")
    expect(ui.page).to_have_url(re.compile(r"#discover\?at=\w+$"))
    name = ui.page.locator(NAME).inner_text()  # one-shot: the name it started on, read once the address says it settled

    ui.page.reload()

    expect(ui.page.locator(NAME)).to_have_text(name)


def test_todays_finds_are_somewhere_to_start(ui, world):
    world.works = []
    world.finds = [offered("Q12", "Fish Magic", because("artist", "Paul Klee"), artist="Paul Klee")]

    ui.open("#discover")

    expect(ui.page.locator(NAME)).to_have_text("Fish Magic")
    here(ui, "Q12")


def test_an_empty_library_waits_for_todays_finds_and_goes_on_among_them(ui, world):
    """The first minute: nothing held, finds that take a while, and a Wikidata that does not answer."""
    world.works = []
    world.finds = [offered(f"Q{number}", f"Find {number}", because("chosen")) for number in range(21, 29)]
    world.broken.add("beyond")
    world.hold("finds")
    ui.open("#discover")
    ui.page.wait_for_timeout(
        900
    )  # sleep: proves an empty library waits past FINDS_WAIT_MS, which is what a library with pictures waits
    expect(ui.view).not_to_contain_text("There is no picture to start from yet.")

    world.let_go("finds")

    expect(ui.page.locator(NAME)).to_have_text(re.compile(r"^Find 2\d$"))
    expect(ui.page.locator(DOORS)).to_have_count(5)
    expect(ui.page.locator("#view .door-reason").first).to_have_text("Chosen for today")


def test_finds_that_do_not_come_hold_nothing_up(ui, world):
    world.hold("finds")

    ui.open("#discover")

    expect(ui.page.locator(NAME)).to_be_visible()


def test_starting_somewhere_else_is_somewhere_else_and_back_returns(ui, world):
    world.works = [world.sunset, world.harbour]
    world.related = {}
    stand_at(ui, "sunset", doors=None)

    ui.page.get_by_role("link", name="Start somewhere else").click()

    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    here(ui, "harbour")
    expect(ui.page.locator(NAME)).to_be_focused()
    # Somewhere else to start is not a step of the walk they were on.
    expect(ui.page.locator("#view .walk")).to_have_count(0)
    ui.page.go_back()
    expect(ui.page.locator(NAME)).to_have_text("Sunset")


def test_with_no_picture_anywhere_the_page_offers_the_other_ways(ui, world):
    world.works = []

    ui.open("#discover")

    expect(ui.view).to_contain_text("There is no picture to start from yet.")
    expect(ui.view.get_by_role("link", name="Look through topics")).to_be_visible()
    expect(ui.page.locator("#error")).to_be_hidden()


# -- under the room ----------------------------------------------------------------------


@pytest.mark.parametrize(("typed", "asked"), [("winter light", "winter light"), ("", "More like Paul Klee, but quieter")])
def test_one_line_opens_ask_with_the_words_in_it_and_sends_nothing(ui, world, typed, asked):
    stand_at(ui, "sunset")
    line = ui.page.get_by_label("Or say what you're in the mood for")
    expect(line).to_have_attribute("placeholder", "More like Paul Klee, but quieter")
    line.fill(typed)
    line.press("Enter")

    expect(ui.page.locator("#ask-words")).to_have_value(asked)
    assert world.posted == []


def test_the_line_speaks_of_the_picture_in_the_room(ui, world):
    stand_at(ui, "sunset")
    walk_to(ui, "Harbour")

    expect(ui.page.get_by_label("Or say what you're in the mood for")).to_have_attribute(
        "placeholder", "More like Arthur Dove, but quieter"
    )


def test_ask_is_not_offered_where_it_cannot_answer(ui, world):
    world.ask = False
    ui.serve(
        "**/api/artists",
        {"artists": [{"artist": an_artist().model_dump(mode="json"), "held": 3, "pictured_artwork_id": "sunset"}]},
    )
    stand_at(ui, "sunset")

    expect(ui.page.get_by_role("heading", name="Ways in")).to_be_visible()
    expect(ui.page.locator("#mood")).to_have_count(0)


def test_ways_in_are_pictures_of_topics_and_artists(ui, world):
    ui.serve(
        "**/api/topics",
        {
            "state": "known",
            "note": None,
            "kinds": [
                {
                    "kind": "movement",
                    "topics": [{"qid": "Q80113", "label": "expressionism", "works": 2}],
                    "offered": [{"qid": "Q37853", "label": "Baroque"}],
                }
            ],
        },
    )
    ui.serve(
        "**/api/topics/Q80113",
        {
            "state": "known",
            "note": None,
            "qid": "Q80113",
            "label": "expressionism",
            "kinds": ["movement"],
            "works": [world.works[4]],
        },
    )
    ui.page.route("**/api/topics/Q37853/works", lambda route: route.abort())
    ui.serve(
        "**/api/artists",
        {"artists": [{"artist": an_artist().model_dump(mode="json"), "held": 3, "pictured_artwork_id": "poplars"}]},
    )
    stand_at(ui, "sunset")

    ways = ui.page.get_by_role("region", name="Ways in").locator("li")
    expect(ways).to_have_count(3)
    expect(ways.locator(".way-name")).to_have_text(["Expressionism", "Salvador Dalí", "Baroque"])
    ways.first.scroll_into_view_if_needed()
    expect(ways.nth(0).locator("img")).to_have_attribute("src", "/api/works/wave/thumbnail")
    expect(ways.nth(1).locator("img")).to_have_attribute("src", "/api/works/poplars/thumbnail")
    # A picture that did not come is said, in a place of the size it would have had.
    expect(ways.nth(2)).to_contain_text("Wikidata did not answer")
    heights = ways.locator(".way-picture").evaluate_all("(all) => all.map((each) => each.offsetHeight)")
    assert len(set(heights)) == 1
    ways.first.get_by_role("link").click()
    expect(ui.page).to_have_url(re.compile("#topic/Q80113"))


#: Every picture hung on the page, however it is named; not the walk's, which are the way back.
HUNG = "#view .wander-centre .picture img, #view .doors .picture img, #view .ways .picture img"


def ways_in(ui, world, topics: dict[str, list[dict]], artists: dict[str, str] | None = None) -> None:
    """The movements the library holds, by name, each with its works here; and the artists, each by the work it is pictured by."""
    listed = [
        {"qid": f"Q80{number}", "label": label, "works": len(works)} for number, (label, works) in enumerate(topics.items())
    ]
    ui.serve("**/api/topics", {"state": "known", "note": None, "kinds": [{"kind": "movement", "topics": listed, "offered": []}]})
    for topic, works in zip(listed, topics.values(), strict=True):
        ui.serve(
            f"**/api/topics/{topic['qid']}",
            {"state": "known", "note": None, "qid": topic["qid"], "label": topic["label"], "kinds": ["movement"], "works": works},
        )
    ui.serve(
        "**/api/artists",
        {
            "artists": [
                {
                    "artist": an_artist(name=name, artist_id=f"by-{key}").model_dump(mode="json"),
                    "held": 2,
                    "pictured_artwork_id": key,
                }
                for name, key in (artists or {}).items()
            ]
        },
    )


def way(ui, name: str):
    return ui.page.get_by_role("region", name="Ways in").get_by_role("link", name=re.compile(f"^{name}"))


def pictures_hung(ui) -> list[str]:
    return ui.page.locator(HUNG).evaluate_all("(all) => all.map((image) => image.getAttribute('src').split('?')[0])")


def test_no_picture_stands_on_the_page_twice(ui, world):
    """Of a way whose own are all up already another is shown, and one with no other says its name."""
    wave, poplars = world.works[4], world.works[5]
    ways_in(
        ui,
        world,
        # Each could be shown by the wave alone, or by a picture that is in the room.
        {"Cubism": [wave, world.harbour], "Orphism": [wave]},
        {"Paul Klee": "sunset", "Arthur Dove": "harbour"},
    )
    # Wikidata's first for Cubism is at a door above, under its own item.
    beyond = [
        {**world.fish, "creators": [], "held_artwork_ids": [], "image_doubted": False},
        {**offered("Q21", "Violin"), "creators": [], "held_artwork_ids": [], "image_doubted": False},
    ]
    ui.serve("**/api/topics/Q800/works", {"state": "known", "note": None, "complete": True, "works": beyond})
    ui.page.route(
        re.compile(r"/api/works\?.*artist_id=by-"),
        lambda route: route.fulfill(
            content_type="application/json",
            body=json.dumps(
                {**a_listing([]), "works": [world.sunset, poplars] if "by-sunset" in route.request.url else [world.harbour]}
            ),
        ),
    )
    stand_at(ui, "sunset")
    way(ui, "Cubism").scroll_into_view_if_needed()

    expect(way(ui, "Orphism").locator("img")).to_have_attribute("src", "/api/works/wave/thumbnail")
    expect(way(ui, "Cubism").locator("img")).to_have_attribute("src", re.compile("/Q21.jpg"))
    expect(way(ui, "Paul Klee").locator("img")).to_have_attribute("src", "/api/works/poplars/thumbnail")
    # Nothing left for this one: its name, large, in the place of a picture, and said once to who is read to.
    named = way(ui, "Arthur Dove")
    expect(named.locator(".way-plate")).to_have_text("Arthur Dove")
    expect(named.locator("img")).to_have_count(0)
    expect(named).to_have_accessible_name("Arthur Dove 2 works")
    places = ui.page.locator("#view .way-picture")
    assert len(set(places.evaluate_all("(all) => all.map((each) => each.offsetHeight)"))) == 1
    hung = pictures_hung(ui)
    assert len(hung) == len(set(hung)) == 9


def test_a_step_that_puts_a_way_s_picture_in_the_room_gives_that_way_another(ui, world):
    wave, poplars = world.works[4], world.works[5]
    world.related["harbour"].append((wave, because("subject", "sea")))
    ways_in(ui, world, {"Cubism": [wave, poplars], "Orphism": [wave]})
    ui.serve("**/api/topics/Q801/works", {"state": "known", "note": None, "complete": True, "works": []})
    stand_at(ui, "sunset")
    way(ui, "Cubism").scroll_into_view_if_needed()
    expect(way(ui, "Cubism").locator("img")).to_have_attribute("src", "/api/works/poplars/thumbnail")
    expect(way(ui, "Orphism").locator("img")).to_have_attribute("src", "/api/works/wave/thumbnail")
    tall = ui.page.locator("#view .ways").evaluate("(list) => list.offsetHeight")

    walk_to(ui, "Harbour")

    expect(door(ui, "Wave")).to_have_count(1)
    expect(way(ui, "Orphism").locator(".way-plate")).to_have_text("Orphism")
    # One whose picture is still its own keeps it, and the page is as tall as it was.
    expect(way(ui, "Cubism").locator("img")).to_have_attribute("src", "/api/works/poplars/thumbnail")
    assert ui.page.locator("#view .ways").evaluate("(list) => list.offsetHeight") == tall

    # And it has its picture again once the room has let it go.
    ui.page.go_back()
    expect(ui.page.locator(NAME)).to_have_text("Sunset")
    expect(way(ui, "Orphism").locator("img")).to_have_attribute("src", "/api/works/wave/thumbnail")


# -- a phone -----------------------------------------------------------------------------


def test_on_a_phone_the_doors_run_in_a_row_of_their_own_and_the_page_stays_put(ui, world):
    ui.page.set_viewport_size({"width": 390, "height": 844})
    world.sunset["title"] = (
        "A Sunset over the Harbour at Low Tide, Seen from the Window of a House Since Pulled Down, with Two Boats and a Dog, 1930"
    )
    world.works[2].update(picture={"width": 3000, "height": 1000})
    world.works[3].update(picture={"width": 1000, "height": 2200})
    stand_at(ui, "sunset")
    door(ui, "Harbour").click()
    expect(ui.page.locator(NAME)).to_have_text("Harbour")
    expect(ui.page.locator(WALK)).to_have_count(2)

    assert ui.page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")


def test_every_way_on_is_a_fingers_width(browser, server_url):
    context = browser.new_context(has_touch=True, is_mobile=True, viewport={"width": 390, "height": 844})
    try:
        ui = Ui(context.new_page(), server_url)
        world = World(ui)
        # The narrowest a picture on the walk can be.
        world.sunset["picture"] = {"width": 1000, "height": 2200}
        stand_at(ui, "sunset")
        door(ui, "Harbour").click()
        expect(ui.page.locator(WALK)).to_have_count(2)

        small = ui.page.locator("#view").evaluate(
            "(view) => [...view.querySelectorAll('button, a.action, a.door, a.link, .walk a, #mood')]"
            ".map((each) => [each.textContent || each.outerHTML.slice(0, 60), each.getBoundingClientRect()])"
            ".filter(([, at]) => at.height < 43.5 || at.width < 43.5).map(([name, at]) => `${name}: ${at.width} by ${at.height}`)"
        )
        assert small == []
    finally:
        context.close()
