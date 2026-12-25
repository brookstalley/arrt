"""The topic sweep: the library's works' topics as facet rows, replaced and never merely added.

A work's own QID gives its century, subjects and kind of work; its artist's QID
gives the artist's movements. Each lands as a `sourced` facet with `source_note` "Wikidata" and the
topic's QID beside the label. Driven against `FakeRegistry` through the services
the entry point wires, so the sweep under test is the one the container builds.
"""

import logging
import threading
import time
from dataclasses import replace

import httpx
import pytest
from fakes import FakeRegistry

from arrt.library.registry import ItemId, RegistryPerson, RegistryText, RegistryTopicRef, RegistryUnavailable, TopicKind
from arrt.library.registry.identifiers import IdentifierScheme
from arrt.library.registry.wikidata import WikidataRegistry
from arrt.library.services.identity import IdentityService
from arrt.library.services.topic_sweep import (
    SOURCE_NOTE,
    TOPIC_SWEEP_THREAD_NAME,
    TopicSweep,
    start_topic_sweep,
)
from arrt.persistence.records import (
    AcquisitionMethod,
    FacetDerivation,
    IdentitySetBy,
    RightsStatus,
    SourceClass,
    VocabularyKind,
)

HUNTERS = "Q500985"
ROTHKO_WORK = "Q20270685"
BRUEGEL = "Q43270"
ROTHKO = "Q160149"


def ref(qid: str, label: str, kind: TopicKind) -> RegistryTopicRef:
    return RegistryTopicRef(qid=ItemId(qid), label=RegistryText(label), kind=kind)


C16 = ref("Q7017", "16th century", TopicKind.PERIOD)
C20 = ref("Q6927", "20th century", TopicKind.PERIOD)
WINTER = ref("Q1311", "winter", TopicKind.SUBJECT)
LANDSCAPE = ref("Q191163", "landscape art", TopicKind.SUBJECT)
PAINTING = ref("Q3305213", "painting", TopicKind.MEDIUM)
NORTHERN = ref("Q610877", "Northern Renaissance", TopicKind.MOVEMENT)
ABEX = ref("Q103985", "abstract expressionism", TopicKind.MOVEMENT)
COLOR_FIELD = ref("Q1094916", "color field painting", TopicKind.MOVEMENT)


@pytest.fixture
def registry():
    return FakeRegistry(
        work_topics={HUNTERS: [C16, WINTER, PAINTING], ROTHKO_WORK: [C20, PAINTING]},
        artist_topics={BRUEGEL: [NORTHERN], ROTHKO: [ABEX, COLOR_FIELD]},
    )


@pytest.fixture
def sweep(services) -> TopicSweep:
    return services.topic_sweep


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def timed(store, service, registry, clock) -> TopicSweep:
    """A sweep over the same catalogue whose clock the test moves, with an interval of 100 seconds."""
    return TopicSweep(store, service, registry, interval_seconds=100, clock=clock)


@pytest.fixture
def bruegel(service, services):
    artist = service.add_artist(name="Pieter Bruegel the Elder")
    services.identity.set_artist_identity(artist.id, BRUEGEL)
    return artist


def rows(service, work_id):
    """A work's stored facets as (kind, value, derivation, source_note, value_qid), in the store's order.

    The rows, not every read of the work: its `artist` facet is derived from its
    artist and no sweep writes it.
    """
    return [
        (str(f.kind), f.value, str(f.derivation), f.source_note, f.value_qid) for f in service._store.list_facet_rows(work_id)
    ]


