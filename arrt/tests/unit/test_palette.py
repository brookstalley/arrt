"""The palette rule: a work's colours and character, named in a closed vocabulary from its pixels.

The pictures here are constructed, so what each must be called is known; the
thresholds themselves were judged against the owner's catalogue copy
(`palette.py`'s module docstring). Each case below is one a threshold exists for.
"""

import itertools
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from arrt.library.acquisition.color import rgb_to_lab
from arrt.library.acquisition.palette import COLOUR_NAMES, PALETTE_VOCABULARY, colours_of, name_of, palette_of
from arrt.services.errors import ServiceError

type RGB = tuple[int, int, int]


def _bands(path: Path, *colours: tuple[RGB, float], size: tuple[int, int] = (400, 300)) -> Path:
    """A picture of vertical bands, each colour taking its share of the width."""
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    x = 0.0
    for colour, share in colours:
        width = share * size[0]
        draw.rectangle((round(x), 0, round(x + width), size[1]), fill=colour)
        x += width
    image.save(path, format="JPEG", quality=95)
    return path


def _name(rgb: RGB) -> str:
    lab = rgb_to_lab(rgb)
    return name_of(lab.l, lab.a, lab.b)


class TestColourNames:
    @pytest.mark.parametrize(
        ("rgb", "name"),
        [
            ((200, 30, 30), "Red"),
            ((240, 130, 20), "Orange"),
            ((240, 210, 40), "Yellow"),
            ((40, 160, 70), "Green"),
            ((30, 60, 200), "Blue"),
            ((120, 40, 160), "Purple"),
            ((240, 150, 190), "Pink"),
            ((110, 70, 35), "Brown"),
            ((10, 10, 12), "Black"),
            ((250, 250, 248), "White"),
            ((128, 128, 128), "Grey"),
        ],
    )
    def test_a_plain_colour_has_its_english_name(self, rgb: RGB, name: str) -> None:
        assert _name(rgb) == name

    def test_a_saturated_dark_red_is_red_not_brown(self) -> None:
        """Maroon is a red: the Brown rule for reds is for dull ones (umber) only."""
        assert _name((128, 0, 0)) == "Red"
        assert _name((110, 60, 50)) == "Brown", "a dull dark red is umber"

    def test_cream_paper_is_white_not_yellow(self) -> None:
        assert _name((245, 238, 215)) == "White"

    def test_every_colour_has_a_name_in_the_vocabulary(self) -> None:
        """The whole RGB cube, on a grid of 15 a side that holds its corners, edges and faces.

        A grid rather than a random search, so every run asks about the same colours and a
        colour the rule cannot name fails on every run, not on the one that happened to draw it.
        """
        grid = range(0, 256, 15)
        unnamed = {rgb: _name(rgb) for rgb in itertools.product(grid, repeat=3) if _name(rgb) not in COLOUR_NAMES}

        assert not unnamed, f"colours named outside the vocabulary: {dict(itertools.islice(unnamed.items(), 10))}"


