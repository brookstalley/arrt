"""The room and the label on it, in a real browser, on the colours that break a page.

`tests/unit/test_the_room.py` holds that the rule answers readable colours for the whole
cube. What is held here is that the page uses them: every word in a room, and the
masthead over it, against the ground actually drawn behind it, in both schemes.
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import a_listing, an_artist
from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect

#: White, black, the middling grey neither ink can be read on, a saturated colour in the
#: same band, and none.
MATS = ["#ffffff", "#000000", "#757575", "#d0342c", None]

#: Every element with words of its own under `root`, with its colour and its contrast
#: against the nearest ground painted behind it.
CONTRASTS = """(root) => {
  const read = (colour) => colour.match(/[\\d.]+/g).map(Number);
  const light = ([r, g, b]) => [r, g, b].map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, at) => sum + v * [0.2126, 0.7152, 0.0722][at], 0);
  const behind = (node) => { for (let at = node; at; at = at.parentElement) {
    const ground = read(getComputedStyle(at).backgroundColor); if (ground.length < 4 || ground[3] === 1) return ground; } };
  return [...document.querySelectorAll(root + ', ' + root + ' *')]
    .filter((n) => n.checkVisibility() && !n.closest('.visually-hidden'))
    .filter((n) => [...n.childNodes].some((c) => c.nodeType === 3 && c.data.trim()))
    .map((n) => { const [a, b] = [light(read(getComputedStyle(n).color)), light(behind(n))].sort((x, y) => y - x);
      return [n.textContent.trim().slice(0, 40), Math.round(100 * (a + 0.05) / (b + 0.05)) / 100]; });
}"""


def today_on(ui, *mats) -> list[dict]:
    """Today, whose newest works are these, the first of them in its own room."""
    hopper = an_artist(name="Edward Hopper", nationality="American", born=1882, died=1967)
    works = [
        a_pictured_work(
            f"w{at}",
            mat=mat,
            title="Nighthawks",
            artist=hopper,
            date_created="1942",
            medium="Oil on canvas",
            description="A diner at night. Four people sit in it.",
        )
        for at, mat in enumerate(mats)
    ]
    serve_pictures(ui, works)
    ui.serve("**/api/works?sort=newest*", {**a_listing([]), "works": works, "total": len(works)})
    ui.open("#today")
    ui.page.locator("#view .room").wait_for()
    return works


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("mat", MATS)
def test_every_word_in_the_room_and_over_it_can_be_read(ui, a_health_reading, a_wall_reading, mat, scheme):
    """The masthead's words among them, and the word it says when something is wrong."""
    ui.page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    ui.serve("**/api/health", a_health_reading(walls=[a_wall_reading(name="The study", absent=True)]))
    today_on(ui, mat)
    ui.page.locator("header.masthead.in-room").wait_for()
    expect(ui.page.locator("#status[data-state='unwell']")).to_be_visible()

    for root in ("#view .room", "header.masthead"):
        words = ui.page.evaluate(CONTRASTS, root)
        assert len(words) >= 5, f"{root} has hardly a word in it: {words}"
        faint = [word for word in words if word[1] < 4.5]
        assert not faint, f"on {mat}, in {root}: {faint}"


def test_the_masthead_stands_in_the_room_and_leaves_it_with_the_page(ui):
    today_on(ui, "#000000")
    masthead = ui.page.locator("header.masthead")

    ground = ui.page.locator("#view .room").evaluate("(n) => getComputedStyle(n).backgroundColor")
    expect(masthead).to_have_css("background-color", ground)

    ui.page.click("#front a[data-view='walls']")
    ui.page.wait_for_selector("#view h1:text-is('Walls')")
    expect(ui.page.locator("header.masthead.in-room")).to_have_count(0)
    expect(masthead).not_to_have_css("background-color", ground)


def test_the_room_is_the_full_width_of_the_window(ui):
    ui.page.set_viewport_size({"width": 1280, "height": 800})
    today_on(ui, "#3b4a3f")

    edges = ui.page.locator("#view .room").evaluate(
        "(n) => { const b = n.getBoundingClientRect(); return [b.left, document.documentElement.clientWidth - b.right]; }"
    )
    assert edges == [0, 0]


def test_the_label_says_who_what_when_and_a_few_words(ui):
    today_on(ui, "#3b4a3f")
    label = ui.page.locator("#view .room .wall-label")

    expect(label.locator(".label-artist")).to_have_text("Edward Hopper", use_inner_text=True)
    expect(label.locator(".label-life")).to_have_text("American, 1882–1967", use_inner_text=True)
    expect(label.locator(".label-title")).to_have_text("Nighthawks", use_inner_text=True)
    expect(label.locator(".label-facts > span")).to_have_text(["1942", "Oil on canvas"], use_inner_text=True)
    expect(label.locator(".label-words")).to_have_text("A diner at night. Four people sit in it.", use_inner_text=True)


def test_a_label_leaves_no_trace_of_what_nobody_knows(ui):
    """No dash, no "unknown", and no empty line holding a place."""
    ui.open("#settings")
    ui.page.wait_for_selector("ul.settings-index")
    ui.page.evaluate("""async () => {
        const { label } = await import("/static/core/label.js");
        document.querySelector('#view').replaceChildren(label({ title: "Untitled (Blue)" }));
      }""")
    label = ui.page.locator("#view .wall-label")

    expect(label).to_have_text("Untitled (Blue)", use_inner_text=True)
    expect(label.locator("> *")).to_have_count(1)


def test_a_museum_s_markup_is_text_on_a_label(ui):
    ui.open("#settings")
    ui.page.wait_for_selector("ul.settings-index")
    ui.page.evaluate("""async () => {
        const { label } = await import("/static/core/label.js");
        const description = "Shown as <img src=x onerror='window.ran = true'> in the catalogue. More.";
        document.querySelector('#view').replaceChildren(label({ title: "Study", description }, { sentences: 1 }));
      }""")

    expect(ui.page.locator("#view .label-words")).to_contain_text("in the catalogue.", use_inner_text=True)
    expect(ui.page.locator("#view .wall-label img")).to_have_count(0)
    assert ui.page.evaluate("() => window.ran === undefined")


def test_today_with_no_picture_at_all_says_so_and_offers_a_way_to_one(ui):
    ui.serve("**/api/works?sort=newest*", a_listing([]))
    ui.open("#today")

    expect(ui.page.locator("#view .empty")).to_contain_text("There is no picture to show yet.", use_inner_text=True)
    expect(ui.page.locator("#view .empty a[href='#topics']")).to_be_visible()
    expect(ui.page.locator("header.masthead.in-room")).to_have_count(0)
