"""New arrivals in a real browser: what Arrt is unsure of, looked at one picture at a time.

Held here: that a picture says why it is here and what is in doubt, that only *Keep* and
*Pass* decide anything and each can be taken back for exactly as long as it can be, that
scans are told apart by what differs between them and compared in one place, and that
several can be chosen from all of them together. The verdicts are answered by the test
(`Door`), which is what lets it say what was sent, when, and in what order.
"""

import io
import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from page_ui import Ui
from payloads import a_candidate, a_candidate_page, a_card, a_run, a_verdict, an_instance, an_instance_listing
from PIL import Image
from playwright.sync_api import expect

from arrt.http.models import FitOut, RunListOut
from arrt.library.services.quality import Fit
from arrt.persistence.discovery_records import NotKept

PHONE = {"width": 390, "height": 844}

#: Longer than a decision is held before it is sent, and well inside that.
HELD_AND_MORE = 11_000
STILL_HELD = 4_000

KEEP = ".arrival-acts button.action:not(.quiet)"
PASS = ".arrival-acts button[aria-keyshortcuts='P']"
TITLE = ".arrival .label-title"
SAID = ".arrivals-said"
UNDO = "button.arrivals-undo"
#: Where a failure is said that has no button left to be said beside.
ELSEWHERE = "#failures-elsewhere"


def an_arrival(name: str, *, title: str | None = None, artist: str | None = "Salvador Dalí", scans=None, **work):
    """One work waiting, `(card, scans)`, with one good scan unless told otherwise."""
    fields = {"provenance": "chosen", "title": title or f"Study {name}", "artist": artist} | work
    candidate = a_candidate(work_id=name, **fields)
    if scans is None:
        scans = [a_scan(name)]
    shown = next((scan for scan in scans if scan.is_selected), scans[0] if scans else None)
    return a_card(candidate, shown, instances_held=len(scans), instances_surviving=len(scans)), scans


def a_scan(work_id: str, name: str = "a", **fields):
    return an_instance(image_id=f"{work_id}-{name}", work_id=work_id, **({"confidence": 0.99} | fields))


def a_picture(colour=(120, 98, 74), size=(480, 360)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


class Door:
    """The server's half of New arrivals: the Gets holding works, their scans, and what is decided on.

    `sent` is every write in the order it came, as `(what, id, body)`. `refuse` names
    works whose verdict is answered with an error.
    """

    def __init__(self, ui, gets, *, pictures=None, refuse=()):
        self.ui = ui
        self.gets = gets
        self.sent = []
        self.listed = []
        self.refuse = set(refuse)
        self.pictures = pictures or {}
        self.works = {card.work.work_id: (card, scans) for _, arrivals in gets for card, scans in arrivals}
        page = ui.page
        page.route("**/api/runs?awaiting=true", self._runs)
        page.route(re.compile(r"/api/runs/[^/]+/candidates"), self._candidates)
        page.route(re.compile(r"/api/candidates/[^/]+/images"), self._scans)
        page.route(re.compile(r"/api/candidates/[^/?]+$"), self._one)
        page.route(re.compile(r"/api/candidates/[^/]+/(verdict|want)"), self._decide)
        page.route(re.compile(r"/api/candidate-images/[^/]+/(select|reject)"), self._scan_act)
        page.route(re.compile(r"/api/candidate-images/[^/]+/preview"), self._picture)

    def decided(self) -> set:
        return {name for what, name, _ in self.sent if what in ("verdict", "want") and name not in self.refuse}

    def _waits(self, card) -> bool:
        return card.work.verdict == "pending" and card.work.work_id not in self.decided()

    def _as_it_stands(self, card):
        """A Get lists every work it found, those already decided on among them."""
        if self._waits(card) or card.work.verdict != "pending":
            return card
        return card.model_copy(update={"work": card.work.model_copy(update={"verdict": "accepted", "decided": True})})

    def _runs(self, route):
        counts = {run.run_id: sum(self._waits(card) for card, _ in arrivals) for run, arrivals in self.gets}
        runs = [run for run, _ in self.gets if counts[run.run_id]]
        listing = RunListOut(
            runs=runs,
            count=len(runs),
            total=len(runs),
            truncated=False,
            awaiting_works=sum(counts.values()),
            awaiting={run.run_id: counts[run.run_id] for run in runs},
        )
        self._answer(route, listing.model_dump(mode="json"))

    def _candidates(self, route):
        run_id, offset = re.search(r"/runs/([^/]+)/candidates(?:\?offset=(\d+))?", route.request.url).groups()
        self.listed.append((run_id, int(offset or 0)))
        run, arrivals = next((run, arrivals) for run, arrivals in self.gets if run.run_id == run_id)
        cards, start = [self._as_it_stands(card) for card, _ in arrivals], int(offset or 0)
        page = cards[start : start + 30]
        body = a_candidate_page(page, run=run, total=len(cards), truncated=start + 30 < len(cards), offset=start)
        self._answer(route, body)

    def _scans(self, route):
        card, scans = self.works[re.search(r"/candidates/([^/]+)/images", route.request.url).group(1)]
        self._answer(route, an_instance_listing(scans, work=card.work))

    def _one(self, route):
        card, _ = self.works[re.search(r"/candidates/([^/?]+)$", route.request.url).group(1)]
        self._answer(route, card.model_dump(mode="json"))

    def _decide(self, route):
        name, what = re.search(r"/candidates/([^/]+)/(verdict|want)", route.request.url).groups()
        self.sent.append((what, name, json.loads(route.request.post_data or "{}")))
        if name in self.refuse:
            self._answer(route, {"error": "That work cannot be kept just now."}, 400)
            return
        verdict = self.sent[-1][2].get("verdict", "wanted")
        artwork = f"held-{name}" if verdict == "accepted" else None
        self._answer(route, a_verdict(a_candidate(work_id=name, verdict=verdict), artwork_id=artwork))

    def _scan_act(self, route):
        name, what = re.search(r"/candidate-images/([^/]+)/(select|reject)", route.request.url).groups()
        self.sent.append((what, name, json.loads(route.request.post_data or "{}")))
        self._answer(route, {})

    def _picture(self, route):
        name = re.search(r"/candidate-images/([^/]+)/preview", route.request.url).group(1)
        body = self.pictures.get(name, a_picture())
        if body is None:
            route.fulfill(status=404, content_type="application/json", body='{"error": "No such picture."}')
        else:
            route.fulfill(status=200, content_type="image/jpeg", body=body)

    def _answer(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))


def a_get(*arrivals, run_id="get-1", **run):
    return a_run(run_id=run_id, status="completed", is_terminal=True, **({"kind": "get", "intent": None} | run)), list(arrivals)


