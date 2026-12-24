"""The mat of a work the library does not hold, over HTTP: the library's own rule, one copy a picture, and never waited for."""

import threading
import time
from io import BytesIO

import httpx
import pytest
from fakes import FakePictures, FakeRegistry, NothingWanted
from PIL import Image

from arrt.config import PICTURES_DIRNAME
from arrt.library.acquisition.color import parse_hex, rgb_to_lab
from arrt.library.acquisition.mat import MAT_LIGHTNESS_FLOOR, derive
from arrt.library.registry import CommonsFile, ItemId, RegistryText, RegistryUnavailable, RegistryWork
from arrt.library.registry.pictures import SMALL_WIDTH
from arrt.library.services.picture_mats import PictureMatService
from arrt.library.services.pictures import TIERS, PictureStore
from arrt.library.services.registry_works import RegistryWorkService
from arrt.persistence.kept import KeptAnswers

HUNTERS, UNSEEN = "Q500985", "Q1192436"
FILE = CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Hunters.jpg")


def a_picture_of(colour: tuple[int, int, int], *, size=(SMALL_WIDTH, 240), form="JPEG") -> bytes:
    written = BytesIO()
    Image.new("RGB", size, colour).save(written, format=form)
    return written.getvalue()


@pytest.fixture
def registry():
    return FakeRegistry(
        works={
            HUNTERS: RegistryWork(qid=ItemId(HUNTERS), title=RegistryText("The Hunters in the Snow"), sitelinks=39, image=FILE),
            UNSEEN: RegistryWork(qid=ItemId(UNSEEN), title=RegistryText("The Farm"), sitelinks=14),
        }
    )


@pytest.fixture
def small_pictures():
    return FakePictures({FILE: a_picture_of((40, 70, 110))})


@pytest.fixture
def outside_pictures(tmp_path):
    """The store every picture fetched from outside is kept in."""
    art_root = tmp_path / "art"
    art_root.mkdir()
    return PictureStore(art_root / PICTURES_DIRNAME, art_root=art_root)


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


def mat_of(http, qid: str) -> str | None:
    answer = http.get(f"/api/registry/works/{qid}/mat")
    assert answer.status_code == 200, answer.text
    assert set(answer.json()) == {"mat"}
    return answer.json()["mat"]


@pytest.mark.parametrize(
    "colour",
    [(40, 70, 110), (4, 4, 9), (250, 246, 235), (255, 0, 255)],
    ids=["a middling blue", "darker than the floor", "lighter than the ceiling", "a hue the screen cannot show there"],
)
def test_it_is_the_mat_the_library_would_take_from_the_picture(http, small_pictures, tmp_path, colour):
    small_pictures.copies[FILE] = a_picture_of(colour)
    held = tmp_path / "held.jpg"
    held.write_bytes(small_pictures.copies[FILE])

    mat = mat_of(http, HUNTERS)

    assert mat == derive(held).hex_rgb
    assert rgb_to_lab(parse_hex(mat)).l >= MAT_LIGHTNESS_FLOOR - 0.01


def test_a_picture_is_fetched_once_and_its_mat_kept_across_a_restart(small_pictures, registry, store, outside_pictures, tmp_path):
    def served(path):
        kept = KeptAnswers(path)
        works = RegistryWorkService(store, registry, kept=kept, wanted=NothingWanted(), profile=None)
        return kept, PictureMatService(works, small_pictures, kept=kept, store=outside_pictures)

    kept, mats = served(tmp_path / "kept.sqlite")
    first = [mats.mat(HUNTERS), mats.mat(HUNTERS)]
    kept.close()
    kept, mats = served(tmp_path / "kept.sqlite")
    again = mats.mat(HUNTERS)
    kept.close()

    assert first == [again, again]
    assert again is not None
    assert small_pictures.asked == [FILE]


