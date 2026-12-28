"""Whether a search result names a work by its artist (`library/discovery/cited_works.py`): what the review badge is read from.

Each way a page writes a name sits beside the case that must not count, since a
check that says yes of everything is the model's word again, and one that says no
of "Campbell's Soup Cans" puts *It may not exist* on a work everybody knows. A
change to the rule is a change to these tables: loosening one half of it to admit
a form is how the other half lets a stranger in.
"""

import pytest

from arrt.library.discovery.cited_works import SearchResults
from arrt.library.discovery.dedup import is_a_number, names_nothing_in_particular, parted_name
from arrt.library.discovery.openrouter import Citation


def page(content: str, title: str = "") -> Citation:
    return Citation(url="https://example.org/page", title=title, content=content)


def names(content: str, title: str, artist: str | None) -> bool | None:
    return SearchResults([page(content)]).name(title=title, artist=artist)


ROY = "Roy Lichtenstein"
WHAAM = "Whaam!"

#: What a page may put around a title and a whole name.
WRITTEN_WHOLE = [
    ("Andy Warhol, Campbell's Soup Cans, 1962", "Campbell's Soup Cans", "Andy Warhol"),
    ("Andy Warhol’s Campbell’s Soup Cans", "Campbell's Soup Cans", "Andy Warhol"),
    ("Andy Warhol, Campbell&#39;s Soup Cans", "Campbell's Soup Cans", "Andy Warhol"),
    ("M. C. Escher, Inside St. Peter's, 1935", "Inside St. Peter's", "M. C. Escher"),
    ("In 1963 Roy Lichtenstein's Whaam! (1963), a diptych, entered the collection.", WHAAM, ROY),
    ("Marilyn Diptych—Andy Warhol", "Marilyn Diptych", "Andy Warhol"),
    ("Kay Sage/Watching the Clock/1958", "Watching the Clock (1958)", "Kay Sage"),
    ("**Roy Lichtenstein**_Drowning Girl_, 1963", "Drowning Girl", ROY),
    ("File:Roy_Lichtenstein_Drowning_Girl.jpg", "Drowning Girl", ROY),
    ("**_Whaam!_** by [Roy Lichtenstein](https://example.org/a)", WHAAM, ROY),
    ("Whaam! by **Roy** Lichtenstein", WHAAM, ROY),
    ("roy lichtenstein, drowning girl, 1963", "Drowning Girl", ROY),
    ("THE PERSISTENCE OF MEMORY, by Salvador Dali.", "Persistence of Memory", "Salvador Dalí"),
    ("Salvador Dalí: Persistence of Memory", "The Persistence of Memory", "Salvador Dalí"),
    ("Robert Delaunay, Fenêtres sur la ville", "Fenetres sur la ville", "Robert Delaunay"),
    ("Robert Delaunay, Rythme n° 1, 1938, a panel for the Salon des Tuileries.", "Rythme n°1", "Robert Delaunay"),
    ("Claude Monet, Coquelicots, 1873", "Coquelicots (The Poppies)", "Claude Monet"),
    ("Joseph Mallord William Turner, Rain, Steam and Speed", "Rain, Steam & Speed", "Joseph Mallord William Turner"),
    ("Bed is a 1955 work by Robert Rauschenberg", "Bed", "Robert Rauschenberg"),
    ("Jan Brueghel the Elder, Winter Landscape", "Winter Landscape", "Jan Brueghel the Elder"),
    ("Tiffany Studios, Wisteria Lamp", "Wisteria Lamp", "Tiffany Studios"),
    ("葛飾北斎 神奈川沖浪裏", "神奈川沖浪裏", "葛飾北斎"),
]

