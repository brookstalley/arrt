"""The salon hang, in a real browser: a wall of pictures with no hole in it.

`core/rows.js` decides where a row breaks, and `tests/unit/test_the_hang.py` holds that
over hundreds of walls. What is held here is that the page does as it says: the widths
a browser gives the tiles, and what a change of width does to somebody part-way through.
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, answering, on_a_page, serve_pictures
from playwright.sync_api import expect

#: The shapes that break a naive wall: three to one, one to two and a fifth, and
#: ordinary ones between them.
SHAPES = [(3000, 1000), (1000, 2200), (1600, 1200), (1200, 1600), (1000, 2200), (3000, 1000), (1400, 1400)] * 3
WORKS = [a_pictured_work(f"w{at}", *shape) for at, shape in enumerate(SHAPES)]

HANG = """
  const { hang } = await import("/static/core/hang.js");
  return [hang(given.works, given.options || {})];
"""

#: Each tile's box and its picture's, by the row it stands in.
ROWS = """() => {
  const wall = document.querySelector('.hang').getBoundingClientRect();
  const rows = [];
  for (const item of document.querySelectorAll('.hang li')) {
    const tile = item.getBoundingClientRect();
    const picture = item.querySelector('.picture').getBoundingClientRect();
    const last = rows.at(-1);
    if (last && Math.abs(last.top - tile.top) < 1) last.tiles.push(tile);
    else rows.push({ top: tile.top, height: picture.height, tiles: [tile] });
  }
  return rows.map((row) => ({
    left: row.tiles[0].left - wall.left,
    right: wall.right - row.tiles.at(-1).right,
    height: row.height,
    many: row.tiles.length,
  }));
}"""


def hung(ui, works=WORKS, **options) -> None:
    serve_pictures(ui, works)
    on_a_page(ui, HANG, {"works": works, "options": options})
    expect(ui.page.locator(".hang li")).to_have_count(len(works))
    ui.page.wait_for_function("() => document.querySelector('.hang li').style.width")


@pytest.mark.parametrize("width", [1440, 1000, 390])
def test_every_row_but_the_last_reaches_both_edges(ui, width):
    ui.page.set_viewport_size({"width": width, "height": 900})
    hung(ui)

    rows = ui.page.evaluate(ROWS)
    assert len(rows) > 2, "too few rows to say anything about"
    for row in rows[:-1]:
        assert abs(row["left"]) <= 1, f"a gap of {row['left']}px at the left of {row}"
        # Each tile is rounded down by at most a hundredth, so a row is short by less than a pixel.
        assert 0 <= row["right"] <= 1.5, f"a gap of {row['right']}px at the right of {row}"
    assert max(row["height"] for row in rows) <= 1.35 * 17 * 16 + 1


def test_a_picture_is_not_cropped_to_fit_its_row(ui):
    ui.page.set_viewport_size({"width": 1440, "height": 900})
    hung(ui)

    drawn = ui.page.locator(".hang li:not([data-matted]) .picture").evaluate_all(
        "(frames) => frames.map((f) => [f.clientWidth / f.clientHeight, Number(f.style.getPropertyValue('--shape'))])"
    )
    assert len(drawn) > len(WORKS) / 2
    for shape, own in drawn:
        assert shape == pytest.approx(own, rel=0.02)


#: Words the caption is made of that stand on two lines, whatever else is on them.
BROKEN_WORDS = """() => [...document.querySelectorAll('.hang-title')].flatMap((title) => {
  const text = title.firstChild;
  return [...text.data.matchAll(/[^ -]+/g)].filter((word) => {
    const range = document.createRange();
    range.setStart(text, word.index);
    range.setEnd(text, word.index + word[0].length);
    return new Set([...range.getClientRects()].map((box) => Math.round(box.top))).size > 1;
  }).map((word) => word[0]);
})"""


@pytest.mark.parametrize("width", [1440, 390, 320])
def test_a_long_word_under_a_narrow_picture_is_not_cut_in_two(ui, width):
    """The tile is given the word's width, and the picture hangs whole in the middle of it."""
    ui.page.set_viewport_size({"width": width, "height": 900})
    titles = ["Conversation in the Kitchen", "Kaleidoscope", "Improvisation"]
    works = [a_pictured_work(f"n{at}", 600, 1800, title=titles[at % 3]) for at in range(9)]
    hung(ui, works)

    assert ui.page.evaluate(BROKEN_WORDS) == []


