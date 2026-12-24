"""What a wall label says, from works that say more, less, or it differently.

`static/core/label.js` reads one set of facts from the three shapes of work the client
is handed, and quotes the opening of a museum's account of it. A sentence is cut where
one really ends: these passages are the ways a museum writes a full stop that ends
nothing. How a label is drawn is `tests/browser/test_the_room_and_its_label.py`'s.
"""

import json

import pytest
from client_modules import NEEDS_NODE, answer

from arrt.http.pages import STATIC_DIR

pytestmark = NEEDS_NODE


def opening(text: str | None, most: int = 2) -> str:
    return answer("core/label.js", "m.opening(given.text, given.most)", {"text": text, "most": most})


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("Painted in St. Louis in the spring. It was sold at once.", "Painted in St. Louis in the spring."),
        ("Made c. 1910 for a hotel. It hung in the bar.", "Made c. 1910 for a hotel."),
        ("J. M. W. Turner sailed that summer. He sketched daily.", "J. M. W. Turner sailed that summer."),
        ("Bought by the U.S. Navy. It was lost.", "Bought by the U.S. Navy."),
        ("“Is it finished?” she asked. It was not.", "“Is it finished?” she asked."),
        ("He called it “a failure.” Few agreed.", "He called it “a failure.”"),
        ("Nobody bought it! Then a dealer did.", "Nobody bought it!"),
        ("It measures 36 in. (91 cm) across. It is heavy.", "It measures 36 in. (91 cm) across."),
        ("See no. 5 and fig. 2 for studies. Both survive.", "See no. 5 and fig. 2 for studies."),
        ("The sitter (a friend. Probably) looks away. He is tired.", "The sitter (a friend. Probably) looks away."),
        ("Overview\n\nA diner at night. Four people sit in it.", "A diner at night."),
        ("One line with no stop at all", "One line with no stop at all"),
    ],
)  # fmt: skip
def test_a_sentence_is_cut_where_one_really_ends(text, first):
    assert opening(text, 1) == first


def test_two_sentences_are_quoted_while_they_are_short_together():
    assert opening("A diner at night. Four people sit in it. None speaks.") == "A diner at night. Four people sit in it."
    long = "It was painted over a single winter, " + "in one room after another, " * 8 + "and then put away."
    assert opening(f"A diner at night. {long} More.") == "A diner at night."


def test_a_passage_with_no_end_is_cut_at_a_word_and_shows_it():
    quoted = opening("light and shade " * 60)

    assert quoted.endswith("…")
    assert len(quoted) <= 421
    assert quoted[:-1].split()[-1] in {"light", "and", "shade"}


@pytest.mark.parametrize("nothing", [None, "", "   \n\n "])
def test_nothing_is_quoted_from_nothing(nothing):
    assert opening(nothing) == ""


def facts(work: dict) -> dict:
    return answer("core/label.js", "m.factsOf(given)", work)


def test_the_three_shapes_of_a_work_are_read_as_one():
    """The library's own, one only Wikidata knows, and one offered from beyond the collection."""
    hopper = {"name": "Edward Hopper", "artist_id": "a1", "born": 1882, "died": 1967, "nationality": "American"}
    held = facts({"title": "Nighthawks", "artist": hopper, "date_created": "1942"})
    known = facts({"qid": "Q1", "title": "Nighthawks", "creators": [{"name": "Edward Hopper", "qid": "Q2"}], "year": 1942})
    offered = facts({"title": "Nighthawks", "artist": "Edward Hopper", "year": 1942})

    for work in (held, known, offered):
        assert (work["title"], work["artist"], work["date"]) == ("Nighthawks", "Edward Hopper", "1942")
    assert held["life"] == "American, 1882–1967"


@pytest.mark.parametrize(
    ("born", "died", "life"),
    [(1937, None, "born 1937"), (None, 1650, "died 1650"), (None, None, None), (1882, 1967, "1882–1967")],
)
def test_half_a_life_is_said_as_the_half_it_is(born, died, life):
    assert facts({"title": "Study", "artist": {"name": "Somebody", "born": born, "died": died}})["life"] == life


def test_a_missing_fact_is_nothing_rather_than_a_word_for_it():
    known = facts({"artwork_id": "w1"})

    assert known.pop("title") == "Untitled"
    assert set(known.values()) == {None}


def test_a_size_is_in_the_household_s_units_or_as_the_museum_wrote_it():
    assert facts({"height_cm": 84.13, "width_cm": 152.4})["size"] == "84.1 × 152.4 cm", "before the units are known"
    assert facts({"dimensions": "84.1 × 152.4 cm (33 1/8 × 60 in.)"})["size"] == "84.1 × 152.4 cm"


def said(units: str | None, height: float | None, width: float | None, *, module: str = "core/units.js") -> object:
    """A size as a page says it once it has learnt `units`: the words, or from `core/label.js` the label's."""
    settings = [{"key": "motd", "value": "imperial"}, *([] if units is None else [{"key": "label_units", "value": units}])]
    learn = f"(await import({json.dumps((STATIC_DIR / "core" / "units.js").as_uri())})).learnUnits(given.settings)"
    words = "m.sizeWords(given.height_cm, given.width_cm)" if module == "core/units.js" else "m.factsOf(given).size"
    return answer(module, f"({learn}, {words})", {"settings": settings, "height_cm": height, "width_cm": width})


@pytest.mark.parametrize(
    ("units", "height", "width", "words"),
    [
        ("metric", 84.1, 152.4, "84.1 × 152.4 cm"),
        ("imperial", 84.1, 152.4, "33.1 × 60 in"),
        ("imperial", 117, None, "46.1 in high"),
        ("metric", None, 40, "40 cm wide"),
        ("metric", None, None, None),
        # A server that lists no such setting, and one whose value nobody here knows.
        (None, 84.1, 152.4, "84.1 × 152.4 cm"),
        ("cubits", 84.1, 152.4, "84.1 × 152.4 cm"),
    ],
)
def test_a_size_is_said_in_the_household_s_units(units, height, width, words):
    assert said(units, height, width) == words


@pytest.mark.parametrize(("units", "words"), [("metric", "84.1 × 152.4 cm"), ("imperial", "33.1 × 60 in")])
def test_the_label_says_it_in_the_same_ones(units, words):
    assert said(units, 84.1, 152.4, module="core/label.js") == words


def test_a_work_wikidata_has_no_title_for_says_so_and_is_not_called_by_its_item():
    assert facts({"qid": "Q138479510", "title": "Q138479510"})["title"] == "No English title (Q138479510)"
    assert facts({"qid": "Q1", "title": "Nighthawks"})["title"] == "Nighthawks"


def test_wikidatas_words_for_what_it_is_made_of_begin_as_a_label_does():
    assert facts({"qid": "Q1", "title": "Nighthawks", "media": ["canvas", "oil paint"]})["medium"] == "Canvas, oil paint"
    assert facts({"qid": "Q1", "title": "Nighthawks", "media": []})["medium"] is None
