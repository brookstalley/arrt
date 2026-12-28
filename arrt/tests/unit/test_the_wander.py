"""Which pictures lead on from one, and the walk they make: `static/core/wander.js`.

Held under node because it is plain values in and out. What a person sees of it is
in `tests/browser/test_wandering.py`.
"""

from typing import Any

import pytest
from client_modules import NEEDS_NODE, answer

pytestmark = NEEDS_NODE

MODULE = "core/wander.js"

CENTRE = {"artwork_id": "centre", "title": "Centre", "artist": {"name": "Paul Klee"}, "year": 1930, "image": {"available": True}}

ALL = ["artist", "time", "kin", "colour", "surprise"]


def held(
    key: str, *reasons: tuple[str, str | None], artist: str | None = None, year: int | None = None, pictured: bool = True
) -> dict[str, Any]:
    """One entry of `GET /api/works/{id}/related`."""
    work = {
        "artwork_id": key,
        "title": key,
        "artist": {"name": artist or f"Painter of {key}"},
        "year": year,
        "image": {"available": pictured},
    }
    return {"work": work, "reasons": [{"kind": kind, "value": value} for kind, value in reasons]}


def offered(
    qid: str, *reasons: tuple[str, str], artist: str | None = None, year: int | None = None, state: str = "image_found"
) -> dict[str, Any]:
    """One entry of `GET /api/works/{id}/beyond`."""
    return {
        "qid": qid,
        "title": qid,
        "artist": artist or f"Painter of {qid}",
        "artist_qid": None,
        "year": year,
        "image": "https://commons.wikimedia.org/wiki/Special:FilePath/One.jpg",
        "state": state,
        "reasons": [{"kind": kind, "value": value} for kind, value in reasons],
    }


#: A library that can fill every place by itself, in the order the server sends it.
PLENTY = [
    held("hand", ("artist", "Paul Klee"), artist="Paul Klee"),
    held("land", ("subject", "landscape")),
    held("blue", ("palette", "Blue"), ("palette", "Grey")),
    held("years", ("year", "1931")),
    held("other", ("surprise", None)),
]


def hung(places: object = None, *, module: str = MODULE, **given: Any) -> list[dict[str, Any]]:
    met = given.pop("met", [])
    said = answer(
        module,
        "m.hangDoors(given.places, { ...given.from, met: new Set(given.met) })",
        {"places": places, "from": {"centre": CENTRE, **given}, "met": met},
    )
    assert isinstance(said, list)
    return said


def keys(places: list[dict[str, Any]]) -> list[str | None]:
    return [place["door"] and (place["door"]["work"].get("artwork_id") or place["door"]["work"].get("qid")) for place in places]


def at(places: list[dict[str, Any]], name: str) -> str | None:
    """Which picture stands at the place of this name."""
    return keys([place for place in places if place["name"] == name])[0]


def words(places: list[dict[str, Any]]) -> list[object]:
    said = answer(MODULE, "given.map((place) => place.door && m.doorWords(place.door))", places)
    assert isinstance(said, list)
    return said


def test_five_doors_open_for_five_different_reasons() -> None:
    places = hung(related=PLENTY)

    assert [place["name"] for place in places] == ALL
    assert keys(places) == ["hand", "years", "land", "blue", "other"]
    assert words(places) == [
        "Also by Paul Klee",
        "From the same few years: 1931",
        "Same subject: landscape",
        "In the same blue and grey",
        "Something else entirely",
    ]


def test_the_two_places_the_world_can_fill_wait_for_it_and_the_rest_do_not() -> None:
    places = hung(related=PLENTY, expecting=True)

    assert [place["name"] for place in places] == ALL
    assert keys(places) == [None, "years", None, "blue", "other"]


def test_works_from_outside_take_the_places_kept_for_them_and_move_no_door() -> None:
    before = hung(related=PLENTY, expecting=True)

    after = hung(
        before,
        related=PLENTY,
        offers=[offered("Q1", ("movement", "Bauhaus")), offered("Q2", ("artist", "Paul Klee"), artist="Paul Klee")],
    )

    assert keys(after) == ["Q2", "years", "Q1", "blue", "other"]


def test_what_the_world_cannot_fill_the_library_does() -> None:
    before = hung(related=PLENTY, expecting=True)

    assert keys(hung(before, related=PLENTY, offers=[])) == ["hand", "years", "land", "blue", "other"]