class TestWhatASweepWrites:
    def test_one_sourced_row_per_work_kind_and_value_with_the_topics_qid(self, sweep, service, bruegel):
        hunters = service.add_artwork(title="The Hunters in the Snow", artist_id=bruegel.id, wikidata_qid=HUNTERS)

        sweep.run()

        assert sorted(rows(service, hunters.id)) == sorted(
            [
                ("era", "16th century", "sourced", "Wikidata", "Q7017"),
                ("subject", "winter", "sourced", "Wikidata", "Q1311"),
                ("medium", "painting", "sourced", "Wikidata", "Q3305213"),
                ("movement", "Northern Renaissance", "sourced", "Wikidata", "Q610877"),
            ]
        )

    def test_a_work_with_no_qid_whose_artist_has_one_gets_movements_only(self, sweep, service, services, registry):
        rothko = service.add_artist(name="Mark Rothko")
        services.identity.set_artist_identity(rothko.id, ROTHKO)
        unmatched = service.add_artwork(title="Untitled", artist_id=rothko.id)

        sweep.run()

        assert {(kind, value) for kind, value, *_ in rows(service, unmatched.id)} == {
            ("movement", "abstract expressionism"),
            ("movement", "color field painting"),
        }
        # Asked about the artist and nothing about the work, which has no item.
        assert registry.topics_asked == [((), (ROTHKO,))]

    def test_a_work_with_no_qid_and_no_artist_qid_asks_nothing_and_gets_nothing(self, sweep, service, registry):
        lone = service.add_artwork(title="Anonymous")

        result = sweep.run()

        assert rows(service, lone.id) == []
        assert registry.topics_asked == []
        assert (result.due, result.asked) == (1, 0)

    def test_two_items_of_one_kind_with_one_name_are_one_value_the_first_kept(self, sweep, service, registry):
        """The store holds a value once per work; the QID beside it must not flip between passes."""
        registry.work_topics[HUNTERS] = [WINTER, ref("Q99999", "Winter", TopicKind.SUBJECT)]
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)

        sweep.run()

        assert rows(service, hunters.id) == [("subject", "winter", "sourced", "Wikidata", "Q1311")]


class TestWhichMovementsAWorkCarries:
    """Every movement of an artist's was handed to every work of theirs, so a Kandinsky of 1912 was of the Bauhaus."""

    BAUHAUS = ref("Q124354", "Bauhaus", TopicKind.MOVEMENT)
    EXPRESSIONISM = ref("Q80113", "Expressionism", TopicKind.MOVEMENT)
    CUBISM = ref("Q42934", "cubism", TopicKind.MOVEMENT)

    @staticmethod
    def movements(service, work_id):
        return {value for kind, value, *_ in rows(service, work_id) if kind == "movement"}

    @pytest.fixture
    def kandinsky(self, service, services, registry):
        artist = service.add_artist(name="Wassily Kandinsky")
        services.identity.set_artist_identity(artist.id, "Q61064")
        registry.artist_topics["Q61064"] = [self.BAUHAUS, self.EXPRESSIONISM]
        return artist

    @pytest.mark.parametrize(
        ("date", "said"),
        [
            ("1912", {"Expressionism"}),
            ("1925", {"Bauhaus", "Expressionism"}),
            ("1910–1920", {"Bauhaus", "Expressionism"}),
            (None, {"Bauhaus", "Expressionism"}),
        ],
    )
    def test_its_artists_that_were_going_when_it_was_made(self, sweep, service, kandinsky, date, said):
        work = service.add_artwork(title="A picture", artist_id=kandinsky.id, date_created=date)

        sweep.run()

        assert self.movements(service, work.id) == said

    def test_its_own_and_not_its_artists_where_it_has_one(self, sweep, service, registry, kandinsky):
        registry.work_topics["Q777"] = [self.CUBISM, WINTER]
        work = service.add_artwork(title="A picture", artist_id=kandinsky.id, date_created="1925", wikidata_qid="Q777")

        sweep.run()

        assert self.movements(service, work.id) == {"cubism"}

    def test_only_what_its_artist_is_known_for(self, sweep, service, registry, kandinsky):
        registry.artist_topics["Q61064"] = [replace(self.BAUHAUS, works=2), replace(self.EXPRESSIONISM, works=6)]
        work = service.add_artwork(title="A picture", artist_id=kandinsky.id, date_created="1925")

        sweep.run()

        assert self.movements(service, work.id) == {"Expressionism"}


