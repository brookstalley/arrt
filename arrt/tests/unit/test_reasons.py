"""The order a date deals, and what sharing a thing is worth (`library/reasons.py`)."""

from dataclasses import dataclass

import pytest

from arrt.library.reasons import chance, rarity, shuffled, spread

WORKS = [f"work-{number}" for number in range(40)]


def test_the_same_seed_deals_the_same_order_whatever_order_it_is_given():
    assert shuffled(WORKS, seed="2026-12-23") == shuffled(reversed(WORKS), seed="2026-12-23")
    assert sorted(shuffled(WORKS, seed="2026-12-23")) == sorted(WORKS)


def test_another_seed_deals_another_order():
    firsts = {shuffled(WORKS, seed=f"day {day}")[0] for day in range(60)}

    # One of forty chosen sixty times: a seed that did not matter would give one, and a poor mix a few.
    assert len(firsts) > 20


def test_a_work_added_or_taken_away_leaves_the_others_in_their_order():
    """What keeps today's page still when a work is accepted at noon."""
    before = shuffled(WORKS, seed="today")
    fewer = [work for work in WORKS if work != before[3]]

    assert shuffled(fewer, seed="today") == [work for work in before if work != before[3]]


def test_a_chance_is_the_same_number_in_every_process():
    """Pinned as a number: Python's own `hash` of a string differs in each process, and passes every test within one."""
    assert chance("2026-12-23 lead", "work-1") == pytest.approx(0.5359088155321443, abs=1e-12)


def test_a_thing_few_share_says_more_than_one_many_do():
    assert rarity(2, 1000) > rarity(20, 1000) > rarity(400, 1000) > 0
    assert rarity(1, 1) == 1.0


@dataclass(frozen=True)
class _Thread:
    kind: str
    place: int


def test_no_two_neighbours_are_alike_while_that_can_be_helped():
    threads = [*(_Thread("decade", place) for place in range(4)), *(_Thread("subject", place) for place in range(3))]

    placed = spread(threads, "kind")

    assert [each.kind for each in placed] == ["decade", "subject"] * 3 + ["decade"]
    assert [each.place for each in placed if each.kind == "decade"] == [0, 1, 2, 3]


def test_a_kind_with_too_many_to_part_comes_together_only_at_the_end():
    placed = spread([_Thread("decade", 0), _Thread("decade", 1), _Thread("decade", 2), _Thread("subject", 0)], "kind")

    assert [each.kind for each in placed] == ["decade", "subject", "decade", "decade"]
