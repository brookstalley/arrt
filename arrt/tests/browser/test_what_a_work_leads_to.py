"""Where a work's page leads: its facts, its credit, what is like it here and elsewhere, and
the viewer going through the list it was opened from.

Every answer is the test's (`work_page.serve_a_work`), so none asks a registry.
"""

import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from work_page import an_offer, beyond, serve_a_work

VIEWER = "dialog.looking[open]"


def open_the_page(ui, work, *, others=(), **answers):
    path = serve_a_work(ui, work, **answers)
    serve_pictures(ui, [work, *others])
    ui.open(f"#work/{work['artwork_id']}")
    ui.page.wait_for_selector(".work-room")
    return path


def a_facet(kind, value, qid=None):
    return {"kind": kind, "value": value, "derivation": "inferred", "source_note": None, "value_qid": qid}


# -- about it -----------------------------------------------------------------------


def test_the_description_is_whole_and_credited_with_a_way_to_its_page(ui):
    whole = " ".join(f"Sentence {n} of what the museum wrote." for n in range(1, 60))
    credit = {"source": "Art Institute of Chicago", "url": "https://www.artic.edu/artworks/111628", "licence": "CC BY 4.0"}
    open_the_page(ui, a_pictured_work("w1", description=whole), detail={"description_credit": credit})

    expect(ui.page.locator(".work-story .described")).to_have_text(whole)
    said = ui.page.locator(".work-story .described-by")
    expect(said).to_have_text("From Art Institute of Chicago, CC BY 4.0")
    expect(said.locator("a")).to_have_attribute("href", credit["url"])
    expect(said.locator("a")).to_have_attribute("rel", re.compile("noopener"))


def test_the_households_own_words_stand_apart_from_the_museums(ui):
    """Under a name that says whose they are, and never among the credited words."""
    credit = {"source": "Wikipedia", "url": "https://en.wikipedia.org/wiki/Nighthawks", "licence": "CC BY-SA 4.0"}
    work = a_pictured_work("w1", description="A diner at night.", commentary="Someone is always awake.")
    open_the_page(ui, work, detail={"description_credit": credit})

    expect(ui.page.locator(".work-commentary h3")).to_have_text("Your words for its label")
    expect(ui.page.locator(".work-commentary .commentary-text")).to_have_text("Someone is always awake.")
    expect(ui.page.locator(".work-story .described")).to_have_text("A diner at night.")


def test_a_description_nobody_is_credited_for_says_no_source(ui):
    open_the_page(ui, a_pictured_work("w1", description="A diner at night."))

    expect(ui.page.locator(".work-story .described")).to_be_visible()
    expect(ui.page.locator(".described-by")).to_have_count(0)


def test_each_fact_leads_to_its_page_or_to_yours_that_share_it(ui):
    """A topic with an item opens it, one without opens Works on that value (escaped, for a
    value holding what the address itself is written in), and the artist opens the artist."""
    facts = [
        a_facet("artist", "Edward Hopper"),
        a_facet("movement", "American modernism", "Q1262124"),
        a_facet("era", "1940s", "Q36297"),
        a_facet("subject", "100% night | street & diner"),
    ]
    artist = {
        "artist_id": "a1",
        "name": "Edward Hopper",
        "nationality": None,
        "birth_year": None,
        "death_year": None,
        "bio": None,
    }
    work = {**a_pictured_work("w1"), "artist": {**artist, "wikidata_qid": None, "wikidata_qid_set_by": None}}
    open_the_page(ui, work, detail={"facets": facts})

    led = ui.page.locator(".filed-under a")
    expect(led).to_have_text(["Edward Hopper", "American modernism", "1940s", "100% night | street & diner"])
    ways = led.evaluate_all("(links) => links.map((a) => a.hash)")  # one-shot: once all four are drawn
    assert ways[0].startswith("#artist/a1")
    assert ways[1].startswith("#topic/Q1262124")
    assert ways[2].startswith("#topic/Q36297")
    led.nth(3).click()
    ui.page.wait_for_function("() => window.location.hash.startsWith('#collection?')")
    # As one value: escaped for the address, and read back out of it by Works.
    with ui.page.expect_request(lambda request: "/api/works?" in request.url and "subject=" in request.url) as asked:
        ui.page.reload()
    assert parse_qs(urlsplit(asked.value.url).query)["subject"] == ["100% night | street & diner"]


