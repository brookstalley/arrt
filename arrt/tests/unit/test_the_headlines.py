"""What Today calls a group of works, for every thread the server can send and the values that read badly.

`static/core/headlines.js` turns a kind and a catalogue's word into the name of a passage.
Each expected line was read aloud: the cases are the ones a bare template gets wrong.
"""

import re

import pytest
from client_modules import NEEDS_NODE, answer

from arrt.library.acquisition.palette import CHARACTER_NAMES, COLOUR_NAMES
from arrt.library.media import _MAKINGS
from arrt.services.today import _THREADS

pytestmark = NEEDS_NODE


def headlines(
    kind: str, values: list[str | None], *, count: int = 4, media: tuple[str | None, ...] = (None,)
) -> list[str | None]:
    """One line for each value, for `count` works made of `media` in turn."""
    works = [{"medium": media[at % len(media)]} for at in range(count)]
    given = {"kind": kind, "values": values, "works": works}
    return answer(
        "core/headlines.js", "given.values.map((value) => m.threadHeadline({ kind: given.kind, value }, given.works))", given
    )


def test_every_kind_of_thread_the_server_sends_has_words():
    """A kind with none would leave the passage off the page, and nobody would know there was one."""
    assert set(answer("core/headlines.js", "Object.keys(m.THREAD_WORDS)")) == {str(kind) for kind in _THREADS}


@pytest.mark.parametrize(
    ("kind", "value", "said"),
    [
        ("decade", "1930s", "Four pictures from the 1930s"),
        # A decade to a catalogue, a century to anybody reading.
        ("decade", "1900s", "Four pictures made between 1900 and 1909"),
        ("palette", "Green", "Four with green running through them"),
        ("palette", "White", "Four that make much of white"),
        ("palette", "Dark", "Four dark pictures"),
        ("palette", "Light", "Four pale pictures"),
        ("palette", "Vivid", "Four pictures in bright colours"),
        ("subject", "portrait", "Four portraits"),
        ("subject", "landscape painting", "Four landscapes"),
        ("subject", "marine art", "Four of the sea"),
        ("subject", "abstract art", "Four abstracts"),
        ("subject", "sunset", "Four at sunset"),
        ("subject", "man", "Four with a man in them"),
        ("subject", "umbrella", "Four with an umbrella in them"),
        ("subject", "unicorn", "Four with a unicorn in them"),
        ("subject", "hourglass", "Four with an hourglass in them"),
        ("subject", "horses", "Four with horses in them"),
        ("subject", "bus", "Four with a bus in them"),
        ("subject", "cross", "Four with a cross in them"),
        ("subject", "snow", "Four with snow in them"),
        ("subject", "old age", "Four about old age"),
        ("subject", "group portrait", "Four group portraits"),
        ("subject", "street art", "Four pieces of street art"),
        ("subject", "Pablo Picasso", "Four pictures of Pablo Picasso"),
        ("subject", "Joan of Arc", "Four pictures of Joan of Arc"),
        ("subject", "Adoration of the Magi", "Four pictures of the Adoration of the Magi"),
        ("subject", "Virgin Mary", "Four pictures of the Virgin Mary"),
        ("subject", "Q3305213", "Four on one subject"),
        ("subject", "view of the harbour from the hill above the old fishing village", "Four on one subject"),
        ("movement", "Symbolism", "Four ways into Symbolism"),
        ("movement", "abstract expressionism", "Four ways into abstract expressionism"),
        ("movement", "Bauhaus", "Four ways into the Bauhaus"),
        ("movement", "High Renaissance", "Four ways into the High Renaissance"),
        ("movement", "School of Paris", "Four ways into the School of Paris"),
        ("movement", "Dutch Golden Age painting", "Four ways into Dutch Golden Age painting"),
        ("movement", "De Stijl", "Four ways into De Stijl"),
        ("movement", "Les Nabis", "Four ways into Les Nabis"),
        ("medium", "Oil on canvas", "Four in oil on canvas"),
        ("medium", "Woodcut", "Four woodcuts"),
        ("medium", "Fresco", "Four frescoes"),
        ("medium", "Ceramic", "Four in clay"),
        ("medium", "India ink", "Four in India ink"),
        ("medium", "albumen print", "Four albumen prints"),
        ("medium", "painting", "Four paintings"),
    ],
)
def test_a_thread_is_named_as_a_person_would_say_it(kind, value, said):
    assert headlines(kind, [value]) == [said]


@pytest.mark.parametrize(
    ("kind", "values"),
    [
        ("palette", [*COLOUR_NAMES, *CHARACTER_NAMES]),
        ("medium", [name for name, _ in _MAKINGS]),
        ("decade", [f"{year}s" for year in range(1000, 2030, 10)]),
    ],
    ids=["palette", "medium", "decade"],
)
def test_no_value_the_server_writes_itself_is_printed_as_a_catalogue_writes_it(kind, values):
    """Its own lists, whole: each line opens on the count and has no capital inside it, as a catalogue's word has."""
    assert len(values) > 10
    for value, said in zip(values, headlines(kind, values), strict=True):
        assert re.fullmatch(r"Four [^A-Z]+", said or ""), f"{value}: {said}"


@pytest.mark.parametrize("value", ["", "   ", None])
def test_a_thread_of_nothing_named_has_no_headline(value):
    assert headlines("subject", [value]) == [None]


def test_a_kind_this_does_not_know_has_no_headline():
    assert headlines("provenance", ["Paris"]) == [None]
    # A name every object answers to is not a kind either.
    assert headlines("constructor", ["Paris"]) == [None]


def test_the_count_is_said_in_words():
    said = [headlines("decade", ["1930s"], count=count)[0] for count in (3, 6, 11)]
    assert said == ["Three pictures from the 1930s", "Six pictures from the 1930s", "11 pictures from the 1930s"]


def test_a_thing_a_person_could_walk_round_is_not_called_a_picture():
    """One bronze among them is enough; "pictures" would be untrue of it."""
    assert headlines("decade", ["1930s"], media=("Oil on canvas", "Bronze")) == ["Four works from the 1930s"]
    assert headlines("palette", ["Dark"], media=("Marble",)) == ["Four dark works"]
    assert headlines("decade", ["1930s"], media=("Oil on canvas",)) == ["Four pictures from the 1930s"]


@pytest.mark.parametrize(
    ("years", "said"),
    [
        (50, "Fifty years old this year"),
        (75, "Seventy-five years old this year"),
        (100, "A hundred years old this year"),
        (150, "A hundred and fifty years old this year"),
        (400, "Four hundred years old this year"),
        (1000, "A thousand years old this year"),
        (1150, "A thousand one hundred and fifty years old this year"),
        (2050, "Two thousand and fifty years old this year"),
        (10_050, "10,050 years old this year"),
    ],
)
def test_an_anniversary_is_said_in_words(years, said):
    assert answer("core/headlines.js", "m.anniversaryHeadline(given)", years) == said
