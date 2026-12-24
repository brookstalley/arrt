"""Whether typed words name a work, and so which of many a search puts first."""

import pytest

from arrt.library.naming import best_known_first, names_somebody, names_the_work

MICHELANGELO = "Michelangelo"


@pytest.mark.parametrize(
    ("asked", "title", "maker"),
    [
        ("creation of adam", "The Creation of Adam", MICHELANGELO),
        ("The Creation of Adam", "Creation of Adam", None),
        ("las meninas", "Las Meninas", "Diego Velázquez"),
        ("creation of adam michelangelo", "The Creation of Adam", MICHELANGELO),
        ("michelangelo's creation of adam", "The Creation of Adam", MICHELANGELO),
        ("the last supper by leonardo da vinci", "The Last Supper", "Leonardo da Vinci"),
        ("dali persistence of memory", "The Persistence of Memory", "Salvador Dalí"),
        ("whaam", "Whaam!", "Roy Lichtenstein"),
    ],
)
def test_words_that_are_its_title_or_its_title_and_its_maker_name_a_work(asked, title, maker):
    assert names_the_work(asked, title=title, maker=maker)


@pytest.mark.parametrize(
    ("asked", "title", "maker"),
    [
        ("creation of adam", "Sistine Chapel of Football, after The Creation of Adam", "Santiago Barbeito"),
        ("the school of athens", "Cartoon of The School of Athens", "Raphael"),
        ("vermeer", "Girl with a Pearl Earring", "Johannes Vermeer"),
        ("creation of adam raphael", "The Creation of Adam", MICHELANGELO),
        ("creation of adam michelangelo", "The Creation of Adam", None),
        ("the", "The", None),
        ("", "Untitled", None),
        ("guernica", "", "Pablo Picasso"),
    ],
)
def test_words_that_are_only_in_a_title_or_name_somebody_else_do_not(asked, title, maker):
    assert not names_the_work(asked, title=title, maker=maker)


def _ranked(asked, *works):
    found = best_known_first(asked, works, title=lambda work: work[0], maker=lambda work: work[1], known=lambda work: work[2])
    return [work[0] for work, _named in found]


def test_the_work_the_words_name_is_before_one_better_known_that_only_holds_them():
    assert _ranked(
        "the kiss",
        ("V-J Day in Times Square", "Alfred Eisenstaedt", 40),
        ("The Kiss", "Francesco Hayez", 30),
        ("The Kiss", "Gustav Klimt", 60),
        ("The Kiss of Judas", "Giotto", 12),
    ) == ["The Kiss", "The Kiss", "V-J Day in Times Square", "The Kiss of Judas"]


def test_of_two_works_the_words_name_the_better_known_is_first():
    found = best_known_first(
        "the kiss",
        [("The Kiss", "Hayez", 30), ("The Kiss", "Klimt", 60)],
        title=lambda work: work[0],
        maker=lambda work: work[1],
        known=lambda work: work[2],
    )

    assert [(work[1], named) for work, named in found] == [("Klimt", True), ("Hayez", True)]


def _named(asked, *works):
    found = best_known_first(asked, works, title=lambda work: work[0], maker=lambda work: work[1], known=lambda work: work[2])
    return [work[0] for work, named in found if named], found[0][0][2]


def test_the_start_of_a_famous_title_means_it_before_a_namesake_nobody_wrote_of():
    """*The Great Wave* is what people call *The Great Wave off Kanagawa*, whoever else painted a great wave."""
    works = (
        ("The Great Wave", "Somebody", 0),
        ("The Great Wave, Sète", "Gustave Le Gray", 2),
        ("The Great Wave off Kanagawa", "Hokusai", 63),
    )

    assert _named("the great wave", *works) == (["The Great Wave off Kanagawa", "The Great Wave"], 63)


@pytest.mark.parametrize(
    "works",
    [
        pytest.param((("The Kiss", "Hayez", 1), ("The Kiss of Judas", "Giotto", 60)), id="a namesake with an article"),
        pytest.param((("Kiss", "Somebody", 0), ("The Kiss of Judas", "Giotto", 9)), id="a longer title few know"),
        pytest.param((("Kiss", "Somebody", 0), ("Kissing the War Goodbye", "Jorgensen", 60)), id="a word that only begins alike"),
        pytest.param((("Kiss", "Somebody", 0), ("After the Kiss", "Alma-Tadema", 60)), id="the words further in"),
    ],
)
def test_a_longer_title_is_not_meant_otherwise(works):
    named, _first = _named("the kiss", *works)

    assert named == [works[0][0]]


def test_somebody_s_name_brings_what_they_are_known_for_and_not_a_picture_called_after_them():
    """A search for *Vermeer* is for his pictures: a drawing somebody called *Vermeer* is not the first of them."""
    assert _ranked(
        "vermeer",
        ("Vermeer", "A Draughtsman", 0),
        ("The Milkmaid", "Johannes Vermeer", 40),
        ("Girl with a Pearl Earring", "Johannes Vermeer", 70),
    ) == ["Girl with a Pearl Earring", "The Milkmaid", "Vermeer"]


def test_works_known_alike_keep_the_order_they_came_in():
    assert _ranked("adam", ("Adam and Eve", None, 3), ("Old Adam", None, 3), ("Adam's Dream", None, 3)) == [
        "Adam and Eve",
        "Old Adam",
        "Adam's Dream",
    ]


@pytest.mark.parametrize(
    ("asked", "somebody"), [("vermeer", True), ("Johannes VERMEER", True), ("vermeer milkmaid", False), ("", False)]
)
def test_words_name_somebody_when_every_one_is_in_one_maker_s_name(asked, somebody):
    assert names_somebody(asked, [None, "Pieter de Hooch", "Johannes Vermeer"]) is somebody