def test_an_answer_that_is_only_part_of_one_leaves_the_rest_waiting() -> None:
    before = hung(related=PLENTY, expecting=True)

    after = hung(before, related=PLENTY, offers=[offered("Q1", ("movement", "Bauhaus"))], expecting=True)

    assert keys(after) == [None, "years", "Q1", "blue", "other"]


def test_a_small_library_hangs_what_it_has_first_so_nothing_missing_leaves_a_gap() -> None:
    few = [held("blue", ("palette", "Blue")), held("other", ("surprise", None))]

    before = hung(related=few, expecting=True)
    after = hung(before, related=few, offers=[offered("Q1", ("movement", "Bauhaus"))])

    assert keys(before) == ["blue", "other", None, None, None]
    assert keys(after) == ["blue", "other", "Q1"]


def test_a_picture_met_on_this_walk_gives_way_to_one_that_was_not() -> None:
    two = [held("met", ("palette", "Blue")), held("new", ("palette", "Blue"))]

    assert at(hung(related=two, met=["met"]), "colour") == "new"
    assert at(hung(related=two), "colour") == "met"


def test_a_met_picture_waits_until_nothing_new_can_come() -> None:
    one = [held("met", ("palette", "Blue"))]

    assert keys(hung(related=one, met=["met"], expecting=True)) == [None] * 5
    assert keys(hung(related=one, met=["met"])) == ["met"]


def test_the_work_scarcest_in_its_reason_is_not_spent_on_a_commoner_one() -> None:
    entries = [held("both", ("year", "1930"), ("palette", "Blue")), held("years", ("year", "1931"))]

    assert keys(hung(related=entries)) == ["years", "both"]


def test_five_doors_are_by_five_hands_where_there_are_five() -> None:
    entries = [
        held("one", ("year", "1931"), artist="Joan Miró"),
        held("same hand", ("palette", "Blue"), artist="Joan Miró"),
        held("another", ("palette", "Blue"), artist="Arthur Dove"),
    ]

    places = hung(related=entries)

    assert (at(places, "time"), at(places, "colour")) == ("one", "another")


def test_two_colours_shared_are_one_likeness_wherever_the_door_is() -> None:
    both = [held(f"both {number}", ("palette", "Blue"), ("palette", "Grey")) for number in range(2)]

    # One at the place for colours, and one where nothing else was left to stand.
    assert words(hung(related=both)) == ["In the same blue and grey", "In the same blue and grey"]


def test_a_door_gives_a_reason_no_other_has_where_it_can() -> None:
    white = [held(f"white {number}", ("palette", "White")) for number in range(3)]
    also_oil = held("also oil", ("palette", "White"), ("medium", "Oil on canvas"))

    said = words(hung(related=[*white, also_oil, held("other", ("surprise", None))]))

    assert said == [
        "Also oil on canvas",
        "In the same white",
        "In the same white",
        "In the same white",
        "Something else entirely",
    ]


@pytest.mark.parametrize(
    "entries",
    [
        pytest.param({"related": [held("bare", ("palette", "Blue"), pictured=False)]}, id="held without a picture"),
        pytest.param({"offers": [offered("Q1", ("artist", "Paul Klee"), state="declined")]}, id="turned down"),
        pytest.param({"related": [held("centre", ("palette", "Blue"))]}, id="the picture itself"),
    ],
)
def test_no_door_is_a_picture_that_leads_nowhere(entries: dict[str, Any]) -> None:
    assert hung(**entries) == []


def test_a_work_offered_and_held_stands_at_one_door() -> None:
    mine = held("mine", ("palette", "Blue"))
    mine["work"]["wikidata_qid"] = "Q1"

    assert keys(hung(related=[mine], offers=[offered("Q1", ("movement", "Bauhaus"))])) == ["mine"]


#: For a centre the library does not hold there is no `related`: the held doors come
#: from a pool of its works, and may say only what the two works say of themselves.
@pytest.mark.parametrize(
    ("artist", "year", "said"),
    [
        ("Paul Klee", 1910, "Also by Paul Klee"),
        ("Joan Miró", 1934, "From the same few years: 1934"),
        ("Hokusai", 1834, "Something else entirely"),
        ("Joan Miró", 1950, "One of yours, by chance"),
        ("Moche", None, "One of yours, by chance"),
    ],
)
def test_a_held_work_beside_one_that_is_not_says_only_what_is_known_of_both(artist: str, year: int | None, said: str) -> None:
    centre = {"qid": "Q9", "title": "Centre", "artist": "Paul Klee", "year": 1930}
    pool = [held("mine", artist=artist, year=year)["work"]]

    assert words(hung(centre=centre, pool=pool)) == [said]


