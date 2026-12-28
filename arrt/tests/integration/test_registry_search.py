"""The registry's half of one-world search, over the real HTTP surface.

Ruling 2: the top-bar search covers the library and the registry together, each
match with its state. This drives `GET /api/registry/search` through every state
with a fake registry installed where the entry point would build Wikidata's.
"""

import httpx
import pytest
from fakes import FakeRegistry

from arrt.library.registry import RegistryCreator, RegistryPerson, RegistryWorkMatch
from arrt.persistence.records import AcquisitionMethod, FetchStatus, RightsStatus, SourceClass

ROTHKO = "Q160149"
DALI = "Q5577"
HOPPER = "Q203401"
HELD_ROTHKO = "Q20270685"


@pytest.fixture
def registry():
    return FakeRegistry(
        people={
            "rothko": [RegistryPerson(qid=ROTHKO, label="Mark Rothko", born=1903, died=1970)],
            "dali": [RegistryPerson(qid=DALI, label="Salvador Dalí", born=1904, died=1989)],
            "hopper": [RegistryPerson(qid=HOPPER, label="Edward Hopper", born=1882, died=1967)],
        },
        matches={
            # A title search: the name search finds nobody, and the maker is held.
            "persistence": [
                RegistryWorkMatch(
                    qid="Q25729",
                    title="The Persistence of Memory",
                    sitelinks=48,
                    creator=RegistryCreator(qid=DALI, name="Salvador Dalí"),
                )
            ],
            "rothko": [
                RegistryWorkMatch(
                    qid="Q2956755", title="Rothko Chapel", sitelinks=13, creator=RegistryCreator(qid=ROTHKO, name="Mark Rothko")
                ),
                RegistryWorkMatch(qid=HELD_ROTHKO, title="Untitled (Purple, White, and Red)", sitelinks=0),
            ],
            "hopper": [
                RegistryWorkMatch(
                    qid="Q912097",
                    title="Nighthawks",
                    sitelinks=40,
                    image="https://commons.wikimedia.org/wiki/Special:FilePath/N.jpg",
                    creator=RegistryCreator(qid=HOPPER, name="Edward Hopper"),
                )
            ],
            "dali": [
                RegistryWorkMatch(
                    qid="Q25729",
                    title="The Persistence of Memory",
                    sitelinks=48,
                    image="https://commons.wikimedia.org/wiki/Special:FilePath/P.jpg",
                    creator=RegistryCreator(qid=DALI, name="Salvador Dalí"),
                )
            ],
        },
    )


@pytest.fixture
def held(services, service):
    rothko = service.add_artist(name="Mark Rothko", born=1903, died=1970)
    kept = service.add_artwork(title="Untitled (Purple, White, and Red)", artist_id=rothko.id)
    services.identity.set_work_identity(kept.id, HELD_ROTHKO)
    services.identity.set_artist_identity(rothko.id, ROTHKO)
    return rothko, kept


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


def _search(http, q, **params):
    return http.get("/api/registry/search", params={"q": q, **params}).raise_for_status().json()


def test_artists_and_works_come_back_marked_where_the_library_holds_them(http, held):
    rothko, kept = held

    found = _search(http, "rothko", prefix="true")

    assert found["state"] == "known"
    assert found["artists"] == [
        {"qid": ROTHKO, "name": "Mark Rothko", "born": 1903, "died": 1970, "artist_id": rothko.id, "in_review": None}
    ]
    assert [(w["title"], w["held_artwork_ids"]) for w in found["works"]] == [
        ("Rothko Chapel", []),
        ("Untitled (Purple, White, and Red)", [kept.id]),
    ]
    assert found["works"][0]["creator"] == {"qid": ROTHKO, "name": "Mark Rothko", "artist_id": rothko.id}


def test_an_unheld_match_carries_no_library_ids(http, held):
    found = _search(http, "hopper")

    assert found["artists"][0]["artist_id"] is None
    assert found["works"][0]["held_artwork_ids"] == []
    assert found["works"][0]["creator"]["artist_id"] is None
    assert found["works"][0]["image"].startswith("https://commons.wikimedia.org/wiki/Special:FilePath/")


def test_a_held_artist_and_work_carrying_no_qid_are_one_row_each(http, store):
    """As the seeded library meets it: Dalí and *The Persistence of Memory* are held, with no QID.

    By name and life dates, and by title and artist, they are the registry's rows,
    so neither is offered again as not held. The work's maker is the same item as
    the artist found, so it links to the same library artist.
    """
    dali = next(artist for artist in store.list_artists() if artist.name == "Salvador Dalí")

    found = _search(http, "dali")

    assert found["artists"][0]["artist_id"] == dali.id
    assert len(found["works"][0]["held_artwork_ids"]) == 1
    assert found["works"][0]["creator"]["artist_id"] == dali.id


def test_the_last_word_is_a_prefix_only_when_asked(http, registry):
    _search(http, "rothko", prefix="true")
    _search(http, "dali")

    assert registry.matched == [("rothko", True), ("dali", False)]


def test_a_query_is_cut_into_words_before_it_is_asked(http, registry):
    """Search syntax is not words: `:` and `"` never reach the registry."""
    _search(http, 'haswbstatement:P31="Q5" rothko')

    assert registry.matched == [("haswbstatement P31 Q5 rothko", False)]


def test_a_leading_hyphen_is_not_kept_and_does_not_count_as_a_letter(http, registry):
    """The index reads `-snow` as "not snow"; the service cuts words from their first letter."""
    _search(http, "-snow rothko")
    found = _search(http, "-ab")

    assert registry.matched == [("snow rothko", False)]
    assert found["state"] == "too_short"


