"""How big a work is and where that puts it on the wall (`core/sizes.js`), the arithmetic of True scale.

Pure functions over plain works, so they run under node (`client_modules.py`), over sizes and
shapes nobody would think to put on a test's page.
"""

import itertools
import random

import pytest
from client_modules import NEEDS_NODE, answer

pytestmark = NEEDS_NODE

MODULE = "core/sizes.js"


def real(height=None, width=None, medium=None, shape=None):
    return answer(
        MODULE,
        "m.realSize(given.work, given.shape)",
        {"work": {"height_cm": height, "width_cm": width, "medium": medium}, "shape": shape},
    )


def test_a_work_is_hung_with_its_middle_on_the_line():
    for height in (20, 60, 180, 268):
        size = real(height=height, width=100)
        assert size["foot"] + height / 2 == pytest.approx(150)
        assert size["plinth"] == 0


def test_a_work_too_tall_for_the_line_is_raised_off_the_floor():
    """A canvas four metres high hung on the line would have its foot half a metre under the floor."""
    size = real(height=400, width=300)
    assert size["foot"] == 15


def test_a_picture_the_shape_of_the_size_recorded_is_drawn_at_that_size():
    assert real(height=60, width=90, shape=1.5) == pytest.approx({"height": 60, "width": 90, "foot": 120, "plinth": 0})


@pytest.mark.parametrize(
    ("height", "width", "shape", "drawn"),
    [
        # Recorded the other way round, as a third of museums' feeds have it: the picture settles it.
        (90, 60, 1.5, (60, 90)),
        # A frame or a mount in the picture: fitted inside the size, never drawn larger than the work.
        (60, 60, 2.0, (30, 60)),
        (60, 60, 0.5, (60, 30)),
        # One side known, and the picture says the other.
        (60, None, 1.5, (60, 90)),
        (None, 90, 1.5, (60, 90)),
    ],
    ids=["swapped", "a wider picture", "a taller picture", "height alone", "width alone"],
)
def test_a_picture_that_disagrees_with_the_size_is_never_drawn_larger_than_the_work(height, width, shape, drawn):
    size = real(height=height, width=width, shape=shape)
    assert (size["height"], size["width"]) == pytest.approx(drawn)


@pytest.mark.parametrize(
    ("height", "width", "shape"),
    [(None, None, 1.5), (60, None, None), (None, 60, None), (0, 0, 1.5), (-5, None, 1.5)],
)
def test_a_work_nobody_has_measured_has_no_size_and_none_is_guessed(height, width, shape):
    assert real(height=height, width=width, shape=shape) is None


@pytest.mark.parametrize("medium", ["Bronze", "Marble", "Carved limestone", "Glazed stoneware", "Porcelain", "Terracotta"])
def test_what_is_made_of_something_solid_stands(medium):
    assert answer(MODULE, "m.stands(given)", medium) is True


@pytest.mark.parametrize(
    "medium",
    [
        "Oil on copper",
        "Oil on wood panel",
        "Woodblock print; ink and color on paper",
        "Steel engraving",
        "Bronze relief",
        "Limestone relief with paint",
        "Marble mosaic",
        "Etching on ivory paper",
        "Tempera and gold on wood",
        "Porcelain enamel on steel",
        # Nothing said, and nothing that says so.
        None,
        "",
        "Mixed media",
    ],
)
def test_anything_in_doubt_stays_on_the_wall(medium):
    """A painting stood on the floor is absurd; a bronze hung on the wall is only odd."""
    assert answer(MODULE, "m.stands(given)", medium) is False


def test_a_tall_sculpture_is_on_the_floor_and_a_small_one_on_a_plinth_with_its_middle_on_the_line():
    assert real(height=190, width=60, medium="Marble") == {"height": 190, "width": 60, "foot": 0, "plinth": 0}
    small = real(height=30, width=20, medium="Bronze")
    assert small["plinth"] == small["foot"] == 135


def test_a_sculpture_keeps_its_height_in_a_picture_with_room_on_either_side():
    """The photograph of a figure 160 tall and 50 wide is as wide as the studio behind it."""
    size = real(height=160, width=50, medium="Bronze", shape=1.0)
    assert (size["height"], size["width"]) == (160, 160)


def test_the_wall_is_one_a_person_could_stand_at_whatever_hangs_on_it():
    def wall(*heights):
        return answer(MODULE, "m.wallFor(given.map((height) => m.realSize({ height_cm: height, width_cm: 100 })))", heights)

    # Small pictures do not draw the ceiling down to them, and a giant does not shrink the rest to stamps.
    assert wall(20, 30) == 320
    assert wall(20, 400) == 440
    assert wall(20, 900) == 480


@pytest.mark.parametrize("count", [1, 2, 3, 7, 40, 2000])
def test_big_and_small_stand_beside_each_other_all_along_the_wall(count):
    pick = random.Random(count)
    sizes = [{"width": pick.uniform(5, 300), "height": pick.uniform(5, 300)} for _ in range(count)]
    order = answer(MODULE, "m.mixed(given)", sizes)

    assert sorted(order) == list(range(count)), "a work was dropped or hung twice"
    areas = [sizes[at]["width"] * sizes[at]["height"] for at in order]
    assert areas[0] == min(areas)
    if count > 1:
        assert areas[1] == max(areas), "the biggest is not beside the smallest"
    middle = sorted(areas)[(count + 1) // 2 - 1]
    # Of any two neighbours one is of the smaller half and one of the larger, so no stretch is all giants.
    pairs = list(itertools.pairwise(areas))
    assert all(min(pair) <= middle < max(pair) for pair in pairs)
    # And the giants are spread: the first ten pairs hold some of the biggest quarter and some that are not.
    if count == 2000:
        large = sorted(areas)[-500]
        assert 2 <= sum(area >= large for area in areas[1:21:2]) <= 8


def test_the_same_works_always_hang_the_same_way():
    sizes = [{"width": 50, "height": 50}] * 9
    assert answer(MODULE, "m.mixed(given)", sizes) == answer(MODULE, "m.mixed(given)", sizes)


def test_the_works_near_a_stretch_of_wall_are_found_and_no_others():
    found = answer(
        MODULE,
        """(() => {
          const widths = Array.from({ length: 500 }, (_, at) => 10 + (at * 37) % 200);
          const places = m.alongTheWall(widths, { from: 100, least: 60, gap: 20 });
          const wrong = [];
          for (let left = -500; left < places.end + 500; left += 333) {
            const [from, to] = m.between(places, left, left + 700);
            widths.forEach((_, at) => {
              const seen = places.starts[at] + places.slots[at] >= left && places.starts[at] <= left + 700;
              if (seen !== (at >= from && at < to)) wrong.push([left, at]);
            });
          }
          const overlaps = places.starts.filter((start, at) => at && start < places.starts[at - 1] + places.slots[at - 1] + 20);
          return { wrong, overlaps, least: Math.min(...places.slots) };
        })()""",
    )
    assert found == {"wrong": [], "overlaps": [], "least": 60}
