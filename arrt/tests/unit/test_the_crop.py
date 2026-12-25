"""Which part of a picture fills Today's band, for pictures and bands of every shape.

`static/core/crop.js` answers in the picture's own pixels. Held over a grid of sizes and
places, because the shapes that break it, a scroll in a wide window or a scan smaller than
the band, are the ones nobody's library has on the day.
"""

from itertools import product

import pytest
from client_modules import NEEDS_NODE, answer

pytestmark = NEEDS_NODE

BANDS = [{"width": 1440, "height": 612}, {"width": 390, "height": 480}, {"width": 2560, "height": 640}]
SIDES = [400, 700, 1500, 3000, 7680]
PICTURES = [{"width": width, "height": height} for width, height in product(SIDES, SIDES)]

#: How far across and down the server's square sits: at each edge, and between.
PLACES = [0, 0.3, 0.5, 1]


def a_part(pixels: dict, across: float, down: float) -> dict:
    """The server's region: a square a third of the shorter side, as fractions of the picture."""
    side = 0.34 * min(pixels.values())
    width, height = side / pixels["width"], side / pixels["height"]
    return {"x": across * (1 - width), "y": down * (1 - height), "width": width, "height": height}


def crops(parts: list[dict]) -> list[dict]:
    return answer("core/crop.js", "given.map(({ region, pixels, band }) => m.cropFor(region, pixels, band))", parts)


def test_the_crop_is_a_part_of_the_picture_in_the_band_s_own_shape():
    parts = [
        {"pixels": pixels, "region": a_part(pixels, across, down), "band": band}
        for pixels, across, down, band in product(PICTURES, PLACES, PLACES, BANDS)
    ]
    for part, crop in zip(parts, crops(parts), strict=True):
        pixels, band, region = part["pixels"], part["band"], part["region"]
        right, foot = crop["x"] + crop["width"], crop["y"] + crop["height"]
        assert crop["width"] / crop["height"] == pytest.approx(band["width"] / band["height"])
        # Inside the picture: past its edge is a strip of nothing.
        assert min(crop["x"], crop["y"]) >= -1e-6, part
        assert right <= pixels["width"] + 1e-6, part
        assert foot <= pixels["height"] + 1e-6, part
        # Still a part of it, or there is no puzzle.
        assert crop["width"] <= 0.62 * pixels["width"] + 1e-6, part
        assert crop["height"] <= 0.62 * pixels["height"] + 1e-6, part
        # And the part the server chose: the middle of it is in the frame.
        assert crop["x"] - 1e-6 <= (region["x"] + region["width"] / 2) * pixels["width"] <= right + 1e-6, part
        assert crop["y"] - 1e-6 <= (region["y"] + region["height"] / 2) * pixels["height"] <= foot + 1e-6, part


def test_a_modest_scan_is_not_blown_up_past_its_pixels():
    """The server's square of this one is 680 pixels, for a band of 1,440: more of the picture is shown instead."""
    pixels = {"width": 3000, "height": 2000}
    [crop] = crops([{"region": a_part(pixels, 0.5, 0.5), "pixels": pixels, "band": BANDS[0]}])
    assert crop["width"] == pytest.approx(1440)


def test_a_large_scan_is_shown_as_close_as_the_server_chose():
    """The same area as its square, in the band's shape: no more of the picture than was picked out of it."""
    pixels = {"width": 7680, "height": 7000}
    [crop] = crops([{"region": a_part(pixels, 0.5, 0.5), "pixels": pixels, "band": BANDS[0]}])
    assert crop["width"] * crop["height"] == pytest.approx((0.34 * 7000) ** 2)


def test_the_whole_picture_stands_in_the_middle_of_the_space_it_is_given():
    space = {"x": 410, "y": 30, "width": 990, "height": 550}
    placed = answer(
        "core/crop.js", "given.pictures.map((pixels) => m.wholeIn(given.space, pixels))", {"pictures": PICTURES, "space": space}
    )
    for pixels, at in zip(PICTURES, placed, strict=True):
        assert at["width"] / at["height"] == pytest.approx(pixels["width"] / pixels["height"])
        assert at["width"] <= pixels["width"] + 1e-6, "drawn larger than its own pixels"
        assert at["width"] <= 990 + 1e-6, "past the space it was given"
        assert at["height"] <= 550 + 1e-6, "past the space it was given"
        assert at["x"] + at["width"] / 2 == pytest.approx(905)
        assert at["y"] + at["height"] / 2 == pytest.approx(305)
