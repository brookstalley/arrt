"""Bigger scans under an answer of Ask's: what the museums have of each work it asked about, as it comes in.

The reply is a real one, of a scripted model over the real tools. What each search has
found is chosen by the test, since a museum cannot be asked to hold a bigger scan on
purpose; the presses' own ends are the work page's tests (`test_a_better_scan.py`), whose
pieces these are.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_jpeg
from playwright.sync_api import expect
from scripted_model import ScriptedModel, calls, says
from work_page import a_better_scan, better_scans

pytestmark = pytest.mark.browser

ASKED = "What artworks aren't at the best resolution, and can you fix them?"
NO_ITEM = "Not matched to Wikidata, so the museums cannot be asked. Match on Wikidata, then look again."


class Museums:
    """What the server says of each work's better scans, by its id, and what the page posts."""

    def __init__(self, ui, works: list[dict]):
        self.works = works
        self.says = {work["artwork_id"]: better_scans(work, state="looking") for work in works}
        self.asked: list[list[str]] = []
        self.sent: list[tuple[str, dict | None]] = []
        #: What each act is answered with, in turn, and said from then on.
        self.then: list[dict] = []
        self.broken = False
        ui.page.route(re.compile(r"/api/better-scans\?"), self._list)
        ui.page.route(re.compile(r"/api/works/[^/]+/(better-scans/\w+|earlier-image)$"), self._act)
        ui.page.route(
            re.compile(r"/api/works/[^/]+/better-scans/\w+/picture"),
            lambda route: route.fulfill(status=200, content_type="image/jpeg", body=a_jpeg(1200, 900)),
        )

    def _list(self, route) -> None:
        if self.broken:
            route.fulfill(status=500, content_type="application/json", body='{"detail": "down"}')
            return
        named = re.findall(r"artwork_id=([^&]+)", route.request.url)
        self.asked.append(named)
        self._answer(route, {"works": [self.says[each] for each in named]})

    def _act(self, route) -> None:
        self.sent.append((route.request.url.partition("/api/works/")[2], json.loads(route.request.post_data or "null")))
        now = self.then.pop(0)
        self.says[now["artwork_id"]] = now
        self._answer(route, now)

    def _answer(self, route, body: dict) -> None:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


@pytest.fixture
def ask_model():
    return ScriptedModel(replies=[])


@pytest.fixture
def works(service) -> list[dict]:
    """The suite's three works, by title, each with a picture of 1000 x 750 as far as the page is told."""
    held = sorted(service.list_artworks().entries, key=lambda entry: entry.artwork.title)
    return [
        {"artwork_id": entry.artwork.id, "title": entry.artwork.title, "picture": {"width": 1000, "height": 750}}
        for entry in held
    ]


@pytest.fixture
def ask_about(ui, ask_model, works):
    """Ask, and answer with every work looked for; the museums, to say what they found."""

    def _ask(**changes) -> Museums:
        museums = Museums(ui, works)
        for name, value in changes.items():
            setattr(museums, name, value)
        ask_model.replies += [
            calls(("art_scans", {"action": "small"})),
            calls(("art_scans", {"action": "look", "artwork_ids": [work["artwork_id"] for work in works]})),
            says("Three of your works are too small to fill the wall. The museums are being asked now."),
        ]
        ui.open("#ask")
        ui.page.wait_for_selector("#ask-words")
        ui.page.fill("#ask-words", ASKED)
        ui.page.keyboard.press("Enter")
        ui.page.locator(".ask-ending").wait_for()
        return museums

    return _ask


def part(ui):
    return ui.page.get_by_role("region", name="Bigger scans")


def status(ui):
    return part(ui).get_by_role("status")