class TestWhatWikidataSaysOfAWorksYear:
    """The sweep over the Wikidata client itself, its service answering as recorded rows say."""

    def test_an_implausible_year_sets_no_century_facet_and_a_believed_one_does(self, store, service, clock):
        def uri(qid):
            return {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"}

        def century(item, qid, label, year):
            return {"item": uri(item), "period": uri(qid), "periodLabel": {"value": label}, "year": {"value": str(year)}}

        rows_answered = [
            # Sixty years after its maker died: the photograph's date, not the work's.
            century("Q1", "Q6927", "20th century", 1960),
            {"item": uri("Q1"), "bornYear": {"value": "1840"}},
            {"item": uri("Q1"), "diedYear": {"value": "1900"}},
            {"item": uri("Q1"), "subject": uri("Q1311"), "subjectLabel": {"value": "winter"}},
            century("Q2", "Q6955", "19th century", 1885),
            {"item": uri("Q2"), "bornYear": {"value": "1840"}},
            {"item": uri("Q2"), "diedYear": {"value": "1900"}},
        ]
        registry = WikidataRegistry(
            user_agent="arrt test (+https://example.org)",
            client=httpx.Client(
                transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"results": {"bindings": rows_answered}})),
                follow_redirects=False,
            ),
        )
        photographed = service.add_artwork(title="Photographed", wikidata_qid="Q1")
        believed = service.add_artwork(title="Believed", wikidata_qid="Q2")

        TopicSweep(store, service, registry, interval_seconds=100, clock=clock).run()

        assert [(kind, value) for kind, value, *_ in rows(service, photographed.id)] == [("subject", "winter")]
        assert [(kind, value) for kind, value, *_ in rows(service, believed.id)] == [("era", "19th century")]


class TestASecondAnswerReplacesTheFirst:
    def test_a_changed_answer_replaces_rather_than_adds(self, timed, clock, service, registry):
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        timed.run()
        registry.work_topics[HUNTERS] = [C16, LANDSCAPE]
        clock.now += 100

        result = timed.run()

        assert sorted((kind, value) for kind, value, *_ in rows(service, hunters.id)) == [
            ("era", "16th century"),
            ("subject", "landscape art"),
        ]
        assert (result.withdrawn, result.written) == (3, 2)

    def test_an_inferred_row_survives_a_sweep_and_keeps_its_derivation(self, timed, clock, service, registry):
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        # One inferred value the registry also gives, and one it does not.
        service.record_facet(
            artwork_id=hunters.id, kind=VocabularyKind.SUBJECT, value="Winter", derivation=FacetDerivation.INFERRED
        )
        service.record_facet(
            artwork_id=hunters.id, kind=VocabularyKind.SUBJECT, value="hunting", derivation=FacetDerivation.INFERRED
        )
        # Inferred by reading Wikidata, and noted so: the note alone must not
        # make an inferred row the sweep's to replace.
        service.record_facet(
            artwork_id=hunters.id,
            kind=VocabularyKind.MEDIUM,
            value="oil on panel",
            derivation=FacetDerivation.INFERRED,
            source_note=SOURCE_NOTE,
        )

        timed.run()
        # The registry's "winter" did not relabel the inferred "Winter" as sourced.
        assert [row for row in rows(service, hunters.id) if row[0] == "subject"] == [
            ("subject", "hunting", "inferred", None, None),
            ("subject", "Winter", "inferred", None, None),
        ]
        registry.work_topics[HUNTERS] = []
        clock.now += 100
        timed.run()

        assert sorted(rows(service, hunters.id)) == [
            ("medium", "oil on panel", "inferred", "Wikidata", None),
            ("subject", "Winter", "inferred", None, None),
            ("subject", "hunting", "inferred", None, None),
        ]

    def test_a_row_another_source_published_is_left_alone(self, sweep, service):
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        service.record_facet(
            artwork_id=hunters.id,
            kind=VocabularyKind.MEDIUM,
            value="oil paintings (visual works)",
            derivation=FacetDerivation.SOURCED,
            source_note="artic:classification_title",
        )

        sweep.run()

        assert ("medium", "oil paintings (visual works)", "sourced", "artic:classification_title", None) in rows(
            service, hunters.id
        )

    def test_a_cleared_qid_takes_the_works_rows_away_without_asking(self, sweep, service, services, registry):
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        sweep.run()
        services.identity.set_work_identity(hunters.id, None)

        sweep.run()

        assert rows(service, hunters.id) == []
        assert len(registry.topics_asked) == 1


