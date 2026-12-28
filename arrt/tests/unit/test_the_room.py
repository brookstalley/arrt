"""The room's colours can be read on, whatever colour the picture asks for.

`static/core/room.js` sets a full-width area on a work's own mat, which is any colour
at all, so no palette was ever checked for it. What is checked is the rule, over the
whole colour cube: text and muted text both reach 4.5:1 (WCAG 2.1 AA), and the ground
moves no further than that asks. The contrast is worked out here, apart from the
module's own arithmetic, from the hex it answers with.
"""

import pytest
from client_modules import NEEDS_NODE, answer

pytestmark = NEEDS_NODE

READABLE = 4.5

#: The cube, corners and faces among it, and every grey: the inks are near enough to
#: grey that the hard band, where neither can be read, runs along that line.
CUBE = [f"#{r:02x}{g:02x}{b:02x}" for r in range(0, 256, 15) for g in range(0, 256, 15) for b in range(0, 256, 15)]
GREYS = [f"#{value:02x}{value:02x}{value:02x}" for value in range(256)]


def luminance(colour: str) -> float:
    def linear(channel: int) -> float:
        share = channel / 255
        return share / 12.92 if share <= 0.04045 else ((share + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(int(colour[at : at + 2], 16)) for at in (1, 3, 5))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    light, dark = sorted((luminance(one), luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def rooms(mats: list) -> list[tuple[str | None, dict]]:
    return list(zip(mats, answer("core/room.js", "given.map((mat) => m.roomFor(mat))", mats), strict=True))


def test_text_and_muted_text_are_readable_on_any_colour_there_is():
    unreadable = [
        (mat, name, round(contrast(room[name], room["ground"]), 3))
        for mat, room in rooms(CUBE + GREYS)
        for name in ("ink", "muted")
        if contrast(room[name], room["ground"]) < READABLE
    ]

    assert not unreadable, f"{len(unreadable)} of them, the first {unreadable[:5]}"


def test_the_ground_is_the_picture_s_own_colour_unless_reading_needs_it_moved():
    """Moved only where neither ink could be read on it, and then only just far enough."""
    moved = []
    for mat, room in rooms(CUBE + GREYS):
        if room["ground"] == mat:
            continue
        moved.append(mat)
        assert contrast(room["ink"], mat) < READABLE, f"{mat} was readable and became {room['ground']}"
        reached = contrast(room["ink"], room["ground"])
        assert reached < READABLE + 0.12, f"{mat} was moved to {room['ground']}, {reached:.2f}:1, past what reading needs"

    assert moved, "no colour needed moving, so nothing above was tried"
    assert len(moved) < len(CUBE + GREYS) / 4, "the ground is hardly ever the picture's own colour"


def test_the_ink_is_whichever_of_the_two_stands_out_more():
    light, dark = (room for _mat, room in rooms(["#ffffff", "#000000"]))

    assert luminance(light["ink"]) < 0.05
    assert luminance(dark["ink"]) > 0.8
    assert light["ground"] == "#ffffff"
    assert dark["ground"] == "#000000"


def test_muted_text_is_quieter_than_the_ink_wherever_there_is_room_for_it():
    for mat, room in rooms(["#ffffff", "#000000", "#3a332b", "#d9cfb8"]):
        assert contrast(room["muted"], room["ground"]) < contrast(room["ink"], room["ground"]), mat


@pytest.mark.parametrize("mat", [None, "", "red", "#fff", "#12345g", "#1234567", 7], ids=repr)
def test_a_work_with_no_usable_mat_gets_a_room_all_the_same(mat):
    [(_mat, room)] = rooms([mat])

    assert contrast(room["ink"], room["ground"]) >= READABLE
    assert contrast(room["muted"], room["ground"]) >= READABLE