def test_the_hand_is_matched_by_wikidatas_item_where_both_have_one() -> None:
    centre = {"qid": "Q9", "title": "Centre", "artist": "John Smith", "artist_qid": "Q100", "year": None}
    mine = held("mine", artist="John Smith")["work"]
    mine["artist"]["wikidata_qid"] = "Q200"

    assert words(hung(centre=centre, pool=[mine])) == ["One of yours, by chance"]


# -- where it starts ------------------------------------------------------------------

POOL = [held(key)["work"] for key in ("a", "b", "c")]


def test_it_starts_on_a_find_or_on_one_of_theirs_as_chance_has_it() -> None:
    finds = [offered("Q1", ("artist", "Paul Klee"))]
    started = answer(
        MODULE,
        "[0, 0.99].map((chance) => m.keyOf(m.startOn({ ...given, chance }).work))",
        {"finds": finds, "pool": POOL},
    )

    assert started == ["Q1", "a"]


def test_it_starts_somewhere_other_than_where_it_was_while_there_is_anywhere() -> None:
    chances = "[0, 0.5, 0.99].map((chance) => m.keyOf(m.startOn({ ...given, chance }).work))"

    assert answer(MODULE, chances, {"pool": POOL, "not": "a"}) == ["b", "c", "c"]
    assert answer(MODULE, chances, {"pool": POOL[:1], "not": "a"}) == ["a", "a", "a"]


def test_it_starts_nowhere_when_there_is_no_picture() -> None:
    assert answer(MODULE, "m.startOn(given)", {"pool": [held("bare", pictured=False)["work"]]}) is None


# -- the walk ---------------------------------------------------------------------------


def test_a_walk_holds_each_picture_once_where_it_was_first_met() -> None:
    a, b, c = POOL

    walked = answer(MODULE, "m.walkedOn(m.walkedOn([], given[0], given[1]), given[0], given[2]).map(m.keyOf)", [a, b, c])

    assert walked == ["a", "b", "c"]


def test_a_very_long_walk_keeps_its_latest_steps() -> None:
    steps = [held(f"w{number}")["work"] for number in range(70)]

    walked = answer(MODULE, "given.reduce((walk, step) => m.walkedOn(walk, step), []).map(m.keyOf)", steps)

    assert isinstance(walked, list)
    assert (len(walked), walked[-1]) == (60, "w69")


def step(artist: str | None = None, year: int | None = None, *palette: str) -> dict[str, Any]:
    return {"artwork_id": f"{artist} {year}", "artist": artist, "year": year, "palette": list(palette)}


@pytest.mark.parametrize(
    ("steps", "name"),
    [
        pytest.param([step("Paul Klee", 1910, "Blue"), step("Paul Klee", 1935, "Blue")], "Paul Klee", id="one artist"),
        pytest.param([step("Klee", 1910, "Grey", "Blue"), step("Miró", 1935, "Blue")], "In blue", id="a colour"),
        pytest.param([step("Klee", 1931, "Vivid"), step("Miró", 1938, "Vivid")], "1930s", id="a decade, and never a tone"),
        pytest.param([step("Klee", 1931), step("Miró", 1931)], "1931", id="a year"),
        pytest.param([step("Klee", 1910), step("Miró", 1938)], "1910 to 1938", id="a span"),
        pytest.param([step("Klee", 1910), step("Miró", None), step("Hokusai", 1834)], "From Klee to Hokusai", id="where it went"),
        pytest.param([step("Klee", 1500), step(None, 1900), step("Klee", 1910)], "A walk", id="nothing shared"),
        pytest.param([step(None, -300), step(None, -310)], "A walk", id="years nobody writes plain"),
    ],
)
def test_a_walk_is_named_for_what_all_of_it_shares(steps: list[dict[str, Any]], name: str) -> None:
    assert answer(MODULE, "m.nameFor(given)", steps) == name


def test_a_name_a_theme_already_has_is_numbered() -> None:
    assert answer(MODULE, "m.freeName('In blue', given)", ["in Blue ", "In blue 2"]) == "In blue 3"
    assert answer(MODULE, "m.freeName('In blue', given)", ["Winter"]) == "In blue"