def test_the_same_query_is_asked_once(http, registry):
    _search(http, "Dali")
    _search(http, "dalí")

    assert registry.matched == [("Dali", False)]


@pytest.mark.parametrize("q", ["", "da", " d a "])
def test_fewer_than_three_letters_asks_nothing(http, registry, q):
    found = _search(http, q)

    assert (found["state"], found["artists"], found["works"]) == ("too_short", [], [])
    assert registry.matched == []
    assert registry.searched == []


def test_an_outage_says_so_and_is_not_remembered(http, registry):
    registry.failing = True
    found = _search(http, "dali")
    assert (found["state"], found["works"]) == ("unavailable", [])
    assert "could not be searched" in found["note"]

    registry.failing = False
    assert _search(http, "dali")["state"] == "known"


class TestWithNoRegistryConfigured:
    @pytest.fixture
    def registry(self):
        return None

    def test_it_says_only_the_library_is_searched(self, http):
        found = _search(http, "dali")

        assert found["state"] == "not_configured"
        # In the household's words, naming no setting: the search results page
        # shows it (not WIKIDATA_USER_AGENT).
        assert found["note"] == "Wikidata is not configured on this server, so only your collection is searched."


def test_a_wide_search_asks_for_the_results_pages_longer_list_and_is_remembered_apart(http, registry):
    registry.people["dali"] = [RegistryPerson(qid=f"Q{n}", label=f"Dalí {n}") for n in range(1, 13)]

    narrow = _search(http, "dali")
    wide = _search(http, "dali", wide="true")

    assert (len(narrow["artists"]), len(wide["artists"])) == (3, 10)
    assert registry.matched == [("dali", False), ("dali", False)]
    assert registry.limits == [5, 40]


def test_a_work_says_when_it_was_made_and_whether_the_words_are_its_name(http, registry):
    registry.matches["the kiss"] = [
        RegistryWorkMatch(qid="Q698487", title="The Kiss", sitelinks=60, year=1908, named=True),
        RegistryWorkMatch(qid="Q626926", title="V-J Day in Times Square", sitelinks=40),
    ]

    works = _search(http, "the kiss", wide="true")["works"]

    assert [(work["title"], work["year"], work["named"]) for work in works] == [
        ("The Kiss", 1908, True),
        ("V-J Day in Times Square", None, False),
    ]


def test_one_picture_under_one_name_is_one_result(http, registry):
    """Wikidata keeps an item for a work and another for its copy, and both name the one photograph."""
    picture = "https://commons.wikimedia.org/wiki/Special:FilePath/A.jpg"
    registry.matches["adam"] = [
        RegistryWorkMatch(qid="Q500242", title="The Creation of Adam", sitelinks=61, image=picture),
        RegistryWorkMatch(qid="Q9", title="The Creation of Adam", sitelinks=0, image=picture),
        RegistryWorkMatch(qid="Q8", title="The Creation of Adam", sitelinks=0),
    ]

    assert [work["qid"] for work in _search(http, "adam", wide="true")["works"]] == ["Q500242", "Q8"]


def test_a_works_maker_the_library_holds_links_there_though_the_name_search_found_nobody(http, services, service):
    dali = service.add_artist(name="Salvador Dalí", born=1904, died=1989)
    services.identity.set_artist_identity(dali.id, DALI)

    found = _search(http, "persistence")

    assert found["artists"] == []
    assert found["works"][0]["creator"] == {"qid": DALI, "name": "Salvador Dalí", "artist_id": dali.id}


def test_a_held_work_names_the_held_work_there_is_a_picture_of_and_none_without_one(http, held, services, service):
    """The search says which held work there is a picture of.

    A held row folded in from Wikidata's results is drawn without the library's
    own listing, so the page cannot read `image.available` for it; without this
    it asked for a thumbnail the server refuses instead of saying *No picture*.
    Two held works name one item here and only the second holds a master: the
    answer names it, not the first of `held_artwork_ids`.
    """
    rothko, kept = held

    assert [w["pictured_artwork_id"] for w in _search(http, "rothko")["works"]] == [None, None]

    twin = service.add_artwork(title="Untitled (Purple, White, and Red)", artist_id=rothko.id)
    services.identity.set_work_identity(twin.id, HELD_ROTHKO)
    _give_a_master(service, twin)

    works = _search(http, "rothko", wide="true")["works"]
    assert [(sorted(w["held_artwork_ids"]), w["pictured_artwork_id"]) for w in works] == [
        ([], None),
        (sorted([kept.id, twin.id]), twin.id),
    ]


def test_which_held_work_pictures_a_match_is_the_catalogues_answer(http, held, services, service, monkeypatch):
    """The search asks `CatalogueService.pictured`, the one owner of that question, and says what it answers."""
    _rothko, kept = held
    asked = []

    def pictured(artwork_ids):
        asked.append(sorted(artwork_ids))
        return artwork_ids[0]

    monkeypatch.setattr(services.catalogue, "pictured", pictured)

    works = _search(http, "rothko", wide="true")["works"]

    assert asked == [[kept.id]]
    assert [w["pictured_artwork_id"] for w in works if w["held_artwork_ids"]] == [kept.id]


def _give_a_master(service, work):
    """A work's master on record, as a finished fetch leaves it."""
    source = service.add_source(
        artwork_id=work.id,
        url=f"https://museum.example/{work.id}",
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        rights_status=RightsStatus.PUBLIC_DOMAIN,
        is_primary=True,
    )
    service.record_original(
        artwork_id=work.id,
        source_id=source.id,
        path=f"raw/{work.id}.tif",
        width=6000,
        height=4000,
        byte_size=90_000_000,
        content_hash=f"hash-{work.id}",
        fetch_status=FetchStatus.OK,
    )