def at_the_door(ui, *gets, view="", clock=False, **answers) -> Door:
    door = Door(ui, gets, **answers)
    if clock:
        ui.page.clock.install()
    ui.open(f"#to_review{view}")
    ui.page.locator("#view :is(.arrival .label-title, .arrivals-together, .empty)").first.wait_for()
    return door


def three(ui, **options) -> Door:
    return at_the_door(ui, a_get(an_arrival("one"), an_arrival("two"), an_arrival("three")), **options)


def showing(ui, title: str) -> None:
    expect(ui.page.locator(TITLE)).to_have_text(title)


# -- why it is here, and what is in doubt ------------------------------------------------------------


def in_the_client(ui, script: str, given):
    """`script`, a function's body over `m` (`core/arriving.js`) and `given`, answered by the shipped module."""
    ui.open("#settings")
    return ui.page.evaluate(
        "async (given) => { const m = await import('/static/core/arriving.js'); return ((m, given) => {"
        + script
        + "})(m, given); }",
        given,
    )


def test_why_a_picture_is_here_is_one_true_line(ui):
    watch, asked = {"watch_id": "w", "intent": "klee"}, {"watch_id": None, "intent": "quiet interiors"}
    no_words = {"watch_id": None, "intent": None}
    long = {"watch_id": None, "intent": "tall narrow pictures of towers " * 9}
    cases = [
        ({"provenance": "proposed"}, watch, "From your Watch for “klee”"),
        ({"provenance": "chosen", "keep": True}, no_words, "You asked to keep it"),
        ({"provenance": "chosen", "keep": False}, no_words, "You chose it"),
        ({"provenance": "proposed"}, asked, "You asked for “quiet interiors”"),
        ({"provenance": "proposed"}, no_words, "You asked for it"),
        (
            {"provenance": "offered", "offered_by": "artic"},
            asked,
            "Offered by Art Institute of Chicago when you asked for “quiet interiors”",
        ),
    ]
    given = [{"card": {"work": work}, "run": run} for work, run, _ in cases]

    assert in_the_client(ui, "return given.map(m.whyHere);", given) == [words for *_, words in cases]
    # A person's own words, cut at a word where they run on.
    [cut] = in_the_client(ui, "return given.map(m.whyHere);", [{"card": {"work": {"provenance": "proposed"}}, "run": long}])
    assert cut.endswith("…”")
    assert len(cut) < 120


def test_each_reason_the_server_gives_is_said_in_words_and_once(ui):
    """Every way a search falls short, and a doubt the scan shows that the server did not name."""
    sure = {"confidence": 0.99, "fit": {"verdict": "meets_minimum"}}
    one = {"instances_held": 1, "instances_surviving": 1, "shown": sure}
    of = [{"work": {"confirmation": "confirmed", "not_kept_because": reason.value}, **one} for reason in NotKept]
    said = in_the_client(ui, "return given.map((card) => m.doubtsOf(card).map(({ words }) => words));", of)
    for reason, words in zip(NotKept, said, strict=True):
        assert len(words) == 1, f"{reason} is said as {words}"
        assert reason.value not in words[0]
        assert "not sure of it" not in words[0], f"{reason} has no words of its own"

    unnamed = {"work": {"confirmation": "confirmed", "not_kept_because": None}, **one}
    cases = {
        "nothing in doubt": (unnamed, []),
        "a small scan": ({**unnamed, "shown": {**sure, "fit": {"verdict": "below_minimum"}}}, ["below_minimum"]),
        "one of something else": ({**unnamed, "shown": {**sure, "shows_picture": False}}, ["another_picture"]),
        "one nobody compared": ({**unnamed, "shown": {**sure, "shows_picture": None}}, []),
        "a doubtful one": ({**unnamed, "shown": {**sure, "confidence": 0.94}}, ["doubtful_match"]),
        "the server's and the scan's are one": (
            {
                "work": {"confirmation": "confirmed", "not_kept_because": "doubtful_match"},
                **one,
                "shown": {**sure, "confidence": 0.5},
            },
            ["doubtful_match"],
        ),
        "every scan turned down": ({**unnamed, "instances_surviving": 0, "shown": None}, ["all_turned_down"]),
        "none found": ({**unnamed, "instances_held": 0, "instances_surviving": 0, "shown": None}, ["not_found"]),
        "a work nobody can place": ({**one, "work": {"confirmation": "unconfirmed", "not_kept_because": None}}, ["unconfirmed"]),
    }
    kinds = in_the_client(
        ui,
        "return given.map((card) => m.doubtsOf(card).map(({ kind }) => kind));",
        [card for card, _ in cases.values()],
    )
    assert dict(zip(cases, kinds, strict=True)) == {name: wanted for name, (_, wanted) in cases.items()}


def test_a_picture_comes_with_its_label_why_and_what_is_in_doubt(ui):
    small = a_scan("one", width=900, height=600, fit=FitOut(verdict=Fit.BELOW_MINIMUM.value))
    at_the_door(ui, a_get(an_arrival("one", title="Mountain Lake", scans=[small], keep=True, not_kept_because="below_minimum")))

    showing(ui, "Mountain Lake")
    side = ui.page.locator(".arrival-side")
    expect(side.locator(".label-kicker")).to_have_text("You asked to keep it")
    expect(side).to_contain_text("Salvador Dalí")
    expect(side.locator(".arrival-doubts p")).to_have_text(["The best copy found is 900 × 600 px, too small for a wall."])
    expect(side.locator(".arrival-scan-line")).to_have_text("Art Institute of Chicago, 900 × 600 px")
    # Nothing to go on to, so no way there is offered.
    expect(ui.page.get_by_role("button", name="Next")).to_have_count(0)


def test_a_picture_s_label_says_when_it_was_made_and_of_what_and_that_it_is_held_already(ui, services, seeded_service):
    held = next(e.artwork for e in seeded_service.list_artworks().entries if e.artwork.title == "The Persistence of Memory")
    card, scans = an_arrival("one", title="Untitled (Desert Landscape)")
    card = card.model_copy(update={"date_created": "1934", "medium": "Oil on panel", "held_artwork_id": held.id})
    at_the_door(ui, a_get((card, scans)))

    showing(ui, "Untitled (Desert Landscape)")
    side = ui.page.locator(".arrival-side")
    expect(side.locator(".label-facts span")).to_have_text(["1934", "Oil on panel"])
    expect(side.locator(".arrival-doubts [data-doubt=already_held]")).to_have_text(
        "You may already have this one. See the one you have"
    )
    side.get_by_role("link", name="See the one you have").click()
    ui.page.wait_for_function("(id) => window.location.hash.startsWith(`#work/${id}`)", arg=held.id)


