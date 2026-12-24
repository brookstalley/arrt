"""Where the hang breaks its rows, over shapes nobody would think to put on a page.

`static/core/rows.js` is the arithmetic of the salon hang and of works on one line, over
plain numbers. What a wall must not have is a hole in it: every row but the last fills
the width, whatever the shapes. `tests/browser/test_pictures_hung_in_rows.py` holds that
the page does as this says.
"""

import random

import pytest
from client_modules import NEEDS_NODE, answer

pytestmark = NEEDS_NODE

#: A desk, a laptop and a phone: the wall's width, the gap and the height asked for, in px.
WALLS = [(1312, 28, 272), (960, 24, 272), (358, 16, 150)]

#: Three to one and one to two and a fifth, the shapes a household does hold, and the
#: outliers a museum's catalogue has: a hand scroll and a hanging one.
WIDE, TALL, SCROLL, HANGING = 3.0, 1 / 2.2, 18.0, 0.12


def _walls_of_pictures() -> list[list[float]]:
    """Counted out from a fixed seed: a few hundred walls, from nothing to a full page."""
    chance = random.Random(20261223)
    walls = [[], [1.0], [WIDE], [TALL], [SCROLL], [HANGING], [WIDE] * 7, [TALL] * 7, [WIDE, TALL] * 6, [HANGING] * 3 + [SCROLL]]
    anything = [WIDE, TALL, SCROLL, HANGING, 0.8, 1.33]
    walls.extend([chance.choice([chance.uniform(0.5, 2), *anything]) for _ in range(chance.randrange(1, 60))] for _ in range(200))
    return walls


def rows_of(walls: list[list[float]], width: float, gap: float, height: float) -> list[list[dict]]:
    return answer(
        "core/rows.js",
        "given.walls.map((shapes) => m.rowsOf(shapes, given.width, { gap: given.gap, height: given.height }))",
        {"walls": walls, "width": width, "gap": gap, "height": height},
    )


@pytest.mark.parametrize(("width", "gap", "height"), WALLS)
def test_every_row_but_the_last_fills_the_wall(width, gap, height):
    walls = _walls_of_pictures()
    for shapes, rows in zip(walls, rows_of(walls, width, gap, height), strict=True):
        for row in rows[:-1]:
            across = sum(shapes[row["from"] : row["to"]]) * row["height"] + gap * (row["to"] - row["from"] - 1)
            assert across == pytest.approx(width), f"a row of {shapes[row['from'] : row['to']]} is {across:.0f} of {width}"


@pytest.mark.parametrize(("width", "gap", "height"), WALLS)
def test_no_row_stands_much_taller_than_it_was_asked_to(width, gap, height):
    """The last row among them: it is left short of the wall rather than blown up to fill it."""
    walls = _walls_of_pictures()
    for shapes, rows in zip(walls, rows_of(walls, width, gap, height), strict=True):
        for row in rows:
            assert row["height"] <= height * 1.35 + 1e-6, f"{shapes[row['from'] : row['to']]} stands {row['height']:.0f}"
            across = sum(shapes[row["from"] : row["to"]]) * row["height"] + gap * (row["to"] - row["from"] - 1)
            assert across <= width + 1e-6


@pytest.mark.parametrize(("width", "gap", "height"), WALLS)
def test_every_picture_is_hung_once_and_in_the_order_given(width, gap, height):
    """The order on the wall is the order a keyboard and a screen reader take it in."""
    walls = _walls_of_pictures()
    for shapes, rows in zip(walls, rows_of(walls, width, gap, height), strict=True):
        hung = [at for row in rows for at in range(row["from"], row["to"])]
        assert hung == list(range(len(shapes)))


def test_a_last_picture_is_not_left_alone_under_a_full_wall():
    """Breaking at the first row that fits hangs five of these and then one."""
    [rows] = rows_of([[1.0] * 6], 1312, 28, 240)

    assert [row["to"] - row["from"] for row in rows] != [5, 1]


def test_a_wall_too_narrow_for_its_own_gaps_still_hangs_everything():
    [rows] = rows_of([[1.0, 2.0, 0.5]], 10, 28, 272)

    assert [(row["from"], row["to"]) for row in rows] == [(0, 1), (1, 2), (2, 3)]


def line_of(shapes: list[float], width: float) -> list[dict]:
    return answer(
        "core/rows.js",
        "m.lineOf(given.shapes, given.width, { gap: 28, each: 240, tallest: 384 })",
        {"shapes": shapes, "width": width},
    )


@pytest.mark.parametrize("width", [1312, 960, 358])
def test_on_one_line_every_work_has_the_same_area_and_the_same_middle(width):
    """So none is made more important than another by its shape."""
    shapes = [WIDE, TALL, 1.0, 1.4]
    places = line_of(shapes, width)
    abreast = max(1, int((width + 28) // (240 + 28)))
    for place, shape in zip(places, shapes, strict=True):
        assert place["width"] / place["height"] == pytest.approx(shape)
        assert place["height"] <= 384 + 1e-6
        assert place["width"] <= width + 1e-6
    if abreast >= len(shapes):
        assert [place["width"] * place["height"] for place in places] == pytest.approx(
            [places[0]["width"] * places[0]["height"]] * 4
        )
        assert [place["drop"] + place["height"] / 2 for place in places] == pytest.approx(
            [places[0]["drop"] + places[0]["height"] / 2] * 4
        )


def test_five_that_need_two_lines_hang_as_three_and_two():
    """Never as four and one. Three to a line are drawn smaller than two, so the widths tell."""
    widths = [round(place["width"]) for place in line_of([1.0] * 5, 1072)]

    assert widths[0] == widths[1] == widths[2] < widths[3] == widths[4]
