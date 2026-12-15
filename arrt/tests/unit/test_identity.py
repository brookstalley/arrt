"""Matching held works and artists to Wikidata, and the curator's word over it.

Every rule here leans towards storing nothing, because a wrong QID marks the
wrong work *Held* on an artist's page. The cases are the ones
`wikidata-findings.md` measured on the owner's catalogue: generic titles, two
painters sharing a name, and a culture whose name a search turns into a person.
"""

import logging
from dataclasses import replace

import pytest
from fakes import FakeRegistry

from arrt.library.registry import RegistryPerson, RegistryUnavailable
from arrt.library.registry.identifiers import IdentifierScheme
from arrt.library.services.identity import IdentityService, MatchMemory
from arrt.persistence.records import AcquisitionMethod, IdentitySetBy, RightsStatus, SourceClass
from arrt.services.errors import ServiceError


def artic(number: int) -> str:
    return f"https://www.artic.edu/artworks/{number}/a-slug"


@pytest.fixture
def add_work(service):
    def _add(title, *, artist=None, urls=()):
        work = service.add_artwork(title=title, artist_id=None if artist is None else artist.id)
        for url in urls:
            service.add_source(
                artwork_id=work.id,
                url=url,
                provider="artic",
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DIRECT_HTTP,
                rights_status=RightsStatus.PUBLIC_DOMAIN,
            )
        return work

    return _add


def identity(store, registry):
    return IdentityService(store, registry)


class TestWorks:
    def test_a_work_is_matched_through_its_museum_identifier(self, store, service, add_work):
        rothko = service.add_artist(name="Mark Rothko", born=1903, died=1970)
        work = add_work("Untitled (Purple, White, and Red)", artist=rothko, urls=[artic(100472)])
        registry = FakeRegistry(items={(IdentifierScheme.ARTIC, "100472"): {"Q20270685"}})

        report = identity(store, registry).match()

        assert (store.get_artwork(work.id).wikidata_qid, store.get_artwork(work.id).wikidata_qid_set_by) == (
            "Q20270685",
            IdentitySetBy.MATCHED,
        )
        assert report.works_matched == 1

    def test_two_untitled_works_by_one_artist_each_get_their_own_item(self, store, service, add_work):
        """The title cannot tell them apart; the identifiers can."""
        rothko = service.add_artist(name="Mark Rothko", born=1903, died=1970)
        first = add_work("Untitled", artist=rothko, urls=[artic(1)])
        second = add_work("Untitled", artist=rothko, urls=[artic(2)])
        registry = FakeRegistry(items={(IdentifierScheme.ARTIC, "1"): {"Q1"}, (IdentifierScheme.ARTIC, "2"): {"Q2"}})

        identity(store, registry).match()

        assert [store.get_artwork(w.id).wikidata_qid for w in (first, second)] == ["Q1", "Q2"]

    def test_an_untitled_work_with_no_identifier_stores_nothing_whatever_the_registry_holds(self, store, service, add_work):
        rothko = service.add_artist(name="Mark Rothko", born=1903, died=1970)
        work = add_work("Untitled", artist=rothko, urls=["https://museum.example/untitled"])
        registry = FakeRegistry(items={(IdentifierScheme.ARTIC, "1"): {"Q1"}})

        report = identity(store, registry).match()

        assert store.get_artwork(work.id).wikidata_qid is None
        assert report.works_without_identifier == 1

    def test_two_sources_naming_different_items_store_nothing(self, store, service, add_work):
        work = add_work(
            "Target",
            urls=[artic(1), "https://artsandculture.google.com/asset/target/AbC123"],
        )
        registry = FakeRegistry(items={(IdentifierScheme.ARTIC, "1"): {"Q1"}, (IdentifierScheme.GOOGLE_ARTS, "AbC123"): {"Q2"}})

        report = identity(store, registry).match()

        assert store.get_artwork(work.id).wikidata_qid is None
        assert report.works_ambiguous == ("Target",)

    def test_one_identifier_naming_two_items_stores_nothing(self, store, add_work):
        work = add_work("Seascape", urls=[artic(1)])
        registry = FakeRegistry(items={(IdentifierScheme.ARTIC, "1"): {"Q1", "Q2"}})

        identity(store, registry).match()

        assert store.get_artwork(work.id).wikidata_qid is None

    def test_an_identifier_the_registry_does_not_know_stores_nothing(self, store, add_work):
        work = add_work("Blue Half Circle", urls=[artic(1)])

        report = identity(store, FakeRegistry()).match()

        assert store.get_artwork(work.id).wikidata_qid is None
        assert report.works_unknown == 1


