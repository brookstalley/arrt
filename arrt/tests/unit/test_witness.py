"""Finding the two pictures a comparison needs (`witness.py`): what is asked, how often, and what is left open."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fakes import FakePictures, FakeRegistry, NothingWanted, a_painting, as_jpeg

from arrt.library.forms import WorkForm
from arrt.library.registry import CommonsFile, ItemId, RegistryText, RegistryUnavailable, RegistryWork
from arrt.library.services import witness as module
from arrt.library.services.pictures import PictureStore
from arrt.library.services.registry_works import RegistryWorkService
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


def test_a_scan_is_compared_from_the_preview_already_kept(witness, pictures):
    stored = pictures.keep("artic", "https://museum.test/1", "https://museum.test/1/small")

    assert witness.shows(witness.of(ELEPHANTS), stored=stored) is True


def test_the_picture_is_read_once_however_many_ask(witness, commons):
    for _ in range(3):
        assert witness.of(ELEPHANTS).glance is not None

    assert commons.asked == [a_file("elephants")]


def test_a_picture_commons_would_not_give_is_left_a_minute_and_asked_for_again(witness, commons, clock):
    commons.copies[a_file("elephants")] = RegistryUnavailable("down")
    assert witness.of(ELEPHANTS) is None
    commons.copies[a_file("elephants")] = THE_WHOLE

    clock.at += timedelta(seconds=59)
    assert witness.of(ELEPHANTS) is None
    clock.at += timedelta(seconds=1)
    assert witness.of(ELEPHANTS).glance is not None
    assert len(commons.asked) == 2


@pytest.mark.parametrize("answer", [None, b"not a picture"], ids=["no picture there", "one nobody can read"])
def test_an_answer_that_is_no_picture_leaves_the_question_open(witness, commons, answer):
    commons.copies[a_file("elephants")] = answer

    assert witness.of(ELEPHANTS) is None


def test_the_least_recently_asked_for_picture_is_forgotten_past_the_bound(witness, registry, commons, monkeypatch):
    monkeypatch.setattr(module, "REMEMBERED", 2)
    for name in ("one", "two"):
        qid = ItemId({"one": "Q1", "two": "Q2"}[name])
        registry.works[qid] = replace(registry.works[ELEPHANTS], qid=qid, image=a_file(name))
        commons.copies[a_file(name)] = THE_WHOLE

    for qid in (ELEPHANTS, "Q1", ELEPHANTS, "Q2", ELEPHANTS, "Q1"):
        witness.of(qid)

    assert commons.asked == [a_file(name) for name in ("elephants", "one", "two", "one")]


def test_a_recorded_size_doubts_a_scan_though_there_is_no_picture_to_compare_with(witness, registry, pictures):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], image=None, height_cm=50.0, width_cm=200.0)
    stored = pictures.keep("artic", "https://museum.test/1", "https://museum.test/1/small")

    assert witness.shows(witness.of(ELEPHANTS), stored=stored) is False


def test_a_sculpture_s_size_is_not_its_photographs(witness, registry, pictures):
    registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], form=WorkForm.OBJECT, height_cm=200.0, width_cm=50.0)
    stored = pictures.keep("artic", "https://museum.test/1", "https://museum.test/1/small")

    assert witness.shows(witness.of(ELEPHANTS), stored=stored) is True


@pytest.mark.parametrize("qid", [None, "Q404"], ids=["no item", "an item Wikidata has not"])
def test_a_work_nobody_can_place_is_not_compared(witness, qid):
    assert witness.of(qid) is None


@pytest.mark.parametrize("stored", [None, "pictures/00/nothing.480.jpg"], ids=["none kept", "gone from disk"])
def test_a_scan_with_no_preview_is_not_compared(witness, stored):
    assert witness.shows(witness.of(ELEPHANTS), stored=stored) is None