def test_what_is_not_known_leaves_no_trace(ui):
    """No artist, no scan and no picture: a title, what is so, and no empty places."""
    at_the_door(
        ui,
        a_get(
            an_arrival(
                "one", title="Tall Panel", artist=None, scans=[], resolution_status="unresolved", not_kept_because="not_found"
            )
        ),
    )

    showing(ui, "Tall Panel")
    side = ui.page.locator(".arrival-side")
    expect(side.locator(".arrival-doubts p")).to_have_text(["No copy of it was found."])
    expect(side.locator(".arrival-scan-line")).to_be_hidden()
    expect(ui.page.get_by_role("button", name="Look closely")).to_have_count(0)
    expect(ui.view).not_to_contain_text(re.compile(r"null|undefined|unknown", re.IGNORECASE))


COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/Three%20Flags.jpg"

#: What every page says beside a picture Commons files as one of something else.
NOT_IT = "This may not be a picture of the work itself."


def nothing_came_of(name: str, *, pictured: bool = True, doubted: bool | None = False, **work):
    """A work somebody asked to keep, and no copy of it, with the picture Wikidata has of it."""
    nothing = {"scans": [], "keep": True, "resolution_status": "unresolved", "not_kept_because": "not_found"}
    card, scans = an_arrival(name, **{**nothing, **work})
    pressed = {"registry_image": COMMONS if pictured else None, "registry_image_doubted": doubted}
    return card.model_copy(update=pressed), scans


def test_a_work_no_copy_came_of_shows_the_picture_that_was_pressed(ui):
    """And says of it that no copy came: it is Wikidata's to show, and not one to keep."""
    ui.page.route(f"{COMMONS}**", lambda route: route.fulfill(content_type="image/jpeg", body=a_picture(size=(400, 200))))
    at_the_door(ui, a_get(nothing_came_of("one", title="Three Flags")))

    showing(ui, "Three Flags")
    expect(ui.page.locator(".arrival > .picture img")).to_have_attribute("src", re.compile(re.escape(COMMONS)))
    expect(ui.page.locator(".arrival-doubts p")).to_have_text(["No copy of it was found."])
    expect(ui.page.locator(".arrival-scan-line")).to_have_text("This is the picture Wikidata shows of it.")
    expect(ui.page.locator(KEEP)).to_have_text("Add to Wanted")

    # Nothing speaks against it, so nothing is said of that.
    expect(ui.view).not_to_contain_text("may not be a picture of the work")

    # There is no scan to judge, so looking is among the quieter acts.
    expect(ui.page.get_by_role("button", name="Look closely")).to_have_count(0)
    more = ui.page.get_by_role("button", name="More acts on this picture")
    more.click()
    ui.page.get_by_role("menuitem", name="Look closely").click()
    expect(ui.page.locator("dialog[open]")).to_be_visible()
    ui.page.keyboard.press("Escape")
    expect(more).to_be_focused()


@pytest.mark.parametrize("view", ["", "?view=all"], ids=["one at a time", "all together"])
def test_wikidata_s_picture_that_may_not_be_of_the_work_is_shown_and_said_so(ui, view):
    """As on every other page that shows it, and only where it was looked into and something speaks against it."""
    ui.page.route(f"{COMMONS}**", lambda route: route.fulfill(content_type="image/jpeg", body=a_picture(size=(400, 200))))
    card, scans = an_arrival("found", title="Swans")
    found = (card.model_copy(update={"registry_image": COMMONS, "registry_image_doubted": True}), scans)
    doubted = nothing_came_of("one", title="Guernica", doubted=True)
    unseen = nothing_came_of("two", title="Three Flags", doubted=None)
    at_the_door(ui, a_get(found, doubted, unseen), view=view)
    said = {"Swans": 0, "Guernica": 1, "Three Flags": 0}

    for title, times in said.items():
        if view:
            tile = ui.page.locator(".arrivals-wall .hang li", has_text=title)
            expect(tile.get_by_text(NOT_IT)).to_have_count(times)
            continue
        showing(ui, title)
        expect(ui.page.locator(".arrival-side .label-doubt")).to_have_text([NOT_IT] * times)
        ui.page.keyboard.press("ArrowRight")


def test_the_museums_that_could_not_be_asked_are_named_with_when_arrt_asks_again(ui):
    ui.page.route(f"{COMMONS}**", lambda route: route.fulfill(content_type="image/jpeg", body=a_picture(size=(400, 200))))
    at = "2026-12-24T23:45:00+00:00"
    waits = {"resolution_status": "pending", "not_kept_because": "not_asked", "not_asked_of": ["commons"]}
    at_the_door(ui, a_get(nothing_came_of("one", **waits, asked_again_at=at)))

    clock = ui.page.evaluate("async (at) => (await import('/static/core/dates.js')).clockTime(at)", at)
    expect(ui.page.locator(".arrival-doubts p")).to_have_text(
        [f"Wikimedia Commons could not be asked just now. Arrt asks again by itself at about {clock}."]
    )
    expect(ui.page.locator(".arrival-scan-line")).to_have_text("No copy yet. This is the picture Wikidata shows of it.")


@pytest.mark.parametrize("view", ["", "?view=all"], ids=["one at a time", "all together"])
def test_what_there_is_to_look_at_comes_before_what_no_copy_came_of(ui, view):
    """Of every Get and not only of each: the first holds nothing to see, and is not what the page opens on."""
    gets = [
        a_get(nothing_came_of("bare", title="Three Flags"), run_id="get-1"),
        a_get(nothing_came_of("too", title="Flag"), an_arrival("one"), run_id="get-2"),
        a_get(an_arrival("two"), run_id="get-3"),
    ]
    door = at_the_door(ui, *gets, view=view)
    in_order = ["Study one", "Study two", "Three Flags", "Flag"]

    if view:
        expect(ui.page.locator(".arrivals-wall .hang-title")).to_have_text(in_order)
        return
    for title in in_order:
        showing(ui, title)
        ui.page.keyboard.press("ArrowRight")
    showing(ui, "Study one")
    assert door.sent == []


def test_nothing_on_the_page_counts_what_is_left(ui):
    """Rule 6: thirty-seven of them are never thirty-seven things to do."""
    at_the_door(ui, a_get(*[an_arrival(f"w{at}", title="Untitled") for at in range(37)]))
    showing(ui, "Untitled")
    expect(ui.view).not_to_contain_text("37")

    ui.page.get_by_role("link", name="All together").click()
    expect(ui.page.locator(".arrivals-wall li")).to_have_count(37)
    expect(ui.view).not_to_contain_text("37")