class TestArtists:
    def test_the_one_creator_of_their_matched_works_is_the_artist(self, store, service, add_work):
        """No name search at all: the identifier's certainty carries over."""
        kline = service.add_artist(name="Franz Kline")
        add_work("Painting", artist=kline, urls=[artic(102581)])
        registry = FakeRegistry(
            items={(IdentifierScheme.ARTIC, "102581"): {"Q20266396"}},
            creators={"Q20266396": {"Q374492"}},
        )

        identity(store, registry).match()

        assert store.get_artist(kline.id).wikidata_qid == "Q374492"
        assert registry.searched == []

    def test_when_their_works_name_two_creators_only_those_two_are_candidates(self, store, service, add_work):
        """A collaboration, or a workshop piece: the name search may not reach outside it."""
        artist = service.add_artist(name="Robert Delaunay", born=1885, died=1941)
        add_work("Rhythm", artist=artist, urls=[artic(1)])
        add_work("Windows", artist=artist, urls=[artic(2)])
        registry = FakeRegistry(
            items={(IdentifierScheme.ARTIC, "1"): {"Q1"}, (IdentifierScheme.ARTIC, "2"): {"Q2"}},
            creators={"Q1": {"QA"}, "Q2": {"QB"}},
            people={"Robert Delaunay": [RegistryPerson(qid="QC", label="Robert Delaunay", born=1885, died=1941)]},
        )

        report = identity(store, registry).match()

        assert store.get_artist(artist.id).wikidata_qid is None
        assert report.artists_unknown == ("Robert Delaunay",)

    def test_a_namesake_is_told_apart_by_life_dates(self, store, service):
        miro = service.add_artist(name="Joan Miró", born=1893, died=1983)
        registry = FakeRegistry(
            people={
                "Joan Miró": [
                    RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983),
                    RegistryPerson(qid="Q58984496", label="Joan Lawrence"),
                ]
            }
        )

        identity(store, registry).match()

        assert store.get_artist(miro.id).wikidata_qid == "Q152384"

    def test_one_item_is_never_given_to_two_artists(self, store, service):
        """Two catalogue records of one person both match; the second is reported, not given the same QID."""
        first = service.add_artist(name="Joan Miró", born=1893, died=1983)
        second = service.add_artist(name="Joan Miró", born=1893, died=1983)
        registry = FakeRegistry(people={"Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983)]})

        report = identity(store, registry).match()

        qids = [store.get_artist(artist.id).wikidata_qid for artist in (first, second)]
        assert qids.count("Q152384") == 1
        assert qids.count(None) == 1
        assert report.artists_ambiguous == ("Joan Miró",)

    def test_an_item_a_curator_gave_one_artist_is_not_matched_to_another(self, store, service):
        held = service.add_artist(name="Joan Miró", born=1893, died=1983)
        identity(store, None).set_artist_identity(held.id, "Q152384")
        twin = service.add_artist(name="Joan Miró", born=1893, died=1983)
        registry = FakeRegistry(people={"Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983)]})

        identity(store, registry).match()

        assert store.get_artist(twin.id).wikidata_qid is None

    def test_a_name_alone_is_never_enough(self, store, service):
        """*Moche* is a culture; the search finds one painter born in 1633."""
        moche = service.add_artist(name="Moche")
        registry = FakeRegistry(people={"Moche": [RegistryPerson(qid="Q515222", label="Frederik de Moucheron", born=1633)]})

        report = identity(store, registry).match()

        assert store.get_artist(moche.id).wikidata_qid is None
        assert report.artists_undated == ("Moche",)

    def test_dates_that_disagree_match_nothing(self, store, service):
        andrieu = service.add_artist(name="Pierre Andrieu", born=1821, died=1892)
        registry = FakeRegistry(
            people={"Pierre Andrieu": [RegistryPerson(qid="Q1", label="Pierre Andrieu", born=1567, died=1633)]}
        )

        report = identity(store, registry).match()

        assert store.get_artist(andrieu.id).wikidata_qid is None
        assert report.artists_unknown == ("Pierre Andrieu",)

    def test_two_candidates_whose_dates_both_agree_match_nothing(self, store, service):
        artist = service.add_artist(name="John Smith", born=1900)
        registry = FakeRegistry(
            people={
                "John Smith": [
                    RegistryPerson(qid="Q1", label="John Smith", born=1900),
                    RegistryPerson(qid="Q2", label="John Smith", born=1901),
                ]
            }
        )

        report = identity(store, registry).match()

        assert store.get_artist(artist.id).wikidata_qid is None
        assert report.artists_ambiguous == ("John Smith",)

    def test_an_artist_matched_while_the_work_title_matches_nothing(self, store, service, add_work):
        """The artist is found and the work is not: the two are independent."""
        dali = service.add_artist(name="Salvador Dalí", born=1904, died=1989)
        work = add_work("Untitled (Desert Landscape)", artist=dali, urls=[artic(999)])
        registry = FakeRegistry(
            people={"Salvador Dalí": [RegistryPerson(qid="Q5577", label="Salvador Dalí", born=1904, died=1989)]}
        )

        identity(store, registry).match()

        assert store.get_artist(dali.id).wikidata_qid == "Q5577"
        assert store.get_artwork(work.id).wikidata_qid is None


class TestTheCuratorsWord:
    def test_a_qid_set_by_hand_is_never_overwritten(self, store, service, add_work):
        work = add_work("Painting", urls=[artic(1)])
        IdentityService(store, None).set_work_identity(work.id, "Q42")
        registry = FakeRegistry(items={(IdentifierScheme.ARTIC, "1"): {"Q1"}})

        identity(store, registry).match()

        assert (store.get_artwork(work.id).wikidata_qid, store.get_artwork(work.id).wikidata_qid_set_by) == (
            "Q42",
            IdentitySetBy.CURATOR,
        )

    def test_a_curators_none_is_never_filled(self, store, service, add_work):
        artist = service.add_artist(name="Joan Miró", born=1893, died=1983)
        IdentityService(store, None).set_artist_identity(artist.id, None)
        registry = FakeRegistry(people={"Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893)]})

        identity(store, registry).match()

        assert store.get_artist(artist.id).wikidata_qid is None
        assert registry.searched == []

    def test_a_second_pass_against_a_changed_registry_overwrites_nothing(self, store, service, add_work):
        """Idempotent with the inputs varied, not just repeated: a match stands until somebody changes it."""
        work = add_work("Painting", urls=[artic(1)])
        identity(store, FakeRegistry(items={(IdentifierScheme.ARTIC, "1"): {"Q1"}})).match()

        report = identity(store, FakeRegistry(items={(IdentifierScheme.ARTIC, "1"): {"Q2"}})).match()

        assert store.get_artwork(work.id).wikidata_qid == "Q1"
        assert report.works_matched == 0

    def test_a_qid_is_checked_and_normalised(self, store, add_work):
        work = add_work("Painting")
        service = IdentityService(store, None)

        assert service.set_work_identity(work.id, " q160149 ").wikidata_qid == "Q160149"
        with pytest.raises(ServiceError, match="not a Wikidata item id"):
            service.set_work_identity(work.id, "https://www.wikidata.org/wiki/Q160149")

    def test_matching_without_a_registry_says_wikidata_is_not_set_up_and_names_no_setting(self, store):
        with pytest.raises(ServiceError, match="not set up") as refused:
            IdentityService(store, None).match()
        assert "WIKIDATA_USER_AGENT" not in str(refused.value)


class WhileAsking(FakeRegistry):
    """A registry that does something to the catalogue while it answers, as a curator may while the server matches."""

    def __init__(self, *, while_identifiers=None, while_searching=None, **tables):
        super().__init__(**tables)
        self._while_identifiers = while_identifiers
        self._while_searching = while_searching

    def works_by_identifier(self, scheme, values):
        if self._while_identifiers is not None:
            self._while_identifiers()
        return super().works_by_identifier(scheme, values)

    def people_named(self, name):
        if self._while_searching is not None:
            self._while_searching(name)
        return super().people_named(name)


class WhileLabelling(FakeRegistry):
    """A registry that does something to the catalogue while it checks that an item exists."""

    def __init__(self, *, while_labelling, **tables):
        super().__init__(**tables)
        self._while_labelling = while_labelling

    def label_of(self, qid):
        self._while_labelling()
        return super().label_of(qid)


class TestWhatChangesWhileTheRegistryAnswers:
    """The server matches while curators work: a write lands on the record as it is when written, or not at all."""

    def test_a_qid_a_curator_gives_a_work_while_it_is_asked_about_stands(self, store, add_work):
        work = add_work("Painting", urls=[artic(1)])
        registry = WhileAsking(
            items={(IdentifierScheme.ARTIC, "1"): {"Q1"}},
            while_identifiers=lambda: IdentityService(store, None).set_work_identity(work.id, "Q42"),
        )

        report = identity(store, registry).match()

        assert (store.get_artwork(work.id).wikidata_qid, store.get_artwork(work.id).wikidata_qid_set_by) == (
            "Q42",
            IdentitySetBy.CURATOR,
        )
        assert report.works_matched == 0

    def test_a_work_retitled_while_it_is_asked_about_keeps_its_new_title(self, store, add_work):
        work = add_work("Painting", urls=[artic(1)])
        registry = WhileAsking(
            items={(IdentifierScheme.ARTIC, "1"): {"Q1"}},
            while_identifiers=lambda: store.update_artwork(replace(store.get_artwork(work.id), title="Painting No. 7")),
        )

        identity(store, registry).match()

        assert (store.get_artwork(work.id).title, store.get_artwork(work.id).wikidata_qid) == ("Painting No. 7", "Q1")

    def test_a_source_added_while_a_work_is_asked_about_leaves_it_for_the_next_pass(self, store, service, add_work):
        """Every identifier must name the one item, and the new one was never asked about."""
        work = add_work("Target", urls=[artic(1)])
        registry = WhileAsking(
            items={(IdentifierScheme.ARTIC, "1"): {"Q1"}, (IdentifierScheme.ARTIC, "2"): {"Q2"}},
            while_identifiers=lambda: service.add_source(
                artwork_id=work.id,
                url=artic(2),
                provider="artic",
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DIRECT_HTTP,
                rights_status=RightsStatus.PUBLIC_DOMAIN,
            ),
        )

        identity(store, registry).match()

        assert store.get_artwork(work.id).wikidata_qid is None

    @pytest.mark.parametrize("curators_qid", ["Q42", None], ids=["a-qid", "none"])
    def test_a_curators_word_on_an_artist_while_their_name_is_searched_stands(self, store, service, curators_qid):
        miro = service.add_artist(name="Joan Miró", born=1893, died=1983)
        registry = WhileAsking(
            people={"Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983)]},
            while_searching=lambda _name: IdentityService(store, None).set_artist_identity(miro.id, curators_qid),
        )

        report = identity(store, registry).match()

        assert (store.get_artist(miro.id).wikidata_qid, store.get_artist(miro.id).wikidata_qid_set_by) == (
            curators_qid,
            IdentitySetBy.CURATOR,
        )
        assert report.artists_matched == 0

    def test_an_artist_whose_years_change_while_searched_is_left_for_the_next_pass_which_asks_with_the_new_ones(
        self, store, service
    ):
        miro = service.add_artist(name="Joan Miró", born=1893, died=1983)
        corrected = []

        def correct_the_years(_name):
            if not corrected:
                corrected.append(True)
                store.update_artist(replace(store.get_artist(miro.id), born=1950, died=None))

        registry = WhileAsking(
            people={"Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983)]},
            while_searching=correct_the_years,
        )
        memory = MatchMemory(interval_seconds=100, clock=lambda: 1000.0)

        identity(store, registry).match(memory=memory)
        assert store.get_artist(miro.id).wikidata_qid is None

        # Inside the interval, and asked again: what it was asked with is not what it is.
        identity(store, registry).match(memory=memory)
        assert registry.searched == ["Joan Miró", "Joan Miró"]
        assert store.get_artist(miro.id).wikidata_qid is None


class TestTheCuratorAndTheMatcherAtOnce:
    def test_an_item_the_matcher_gives_another_artist_while_it_is_checked_is_refused_to_the_curator(self, store, service):
        """The matcher writes from the sweep's thread; while the curator's QID is
        checked with the registry it may give that item to someone else, and two
        artists must never end up holding one item."""
        kline = service.add_artist(name="Franz Kline")
        other = service.add_artist(name="F. Kline")

        def matcher_writes_kline():
            current = store.get_artist(kline.id)
            store.update_artist(replace(current, wikidata_qid="Q374492", wikidata_qid_set_by=IdentitySetBy.MATCHED))

        registry = WhileLabelling(while_labelling=matcher_writes_kline)

        with pytest.raises(ServiceError, match="already has Q374492"):
            IdentityService(store, registry).set_artist_identity(other.id, "Q374492")

        assert store.get_artist(other.id).wikidata_qid is None
        assert store.get_artist(kline.id).wikidata_qid == "Q374492"


class TestARegistryThatFailsPartWay:
    def test_the_artists_decided_before_it_are_written_and_the_rest_are_asked_next_pass(self, store, service, add_work, caplog):
        """Artists are searched in name order: Miró's search answers before Dalí's fails.

        Miró is written and remembered, so a registry that throttles at the same
        point every pass still makes progress; Dalí, never answered, is asked at
        the next pass, inside the interval.
        """
        miro = service.add_artist(name="Joan Miró", born=1893, died=1983)
        dali = service.add_artist(name="Salvador Dalí", born=1904, died=1989)
        work = add_work("Painting", urls=[artic(1)])
        failing = {"Salvador Dalí"}

        def fail_on_dali(name):
            if name in failing:
                raise RegistryUnavailable("Wikidata answered HTTP 503.")

        registry = WhileAsking(
            items={(IdentifierScheme.ARTIC, "1"): {"Q1"}},
            people={
                "Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983)],
                "Salvador Dalí": [RegistryPerson(qid="Q5577", label="Salvador Dalí", born=1904, died=1989)],
            },
            while_searching=fail_on_dali,
        )
        memory = MatchMemory(interval_seconds=100, clock=lambda: 1000.0)
        announced = []
        service_ = IdentityService(store, registry, on_changed=lambda: announced.append(True))

        with caplog.at_level(logging.INFO, logger="arrt.library.services.identity"), pytest.raises(RegistryUnavailable):
            service_.match(memory=memory)

        [line] = [record for record in caplog.records if getattr(record, "event", None) == "identity.matched"]
        assert (line.interrupted, line.works_matched, line.artists_matched) == (True, 1, 1)
        assert registry.searched == ["Joan Miró"]
        assert [store.get_artist(artist.id).wikidata_qid for artist in (miro, dali)] == ["Q152384", None]
        assert store.get_artwork(work.id).wikidata_qid == "Q1"
        assert announced == [True]

        failing.clear()
        service_.match(memory=memory)

        assert registry.searched == ["Joan Miró", "Salvador Dalí"], "Miró is not asked again; Dalí is"
        assert store.get_artist(dali.id).wikidata_qid == "Q5577"

    def test_a_first_artist_question_that_fails_still_counts_the_works_matched(self, store, service, add_work, caplog):
        """The works half wrote its match; the pass's line must say so though the artists' half never began."""
        kline = service.add_artist(name="Franz Kline", born=1910, died=1962)
        work = add_work("Painting", artist=kline, urls=[artic(1)])

        class CreatorsFail(FakeRegistry):
            def creators_of(self, qids):
                raise RegistryUnavailable("Wikidata answered HTTP 503.")

        registry = CreatorsFail(items={(IdentifierScheme.ARTIC, "1"): {"Q1"}})

        with caplog.at_level(logging.INFO, logger="arrt.library.services.identity"), pytest.raises(RegistryUnavailable):
            identity(store, registry).match()

        [line] = [record for record in caplog.records if getattr(record, "event", None) == "identity.matched"]
        assert (line.interrupted, line.works_matched, line.artists_matched) == (True, 1, 0)
        assert store.get_artwork(work.id).wikidata_qid == "Q1"
        assert registry.searched == []

    def test_a_stop_asked_for_between_searches_writes_what_was_decided_and_searches_no_more(self, store, service):
        miro = service.add_artist(name="Joan Miró", born=1893, died=1983)
        dali = service.add_artist(name="Salvador Dalí", born=1904, died=1989)
        stopping = []
        registry = WhileAsking(
            people={"Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983)]},
            while_searching=lambda name: stopping.append(True),
        )

        identity(store, registry).match(stopping=lambda: bool(stopping))

        assert registry.searched == ["Joan Miró"]
        assert [store.get_artist(artist.id).wikidata_qid for artist in (miro, dali)] == ["Q152384", None]


def test_two_artists_written_with_one_item_before_the_rule_resolve_to_the_first_by_name(store, service):
    """Older catalogues can hold the duplicate the service now refuses; the answer must not depend on store order."""
    from dataclasses import replace

    from arrt.library.services.artists import artist_ids_by_qid

    later = service.add_artist(name="Miró, Joan")
    earlier = service.add_artist(name="Joan Miró")
    for artist in (later, earlier):
        store.update_artist(replace(store.get_artist(artist.id), wikidata_qid="Q152384"))

    assert artist_ids_by_qid(store) == {"Q152384": earlier.id}