# -- like it, here ---------------------------------------------------------------------


def test_what_is_like_it_here_hangs_with_why_each_is(ui):
    near, far = a_pictured_work("near", 1000, 1400, title="Automat"), a_pictured_work("far", title="Frieze")
    related = [(near, [{"kind": "artist", "value": "Edward Hopper"}]), (far, [{"kind": "palette", "value": "Green"}])]
    open_the_page(ui, a_pictured_work("w1", title="Nighthawks"), others=(near, far), related=related)

    tiles = ui.page.locator("section[aria-labelledby='like-it'] .hang li")
    expect(tiles.locator(".hang-title")).to_have_text(["Automat", "Frieze"])
    expect(tiles.locator(".hang-why")).to_have_text(["Also by Edward Hopper", "In the same green"])
    expect(tiles.locator("a").first).to_have_attribute("href", re.compile("^#work/near"))


def test_the_only_work_you_have_says_so(ui):
    open_the_page(ui, a_pictured_work("w1"))

    expect(ui.page.locator("section[aria-labelledby='like-it'] .passage-said")).to_have_text("It is the only work you have.")


# -- elsewhere ----------------------------------------------------------------------------


def elsewhere(ui):
    return ui.page.locator("section[aria-labelledby='elsewhere']")


def test_what_it_leads_to_holds_its_place_until_it_comes(ui):
    """Its name is there and what is under it does not move when the pictures arrive."""
    work = a_pictured_work("w1")
    path = serve_a_work(ui, work)
    serve_pictures(ui, [work])
    waiting = []

    def hold(route):
        waiting.append(route)

    ui.page.route(f"{path}/beyond", hold)
    ui.open("#work/w1")

    expect(elsewhere(ui).locator(".passage-said")).to_have_text("Looking further afield…")
    expect(ui.page.locator("#like-it")).to_be_visible()
    expect(ui.page.locator("section[aria-labelledby='like-it']")).not_to_have_attribute("data-waiting", "")
    below = "() => document.querySelector('.work-record').getBoundingClientRect().top + scrollY"
    before = ui.page.evaluate(below)
    offers = beyond(an_offer("Q1", "Automat"), an_offer("Q2", "Chop Suey"))
    waiting[0].fulfill(status=200, content_type="application/json", body=json.dumps(offers))
    expect(elsewhere(ui).locator(".hang-title")).to_have_text(["Automat", "Chop Suey"])

    assert ui.page.evaluate(below) == pytest.approx(before, abs=4)


def test_it_asks_again_while_the_answer_is_unfinished_and_adds_what_came(ui):
    """What was hung stays as it was, with the keyboard where it stood; the rest joins the
    end, once each; and nothing is asked once the answer is complete."""
    first, late = an_offer("Q1", "Automat"), an_offer("Q2", "Chop Suey", reasons=(("movement", "Realism"),))
    open_the_page(
        ui,
        a_pictured_work("w1"),
        leads_to=[beyond(first, complete=False), beyond(late, first, complete=False), beyond(late, first)],
    )
    titles = elsewhere(ui).locator(".hang-title")
    expect(titles).to_have_text(["Automat"])
    keep = elsewhere(ui).get_by_role("button", name="Keep Automat")
    keep.focus()

    expect(titles).to_have_text(["Automat", "Chop Suey"])
    expect(keep).to_be_focused()
    with ui.page.expect_request("**/beyond"):
        pass
    ui.page.wait_for_timeout(4_000)  # sleep: no fourth ask comes, and the wait between two is three seconds
    assert len(ui.requests_matching("/beyond")) == 3
    expect(titles).to_have_text(["Automat", "Chop Suey"])


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        (
            beyond(state="not_configured", reason="not_configured"),
            "Arrt looks for these on Wikidata, which is not set up on this server.",
        ),
        (beyond(state="unavailable", reason="registry_unavailable"), "What it leads to could not be looked up just now."),
        (beyond(reason="nothing_to_go_on"), "Too little is known about it to say what it leads to."),
        (beyond(), "Nothing was found that it leads to."),
        ((500, {"error": "No."}), "What it leads to could not be read just now."),
    ],
    ids=["not set up", "an outage", "nothing to go on", "nothing found", "failed"],
)
def test_nothing_elsewhere_says_why_in_its_own_place(ui, answer, words):
    open_the_page(ui, a_pictured_work("w1"), leads_to=answer)

    expect(elsewhere(ui).locator(".passage-said")).to_have_text(words)
    expect(ui.page.locator("#error")).to_be_hidden()