# -- deciding, and only by deciding ---------------------------------------------------------------------


def test_going_to_another_picture_decides_nothing(ui):
    door = three(ui, clock=True)
    showing(ui, "Study one")

    ui.page.keyboard.press("ArrowRight")
    showing(ui, "Study two")
    ui.page.get_by_role("button", name="Next").click()
    showing(ui, "Study three")
    ui.page.keyboard.press("ArrowRight")
    showing(ui, "Study one")
    ui.page.get_by_role("button", name="Previous").click()
    showing(ui, "Study three")
    ui.page.clock.run_for(HELD_AND_MORE)
    # Leaving sends whatever was held, so nothing after it is nothing at all.
    ui.navigate("#wanted")
    ui.page.locator("#view h1:text-is('Wanted')").wait_for()

    assert door.sent == []


@pytest.mark.parametrize(
    ("does", "verdict", "words"),
    [
        (lambda ui: ui.page.click(KEEP), "accepted", "Kept Study one."),
        (lambda ui: ui.page.keyboard.press("k"), "accepted", "Kept Study one."),
        (lambda ui: ui.page.click(PASS), "rejected", "Passed on Study one."),
        (lambda ui: ui.page.keyboard.press("p"), "rejected", "Passed on Study one."),
    ],
    ids=["keep", "k", "pass", "p"],
)
def test_a_decision_brings_the_next_picture_and_is_sent_once(ui, does, verdict, words):
    door = three(ui, clock=True)
    showing(ui, "Study one")

    does(ui)

    showing(ui, "Study two")
    expect(ui.page.locator(".arrivals-done")).to_contain_text(words)
    expect(ui.page.locator(SAID)).to_have_text(f"{words} Now showing Study two, Salvador Dalí.")
    assert door.sent == [], "sent before anybody could change their mind"
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    scan = {"image_id": "one-a"} if verdict == "accepted" else {}
    assert door.sent == [("verdict", "one", {"verdict": verdict, "reason": None, **scan})]


def test_the_focus_stays_on_the_button_being_pressed(ui):
    three(ui)
    ui.page.focus(PASS)
    ui.page.keyboard.press("Enter")
    showing(ui, "Study two")
    expect(ui.page.locator(PASS)).to_be_focused()
    ui.page.keyboard.press("Enter")
    showing(ui, "Study three")
    expect(ui.page.locator(PASS)).to_be_focused()


def test_a_double_click_decides_on_one_picture(ui):
    """The second press lands on a picture nobody has seen yet."""
    three(ui)
    ui.page.dblclick(KEEP)
    expect(ui.page.locator(".arrivals-done")).to_contain_text("Kept Study one.")
    showing(ui, "Study two")


def test_a_decision_is_taken_back_while_it_is_held_and_never_offered_after(ui):
    door = three(ui, clock=True)
    ui.page.click(KEEP)
    showing(ui, "Study two")
    ui.page.click(PASS)
    showing(ui, "Study three")

    ui.page.clock.run_for(STILL_HELD)
    ui.page.click(UNDO)
    showing(ui, "Study two")
    expect(ui.page.locator(SAID)).to_have_text("Undone. Study two is back.")
    # And the one before it in its turn, by its key.
    expect(ui.page.locator(".arrivals-done")).to_contain_text("Kept Study one.")
    ui.page.keyboard.press("u")
    showing(ui, "Study one")
    ui.page.clock.run_for(HELD_AND_MORE)
    assert door.sent == []

    ui.page.click(PASS)
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(".arrivals-done")).to_contain_text("Passed on Study one.")
    expect(ui.page.locator(UNDO)).to_be_hidden()
    ui.page.keyboard.press("u")
    showing(ui, "Study two")
    assert [name for _, name, _ in door.sent] == ["one"]


def test_leaving_sends_what_was_decided_and_coming_back_does_not_show_it(ui):
    """Even while the server has yet to answer, and so still lists it as waiting."""
    door = three(ui)
    sending = []

    def unanswered(route):
        sending.append(route)

    ui.page.route(re.compile(r"/api/candidates/one/verdict"), unanswered)
    ui.page.click(KEEP)
    showing(ui, "Study two")
    with ui.page.expect_request(re.compile(r"/api/candidates/one/verdict")):
        ui.navigate("#wanted")
    ui.page.locator("#view h1:text-is('Wanted')").wait_for()
    ui.navigate("#to_review")

    showing(ui, "Study two")
    ui.page.get_by_role("link", name="All together").click()
    expect(ui.page.locator(".arrivals-wall .hang-title")).to_have_text(["Study two", "Study three"])
    [route] = sending
    route.fallback()
    expect(ui.page.locator(ELSEWHERE)).to_have_count(0)
    assert {name for _, name, _ in door.sent} <= {"one"}


def test_a_decision_the_server_refuses_brings_its_picture_back_and_says_so(ui):
    door = three(ui, clock=True, refuse=["one"])
    ui.page.click(KEEP)
    showing(ui, "Study two")
    ui.page.clock.run_for(HELD_AND_MORE)

    showing(ui, "Study one")
    expect(ui.page.locator(ELSEWHERE)).to_contain_text("That work cannot be kept just now.")
    expect(ui.page.locator(UNDO)).to_be_hidden()
    expect(ui.page.locator(".arrivals-done")).not_to_be_visible()
    assert [name for _, name, _ in door.sent] == ["one"]


def test_keeping_a_work_with_no_scan_is_wanting_it_and_says_so(ui):
    door = at_the_door(
        ui,
        a_get(an_arrival("one", scans=[], resolution_status="unresolved", not_kept_because="not_found"), an_arrival("two")),
        view="?work=one",
        clock=True,
    )
    keep = ui.page.locator(KEEP)
    # The same words as everywhere else it can be done.
    expect(keep).to_have_text("Add to Wanted")
    expect(ui.page.get_by_role("button", name="Add Study one to Wanted")).to_have_count(1)
    expect(ui.page.locator(".arrival-keys")).to_contain_text("K add to Wanted")
    keep.click()

    expect(ui.page.locator(".arrivals-done")).to_contain_text("Study one waits in Wanted for a scan.")
    expect(keep).to_have_text("Keep")
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    assert door.sent == [("want", "one", {})]


