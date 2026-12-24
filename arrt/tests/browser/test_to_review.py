"""New arrivals, and its count beside its name, in a real browser against a real server.

The page brings the works that wait for a verdict, whichever Get each came with, and
leads to that Get (`test_new_arrivals.py` holds the looking and the deciding). The count
sits on its own link as a quiet number after the words *New arrivals*, and is said in
words to a screen reader, so it is never a bare number.
A verdict takes a work off the count at once. The listing is answered by the test, which is
what lets a count change between two reads.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import a_candidate, a_candidate_page, a_card, a_run, a_verdict, an_instance_listing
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


def test_its_link_says_how_many_wait_in_words_and_a_number(ui):
    ui.serve("**/api/runs?awaiting=true", TWO_RUNS)
    ui.open("#to_review")
    page_link = ui.page.locator(ARRIVALS)
    count = page_link.locator(".arrivals-count")
    count.wait_for()

    expect(page_link).to_have_text(re.compile(r"^\s*New arrivals\s*3\s*$"), use_inner_text=True)
    expect(page_link).to_have_attribute("aria-label", "New arrivals: 3 works waiting")
    # A figure in the line and no badge: these can wait for ever, so nothing about it asks.
    fill, border = count.evaluate("(n) => [getComputedStyle(n).backgroundColor, getComputedStyle(n).borderTopWidth]")
    assert (fill, border) == ("rgba(0, 0, 0, 0)", "0px")
    # Said once: Activity, where it was counted when it was a queue, is not counted.
    expect(ui.page.locator("li.section[data-section='activity'] [data-count-slot]")).to_have_count(0)


def test_with_nothing_waiting_its_link_shows_no_count(ui):
    ui.serve("**/api/runs?awaiting=true", NOTHING)
    ui.open("#collection")
    ui.page.wait_for_selector("#view *")
    # The count is written when the listing answers, and an answer of nothing
    # writes nothing a wait could name: so the page is let go quiet first, the
    # listing's request and the write after it both in.
    ui.page.wait_for_load_state("networkidle")

    expect(ui.page.locator(".arrivals-count")).to_have_count(0)
    expect(ui.page.locator(ARRIVALS)).not_to_have_attribute("aria-label")


def test_it_is_a_page_of_the_collection(ui):
    ui.serve("**/api/runs?awaiting=true", NOTHING)
    ui.open("#collection")

    ui.page.click(ARRIVALS)

    ui.page.wait_for_selector("#view h1:text-is('New arrivals')")


def test_a_verdict_takes_the_work_off_the_count(ui):
    one = waiting([a_run(run_id=GET_ID, kind="get", intent=None)], {GET_ID: 1})
    judged = {"done": False}

    def listing(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(NOTHING if judged["done"] else one))

    def verdict(route):
        judged["done"] = True
        body = a_verdict(work=a_candidate(work_id="work-1", verdict="accepted"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    ui.page.route("**/api/runs?awaiting=true", listing)
    ui.page.route("**/api/candidates/work-1/verdict", verdict)
    card = a_card(work=a_candidate(work_id="work-1"))
    ui.serve(f"**/api/runs/{GET_ID}/candidates*", a_candidate_page([card], run=a_run(run_id=GET_ID, kind="get", intent=None)))
    ui.serve_image("**/api/candidate-images/*/preview")
    ui.serve("**/api/candidates/work-1", a_card(work=a_candidate(work_id="work-1", verdict="accepted")).model_dump(mode="json"))
    ui.open(f"#review/{GET_ID}")
    count = ui.page.locator(f"{ARRIVALS} .arrivals-count")
    # Written, though Review is not a page of the Collection and shows no line of them.
    count.first.wait_for(state="attached")

    ui.page.click("li.card button:text-is('Accept')")

    count.first.wait_for(state="detached")


def test_turning_a_scan_down_reads_the_count_again(ui):
    """Turning down the only scan leaves nothing to accept, so the work leaves New arrivals."""
    one = waiting([a_run(run_id=GET_ID, kind="get", intent=None)], {GET_ID: 1})
    turned = {"down": False}

    def listing(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(NOTHING if turned["down"] else one))

    def reject(route):
        turned["down"] = True
        route.fulfill(status=200, content_type="application/json", body=json.dumps({}))

    ui.page.route("**/api/runs?awaiting=true", listing)
    ui.page.route("**/api/candidate-images/*/reject", reject)
    card = a_card(work=a_candidate(work_id="work-1"))
    ui.serve(f"**/api/runs/{GET_ID}/candidates*", a_candidate_page([card], run=a_run(run_id=GET_ID, kind="get", intent=None)))
    ui.serve("**/api/candidates/work-1/images", an_instance_listing())
    ui.serve("**/api/candidates/work-1", card.model_dump(mode="json"))
    ui.serve_image("**/api/candidate-images/*/preview")
    ui.open(f"#review/{GET_ID}")
    count = ui.page.locator(f"{ARRIVALS} .arrivals-count")
    # Written, though Review is not a page of the Collection and shows no line of them.
    count.first.wait_for(state="attached")
    ui.page.click("li.card summary")

    ui.page.click("li.card button:has-text('Turn it down')")

    count.first.wait_for(state="detached")