class TestPalette:
    def test_a_picture_is_named_by_the_colours_covering_it_commonest_first(self, tmp_path: Path) -> None:
        path = _bands(tmp_path / "w.jpg", ((30, 60, 200), 0.5), ((200, 30, 30), 0.3), ((240, 210, 40), 0.2))
        assert palette_of(path)[:3] == ("Blue", "Red", "Yellow")

    def test_a_vivid_colour_over_a_modest_part_is_named_before_a_dull_one_covering_more(self, tmp_path: Path) -> None:
        """A red sky over dark trees, in the proportions of the picture that asked for the rule."""
        path = _bands(tmp_path / "sky.jpg", ((235, 80, 60), 0.22), ((74, 82, 80), 0.78))
        assert palette_of(path)[:2] == ("Red", "Grey")
        path = _bands(tmp_path / "field.jpg", ((170, 25, 35), 0.23), ((150, 135, 105), 0.4), ((60, 40, 60), 0.37))
        assert palette_of(path)[0] == "Red"

    def test_a_spot_of_vivid_colour_does_not_name_the_picture(self, tmp_path: Path) -> None:
        path = _bands(tmp_path / "bag.jpg", ((200, 30, 30), 0.12), ((240, 240, 238), 0.88))
        assert palette_of(path)[:2] == ("White", "Red")

    def test_a_vivid_colour_does_not_go_before_a_colour_that_covers_more_and_is_not_dull(self, tmp_path: Path) -> None:
        path = _bands(tmp_path / "panels.jpg", ((60, 110, 160), 0.6), ((220, 20, 20), 0.4))
        assert palette_of(path)[:2] == ("Blue", "Red")

    def test_a_colour_covering_under_a_tenth_is_not_the_works(self, tmp_path: Path) -> None:
        path = _bands(tmp_path / "w.jpg", ((30, 60, 200), 0.93), ((200, 30, 30), 0.07))
        assert "Red" not in palette_of(path)
        assert "Blue" in palette_of(path)

    def test_a_neutral_needs_a_quarter(self, tmp_path: Path) -> None:
        """At a tenth, Grey was the palette of three works in four and filtered nothing."""
        path = _bands(tmp_path / "w.jpg", ((40, 160, 70), 0.8), ((128, 128, 128), 0.2))
        assert "Grey" not in palette_of(path)
        path = _bands(tmp_path / "w2.jpg", ((40, 160, 70), 0.7), ((128, 128, 128), 0.3))
        assert "Grey" in palette_of(path)

    def test_at_most_four_colours(self, tmp_path: Path) -> None:
        bands = [((200, 30, 30), 0.2), ((30, 60, 200), 0.2), ((240, 210, 40), 0.2), ((40, 160, 70), 0.2)]
        path = _bands(tmp_path / "w.jpg", *bands, ((120, 40, 160), 0.2))
        colours = [value for value in palette_of(path) if value in COLOUR_NAMES]
        assert len(colours) == 4

    def test_a_flat_margin_around_the_picture_is_not_its_colour(self, tmp_path: Path) -> None:
        """A museum's photograph on a white ground: the ground is not the work's White."""
        image = Image.new("RGB", (400, 400), (255, 255, 255))
        ImageDraw.Draw(image).rectangle((60, 60, 340, 340), fill=(30, 60, 200))
        image.save(path := tmp_path / "w.jpg", format="JPEG", quality=95)
        assert "White" not in palette_of(path)
        assert palette_of(path)[0] == "Blue"

    def test_a_margin_trim_never_cuts_most_of_the_picture_away(self, tmp_path: Path) -> None:
        """A small mark on a white field is a white picture, not a picture of the mark."""
        image = Image.new("RGB", (400, 400), (255, 255, 255))
        ImageDraw.Draw(image).rectangle((180, 180, 220, 220), fill=(200, 30, 30))
        image.save(path := tmp_path / "w.jpg", format="JPEG", quality=95)
        assert palette_of(path)[0] == "White"

    def test_dark_and_light(self, tmp_path: Path) -> None:
        assert "Dark" in palette_of(_bands(tmp_path / "d.jpg", ((20, 20, 40), 0.7), ((80, 40, 30), 0.3)))
        assert "Light" in palette_of(_bands(tmp_path / "l.jpg", ((245, 240, 230), 0.7), ((200, 220, 240), 0.3)))

    def test_vivid_is_strong_colour_over_a_fifth(self, tmp_path: Path) -> None:
        path = _bands(tmp_path / "w.jpg", ((240, 240, 240), 0.7), ((220, 20, 20), 0.3))
        assert "Vivid" in palette_of(path)

    def test_muted_is_weak_colour_not_the_absence_of_colour(self, tmp_path: Path) -> None:
        """A black-and-white picture is not muted: it has no colour to mute."""
        muted = _bands(tmp_path / "m.jpg", ((120, 130, 150), 0.6), ((140, 120, 100), 0.4))
        assert "Muted" in palette_of(muted)
        black_and_white = _bands(tmp_path / "bw.jpg", ((10, 10, 10), 0.5), ((250, 250, 250), 0.5))
        assert "Muted" not in palette_of(black_and_white)
        assert set(palette_of(black_and_white)) >= {"Black", "White"}

    def test_a_tie_is_broken_by_name_whatever_order_the_shares_arrive_in(self) -> None:
        """Median cut's box order must not decide which of two equal colours leads."""
        assert colours_of({"Red": 0.5, "Blue": 0.5}) == ["Blue", "Red"]
        assert colours_of({"Blue": 0.5, "Red": 0.5}) == ["Blue", "Red"]

    def test_every_value_is_in_the_vocabulary(self, tmp_path: Path) -> None:
        path = _bands(tmp_path / "w.jpg", ((200, 30, 30), 0.4), ((20, 20, 20), 0.3), ((245, 238, 215), 0.3))
        assert set(palette_of(path)) <= PALETTE_VOCABULARY

    def test_an_image_that_will_not_decode_is_refused_by_name(self, tmp_path: Path) -> None:
        (path := tmp_path / "w.jpg").write_bytes(b"not a picture")
        with pytest.raises(ServiceError):
            palette_of(path)


def test_a_picture_where_no_colour_reaches_its_share_is_named_by_its_commonest(tmp_path: Path) -> None:
    """Every picture has a colour: a work with no palette row would be owed one on every start."""
    confetti = [
        ((200, 30, 30), 0.07),
        ((240, 130, 20), 0.07),
        ((240, 210, 40), 0.07),
        ((40, 160, 70), 0.07),
        ((30, 60, 200), 0.07),
        ((120, 40, 160), 0.07),
        ((240, 150, 190), 0.07),
        ((110, 70, 35), 0.07),
        ((128, 128, 128), 0.24),
        ((10, 10, 12), 0.20),
    ]
    colours = [value for value in palette_of(_bands(tmp_path / "w.jpg", *confetti)) if value in COLOUR_NAMES]
    assert colours == ["Grey"]
