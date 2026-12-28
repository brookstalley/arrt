"""True scale: the collection on one wall, every work as big as it is, with somebody in front of it.

Where each work goes is arithmetic (`core/sizes.js`, `tests/unit/test_the_sizes.py`);
this holds that the page is drawn to it, and that a person can get along the wall by
keyboard, by its buttons and by scrolling, however many works are on it.
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from test_the_ways_of_seeing import paged

PHONE = {"width": 390, "height": 844}

#: Every work drawn on the wall: its id, where its picture is and how big, in centimetres of wall.
#: The scale is read from the person, who is 170 cm tall, and heights are from the floor they stand on.
MEASURED = """() => {
  const person = document.querySelector('.scale-visitor').getBoundingClientRect();
  const cm = person.height / 170;
  return Object.fromEntries([...document.querySelectorAll('.scale li')].map((li) => {
    const r = li.querySelector('.scale-work').getBoundingClientRect();
    return [li.dataset.artwork, {
      width: r.width / cm, height: r.height / cm, foot: (person.bottom - r.bottom) / cm,
    }];
  }));
}"""


def a_measured_work(work_id, height, width, **facts):
    """A work whose picture is the shape of its size, in centimetres."""
    return a_pictured_work(work_id, round(width * 10), round(height * 10), height_cm=height, width_cm=width, **facts)


def on_the_wall(ui, works, address="#collection?view=scale"):
    serve_pictures(ui, works)
    paged(ui, works)
    ui.open(address)
    ui.page.wait_for_selector(".scale li .scale-work")


THREE = [
    a_measured_work("stamp", 12, 9, title="A miniature"),
    a_measured_work("easel", 60, 80, title="An easel picture"),
    a_measured_work("vast", 268, 200, title="A vast canvas"),
]


def test_every_work_is_drawn_to_one_scale_with_its_middle_at_the_eye(ui):
    """Against the person, so a wall drawn to no scale at all fails and not only one drawn unevenly."""
    on_the_wall(ui, THREE)

    drawn = ui.page.evaluate(MEASURED)
    for work in THREE:
        there = drawn[work["artwork_id"]]
        assert there["height"] == pytest.approx(work["height_cm"], abs=1)
        assert there["width"] == pytest.approx(work["width_cm"], abs=1)
        assert there["foot"] + there["height"] / 2 == pytest.approx(150, abs=1), f"{work['title']} is not on the line"
    # Small beside vast, and the size said under each.
    expect(ui.page.locator(".scale-title")).to_have_text(
        ["A miniature", "A vast canvas", "An easel picture"], use_inner_text=True
    )
    expect(ui.page.locator(".scale-size").first).to_have_text("4.7 × 3.5 in", use_inner_text=True)


def test_a_sculpture_stands_and_a_painting_on_copper_hangs(ui):
    on_the_wall(
        ui,
        [
            a_measured_work("figure", 180, 60, medium="Bronze"),
            a_measured_work("bowl", 20, 20, medium="Stoneware"),
            a_measured_work("panel", 40, 30, medium="Oil on copper"),
        ],
    )

    drawn = ui.page.evaluate(MEASURED)
    assert drawn["figure"]["foot"] == pytest.approx(0, abs=1)
    assert drawn["bowl"]["foot"] == pytest.approx(140, abs=1)
    assert drawn["panel"]["foot"] == pytest.approx(130, abs=1)
    # The one off the floor stands on something, and nothing else does.
    expect(ui.page.locator(".scale li[data-artwork='bowl'] .scale-plinth")).to_have_count(1)
    expect(ui.page.locator(".scale-plinth")).to_have_count(1)


@pytest.mark.parametrize(
    ("unmeasured", "said"),
    [
        (0, None),
        (1, "1 work is not here, because nobody has recorded how big it is."),
        (4, "4 works are not here, because nobody has recorded how big they are."),
    ],
)
def test_the_works_nobody_has_measured_are_counted_in_one_line(ui, unmeasured, said):
    on_the_wall(ui, THREE + [a_pictured_work(f"x{at}") for at in range(unmeasured)])

    note = ui.page.locator(".scale-unmeasured")
    expect(ui.page.locator(".scale li")).to_have_count(3)
    if said is None:
        expect(note).to_have_count(0)
    else:
        expect(note).to_have_text(said, use_inner_text=True)


def test_with_none_measured_it_says_so_and_the_other_ways_are_still_offered(ui):
    works = [a_pictured_work("one"), a_pictured_work("two")]
    serve_pictures(ui, works)
    paged(ui, works)
    ui.open("#collection?view=scale")

    expect(ui.page.locator(".scale-unmeasured")).to_have_text(
        "Nobody has recorded how big any of these are, so none can be shown at its real size.", use_inner_text=True
    )
    expect(ui.page.locator(".scale-visitor")).to_have_count(0)
    expect(ui.page.locator("#view nav.views a")).to_have_count(5)


def a_long_wall(count):
    """Works from a stamp to a wall's height, in no order."""
    return [a_measured_work(f"w{at:04d}", 6 + (at * 53) % 240, 8 + (at * 37) % 200, title=f"Study {at}") for at in range(count)]