def test_nothing_moves_when_the_pictures_arrive(ui):
    """Their shapes came with the works, so the wall is hung before a picture is here."""
    ui.page.set_viewport_size({"width": 1440, "height": 900})
    held = []

    def hold(route) -> None:
        held.append(route)

    ui.page.route("**/api/works/*/thumbnail*", hold)
    on_a_page(ui, HANG, {"works": WORKS})
    ui.page.wait_for_function("() => document.querySelector('.hang li').style.width")
    before = ui.page.evaluate(ROWS)
    assert held, "no picture was asked for, so none was waited for"
    answer = answering(WORKS)
    for route in held:
        answer(route)
    ui.page.wait_for_function("() => { const i = document.querySelector('.hang img'); return i.complete && i.naturalWidth > 0; }")

    assert ui.page.evaluate(ROWS) == before


def test_a_picture_whose_size_nobody_said_takes_its_shape_when_it_comes(ui):
    works = [{**work, "picture": None} for work in WORKS[:4]]
    ui.page.set_viewport_size({"width": 1440, "height": 900})
    serve_pictures(ui, WORKS)
    on_a_page(ui, HANG, {"works": works})

    # Three to one, where a square was assumed until it loaded.
    ui.page.wait_for_function(
        "() => { const b = document.querySelector('.hang li .picture').getBoundingClientRect();"
        " return Math.abs(b.width / b.height - 3) < 0.1; }"
    )


def test_a_change_of_width_keeps_the_focus_and_the_place(ui):
    """Laid again by moving what is there, so the focused link is the same link, and
    where the reader was looking it still is."""
    ui.page.set_viewport_size({"width": 1440, "height": 700})
    hung(ui)
    link = ui.page.locator(".hang li:nth-child(12) .hang-link")
    link.focus()
    top = "() => document.activeElement.closest('li').getBoundingClientRect().top"
    ui.page.evaluate("() => { document.activeElement.kept = true; document.activeElement.scrollIntoView({ block: 'start' }); }")
    before = ui.page.evaluate(top)
    rows = ui.page.evaluate(ROWS)
    assert ui.page.evaluate("() => window.scrollY") > 0, "the page did not scroll, so its place was never at stake"

    # Wide enough for the same frame about it: a phone's masthead is another height.
    ui.page.set_viewport_size({"width": 900, "height": 700})
    ui.page.wait_for_function(
        "() => document.querySelector('.hang').clientWidth < 900"
        " && parseFloat(document.querySelector('.hang ul').style.width) <= document.querySelector('.hang').clientWidth"
    )

    assert ui.page.evaluate(ROWS) != rows, "the rows were not laid again, so nothing was tried"
    assert ui.page.evaluate("() => document.activeElement.kept === true"), "the focus was lost"
    assert abs(ui.page.evaluate(top) - before) <= 2


def test_the_order_on_the_page_is_the_order_given(ui):
    hung(ui)

    expect(ui.page.locator(".hang .hang-title")).to_have_text([work["title"] for work in WORKS], use_inner_text=True)


def test_more_works_are_hung_after_the_ones_already_there(ui):
    """The rows already up stay up, but for the last, which was waiting for them."""
    ui.page.set_viewport_size({"width": 1440, "height": 900})
    serve_pictures(ui, WORKS)
    on_a_page(
        ui,
        """
        const { hang, hangMore } = await import("/static/core/hang.js");
        const node = hang(given.slice(0, 9));
        window.more = () => hangMore(node, given.slice(9));
        return [node];
        """,
        WORKS,
    )
    ui.page.wait_for_function("() => document.querySelector('.hang li').style.width")
    before = ui.page.evaluate(ROWS)
    ui.page.evaluate("() => window.more()")

    expect(ui.page.locator(".hang li")).to_have_count(len(WORKS))
    after = ui.page.evaluate(ROWS)
    assert after[: len(before) - 1] == before[:-1]
    assert abs(after[len(before) - 1]["right"]) <= 1.5, "the row that was waiting was not filled"


def test_works_taken_down_close_the_rows_up_from_the_first_of_them(ui):
    """The rows before it do not move, every row is full again, and a wall that numbers its works counts on."""
    ui.page.set_viewport_size({"width": 1440, "height": 900})
    serve_pictures(ui, WORKS)
    on_a_page(
        ui,
        """
        const { hang, hangLess } = await import("/static/core/hang.js");
        const node = hang(given, { numbered: true });
        window.less = () => hangLess(node, ["w9", "w12", "w20", "not here"]);
        return [node];
        """,
        WORKS,
    )
    ui.page.wait_for_function("() => document.querySelector('.hang li').style.width")
    before = ui.page.evaluate(ROWS)
    ui.page.evaluate("() => window.less()")

    left = [work["artwork_id"] for work in WORKS if work["artwork_id"] not in ("w9", "w12", "w20")]
    expect(ui.page.locator(".hang li")).to_have_count(len(left))
    assert ui.page.locator(".hang li").evaluate_all("(items) => items.map((item) => item.dataset.artwork)") == left
    expect(ui.page.locator(".hang-place")).to_have_text([str(at + 1) for at in range(len(left))], use_inner_text=True)
    after = ui.page.evaluate(ROWS)
    whole = 0
    while sum(row["many"] for row in before[: whole + 1]) <= 9:
        whole += 1
    assert whole, "the first row lost one, so nothing shows that the rows before it stay"
    assert after[:whole] == before[:whole]
    assert all(abs(row["right"]) <= 1.5 for row in after[:-1]), f"a row was left with a gap: {after}"


