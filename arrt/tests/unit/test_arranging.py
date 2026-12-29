"""The order a theme keeps itself in, worked out from plain facts (`programming/arranging.py`)."""

import pytest

from arrt.library.facade import OrderingFacts
from arrt.persistence.records import ArrangedBy
from arrt.programming.arranging import arranged, parse_placings
from arrt.services.errors import ServiceError


def fact(title: str, year: int | None = None, *, schools: tuple[str, ...] = (), subjects: tuple[str, ...] = ()) -> OrderingFacts:
    return OrderingFacts(title=title, year=year, schools=schools, subjects=subjects)


def groups(arrangement) -> list[tuple[str | None, list[str]]]:
    return [(group.name, list(group.work_ids)) for group in arrangement.groups]


class TestByYear:
    def test_works_stand_by_year_then_title_and_the_undated_last(self):
        facts = {"a": fact("Zebra", 1900), "b": fact("Apple", 1900), "c": fact("Undated"), "d": fact("Early", -100)}

        found = arranged(facts, ArrangedBy.YEAR, {})

        assert found.order == ("d", "b", "a", "c")
        assert found.undated == ("c",)
        assert found.unplaced == (), "an order by year has no groups, so nothing is unplaced"
        assert (found.groups[0].first_year, found.groups[0].last_year) == (-100, 1900)

    def test_schools_and_placings_make_no_difference(self):
        facts = {"a": fact("A", 1950, schools=("Pop art",)), "b": fact("B", 1900)}

        assert arranged(facts, ArrangedBy.YEAR, {"a": "Night"}).order == ("b", "a")

    def test_an_empty_collection_has_no_groups(self):
        assert arranged({}, ArrangedBy.YEAR, {}).order == ()


class TestBySchool:
    def test_groups_follow_their_middle_year_not_their_first(self):
        """Cubism's first work is the earliest of all, and its middle one is later than Impressionism's."""
        facts = {
            "c1": fact("C1", 1870, schools=("Cubism",)),
            "c2": fact("C2", 1912, schools=("Cubism",)),
            "c3": fact("C3", 1914, schools=("Cubism",)),
            "i1": fact("I1", 1880, schools=("Impressionism",)),
        }

        assert groups(arranged(facts, ArrangedBy.SCHOOL, {})) == [("Impressionism", ["i1"]), ("Cubism", ["c1", "c2", "c3"])]

    def test_a_work_in_two_schools_goes_to_the_one_most_works_share(self):
        facts = {
            "a": fact("A", 1930, schools=("Dada", "Surrealism")),
            "b": fact("B", 1931, schools=("Surrealism",)),
        }

        assert groups(arranged(facts, ArrangedBy.SCHOOL, {})) == [("Surrealism", ["a", "b"])]

    @pytest.mark.parametrize("schools", [("Dada", "Cubism"), ("Cubism", "Dada")])
    def test_a_tie_between_schools_is_alphabetical_however_they_were_recorded(self, schools):
        assert groups(arranged({"a": fact("A", schools=schools)}, ArrangedBy.SCHOOL, {})) == [("Cubism", ["a"])]

    def test_a_recorded_school_wins_over_asks_placing_which_fills_only_a_gap(self):
        facts = {"a": fact("A", 1930, schools=("Surrealism",)), "b": fact("B", 1960)}

        found = arranged(facts, ArrangedBy.SCHOOL, {"a": "Pop art", "b": "Pop art"})

        assert groups(found) == [("Surrealism", ["a"]), ("Pop art", ["b"])]
        assert [group.placed for group in found.groups] == [frozenset(), frozenset({"b"})]

    def test_a_placing_joins_the_recorded_school_whatever_its_case(self):
        facts = {"a": fact("A", 1930, schools=("surrealism",)), "b": fact("B", 1935)}

        found = arranged(facts, ArrangedBy.SCHOOL, {"b": "Surrealism"})

        assert groups(found) == [("Surrealism", ["a", "b"])]
        assert found.groups[0].placed == {"b"}

    def test_groups_with_no_years_follow_the_dated_and_the_unplaced_follow_all(self):
        facts = {
            "none": fact("None", 1500),
            "undated": fact("Undated", schools=("Abstract",)),
            "dated": fact("Dated", 1950, schools=("Pop art",)),
        }

        found = arranged(facts, ArrangedBy.SCHOOL, {})

        assert groups(found) == [("Pop art", ["dated"]), ("Abstract", ["undated"]), (None, ["none"])]
        assert found.unplaced == ("none",)


class TestBySubject:
    def test_asks_placing_wins_over_the_recorded_subject(self):
        facts = {"a": fact("A", 1900, subjects=("sea",)), "b": fact("B", 1901, subjects=("sea",))}

        found = arranged(facts, ArrangedBy.SUBJECT, {"a": "Night"})

        assert ("Night", ["a"]) in groups(found)
        assert found.order == ("a", "b")

    def test_a_subject_only_one_work_has_is_no_group(self):
        facts = {
            "a": fact("A", 1900, subjects=("sea",)),
            "b": fact("B", 1901, subjects=("sea",)),
            "c": fact("C", 1902, subjects=("teapot",)),
        }

        assert groups(arranged(facts, ArrangedBy.SUBJECT, {})) == [("Sea", ["a", "b"]), (None, ["c"])]

    def test_a_recorded_subject_joins_a_group_ask_named(self):
        """Works accepted after the theme was made join a group Ask named, where their own record says it."""
        facts = {"a": fact("A", 1900), "new": fact("New", 1901, subjects=("night",))}

        assert groups(arranged(facts, ArrangedBy.SUBJECT, {"a": "Night"})) == [("Night", ["a", "new"])]


def test_the_order_does_not_depend_on_how_the_facts_arrive():
    facts = {f"w{index}": fact("Same", 1900, schools=("Cubism", "Dada")) for index in range(5)}

    forward = arranged(facts, ArrangedBy.SCHOOL, {})
    backward = arranged(dict(reversed(facts.items())), ArrangedBy.SCHOOL, {})

    assert forward == backward


class TestPlacings:
    def test_a_line_names_a_group_and_its_works(self):
        assert parse_placings(["Night: a, b,", "At sea: the storm: c"], ()) == {
            "a": "Night",
            "b": "Night",
            "c": "At sea: the storm",
        }

    def test_the_same_group_may_be_said_twice(self):
        assert parse_placings(["Night: a", "night: a, b"], ()) == {"a": "night", "b": "night"}

    @pytest.mark.parametrize(
        ("lines", "said"),
        [
            (["Night a"], "places no work"),
            ([": a"], "placings"),
            (["Night: a", "Day: a"], "placed in both 'Night' and 'Day'"),
            ([f"{'n' * 61}: a"], "at most 60 characters"),
        ],
    )
    def test_a_line_that_says_nothing_clear_is_refused(self, lines, said):
        with pytest.raises(ServiceError, match=said):
            parse_placings(lines, ())