def test_a_picture_that_will_not_load_can_still_be_judged(ui):
    door = at_the_door(ui, a_get(an_arrival("one"), an_arrival("two")), pictures={"one-a": None}, clock=True)
    expect(ui.page.locator(".arrival > .picture-absent")).to_be_visible()
    expect(ui.page.get_by_role("button", name="Look closely")).to_have_count(0)

    ui.page.click(PASS)
    showing(ui, "Study two")
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    assert [(what, name) for what, name, _ in door.sent] == [("verdict", "one")]


# -- the keys -----------------------------------------------------------------------------------------------


def more(ui, item: str) -> None:
    ui.page.click(".arrival-more button[aria-haspopup]")
    ui.page.get_by_role("menuitem", name=item).click()


def test_no_key_decides_while_somebody_types_or_holds_a_modifier(ui):
    door = three(ui, clock=True)
    more(ui, "Pass, and say why…")
    why = ui.page.get_by_label("Why")
    expect(why).to_be_focused()
    ui.page.keyboard.type("kpu 1")
    expect(why).to_have_value("kpu 1")
    ui.page.keyboard.press("Escape")
    for chord in ("Control+k", "Meta+k", "Alt+p"):
        ui.page.keyboard.press(chord)

    showing(ui, "Study one")
    ui.page.clock.run_for(HELD_AND_MORE)
    assert door.sent == []


def test_the_keys_can_be_turned_off_and_stay_off(ui):
    three(ui)
    expect(ui.page.locator(".arrival-keys")).to_contain_text("K keep")
    more(ui, "Turn the keys off")
    expect(ui.page.locator(".arrival-keys")).to_be_hidden()
    ui.page.keyboard.press("p")
    ui.page.keyboard.press("ArrowRight")
    showing(ui, "Study one")

    ui.page.reload()
    showing(ui, "Study one")
    ui.page.keyboard.press("p")
    ui.page.keyboard.press("ArrowRight")
    more(ui, "Turn the keys on")
    showing(ui, "Study one")
    ui.page.keyboard.press("ArrowRight")
    showing(ui, "Study two")


# -- the rarer acts --------------------------------------------------------------------------------------------


def test_a_reason_given_goes_with_the_pass(ui):
    door = three(ui, clock=True)
    more(ui, "Pass, and say why…")
    ui.page.get_by_label("Why").fill("  too dark for the hall ")
    ui.page.keyboard.press("Enter")

    showing(ui, "Study two")
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    assert door.sent == [("verdict", "one", {"verdict": "rejected", "reason": "too dark for the hall"})]


def test_a_scan_is_turned_down_only_once_it_is_agreed_to(ui):
    door = three(ui)
    more(ui, "Turn this scan down…")
    dialog = ui.page.locator("dialog[open]")
    expect(dialog).to_contain_text("Study one then waits in Wanted for a better scan")
    dialog.get_by_role("button", name="Cancel").click()
    showing(ui, "Study one")
    assert door.sent == []

    # The server's answer to turning down the scan on offer: the work is wanted.
    card, scans = door.works["one"]
    door.works["one"] = (card.model_copy(update={"work": card.work.model_copy(update={"verdict": "wanted"})}), scans)
    more(ui, "Turn this scan down…")
    dialog.get_by_role("button", name="Turn it down").click()
    showing(ui, "Study two")
    expect(ui.page.locator(".arrivals-done")).to_contain_text("Study one waits in Wanted for a scan.")
    # Done already, so nothing offers to undo it.
    expect(ui.page.locator(UNDO)).to_be_hidden()
    assert door.sent == [("reject", "one-a", {})]


def test_how_it_was_found_says_all_a_card_does_with_the_ways_to_its_get(ui):
    search = a_get(
        an_arrival(
            "one", provenance="offered", offered_by="artic", offered_for_artist="Salvador Dalí", offered_artist_matched=41
        ),
        run_id="search-1",
        kind="discovery",
        intent="Quiet interiors",
        started_at="2026-08-05T10:00:00+00:00",
    )
    at_the_door(ui, search)
    expect(ui.page.locator(".label-kicker a")).to_have_attribute("href", re.compile(r"^#get/search-1"))
    more(ui, "How it was found…")

    panel = ui.page.locator("dialog[open]")
    for words in (
        "Art Institute of Chicago holds 41 works by them.",
        "3,840 × 2,604 px",
        "Public domain",
        "99% sure",
        "https://artic.edu/persistence",
    ):
        expect(panel).to_contain_text(words)
    expect(panel).to_contain_text("Get from Ask, ")
    expect(panel.locator("time")).to_have_attribute("datetime", "2026-08-05T10:00:00+00:00")
    expect(panel.locator("time")).not_to_contain_text("T10:00")
    # An address is a museum's and is read, never followed from here.
    expect(panel.locator("a[href^='http']")).to_have_count(0)
    expect(panel.get_by_role("link", name="Open the Get it came from")).to_have_attribute("href", re.compile(r"^#get/search-1"))
    panel.get_by_role("link", name="See everything it found").click()
    ui.page.wait_for_function("() => location.hash.startsWith('#review/search-1')")


# -- between scans -------------------------------------------------------------------------------------------------

BROWN, WARM, GREY = (120, 98, 74), (190, 120, 40), (105, 105, 105)


def several_scans(ui, *others, more=None, **options) -> Door:
    """A work of three scans: the one Arrt would take, a warmer one, and a small one, tall and in black and white."""
    scans = [
        a_scan("one", "taken", confidence=0.7),
        a_scan("one", "warm", provider="commons", is_selected=False, width=3000, height=2250, confidence=0.7),
        a_scan(
            "one",
            "grey",
            provider="cleveland",
            is_selected=False,
            width=600,
            height=1200,
            fit=FitOut(verdict=Fit.BELOW_MINIMUM.value),
        ),
    ]
    pictures = {"one-taken": a_picture(BROWN), "one-warm": a_picture(WARM), "one-grey": a_picture(GREY, (200, 400))}
    pictures |= more or {}
    door = at_the_door(
        ui, a_get(an_arrival("one", scans=scans, not_kept_because="doubtful_match"), *others), pictures=pictures, **options
    )
    expect(ui.page.locator("button.arrival-scan")).to_have_count(3)
    return door