#: True when the work the keyboard is on is on the screen, clear of the person standing in front.
IN_SIGHT = """(id) => {
  const on = document.activeElement.closest('.scale li');
  if (!on || (id && on.dataset.artwork !== id)) return false;
  const work = on.querySelector('.scale-work').getBoundingClientRect();
  const person = document.querySelector('.scale-visitor').getBoundingClientRect();
  const wall = document.querySelector('.scale-wall').getBoundingClientRect();
  return work.left >= person.right - 1 && work.left < wall.right - 1
    && (work.right <= wall.right + 1 || work.width > wall.right - person.right - 200);
}"""


def test_the_keyboard_walks_the_wall_and_every_work_it_reaches_is_in_sight(ui):
    """Tab and the arrows both, Home and End, and Enter opens the one it is on."""
    on_the_wall(ui, a_long_wall(40))
    places = "() => Number(document.activeElement.closest('.scale li').getAttribute('aria-posinset'))"
    ui.page.locator(".scale li a").first.focus()

    # Each on its own for a stretch longer than the window: a browser brings what Tab reaches
    # into view by itself, and would cover for arrows that do not.
    for key, reached in [("ArrowRight", range(2, 12)), ("Tab", range(12, 20)), ("ArrowLeft", range(18, 8, -1))]:
        for expected in reached:
            ui.page.keyboard.press(key)
            assert ui.page.evaluate(places) == expected
            ui.page.wait_for_function(IN_SIGHT)
    ui.page.keyboard.press("End")
    assert ui.page.evaluate(places) == 40
    ui.page.wait_for_function(IN_SIGHT)
    ui.page.keyboard.press("Home")
    assert ui.page.evaluate(places) == 1
    ui.page.wait_for_function(IN_SIGHT)

    work_id = ui.page.evaluate("() => document.activeElement.closest('li').dataset.artwork")
    ui.page.keyboard.press("Enter")
    ui.page.wait_for_function("(id) => location.hash.startsWith(`#work/${id}`)", arg=work_id)


def test_its_buttons_go_along_it_and_say_when_there_is_no_further(ui):
    on_the_wall(ui, a_long_wall(40))
    back = ui.page.get_by_role("button", name="Back along the wall")
    on = ui.page.get_by_role("button", name="Further along the wall")
    along = "() => document.querySelector('.scale-wall').scrollLeft"
    expect(back).to_have_attribute("aria-disabled", "true")
    expect(on).to_have_attribute("aria-disabled", "false")

    on.click()
    ui.page.wait_for_function("() => document.querySelector('.scale-wall').scrollLeft > 400")
    expect(back).to_have_attribute("aria-disabled", "false")
    ui.page.evaluate("() => { const wall = document.querySelector('.scale-wall'); wall.scrollLeft = wall.scrollWidth; }")
    expect(on).to_have_attribute("aria-disabled", "true")

    assert ui.page.evaluate(along) > 400


def test_two_thousand_works_are_one_wall_with_only_what_is_near_drawn(ui):
    """And the last of them is as easy to reach as the first."""
    works = a_long_wall(2000)
    on_the_wall(ui, works)

    first = ui.page.locator(".scale li").first
    expect(first).to_have_attribute("aria-setsize", "2000")
    near = ui.page.locator(".scale li").count()  # one-shot: how many are drawn on arrival
    assert near < 80, f"{near} works are drawn for a window that shows about ten"
    assert ui.page.evaluate(
        "() => { const w = document.querySelector('.scale-wall'); return w.scrollWidth > 100 * w.clientWidth; }"
    )

    first.locator("a").focus()
    ui.page.keyboard.press("End")
    expect(ui.page.locator(".scale li[aria-posinset='2000'] a")).to_be_focused()
    ui.page.wait_for_function(IN_SIGHT)
    # The end's neighbours are up and the start's are down, but for none that has the keyboard.
    expect(ui.page.locator(".scale li[aria-posinset='1999']")).to_have_count(1)
    expect(ui.page.locator(".scale li[aria-posinset='1']")).to_have_count(0)
    assert ui.page.locator(".scale li").count() < 80  # one-shot: how many are drawn once the wall has moved