#: The artist's own given name, in other words than the proposal's.
THEIR_OWN_GIVEN_NAME = [
    ("Frederic Edwin Church, Niagara, 1857", "Niagara", "Frederic Church"),
    ("Pablo Ruiz Picasso, Guernica", "Guernica", "Pablo Picasso"),
    ("Curator Roy Lichtenstein, Whaam!", WHAAM, ROY),
    ("R. Delaunay, Rythme, 1938", "Rythme", "Robert Delaunay"),
    ("MC Escher: Castrovalva", "Castrovalva", "M. C. Escher"),
    ("M.C. Escher: Castrovalva", "Castrovalva", "MC Escher"),
    ("Maurits Cornelis Escher, Castrovalva", "Castrovalva", "M. C. Escher"),
    ("J.M.W. Turner, Rain, Steam and Speed, 1844", "Rain, Steam and Speed", "JMW Turner"),
    ("J. M. W. Turner, Rain, Steam and Speed, 1844", "Rain, Steam and Speed", "JMW Turner"),
    ("Londoner JMW Turner, Rain, Steam and Speed, 1844", "Rain, Steam and Speed", "J. M. W. Turner"),
    ("William Turner, Rain, Steam and Speed, 1844", "Rain, Steam and Speed", "J. M. W. Turner"),
    ("JMW Turner, Rain, Steam and Speed, 1844", "Rain, Steam and Speed", "Joseph Mallord William Turner"),
    ("William Turner, Rain, Steam and Speed, 1844", "Rain, Steam and Speed", "JMW Turner"),
    ("Jean Michel Basquiat, Hollywood Africans", "Hollywood Africans", "Jean-Michel Basquiat"),
    ("Sonia Delaunay and her husband R. Delaunay, whose Rythme hangs here", "Rythme", "Robert Delaunay"),
]

#: The surname alone, which the page gives to nobody else.
THE_SURNAME_ALONE = [
    ("Lichtenstein's Whaam! hangs at Tate.", WHAAM, ROY),
    ("In Lichtenstein's Whaam! a fighter plane fires", WHAAM, ROY),
    ("When Lichtenstein painted Whaam!", WHAAM, ROY),
    ("Whaam! By Lichtenstein", WHAAM, ROY),
    ("WHAAM! BY LICHTENSTEIN", WHAAM, ROY),
    ("In 1963 Lichtenstein painted Whaam!", WHAAM, ROY),
    ("The American artist Lichtenstein painted Whaam!", WHAAM, ROY),
    ("Artist Lichtenstein painted Whaam!", WHAAM, ROY),
    ("a canvas by the French Impressionist Monet, Poppies", "Poppies", "Claude Monet"),
    ("Pop Art\nLichtenstein, Whaam!", WHAAM, ROY),
    ("Drowning Girl\nLichtenstein, 1963", "Drowning Girl", ROY),
    ("On view at Tate Modern. Lichtenstein painted Whaam! in 1963.", WHAAM, ROY),
    ("Whaam!, Lichtenstein, 1963", WHAAM, ROY),
    ("Whaam!, Lichtenstein, Tate, London", WHAAM, ROY),
    ("Whaam! Lichtenstein, Oil and Magna on canvas", WHAAM, ROY),
    ("Whaam!, by Lichtenstein (Tate, 1966)", WHAAM, ROY),
    ("Whaam!: Lichtenstein, who painted it in 1963", WHAAM, ROY),
    ("Lichtenstein, American, 1923-1997. Whaam!", WHAAM, ROY),
    ("Lichtenstein, Drowning Girl; Whaam!", WHAAM, ROY),
    ("Monet, Poppies, 1873. Monet, Haystacks, 1890.", "Haystacks", "Claude Monet"),
    ("Warhol, Andy. Marilyn Diptych, 1962", "Marilyn Diptych", "Andy Warhol"),
    ("Church, Frederic Edwin. Niagara, 1857", "Niagara", "Frederic Church"),
    ("Unlike Lichtenstein's early work, Whaam! is a diptych", WHAAM, ROY),
    ("Lichtenstein, Whaam!, 1963. Critics such as Dorothy Lichtenstein disagreed.", WHAAM, ROY),
    ("絵画 Lichtenstein, Whaam!", WHAAM, ROY),
    ("1. Monet, Poppies, 1873", "Poppies", "Claude Monet"),
    ("Made in the USA. Lichtenstein painted Whaam! in 1963.", WHAAM, ROY),
    ("Sold at Christie's. Lichtenstein's Whaam! went to Tate.", WHAAM, ROY),
    ("Marilyn Diptych Warhol 1962", "Marilyn Diptych", "Andy Warhol"),
    ("Twombly, Leda and the Swan, 1962", "Leda and the Swan", "Cy Twombly"),
    ("Twombly, Wilder. 1961", "Wilder", "Cy Twombly"),
    ("Monet, The Japanese Footbridge, 1899", "The Japanese Footbridge", "Claude Monet"),
    ("Vermeer, The Milkmaid, c. 1660", "The Milkmaid", "Johannes Vermeer"),
    ("the version by de Kooning, Excavation", "Excavation", "Willem de Kooning"),
    ("Van Gogh, The Starry Night", "The Starry Night", "Vincent van Gogh"),
    ("O’Keeffe’s Black Iris", "Black Iris", "Georgia O'Keeffe"),
]


