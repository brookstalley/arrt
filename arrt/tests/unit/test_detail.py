"""The part of a picture worth recognising (`library/services/detail.py`), on pictures drawn to have one place that is."""

import pytest
from galleries import a_picture
from PIL import Image, ImageDraw

from arrt.library.services import detail
from arrt.library.services.detail import region_in, telling_region


def a_figure(size: tuple[int, int], at: tuple[float, float], *, ground: str = "#8a8f98") -> Image.Image:
    """An even ground with one busy figure centred at these fractions of it."""
    picture = Image.new("RGB", size, ground)
    draw = ImageDraw.Draw(picture)
    x, y = at[0] * size[0], at[1] * size[1]
    reach = min(size) * 0.11
    for ring in range(6, 0, -1):
        across = reach * ring / 6
        draw.ellipse((x - across, y - across, x + across, y + across), fill="#101010" if ring % 2 else "#f4efe2")
    return picture


@pytest.mark.parametrize("size", [(600, 400), (400, 600), (500, 500), (1200, 300)])
@pytest.mark.parametrize("at", [(0.3, 0.35), (0.7, 0.6)])
def test_the_part_shown_holds_the_figure_whole_and_is_a_square_of_the_picture(size, at):
    region = telling_region(a_figure(size, at))

    assert region is not None
    assert region.x < at[0] < region.x + region.width
    assert region.y < at[1] < region.y + region.height
    # A square of the picture, whatever its shape: the fractions differ and the pixels do not.
    assert region.width * size[0] == pytest.approx(region.height * size[1], rel=0.03)


def test_a_picture_that_changes_nowhere_has_no_part_worth_showing():
    assert telling_region(Image.new("RGB", (600, 400), "#b03030")) is None


def test_two_even_fields_that_meet_are_not_a_detail():
    """The line between two colours is the strongest edge there is, and nobody would know the picture by it."""
    picture = Image.new("RGB", (600, 400), "#7d6a58")
    ImageDraw.Draw(picture).rectangle((0, 0, 600, 200), fill="#93806c")

    assert telling_region(picture) is None


def test_what_is_strongest_at_the_very_edge_is_left_out():
    """A museum's colour chart down the side of a scan is the strongest thing in the file, and no part of the picture."""
    picture = Image.new("RGB", (600, 400), "#8a8f98")
    draw = ImageDraw.Draw(picture)
    for place in range(10):
        draw.rectangle((0, 40 * place, 44, 40 * place + 39), fill="#000000" if place % 2 else "#ffffff")
    for ring in range(4, 0, -1):
        across = 11 * ring
        draw.ellipse((400 - across, 200 - across, 400 + across, 200 + across), fill="#50545c" if ring % 2 else "#c4c8d0")

    region = telling_region(picture)

    assert region is not None
    assert region.x < 400 / 600 < region.x + region.width


def test_a_figure_is_chosen_over_the_fine_grass_it_stands_in():
    """Fine lines are all edge: a person knows the horse and not the field."""
    picture = Image.new("RGB", (192, 128), "#808080")
    draw = ImageDraw.Draw(picture)
    for x in range(0, 192, 2):
        draw.line((x, 0, x, 128), fill="#989898")
    draw.rectangle((110, 40, 154, 84), fill="#e8e0d0")
    draw.rectangle((120, 50, 144, 74), fill="#181818")

    region = telling_region(picture)

    assert region is not None
    assert region.x < 132 / 192 < region.x + region.width


def test_a_red_shape_on_a_green_ground_as_light_as_itself_is_seen():
    """In grey the two are one tone, so only the colours say there is anything there."""
    picture = Image.new("RGB", (600, 400), (0, 130, 0))
    draw = ImageDraw.Draw(picture)
    for ring in range(6, 0, -1):
        across = 8 * ring
        draw.ellipse((420 - across, 200 - across, 420 + across, 200 + across), fill=(255, 0, 0) if ring % 2 else (0, 70, 60))

    region = telling_region(picture)

    assert region is not None
    assert region.x < 0.7 < region.x + region.width


def test_a_file_that_is_no_picture_has_none(tmp_path):
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not a picture")

    assert region_in(broken) is None
    assert region_in(tmp_path / "missing.jpg") is None


def test_a_held_works_part_is_found_in_its_own_picture_and_read_once(services, monkeypatch):
    read: list[object] = []
    found = detail.region_in
    monkeypatch.setattr(detail, "region_in", lambda path: read.append(path) or found(path))
    work = a_picture(services, "The Knot", draw=lambda: a_figure((600, 400), (0.3, 0.35)))
    details = detail.DetailService(services.thumbnails)

    region = details.region_of(work.id)

    assert region is not None
    assert region.x < 0.3 < region.x + region.width
    assert details.region_of(work.id) == region
    assert len(read) == 1


def test_a_work_with_no_file_to_read_has_no_part_and_raises_nothing(services):
    work = a_picture(services, "Not yet fetched", picture=False)

    assert detail.DetailService(services.thumbnails).region_of(work.id) is None
