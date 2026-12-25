"""Which subjects are a reason to go from one picture to another (`library/subjects.py`)."""

import pytest

from arrt.library.subjects import is_what_a_picture_is_of, telling_first


@pytest.mark.parametrize(
    ("name", "qid"),
    [
        # Genres, by item, by name and by the shape of one nobody measured.
        ("portrait", "Q134307"),
        ("still life", None),
        ("Landscape painting", "Q191163"),
        ("aviation art", "Q99999999"),
        # Too broad, in the plural and as a museum writes it too.
        ("landscape", "Q107425"),
        ("man", "Q8441"),
        ("Trees", None),
        ("Women", None),
        # Things in a picture.
        ("earring", None),
        ("bark", None),
        ("curtain", None),
        ("scarf", None),
    ],
)
def test_a_genre_a_broad_word_and_a_thing_in_a_picture_are_no_reason(name, qid):
    assert not is_what_a_picture_is_of(name, qid)


@pytest.mark.parametrize(
    "name", ["sunset", "winter", "Venice", "Judith", "Annunciation", "poplar", "John the Baptist", "cat", "Pablo Picasso"]
)
def test_what_a_picture_is_of_is(name):
    assert is_what_a_picture_is_of(name)


def test_the_subject_that_says_most_comes_first():
    subjects = ["poplar", "farmer", "Seine", "evening"]

    told = telling_first(subjects, title="Banks at Evening", name=str, rare=lambda one: {"poplar": 1}.get(one, 2))

    # What the title names; a name of its own; then the rarer; then the alphabet.
    assert told == ["evening", "Seine", "poplar", "farmer"]
