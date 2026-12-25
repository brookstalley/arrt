"""The registry's pictures, small: fetched from Commons once, whoever asks first, and kept.

The owner's rule for every picture fetched from outside is that it is kept for good
(`data-model.md` § Direction). Two things read these, the colour of a page and the
comparing of a scan, so the last test here goes through both as the server wires them.
"""

import logging
from io import BytesIO

import pytest
from fakes import FakePictures, FakeRegistry
from PIL import Image

from arrt.config import PICTURES_DIRNAME
from arrt.library.registry import CommonsFile, ItemId, RegistryText, RegistryUnavailable, RegistryWork
from arrt.library.registry.pictures import SMALL_WIDTH
from arrt.library.services.pictures import TIERS, PictureStore
from arrt.library.services.small_copies import KeptSmallPictures

FILE = CommonsFile("http://commons.wikimedia.org/wiki/Special:FilePath/Hunters.jpg")
HUNTERS = ItemId("Q500985")


def a_picture_of(colour: tuple[int, int, int], *, size=(SMALL_WIDTH, 240), form="JPEG") -> bytes:
    written = BytesIO()
    Image.new("RGB", size, colour).save(written, format=form)
    return written.getvalue()


@pytest.fixture
def small_pictures() -> FakePictures:
    """Commons, for the services too."""
    return FakePictures({FILE: a_picture_of((40, 70, 110))})


@pytest.fixture
def registry() -> FakeRegistry:
    work = RegistryWork(qid=HUNTERS, title=RegistryText("The Hunters in the Snow"), sitelinks=1, image=FILE)
    return FakeRegistry(works={HUNTERS: work})


@pytest.fixture
def pictures(tmp_path) -> PictureStore:
    art_root = tmp_path / "art"
    art_root.mkdir()
    return PictureStore(art_root / PICTURES_DIRNAME, art_root=art_root)


def test_a_copy_is_kept_and_commons_never_asked_for_it_again(small_pictures, pictures):
    fetched = KeptSmallPictures(small_pictures, pictures).small_copy(FILE)
    after_a_restart = KeptSmallPictures(small_pictures, pictures).small_copy(FILE)

    assert fetched == a_picture_of((40, 70, 110))
    assert after_a_restart
    assert pictures.size().pictures_files == len(TIERS)
    assert small_pictures.asked == [FILE]


@pytest.mark.parametrize(
    "copy",
    [
        pytest.param(None, id="refused by its type or its weight"),
        pytest.param(b"<svg>not a picture</svg>", id="served as a picture and is not one"),
        pytest.param(a_picture_of((9, 9, 9))[:200], id="a picture cut short in its header"),
        pytest.param(a_picture_of((9, 9, 9))[:-200], id="a picture cut short after it"),
        # A few kilobytes that would be fifty megabytes once open.
        pytest.param(a_picture_of((9, 9, 9), size=(330, 50_000), form="PNG"), id="a picture that swells"),
    ],
)
def test_what_cannot_be_opened_here_is_none_and_is_not_kept(small_pictures, pictures, copy):
    small_pictures.copies[FILE] = copy

    assert KeptSmallPictures(small_pictures, pictures).small_copy(FILE) is None
    assert pictures.size().pictures_files == 0


def test_a_disk_that_refuses_costs_the_asker_nothing(small_pictures, pictures, monkeypatch, caplog):
    def full(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(pictures, "put", full)

    with caplog.at_level(logging.WARNING):
        assert KeptSmallPictures(small_pictures, pictures).small_copy(FILE) == a_picture_of((40, 70, 110))

    assert "picture.unwritable" in {getattr(record, "event", None) for record in caplog.records}


def test_a_kept_copy_that_cannot_be_read_is_fetched_again(small_pictures, pictures, monkeypatch):
    kept = KeptSmallPictures(small_pictures, pictures)
    kept.small_copy(FILE)

    def unreadable(*_args, **_kwargs):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(pictures, "find_for", unreadable)

    assert kept.small_copy(FILE) == a_picture_of((40, 70, 110))
    assert small_pictures.asked == [FILE, FILE]


def test_commons_not_answering_is_said_and_nothing_is_remembered(small_pictures, pictures):
    kept = KeptSmallPictures(small_pictures, pictures)
    small_pictures.copies[FILE] = RegistryUnavailable("Commons answered HTTP 503.")
    with pytest.raises(RegistryUnavailable):
        kept.small_copy(FILE)

    small_pictures.copies[FILE] = a_picture_of((40, 70, 110))
    assert kept.small_copy(FILE)


def test_a_page_and_a_comparison_share_one_copy_as_the_server_is_wired(services, small_pictures):
    assert services.look._witness.of(HUNTERS).pictured.glance is not None
    assert services.picture_mats.mat(HUNTERS) is not None

    assert small_pictures.asked == [FILE]
    assert services.pictures.size().pictures_files == len(TIERS)
