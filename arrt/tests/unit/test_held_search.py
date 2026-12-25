"""What a few half-remembered words find among the works held, and what they say matched (`library/services/held_search.py`)."""

import pytest
from galleries import a_picture, seconds_here, statements

from arrt.library.services.held_search import MOST_FOUND, HeldSearchService, Match, MatchKind
from arrt.persistence.records import VocabularyKind
from arrt.services.errors import ServiceError

#: The seed the suite's frozen corpora are written at (`tests/fixtures/large_corpus`).
CORPUS = 20260812


@pytest.fixture
def held(services):
    """Eight works, each remembered by something else."""
    nationalities = {"Katsushika Hokusai": "Japanese", "René Magritte": "Belgian", "Pieter de Hooch": "Dutch"}
    nationalities |= {"Mark Rothko": "American, born Russia (Latvia)", "J. M. W. Turner": "English"}
    for name, nationality in nationalities.items():
        services.catalogue.add_artist(name=name, nationality=nationality)
    movement, subject = VocabularyKind.MOVEMENT, VocabularyKind.SUBJECT
    a_picture(
        services,
        "Cranes on Snow-Covered Pine",
        artist="Katsushika Hokusai",
        date="c. 1834",
        medium="Color woodblock print; vertical nagaban",
        palette=("White", "Green", "Light"),
        facets={movement: ["ukiyo-e"]},
    )
    a_picture(
        services,
        "The Banquet",
        artist="René Magritte",
        date="1958",
        medium="Oil on canvas",
        palette=("Orange", "Black", "Vivid"),
        facets={movement: ["Belgian surrealism", "surrealism"], subject: ["sunset"]},
    )
    a_picture(
        services, "The Bedroom", artist="Pieter de Hooch", date="1658/60", medium="Oil on canvas", palette=("Brown", "Orange")
    )
    a_picture(
        services,
        "Untitled (Painting)",
        artist="Mark Rothko",
        date="1953/54",
        medium="Oil on canvas",
        palette=("Red", "Orange"),
        facets={movement: ["abstract expressionism"]},
    )
    a_picture(services, "Fishing Boats", artist="J. M. W. Turner", date="1837/38", medium="Watercolour on paper")
    a_picture(services, "Orangerie", artist="Fred Redon", date="1900", medium="Etching")
    a_picture(services, "Two Figures", artist="Nobody Known", facets={VocabularyKind.ERA: ["19th century"], subject: ["woman"]})
    services.catalogue.add_artwork(title="Told Of", description="An orange seller by a Japanese bridge, of the 1950s.")
    return services


def found(services, q: str, **how) -> dict[str, list[tuple[str, str]]]:
    titles = {each.artwork.id: each.artwork.title for each in services.catalogue.list_artworks(limit=100).entries}
    answer = services.held_search.find(q, **how)
    return {titles[work.work_id]: [(str(match.kind), match.value) for match in work.matched] for work in answer.works}


@pytest.mark.parametrize(
    ("words", "title", "matched"),
    [
        ("Japanese", "Cranes on Snow-Covered Pine", ("nationality", "Japanese")),
        ("japan", "Cranes on Snow-Covered Pine", ("nationality", "Japanese")),
        ("Netherlands", "The Bedroom", ("nationality", "Dutch")),
        ("holland", "The Bedroom", ("nationality", "Dutch")),
        ("Russian", "Untitled (Painting)", ("nationality", "American, born Russia (Latvia)")),
        ("British", "Fishing Boats", ("nationality", "English")),
        ("England", "Fishing Boats", ("nationality", "English")),
        ("surrealist", "The Banquet", ("movement", "surrealism")),
        ("Surrealists", "The Banquet", ("movement", "surrealism")),
        ("belgian surrealism", "The Banquet", ("movement", "Belgian surrealism")),
        ("Abstract Expressionist", "Untitled (Painting)", ("movement", "abstract expressionism")),
        ("ukiyo-e", "Cranes on Snow-Covered Pine", ("movement", "ukiyo-e")),
        ("sunsets", "The Banquet", ("subject", "sunset")),
        ("woodblock prints", "Cranes on Snow-Covered Pine", ("medium", "Color woodblock print; vertical nagaban")),
        ("watercolor", "Fishing Boats", ("medium", "Watercolour on paper")),
        ("prints", "Orangerie", ("medium", "Etching")),
        ("a picture of a sunset", "The Banquet", ("subject", "sunset")),
        ("vivid", "The Banquet", ("palette", "Vivid")),
        ("1830s", "Cranes on Snow-Covered Pine", ("era", "1830s")),
        ("the 1830's", "Fishing Boats", ("era", "1830s")),
        ("50s", "The Banquet", ("era", "1950s")),
        ("19th century", "Cranes on Snow-Covered Pine", ("era", "19th century")),
        ("nineteenth-century", "Fishing Boats", ("era", "19th century")),
        ("17th c.", "The Bedroom", ("era", "17th century")),
        ("1600s", "The Bedroom", ("era", "1600s")),
        ("19th century", "Two Figures", ("era", "19th century")),
        ("1958", "The Banquet", ("era", "1958")),
    ],
)
def test_what_is_half_remembered_is_found_and_says_what_matched(held, words, title, matched):
    assert found(held, words)[title] == [matched]


