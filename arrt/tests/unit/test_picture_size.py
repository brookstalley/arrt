"""The height and width of the work itself, out of the words a museum measured it in.

A page draws pictures beside each other at one scale from these, so a frame's
size or a depth taken for the picture's would draw it wrong with nothing on the
screen to say so. Every string is one a museum really sends, or that string with
its parts put another way round.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from arrt.library.dimensions import PictureSize, picture_size

property_test = pytest.mark.uncacheable(
    "hypothesis reads the clock and random numbers itself, and its search is what the test is for"
)

SIZES = [
    ("74.8 × 59.7 cm (29 1/2 × 23 1/2 in.)", 74.8, 59.7),
    ("73.7 × 92.1 cm", 73.7, 92.1),
    ("44.5 × 39 cm", 44.5, 39.0),
    ("40 x 30,2 cm", 40.0, 30.2),
    # Inches first: the centimetres are what was measured.
    ("28 7/8 x 36 1/4 in. (73.3 x 92.1 cm)", 73.3, 92.1),
    # Rounded inches are not turned into centimetres when the centimetres are there.
    ("16 x 20 in. (41 x 51 cm)", 41.0, 51.0),
    ("22 x 28 in.", 55.9, 71.1),
    ("30 cm × 40 cm", 30.0, 40.0),
    ("2.5 × 3 m", 250.0, 300.0),
    # The third figure is the depth.
    ("217.8 × 29.9 × 29.9 cm (86 × 11 3/4 × 11 3/4 in.)", 217.8, 29.9),
    ("70 in. × 8 ft. 11 1/2 in. × 1 3/4 in. (177.8 × 273.1 × 4.4 cm)", 177.8, 273.1),
    ("70 in. × 8 ft. 11 1/2 in. × 1 3/4 in.", 177.8, 273.1),
    # Sides named by their source, in whatever order it names them.
    ("w203 x h432 x d127 mm", 43.2, 20.3),
    ("h53 x w44.5 in", 134.6, 113.0),
    ("height 437 cm × width 363 cm", 437.0, 363.0),
    ("hoogte 45,5 cm × breedte 41 cm", 45.5, 41.0),
    ("Height: 30.5cm, Width: 45cm, Depth: 3cm", 30.5, 45.0),
    ("Height: 30 cm\nWidth: 40 cm", 30.0, 40.0),
    ("Diam. 30 cm", 30.0, 30.0),
    ("H.: 21 cm (8 1/4 in.)", 21.0, None),
    # The frame, the mount and the repeat are measured too, and are not the picture.
    ("33.4 × 56.3 cm (13 1/8 × 22 1/8 in.); Framed: 62.3 × 84.2 cm (24 1/2 × 33 1/8 in.)", 33.4, 56.3),
    ("Framed: 90.2 x 110.2 x 8.3 cm (35 1/2 x 43 3/8 x 3 1/4 in.); Unframed: 73.6 x 92.7 cm (29 x 36 1/2 in.)", 73.6, 92.7),
    ("overall: 45.7 x 38.1 cm (18 x 15 in.)\r\nframed: 60 x 50 cm (24 x 20 in.)", 45.7, 38.1),
    ("Unframed: 265.1 × 298.1 cm (104 3/8 × 117 3/8 in.); 265.2 × 298.2 cm (104 3/8 × 117 3/8 in.)", 265.1, 298.1),
    ("Image/paper: 19.2 × 24.2 cm (7 9/16 × 9 9/16 in.); Mount: 20.2 × 25.3 cm (8 × 10 in.)", 19.2, 24.2),
    ("132.8 × 120 cm (52 1/4 × 47 1/4 in.); Repeat: 84.2 × 39.6 cm (33 1/8 × 15 3/8 in.)", 132.8, 120.0),
    # The image is the picture, and the sheet round it is not, whichever comes first.
    ("Sheet: 30 x 40 cm; Image: 20 x 25 cm", 20.0, 25.0),
]


@pytest.mark.parametrize(("text", "height", "width"), SIZES, ids=[row[0][:50] for row in SIZES])
def test_the_pictures_own_size_is_read(text, height, width):
    assert picture_size(text) == PictureSize(height_cm=height, width_cm=width)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "dimensions variable",
        # Only the framed size is given, twice; the second says so by following the first.
        "Including frame: 146.4 × 191.1 cm (57 11/16 × 75 1/4 in.); 146.4 × 191.2 cm (57 5/8 × 75 1/4 in.)",
        "73 x 92 cm (framed)",
        "73 x 92 cm with frame",
        "Measurements:\t61 x 71.1 Size of frame: 81 x 94 cms.",
        # One panel of a triptych is not the triptych.
        "Center panel: 35 1/4 × 43 in. (89.5 × 109.2 cm)\nTwo side panels: 36 × 7 3/4 in. (91.4 × 19.7 cm) (each)",
        "each: 30 x 40 cm",
        # A length with no name, and a depth alone, say neither height nor width.
        "21 cm",
        "Depth: 4 cm",
        # Pixels, or a unit nobody stated.
        "2517x4000",
        # A thousands separator or a decimal comma: the source's to say.
        "1,200 x 40 cm",
        "1/0 x 2 in",
        "0 x 40 cm",
    ],
)
def test_a_size_that_is_not_surely_the_pictures_is_none(text):
    assert picture_size(text) is None


def test_a_width_written_first_is_turned_by_the_pictures_own_shape():
    upright = (730, 920)
    assert picture_size("73 x 92 cm", pixels=upright) == PictureSize(height_cm=92.0, width_cm=73.0)


@pytest.mark.parametrize(
    ("text", "pixels"),
    [
        # The picture is the shape the source says, height first.
        ("92 x 73 cm", (730, 920)),
        # A photograph of a tall object on a wide ground has neither shape, so the convention stands.
        ("217.8 × 29.9 cm", (3000, 2400)),
        # The source names its sides, and is believed over the picture.
        ("h73 x w92 cm", (730, 920)),
    ],
)
def test_sides_are_left_as_written_unless_only_the_other_way_fits(text, pixels):
    assert picture_size(text, pixels=pixels) == picture_size(text)


lengths = st.decimals(min_value="0.5", max_value="900", places=1)


@property_test
@given(height=lengths, width=lengths, depth=st.none() | lengths, by=st.sampled_from([" × ", " x ", "x", "×"]))
def test_any_height_and_width_come_back_and_a_depth_never_does(height, width, depth, by):
    sides = by.join(str(side) for side in (height, width, depth) if side is not None)
    assert picture_size(f"{sides} cm") == PictureSize(height_cm=float(height), width_cm=float(width))


@property_test
@given(
    height=lengths,
    width=lengths,
    other=st.sampled_from(["Framed", "Frame", "Including frame", "Mount", "Repeat", "Left panel", "Each", "Base", "Zarge"]),
    first=st.booleans(),
)
def test_a_labelled_part_that_is_not_the_picture_never_becomes_its_size(height, width, other, first):
    picture, rest = f"Image: {height} × {width} cm", f"{other}: 901 × 902 cm"
    text = f"{rest}; {picture}" if first else f"{picture}; {rest}"
    assert picture_size(text) == PictureSize(height_cm=float(height), width_cm=float(width))
    assert picture_size(rest) is None


@property_test
@given(st.text(alphabet="0123456789 ×x.,/()hwd'\"cmintf;:\n", max_size=60))
def test_no_text_is_refused_and_no_side_is_nothing(text):
    size = picture_size(text)
    assert size is None or all(side is None or side > 0 for side in (size.height_cm, size.width_cm))


@pytest.mark.parametrize("text", ["1" * 20_000, "1 x " * 5_000, "1 " * 5_000, "h" * 20_000, "1/" * 5_000])
def test_a_source_that_sends_figures_without_end_is_answered(text):
    """A regular expression that tried every way of splitting these would never come back."""
    assert picture_size(text) is None
