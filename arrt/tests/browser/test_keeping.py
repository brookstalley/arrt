"""Keep, the one act that makes a picture theirs, in a real browser.

`core/keeping.js` is one control for every page that offers a work not yet held. What is
held here is what a person gets from pressing it: one request whatever they do to it, a
sentence for each thing the server can answer, and the keyboard where it was. That there
is a sentence for every reason the server has is `test_client_vocabulary.py`'s.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import on_a_page
from playwright.sync_api import expect

GETS = "**/api/gets"

#: What `beyond` and Today's finds send of one work, as far as Keep reads it.
OFFERED = {"qid": "Q1", "title": "Sunset", "state": "image_found", "in_review": None}

DRAWN = """
  const { keepControl } = await import("/static/core/keeping.js");
  const { el } = await import("/static/core/render.js");
  window.told = [];
  return given.map((offered) => el("section", { class: "offered" }, [
    el("h2", { text: offered.title }), keepControl(offered, { kept: (answer) => window.told.push(answer) }),
  ]));
"""


def offer(ui, *works: dict) -> None:
    on_a_page(ui, DRAWN, [{**OFFERED, **work} for work in works or ({},)])


class Asked:
    """`POST /api/gets`, answered when the test says and remembered."""

    def __init__(self, ui, *, held: bool = False):
        self.bodies: list[dict] = []
        self.waiting: list = []
        self.answer: dict | tuple = {"run": None, "skipped": []}
        self.held = held
        ui.page.route(GETS, self._take)

    def _take(self, route) -> None:
        self.bodies.append(json.loads(route.request.post_data))
        if self.held:
            self.waiting.append(route)
        else:
            self._reply(route)

    def _reply(self, route) -> None:
        if self.answer is None:
            route.abort()
            return
        status, body = self.answer if isinstance(self.answer, tuple) else (200, self.answer)
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def let_go(self) -> None:
        self.held = False
        while self.waiting:
            self._reply(self.waiting.pop())


def button(ui, title: str = "Sunset"):
    return ui.page.locator("section.offered", has_text=title).get_by_role("button")


def status(ui):
    return ui.page.locator(".keep-status")


def test_keep_asks_for_that_one_work_to_be_kept_and_says_what_happens_next(ui):
    asked = Asked(ui)
    offer(ui)

    button(ui).click()

    expect(status(ui)).to_have_text(
        "Keeping it. It joins your collection when a good copy is found, or waits in New arrivals if there is a doubt."
    )
    expect(button(ui)).to_have_text("Keeping")
    assert asked.bodies == [{"qids": ["Q1"], "keep": True}]
    assert ui.page.evaluate("() => window.told.length") == 1


@pytest.mark.parametrize(
    ("reason", "reads", "said"),
    [
        ("held", "Keep", "It is already in your collection."),
        ("being_got", "Keeping", "Keeping it. It joins your collection when a good copy is found"),
        # Waiting by its title and artist, and by the very item that was pressed.
        ("in_review by name", "Keep", "It is waiting in New arrivals."),
        ("in_review", "Keep", "It waits in New arrivals."),
        ("not_found", "Keep", "Wikidata has no such work, so there is nothing to look for."),
        ("kept", "Kept", "It's yours. Its picture is on its way."),
    ],
)
def test_a_keep_that_started_nothing_says_why(ui, reason, reads, said):
    """From the answer alone: nothing else about the work can be read, and nothing else is said while it cannot."""
    asked = Asked(ui)
    skip = {"qid": "Q1", "reason": reason.removesuffix(" by name"), "asked": None}
    if reason in ("being_got", "in_review", "kept"):
        skip["asked"] = {"run_id": "run-1", "work_id": "c-1", "artwork_id": "a-1" if reason == "kept" else None}
    asked.answer = {"run": None, "skipped": [skip]}
    unread = []
    for about in ("**/api/runs/run-1", "**/api/works/a-1"):
        ui.page.route(about, lambda route: (unread.append(route.request.url), route.abort()))
    offer(ui)
    ui.page.evaluate("""() => {
      window.heard = [];
      new MutationObserver(() => window.heard.push(document.querySelector(".keep-status").textContent))
        .observe(document.querySelector(".keep-status"), { childList: true, subtree: true });
    }""")

    button(ui).click()

    expect(status(ui)).to_contain_text(said)
    if skip["asked"]:
        ui.page.wait_for_function("() => performance.getEntriesByType('resource').some((one) => /run-1$|a-1$/.test(one.name))")
        assert unread, "it was never read how it stands, so this measures nothing"
    assert {text for text in ui.page.evaluate("() => window.heard") if text and said not in text} == set()
    expect(button(ui)).to_have_text(reads)
    expect(button(ui)).to_have_attribute("aria-disabled", "true")


def test_a_refusal_is_said_beside_it_and_can_be_tried_again(ui):
    asked = Asked(ui)
    asked.answer = (400, {"error": "There is no default theme to keep it in."})
    offer(ui)

    button(ui).click()

    assert ui.said_beside(button(ui)) == "Couldn't keep Sunset: There is no default theme to keep it in. Nothing was changed."
    expect(status(ui)).to_have_text("")
    expect(button(ui)).to_have_text("Keep")
    expect(button(ui)).not_to_have_attribute("aria-disabled", "true")

    asked.answer = {"run": None, "skipped": []}
    button(ui).click()
    expect(button(ui)).to_have_text("Keeping")
    expect(ui.page.locator(".act-failure")).to_have_count(0)
    assert len(asked.bodies) == 2


def test_the_button_answers_before_the_server_has(ui):
    """Under the finger, and as it was with the reason beside it where the server will not."""
    asked = Asked(ui, held=True)
    asked.answer = (400, {"error": "There is no default theme to keep it in."})
    offer(ui)

    button(ui).click()

    expect(button(ui)).to_have_text("Keeping")
    expect(ui.page.get_by_role("button", name="Keeping Sunset", exact=True)).to_have_attribute("aria-busy", "true")
    assert len(asked.waiting) == 1, "the server has answered, so this measures nothing"
    # What becomes of it is the server's to say.
    expect(status(ui)).to_have_text("")

    asked.let_go()

    expect(ui.page.get_by_role("button", name="Keep Sunset", exact=True)).not_to_have_attribute("aria-disabled", "true")
    assert ui.said_beside(button(ui)).startswith("Couldn't keep Sunset: There is no default theme")


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        pytest.param(None, "Couldn't keep Sunset: the server didn't answer.", id="no answer"),
        pytest.param(
            (500, {"error": "Something broke."}),
            "Couldn't keep Sunset: the server failed while doing it: Something broke.",
            id="a fault",
        ),
    ],
)
def test_a_server_that_fails_never_says_that_nothing_happened(ui, answer, said):
    """The work may be on its way all the same, so the sentence does not say it is not."""
    asked = Asked(ui)
    asked.answer = answer
    offer(ui)

    button(ui).click()

    assert ui.said_beside(button(ui)) == said
    expect(button(ui)).to_have_text("Keep")


def test_pressing_it_again_asks_once(ui):
    """While it is being asked, and after: two Keeps would be two searches for one work."""
    asked = Asked(ui, held=True)
    offer(ui)

    button(ui).click()
    expect(button(ui)).to_have_attribute("aria-busy", "true")
    button(ui).click()
    asked.let_go()
    expect(button(ui)).to_have_text("Keeping")
    expect(button(ui)).not_to_have_attribute("aria-busy", "true")
    # Forced, because a person presses a control whatever it says of itself.
    button(ui).click(force=True)

    # The page answers a request for something else after any second Keep would have gone.
    ui.page.evaluate("() => fetch('/api/health').then((answer) => answer.ok)")
    assert len(asked.bodies) == 1


@pytest.mark.parametrize("key", ["Enter", "Space"])
def test_from_the_keyboard_it_is_pressed_and_stays_under_it(ui, key):
    """Keeping several from one page is the ordinary case, so the next is one Tab away."""
    Asked(ui)
    offer(ui, {}, {"qid": "Q2", "title": "Harbour"})
    button(ui).focus()

    ui.page.keyboard.press(key)

    expect(button(ui)).to_have_text("Keeping")
    expect(button(ui)).to_be_focused()
    ui.page.keyboard.press("Tab")
    expect(button(ui, "Harbour")).to_be_focused()


def test_a_screen_reader_hears_which_work_and_what_became_of_it(ui):
    Asked(ui)
    offer(ui, {}, {"qid": "Q2", "title": "Harbour"})
    # The region the sentence arrives in, on the page and heard before there is one.
    region = status(ui).first
    region.evaluate("(node) => { window.region = node; }")
    expect(region).to_have_attribute("aria-live", "polite")
    assert region.evaluate("(node) => getComputedStyle(node).display") != "none"

    expect(ui.page.get_by_role("button", name="Keep Harbour", exact=True)).to_have_count(1)
    ui.page.get_by_role("button", name="Keep Sunset", exact=True).click()

    expect(ui.page.get_by_role("button", name="Keeping Sunset", exact=True)).to_have_count(1)
    expect(region).to_contain_text("Keeping it.")
    assert region.evaluate("(node) => node === window.region && node.isConnected")


def test_a_work_already_waiting_or_coming_says_so_and_offers_no_second_keep(ui):
    offer(
        ui,
        {"title": "Sunset", "state": "in_review", "in_review": {"run_id": "r7"}},
        {"title": "Harbour", "state": "getting"},
    )

    waiting = ui.page.locator("section.offered", has_text="Sunset")
    expect(waiting.get_by_role("link", name="Waiting in New arrivals")).to_have_attribute("href", re.compile("^#review/r7"))
    expect(ui.page.locator("section.offered", has_text="Harbour")).to_contain_text("On its way")
    expect(ui.page.locator("section.offered button")).to_have_count(0)


def test_what_a_museum_calls_it_is_text(ui):
    asked = Asked(ui)
    asked.answer = (400, {"error": "Refused."})
    offer(ui, {"title": "<img src=x onerror='window.ran = true'>"})

    button(ui, "onerror").click()

    assert "<img src=x" in ui.said_beside(button(ui, "onerror"))
    assert ui.page.evaluate("() => window.ran === undefined")
