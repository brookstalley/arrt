"""Reading a holder's label lines for facts: what is read, and what is left alone because it is not certain."""

import pytest

from arrt.library.sources import MakerLife, height_by_width, maker_life, one_line, own_size


@pytest.mark.parametrize(
    ("line", "life"),
    [
        ("French, 1859–1891", MakerLife("French", 1859, 1891)),
        ("Dutch, 1853 - 1890", MakerLife("Dutch", 1853, 1890)),
        ("Georges Seurat (French, 1859–1891)", MakerLife("French", 1859, 1891)),
        ("Agnolo Bronzino\nItalian, 1503-1572", MakerLife("Italian", 1503, 1572)),
        ("Vincent van Gogh (Dutch, active France, 1853–1890)", MakerLife("Dutch", 1853, 1890)),
        ("Mark Rothko (American, born Russia, 1903–1970)", MakerLife("American", 1903, 1970)),
        ("Bridget Riley (British, born 1931)", MakerLife("British", 1931, None)),
        ("South African, 1953–", MakerLife("South African", 1953, None)),
    ],
)
def test_a_makers_line_gives_the_nationality_and_the_years(line, life):
    assert maker_life(line) == life


@pytest.mark.parametrize(
    "line",
    [
        "Follower of Rembrandt (Dutch, 1606–1669)",
        "Workshop of Rubens (Flemish, 1577–1640)",
        "Attributed to Rembrandt (Dutch, 1606–1669)",
        "Marcel Duchamp (French, 1887–1968); Man Ray (American, 1890–1976)",
        "Netherlandish, Breda (?) ca. 1525–1569 Brussels",
        "Italian, c. 1488–1576",
        "Italian, active 1530–1560",
        "Dutch, 17th century",
        "Japan",
        "",
        None,
        1859,
    ],
)
def test_a_line_of_any_other_shape_says_nothing(line):
    """A year the label doubts, or the years of someone who did not make it, would be written as facts and stay."""
    assert maker_life(line) == MakerLife()


@pytest.mark.parametrize(
    ("measurements", "size"),
    [
        ("36 3/4 x 29 1/8 in. (93.4 x 74 cm)", "36 3/4 x 29 1/8 in. (93.4 x 74 cm)"),
        ("Framed: 110 x 140.5 x 8.5 cm (43 5/16 in.); Unframed: 92 x 122.6 cm (36 1/4 in.)", "92 x 122.6 cm (36 1/4 in.)"),
        ("overall: 125.1 x 104.5 cm (49 1/4 in.)\nframed: 182.3 x 160.3 cm (71 3/4 in.)", "125.1 x 104.5 cm (49 1/4 in.)"),
        ("without mounting: 24 × 27 cm; with mounting: 110 × 45 cm", "24 × 27 cm"),
        ("Image: 20 x 15 cm; Sheet: 25 x 20 cm", "Image: 20 x 15 cm; Sheet: 25 x 20 cm"),
        ("Framed: 110 x 140.5 cm", None),
        ("", None),
        (None, None),
    ],
)
def test_the_works_own_size_is_not_its_frames(measurements, size):
    assert own_size(measurements) == size


def test_a_size_needs_one_height_and_one_width():
    assert height_by_width(["45.5"], ["68.5"]) == "45.5 × 68.5 cm"
    assert height_by_width([420, "420"], [590], unit="mm") == "420 × 590 mm"
    assert height_by_width(["45.5", "46"], ["68.5"]) is None
    assert height_by_width(["45.5"], []) is None
    assert height_by_width(["about 45"], ["68.5"]) is None
    assert height_by_width(["0"], ["68.5"]) is None


def test_text_that_says_nothing_is_nothing():
    assert one_line(" Oil on\ncanvas ") == "Oil on canvas"
    assert one_line("  ") is None
    assert one_line(["Oil"]) is None
