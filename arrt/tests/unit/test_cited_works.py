"""Whether a search result names a work by its artist (`library/discovery/cited_works.py`): what the review badge is read from.

Each way a page writes a name sits beside the case that must not count, since a
check that says yes of everything is the model's word again, and one that says no
of "Campbell's Soup Cans" puts *It may not exist* on a work everybody knows.
"""

import pytest

from arrt.library.discovery.cited_works import SearchResults
from arrt.library.discovery.dedup import surname
from arrt.library.discovery.openrouter import Citation


def page(content: str, title: str = "") -> Citation:
    return Citation(url="https://example.org/page", title=title, content=content)


def names(content: str, title: str, artist: str | None) -> bool | None:
    return SearchResults([page(content)]).name(title=title, artist=artist)


@pytest.mark.parametrize(
    ("content", "title", "artist"),
    [
        ("Andy Warhol, Campbell's Soup Cans, 1962", "Campbell's Soup Cans", "Andy Warhol"),
        ("Andy Warhol’s Campbell’s Soup Cans", "Campbell's Soup Cans", "Andy Warhol"),
        ("M. C. Escher, Inside St. Peter's, 1935", "Inside St. Peter's", "M. C. Escher"),
        ("In 1963 Roy Lichtenstein's Whaam! (1963), a diptych, entered the collection.", "Whaam!", "Roy Lichtenstein"),
        ("Marilyn Diptych—Andy Warhol", "Marilyn Diptych", "Andy Warhol"),
        ("Kay Sage/Watching the Clock/1958", "Watching the Clock (1958)", "Kay Sage"),
        ("**_Whaam!_** by [Roy Lichtenstein](https://example.org/a)", "Whaam!", "Roy Lichtenstein"),
        ("THE PERSISTENCE OF MEMORY, by Salvador Dali.", "Persistence of Memory", "Salvador Dalí"),
        ("Salvador Dalí: Persistence of Memory", "The Persistence of Memory", "Salvador Dalí"),
        ("Robert Delaunay, Rythme n° 1, 1938, a panel for the Salon des Tuileries.", "Rythme n°1", "Robert Delaunay"),
        ("Claude Monet, Coquelicots, 1873", "Coquelicots (The Poppies)", "Claude Monet"),
        ("Bed is a 1955 work by Robert Rauschenberg", "Bed", "Robert Rauschenberg"),
        ("roy lichtenstein, drowning girl, 1963", "Drowning Girl", "Roy Lichtenstein"),
        ("Robert Delaunay, Fenêtres sur la ville", "Fenetres sur la ville", "Robert Delaunay"),
        ("葛飾北斎 神奈川沖浪裏", "神奈川沖浪裏", "葛飾北斎"),
    ],
)
def test_a_page_that_writes_the_title_and_the_whole_name_names_the_work_however_it_sets_them(content, title, artist):
    assert names(content, title, artist) is True


@pytest.mark.parametrize(
    ("content", "title", "artist"),
    [
        ("Lichtenstein's Whaam! hangs at Tate.", "Whaam!", "Roy Lichtenstein"),
        ("Warhol, Andy. Marilyn Diptych, 1962", "Marilyn Diptych", "Andy Warhol"),
        ("Twombly, Leda and the Swan, 1962", "Leda and the Swan", "Cy Twombly"),
        ("MC Escher: Castrovalva", "Castrovalva", "M. C. Escher"),
        ("Maurits Cornelis Escher, Castrovalva", "Castrovalva", "M. C. Escher"),
        ("R. Delaunay, Rythme, 1938", "Rythme", "Robert Delaunay"),
        ("the version by de Kooning, Excavation", "Excavation", "Willem de Kooning"),
        ("On view at Tate Modern. Lichtenstein painted Whaam! in 1963.", "Whaam!", "Roy Lichtenstein"),
        ("Whaam!, Lichtenstein, 1963", "Whaam!", "Roy Lichtenstein"),
        ("Whaam!, by Lichtenstein (Tate, 1966)", "Whaam!", "Roy Lichtenstein"),
        ("Whaam!: Lichtenstein, who painted it in 1963", "Whaam!", "Roy Lichtenstein"),
    ],
)
def test_the_surname_names_the_artist_where_the_page_gives_it_to_nobody_else(content, title, artist):
    assert names(content, title, artist) is True


