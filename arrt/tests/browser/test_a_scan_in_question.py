"""A work kept before Arrt compared scans, whose scan may not be the whole picture: asked on its own page, and answered there.

What the server finds and does is `tests/integration/test_keep.py`. Here is what a
person sees and presses, and that every way out of the question is one of theirs.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import a_candidate, an_instance, an_instance_listing
from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from work_page import a_work_detail, serve_a_work

SECTION = "#view section.work-scans"
WORK = a_pictured_work("watch", title="The Night Watch")
THE_COVER = an_instance(image_id="cover", work_id="kept", provider="commons", width=3745, height=5023, shows_picture=False)
THE_WHOLE = an_instance(
    image_id="whole", work_id="kept", provider="rijksmuseum", is_selected=False, width=14645, height=12158, shows_picture=True
)


@pytest.fixture
def asked(ui):
    """The page of a held work with the question on it, and what is posted in answer."""
    posted: list[dict] = []
    path = serve_a_work(ui, WORK, detail={"scan_question": {"work_id": "kept"}})
    serve_pictures(ui, [WORK])
    ui.serve_image("**/api/candidate-images/**")
    candidate = a_candidate(work_id="kept", title="The Night Watch")
    ui.serve("**/api/candidates/kept/images", an_instance_listing([THE_COVER, THE_WHOLE], work=candidate))

    def answered(route):
        posted.append(route.request.post_data_json)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(a_work_detail(WORK)))

    ui.page.route(f"{path}/scan", answered)
    ui.open("#work/watch")
    expect(ui.page.locator(f"{SECTION} button.arrival-scan")).to_have_count(2)
    return posted


def the_act(ui):
    return ui.page.locator(f"{SECTION} button.action")


def test_the_scans_stand_side_by_side_and_each_says_what_it_is(ui, asked):
    expect(ui.page.locator(f"{SECTION} h2")).to_have_text("Is this the whole picture?")
    cover, whole = (ui.page.locator(f"{SECTION} button.arrival-scan").nth(at) for at in range(2))

    expect(cover).to_contain_text("Yours now")
    expect(cover).to_contain_text("Seems a detail, or another picture")
    expect(cover).to_have_attribute("aria-pressed", "true")
    expect(whole).to_contain_text("Rijksmuseum")
    expect(whole).not_to_contain_text("Seems a detail")
    expect(ui.page.locator(SECTION)).not_to_contain_text("Arrt would take")


def test_one_press_and_the_act_take_another_scan_in_its_place(ui, asked):
    expect(the_act(ui)).to_have_text("It is the right one")
    ui.page.locator(f"{SECTION} button.arrival-scan").nth(1).click()
    expect(the_act(ui)).to_have_text("Take this one instead")
    assert asked == [], "looking at a scan takes nothing"

    the_act(ui).click()

    expect(ui.page.locator(SECTION)).to_have_count(0)
    expect(ui.page.locator("#view .strip-said")).to_have_text("The other scan is on its way. This one stays until it has come.")
    assert asked == [{"image_id": "whole"}]


def test_saying_it_is_right_ends_the_question(ui, asked):
    the_act(ui).click()

    expect(ui.page.locator(SECTION)).to_have_count(0)
    expect(ui.page.locator("#view .strip-said")).to_have_text("It stays as it is.")
    assert asked == [{"image_id": "cover"}]


def test_a_refusal_is_said_beside_the_act_and_the_question_stays(ui, asked):
    ui.page.route(
        "**/api/works/watch/scan",
        lambda route: route.fulfill(
            status=400, content_type="application/json", body=json.dumps({"error": "It is being fetched now."})
        ),
    )
    ui.page.locator(f"{SECTION} button.arrival-scan").nth(1).click()
    the_act(ui).click()

    expect(ui.page.locator(f"{SECTION} [role=alert]")).to_have_text(
        re.compile("Couldn't take that scan instead: It is being fetched now. Nothing was changed.")
    )
    expect(the_act(ui)).to_have_text("Take this one instead")


def test_the_page_is_there_before_its_scans_are(ui):
    held = []
    serve_a_work(ui, WORK, detail={"scan_question": {"work_id": "kept"}})
    serve_pictures(ui, [WORK])

    def hold(route):
        held.append(route)

    ui.page.route("**/api/candidates/kept/images", hold)
    ui.open("#work/watch")

    expect(ui.page.locator("#view h1")).to_have_text("The Night Watch")
    expect(ui.page.locator(SECTION)).to_contain_text("Looking at its scans…")
    assert held, "the page never asked for them"


def test_a_work_nothing_is_asked_about_has_no_such_part(ui):
    serve_a_work(ui, WORK)
    serve_pictures(ui, [WORK])
    ui.open("#work/watch")

    expect(ui.page.locator("#view h1")).to_have_text("The Night Watch")
    expect(ui.page.locator(SECTION)).to_have_count(0)