class TestWhichWorksAPassAsksAbout:
    def test_an_unchanged_work_inside_the_interval_is_not_asked_again(self, sweep, service, registry):
        service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        sweep.run()

        result = sweep.run()

        assert (result.due, len(registry.topics_asked)) == (0, 1)

    def test_a_work_whose_qid_changed_is_asked_again_alone(self, sweep, service, services, registry):
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        service.add_artwork(title="Untitled (Purple)", wikidata_qid=ROTHKO_WORK)
        sweep.run()

        services.identity.set_work_identity(hunters.id, ROTHKO_WORK)
        sweep.run()

        assert registry.topics_asked[-1] == ((ROTHKO_WORK,), ())
        assert {value for _, value, *_ in rows(service, hunters.id)} == {"20th century", "painting"}

    def test_an_artist_whose_qid_changed_has_their_works_asked_again(self, sweep, service, services, bruegel, registry):
        service.add_artwork(title="The Hunters in the Snow", artist_id=bruegel.id, wikidata_qid=HUNTERS)
        sweep.run()

        services.identity.set_artist_identity(bruegel.id, ROTHKO)
        sweep.run()

        assert registry.topics_asked[-1] == ((HUNTERS,), (ROTHKO,))

    def test_a_work_older_than_the_interval_is_asked_again(self, timed, clock, service):
        service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        timed.run()
        clock.now += 99
        assert timed.run().due == 0

        clock.now += 1

        assert timed.run().due == 1

    def test_an_outage_replaces_nothing_and_the_next_pass_asks_again(self, timed, clock, service, registry):
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        timed.run()
        before = rows(service, hunters.id)
        registry.work_topics[HUNTERS] = [C16]
        clock.now += 100
        registry.failing = True

        result = timed.run()

        assert result.unavailable is True
        assert rows(service, hunters.id) == before
        # Not remembered as asked, so the very next pass asks again.
        registry.failing = False
        assert timed.run().due == 1
        assert [value for _, value, *_ in rows(service, hunters.id)] == ["16th century"]

    def test_after_an_outage_the_next_pass_comes_in_minutes(self, sweep, service, registry):
        """A new artist's item waits on it, and their life on that; an outage that lasts is asked about less and less."""
        service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        registry.failing = True
        waits = []
        for _ in range(3):
            sweep.run()
            waits.append(sweep.due_in())
        registry.failing = False
        sweep.run()

        assert waits == [300, 900, 2700]
        assert sweep.due_in() == sweep.interval_seconds


class TestWithNoRegistry:
    @pytest.fixture
    def registry(self):
        return None

    def test_a_pass_does_nothing(self, sweep, service):
        work = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)

        assert sweep.run().due == 0
        assert rows(service, work.id) == []

    def test_starting_it_says_topics_are_off_once_and_starts_no_thread(self, sweep, caplog):
        with caplog.at_level(logging.INFO, logger="arrt.library.services.topic_sweep"):
            halt = start_topic_sweep(sweep)
            sweep.nudge()
            sweep.run()
            halt()

        off = [record for record in caplog.records if getattr(record, "event", None) == "topics.off"]
        assert len(off) == 1
        assert "WIKIDATA_USER_AGENT" in off[0].getMessage()
        assert [record for record in caplog.records if record is not off[0]] == []
        assert TOPIC_SWEEP_THREAD_NAME not in {thread.name for thread in threading.enumerate()}