def test_keep_asks_for_the_work_and_says_so_where_it_was_pressed(ui):
    open_the_page(ui, a_pictured_work("w1"), leads_to=beyond(an_offer("Q1", "Automat"), an_offer("Q2", "Chop Suey")))
    asked = []

    def got(route):
        asked.append(json.loads(route.request.post_data))
        route.fulfill(status=202, content_type="application/json", body=json.dumps({"run": None, "skipped": []}))

    ui.page.route("**/api/gets", got)
    keep = elsewhere(ui).get_by_role("button", name="Keep Chop Suey")
    keep.click()

    tile = elsewhere(ui).locator("li", has_text="Chop Suey")
    expect(tile.locator(".keep-status")).to_contain_text("Keeping it.")
    assert asked == [{"qids": ["Q2"], "keep": True}]
    expect(ui.page.locator("#view .action:not(.quiet):visible"), "Hang… is the page's one filled act").to_have_count(1)


# -- the viewer, from a list -----------------------------------------------------------------


def test_the_picture_opens_the_viewer_and_its_arrows_go_through_the_list_it_came_from(ui):
    """Pressed in a hang, the picture's page walks that hang, in its order, past the work with
    no picture; the same page by its address walks nothing."""
    here = a_pictured_work("w1", title="Nighthawks")
    first, bare, last = (
        a_pictured_work("w2", title="Automat"),
        a_pictured_work("w3", title="Unseen"),
        a_pictured_work("w4", title="Frieze"),
    )
    bare["image"], bare["picture"] = {"available": False, "note": None}, None
    works = [here, first, bare, last]
    related = [(one, [{"kind": "artist", "value": "Edward Hopper"}]) for one in works[1:]]
    for one in works:
        serve_a_work(ui, one, related=related if one is here else ())
    serve_pictures(ui, works)
    ui.open("#work/w1")
    ui.page.click("section[aria-labelledby='like-it'] a:has-text('Automat')")
    expect(ui.page.locator("h1")).to_have_text("Automat")

    ui.page.locator(".work-room > .picture").click()
    viewer = ui.page.locator(VIEWER)
    expect(viewer.locator(".looking-count")).to_have_text("1 of 2")
    ui.page.keyboard.press("ArrowRight")
    expect(viewer.locator(".looking-label")).to_contain_text("Frieze")
    ui.page.keyboard.press("Escape")
    # The keyboard is back on the button that does what the picture does.
    expect(ui.page.locator(".label-acts button:text-is('Look closely')")).to_be_focused()

    # The same page by its address, in the same sitting, so nothing of the list is owed to it.
    ui.navigate("#settings")
    ui.page.wait_for_selector("ul.settings-index")
    ui.navigate("#work/w2")
    ui.page.click(".label-acts button:text-is('Look closely')")
    expect(viewer.locator(".looking-picture")).to_have_attribute("alt", re.compile("Automat"))
    expect(viewer.get_by_role("button", name="Next")).to_have_count(0)