@pytest.mark.parametrize(("content", "title", "artist"), WRITTEN_WHOLE)
def test_a_page_that_writes_the_title_and_the_whole_name_names_the_work_however_it_sets_them(content, title, artist):
    assert names(content, title, artist) is True


@pytest.mark.parametrize(("content", "title", "artist"), THEIR_OWN_GIVEN_NAME)
def test_the_surname_beside_the_artists_own_given_name_names_them_in_whatever_form(content, title, artist):
    assert names(content, title, artist) is True


@pytest.mark.parametrize(("content", "title", "artist"), THE_SURNAME_ALONE)
def test_the_surname_alone_names_the_artist_where_the_page_gives_it_to_nobody_else(content, title, artist):
    assert names(content, title, artist) is True


@pytest.mark.parametrize(
    ("content", "title", "artist"),
    [
        ("Sonia Delaunay, Rythme, 1938", "Rythme", "Robert Delaunay"),
        ("Sonia Delaunay, Rythme, 1938. Delaunay was born in Ukraine.", "Rythme", "Robert Delaunay"),
        ("S. Delaunay, Rythme, 1938", "Rythme", "Robert Delaunay"),
        ("**Sonia** Delaunay, _Rythme_, 1938", "Rythme", "Robert Delaunay"),
        ("O. Lichtenstein, Whaam!, 1963", WHAAM, ROY),
        ("RICHARD LICHTENSTEIN, WHAAM!, 1963", WHAAM, ROY),
        ("A. Gentileschi, Judith and Her Maidservant", "Judith and Her Maidservant", "Orazio Gentileschi"),
        ("Mary A. Smith, Blue Field, 1950", "Blue Field", "John Smith"),
        ("JAN VAN RUISDAEL, WINTER LANDSCAPE", "Winter Landscape", "Jacob van Ruisdael"),
        ("JAN VAN RUISDAEL, WINTER LANDSCAPE", "Winter Landscape", "JACOB VAN RUISDAEL"),
        ("Orazio Gentileschi, Judith and Her Maidservant", "Judith and Her Maidservant", "Artemisia Gentileschi"),
        ("Agostino Carracci, Pietà", "Pietà", "Annibale Carracci"),
        ("Elaine de Kooning, Bullfight", "Bullfight", "Willem de Kooning"),
        ("Theo van Gogh, The Starry Night", "The Starry Night", "Vincent van Gogh"),
        ("Jean Arp, Composition", "Composition", "Sophie Taeuber-Arp"),
        ("Arp's Composition", "Composition", "Sophie Taeuber-Arp"),
        ("Jan Brueghel the Elder, Winter Landscape", "Winter Landscape", "Pieter Bruegel the Elder"),
        ("Rubens, The Judgement of Paris", "The Judgement of Paris", "Workshop of Rubens"),
        ("American Gothic, oil on wood", "American Gothic", "Grant Wood"),
        ("Vincent van Gogh, The Church at Auvers", "The Church at Auvers", "Frederic Edwin Church"),
        ("Titian, The Archangel Raphael and Tobias", "The Archangel Raphael and Tobias", "Raphael"),
    ],
)
def test_a_surname_the_page_gives_to_somebody_else_or_writes_as_a_word_does_not_name_the_artist(content, title, artist):
    assert names(content, title, artist) is False


