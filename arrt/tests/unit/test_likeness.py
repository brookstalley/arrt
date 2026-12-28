"""Whether a scan shows the picture somebody pressed (`library/services/likeness.py`).

Two kinds of evidence. The **table** is what the rule was set on: 509 pairs of pictures
of real works, labelled by eye, with what laying one over the other measured; its tests
hold the thresholds to it, so that one moved is seen to let a wrong picture through or to
turn an honest scan away. The **drawings** hold the measuring itself to what the table's
kinds mean, from pictures made here.
"""

import json
from io import BytesIO
from pathlib import Path

import pytest
from fakes import a_detail, a_painting, as_jpeg
from PIL import Image, ImageEnhance, ImageOps

from arrt.library.registry.sizes import plausible_size
from arrt.library.services import likeness
from arrt.library.services.likeness import Compared, Glance, Pictured, Why, compare, glance, pictured

TABLE = json.loads((Path(__file__).parent.parent / "fixtures" / "scan_likeness.json").read_text())
PAIRS = [dict(zip(TABLE["pair_columns"], row, strict=True)) for row in TABLE["pairs"]]
SIZES = [dict(zip(TABLE["size_columns"], row, strict=True)) for row in TABLE["sizes"]]

#: The kinds that show the picture somebody pressed. Another impression of a print is
#: that print; another version of a painting is another painting.
HONEST = {"whole", "impression"}


def taken(pair: dict) -> bool:
    return pair["alike"] >= likeness.ALIKE and pair["stretch"] <= likeness.STRETCH


class TestTheTableTheRuleWasSetOn:
    def test_it_was_measured_with_the_rule_as_it_is(self):
        """What is measured depends on these, so one changed makes the table another rule's: measure it again."""
        assert TABLE["measured_with"] == {
            "side": likeness._SIDE,
            "finest": likeness._FINEST,
            "coarsest": likeness._COARSEST,
            "border": likeness.BORDER,
            "trim": likeness.TRIM,
            "coarse": list(likeness._COARSE),
            "coarse_px": likeness._COARSE_PX,
            "starts": likeness._STARTS,
            "worth_registering": likeness._WORTH_REGISTERING,
            "finer": [list(step) for step in likeness._FINER],
        }

    def test_no_wrong_picture_is_taken(self):
        wrong = [pair for pair in PAIRS if pair["kind"] not in HONEST]
        assert len(wrong) == 374
        assert [pair for pair in wrong if taken(pair)] == []

    def test_one_honest_scan_in_a_hundred_and_thirty_five_is_turned_away(self):
        """A brown plate of *The Fighting Temeraire* from an old book, which waits for a person instead."""
        honest = [pair for pair in PAIRS if pair["kind"] in HONEST]
        assert len(honest) == 135
        assert [pair["scan"] for pair in honest if not taken(pair)] == ["Fighting Téméraire.jpg"]

    def test_only_whaams_picture_is_out_of_shape_with_its_recorded_size(self):
        """Its picture on Wikidata is a photograph of Lichtenstein standing before it."""
        flat = [size for size in SIZES if size["form"] == "flat"]
        assert len(flat) > 30

        def out_of_shape(size: dict) -> bool:
            work = pictured(
                likeness.Glance(size["picture_width"], size["picture_height"], Image.new("L", (1, 1))),
                height_cm=size["height_cm"],
                width_cm=size["width_cm"],
                in_the_round=False,
            )
            return work.glance is None

        assert [size["work"] for size in flat if out_of_shape(size)] == ["Whaam!"]

    def test_no_work_in_it_has_a_size_that_could_not_be_one(self):
        """So believing a size only where it can be right leaves every pair of the table judged as it was."""
        assert [size["work"] for size in SIZES if None in plausible_size(size["height_cm"], size["width_cm"], None)] == []


# -- drawings -----------------------------------------------------------------------------


def shows(scan: Glance, work: Pictured) -> bool | None:
    return compare(scan, work).shows


PAINTING = a_painting(width=900, height=700)
DARKENED = PAINTING.point([round(255 * (level / 255) ** 4) for level in range(256)] * 3)


def the_work(picture: Image.Image = PAINTING, **recorded) -> Pictured:
    asked = {"height_cm": None, "width_cm": None, "in_the_round": False, **recorded}
    return pictured(glance(as_jpeg(picture)), **asked)


def bordered(picture: Image.Image, share: float, colour: str = "white") -> Image.Image:
    """The picture with a strip of `share` of the whole on every side."""
    width, height = picture.size
    across, down = (round(side * share / (1 - 2 * share)) for side in (width, height))
    return ImageOps.expand(picture, border=(across, down, across, down), fill=colour)


def trimmed(picture: Image.Image, share: float) -> Image.Image:
    width, height = picture.size
    return picture.crop((round(width * share), round(height * share), round(width * (1 - share)), round(height * (1 - share))))


