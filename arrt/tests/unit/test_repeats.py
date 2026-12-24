"""When two entries are one work (`library/repeats.py`): by its name, unless the name names nothing."""

import pytest

from arrt.library.repeats import names_nothing, one_entry_each, work_name


@pytest.mark.parametrize(
    "title",
    [
        "Untitled",
        "Untitled, 1952",
        "Untitled (1952)",
        "Sans titre",
        "Ohne Titel",
        "Sin título",
        "無題",
        "Composition",
        "Study",
        "Étude",
        "Self-Portrait",
        "Selbstporträt",
        "Портрет",
        "Portrait of a Man",
        "Head of a Young Woman",
        "Still Life",
        "The Landscape",
        "Пейзаж",
        "",
    ],
)
def test_a_title_that_says_only_what_kind_of_picture_it_is_names_nothing(title):
    assert names_nothing(title)
    assert work_name(title, "Mark Rothko") is None


@pytest.mark.parametrize(
    "title",
    [
        "Maman",
        "The Corsican Spider in His Web!",
        "Composition VIII",
        "Untitled No. 5",
        "Untitled (Black on Grey)",
        "Self-Portrait with Monkeys",
        "Study for Guernica",
        "Landschaft (Murnau)",
        "The Night Watch",
    ],
)
def test_a_title_with_a_word_or_a_number_of_its_own_names_a_work(title):
    assert not names_nothing(title)
    assert work_name(title, "Mark Rothko") is not None


def test_the_same_title_by_the_same_artist_is_one_work_however_it_is_catalogued():
    assert work_name("Maman", "Louise Bourgeois") == work_name("Maman (1999)", "Louise Bourgeois")
    assert work_name("The Persistence of Memory", "Salvador Dalí") == work_name("persistence of memory", "Salvador Dali")


def test_two_works_told_apart_only_in_brackets_stay_two():
    """The title key drops a bracket after a name, and "Landschaft" is not one."""
    assert work_name("Landschaft (Murnau)", "Wassily Kandinsky") != work_name("Landschaft (Kochel)", "Wassily Kandinsky")
    assert work_name("Untitled (Black on Grey)", "Mark Rothko") != work_name("Untitled (Yellow)", "Mark Rothko")


def test_the_same_title_by_another_artist_or_by_nobody_known_is_another_work():
    assert work_name("The Kiss", "Gustav Klimt") != work_name("The Kiss", "Edvard Munch")
    assert work_name("The Kiss", None) is None


def grouped(*works: tuple[str, str | None, str]) -> list[list[tuple[str, str | None, str]]]:
    return one_entry_each(works, title=lambda work: work[0], maker=lambda work: work[1], image=lambda work: work[2])


def test_casts_of_one_design_are_one_entry_where_its_first_stood():
    first, other, second = (
        ("Maman", "Louise Bourgeois", "a"),
        ("Spider", "Louise Bourgeois", "b"),
        ("Maman", "Louise Bourgeois", "c"),
    )

    assert grouped(first, other, second) == [[first, second], [other]]


def test_three_untitled_works_by_one_artist_are_three():
    works = [("Untitled", "Mark Rothko", image) for image in ("a", "b", "c")]

    assert grouped(*works) == [[work] for work in works]


@pytest.mark.parametrize("maker", ["Mark Rothko", None], ids=["a title that names nothing", "nobody known to have made it"])
def test_two_items_by_one_title_showing_one_photograph_are_one_entry(maker):
    first, second = ("Untitled" if maker else "The Farm", maker, "a"), ("untitled" if maker else "The farm", maker, "a")

    assert grouped(first, second) == [[first, second]]


def test_two_titles_on_one_photograph_are_two_works():
    """The panels of an altarpiece, each its own item, shown by the one photograph of the whole."""
    works = [("The Annunciation", "Fra Angelico", "a"), ("The Visitation", "Fra Angelico", "a"), ("Predella", None, "a")]

    assert grouped(*works) == [[work] for work in works]


def test_works_with_no_picture_and_no_name_are_never_taken_for_each_other():
    works = [("Untitled", "Mark Rothko", None), ("Untitled", "Mark Rothko", None)]

    assert grouped(*works) == [[works[0]], [works[1]]]