@pytest.mark.parametrize(
    ("content", "title", "artist"),
    [
        ("Delaunay, Sonia. Rythme, 1938", "Rythme", "Robert Delaunay"),
        ("de Kooning, Elaine. Bullfight, 1959", "Bullfight", "Willem de Kooning"),
        ("Delaunay's Rythme, 1938, by Sonia Delaunay", "Rythme", "Robert Delaunay"),
        ("Raphael Soyer, Self-Portrait, 1927", "Self-Portrait", "Raphael"),
        ("Donald Judd, Untitled, 1968, acquired in 1974", "Untitled (1974)", "Donald Judd"),
    ],
)
def test_what_a_page_could_mean_either_way_is_a_yes(content, title, artist):
    """Chosen, and each is wrong. "Delaunay, Sonia." is written as "Monet, Poppies." is, and "Raphael Soyer" as
    "Raphael Sanzio" is. A rule that refused these refused those, and put *It may not exist* on works the page names;
    a wrong yes only leaves the card without the mark, and phase 2 still compares the artist with the holder's record.
    """
    assert names(content, title, artist) is True


@pytest.mark.parametrize(
    ("content", "artist", "named"),
    [
        ("Raphael, Self-Portrait, 1506", "Raphael", True),
        ("Self-Portrait by Raphael", "Raphael", True),
        ("Raphael's Self-Portrait", "Raphael", True),
        ("Raphael Self-Portrait 1506", "Raphael", True),
        ("Raphael Sanzio, Self-Portrait", "Raphael", True),
        ("Rembrandt van Rijn, Self-Portrait", "Rembrandt", True),
        ("Rembrandt Harmenszoon van Rijn, Self-Portrait", "Rembrandt", True),
        ("Pablo Picasso, Self-Portrait", "Picasso", True),
        ("葛飾北斎 富嶽三十六景 Self-Portrait", "葛飾北斎", True),
        ("Self-Portrait, oil on wood", "Wood", False),
    ],
)
def test_an_artist_of_one_name_is_named_by_it_written_as_a_name(content, artist, named):
    assert names(content, "Self-Portrait", artist) is named


@pytest.mark.parametrize(
    ("content", "named"),
    [
        ("Claes Oldenburg & Coosje van Bruggen, Spoonbridge and Cherry, 1988", True),
        ("Claes Oldenburg &amp; Coosje van Bruggen, Spoonbridge &amp; Cherry", True),
        ("Spoonbridge and Cherry, by Oldenburg and van Bruggen", True),
        ("Coosje van Bruggen and Claes Oldenburg: Spoonbridge and Cherry", True),
        ("Claes Oldenburg, Spoonbridge and Cherry, 1988", False),
    ],
)
def test_a_work_by_two_makers_is_named_where_each_of_them_is(content, named):
    assert names(content, "Spoonbridge and Cherry", "Claes Oldenburg and Coosje van Bruggen") is named


@pytest.mark.parametrize(
    ("content", "title"),
    [
        ("Roy Lichtenstein painted Drowning Girl in 1963.", WHAAM),
        ("Roy Lichtenstein made the Whaamburger poster.", WHAAM),
        ("Roy Lichtenstein slept in a bed of his own making.", "Bed"),
        ("Roy Lichtenstein, Girl with Ball", "Girl with Hair Ribbon"),
        ("Roy Lichtenstein", ""),
    ],
    ids=["another-work", "part-of-a-word", "an-ordinary-word", "part-of-the-title", "no-title"],
)
def test_a_page_about_the_artist_that_does_not_write_the_title_does_not_name_the_work(content, title):
    assert names(content, title, ROY) is False


def test_a_title_the_proposal_itself_writes_in_lower_case_is_found_in_lower_case():
    assert names("Roy Lichtenstein, crying girl; also blam, 1962", "blam", ROY) is True


@pytest.mark.parametrize(
    ("content", "title", "named"),
    [
        ("Donald Judd, Untitled, 1974", "Untitled (1974)", True),
        ("Donald Judd, Untitled, stainless steel, 1974", "Untitled, 1974", True),
        ("Donald Judd, Untitled, 1968; Untitled, 1974", "Untitled (1974)", True),
        ("Donald Judd, Untitled, 1968", "Untitled (1974)", False),
        ("Untitled, Donald Judd (American, 1928–1994), 1974", "Untitled (1974)", True),
        ("1974, Untitled, Donald Judd", "Untitled (1974)", True),
        ("Donald Judd, Untitled", "Untitled (1974)", False),
        ("Donald Judd, Untitled, 1968", "Untitled", True),
        ("Donald Judd, Untitled (Stack), 1967", "Untitled (Stack) (1967)", True),
        ("Donald Judd, Galvanized Stack, 1968", "Galvanized Stack (1967)", True),
    ],
)
def test_a_title_that_names_nothing_in_particular_carries_the_year_that_was_proposed(content, title, named):
    """And a title that names something is found whatever year is beside it, as the product's identity has it."""
    assert names(content, title, "Donald Judd") is named