def in_a_room(picture: Image.Image) -> Image.Image:
    room = Image.new("RGB", (1200, 900), "lightgrey")
    room.paste(picture.resize((600, 467)), (300, 150))
    return room


@pytest.mark.parametrize(
    "scan",
    [
        pytest.param(PAINTING.resize((2700, 2100)), id="larger"),
        pytest.param(PAINTING.resize((200, 156)), id="much smaller"),
        pytest.param(ImageOps.grayscale(PAINTING), id="black and white"),
        pytest.param(ImageEnhance.Contrast(PAINTING).enhance(0.3), id="faded"),
        pytest.param(Image.blend(PAINTING, Image.new("RGB", PAINTING.size, "goldenrod"), 0.4), id="yellowed"),
        pytest.param(bordered(DARKENED, 0.04), id="nearly all dark, on white paper"),
        pytest.param(bordered(ImageEnhance.Contrast(PAINTING).enhance(0.12), 0.045, "black"), id="faint, on black"),
        pytest.param(bordered(PAINTING, 0.04), id="a white border"),
        pytest.param(bordered(PAINTING, 0.04, "black"), id="a black border"),
        pytest.param(trimmed(PAINTING, 0.05), id="trimmed"),
    ],
)
def test_an_honest_scan_shows_the_picture(scan):
    assert shows(glance(as_jpeg(scan)), the_work()) is True


def test_two_scans_trimmed_apart_are_brought_to_register():
    width, height = PAINTING.size
    scan = PAINTING.crop((round(width * 0.033), round(height * 0.018), width, height))

    laid = likeness.lay(glance(as_jpeg(scan)), glance(as_jpeg(PAINTING)))

    assert laid.alike > 0.95
    assert laid.strips == pytest.approx((-0.033, -0.018, 0.0, 0.0), abs=0.004)


def test_a_scan_trimmed_at_two_sides_is_known_though_the_two_are_unlike_as_they_stand():
    """Where the best way to begin is not the plainest one, it is still where the search begins."""
    width, height = PAINTING.size
    scan = PAINTING.crop((round(width * 0.058), 0, width, round(height * 0.942)))

    assert shows(glance(as_jpeg(scan)), the_work()) is True


def test_the_first_way_that_matches_is_the_answer(monkeypatch):
    """A Keep compares a dozen scans while somebody waits: nothing is laid again once it is known to match."""
    registered: list[object] = []
    was = likeness._registered
    monkeypatch.setattr(likeness, "_registered", lambda *way: registered.append(way) or was(*way))

    assert likeness.lay(glance(as_jpeg(PAINTING)), glance(as_jpeg(PAINTING))).matches
    assert len(registered) == 1


def test_where_no_way_matches_the_nearest_is_told(monkeypatch):
    found = iter([0.50, 0.60, 0.55, 0.40])
    monkeypatch.setattr(likeness, "_registered", lambda _laying, strips: likeness.Laid(alike=next(found), strips=strips))

    assert likeness.lay(glance(as_jpeg(PAINTING)), glance(as_jpeg(PAINTING))).alike == 0.60


def test_a_black_and_white_reference_still_knows_its_picture():
    assert shows(glance(as_jpeg(PAINTING)), the_work(ImageOps.grayscale(PAINTING))) is True


@pytest.mark.parametrize(
    "scan",
    [
        pytest.param(a_detail(PAINTING), id="a detail"),
        pytest.param(a_painting("another"), id="another picture"),
        pytest.param(in_a_room(PAINTING), id="the room it hangs in"),
        pytest.param(bordered(PAINTING, 0.12, "saddlebrown"), id="a wide border"),
        pytest.param(trimmed(PAINTING, 0.14), id="cut down"),
        pytest.param(ImageOps.mirror(PAINTING), id="the other way round"),
        pytest.param(PAINTING.resize((900, 610)), id="squashed"),
        pytest.param(Image.new("RGB", (900, 700), "navy"), id="nothing at all"),
    ],
)
def test_something_else_does_not(scan):
    assert shows(glance(as_jpeg(scan)), the_work()) is False


class TestWhatCannotBeComparedIsNoMatch:
    def test_a_work_with_no_picture_to_compare_with(self):
        assert shows(glance(as_jpeg(PAINTING)), pictured(None, height_cm=None, width_cm=None, in_the_round=False)) is None

    @pytest.mark.parametrize("spoilt", [b"", b"not a picture", as_jpeg(PAINTING)[:200]], ids=["empty", "words", "cut short"])
    def test_a_file_that_is_no_picture_is_not_read_as_one(self, spoilt):
        assert glance(spoilt) is None


