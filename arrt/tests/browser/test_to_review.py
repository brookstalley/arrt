"""New arrivals, and its place in the navigation, in a real browser against a real server.

The page brings the works that wait for a verdict, whichever Get each came with, and
leads to that Get (`test_new_arrivals.py` holds the looking and the deciding). Its link
says its name and nothing of how many wait. The listing is answered by the test.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import a_candidate, a_candidate_page, a_card, a_run
from playwright.sync_api import expect

from arrt.http.models import RunListOut

GET_ID = "get-1"
SEARCH_ID = "search-1"


def waiting(runs, counts) -> dict:
    return RunListOut(
        runs=runs,
        count=len(runs),
        total=len(runs),
        truncated=False,
        awaiting_works=sum(counts.values()),
        awaiting=counts,
    ).model_dump(mode="json")


TWO_RUNS = waiting(
    [a_run(run_id=GET_ID, kind="get", intent=None), a_run(run_id=SEARCH_ID, intent="Quiet interiors")],
    {GET_ID: 2, SEARCH_ID: 1},
)
NOTHING = waiting([], {})


def bring(ui) -> None:
    """The works of `TWO_RUNS`, two of the Get's and one of the search's."""
    for run_id, names, fields in (
        (GET_ID, ("Nighthawks", "Automat"), {"kind": "get", "intent": None}),
        (SEARCH_ID, ("Mountain Lake",), {"intent": "Quiet interiors"}),
    ):
        provenance = "chosen" if run_id == GET_ID else "proposed"
        cards = [a_card(work=a_candidate(work_id=name, title=name, provenance=provenance)) for name in names]
        ui.serve(f"**/api/runs/{run_id}/candidates*", a_candidate_page(cards, run=a_run(run_id=run_id, **fields)))
    ui.serve("**/api/runs?awaiting=true", TWO_RUNS)
    ui.serve_image("**/api/candidate-images/*/preview*")


def test_it_brings_what_every_get_is_waiting_on_and_says_which_get(ui):
    """Every waiting work of every Get, in the order the Gets are listed.

    This read a table of the Gets, headed *3 works to review*, until the page became the
    pictures themselves. What waits and which Get each came with are held as before; the
    heading's count is gone from the page on purpose (`experience-vision.md`, rule 6),
    and the number beside the page's name is held below.
    """
    bring(ui)
    ui.open("#to_review")

    title, kicker = ui.page.locator("#view .label-title"), ui.page.locator("#view .label-kicker")
    for name, why in (
        ("Nighthawks", "You chose it"),
        ("Automat", "You chose it"),
        ("Mountain Lake", "You asked for “Quiet interiors”"),
        ("Nighthawks", "You chose it"),
    ):
        expect(title).to_have_text(name)
        expect(kicker).to_have_text(why)
        ui.page.get_by_role("button", name="Next").click()


def test_a_get_opens_on_its_own_page_where_it_is_reviewed(ui):
    """A Get's page is its review (the owner's ruling, 2026-10-02): the line saying why a
    picture is here leads to it, and no second way to Review is offered."""
    bring(ui)
    ui.open("#to_review")

    ui.page.click(".arrival-more button[aria-haspopup]")
    ui.page.get_by_role("menuitem", name="How it was found").click()
    expect(ui.page.get_by_role("link", name="Open the Get it came from")).to_be_visible()
    expect(ui.page.get_by_role("link", name="See everything it found")).to_have_count(0)
    ui.page.keyboard.press("Escape")
    ui.page.locator("#view .label-kicker a").click()

    ui.page.wait_for_function(f"() => window.location.hash.startsWith('#get/{GET_ID}')")


def test_a_search_still_opens_review(ui):
    """The paired negative: only a Get moved. A discovery run's works are judged on Review."""
    bring(ui)
    ui.open("#to_review?work=Mountain%20Lake")
    expect(ui.page.locator("#view .label-title")).to_have_text("Mountain Lake")

    ui.page.click(".arrival-more button[aria-haspopup]")
    ui.page.get_by_role("menuitem", name="How it was found").click()
    ui.page.get_by_role("link", name="See everything it found").click()

    ui.page.wait_for_function(f"() => window.location.hash.startsWith('#review/{SEARCH_ID}')")


def test_with_nothing_waiting_it_says_so(ui):
    ui.serve("**/api/runs?awaiting=true", NOTHING)
    ui.open("#to_review")

    expect(ui.page.locator("#view .empty-lead")).to_have_text("Nothing new has arrived.")
    expect(ui.page.locator("#view .empty").get_by_role("link")).to_have_text(["Go to Today", "Go to Discover"])
    expect(ui.page.locator("#view .arrival")).to_have_count(0)


#: The page's own link, on Collection's line under the masthead.
ARRIVALS = ".section-line a[data-view='to_review']"


def test_its_link_never_says_how_many_wait(ui):
    """What waits is art to look at and may wait for ever, so nothing beside its name asks
    for it (`experience-vision.md`, rule 6). Today says what has arrived."""
    bring(ui)
    ui.open("#to_review")
    # Three wait, and the page has read them.
    expect(ui.page.locator("#view .arrival .label-title")).to_be_visible()
    # A count would be written when its own read answered, after the page.
    ui.page.wait_for_load_state("networkidle")

    page_link = ui.page.locator(ARRIVALS)
    expect(page_link).to_have_text(re.compile(r"^\s*New arrivals\s*$"))
    expect(page_link).not_to_have_attribute("aria-label")
    # Nor is it counted under Activity, where it was a queue.
    expect(ui.page.locator("li.section[data-section='activity'] [data-count-slot]")).to_have_count(0)


def test_it_is_a_page_of_the_collection(ui):
    ui.serve("**/api/runs?awaiting=true", NOTHING)
    ui.open("#collection")

    ui.page.click(ARRIVALS)

    ui.page.wait_for_selector("#view h1:text-is('New arrivals')")