def test_scans_stand_side_by_side_each_with_what_is_different_about_it(ui):
    several_scans(ui)
    expect(ui.page.locator(".arrival-doubts p")).to_have_text(["3 scans were found, and none is certainly this work."])
    taken, warm, grey = (ui.page.locator("button.arrival-scan").nth(at) for at in range(3))

    expect(taken).to_contain_text("Art Institute of Chicago")
    expect(taken).to_contain_text("3,840 × 2,604 px, the largest")
    expect(taken).to_contain_text("Arrt would take this one")
    expect(warm).to_contain_text("Wikimedia Commons")
    expect(warm.locator(".scan-colour")).to_have_text(re.compile("warmer", re.IGNORECASE))
    expect(grey).to_contain_text("600 × 1,200 px, smaller than your walls like")
    expect(grey.locator(".scan-colour")).to_have_text("Black and white, cropped differently")
    expect(ui.page.locator(".scan-taken")).to_have_count(1)
    heights = ui.page.evaluate(
        "() => [...document.querySelectorAll('.arrival-scan .picture')].map((n) => n.getBoundingClientRect().height)"
    )
    assert max(heights) - min(heights) < 1, f"the scans stand at different heights: {heights}"


def test_a_scan_that_may_not_be_this_picture_says_so_and_can_still_be_kept(ui):
    """Four of nine real Keeps came back as one (2026-12-24): what waits here says it, and refuses nothing."""
    scans = [
        a_scan("one", "whole", shows_picture=True),
        a_scan("one", "unseen", is_selected=False, provider="commons"),
        a_scan("one", "detail", is_selected=False, provider="commons", width=9000, height=7600, shows_picture=False),
    ]
    door = at_the_door(ui, a_get(an_arrival("one", scans=scans, not_kept_because="turned_down"), an_arrival("two")), clock=True)
    strip = ui.page.locator("button.arrival-scan")
    expect(strip).to_have_count(3)

    another = "Not surely this picture"
    expect(strip.nth(2)).to_contain_text(another)
    expect(ui.page.locator(".scan-another"), "said of that one only").to_have_count(1)
    strip.nth(2).click()
    expect(ui.page.locator(".arrival-scan-line")).to_have_text(f"Wikimedia Commons, 9,000 × 7,600 px. {another}.")

    ui.page.click(KEEP)
    showing(ui, "Study two")
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    assert [(what, name, body["image_id"]) for what, name, body in door.sent] == [("verdict", "one", "one-detail")]


@pytest.mark.parametrize("asked", [{"keep": True, "not_kept_because": "another_picture"}, {}], ids=["kept", "only got"])
def test_a_work_only_doubtful_copies_were_found_of_says_no_more_than_that(ui, asked):
    """True of a detail, of somebody standing before the picture, and of another work of its name."""
    detail = a_scan("one", shows_picture=False)
    at_the_door(ui, a_get(an_arrival("one", scans=[detail], **asked)))

    showing(ui, "Study one")
    expect(ui.page.locator(".arrival-doubts p")).to_have_text(["None of the copies found is surely this picture."])
    expect(ui.page.locator(".arrival-scan-line")).not_to_contain_text("surely")


def test_a_keep_is_of_the_scan_on_the_wall(ui):
    door = several_scans(ui, an_arrival("two"), clock=True)
    ui.page.keyboard.press("2")
    warm = ui.page.locator("button.arrival-scan").nth(1)
    expect(warm).to_have_attribute("aria-pressed", "true")
    expect(ui.page.locator(".arrival > .picture img")).to_have_attribute("src", re.compile("one-warm"))
    expect(ui.page.locator(".arrival-scan-line")).to_have_text("Wikimedia Commons, 3,000 × 2,250 px")
    expect(ui.page.locator(SAID)).to_have_text("Showing the scan from Wikimedia Commons, 3,000 × 2,250 px.")

    ui.page.click(KEEP)
    showing(ui, "Study two")
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    # One request, naming the scan: the server is told of no choice before it.
    assert [(what, name, body["image_id"]) for what, name, body in door.sent] == [("verdict", "one", "one-warm")]


def test_a_keep_of_another_scan_taken_back_was_never_sent(ui):
    door = several_scans(ui, an_arrival("two"), clock=True)
    ui.page.locator("button.arrival-scan").nth(1).click()
    ui.page.click(KEEP)
    showing(ui, "Study two")
    ui.page.click(UNDO)
    showing(ui, "Study one")
    ui.page.clock.run_for(HELD_AND_MORE)

    # Not even which scan: a search ending now would take it for the person's choice, and keep the work on it.
    assert door.sent == []


COMPARING = "dialog.comparing[open]"


def in_place(ui) -> tuple[str, str]:
    """Which scan is on top in the comparison, and where all of them are."""
    return ui.page.evaluate(
        "() => [document.querySelector('.comparing-layer[data-shown]').src.match(/images\\/([^/]+)/)[1],"
        " document.querySelector('.comparing-paint').style.transform]"
    )


def comparing(ui) -> None:
    ui.page.get_by_role("button", name="Compare them in one place").click()
    ui.page.locator(COMPARING).wait_for()
    ui.page.wait_for_function(
        "() => [...document.querySelectorAll('img.comparing-layer')].every((i) => i.naturalWidth && i.style.width)"
    )


def test_one_scan_takes_another_s_place_at_the_same_zoom(ui):
    several_scans(ui)
    comparing(ui)
    shown = ui.page.locator(".comparing-layer[data-shown]")
    # Into a corner of it, by the wheel, as a person looking at one passage would.
    ui.page.mouse.move(500, 300)
    ui.page.mouse.wheel(0, -400)
    ui.page.wait_for_function("() => /scale\\((?!1\\))/.test(document.querySelector('.comparing-paint').style.transform)")
    [first, place] = in_place(ui)
    assert first == "one-taken"

    # Held, it is the other; let go, it is this one again.
    ui.page.keyboard.down("c")
    expect(shown).to_have_attribute("src", re.compile("one-warm"))
    assert in_place(ui)[1] == place, "the other scan came in somewhere else"
    ui.page.wait_for_timeout(400)  # sleep: a key held longer than a tap, which is what is being told apart
    ui.page.keyboard.up("c")
    expect(shown).to_have_attribute("src", re.compile("one-taken"))
    # Tapped, it stays.
    ui.page.keyboard.press("c")
    expect(shown).to_have_attribute("src", re.compile("one-warm"))
    ui.page.keyboard.press("3")
    expect(shown).to_have_attribute("src", re.compile("one-grey"))
    expect(ui.page.locator(".comparing-facts")).to_contain_text("smaller than your walls like. Black and white")
    assert in_place(ui)[1] == place


def test_the_swap_button_is_held_or_pressed(ui):
    several_scans(ui)
    comparing(ui)
    shown = ui.page.locator(".comparing-layer[data-shown]")
    swap = ui.page.get_by_role("button", name="Swap with the other scan")
    expect(swap).to_be_focused()
    swap.hover()
    ui.page.mouse.down()
    expect(shown).to_have_attribute("src", re.compile("one-warm"))
    ui.page.wait_for_timeout(400)  # sleep: a press held longer than a tap, which is what is being told apart
    ui.page.mouse.up()
    expect(shown).to_have_attribute("src", re.compile("one-taken"))
    swap.click()
    expect(shown).to_have_attribute("src", re.compile("one-warm"))
    ui.page.keyboard.press("Enter")
    expect(shown).to_have_attribute("src", re.compile("one-taken"))