def test_every_word_is_answered_and_each_answer_told_once(held):
    assert found(held, "dutch 17th century") == {"The Bedroom": [("nationality", "Dutch"), ("era", "17th century")]}
    assert found(held, "magritte sunset") == {"The Banquet": [("subject", "sunset")]}
    assert found(held, "paintings from the 1950s") == {
        "Untitled (Painting)": [("medium", "Oil on canvas"), ("era", "1950s")],
        "The Banquet": [("medium", "Oil on canvas"), ("era", "1950s")],
    }
    assert found(held, "japanese surrealism") == {}


def test_a_title_or_an_artist_stands_before_what_a_work_is_and_that_before_what_is_written_of_it(held):
    a_picture(held, "Blood Orange", artist="A. Painter")

    answer = found(held, "orange")

    assert list(answer) == ["Blood Orange", "Orangerie", "The Banquet", "The Bedroom", "Untitled (Painting)", "Told Of"]
    assert answer["Blood Orange"] == answer["Orangerie"] == []
    assert answer["The Banquet"] == [("palette", "Orange")]
    assert answer["Told Of"] == [("description", "orange")]


def test_a_word_in_the_middle_of_another_is_given_last(held):
    """The listing finds "red" in *colored*, so it is here, after everything that is red."""
    a_picture(held, "A Window", medium="Clear and colored glass")
    # And one whose title has it in the middle too, which is red: it stands with the red ones.
    a_picture(held, "The Covered Bridge", palette=("Red",))

    assert list(found(held, "red")) == [
        "Orangerie",
        "The Covered Bridge",
        "Untitled (Painting)",
        "A Window",
        "Cranes on Snow-Covered Pine",
    ]


def test_a_title_is_given_first_however_few_are_asked_for(held):
    assert list(found(held, "orange", limit=1)) == ["Orangerie"]
    assert held.held_search.find("orange", limit=1).total == 5


def test_a_picture_mostly_of_a_colour_stands_before_one_with_some_of_it(held):
    # By title the red one would come last, and by title alone "A Bowl" would lead.
    a_picture(held, "A Bowl", palette=("Blue", "Green", "Orange"))

    orange = [title for title, matched in found(held, "orange").items() if ("palette", "Orange") in matched]

    assert orange == ["The Banquet", "The Bedroom", "Untitled (Painting)", "A Bowl"]


def test_a_short_word_is_not_the_start_of_another(held):
    # "man" is in *woman*, and a picture of a woman is not one of a man; "red" is in *Fred*, whose name does hold it.
    a_picture(held, "A Page", facets={VocabularyKind.SUBJECT: ["manuscript"]})
    assert found(held, "man") == {}
    assert list(found(held, "red").items()) == [
        ("Orangerie", []),
        ("Untitled (Painting)", [("palette", "Red")]),
        # In *Covered*: the listing finds it there, so it is given, and given last.
        ("Cranes on Snow-Covered Pine", []),
    ]