def test_each_works_finds_come_in_under_the_answer(ui, ask_about, works):
    first, second, third = works
    museums = ask_about()

    expect(status(ui)).to_have_text("Asking the museums about 3 works…")
    assert museums.asked[0] == [work["artwork_id"] for work in works]
    expect(part(ui).get_by_role("listitem")).to_have_count(0)

    museums.says[second["artwork_id"]] = better_scans(second, a_better_scan())
    expect(status(ui)).to_have_text("Asking the museums about 3 works… 1 done, 1 with a bigger scan.")
    block = part(ui).get_by_role("region", name=second["title"])
    expect(block).to_contain_text("Yours is 1,000 × 750 px.")
    expect(block.get_by_role("link", name=second["title"])).to_have_attribute(
        "href", re.compile(f"^#work/{second['artwork_id']}")
    )
    expect(block.get_by_role("button", name=re.compile("^Take the scan from SMK"))).to_be_visible()

    museums.says[first["artwork_id"]] = better_scans(first, state="cannot", note=NO_ITEM)
    museums.says[third["artwork_id"]] = better_scans(third, silent=["met"])
    expect(status(ui)).to_have_text("Found bigger scans of 1 of 2 works. Metropolitan Museum of Art could not be asked.")
    expect(part(ui)).to_contain_text(f"Nothing much bigger of {third['title']}.")
    expect(part(ui)).to_contain_text(f"{first['title']}: {NO_ITEM}")
    expect(part(ui).get_by_role("link", name=first["title"])).to_have_attribute(
        "href", re.compile(f"^#work/{first['artwork_id']}")
    )


def test_a_find_is_taken_where_it_stands_and_followed_to_its_end(ui, ask_about, works):
    mine = works[0]
    museums = ask_about()
    for work in works:
        museums.says[work["artwork_id"]] = better_scans(work)
    museums.says[mine["artwork_id"]] = better_scans(mine, a_better_scan())
    block = part(ui).get_by_role("region", name=mine["title"])
    museums.then = [better_scans(mine, a_better_scan(progress="coming"))]

    block.get_by_role("button", name=re.compile("^Take the scan")).click()

    expect(block).to_contain_text("On its way. It replaces yours if it comes back whole and bigger.")
    assert museums.sent == [(f"{mine['artwork_id']}/better-scans/{'a' * 64}", {"compared": False})]
    expect(block.get_by_role("link", name=mine["title"])).to_be_focused()

    bigger = {**mine, "picture": {"width": 9000, "height": 6750}}
    museums.says[mine["artwork_id"]] = better_scans(bigger, earlier=(1000, 750))
    expect(block).to_contain_text("Its new picture is here, 9,000 × 6,750 px.")

    museums.then = [better_scans(mine, earlier=(9000, 6750))]
    block.get_by_role("button", name="Go back to the picture it had before, 1,000 × 750 px").click()
    expect(block).to_contain_text("The picture it had before is back, 1,000 × 750 px.")
    assert museums.sent[-1][0] == f"{mine['artwork_id']}/earlier-image"


def test_a_scan_that_must_be_compared_is_compared_here(ui, ask_about, works):
    mine = works[0]
    museums = ask_about()
    for work in works:
        museums.says[work["artwork_id"]] = better_scans(work)
    scan = a_better_scan(provider="commons", needs_comparing=True)
    museums.says[mine["artwork_id"]] = better_scans(mine, scan)
    block = part(ui).get_by_role("region", name=mine["title"])
    expect(block.get_by_role("button", name=re.compile("^Take the scan"))).to_have_count(0)
    museums.then = [better_scans(mine, {**scan, "progress": "coming"})]

    block.get_by_role("button", name=re.compile("^Compare the scan from")).click()
    ui.page.locator("dialog[open]").get_by_role("button", name="Take the bigger one").click()

    expect(block).to_contain_text("On its way.")
    assert museums.sent == [(f"{mine['artwork_id']}/better-scans/{'a' * 64}", {"compared": True})]


def test_nothing_found_is_said_once(ui, ask_about, works):
    museums = ask_about()
    for work in works:
        museums.says[work["artwork_id"]] = better_scans(work)

    expect(status(ui)).to_have_text("No much bigger scan was found of any of 3 works.")
    expect(part(ui).locator("p")).to_have_count(1)


def test_an_answer_gone_back_to_says_how_things_stand_now(ui, ask_about, works):
    museums = ask_about()
    for work in works:
        museums.says[work["artwork_id"]] = better_scans(work, a_better_scan())
    expect(status(ui)).to_have_text("Found bigger scans of 3 of 3 works.")

    ui.navigate("#walls")
    ui.page.wait_for_selector("#view h1:text-is('Walls')")
    ui.navigate("#ask")

    expect(status(ui)).to_have_text("Found bigger scans of 3 of 3 works.")
    expect(part(ui).get_by_role("listitem")).to_have_count(3)


def test_when_nothing_can_be_read_the_answer_says_where_to_look(ui, ask_about):
    ask_about(broken=True)

    expect(status(ui)).to_have_text("What the museums have could not be read just now. Each work's own page can look again.")
