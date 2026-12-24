"""When a movement may be said of a work (`library/movements.py`)."""

import pytest

from arrt.library.movements import in_its_years, is_a_reason, of_a_work, parts_of
from arrt.library.registry import ItemId, RegistryText, RegistryTopicRef, TopicKind


def _ref(name, qid, works=0):
    return RegistryTopicRef(qid=ItemId(qid), label=RegistryText(name), kind=TopicKind.MOVEMENT, works=works)


IMPRESSIONISM, POST_IMPRESSIONISM = _ref("Impressionism", "Q40415"), _ref("Post-Impressionism", "Q166713")
EXPRESSIONISM, COLOR_FIELD = _ref("Expressionism", "Q80113"), _ref("Color Field", "Q1164982")
BAUHAUS, PRE_RAPHAELITE = _ref("Bauhaus", "Q124354"), _ref("Pre-Raphaelite Brotherhood", "Q184814")


def _named(refs):
    return [ref.label for ref in refs]


def test_a_works_own_movement_decides_and_its_makers_are_not_added():
    assert _named(of_a_work((POST_IMPRESSIONISM,), (_ref("Impressionism", "Q40415", 3),), made=(1888, 1888))) == [
        "Post-Impressionism"
    ]


@pytest.mark.parametrize(
    ("makers", "year", "said"),
    [
        # Waterhouse, as measured on 2026-12-24.
        ((("Pre-Raphaelite Brotherhood", "Q184814", 115), ("Impressionism", "Q40415", 0)), 1888, ["Pre-Raphaelite Brotherhood"]),
        # Gauguin.
        ((("Post-Impressionism", "Q166713", 16), ("Impressionism", "Q40415", 3)), 1897, ["Post-Impressionism"]),
        # Newman: two near enough alike are both theirs.
        (
            (("abstract expressionism", "Q177725", 3), ("Color Field", "Q1164982", 2)),
            1961,
            ["abstract expressionism", "Color Field"],
        ),
        # Klee in 1930, and Kandinsky ten years before there was a Bauhaus.
        ((("Expressionism", "Q80113", 1), ("Color Field", "Q1164982", 0)), 1930, ["Expressionism"]),
        ((("Expressionism", "Q80113", 6), ("Bauhaus", "Q124354", 4)), 1912, ["Expressionism"]),
    ],
)
def test_a_makers_movement_is_said_of_a_work_where_they_are_known_for_it_and_in_its_years(makers, year, said):
    assert _named(of_a_work((), tuple(_ref(*maker) for maker in makers), made=(year, year))) == said


def test_every_movement_of_a_maker_is_taken_at_its_word_where_none_of_their_works_says_any():
    assert _named(of_a_work((), (EXPRESSIONISM, COLOR_FIELD, BAUHAUS), made=(1930, 1930))) == ["Expressionism", "Bauhaus"]


def test_what_a_maker_was_known_for_later_does_not_silence_what_they_did_before():
    """Mondrian in 1908, of whose works seven are said to be De Stijl."""
    mondrian = (_ref("De Stijl", "Q207445", 7), _ref("Symbolism", "Q164800", 1))

    assert _named(of_a_work((), mondrian, made=(1908, 1908))) == ["Symbolism"]


@pytest.mark.parametrize(
    ("movement", "year", "may"),
    [
        ("Q124354", 1912, False),
        ("Q124354", 1919, True),
        ("Q124354", 1933, True),
        ("Q124354", 1934, False),
        # Not known: neither the work's year nor the movement's rules anything out.
        ("Q124354", None, True),
        ("Q999999999", 1200, True),
        # One that has not ended.
        ("Q203209", 2025, True),
    ],
)
def test_a_movement_holds_only_what_was_made_in_its_years(movement, year, may):
    assert in_its_years(movement, None if year is None else (year, year)) is may


def test_what_is_called_a_movement_and_says_nothing_is_no_reason():
    assert not is_a_reason("modern art", "Q38166")
    assert not is_a_reason("Abstract Art")
    assert is_a_reason("Impressionism", "Q40415")
    assert is_a_reason("ukiyo-e")


def test_what_is_said_of_a_part_of_a_movement_is_said_of_the_whole():
    """The registry has Magritte in Belgian surrealism and in no other."""
    magritte = (_ref("Belgian surrealism", "Q3505455", 102),)

    assert _named(of_a_work((), magritte, made=(1958, 1958))) == ["Belgian surrealism", "surrealism"]
    assert _named(of_a_work(magritte, (), made=(1958, 1958))) == ["Belgian surrealism", "surrealism"]
    # Once, where the registry says both.
    assert _named(of_a_work((*magritte, _ref("surrealism", "Q39427")), (), made=None)) == ["Belgian surrealism", "surrealism"]
    assert parts_of("Q39427") == ("Q3505455",)


def test_a_work_made_over_several_years_was_in_a_movement_if_any_of_them_were():
    assert in_its_years("Q124354", (1915, 1919))
    assert not in_its_years("Q124354", (1911, 1918))
