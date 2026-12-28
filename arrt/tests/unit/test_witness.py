"""Finding the two pictures a comparison needs (`witness.py`): what is asked, how often, and what is left open."""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fakes import FakePictures, FakeRegistry, NothingWanted, a_detail, a_painting, as_jpeg

from arrt.library.forms import WorkForm
from arrt.library.registry import CommonsFile, ItemId, RegistryText, RegistryUnavailable, RegistryWork
from arrt.library.services import witness as module
from arrt.library.services.likeness import Why
from arrt.library.services.pictures import PictureStore
from arrt.library.services.registry_works import RegistryWorkService
from arrt.library.services.small_copies import KeptSmallPictures
from arrt.library.services.witness import PictureWitness
from arrt.persistence.kept import KeptAnswers

ELEPHANTS = ItemId("Q1003")
THE_WHOLE = as_jpeg(a_painting())


def a_file(name: str) -> CommonsFile:
    return CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{name}.jpg")


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def commons() -> FakePictures:
    return FakePictures({a_file("elephants"): THE_WHOLE})


@pytest.fixture
def registry() -> FakeRegistry:
    work = RegistryWork(qid=ELEPHANTS, title=RegistryText("The Elephants"), sitelinks=1, image=a_file("elephants"))
    return FakeRegistry(works={ELEPHANTS: work})


@pytest.fixture
def pictures(tmp_path, clock) -> PictureStore:
    class Previews:
        def fetch_preview(self, _provider: str, _url: str) -> bytes:
            return THE_WHOLE

    return PictureStore(tmp_path / "pictures", art_root=tmp_path, sources=Previews(), now=clock)


@pytest.fixture
def witness(store, registry, commons, pictures, clock, settings) -> PictureWitness:
    works = RegistryWorkService(
        store, registry, kept=KeptAnswers.in_memory(), wanted=NothingWanted(), profile=settings.quality_profile
    )
    return PictureWitness(works, commons, pictures, now=clock)


SCAN = "https://museum.test/1"


@pytest.fixture
def stored(pictures) -> str:
    """A scan's small copy, already kept for review: the whole of *The Elephants*."""
    return pictures.keep("artic", SCAN, f"{SCAN}/small")


@pytest.fixture
def said(witness, caplog):
    """What the witness says of the scan, held to the one line it logs about it."""
    caplog.set_level(logging.INFO)

    def _said(stored: str | None, *, qid: str | None = ELEPHANTS, **how) -> tuple[bool | None, Why]:
        caplog.clear()
        answer = witness.compare(witness.of(qid), scan=SCAN, stored=stored, **how)
        (line,) = [record for record in caplog.records if getattr(record, "event", None) == "likeness.compared"]
        assert (line.qid, line.image_url, line.shows_picture, line.reason) == (qid, SCAN, answer.shows, answer.why)
        laid = answer.laid
        assert (line.alike, line.stretch) == ((None, None) if laid is None else (round(laid.alike, 3), round(laid.stretch, 3)))
        return answer.shows, answer.why

    return _said


def test_a_scan_is_compared_from_the_preview_already_kept(said, stored):
    assert said(stored) == (True, Why.LIES_OVER)


def test_the_picture_is_read_once_however_many_ask(witness, commons):
    for _ in range(3):
        assert witness.of(ELEPHANTS).pictured.glance is not None

    assert commons.asked == [a_file("elephants")]


def test_a_picture_still_on_its_way_keeps_nobody_from_another(witness, registry, commons):
    """Commons is slow about one work: another's scans, and one whose picture is already here, are compared meanwhile."""
    for name, qid in (("swans", ItemId("Q1")), ("tigers", ItemId("Q2"))):
        registry.works[qid] = replace(registry.works[ELEPHANTS], qid=qid, image=a_file(name))
        commons.copies[a_file(name)] = THE_WHOLE
    assert witness.of("Q2").pictured.glance is not None
    slow, asked = threading.Event(), threading.Event()
    at_once = commons.small_copy

    def small_copy(image):
        if image == a_file("elephants"):
            asked.set()
            assert slow.wait(10.0)
        return at_once(image)

    commons.small_copy = small_copy
    with ThreadPoolExecutor(max_workers=3) as threads:
        try:
            waiting = threads.submit(witness.of, ELEPHANTS)
            assert asked.wait(10.0)
            others = [threads.submit(witness.of, qid) for qid in ("Q1", "Q2")]
            assert all(other.result(5.0).pictured.glance is not None for other in others)
            assert not waiting.done()
        finally:
            slow.set()
        assert waiting.result(10.0).pictured.glance is not None


