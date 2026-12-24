"""A page Wikidata has to be asked for opens on what the picture that was pressed had on it.

Wikidata takes seconds, and the tile already showed the work: its picture, its name, who
made it and when. The registry's reads are held open here for as long as a test looks, so
what is on the page is what the client had.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakeRegistry
from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from work_page import an_offer, beyond, serve_a_work

from arrt.library.registry import RegistryArtist, RegistryCreator, RegistryWork, RegistryWorkEntry

HOPPER = "Q203401"
AUTOMAT = "Q4825797"
GAS = "Q5526404"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/{}.jpg"

ROOM = "#view > .work-room"
SAID = f"{ROOM} .label-asking"


@pytest.fixture
def registry():
    return FakeRegistry(
        works={
            AUTOMAT: RegistryWork(
                qid=AUTOMAT,
                title="Automat",
                sitelinks=20,
                year=1927,
                image=COMMONS.format(AUTOMAT),
                creators=(RegistryCreator(qid=HOPPER, name="Edward Hopper"),),
                media=("oil paint",),
                holders=(),
                height_cm=71.4,
                width_cm=91.4,
            )
        },
        artists={
            HOPPER: RegistryArtist(
                qid=HOPPER,
                name="Edward Hopper",
                born=1882,
                died=1967,
                works=(RegistryWorkEntry(qid=GAS, title="Gas", sitelinks=12, year=1940, image=COMMONS.format(GAS)),),
                works_total=1,
            )
        },
    )


@pytest.fixture
def held_open(ui):
    """The registry's answers, kept back until the test lets them go."""
    return ui.hold(re.compile(r"/api/registry/"))


def press(ui):
    """Press *Automat*, once its picture is showing."""
    tile = f"#view .hang-link[href*='{AUTOMAT}'] img"
    ui.page.locator(tile).scroll_into_view_if_needed()
    ui.page.wait_for_function("(at) => document.querySelector(at).naturalWidth > 0", arg=tile)
    ui.page.locator(tile).click()


@pytest.fixture
def pressed(ui, held_open):
    """*Automat* pressed on the page of a work that leads to it."""
    work = a_pictured_work("w1", title="Nighthawks")
    serve_a_work(ui, work, leads_to=beyond(an_offer(AUTOMAT, "Automat")))
    serve_pictures(ui, [work])
    ui.open("#work/w1")
    press(ui)
    return held_open


def test_a_work_is_there_at_once_and_its_picture_is_never_drawn_again(ui, pressed):
    label = ui.page.locator(f"{ROOM} .wall-label")
    expect(label.locator(".label-title")).to_have_text("Automat")
    expect(label.locator(".label-artist")).to_have_text("Edward Hopper")
    expect(label.locator(".label-facts")).to_have_text("1927")
    expect(label.get_by_role("button", name="Keep Automat")).to_be_visible()
    expect(ui.page.locator(SAID)).to_have_text("Asking Wikidata for the rest…")
    before = ui.page.evaluate(
        """(room) => {
            window.stood = document.querySelector(`${room} > .picture`);
            const box = window.stood.getBoundingClientRect();
            return [box.x, box.y, box.width, box.height];
        }""",
        ROOM,
    )

    pressed.let_go()

    expect(label.locator(".label-facts")).to_have_text("1927Oil paint71.4 × 91.4 cm")
    expect(ui.page.locator(SAID)).to_have_text("")
    expect(ui.page.locator("#about-it")).to_be_visible()
    after = ui.page.evaluate(
        """(room) => {
            const box = document.querySelector(`${room} > .picture`).getBoundingClientRect();
            return [window.stood === document.querySelector(`${room} > .picture`), box.x, box.y, box.width, box.height];
        }""",
        ROOM,
    )
    assert after == [True, *before], "the picture was drawn again, or it moved"


def test_the_tiles_own_copy_stands_in_until_the_large_one_is_here(ui, held_open):
    """The page is not seen without the picture that was on the page before it."""
    work = a_pictured_work("w1", title="Nighthawks")
    serve_a_work(ui, work, leads_to=beyond(an_offer(AUTOMAT, "Automat")))
    serve_pictures(ui, [work])
    larger = ui.hold(re.compile(r"Special:FilePath/.*width=(9|1\d)\d\d"))
    ui.open("#work/w1")
    press(ui)

    copy = ui.page.locator(f"{ROOM} .picture-under")
    expect(copy).to_have_js_property("complete", True)
    expect(copy).to_have_js_property("naturalWidth", 240)
    assert larger.waiting, "the large copy was never asked for, so nothing stood in for it"
    larger.let_go()
    expect(copy).to_have_count(0)


def test_when_wikidata_does_not_answer_the_work_stays_and_the_page_says_so(ui, pressed):
    pressed.refuse()

    expect(ui.page.locator(SAID)).to_contain_text("Wikidata could not be asked for the rest just now.")
    expect(ui.page.locator(f"{ROOM} .label-title")).to_have_text("Automat")
    expect(ui.page.locator(f"{ROOM} > .picture img")).not_to_have_count(0)


def test_an_artist_is_named_at_once_and_a_picture_of_theirs_follows(ui, pressed):
    ui.page.click(f"{ROOM} .label-artist a")

    expect(ui.page.locator(f"{ROOM} h1")).to_have_text("Edward Hopper")
    expect(ui.page.locator(SAID)).to_have_text("Asking Wikidata for their work…")
    pressed.let_go()
    expect(ui.page.locator(f"{ROOM} > .picture img").first).to_have_attribute("alt", "Gas")
    expect(ui.page.locator(f"{ROOM} h1")).to_have_text("Edward Hopper")


@pytest.mark.parametrize(
    ("address", "said"),
    [(f"#work/{AUTOMAT}", "Asking Wikidata about this work…"), (f"#artist/{HOPPER}", "Asking Wikidata about this artist…")],
    ids=["work", "artist"],
)
def test_a_page_opened_by_its_address_waits_in_the_shape_of_what_is_coming(ui, held_open, address, said):
    ui.serve_image("**/Special:FilePath/**")
    ui.open(address)

    expect(ui.page.locator(f"{ROOM}[aria-busy='true']")).to_be_visible()
    expect(ui.page.locator(SAID)).to_have_text(said)
    waiting = ui.page.locator(f"{ROOM} .picture-to-come").bounding_box()  # one-shot: it is drawn once, and nothing moves it
    assert waiting["height"] > 300
    held_open.let_go()
    expect(ui.page.locator(f"{ROOM} > .picture img").first).to_be_visible()
    expect(ui.page.locator(f"{ROOM}[aria-busy]")).to_have_count(0)