@pytest.mark.parametrize(
    ("title", "artist"),
    [("1953", "Clyfford Still"), ("1953", None), ("Untitled", None), ("Untitled (1974)", ""), ("The Study", None)],
)
def test_a_title_no_page_can_be_read_for_has_no_answer(title, artist):
    """A page writes 1953 for a date, and some artist has an *Untitled*. The card says *Unchecked*, not that it may not exist."""
    assert names("Clyfford Still, 1953. Untitled, 1974. Study.", title, artist) is None


def test_a_number_with_a_word_beside_it_is_a_title_like_any_other():
    assert names("Clyfford Still, 1957-D No. 1, oil on canvas", "1957-D No. 1", "Clyfford Still") is True
    assert names("Clyfford Still, 1953, oil on canvas", "1957-D No. 1", "Clyfford Still") is False


def test_the_title_and_the_artist_must_stand_in_one_result_and_a_pages_title_is_part_of_it():
    apart = SearchResults([page("Whaam! is a 1963 diptych."), page("Roy Lichtenstein was born in New York.")])
    together = SearchResults([page("Nothing here."), page("A diptych of 1963.", title="Whaam! by Roy Lichtenstein")])
    across = SearchResults([page("Whaam! is a 1963 diptych.", title="Roy Lichtenstein | Tate")])
    anothers = SearchResults([page("Delaunay's Rythme, 1938", title="Sonia Delaunay | MoMA")])

    assert apart.name(title=WHAAM, artist=ROY) is False
    assert together.name(title=WHAAM, artist=ROY) is True
    assert across.name(title=WHAAM, artist=ROY) is True
    assert anothers.name(title="Rythme", artist="Robert Delaunay") is False


def test_the_end_of_a_pages_title_and_the_start_of_its_excerpt_are_not_one_name():
    results = SearchResults([page("Girl, by Roy Lichtenstein", title="Drowning")])

    assert results.name(title="Drowning Girl", artist=ROY) is False


@pytest.mark.parametrize("artist", [None, ""])
def test_a_work_with_no_artist_is_named_by_its_title_alone(artist):
    assert names("Whaam! is a 1963 diptych.", WHAAM, artist) is True
    assert names("A diptych of 1963.", WHAAM, artist) is False


@pytest.mark.parametrize("citations", [[], [page("")], [page(" \n", title="…")]], ids=["none", "empty", "no-words"])
def test_no_result_with_words_in_it_is_no_answer_rather_than_a_no(citations):
    assert SearchResults(citations).name(title=WHAAM, artist=ROY) is None


@pytest.mark.parametrize(
    ("artist", "parts"),
    [
        ("Roy Lichtenstein", ("Roy", "Lichtenstein")),
        ("Willem de Kooning", ("Willem de", "Kooning")),
        ("Sophie Taeuber-Arp", ("Sophie", "Taeuber-Arp")),
        ("Sir Christopher Le Brun PRA", ("Christopher Le", "Brun")),
        ("El Greco (Domenikos Theotokopoulos)", ("El", "Greco")),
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
def test_a_name_is_parted_only_where_it_is_one_persons(artist, parts):
    assert parted_name(artist) == parts


@pytest.mark.parametrize(
    ("title", "nothing"),
    [("Untitled", True), ("Untitled (1974)", True), ("The Study", True), ("Untitled (Stack)", False), ("Whaam!", False)],
)
def test_a_title_names_nothing_in_particular_where_nothing_but_a_date_is_added_to_it(title, nothing):
    assert names_nothing_in_particular(title) is nothing


@pytest.mark.parametrize(
    ("title", "number"), [("1953", True), ("No. 5", False), ("1957-D No. 1", False), ("Untitled (1974)", False), ("", False)]
)
def test_a_title_is_a_number_where_it_is_nothing_else(title, number):
    assert is_a_number(title) is number
