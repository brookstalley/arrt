"""The words for a reason: `static/core/reasons.js`, the one place they are written."""

import pytest
from client_modules import NEEDS_NODE, answer

pytestmark = NEEDS_NODE

MODULE = "core/reasons.js"


@pytest.mark.parametrize(
    ("kind", "value", "words"),
    [
        ("artist", "Paul Klee", "Also by Paul Klee"),
        ("movement", "Bauhaus", "Also Bauhaus"),
        ("subject", "winter", "Same subject: winter"),
        ("palette", "Blue", "In the same blue"),
        ("palette", "Orange and Yellow", "In the same orange and yellow"),
        ("palette", "Vivid", "Just as vivid"),
        ("palette", "Blue and Vivid", "In the same blue"),
        ("palette", "Dark and Muted", "Just as dark and muted"),
        ("year", "1931", "From the same few years: 1931"),
        ("medium", "Oil on canvas", "Also oil on canvas"),
        ("surprise", None, "Something else entirely"),
        ("chance", None, "One of yours, by chance"),
        ("oldest", None, "Nothing you have is older"),
        ("largest", "210 × 180 cm", "Nothing you have is larger: 210 × 180 cm"),
        ("smallest", "9 × 7 cm", "Nothing you have is smaller: 9 × 7 cm"),
    ],
)
def test_a_reason_in_words(kind: str, value: str | None, words: str) -> None:
    assert answer(MODULE, "m.reasonWords(given)", {"kind": kind, "value": value}) == words


@pytest.mark.parametrize(
    ("kind", "value", "words"),
    [
        ("artist", "Paul Klee", "You have work by Paul Klee"),
        ("movement", "Bauhaus", "You have some Bauhaus"),
        ("subject", "winter", "You have others of this subject: winter"),
        ("medium", "Oil on canvas", "You have others in oil on canvas"),
        ("palette", "Blue", "In the same blue"),
    ],
)
def test_beside_the_whole_collection_it_speaks_of_what_they_have(kind: str, value: str, words: str) -> None:
    assert answer(MODULE, "m.reasonWords(given, { against: 'collection' })", {"kind": kind, "value": value}) == words


def test_a_work_that_came_today_came_today() -> None:
    """The day it is read on, however long that date is written; the day before has its date."""
    ago = "(days) => new Date(Date.now() - days * 86400000).toISOString()"

    today, yesterday = answer(MODULE, f"[0, 1].map({ago}).map((value) => m.reasonWords({{ kind: 'new', value }}))")

    assert today == "It came today"
    assert yesterday.startswith("It came on ")


def test_a_reason_with_no_words_is_passed_over_for_one_that_has_them() -> None:
    reasons = [{"kind": "not-yet-invented", "value": "x"}, {"kind": "year", "value": "1931"}]

    assert answer(MODULE, "m.firstReason(given)", reasons) == "From the same few years: 1931"


@pytest.mark.parametrize("reasons", [None, [], [{"kind": "not-yet-invented", "value": "x"}]])
def test_no_reason_is_said_where_there_is_none(reasons: object) -> None:
    assert answer(MODULE, "m.firstReason(given)", reasons) is None