def test_the_copy_is_kept_and_the_source_never_asked_for_it_again(small_pictures, registry, store, outside_pictures):
    """The owner's rule for every picture fetched from outside: the mat is forgotten in a week and the picture never."""

    def served():
        kept = KeptAnswers.in_memory()
        works = RegistryWorkService(store, registry, kept=kept, wanted=NothingWanted(), profile=None)
        return PictureMatService(works, small_pictures, kept=kept, store=outside_pictures)

    first = served().mat(HUNTERS)
    again = served().mat(HUNTERS)

    assert outside_pictures.size().pictures_files == len(TIERS)
    assert small_pictures.asked == [FILE]
    # Read off the kept copy, which was written again as a JPEG: the same colour to the eye.
    assert rgb_to_lab(parse_hex(again)).l == pytest.approx(rgb_to_lab(parse_hex(first)).l, abs=1.0)


def test_a_store_that_cannot_be_written_costs_the_page_nothing(small_pictures, registry, store, outside_pictures, monkeypatch):
    def full(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(outside_pictures, "put", full)
    kept = KeptAnswers.in_memory()
    works = RegistryWorkService(store, registry, kept=kept, wanted=NothingWanted(), profile=None)

    assert PictureMatService(works, small_pictures, kept=kept, store=outside_pictures).mat(HUNTERS) is not None


@pytest.mark.parametrize(
    "copy",
    [
        pytest.param(None, id="refused by its type or its weight"),
        pytest.param(b"<svg>not a picture</svg>", id="served as a picture and is not one"),
        pytest.param(a_picture_of((9, 9, 9))[:200], id="a picture cut short"),
        # A few kilobytes that would be fifty megabytes once open.
        pytest.param(a_picture_of((9, 9, 9), size=(330, 50_000), form="PNG"), id="a picture that swells"),
    ],
)
def test_what_is_no_picture_gives_no_mat_is_not_kept_and_is_not_fetched_again(http, services, small_pictures, copy):
    small_pictures.copies[FILE] = copy

    assert [mat_of(http, HUNTERS), mat_of(http, HUNTERS)] == [None, None]
    assert small_pictures.asked == [FILE]
    # The one that swells above all: keeping it would be opening it.
    assert services.pictures.size().pictures_files == 0


def test_commons_down_gives_no_mat_and_is_asked_again(http, small_pictures):
    small_pictures.copies[FILE] = RegistryUnavailable("Commons answered HTTP 503.")
    assert mat_of(http, HUNTERS) is None

    small_pictures.copies[FILE] = a_picture_of((40, 70, 110))

    assert mat_of(http, HUNTERS) is not None
    assert len(small_pictures.asked) == 2


@pytest.mark.parametrize("qid", [UNSEEN, "Q404404"], ids=["no picture", "no such item"])
def test_a_work_with_no_picture_has_no_mat_and_nothing_is_fetched(http, small_pictures, qid):
    assert mat_of(http, qid) is None
    assert small_pictures.asked == []


def test_wikidata_down_gives_no_mat(http, registry, small_pictures):
    registry.failing = True

    assert mat_of(http, HUNTERS) is None


def test_a_malformed_item_is_refused(http):
    assert http.get("/api/registry/works/Nighthawks/mat").status_code == 400


def test_a_slow_copy_holds_nobody_up_and_its_mat_is_there_the_next_time(small_pictures, registry, store, outside_pictures):
    small_pictures.gate = threading.Event()
    kept = KeptAnswers.in_memory()
    works = RegistryWorkService(store, registry, kept=kept, wanted=NothingWanted(), profile=None)
    mats = PictureMatService(works, small_pictures, kept=kept, store=outside_pictures, within_seconds=0.05)

    assert mats.mat(HUNTERS) is None
    # Asked again while it is on its way, it is the same copy that is waited for.
    assert mats.mat(HUNTERS) is None
    small_pictures.gate.set()

    until = time.monotonic() + 30.0
    while (mat := mats.mat(HUNTERS)) is None and time.monotonic() < until:
        time.sleep(0.01)
    assert mat is not None
    assert small_pictures.asked == [FILE]


class TestWithNothingToAskCommonsWith:
    @pytest.fixture
    def small_pictures(self):
        return None

    def test_there_is_no_mat(self, http):
        assert mat_of(http, HUNTERS) is None