def test_a_picture_commons_would_not_give_is_left_a_minute_and_asked_for_again(witness, commons, clock):
    commons.copies[a_file("elephants")] = RegistryUnavailable("down")
    assert witness.of(ELEPHANTS).pictured.says_something is False
    commons.copies[a_file("elephants")] = THE_WHOLE

    clock.at += timedelta(seconds=59)
    assert witness.of(ELEPHANTS).pictured.says_something is False
    assert witness.of(ELEPHANTS).pictured.without is Why.COMMONS_SILENT
    clock.at += timedelta(seconds=1)
    assert witness.of(ELEPHANTS).pictured.glance is not None
    assert len(commons.asked) == 2


@pytest.mark.parametrize("answer", [None, b"not a picture"], ids=["no picture there", "one nobody can read"])
def test_an_answer_that_is_no_picture_leaves_the_question_open(said, stored, commons, answer):
    commons.copies[a_file("elephants")] = answer

    assert said(stored) == (None, Why.PICTURE_UNREADABLE)
    assert said(stored) == (None, Why.PICTURE_UNREADABLE), "and is remembered as that"


@pytest.mark.parametrize(
    "vast", [b"P5 9000 9000 255 ", as_jpeg(a_painting())[:2000]], ids=["too large to open", "one the store would not keep"]
)
def test_a_copy_the_store_turned_away_leaves_the_question_open(store, registry, commons, pictures, clock, settings, stored, vast):
    """As the server is wired: the copies are kept, and what is not kept is not compared with."""
    commons.copies[a_file("elephants")] = vast
    works = RegistryWorkService(
        store, registry, kept=KeptAnswers.in_memory(), wanted=NothingWanted(), profile=settings.quality_profile
    )
    witness = PictureWitness(works, KeptSmallPictures(commons, pictures), pictures, now=clock)

    assert witness.compare(witness.of(ELEPHANTS), scan=SCAN, stored=stored).why is Why.PICTURE_UNREADABLE


def test_while_commons_does_not_answer_a_scan_says_that_it_did_not_and_commons_is_named_once(said, stored, commons, caplog):
    commons.copies[a_file("elephants")] = RegistryUnavailable("Commons answered HTTP 429 for a picture.")

    assert said(stored) == (None, Why.COMMONS_SILENT)
    (told,) = [record for record in caplog.records if getattr(record, "event", None) == "likeness.no_reference"]
    assert "HTTP 429" in told.getMessage()
    assert said(stored) == (None, Why.COMMONS_SILENT)
    assert not [record for record in caplog.records if getattr(record, "event", None) == "likeness.no_reference"]


def test_while_wikidata_does_not_answer_a_scan_says_that_it_did_not(said, stored, registry):
    registry.failing = True

    assert said(stored) == (None, Why.WIKIDATA_SILENT)


def test_a_detail_says_how_near_it_came(said, pictures):
    detail = pictures.relative(pictures.put("artic", "https://museum.test/2", as_jpeg(a_detail(a_painting()))))

    assert said(detail) == (False, Why.UNLIKE)


def test_a_size_that_disagrees_with_the_picture_leaves_the_question_open(said, stored, registry):
    """Its sides are swapped on Wikidata: the whole of it is not called something else, and nor is anything taken."""
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], height_cm=90.0, width_cm=70.0)

    assert said(stored) == (None, Why.SIZE_AT_ODDS)


def test_a_size_no_work_can_have_is_not_believed_and_the_picture_is(said, stored, registry):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], height_cm=2943.0, width_cm=14.0)

    assert said(stored) == (True, Why.LIES_OVER)


def test_the_least_recently_asked_for_picture_is_forgotten_past_the_bound(witness, registry, commons, monkeypatch):
    monkeypatch.setattr(module, "REMEMBERED", 2)
    for name in ("one", "two"):
        qid = ItemId({"one": "Q1", "two": "Q2"}[name])
        registry.works[qid] = replace(registry.works[ELEPHANTS], qid=qid, image=a_file(name))
        commons.copies[a_file(name)] = THE_WHOLE

    for qid in (ELEPHANTS, "Q1", ELEPHANTS, "Q2", ELEPHANTS, "Q1"):
        witness.of(qid)

    assert commons.asked == [a_file(name) for name in ("elephants", "one", "two", "one")]