class TestTheRunningSweep:
    """The thread the application starts: a pass at once, then a pass whenever the library changes."""

    def test_it_sweeps_at_start_and_again_after_an_acceptance_and_a_qid_change_to_a_work_or_an_artist(
        self, sweep, service, services, registry
    ):
        service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        rothko = service.add_artist(name="Mark Rothko")
        service.add_artwork(title="Untitled", artist_id=rothko.id)
        halt = start_topic_sweep(sweep)
        try:
            until(lambda: len(registry.topics_asked) == 1)
            assert registry.topics_asked == [((HUNTERS,), ())]

            # The interval is a day, so only the acceptance can have woken it.
            purple = service.add_artwork(title="Untitled (Purple)", wikidata_qid=ROTHKO_WORK)
            until(lambda: len(registry.topics_asked) == 2)
            assert registry.topics_asked[1] == ((ROTHKO_WORK,), ())

            services.identity.set_work_identity(purple.id, HUNTERS)
            until(lambda: len(registry.topics_asked) == 3)
            assert registry.topics_asked[2] == ((HUNTERS,), ())

            # A work with no QID is asked about through its artist's, so
            # matching the artist is a change the sweep must hear of too. The
            # work was there before the sweep started, so only the match can
            # have woken it.
            services.identity.set_artist_identity(rothko.id, ROTHKO)
            until(lambda: len(registry.topics_asked) == 4)
            assert registry.topics_asked[3] == ((), (ROTHKO,))
        finally:
            halt()
        assert TOPIC_SWEEP_THREAD_NAME not in {thread.name for thread in threading.enumerate()}


KLINE = "Q374492"
KLINE_WORK = "Q20266396"


class MatchingRegistry(FakeRegistry):
    """`FakeRegistry`, also noting each identifier question, whose matching questions alone can be made to fail.

    The topic questions still answer while matching fails, so a test can tell
    a topic pass that ran from one a matching failure stopped.
    """

    def __init__(self, **tables) -> None:
        super().__init__(**tables)
        #: Each `works_by_identifier` call: the scheme and the values asked about.
        self.identifiers_asked: list[tuple[IdentifierScheme, tuple[str, ...]]] = []
        #: Raised by every matching question while set.
        self.matching_fails: Exception | None = None

    def _matching(self) -> None:
        if self.matching_fails is not None:
            raise self.matching_fails

    def works_by_identifier(self, scheme, values):
        self._matching()
        self.identifiers_asked.append((scheme, tuple(values)))
        return super().works_by_identifier(scheme, values)

    def creators_of(self, work_qids):
        self._matching()
        return super().creators_of(work_qids)

    def people_named(self, name):
        self._matching()
        return super().people_named(name)


def artic(number: int) -> str:
    return f"https://www.artic.edu/artworks/{number}/a-slug"


def add_artic_source(service, work_id: str, number: int) -> None:
    service.add_source(
        artwork_id=work_id,
        url=artic(number),
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP,
        rights_status=RightsStatus.PUBLIC_DOMAIN,
    )


def accept(store, service, *, artist_name: str, title: str, artic_number: int):
    """What an acceptance writes, in one transaction as `DiscoveryService._accept` does: a minted artist, the work, its source."""
    with store.transaction():
        artist = service.add_artist(name=artist_name)
        work = service.add_artwork(title=title, artist_id=artist.id)
        add_artic_source(service, work.id, artic_number)
    return artist, work


def identity_of(record):
    return (record.wikidata_qid, record.wikidata_qid_set_by)


