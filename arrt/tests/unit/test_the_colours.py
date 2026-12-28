"""Which colour a work goes under and the order the colours come in (`core/colours.js`)."""

from client_modules import NEEDS_NODE, answer

from arrt.library.acquisition.palette import CHARACTER_NAMES, COLOUR_NAMES

pytestmark = NEEDS_NODE

MODULE = "core/colours.js"


def grouped(*palettes):
    given = [{"title": str(at), "palette": palette} for at, palette in enumerate(palettes)]
    return answer(MODULE, "m.byColour(given).map((g) => [g.words, g.works.map((w) => w.title).join(' ')])", given)


def test_a_work_goes_under_its_commonest_colour_once_in_the_order_of_the_wheel():
    assert grouped(["Black"], ["Blue", "Red"], ["Red"], ["White", "Blue"], ["Green"]) == [
        ["Red", "2"],
        ["Green", "4"],
        ["Blue", "1"],
        ["White", "3"],
        ["Black", "0"],
    ]


def test_every_colour_the_library_names_has_a_place_and_no_word_for_its_character_has():
    """The server's list is the authority: a colour added there and not here would leave its
    works among those nobody has named a colour in."""
    placed = grouped(*([colour] for colour in COLOUR_NAMES))
    assert {words for words, _ in placed} == set(COLOUR_NAMES)
    assert grouped(*([word] for word in CHARACTER_NAMES)) == [
        ["No colour noted", " ".join(map(str, range(len(CHARACTER_NAMES))))]
    ]


def test_a_word_for_the_kind_of_colour_is_not_a_colour():
    assert grouped(["Dark", "Vivid", "Red"], ["Dark"], [], None) == [["Red", "0"], ["No colour noted", "1 2 3"]]


def test_works_whose_second_colour_is_the_same_hang_together():
    assert grouped(["Blue", "White"], ["Blue", "Green"], ["Blue"], ["Blue", "White"], ["Blue", "Green"]) == [
        ["Blue", "2 1 4 0 3"]
    ]