def test_the_comparison_hands_back_the_scan_it_was_left_on(ui):
    door = several_scans(ui, an_arrival("two"), clock=True)
    comparing(ui)
    ui.page.keyboard.press("2")
    ui.page.keyboard.press("Escape")
    expect(ui.page.locator("dialog.comparing")).to_have_count(0)
    expect(ui.page.get_by_role("button", name="Compare them in one place")).to_be_focused()
    expect(ui.page.locator("button.arrival-scan").nth(1)).to_have_attribute("aria-pressed", "true")
    showing(ui, "Study one")
    assert door.sent == []

    comparing(ui)
    ui.page.get_by_role("button", name="Keep this one").click()
    showing(ui, "Study two")
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    assert [(what, name, body["image_id"]) for what, name, body in door.sent] == [("verdict", "one", "one-warm")]


def test_scans_that_cannot_be_read_leave_the_picture_to_be_judged(ui):
    scans = [a_scan("one", "taken"), a_scan("one", "other", is_selected=False)]
    Door(ui, [a_get(an_arrival("one", scans=scans), an_arrival("two"))])
    # Routes are matched the last first, so the failing one is put over the Door's.
    ui.page.route(
        re.compile(r"/api/candidates/one/images"),
        lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "no"}'),
    )
    ui.open("#to_review")

    expect(ui.page.locator(".arrival-scans-lost")).to_contain_text("The other scans could not be read just now.")
    ui.page.click(KEEP)
    showing(ui, "Study two")


# -- all together ------------------------------------------------------------------------------------------------------


def tick(ui, title: str) -> None:
    ui.page.locator(".arrivals-wall li", has_text=title).locator(".hang-link").click()


def test_several_are_chosen_and_kept_together_and_taken_back_together(ui):
    door = at_the_door(
        ui,
        a_get(an_arrival("one"), an_arrival("two"), an_arrival("three")),
        a_get(an_arrival("four"), run_id="search-1", kind="discovery", intent="Quiet interiors"),
        view="?view=all",
        clock=True,
    )
    titles = ui.page.locator(".arrivals-wall .hang-title")
    everything = ["Study one", "Study two", "Study three", "Study four"]
    expect(titles).to_have_text(everything)
    expect(ui.page.locator(".arrivals-wall input")).to_have_count(4)
    expect(ui.page.locator(".selection")).to_be_hidden()

    ui.page.get_by_role("button", name="Select", exact=True).click()
    keep = ui.page.locator(".selection button").nth(1)
    expect(keep).to_be_disabled()
    tick(ui, "Study two")
    tick(ui, "Study four")
    expect(keep).to_have_text("Keep 2 pictures")
    keep.click()
    expect(titles).to_have_text(["Study one", "Study three"])
    expect(ui.page.locator(SAID)).to_have_text("Kept 2 pictures. The rest are still here.")

    ui.page.click(UNDO)
    # Back where they were, and chosen as they were.
    expect(titles).to_have_text(everything)
    expect(ui.page.locator(".arrivals-wall input:checked")).to_have_count(2)
    expect(ui.page.locator(".selection button").nth(2)).to_have_text("Pass on 2 pictures")
    ui.page.locator(".selection button").nth(2).click()
    ui.page.clock.run_for(HELD_AND_MORE)
    expect(ui.page.locator(UNDO)).to_be_hidden()
    assert sorted((name, body["verdict"]) for _, name, body in door.sent) == [("four", "rejected"), ("two", "rejected")]


def test_select_all_takes_every_one_and_lets_go_of_every_one(ui):
    three(ui, view="?view=all")
    ui.page.get_by_role("button", name="Select", exact=True).click()
    ui.page.get_by_role("button", name="Select all").click()
    expect(ui.page.locator(".arrivals-wall input:checked")).to_have_count(3)
    ui.page.get_by_role("button", name="Select none").click()
    expect(ui.page.locator(".arrivals-wall input:checked")).to_have_count(0)
    expect(ui.page.locator(".selection button").nth(1)).to_be_disabled()


def test_one_the_server_refuses_comes_back_alone(ui):
    three(ui, view="?view=all", clock=True, refuse=["two"])
    ui.page.get_by_role("button", name="Select", exact=True).click()
    tick(ui, "Study one")
    tick(ui, "Study two")
    ui.page.locator(".selection button").nth(1).click()
    expect(ui.page.locator(".arrivals-wall .hang-title")).to_have_text(["Study three"])
    ui.page.clock.run_for(HELD_AND_MORE)

    expect(ui.page.locator(ELSEWHERE)).to_contain_text("Couldn't keep 1 of 2 pictures")
    expect(ui.page.locator(".arrivals-wall .hang-title")).to_have_text(["Study two", "Study three"])


def test_a_picture_in_the_hang_opens_large_when_nobody_is_choosing(ui):
    three(ui, view="?view=all")
    tick(ui, "Study two")
    showing(ui, "Study two")
    ui.page.get_by_role("link", name="All together").click()
    expect(ui.page.locator(".arrivals-wall li")).to_have_count(3)
    ui.page.get_by_role("link", name="One at a time").click()
    showing(ui, "Study one")


# -- many, and some that cannot be read ---------------------------------------------------------------------------------


def test_the_first_picture_does_not_wait_for_two_hundred(ui):
    """The page is drawn from the first of them, and the rest join behind."""
    many = [an_arrival(f"w{at}") for at in range(200)]
    Door(ui, [a_get(*many), a_get(an_arrival("late"), run_id="get-2")])
    waiting = []

    def slow(route):
        if "offset=0" in route.request.url and "get-1" in route.request.url:
            route.fallback()
        else:
            waiting.append(route)

    ui.page.route(re.compile(r"/api/runs/[^/]+/candidates"), slow)
    ui.open("#to_review")
    showing(ui, "Study w0")
    ui.page.keyboard.press("k")
    showing(ui, "Study w1")

    ui.page.unroute(re.compile(r"/api/runs/[^/]+/candidates"), slow)
    for route in waiting:
        route.fallback()
    ui.page.get_by_role("link", name="All together").click()
    # A hundred and ninety-nine of them, and the one from the Get behind.
    expect(ui.page.locator(".arrivals-wall li")).to_have_count(200)
    expect(ui.page.locator(".arrivals-wall li").last).to_contain_text("Study late")