class TestEachPassMatchesTheLibraryFirst:
    """The server links works and artists to Wikidata before each topic pass, with no command run."""

    @pytest.fixture
    def registry(self):
        return MatchingRegistry(
            items={(IdentifierScheme.ARTIC, "102581"): {KLINE_WORK}},
            creators={KLINE_WORK: {KLINE}},
            work_topics={HUNTERS: [C16, PAINTING], KLINE_WORK: [C20, PAINTING]},
            artist_topics={KLINE: [ABEX], ROTHKO: [ABEX, COLOR_FIELD]},
        )

    @pytest.fixture
    def timed(self, store, service, services, registry, clock) -> TopicSweep:
        """A sweep matching through the container's identity service, whose clock the test moves; interval 100 seconds."""
        return TopicSweep(store, service, registry, interval_seconds=100, clock=clock, identity=services.identity)

    def test_a_shutdown_during_matching_waits_for_one_search_and_asks_nothing_more(self, store, service, services):
        """Matching makes a name search per open artist; a shutdown must not wait
        for all of them, nor let the thread go on writing after it."""
        entered, release = threading.Event(), threading.Event()

        class Blocking(MatchingRegistry):
            def people_named(self, name):
                entered.set()
                release.wait(5)
                return super().people_named(name)

        registry = Blocking(
            people={"Joan Miró": [RegistryPerson(qid="Q152384", label="Joan Miró", born=1893, died=1983)]},
        )
        service.add_artist(name="Joan Miró", born=1893, died=1983)
        service.add_artist(name="Salvador Dalí", born=1904, died=1989)
        # A work the topic pass would ask about, so a pass that ran after the stop would show.
        service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        sweep = TopicSweep(store, service, registry, identity=IdentityService(store, registry))
        halt = start_topic_sweep(sweep)
        assert entered.wait(5), "the first name search began"
        threading.Timer(0.2, release.set).start()

        halt()

        assert TOPIC_SWEEP_THREAD_NAME not in {thread.name for thread in threading.enumerate()}
        assert registry.searched == ["Joan Miró"]
        assert registry.topics_asked == [], "no topic pass after a stop"

    def test_an_artist_accepted_after_start_is_linked_by_the_next_pass_which_writes_their_movements(
        self, sweep, store, service, registry
    ):
        service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        halt = start_topic_sweep(sweep)
        try:
            until(lambda: len(registry.topics_asked) == 1)

            kline, painting = accept(store, service, artist_name="Franz Kline", title="Painting", artic_number=102581)
            until(
                lambda: ("movement", "abstract expressionism")
                in {(kind, value) for kind, value, *_ in rows(service, painting.id)}
            )
        finally:
            halt()

        assert identity_of(store.get_artwork(painting.id)) == (KLINE_WORK, IdentitySetBy.MATCHED)
        assert identity_of(store.get_artist(kline.id)) == (KLINE, IdentitySetBy.MATCHED)
        # The first topic question after the acceptance named both new items; no
        # question was spent on the work before its artist was known. That the
        # pass which matches is the pass which writes is pinned by the next test,
        # whose single pass a thread's extra nudged pass cannot stand in for.
        assert registry.topics_asked[1] == ((KLINE_WORK,), (KLINE,))
        assert sorted((kind, value) for kind, value, *_ in rows(service, painting.id)) == [
            ("era", "20th century"),
            ("medium", "painting"),
            ("movement", "abstract expressionism"),
        ]

    def test_an_artist_found_by_name_and_years_has_their_movements_in_the_pass_that_found_them(
        self, sweep, store, service, registry
    ):
        """No work of theirs is identified, so the name search and the life dates decide, as for Franz Kline in #252."""
        registry.people["Mark Rothko"] = [
            RegistryPerson(qid=ROTHKO, label="Mark Rothko", born=1903, died=1970),
            RegistryPerson(qid="Q99", label="Mark Rothko", born=1950),
        ]
        rothko = service.add_artist(name="Mark Rothko", born=1903, died=1970)
        untitled = service.add_artwork(title="Untitled", artist_id=rothko.id)

        result = sweep.run()

        assert identity_of(store.get_artist(rothko.id)) == (ROTHKO, IdentitySetBy.MATCHED)
        assert {(kind, value) for kind, value, *_ in rows(service, untitled.id)} == {
            ("movement", "abstract expressionism"),
            ("movement", "color field painting"),
        }
        assert registry.topics_asked == [((), (ROTHKO,))]
        assert (result.identity.artists_matched, result.written) == (1, 2)

    def test_a_curators_qid_and_a_curators_none_are_left_as_the_curator_set_them(self, sweep, store, service, services, registry):
        """Each would match by every rule; the curator has spoken for each. An open one beside them shows the pass matched."""
        registry.people["Franz Kline"] = [RegistryPerson(qid=KLINE, label="Franz Kline", born=1910, died=1962)]
        given = service.add_artist(name="Franz Kline", born=1910, died=1962)
        services.identity.set_artist_identity(given.id, "Q42")
        refused = service.add_artist(name="Franz Kline", born=1910, died=1962)
        services.identity.set_artist_identity(refused.id, None)
        given_work = service.add_artwork(title="Painting", artist_id=given.id)
        add_artic_source(service, given_work.id, 102581)
        services.identity.set_work_identity(given_work.id, "Q43")
        refused_work = service.add_artwork(title="Painting", artist_id=refused.id)
        add_artic_source(service, refused_work.id, 102581)
        services.identity.set_work_identity(refused_work.id, None)
        open_artist, open_work = accept(store, service, artist_name="Franz Kline", title="Painting", artic_number=102581)

        sweep.run()

        assert identity_of(store.get_artist(given.id)) == ("Q42", IdentitySetBy.CURATOR)
        assert identity_of(store.get_artist(refused.id)) == (None, IdentitySetBy.CURATOR)
        assert identity_of(store.get_artwork(given_work.id)) == ("Q43", IdentitySetBy.CURATOR)
        assert identity_of(store.get_artwork(refused_work.id)) == (None, IdentitySetBy.CURATOR)
        assert identity_of(store.get_artwork(open_work.id)) == (KLINE_WORK, IdentitySetBy.MATCHED)
        assert identity_of(store.get_artist(open_artist.id)) == (KLINE, IdentitySetBy.MATCHED)
        # Only the open work's identifier was asked about, and no name was searched.
        assert registry.identifiers_asked == [(IdentifierScheme.ARTIC, ("102581",))]
        assert registry.searched == []

    def test_an_unchanged_ambiguous_artist_is_asked_again_only_when_their_name_years_or_works_change_or_the_interval_passes(
        self, timed, clock, registry, store, service, services
    ):
        registry.people["John Smith"] = [
            RegistryPerson(qid="Q1", label="John Smith", born=1900),
            RegistryPerson(qid="Q2", label="John Smith", born=1901),
        ]
        smith = service.add_artist(name="John Smith", born=1900)
        timed.run()
        assert registry.searched == ["John Smith"]

        clock.now += 99
        timed.run()
        assert registry.searched == ["John Smith"]

        store.update_artist(replace(store.get_artist(smith.id), born=1901))
        timed.run()
        assert registry.searched == ["John Smith"] * 2

        store.update_artist(replace(store.get_artist(smith.id), died=1950))
        timed.run()
        assert registry.searched == ["John Smith"] * 3

        store.update_artist(replace(store.get_artist(smith.id), name="John Smith Jr."))
        timed.run()
        assert registry.searched[3:] == ["John Smith Jr."]

        work = service.add_artwork(title="Landscape", artist_id=smith.id)
        services.identity.set_work_identity(work.id, "Q77")
        timed.run()
        assert registry.searched[4:] == ["John Smith Jr."]

        timed.run()
        clock.now += 99
        timed.run()
        assert len(registry.searched) == 5
        clock.now += 1
        timed.run()
        assert len(registry.searched) == 6
        assert store.get_artist(smith.id).wikidata_qid is None

    def test_an_unmatched_work_is_asked_again_only_when_its_identifiers_change_or_the_interval_passes(
        self, timed, clock, registry, service
    ):
        work = service.add_artwork(title="Blue Half Circle")
        add_artic_source(service, work.id, 1)
        timed.run()
        clock.now += 99
        timed.run()
        assert registry.identifiers_asked == [(IdentifierScheme.ARTIC, ("1",))]

        add_artic_source(service, work.id, 2)
        timed.run()
        assert registry.identifiers_asked[1:] == [(IdentifierScheme.ARTIC, ("1", "2"))]

        clock.now += 100
        timed.run()
        assert registry.identifiers_asked[2:] == [(IdentifierScheme.ARTIC, ("1", "2"))]

    @pytest.mark.parametrize(
        ("failure", "event", "level"),
        [
            (RegistryUnavailable("Wikidata answered HTTP 503."), "identity.match_unavailable", logging.WARNING),
            (RuntimeError("a fault in the matcher"), "identity.match_error", logging.ERROR),
        ],
        ids=["wikidata-unreachable", "a-fault"],
    )
    def test_matching_that_fails_writes_nothing_and_the_topic_pass_still_runs(
        self, timed, clock, registry, store, service, caplog, failure, event, level
    ):
        registry.people["Franz Kline"] = [RegistryPerson(qid=KLINE, label="Franz Kline", born=1910, died=1962)]
        kline = service.add_artist(name="Franz Kline", born=1910, died=1962)
        hunters = service.add_artwork(title="The Hunters in the Snow", wikidata_qid=HUNTERS)
        registry.matching_fails = failure

        with caplog.at_level(logging.INFO, logger="arrt.library.services.topic_sweep"):
            result = timed.run()

        assert identity_of(store.get_artist(kline.id)) == (None, None)
        assert result.identity is None
        assert {value for _, value, *_ in rows(service, hunters.id)} == {"16th century", "painting"}
        assert [
            (record.levelno, record.event) for record in caplog.records if getattr(record, "event", "").startswith("identity.")
        ] == [(level, event)]
        # Nothing was remembered as asked, so the next pass asks at once, inside the interval.
        registry.matching_fails = None
        clock.now += 1
        timed.run()
        assert registry.searched == ["Franz Kline"]
        assert store.get_artist(kline.id).wikidata_qid == KLINE

    def test_an_artist_wikidata_did_not_answer_about_is_asked_about_again_in_minutes(self, sweep, registry, store, service):
        """Though it answered about the topics: who made a work just accepted is what their life waits on."""
        registry.people["Franz Kline"] = [RegistryPerson(qid=KLINE, label="Franz Kline", born=1910, died=1962)]
        kline = service.add_artist(name="Franz Kline", born=1910, died=1962)
        registry.matching_fails = RegistryUnavailable("Wikidata answered HTTP 429.")

        assert sweep.run().unavailable is False
        assert sweep.due_in() == 300
        registry.matching_fails = None
        sweep.run()

        assert store.get_artist(kline.id).wikidata_qid == KLINE
        assert sweep.due_in() == sweep.interval_seconds

    def test_every_pass_logs_what_matching_matched_and_left_open_even_when_it_matched_nothing(
        self, timed, clock, registry, store, service, caplog
    ):
        registry.people["John Smith"] = [
            RegistryPerson(qid="Q1", label="John Smith", born=1900),
            RegistryPerson(qid="Q2", label="John Smith", born=1900),
        ]
        service.add_artist(name="John Smith", born=1900)
        service.add_artist(name="Moche")
        accept(store, service, artist_name="Franz Kline", title="Painting", artic_number=102581)
        lone = service.add_artwork(title="Seascape")
        add_artic_source(service, lone.id, 5)

        with caplog.at_level(logging.INFO, logger="arrt.library.services.identity"):
            first = timed.run().identity
            clock.now += 1
            second = timed.run().identity

        logged = [record for record in caplog.records if getattr(record, "event", None) == "identity.matched"]
        assert [record.levelno for record in logged] == [logging.INFO, logging.INFO]
        for record, report in zip(logged, (first, second), strict=True):
            assert {
                name: getattr(record, name)
                for name in ("works_matched", "works_unknown", "works_unchanged", "artists_matched", "artists_unchanged")
            } == {
                "works_matched": report.works_matched,
                "works_unknown": report.works_unknown,
                "works_unchanged": report.works_unchanged,
                "artists_matched": report.artists_matched,
                "artists_unchanged": report.artists_unchanged,
            }
            assert (record.artists_ambiguous, record.artists_undated) == (
                len(report.artists_ambiguous),
                len(report.artists_undated),
            )
        assert (first.works_matched, first.works_unknown, first.artists_matched) == (1, 1, 1)
        assert (first.artists_ambiguous, first.artists_undated) == (("John Smith",), ("Moche",))
        # The second pass matched nothing and asked nothing again, and still said so.
        assert (second.works_matched, second.artists_matched, second.works_unchanged, second.artists_unchanged) == (0, 0, 1, 2)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def until(condition, *, seconds: float = 5.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("the sweep did not get there in time")
        time.sleep(0.01)
