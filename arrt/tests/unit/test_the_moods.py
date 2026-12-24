"""What Ask's opening suggests saying: `static/core/moods.js`, made of what a household has and likes."""

from client_modules import NEEDS_NODE, answer

pytestmark = NEEDS_NODE

MODULE = "core/moods.js"

ARTISTS = [
    {"artist": {"name": "Joan Miró"}, "held": 1},
    {"artist": {"name": "Mark Rothko"}, "held": 9},
    {"artist": {"name": "Paul Klee"}, "held": 4},
]


def moods(**given: object) -> object:
    return answer(MODULE, "m.moods(given)", {"chance": 0, **given})


def test_the_suggestions_name_what_they_have_and_like():
    said = moods(
        artists=ARTISTS,
        movements=[{"qid": "Q1", "label": "Color Field", "works": 3}],
        affinities=[{"kind": "movement", "value": "Precisionism", "sentiment": "loves"}],
    )

    assert said == [
        "More like Mark Rothko, but quieter",
        "Who paints like Paul Klee?",
        "Something new for somebody who likes Precisionism",
        "Quiet interiors for a pale room",
    ]


def test_with_no_taste_recorded_a_movement_they_have_some_of_stands_in():
    said = moods(artists=ARTISTS, movements=[{"qid": "Q1", "label": "Color Field", "works": 3}])

    assert said[2] == "The best of Color Field that I do not have"


def test_nothing_is_suggested_from_what_they_turned_away_or_cannot_name():
    said = moods(
        artists=ARTISTS[:1],
        movements=[{"qid": "Q1", "label": "Q1", "works": 3}],
        affinities=[
            {"kind": "artist", "value": "Damien Hirst", "sentiment": "declines"},
            {"kind": "palette", "value": "Blue", "sentiment": "loves"},
        ],
    )

    assert said == ["More like Joan Miró, but quieter", "Quiet interiors for a pale room"]


def test_one_visit_differs_from_the_next():
    assert moods(artists=ARTISTS, chance=0.99)[0] == "More like Joan Miró, but quieter"


def test_an_empty_library_is_offered_what_it_always_was():
    assert moods(otherwise=["Winter landscapes from the 1500s"]) == ["Winter landscapes from the 1500s"]


def test_a_picture_nobody_is_named_for_still_starts_a_line():
    assert answer(MODULE, "m.moodLike(null)") == "Quiet interiors for a pale room"