def test_it_never_says_everything_was_seen_when_some_could_not_be_read(ui):
    door = Door(ui, [a_get(an_arrival("one")), a_get(an_arrival("two"), run_id="get-2")])
    failing = {"on": True}

    def lost(route):
        if failing["on"]:
            route.fulfill(status=500, content_type="application/json", body='{"error": "The Library is busy."}')
        else:
            route.fallback()

    ui.page.route(re.compile(r"/api/runs/get-2/candidates"), lost)
    ui.open("#to_review")
    showing(ui, "Study one")
    ui.page.click(KEEP)

    lead = ui.page.locator(".empty-lead")
    expect(lead).to_have_text("Some of what waits here could not be read just now.")
    expect(ui.view).not_to_contain_text("That is everything")
    failing["on"] = False
    ui.page.get_by_role("button", name="Try again").click()
    showing(ui, "Study two")
    assert ("get-2", 0) in door.listed


def test_a_get_is_read_no_further_than_what_waits_in_it(ui):
    """Two hundred works of which one still waits: one page of them is asked for, and only it is shown."""
    judged = [an_arrival(f"w{at}", verdict="accepted") for at in range(200)]
    door = at_the_door(ui, a_get(an_arrival("one"), *judged))
    showing(ui, "Study one")
    expect(ui.page.get_by_role("button", name="Next")).to_have_count(0)
    ui.page.get_by_role("link", name="All together").click()
    expect(ui.page.locator(".arrivals-wall li")).to_have_count(1)
    assert door.listed == [("get-1", 0)]


# -- the end -----------------------------------------------------------------------------------------------------------------


def test_after_the_last_it_says_so_with_what_was_kept_and_the_ways_on(ui):
    three(ui, clock=True)
    ui.page.keyboard.press("k")
    showing(ui, "Study two")
    ui.page.keyboard.press("p")
    showing(ui, "Study three")
    ui.page.keyboard.press("k")

    lead = ui.page.locator(".empty-lead")
    expect(lead).to_have_text("That is everything. Thank you for looking.")
    expect(ui.page.locator(SAID)).to_have_text("Kept Study three. That is everything. Thank you for looking.")
    kept = ui.page.locator(".arrivals-kept .hang-title")
    expect(kept).to_have_text(["Study one", "Study three"])
    expect(ui.page.get_by_role("link", name="Go to Today")).to_be_visible()
    expect(ui.page.get_by_role("link", name="Go to Discover")).to_be_visible()

    # Still held, so it can still be taken back from here.
    ui.page.click(UNDO)
    showing(ui, "Study three")
    expect(ui.page.locator(KEEP)).to_be_focused()
    ui.page.keyboard.press("k")
    lead.wait_for()
    ui.page.clock.run_for(HELD_AND_MORE)
    # Each has a page of its own once the server has it.
    expect(ui.page.locator(".arrivals-kept a").first).to_have_attribute("href", re.compile(r"^#work/held-one"))
    expect(ui.page.locator(UNDO)).to_be_hidden()
    expect(kept).to_have_text(["Study one", "Study three"])


def test_the_keyboard_is_not_dropped_when_the_last_button_goes(ui):
    at_the_door(ui, a_get(an_arrival("one")))
    ui.page.focus(PASS)
    ui.page.keyboard.press("Enter")
    lead = ui.page.locator(".empty-lead")
    expect(lead).to_have_text("That is everything. Thank you for looking.")
    expect(lead).to_be_focused()
    expect(ui.page.locator(".arrivals-kept")).to_be_hidden()


# -- a phone ----------------------------------------------------------------------------------------------------


def test_on_a_phone_the_acts_are_in_reach_and_nothing_runs_off_the_side(ui):
    ui.page.set_viewport_size(PHONE)
    long = "The Red Tower, or an Account of the Building of It as Seen from the Window of a Room on the Champ de Mars"
    # Tall, under a title of four lines: more than a phone shows at once, so the acts
    # would be below the screen if they did not keep to the foot of it.
    tall = a_scan("two", width=3000, height=4000)
    several_scans(ui, an_arrival("two", title=long, scans=[tall]), more={"two-a": a_picture(size=(360, 480))})
    drawn = """(name) => {
          const image = document.querySelector('.arrival > .picture img');
          return image && image.naturalWidth && image.src.includes(name);
        }"""
    for title, scan in (("Study one", "one-taken"), ("The Red Tower", "two-a")):
        expect(ui.page.locator(TITLE)).to_contain_text(title)
        ui.page.wait_for_function(drawn, arg=scan)
        found = ui.page.evaluate("""() => {
              const acts = [...document.querySelectorAll('.arrival-acts button')].filter((n) => n.offsetParent);
              const bar = document.querySelector('.front').getBoundingClientRect().top;
              const foot = Math.max(...acts.map((n) => n.getBoundingClientRect().bottom));
              return { wide: document.documentElement.scrollWidth, foot, bar, long: document.documentElement.scrollHeight };
            }""")
        assert found["wide"] <= PHONE["width"], "the page scrolls sideways"
        assert found["foot"] <= found["bar"], "the acts are under the bar of rooms"
        if title != "Study one":
            assert found["long"] > PHONE["height"], "it all fits, so nothing here had to keep the acts in reach"
        ui.page.keyboard.press("ArrowRight")
    ui.page.get_by_role("link", name="All together").click()
    ui.page.locator(".arrivals-wall li").first.wait_for()
    # Once it has hung itself, which is after its list is there.
    ui.page.wait_for_function(f"() => document.documentElement.scrollWidth <= {PHONE['width']}")


def test_on_a_touch_screen_every_control_is_large_enough_for_a_finger(browser, server_url):
    context = browser.new_context(viewport=PHONE, has_touch=True, is_mobile=True)
    try:
        page = context.new_page()
        page.route(lambda url: not url.startswith(f"{server_url}/"), lambda route: route.abort())
        ui = Ui(page, server_url)
        several_scans(ui, an_arrival("two"))
        small = """(within) => [...document.querySelectorAll(within)]
          .filter((n) => n.checkVisibility() && Math.min(n.offsetWidth, n.offsetHeight) < 44)
          .map((n) => `${n.textContent} ${n.offsetWidth}x${n.offsetHeight}`)"""
        assert ui.page.evaluate(small, ".arrival button, .arrivals-way") == []
        # The keys are a keyboard's, and a phone is not told of them.
        expect(ui.page.locator(".arrival-keys")).to_be_hidden()
        comparing(ui)
        assert ui.page.evaluate(small, ".comparing button") == []
    finally:
        context.close()
