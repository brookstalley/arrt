"""One small copy of a registry's picture is fetched once, and nobody waits on another's (`small_copies.py`).

What is kept, and what is no picture, is `tests/integration/test_small_copies.py`. Here is
only what happens when several ask **at the same moment**, on threads that are seen to be
waiting before anything answers.
"""

import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

import pytest
from fakes import a_painting, as_jpeg

from arrt.library.registry import CommonsFile, RegistryUnavailable
from arrt.library.services import small_copies
from arrt.library.services.pictures import PictureStore
from arrt.library.services.small_copies import KeptSmallPictures

COPY = as_jpeg(a_painting())
#: Longer than any of this takes, and never waited out unless a test is failing.
SOON = 10.0


def a_file(name: str) -> CommonsFile:
    return CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{name}.jpg")


class Commons:
    """Commons, answering about each file when its gate is opened."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.answers: dict[str, bytes | Exception | None] = {}
        self.gates: dict[str, threading.Event] = {}

    def slow(self, name: str, answer: bytes | Exception | None = COPY) -> threading.Event:
        self.answers[a_file(name)] = answer
        self.gates[a_file(name)] = threading.Event()
        return self.gates[a_file(name)]

    def small_copy(self, image: CommonsFile) -> bytes | None:
        self.asked.append(image)
        if image in self.gates:
            assert self.gates[image].wait(SOON), "the gate was never opened"
        answer = self.answers.get(image, COPY)
        if isinstance(answer, Exception):
            raise answer
        return answer


def until(said: Callable[[], bool]) -> None:
    by = time.monotonic() + SOON
    while not said():
        assert time.monotonic() < by, "it never came to that"
        time.sleep(0.002)


@pytest.fixture
def commons() -> Commons:
    return Commons()


@pytest.fixture
def small(commons, tmp_path) -> KeptSmallPictures:
    return KeptSmallPictures(commons, PictureStore(tmp_path / "pictures", art_root=tmp_path, sources=None))


@pytest.fixture
def together(monkeypatch):
    """Call something on several threads at once, answering when every one of them is inside it."""
    inside = threading.Semaphore(0)
    was = small_copies.small_copy_address

    def seen(image):
        inside.release()
        return was(image)

    monkeypatch.setattr(small_copies, "small_copy_address", seen)
    with ThreadPoolExecutor(max_workers=8) as threads:

        def _together(ask, times: int) -> list[Future]:
            asked = [threads.submit(ask) for _ in range(times)]
            for _ in asked:
                assert inside.acquire(timeout=SOON)
            time.sleep(0.05)  # sleep: long enough for each to go on from there to what it waits for
            return asked

        yield _together


def test_many_who_ask_at_once_make_one_request_and_all_have_the_copy(small, commons, together):
    gate = commons.slow("elephants")

    asked = together(lambda: small.small_copy(a_file("elephants")), 5)
    assert not any(one.done() for one in asked)
    gate.set()

    assert [one.result(SOON) for one in asked] == [COPY] * 5
    assert commons.asked == [a_file("elephants")]


def test_nobody_waits_on_another_picture(small, commons, together):
    gate = commons.slow("elephants")
    (waiting,) = together(lambda: small.small_copy(a_file("elephants")), 1)

    (other,) = together(lambda: small.small_copy(a_file("swans")), 1)

    assert other.result(SOON) == COPY
    assert not waiting.done()
    gate.set()
    assert waiting.result(SOON) == COPY


def test_a_fetch_that_fails_lets_everybody_go_with_the_same_failure_and_is_asked_again(small, commons, together):
    down = RegistryUnavailable("Commons answered HTTP 503 for a picture.")
    gate = commons.slow("elephants", down)

    asked = together(lambda: small.small_copy(a_file("elephants")), 4)
    gate.set()

    assert [one.exception(SOON) for one in asked] == [down] * 4
    assert commons.asked == [a_file("elephants")]

    commons.answers[a_file("elephants")] = COPY
    assert small.small_copy(a_file("elephants")) == COPY
    assert commons.asked == [a_file("elephants")] * 2


def test_what_is_no_picture_is_told_to_everybody_from_one_request(small, commons, together):
    gate = commons.slow("elephants", b"not a picture")

    asked = together(lambda: small.small_copy(a_file("elephants")), 3)
    gate.set()

    assert [one.result(SOON) for one in asked] == [None] * 3
    assert commons.asked == [a_file("elephants")]


def test_one_kept_while_somebody_was_about_to_ask_is_not_fetched_again(small, commons, monkeypatch):
    """The last asker looks, finds nothing, and is overtaken: the copy is there by the time it is their turn."""
    looked = small._held
    first = [True]

    def overtaken(address):
        found = looked(address)
        if first:
            first.clear()
            small.small_copy(a_file("elephants"))
        return found

    monkeypatch.setattr(small, "_held", overtaken)

    assert small.small_copy(a_file("elephants")) is not None
    assert commons.asked == [a_file("elephants")]