@pytest.mark.parametrize(
    ("content", "title", "artist"),
    [
        ("Sonia Delaunay, Rythme, 1938", "Rythme", "Robert Delaunay"),
        ("Delaunay, Sonia. Rythme, 1938", "Rythme", "Robert Delaunay"),
        ("S. Delaunay, Rythme, 1938", "Rythme", "Robert Delaunay"),
        ("Orazio Gentileschi, Judith and Her Maidservant", "Judith and Her Maidservant", "Artemisia Gentileschi"),
        ("Agostino Carracci, Pietà", "Pietà", "Annibale Carracci"),
        ("Elaine de Kooning, Bullfight", "Bullfight", "Willem de Kooning"),
        ("Jean Arp, Composition", "Composition", "Sophie Taeuber-Arp"),
        ("Arp's Composition", "Composition", "Sophie Taeuber-Arp"),
        ("Jan Brueghel the Elder, Winter Landscape", "Winter Landscape", "Pieter Bruegel the Elder"),
        ("Rubens, The Judgement of Paris", "The Judgement of Paris", "Workshop of Rubens"),
        ("American Gothic, oil on wood", "American Gothic", "Grant Wood"),
    ],
)
def test_a_surname_that_may_be_anothers_or_no_name_at_all_does_not_name_the_artist(content, title, artist):
    assert names(content, title, artist) is False


@pytest.mark.parametrize(
    ("content", "title"),
    [
        ("Roy Lichtenstein painted Drowning Girl in 1963.", "Whaam!"),
        ("Roy Lichtenstein made the Whaamburger poster.", "Whaam!"),
        ("Roy Lichtenstein slept in a bed of his own making.", "Bed"),
        ("Roy Lichtenstein, Girl with Ball", "Girl with Hair Ribbon"),
        ("Roy Lichtenstein", ""),
    ],
    ids=["another-work", "part-of-a-word", "an-ordinary-word", "part-of-the-title", "no-title"],
)
def test_a_page_about_the_artist_that_does_not_write_the_title_does_not_name_the_work(content, title):
    assert names(content, title, "Roy Lichtenstein") is False


def test_a_title_the_proposal_itself_writes_in_lower_case_is_found_in_lower_case():
    assert names("Roy Lichtenstein, crying girl; also blam, 1962", "blam", "Roy Lichtenstein") is True


def test_the_title_and_the_artist_must_stand_in_one_result_and_a_pages_title_is_part_of_it():
    apart = SearchResults([page("Whaam! is a 1963 diptych."), page("Roy Lichtenstein was born in New York.")])
    together = SearchResults([page("Nothing here."), page("A diptych of 1963.", title="Whaam! by Roy Lichtenstein")])
    across = SearchResults([page("Whaam! is a 1963 diptych.", title="Roy Lichtenstein | Tate")])

    assert apart.name(title="Whaam!", artist="Roy Lichtenstein") is False
    assert together.name(title="Whaam!", artist="Roy Lichtenstein") is True
    assert across.name(title="Whaam!", artist="Roy Lichtenstein") is True


def test_the_end_of_a_pages_title_and_the_start_of_its_excerpt_are_not_one_name():
    assert (
        SearchResults([page("Girl, by Roy Lichtenstein", title="Drowning")]).name(
            title="Drowning Girl", artist="Roy Lichtenstein"
        )
        is False
    )


@pytest.mark.parametrize("artist", [None, ""])
def test_a_work_with_no_artist_is_named_by_its_title_alone(artist):
    assert names("Whaam! is a 1963 diptych.", "Whaam!", artist) is True
    assert names("A diptych of 1963.", "Whaam!", artist) is False


def test_no_search_results_is_no_answer_rather_than_a_no():
    assert SearchResults([]).name(title="Whaam!", artist="Roy Lichtenstein") is None


@pytest.mark.parametrize(
    ("artist", "last"),
    [
        ("Roy Lichtenstein", "lichtenstein"),
        ("Salvador Dalí", "dali"),
        ("Sophie Taeuber-Arp", "taeuber arp"),
        ("Sir Christopher Le Brun PRA", "brun"),
        ("El Greco (Domenikos Theotokopoulos)", "greco"),
        ("Rembrandt", None),
        ("Le Corbusier", None),
        ("Jan Brueghel the Elder", None),
        ("Lucas Cranach der Ältere", None),
        ("Frank Stella Jr.", None),
        ("Workshop of Peter Paul Rubens", None),
        ("Circle of Peter Paul Rubens", None),
        ("John Constable (after)", None),
        ("Robert Havell after John James Audubon", None),
        ("Willem de Passe and Magdalena de Passe", None),
        ("Tiffany Studios", None),
        ("Unknown Artist", None),
        ("", None),
    ],
)
def test_a_surname_is_read_only_from_one_persons_name(artist, last):
    assert surname(artist) == last
