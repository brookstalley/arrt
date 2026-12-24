"""Back returns to the picture that was opened, where it was, on every page that hangs pictures.

The page it returns to is drawn before all of it is there: pictures are hung once their
width is known, and whole parts are asked for afterwards, some of them over the picture
that was opened. The router does this once for every page (`core/returning.js`).
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import a_day, a_finds_answer, an_offered_work
from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from work_page import an_offer, beyond, serve_a_work

ALIKE = [a_pictured_work(f"like-{at}", 1600, 1000 + 150 * (at % 5), title=f"Alike {at}") for at in range(8)]
OFFERS = [an_offer(f"Q{900 + at}", f"Offer {at}") for at in range(20)]
OPENED = "#view .hang-link[href*='Q915']"


def a_work_page(ui):
    """*Like it*, of your own, over *Elsewhere*, which holds the picture opened; both come after the page."""
    work = a_pictured_work("w1", title="Nighthawks")
    serve_a_work(ui, work, related=[(one, []) for one in ALIKE], leads_to=beyond(*OFFERS))
    serve_pictures(ui, [work, *ALIKE])
    ui.open("#work/w1")


def today(ui):
    """The museums' finds, asked for after the page is drawn."""
    ui.serve_image("https://commons.wikimedia.org/**")
    lead = a_pictured_work("lead", title="Nighthawks")
    serve_pictures(ui, [lead])
    ui.serve("**/api/today", a_day(lead={"work": lead, "why": {"kind": "chosen", "value": None}, "wall": None}))
    finds = a_finds_answer(*(an_offered_work(qid=offer["qid"], title=offer["title"]) for offer in OFFERS))
    ui.serve("**/api/today/finds", finds)
    ui.open("#today")


def leave_by(ui, opened: str) -> float:
    """Open a picture from well down the page, and answer where in the window it was."""
    link = ui.page.locator(opened)
    link.scroll_into_view_if_needed()
    # Every picture has its place, and the window has stopped moving under it.
    ui.page.wait_for_function(
        """async (at) => {
            const top = () => document.querySelector(at).getBoundingClientRect().top;
            const was = top();
            await new Promise((done) => setTimeout(done, 200));
            return ![...document.querySelectorAll('#view .hang li')].some((one) => !one.style.width) && top() === was;
        }""",
        arg=opened,
    )
    top = link.evaluate("(node) => node.getBoundingClientRect().top")
    assert (
        ui.page.evaluate("() => window.scrollY") > 300
    ), "the picture opened is too near the top for this to see a page not scrolled"
    ui.page.evaluate("(at) => document.querySelector(at).click()", opened)
    # Another page has been drawn in its place.
    ui.page.wait_for_function("(at) => window.location.hash.startsWith('#work/Q915') && !document.querySelector(at)", arg=opened)
    return top


def is_back(ui, opened: str, top: float) -> None:
    ui.page.wait_for_function(
        "([at, top]) => { const one = document.querySelector(at);"
        " return one && one === document.activeElement && Math.abs(one.getBoundingClientRect().top - top) < 3; }",
        arg=[opened, top],
    )


@pytest.mark.parametrize("a_page", [a_work_page, today], ids=["a work", "today"])
def test_back_is_to_the_picture_that_was_opened_where_it_was(ui, a_page):
    a_page(ui)
    top = leave_by(ui, OPENED)

    ui.page.go_back()

    is_back(ui, OPENED, top)


def test_what_comes_late_over_the_picture_does_not_move_it(ui):
    """*Like it* answers well after *Elsewhere* on the way back, and stands over it."""
    a_work_page(ui)
    top = leave_by(ui, OPENED)
    late = ui.hold("**/api/works/w1/related")

    ui.page.go_back()
    is_back(ui, OPENED, top)
    late.let_go()

    expect(ui.page.locator("#view .hang-link[href*='like-0']")).to_have_count(1)
    is_back(ui, OPENED, top)


def test_somebody_who_scrolls_is_not_brought_back(ui):
    """The page is theirs from the first thing they do on it, whatever has still to come."""
    a_work_page(ui)
    leave_by(ui, OPENED)
    late = ui.hold("**/api/works/w1/beyond")
    ui.page.go_back()
    ui.page.wait_for_selector("#view .work-room")
    ui.page.wait_for_function("() => document.querySelector('#view').style.minHeight !== ''")

    ui.page.mouse.move(600, 400)
    ui.page.mouse.wheel(0, -4000)
    ui.page.wait_for_function("() => window.scrollY === 0")
    late.let_go()

    expect(ui.page.locator(OPENED)).to_have_count(1)
    ui.page.wait_for_timeout(500)  # sleep: proves a page that has all come does not then move under somebody
    assert ui.page.evaluate("() => window.scrollY") == 0
