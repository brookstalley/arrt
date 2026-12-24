"""Where an artist sorts on the Artists index: by surname, the owner's ruling."""

import pytest

from arrt.library.services.artists import surname_key
from arrt.persistence.records import Artist


def an_artist(name, family_name=None):
    return Artist(id=f"id-{name}", name=name, family_name=family_name)


@pytest.mark.parametrize(
    ("name", "surname"),
    [
        ("Hans Holbein the Younger", "holbein"),
        ("Pieter Bruegel the Elder", "bruegel"),
        ("Vincent van Gogh", "gogh"),
        ("Anthony van Dyck", "dyck"),
        ("Leonardo da Vinci", "vinci"),
        ("Moche", "moche"),
        ("Salvador Dalí", "dali"),
        ("Martin Luther King Jr.", "king"),
    ],
)
def test_the_surname_is_the_last_word_once_a_generational_suffix_is_set_aside(name, surname):
    assert surname_key(an_artist(name))[0] == surname


def test_a_stored_family_name_wins_over_the_last_word():
    assert surname_key(an_artist("Zed Alpha", family_name="Zed"))[0] == "zed"


def test_a_name_that_is_only_a_suffix_word_still_sorts():
    """Nothing is left once the suffix goes, so the whole name is the key."""
    assert surname_key(an_artist("Jr."))[0] == "jr."


def test_shelf_order():
    names = ["Vincent van Gogh", "Hans Holbein the Younger", "Moche", "Salvador Dalí", "Charles Demuth"]

    shelved = sorted((an_artist(name) for name in names), key=surname_key)

    assert [artist.name for artist in shelved] == [
        "Salvador Dalí",
        "Charles Demuth",
        "Vincent van Gogh",
        "Hans Holbein the Younger",
        "Moche",
    ]


# -- Artworks' Sort > Artist files by the same surname ---------------------------

#: Names a naive split would file differently: a particle, a generational suffix, a single
#: name, an accent, a stored family name that is not the last word, two artists under one
#: surname, and a name whose last word sorts away from its first.
SHELVED = [
    ("Zoe Abbott", None),
    ("Anna Young", None),
    ("Bob Young", None),
    ("Vincent van Gogh", None),
    ("Hans Holbein the Younger", None),
    ("Martin Luther King Jr.", None),
    ("Salvador Dalí", None),
    ("Moche", None),
    ("Zed Alpha", "Abel"),
]


def _titles(listing):
    return [entry.artwork.title for entry in listing.entries]


def test_artworks_follow_the_order_the_artists_index_shelves_by(services):
    catalogue = services.catalogue
    # Titles run the opposite way to every artist order, so only the artist decides.
    for rank, (name, family_name) in enumerate(SHELVED):
        artist = catalogue.add_artist(name=name, family_name=family_name)
        catalogue.add_artwork(title=f"Work {len(SHELVED) - rank:02d}", artist_id=artist.id)
    catalogue.add_artwork(title="Work 00 unattributed")

    shelved = [entry.artist.name for entry in services.artists.index()]
    by_artist = catalogue.list_artworks(sort="artist")
    filed = [entry.artist.name if entry.artist else None for entry in by_artist.entries]

    assert filed == [*shelved, None]
    # And a naive split (the whole name as written) would not have: the check can fail.
    assert filed[:-1] != sorted(shelved, key=str.casefold)


def test_one_artists_works_keep_their_title_order_under_the_surname(services):
    catalogue = services.catalogue
    young = catalogue.add_artist(name="Anna Young")
    abbott = catalogue.add_artist(name="Zoe Abbott")
    catalogue.add_artwork(title="B", artist_id=young.id)
    catalogue.add_artwork(title="A", artist_id=young.id)
    catalogue.add_artwork(title="C", artist_id=abbott.id)

    assert _titles(catalogue.list_artworks(sort="artist")) == ["C", "A", "B"]


def test_select_all_follows_the_surname_order_too(services):
    catalogue = services.catalogue
    young = catalogue.add_artist(name="Anna Young")
    abbott = catalogue.add_artist(name="Zoe Abbott")
    first = catalogue.add_artwork(title="A", artist_id=young.id)
    second = catalogue.add_artwork(title="B", artist_id=abbott.id)

    assert list(catalogue.matching_ids_in_order(sort="artist")) == [second.id, first.id]


def test_the_sql_function_is_registered_deterministic_with_two_arguments(store):
    rows = store._store.select_rows("SELECT narg, flags FROM pragma_function_list WHERE name = 'surname_fold'")

    assert [row["narg"] for row in rows] == [2]
    # SQLITE_DETERMINISTIC is bit 0x800.
    assert rows[0]["flags"] & 0x800