def test_a_work_the_size_of_a_stamp_is_found_by_its_name_and_pressed_anywhere_near_it(ui):
    on_the_wall(ui, [a_measured_work("stamp", 5, 4, title="A stamp"), *THREE[1:]])
    stamp = ui.page.locator(".scale li[data-artwork='stamp']")
    picture = stamp.locator(".scale-work").bounding_box()  # one-shot: geometry, read once the wall is hung
    target = stamp.locator("a").bounding_box()  # one-shot: geometry, read once the wall is hung
    assert picture["width"] < 20, "the picture is no stamp, so this proves nothing"
    assert target["width"] >= 100
    assert target["height"] >= 100
    expect(stamp.locator(".scale-title")).to_be_visible()

    # Well off the picture, between it and its name.
    ui.page.mouse.click(target["x"] + 30, picture["y"] + picture["height"] + 40)

    ui.page.wait_for_function("() => location.hash.startsWith('#work/stamp')")


def test_on_a_phone_the_wall_moves_and_the_page_does_not(ui):
    ui.page.set_viewport_size(PHONE)
    on_the_wall(ui, a_long_wall(40))

    assert ui.page.evaluate("() => document.documentElement.scrollWidth") <= PHONE["width"]
    wall = ui.page.locator(".scale-wall").bounding_box()  # one-shot: geometry, read once the wall is hung
    assert wall["y"] + wall["height"] <= PHONE["height"], "the floor and the sizes on it are below the screen"
    ui.page.locator(".scale li a").first.focus()
    for _ in range(6):
        ui.page.keyboard.press("ArrowRight")
        ui.page.wait_for_function(IN_SIGHT)
    assert ui.page.evaluate("() => window.scrollX") == 0


def test_back_returns_to_the_same_stretch_of_wall(ui):
    works = a_long_wall(200)
    on_the_wall(ui, works)
    ui.page.route("**/api/works/w0*", lambda route: route.fulfill(status=404, json={"error": "Not here."}))
    ui.page.evaluate("() => { document.querySelector('.scale-wall').scrollLeft = 9000; }")
    ui.page.wait_for_function(
        "() => [...document.querySelectorAll('.scale li a')].some((a) => {"
        " const r = a.getBoundingClientRect(); return r.left > 500 && r.right < innerWidth; })"
    )
    left = ui.page.evaluate(
        "() => { const a = [...document.querySelectorAll('.scale li a')].find((one) => {"
        " const r = one.getBoundingClientRect(); return r.left > 500 && r.right < innerWidth; });"
        " const { left } = a.getBoundingClientRect(); a.click(); return [a.closest('li').dataset.artwork, left]; }"
    )
    ui.page.wait_for_function("() => location.hash.startsWith('#work/')")

    ui.page.go_back()

    ui.page.wait_for_function(
        "([id, left]) => { const li = document.querySelector(`.scale li[data-artwork='${id}']`);"
        " return li && Math.abs(li.querySelector('a').getBoundingClientRect().left - left) < 3; }",
        arg=left,
    )


def test_a_server_that_gives_fewer_at_a_time_still_gives_them_all(ui):
    """The wall asks for a hundred at a time. The cap is the server's to lower, and one that
    refuses is asked again at its own pace, not reported as a page that failed."""
    works = a_long_wall(60)
    serve_pictures(ui, works)
    paged(ui, works)
    refused = []

    def refuse(route):
        refused.append(route.request.url)
        route.fulfill(status=400, json={"error": "limit must be at most 50."})

    ui.page.route("**/api/works?*limit=*", refuse)
    ui.open("#collection?view=scale")

    expect(ui.page.locator(".scale li").first).to_have_attribute("aria-setsize", "60")
    assert refused, "no limit was asked for, so nothing was refused"
    expect(ui.page.locator("#error")).to_be_hidden()