class TestTheRecordedSizeIsASecondWitness:
    def test_it_sets_aside_a_reference_of_another_shape(self):
        """Its page's picture is a detail or a room, so an honest scan of the whole is not judged by it."""
        whole = a_painting("whole", width=1200, height=480)
        work = the_work(a_detail(whole).resize((500, 480)), height_cm=100.0, width_cm=250.0)
        assert work.glance is None
        assert shows(glance(as_jpeg(whole)), work) is None

    @pytest.mark.parametrize("scan", [PAINTING, a_painting(width=700, height=900)], ids=["the whole", "of the size's shape"])
    def test_a_size_that_disagrees_with_the_picture_doubts_nothing_either(self, scan):
        """Its sides are swapped on Wikidata, or its picture is of a room: nothing here can say which."""
        work = the_work(height_cm=90.0, width_cm=70.0)

        assert compare(glance(as_jpeg(scan)), work) == Compared(shows=None, why=Why.SIZE_AT_ODDS)

    @pytest.mark.parametrize("size", [(2943.0, 14.0), (70.0, 90000.0)], ids=["longer than any work is", "in the wrong unit"])
    def test_a_size_no_work_can_have_is_no_size_and_the_picture_stands(self, size):
        work = the_work(height_cm=size[0], width_cm=size[1])

        assert shows(glance(as_jpeg(PAINTING)), work) is True
        assert shows(glance(as_jpeg(a_detail(PAINTING))), work) is False

    def test_it_doubts_a_scan_of_another_shape_with_no_reference_at_all(self):
        work = pictured(None, height_cm=100.0, width_cm=250.0, in_the_round=False)
        assert shows(glance(as_jpeg(PAINTING)), work) is False

    @pytest.mark.parametrize("why", [Why.COMMONS_SILENT, Why.PICTURE_UNREADABLE])
    def test_it_doubts_nothing_while_the_picture_it_is_checked_against_is_named_and_not_to_be_had(self, why):
        """A size is believed once it agrees with the picture; until that can be asked it may be the size that is wrong."""
        work = pictured(None, height_cm=100.0, width_cm=250.0, in_the_round=False, without=why)

        assert compare(glance(as_jpeg(PAINTING)), work) == Compared(shows=None, why=why)

    def test_it_vouches_for_nothing(self):
        assert shows(glance(as_jpeg(a_painting("another"))), the_work(height_cm=70.0, width_cm=90.0)) is False

    @pytest.mark.parametrize("half", [{"height_cm": 70.0}, {"width_cm": 90.0}, {"height_cm": 0.0, "width_cm": 90.0}])
    def test_half_a_size_says_nothing(self, half):
        assert the_work(**half).shape is None


class TestWhatSettledIt:
    """Each answer says why, and how near it came where that was measured, so a wrong size is told from a near miss."""

    @pytest.mark.parametrize(
        ("scan", "recorded", "said"),
        [
            pytest.param(PAINTING, {}, (True, Why.LIES_OVER), id="the picture"),
            pytest.param(a_painting("another"), {}, (False, Why.UNLIKE), id="another"),
            pytest.param(a_painting("another"), {"in_the_round": True}, (None, Why.ANOTHER_SIDE), id="another side"),
        ],
    )
    def test_where_the_two_were_laid_over_each_other(self, scan, recorded, said):
        found = compare(glance(as_jpeg(scan)), the_work(**recorded))

        assert (found.shows, found.why) == said
        assert found.laid == likeness.lay(glance(as_jpeg(scan)), glance(as_jpeg(PAINTING)))

    def test_where_the_size_alone_refused_it(self):
        scan = glance(as_jpeg(a_painting(width=700, height=900)))

        assert compare(scan, the_work(height_cm=70.0, width_cm=90.0)) == Compared(shows=False, why=Why.OUT_OF_SHAPE)

    def test_where_there_was_no_picture(self):
        silent = pictured(None, height_cm=70.0, width_cm=90.0, in_the_round=False, without=Why.COMMONS_SILENT)

        assert compare(glance(as_jpeg(PAINTING)), silent) == Compared(shows=None, why=Why.COMMONS_SILENT)


class TestAThingInTheRound:
    """Another honest photograph of a sculpture shows it from another side, on another ground."""

    def test_another_side_of_it_is_not_called_something_else(self):
        assert shows(glance(as_jpeg(a_painting("from behind"))), the_work(in_the_round=True)) is None

    def test_the_photograph_that_was_pressed_is_known(self):
        assert shows(glance(as_jpeg(PAINTING.resize((1800, 1400)))), the_work(in_the_round=True)) is True

    def test_its_photographs_shape_is_not_its_own(self):
        work = the_work(in_the_round=True, height_cm=180.0, width_cm=60.0)
        assert shows(glance(as_jpeg(PAINTING)), work) is True


def test_a_photograph_turned_by_its_camera_is_read_the_way_up_it_is_shown():
    sideways = PAINTING.transpose(Image.Transpose.ROTATE_90)
    exif = Image.Exif()
    exif[0x0112] = 6  # turn a quarter clockwise to show
    turned = BytesIO()
    sideways.save(turned, format="JPEG", exif=exif)
    assert shows(glance(turned.getvalue()), the_work()) is True