def test_a_wall_put_up_can_be_hung_at_once(ui):
    """It has its height before anything is told it is on the page, for a scroll to go back to."""
    serve_pictures(ui, WORKS)
    on_a_page(ui, "return [document.createElement('p')];", WORKS)
    asked, now = ui.page.evaluate(
        """async (given) => {
          const { hang, hangNow } = await import("/static/core/hang.js");
          const node = hang(given);
          document.querySelector("#view").replaceChildren(node);
          const asked = document.querySelectorAll(".hang li[style*='width']").length;
          hangNow(node);
          return [asked, document.querySelectorAll(".hang li[style*='width']").length];
        }""",
        WORKS,
    )
    assert asked == 0, "it was hung already, so nothing is proved"
    assert now == len(WORKS)


def test_a_caption_says_what_it_is_why_it_is_here_and_what_can_be_done(ui):
    """The act is beside the link and not in it: a button inside a link is neither."""
    serve_pictures(ui, WORKS)
    on_a_page(
        ui,
        """
        const { hang } = await import("/static/core/hang.js");
        const { el } = await import("/static/core/render.js");
        const act = () => el("button", { type: "button", text: "Keep" });
        return [hang(given, { name: "Beside it", why: () => "The same winter", act })];
        """,
        WORKS[:2],
    )
    first = ui.page.locator(".hang li").first
    expect(ui.page.get_by_role("list", name="Beside it")).to_have_count(1)
    expect(first.locator(".hang-link")).to_have_attribute("href", "#work/w0?from=settings")
    expect(first.locator(".hang-title")).to_have_css("font-style", "italic")
    expect(first.locator(".hang-why")).to_have_text("The same winter", use_inner_text=True)
    expect(first.locator(".hang-link button")).to_have_count(0)
    expect(first.get_by_role("button", name="Keep")).to_be_visible()


def test_an_order_that_means_something_is_numbered_through_every_page_of_it(ui):
    """Seen and not read out, since an ordered list says each place itself; and no numbers where the order says nothing."""
    serve_pictures(ui, WORKS)
    on_a_page(
        ui,
        """
        const { hang, hangMore } = await import("/static/core/hang.js");
        const wall = hang(given.slice(0, 4), { numbered: true, name: "In order" });
        hangMore(wall, given.slice(4, 7));
        return [wall, hang(given.slice(0, 2), { name: "As it comes" })];
        """,
        WORKS,
    )
    ordered, loose = ui.page.locator("ol[aria-label='In order']"), ui.page.locator("ul[aria-label='As it comes']")
    expect(ordered.locator(".hang-place")).to_have_text(["1", "2", "3", "4", "5", "6", "7"], use_inner_text=True)
    expect(ordered.locator(".hang-link").first).to_have_accessible_name("Study w0 1942")
    expect(loose.locator("li")).to_have_count(2)
    expect(loose.locator(".hang-place")).to_have_count(0)


def test_on_a_line_the_pictures_share_one_middle(ui):
    ui.page.set_viewport_size({"width": 1440, "height": 900})
    hung(ui, WORKS[1:4], line=True)

    middles = ui.page.locator(".hang .picture").evaluate_all(
        "(frames) => frames.map((f) => { const b = f.getBoundingClientRect(); return b.top + b.height / 2; })"
    )
    assert max(middles) - min(middles) <= 1, middles


def test_a_work_with_no_picture_has_its_place_and_says_so(ui):
    works = [WORKS[0], {**WORKS[1], "picture": None, "image": {"available": False, "note": "No master"}}, WORKS[2]]
    hung(ui, works)

    expect(ui.page.locator(".hang li:nth-child(2) .picture-absent")).to_have_text("No picture", use_inner_text=True)
    expect(ui.page.locator(".hang li:nth-child(2) .hang-title")).to_have_text("Study w1", use_inner_text=True)