@pytest.mark.parametrize(
    ("date", "decade", "within"),
    [
        ("1958", "1950s", True),
        ("c. 1955", "1950s", True),
        ("1949/52", "1950s", True),
        ("1959–1964", "1950s", True),
        ("1960", "1950s", False),
        ("1920–1975", "1950s", False),
        ("1800", "19th century", True),
        ("1900", "19th century", True),
        ("1901", "19th century", False),
        ("1780–1910", "19th century", True),
        ("100 BCE–500 CE", "1st century BC", True),
        ("350 BCE", "4th century BC", True),
        ("350 BCE", "4th century", False),
        ("100 BCE–500 CE", "3rd century", True),
        ("100 BCE–500 CE", "7th century", False),
    ],
)
def test_a_date_is_of_a_time_it_begins_or_ends_in_and_of_a_century_it_touches(services, date, decade, within):
    a_picture(services, "Dated", date=date)

    assert ("Dated" in found(services, decade)) is within


def test_everything_the_listing_finds_is_found_here(held):
    """The listing's `q` reads the work's text; whatever that finds, this finds too, and counts as `by_words`."""
    a_picture(held, "Nineteenth", date="made on the 19th of May in some century")
    for words in (
        "oil",
        "orange",
        "the",
        "of the",
        "Japanese bridge",
        "19th century",
        "bed",
        "1950s",
        "magritte 1958",
        "c. 1834",
        "e",
    ):
        listed = {each.artwork.title for each in held.catalogue.list_artworks(q=words, limit=100).entries}
        answer = held.held_search.find(words)
        assert listed <= set(found(held, words)), words
        assert answer.by_words == len(listed), words


def test_words_that_ask_for_nothing_are_looked_for_when_they_are_all_there_is(held):
    assert set(found(held, "the")) == {"The Banquet", "The Bedroom", "Told Of"}


@pytest.mark.parametrize("words", ["", "   ", "xyzzy", "?"])
def test_words_that_find_nothing_find_nothing(held, words):
    assert held.held_search.find(words).total == 0


@pytest.mark.parametrize("limit", [0, MOST_FOUND + 1])
def test_a_limit_past_what_may_be_given_is_refused(held, limit):
    with pytest.raises(ServiceError, match=str(MOST_FOUND)):
        held.held_search.find("orange", limit=limit)


def test_a_work_added_since_is_found(held):
    assert "Later" not in found(held, "japanese")

    a_picture(held, "Later", artist="Katsushika Hokusai")

    assert found(held, "japanese")["Later"] == [("nationality", "Japanese")]


def test_what_is_told_is_the_fullest_answer(services):
    """Both words are one movement's, so it is told and not a different movement for each."""
    a_picture(services, "One", facets={VocabularyKind.MOVEMENT: ["abstract art", "Expressionism", "abstract expressionism"]})

    [work] = services.held_search.find("abstract expressionism").works

    assert work.matched == (Match(MatchKind.MOVEMENT, "abstract expressionism"),)


def test_a_search_costs_the_same_reads_whatever_is_held_and_the_next_none(build_catalogue, monkeypatch):
    counts = []
    for size in (24, 300):
        service, _works = build_catalogue(size=size, seed=CORPUS)
        search = HeldSearchService(service._store)
        with statements(service._store._store, monkeypatch) as first:
            search.find("blue 19th century")
        with statements(service._store._store, monkeypatch) as again:
            assert search.find("oil").total
        counts.append((len(first), len(again)))

    assert counts[0] == counts[1]
    assert counts[0][0] <= 4
    assert counts[0][1] == 0


def test_two_thousand_works_are_searched_quickly(build_catalogue):
    service, _works = build_catalogue(size=2000, seed=CORPUS)
    search = HeldSearchService(service._store)
    search.find("oil")

    taken = [
        seconds_here(lambda words=words: search.find(words)) for words in ("blue", "french 19th century", "oil painting harbour")
    ]

    assert max(taken) < 0.2, [f"{each * 1000:.0f} ms" for each in taken]


def test_a_work_the_words_are_the_name_of_says_so_and_an_artists_name_is_no_works(services):
    """What leads the results page: the one meant, and none where the words mean somebody."""
    michelangelo = services.catalogue.add_artist(name="Michelangelo")
    for title in ("The Creation of Adam", "Study after The Creation of Adam", "Michelangelo"):
        services.catalogue.add_artwork(title=title, artist_id=michelangelo.id)

    def named(q):
        answer = services.held_search.find(q)
        return {services.catalogue.get_artwork(work.work_id).artwork.title for work in answer.works if work.named}

    assert named("creation of adam") == {"The Creation of Adam"}
    assert named("michelangelo creation of adam") == {"The Creation of Adam"}
    assert named("adam") == set()
    assert named("michelangelo") == set()
