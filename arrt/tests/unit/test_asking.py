"""Several questions at once and what answers by a deadline (`library/services/asking.py`).

Every wait here is on an event the test sets, never on a length of time: a
question is late because the test has not let it answer.
"""

import threading
import time
from collections.abc import Callable

import pytest

from arrt.library.services.asking import Asker

#: Long enough that only a hang reaches it.
_PATIENCE = 30.0


def _soon() -> float:
    return time.monotonic() + _PATIENCE


@pytest.fixture
def asker():
    return Asker[str, str](name="test", at_once=2, waiting=1)


def _answering(word: str) -> Callable[[], str]:
    return lambda: word


def _held_back(until: threading.Event, word: str, started: threading.Event | None = None) -> Callable[[], str]:
    def answer() -> str:
        if started is not None:
            started.set()
        assert until.wait(_PATIENCE)
        return word

    return answer


def _failing() -> str:
    raise OSError("the registry hung up")


def test_every_question_answered_in_time_is_a_whole_answer(asker):
    answers = asker.ask({"a": _answering("one"), "b": _answering("two")}, until=_soon())

    assert (dict(answers.found), answers.complete) == ({"a": "one", "b": "two"}, True)


def test_a_late_question_costs_only_its_own_answer_and_says_the_answer_is_not_whole(asker):
    let_go = threading.Event()
    try:
        # "a" is answered before the deadline is set, so its being there does not hang on how fast the machine is.
        asker.ask({"a": _answering("one")}, until=_soon())
        answers = asker.ask({"late": _held_back(let_go, "two")}, until=time.monotonic())
    finally:
        let_go.set()

    assert (dict(answers.found), answers.complete) == ({}, False)


def test_a_question_that_failed_leaves_the_others_and_says_so(asker, caplog):
    answers = asker.ask({"a": _answering("one"), "broken": _failing}, until=_soon())

    assert (dict(answers.found), answers.complete) == ({"a": "one"}, False)
    assert any("broken" in record.getMessage() for record in caplog.records)


def test_two_askers_of_one_question_share_its_answer(asker):
    let_go, started = threading.Event(), threading.Event()
    asked: list[str] = []

    def once() -> str:
        asked.append("asked")
        return _held_back(let_go, "one", started)()

    def release() -> str:
        let_go.set()
        return "two"

    asker.ask({"a": once}, until=time.monotonic())
    assert started.wait(_PATIENCE)
    # Questions are taken up in order, so by the time the second lets the first go, this asker has joined it.
    answers = asker.ask({"a": once, "b": release}, until=_soon())

    assert dict(answers.found) == {"a": "one", "b": "two"}
    assert asked == ["asked"]


def test_a_question_is_asked_again_once_it_has_answered(asker):
    """Keeping an answer is the asked service's: this holds only what is under way."""
    assert asker.ask({"a": _answering("one")}, until=_soon()).found["a"] == "one"
    assert asker.ask({"a": _answering("another")}, until=_soon()).found["a"] == "another"


def test_past_what_may_stand_in_line_a_question_is_not_asked_at_all(asker):
    """Two asked and one waiting is all this one takes: someone walking quickly leaves no queue behind them."""
    let_go = threading.Event()
    refused: list[str] = []
    try:
        asker.ask({key: _held_back(let_go, key) for key in ("a", "b", "c")}, until=time.monotonic())
        answers = asker.ask({"d": lambda: refused.append("asked") or "four"}, until=_soon())
    finally:
        let_go.set()

    assert (dict(answers.found), answers.complete, refused) == ({}, False, [])


def test_no_more_are_asked_together_than_may_be(asker):
    let_go = threading.Event()
    together, most, lock = 0, 0, threading.Lock()
    both = threading.Event()

    def counted() -> str:
        nonlocal together, most
        with lock:
            together += 1
            most = max(most, together)
            if together == 2:
                both.set()
        assert let_go.wait(_PATIENCE)
        with lock:
            together -= 1
        return "one"

    asker.ask(dict.fromkeys(("a", "b", "c"), counted), until=time.monotonic())
    assert both.wait(_PATIENCE)
    let_go.set()
    answers = asker.ask(dict.fromkeys(("a", "b", "c"), counted), until=_soon())

    assert answers.complete
    assert most == 2