def test_a_recorded_size_doubts_a_scan_though_there_is_no_picture_to_compare_with(said, stored, registry):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], image=None, height_cm=50.0, width_cm=200.0)

    assert said(stored) == (False, Why.OUT_OF_SHAPE)


def test_a_recorded_size_doubts_no_scan_until_commons_gives_the_picture_it_is_checked_against(
    said, stored, registry, commons, clock
):
    """Its sides are swapped on Wikidata, and the picture that would show it cannot be fetched just now."""
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], height_cm=200.0, width_cm=50.0)
    commons.copies[a_file("elephants")] = RegistryUnavailable("Commons answered HTTP 429 for a picture.")

    assert said(stored) == (None, Why.COMMONS_SILENT)

    commons.copies[a_file("elephants")] = THE_WHOLE
    clock.at += module.REFUSED_FOR
    assert said(stored) == (None, Why.SIZE_AT_ODDS)


def test_a_sculpture_s_size_is_not_its_photographs(said, stored, registry):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], form=WorkForm.OBJECT, height_cm=200.0, width_cm=50.0)

    assert said(stored) == (True, Why.LIES_OVER)


@pytest.mark.parametrize("qid", [None, "Q404"], ids=["no item", "an item Wikidata has not"])
def test_a_work_nobody_can_place_is_not_compared(said, stored, qid):
    assert said(stored, qid=qid) == (None, Why.NO_PICTURE)


def test_a_work_wikidata_names_no_picture_of_is_not_compared(said, stored, registry):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], image=None)

    assert said(stored) == (None, Why.NO_PICTURE)


def test_a_scan_is_not_vouched_for_by_a_picture_that_may_not_be_of_the_work(said, stored, registry, commons):
    """Wikidata's picture is of a mural made after it: a photograph of that mural would lie over it perfectly."""
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], image_doubted=True)

    assert said(stored) == (None, Why.PICTURE_DOUBTED)
    assert not commons.asked


def test_a_picture_commons_would_not_say_anything_of_vouches_for_nothing_this_time(said, stored, registry, commons):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], image_doubted=None, height_cm=50.0, width_cm=200.0)

    # Its size is not used either: it is the picture that would show the size to be another's.
    assert said(stored) == (None, Why.COMMONS_SILENT)
    assert not commons.asked


def test_a_scan_is_not_left_by_an_answer_kept_from_when_commons_said_nothing(said, witness, registry, stored):
    """The page may have asked a moment ago; what is decided now is decided by asking again, and a look decides nothing."""
    answer = registry.works[ELEPHANTS]
    registry.works[ELEPHANTS] = replace(answer, image_doubted=None)
    witness.of(ELEPHANTS)
    registry.works[ELEPHANTS] = answer
    asked = registry.works_asked.count(ELEPHANTS)

    assert witness.of(ELEPHANTS).pictured.without is Why.COMMONS_SILENT
    assert registry.works_asked.count(ELEPHANTS) == asked, "a look asks every few seconds"

    assert witness.of(ELEPHANTS, to_judge=True).pictured.says_something
    assert witness.of(ELEPHANTS, to_judge=True).pictured.says_something
    assert registry.works_asked.count(ELEPHANTS) == asked + 1, "and an answer with nothing missing is not asked for again"


def test_the_works_own_size_still_doubts_a_scan_where_its_picture_is_doubted(said, stored, registry):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], image_doubted=True, height_cm=50.0, width_cm=200.0)

    assert said(stored) == (False, Why.OUT_OF_SHAPE)


@pytest.mark.parametrize("stored", [None, "pictures/00/nothing.480.jpg"], ids=["none kept", "gone from disk"])
def test_a_scan_with_no_preview_is_not_compared(said, stored):
    assert said(stored) == (None, Why.NO_PREVIEW)
    assert said(stored, unkept=Why.OUT_OF_TIME) == (None, Why.OUT_OF_TIME), "or for the reason its asker gives"


def test_a_scan_whose_preview_cannot_be_read_is_not_compared(said, stored, pictures):
    pictures.find(stored, max_edge=480).write_bytes(b"not a picture")

    assert said(stored) == (None, Why.PREVIEW_UNREADABLE)
