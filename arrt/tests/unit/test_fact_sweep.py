"""Filling a held work's empty facts: who is asked, in what order, what is never written over, and what is never asked twice.

Driven against the shared fakes: a museum, a registry and an encyclopedia that
each remember what they were asked, because half of what is promised here is a
request that is not made.
"""

import logging
import threading
import time
from dataclasses import replace
from datetime import timedelta

import pytest
from fakes import FakeCommons, FakeEncyclopedia, FakeFinder, FakeRegistry, a_roster, an_image

from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.events import WorkChange
from arrt.library.forms import WorkForm
from arrt.library.registry import CommonsFile, RegistryImageSize, RegistryPersonFacts, RegistryText, RegistryWorkFacts
from arrt.library.registry.wikipedia import ArticleOpening
from arrt.library.services.fact_sweep import (
    ASK_AGAIN_AFTER,
    FACT_SWEEP_TASK,
    FACT_SWEEP_THREAD_NAME,
    PATIENCE,
    FactSweep,
    start_fact_sweep,
)
from arrt.persistence.records import (
    AcquisitionMethod,
    RecordFacts,
    RightsStatus,
    SourceClass,
    TextCredit,
)
from arrt.services.tasks import TaskBoard

ELEPHANTS, SWANS, DALI = "Q1003", "Q1004", "Q5577"
ELEPHANTS_URL = "https://museum.example/elephants"

REGISTRY_SAYS = RegistryWorkFacts(
    year=1948,
    circa=True,
    materials=(RegistryText("oil paint"),),
    supports=(RegistryText("canvas"),),
    height_cm=49.0,
    width_cm=60.0,
    article=RegistryText("The Elephants"),
)
ARTICLE = ArticleOpening(
    text=RegistryText("The Elephants is a <painting> by Dalí."), url="https://en.wikipedia.org/wiki/The_Elephants"
)
MUSEUM_SAYS = RecordFacts(
    date="1948",
    medium="Oil on canvas",
    dimensions="49 × 60 cm",
    description="<p>Two <em>elephants</em>.</p>",
    credit=TextCredit(source="The Museum", url=ELEPHANTS_URL, licence="CC0"),
    nationality="Spanish",
    born=1904,
    died=1989,
)


@pytest.fixture
def registry() -> FakeRegistry:
    return FakeRegistry(
        work_facts={ELEPHANTS: REGISTRY_SAYS, SWANS: replace(REGISTRY_SAYS, year=1937, circa=False, article=None)},
        person_facts={DALI: RegistryPersonFacts(born=1904, died=1989, nationality=RegistryText("Spanish"))},
    )


@pytest.fixture
def encyclopedia() -> FakeEncyclopedia:
    return FakeEncyclopedia({"The Elephants": ARTICLE})


@pytest.fixture
def museum() -> FakeFinder:
    """Holds *The Elephants* at the address the work was accepted from, and says what is on its label."""
    return FakeFinder(
        holdings={
            "The Elephants": (
                replace(an_image("The Elephants", url="https://museum.example/another"), facts=RecordFacts(date="1066")),
                replace(an_image("The Elephants", url=ELEPHANTS_URL), facts=MUSEUM_SAYS),
            )
        }
    )


@pytest.fixture
def make_sweep(store, service, registry, encyclopedia, museum, shared_clock):
    def _make(**changes) -> FactSweep:
        arguments = {"registry": registry, "encyclopedia": encyclopedia, "sources": pool_of(museum), **changes}
        return FactSweep(store, service, **arguments, pause_seconds=0, now=shared_clock)

    return _make


@pytest.fixture
def sweep(make_sweep) -> FactSweep:
    return make_sweep()


def pool_of(finder: FakeFinder) -> ImageSourcePool:
    return ImageSourcePool(a_roster(finder).finders)


@pytest.fixture
def dali(service, services, store):
    artist = service.add_artist(name="Salvador Dalí")
    services.identity.set_artist_identity(artist.id, DALI)
    return store.get_artist(artist.id)


@pytest.fixture
def hold(service, dali):
    """A work in the library as one accepted before labels were kept: a title, an artist, an item and its source."""

    def _hold(title="The Elephants", *, qid=ELEPHANTS, url=ELEPHANTS_URL, confidence=0.95, **facts):
        work = service.add_artwork(title=title, artist_id=dali.id, wikidata_qid=qid, **facts)
        if url is not None:
            service.add_source(
                artwork_id=work.id,
                url=url,
                provider="artic",
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DEZOOMIFY,
                rights_status=RightsStatus.PUBLIC_DOMAIN,
                is_primary=True,
                confidence=confidence,
            )
        return work

    return _hold


@pytest.fixture
def label(service):
    def _label(work) -> tuple:
        held = service.get_artwork(work.id).artwork
        return held.date_created, held.medium, held.dimensions, held.description

    return _label


@pytest.fixture
def life(service):
    def _life(work) -> tuple:
        artist = service.get_artwork(work.id).artist
        return artist.nationality, artist.born, artist.died

    return _life


class TestWhoIsAsked:
    def test_the_museum_the_picture_came_from_is_believed_first(self, sweep, hold, label, life, service, registry, encyclopedia):
        """At the accepted source's own address: the museum's other picture of that title says 1066."""
        work = hold()

        sweep.run()

        assert label(work) == ("1948", "Oil on canvas", "49 × 60 cm", "Two <i>elephants</i>.")
        assert life(work) == ("Spanish", 1904, 1989)
        assert service.get_artwork(work.id).artwork.description_credit == MUSEUM_SAYS.credit
        # Nothing was left to ask anybody else.
        assert (registry.facts_asked, encyclopedia.asked) == ([], [])

    def test_wikidata_fills_what_the_museum_does_not_say(self, sweep, museum, hold, label, life):
        museum.holdings["The Elephants"] = (
            replace(an_image("The Elephants", url=ELEPHANTS_URL), facts=RecordFacts(medium="Oil on linen")),
        )
        work = hold()

        sweep.run()

        date, medium, dimensions, _ = label(work)
        assert (date, medium, dimensions) == ("c. 1948", "Oil on linen", "49 × 60 cm")
        assert life(work) == ("Spanish", 1904, 1989)

    def test_wikipedia_describes_what_no_museum_does_and_is_credited(self, sweep, hold, label, service, encyclopedia):
        work = hold(url=None)

        sweep.run()

        # Text, though it looks like markup: what an article says is not HTML.
        assert label(work) == ("c. 1948", "Oil paint on canvas", "49 × 60 cm", "The Elephants is a &lt;painting&gt; by Dalí.")
        assert service.get_artwork(work.id).artwork.description_credit == TextCredit(
            source="Wikipedia", url="https://en.wikipedia.org/wiki/The_Elephants", licence="CC BY-SA 4.0"
        )
        assert encyclopedia.asked == [("The Elephants", ELEPHANTS)]

    def test_a_work_with_a_description_does_not_send_for_another(self, sweep, hold, encyclopedia, service):
        work = hold(url=None, description="Mine.")

        sweep.run()

        assert encyclopedia.asked == []
        assert service.get_artwork(work.id).artwork.description == "Mine."

    def test_an_artist_is_asked_about_once_however_many_works_are_held(self, sweep, hold, registry):
        hold(url=None)
        hold("Swans Reflecting Elephants", qid=SWANS, url=None)

        sweep.run()

        assert sorted(registry.facts_asked) == sorted([ELEPHANTS, SWANS, DALI])

    def test_a_museum_whose_match_was_doubtful_says_nothing_of_the_artist(self, make_sweep, hold, life):
        """The picture's own facts are still the picture's; whose they are is what was in doubt."""
        work = hold(confidence=0.7)

        make_sweep(registry=None).run()

        assert life(work) == (None, None, None)

    def test_an_archived_work_is_left_alone(self, sweep, hold, service, registry, museum):
        work = hold()
        service.archive_artwork(work.id)

        assert sweep.run().asked == 0
        assert (registry.facts_asked, museum.asked) == ([], [])


class TestAMuseumWhoseScanWasNotTheBest:
    """The picture came from Commons, and a museum's record of the same work was found beside it."""

    COMMONS_URL = "https://commons.wikimedia.org/wiki/File:Elephants.jpg"

    @pytest.fixture
    def commons(self) -> FakeCommons:
        return FakeCommons(holdings={"The Elephants": (an_image("The Elephants", provider="commons", url=self.COMMONS_URL),)})

    @pytest.fixture
    def make_sweep(self, store, service, registry, encyclopedia, museum, commons, shared_clock):
        pool = ImageSourcePool(a_roster(museum, commons).finders)
        return lambda: FactSweep(store, service, registry, encyclopedia, pool, pause_seconds=0, now=shared_clock)

    @pytest.fixture
    def hold_from_commons(self, service, hold):
        def _hold(title="The Elephants", *, museum_url=ELEPHANTS_URL, **changes):
            work = hold(title, url=None, **changes)
            for url, provider, primary in ((self.COMMONS_URL, "commons", True), (museum_url, "artic", False)):
                service.add_source(
                    artwork_id=work.id,
                    url=url,
                    provider=provider,
                    source_class=SourceClass.INSTITUTIONAL,
                    acquisition_method=AcquisitionMethod.DEZOOMIFY,
                    rights_status=RightsStatus.PUBLIC_DOMAIN,
                    is_primary=primary,
                    confidence=0.95,
                )
            # As an acceptance leaves it: Commons' record was read with the picture, and says nothing.
            service.fill_work(work.id, RecordFacts(), sources=[self.COMMONS_URL])
            return work

        return _hold

    def test_its_words_are_the_works_where_the_works_item_records_its_page(
        self, sweep, hold_from_commons, label, service, registry, commons, encyclopedia
    ):
        registry.pages[ELEPHANTS] = [ELEPHANTS_URL]
        work = hold_from_commons()

        sweep.run()

        assert label(work) == ("1948", "Oil on canvas", "49 × 60 cm", "Two <i>elephants</i>.")
        assert service.get_artwork(work.id).artwork.description_credit == MUSEUM_SAYS.credit
        # The museum said it all, so nobody else was asked about the work, and Commons not again.
        assert [qid for qid in registry.facts_asked if qid != DALI] == []
        assert (encyclopedia.asked, commons.asked) == ([], [])

    def test_a_record_read_from_the_museums_api_is_known_by_the_page_it_credits(
        self, sweep, hold_from_commons, museum, registry, label
    ):
        api = "https://api.museum.example/v1/elephants"
        museum.holdings["The Elephants"] = (replace(an_image("The Elephants", url=api), facts=MUSEUM_SAYS),)
        registry.pages[ELEPHANTS] = [ELEPHANTS_URL]
        work = hold_from_commons(museum_url=api)

        sweep.run()

        assert label(work)[1] == "Oil on canvas"

    def test_another_version_by_the_same_name_says_nothing_of_this_one(self, sweep, hold_from_commons, registry, label):
        """The title and the artist are both right, and the item records another page."""
        registry.pages[ELEPHANTS] = ["https://museum.example/the-other-elephants"]
        work = hold_from_commons()

        sweep.run()

        assert label(work) == ("c. 1948", "Oil paint on canvas", "49 × 60 cm", "The Elephants is a &lt;painting&gt; by Dalí.")

    def test_it_is_asked_once(self, sweep, hold_from_commons, museum, registry):
        work = hold_from_commons("Nobody Knows", qid="Q404")
        sweep.run()
        sweep.run()

        assert museum.asked == [work.title]
        # Its record said nothing, so there was nothing to be sure of.
        assert registry.pages_asked == []

    def test_its_words_wait_for_the_work_to_have_an_item(self, sweep, hold_from_commons, museum, registry, services, label):
        """Nothing vouches for the record until then, and it is not taken for one already read."""
        registry.pages[ELEPHANTS] = [ELEPHANTS_URL]
        work = hold_from_commons(qid=None)
        sweep.run()
        assert museum.asked == []
        services.identity.set_work_identity(work.id, ELEPHANTS)

        sweep.run()

        assert label(work)[1] == "Oil on canvas"

    def test_its_words_go_with_the_item_that_vouched_for_them(
        self, sweep, hold_from_commons, museum, commons, registry, services, label
    ):
        registry.pages[ELEPHANTS] = [ELEPHANTS_URL]
        work = hold_from_commons()
        sweep.run()
        services.identity.set_work_identity(work.id, SWANS)
        assert label(work) == (None, None, None, None)

        sweep.run()

        # Asked again, for the new item might have recorded another of its pages; Commons, whose picture it is, was not.
        assert (museum.asked, commons.asked) == (["The Elephants"] * 2, [])
        assert label(work) == ("1937", "Oil paint on canvas", "49 × 60 cm", None)

    def test_a_silent_wikidata_leaves_the_museums_words_for_the_next_pass(self, sweep, hold_from_commons, registry, label):
        registry.pages[ELEPHANTS] = [ELEPHANTS_URL]
        work = hold_from_commons()
        registry.failing = True
        assert sweep.run().waiting == 1
        assert label(work)[0] is None
        registry.failing = False

        sweep.run()

        assert label(work)[1] == "Oil on canvas"


class TestWhatIsNeverWrittenOver:
    def test_a_fact_already_there_stays_and_the_rest_are_filled(self, sweep, hold, label):
        work = hold(date_created="1947, signed 1948")

        sweep.run()

        assert label(work)[:3] == ("1947, signed 1948", "Oil on canvas", "49 × 60 cm")

    def test_a_fact_someone_emptied_stays_empty_for_every_later_answer(self, sweep, hold, label, service, store, shared_clock):
        work = hold()
        sweep.run()
        # Its label as a person leaves it: no date, because they do not believe it.
        store.update_artwork(replace(store.get_artwork(work.id), date_created=None))
        shared_clock.advance(ASK_AGAIN_AFTER)

        sweep.run()

        assert label(work)[:2] == (None, "Oil on canvas")

    def test_a_fact_typed_by_hand_and_taken_out_again_stays_out(self, sweep, hold, label, store, registry):
        """Known to have been there though no source ever wrote it: each pass notes what it finds held."""
        work = hold(qid=None, url=None, date_created="1066")
        sweep.run()
        store.update_artwork(replace(store.get_artwork(work.id), date_created=None, wikidata_qid=ELEPHANTS))

        sweep.run()

        assert ELEPHANTS in registry.facts_asked
        assert label(work)[:2] == (None, "Oil paint on canvas")

    def test_a_date_typed_while_the_registry_is_being_asked_is_kept(self, make_sweep, hold, label, store, registry):
        work = hold(url=None)
        answer = registry.work_facts

        def typed_meanwhile(qid):
            store.update_artwork(replace(store.get_artwork(work.id), date_created="typed"))
            return answer(qid)

        registry.work_facts = typed_meanwhile

        make_sweep().run()

        assert label(work)[:2] == ("typed", "Oil paint on canvas")

    def test_a_record_about_another_life_gives_an_artist_nothing(self, sweep, hold, life, store, dali):
        """Another year of birth means another person, or a source at odds: their nationality is no safer."""
        store.update_artist(replace(dali, born=1905))
        work = hold(url=None)

        sweep.run()

        assert life(work) == (None, 1905, None)


class TestAnItemThatWasTheWrongOne:
    """A person says which item a work is, or an artist: what the last one told goes with it, and the new one is asked."""

    def test_what_it_told_goes_at_once_and_the_right_one_is_asked(self, sweep, hold, label, service, services):
        work = hold(url=None)
        sweep.run()
        assert label(work)[0] == "c. 1948"
        assert label(work)[3] is not None

        services.identity.set_work_identity(work.id, SWANS)

        assert label(work) == (None, None, None, None)
        assert service.get_artwork(work.id).artwork.description_credit is None
        sweep.run()
        assert label(work) == ("1937", "Oil paint on canvas", "49 × 60 cm", None)

    def test_what_a_person_wrote_and_what_the_pictures_own_museum_said_stay(self, sweep, hold, museum, label, store, services):
        said = replace(MUSEUM_SAYS, medium=None, dimensions=None, description=None)
        museum.holdings["The Elephants"] = (replace(an_image("The Elephants", url=ELEPHANTS_URL), facts=said),)
        work = hold()
        sweep.run()
        assert label(work)[:3] == ("1948", "Oil paint on canvas", "49 × 60 cm")
        store.update_artwork(replace(store.get_artwork(work.id), dimensions="50 × 61 cm, framed"))

        services.identity.set_work_identity(work.id, "Q404")
        sweep.run()

        assert label(work) == ("1948", None, "50 × 61 cm, framed", None)

    def test_a_fact_someone_took_out_stays_out(self, sweep, hold, label, store, services):
        work = hold(url=None)
        sweep.run()
        store.update_artwork(replace(store.get_artwork(work.id), date_created=None))

        services.identity.set_work_identity(work.id, SWANS)
        sweep.run()

        assert label(work)[:2] == (None, "Oil paint on canvas")

    def test_with_no_item_at_all_nothing_takes_its_place(self, sweep, hold, label, services):
        work = hold(url=None)
        sweep.run()

        services.identity.set_work_identity(work.id, None)
        sweep.run()

        assert label(work) == (None, None, None, None)

    def test_confirming_the_same_item_takes_nothing(self, sweep, hold, label, services, registry):
        work = hold(url=None)
        sweep.run()
        before, asked = label(work), list(registry.facts_asked)

        services.identity.set_work_identity(work.id, ELEPHANTS)
        sweep.run()

        assert label(work) == before
        assert registry.facts_asked == asked

    def test_an_artists_life_goes_with_the_artists_item(self, sweep, hold, life, services, dali, registry):
        work = hold(url=None)
        sweep.run()
        assert life(work) == ("Spanish", 1904, 1989)
        registry.facts_of_people["Q242128"] = RegistryPersonFacts(born=1908, died=1963, nationality=RegistryText("Mexican"))

        services.identity.set_artist_identity(dali.id, "Q242128")

        assert life(work) == (None, None, None)
        sweep.run()
        assert life(work) == ("Mexican", 1908, 1963)

    def test_an_answer_about_it_that_comes_after_the_correction_is_not_written(self, sweep, hold, label, services, registry):
        work = hold(url=None)
        answer = registry.work_facts

        def corrected_meanwhile(qid):
            if qid == ELEPHANTS:
                services.identity.set_work_identity(work.id, "Q404")
            return answer(qid)

        registry.work_facts = corrected_meanwhile
        sweep.run()

        assert label(work) == (None, None, None, None)

    def test_an_answer_about_an_artists_old_item_is_not_written_either(self, sweep, hold, life, services, dali, registry):
        work = hold(url=None)
        answer = registry.person_facts

        def corrected_meanwhile(qid):
            if qid == DALI:
                services.identity.set_artist_identity(dali.id, "Q404")
            return answer(qid)

        registry.person_facts = corrected_meanwhile
        sweep.run()

        assert life(work) == (None, None, None)

    def test_the_walls_are_told_that_the_label_reads_differently(self, sweep, hold, service, services, dali):
        first, second = hold(url=None), hold("Untitled", qid=None, url=None)
        sweep.run()
        told = []
        service.subscribe(told.append)

        services.identity.set_work_identity(first.id, "Q404")
        assert [(event.change, event.work_ids) for event in told] == [(WorkChange.LABEL_CHANGED, (first.id,))]
        told.clear()
        services.identity.set_artist_identity(dali.id, "Q404")

        assert [(event.change, set(event.work_ids)) for event in told] == [(WorkChange.LABEL_CHANGED, {first.id, second.id})]


class TestWhatIsNotAskedAgain:
    def test_a_second_pass_asks_nobody_anything(self, sweep, hold, museum, registry, encyclopedia):
        """Of works that were filled, of one nobody knows, and of one with no source and no item."""
        hold()
        hold("Swans Reflecting Elephants", qid=SWANS)
        hold("A Painting Nobody Has", qid="Q404", url="https://museum.example/nobody")
        hold("Untitled", qid=None, url=None)
        first = sweep.run()
        asked = (list(museum.asked), list(registry.facts_asked), list(encyclopedia.asked))

        second = sweep.run()

        # The last for its artist, whose item is a question of its own.
        assert first.asked == 4
        assert (second.asked, second.facts) == (0, 0)
        assert (museum.asked, registry.facts_asked, encyclopedia.asked) == asked

    def test_nor_does_one_after_a_restart(self, make_sweep, hold, museum, registry):
        hold("A Painting Nobody Has", qid="Q404", url="https://museum.example/nobody")
        make_sweep().run()
        museum.asked.clear()
        registry.facts_asked.clear()

        assert make_sweep().run().asked == 0
        assert (museum.asked, registry.facts_asked) == ([], [])

    def test_half_a_year_later_what_is_still_empty_is_asked_about_again(self, sweep, hold, registry, museum, shared_clock, label):
        work = hold("A Painting Nobody Has", qid="Q404", url="https://museum.example/nobody")
        sweep.run()
        registry.facts_of_works["Q404"] = REGISTRY_SAYS
        museum.asked.clear()
        shared_clock.advance(ASK_AGAIN_AFTER)

        sweep.run()

        assert museum.asked == ["A Painting Nobody Has"]
        assert label(work)[0] == "c. 1948"

    def test_another_item_is_another_question(self, sweep, hold, services, label):
        work = hold("Untitled", qid="Q404", url=None)
        sweep.run()
        services.identity.set_work_identity(work.id, SWANS)

        sweep.run()

        assert label(work)[0] == "1937"


class TestWhenSomebodyDoesNotAnswer:
    def test_a_museum_that_is_down_holds_its_works_back_for_its_better_answer(
        self, sweep, hold, museum, registry, label, life, shared_clock
    ):
        work = hold()
        museum.unreachable = True

        assert sweep.run().waiting == 1
        assert label(work) == (None, None, None, None)
        # Wikidata is not asked about the work before the museum it came from, and is asked for the artist's life.
        assert registry.facts_asked == [DALI]
        assert life(work) == ("Spanish", 1904, 1989)

        # Woken again at once, it does not go back to a museum that just failed.
        sweep.run()
        assert museum.asked == ["The Elephants"]

        museum.unreachable = False
        shared_clock.advance(timedelta(days=1))
        sweep.run()
        assert label(work)[1] == "Oil on canvas"

    def test_a_museum_that_stays_down_is_gone_on_without(self, sweep, hold, museum, label, shared_clock):
        work = hold()
        museum.unreachable = True

        for _ in range(PATIENCE - 1):
            sweep.run()
            shared_clock.advance(timedelta(days=1))
        assert label(work)[0] is None
        sweep.run()

        assert label(work)[0] == "c. 1948"

    def test_a_museum_is_asked_again_in_minutes_and_then_less_and_less_often(self, sweep, hold, museum, label, shared_clock):
        """Busy with the run that found the work, most often, and free a minute later."""
        work = hold()
        museum.unreachable = True
        waits = []
        for _ in range(3):
            sweep.run()
            waits.append(sweep.due_in())
            shared_clock.advance(timedelta(seconds=waits[-1]))

        assert waits == pytest.approx([300, 900, 2700], abs=1)
        assert len(museum.asked) == 3
        museum.unreachable = False
        sweep.run()
        assert label(work)[1] == "Oil on canvas"
        assert sweep.due_in() == sweep.interval_seconds

    def test_wikimedia_is_asked_again_in_minutes_too(self, sweep, hold, registry, label, shared_clock):
        work = hold(url=None)
        registry.failing = True
        sweep.run()
        first = sweep.due_in()
        shared_clock.advance(timedelta(seconds=first))
        sweep.run()

        assert (first, sweep.due_in()) == pytest.approx((300, 900), abs=1)
        registry.failing = False
        sweep.run()
        assert label(work)[0] == "c. 1948"
        assert sweep.due_in() == sweep.interval_seconds

    def test_a_work_archived_while_it_waited_keeps_nobody_asking(self, sweep, hold, museum, service):
        work = hold()
        museum.unreachable = True
        sweep.run()
        service.archive_artwork(work.id)

        sweep.run()

        assert sweep.due_in() == sweep.interval_seconds

    def test_a_museum_that_fails_once_is_not_asked_again_in_the_pass(self, sweep, hold, museum):
        hold()
        hold("Swans Reflecting Elephants", qid=SWANS)
        museum.unreachable = True

        assert sweep.run().waiting == 2
        assert len(museum.asked) == 1

    def test_three_silences_from_wikimedia_end_the_pass(self, sweep, hold, registry):
        for number in range(5):
            hold(f"Untitled {number}", qid=f"Q90{number}", url=None)
        registry.failing = True

        result = sweep.run()

        assert result.unavailable
        assert len(registry.facts_asked) == 3

    def test_what_could_not_be_asked_is_asked_next_pass(self, sweep, hold, encyclopedia, registry, label):
        """Wikipedia down leaves Wikidata's facts written and the work's question open."""
        work = hold(url=None)
        encyclopedia.failing = True
        sweep.run()
        assert label(work) == ("c. 1948", "Oil paint on canvas", "49 × 60 cm", None)
        encyclopedia.failing = False

        sweep.run()

        assert label(work)[3] is not None

    def test_one_work_that_fails_does_not_keep_the_others_from_their_facts(self, sweep, hold, registry, label, caplog):
        """Three that fail for ever, newest and so first: the pass ends on them once, and goes round them after that."""
        good = hold("Swans Reflecting Elephants", qid=SWANS, url=None)
        for number in range(3):
            hold(f"Broken {number}", qid=f"Q80{number}", url=None)
        answer = registry.work_facts

        def broken(qid):
            if qid.startswith("Q80"):
                raise KeyError(qid)
            return answer(qid)

        registry.work_facts = broken

        with caplog.at_level(logging.CRITICAL), pytest.raises(KeyError):
            sweep.run()
        assert label(good)[0] is None
        with caplog.at_level(logging.CRITICAL), pytest.raises(KeyError):
            sweep.run()

        assert label(good)[0] == "1937"


class TestTheRegistrysSize:
    """Wikidata holds sizes swapped, wrong and mis-scaled, so none goes on a label unchecked (`registry/sizes.py`)."""

    PICTURE = CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Elephants.jpg")

    @pytest.fixture
    def recorded(self, registry):
        """The registry's size of *The Elephants*, and how large the picture it names is."""

        def _recorded(height_cm, width_cm, *, picture=None, form=WorkForm.UNSAID):
            image = self.PICTURE if picture else None
            facts = replace(REGISTRY_SAYS, height_cm=height_cm, width_cm=width_cm, image=image, form=form)
            registry.facts_of_works[ELEPHANTS] = facts
            if picture is not None:
                registry.image_sizes[self.PICTURE] = RegistryImageSize(*picture)

        return _recorded

    @pytest.mark.parametrize(
        ("height_cm", "width_cm", "picture"),
        [(60.0, 49.0, (6000, 4900)), (2943.0, 14.0, None), (49.0, 60000.0, None)],
        ids=["swapped", "longer than any work is", "in the wrong unit"],
    )
    def test_one_that_cannot_be_right_is_left_off_the_label_and_the_rest_is_kept(
        self, sweep, hold, recorded, label, caplog, height_cm, width_cm, picture
    ):
        recorded(height_cm, width_cm, picture=picture)
        work = hold(url=None)

        with caplog.at_level(logging.INFO):
            sweep.run()

        assert label(work)[:3] == ("c. 1948", "Oil paint on canvas", None)
        (told,) = [record for record in caplog.records if getattr(record, "event", None) == "registry.size_implausible"]
        assert (told.qid, told.height_cm, told.width_cm) == (ELEPHANTS, height_cm, width_cm)

    def test_one_that_agrees_with_the_picture_is_on_it(self, sweep, hold, recorded, label):
        recorded(49.0, 60.0, picture=(6000, 4900))
        work = hold(url=None)

        sweep.run()

        assert label(work)[2] == "49 × 60 cm"

    def test_a_sculpture_s_photograph_does_not_doubt_its_size(self, sweep, hold, recorded, label):
        """*The Thinker*, photographed with the garden it stands in: a true size, on a picture of another shape."""
        recorded(180.0, 98.0, picture=(6000, 4000), form=WorkForm.OBJECT)
        work = hold(url=None)

        sweep.run()

        assert label(work)[2] == "180 × 98 cm"

    def test_a_sculpture_s_size_still_has_to_be_one_a_work_can_have(self, sweep, hold, recorded, label):
        """*Tête Dada* is 29.43 cm tall, entered a hundredfold."""
        recorded(2943.0, 14.0, picture=(1044, 2180), form=WorkForm.OBJECT)
        work = hold(url=None)

        sweep.run()

        assert label(work)[2] is None

    def test_while_commons_cannot_say_how_large_the_picture_is_the_label_waits(self, sweep, hold, recorded, registry, label):
        recorded(60.0, 49.0, picture=(6000, 4900))
        registry.sizes_failing = True
        work = hold(url=None)

        assert sweep.run().waiting == 1
        assert label(work)[2] is None
        registry.sizes_failing = False
        sweep.run()

        assert label(work)[:3] == ("c. 1948", "Oil paint on canvas", None)

    def test_commons_is_not_asked_about_a_size_the_label_has(self, sweep, hold, recorded, registry):
        recorded(60.0, 49.0, picture=(6000, 4900))
        hold(url=None, dimensions="50 × 61 cm, framed")

        sweep.run()

        assert registry.sizes_asked == []


class TestTheRunningJob:
    def test_it_is_on_the_task_board_and_an_acceptance_is_filled_without_waiting_for_the_day(self, services, hold, label):
        """The container's own sweep, so what wakes it is what the server wires."""
        sweep = services.fact_sweep
        sweep._pause = 0
        # Held before the first pass, so only its item changing can bring the job back to it.
        unmatched = hold("Swans Reflecting Elephants", qid=None, url=None)
        board = TaskBoard()
        halt = start_fact_sweep(sweep, board=board)
        try:
            until(lambda: board.readings() and board.readings()[0].last_ended_at is not None)
            work = hold(url=None)
            until(lambda: label(work)[0] == "c. 1948")
            (reading,) = board.readings()
            assert (reading.task, reading.title) == (FACT_SWEEP_TASK, "Label facts")

            services.identity.set_work_identity(unmatched.id, SWANS)
            until(lambda: label(unmatched)[0] == "1937")
        finally:
            halt()
        assert FACT_SWEEP_THREAD_NAME not in {thread.name for thread in threading.enumerate()}

    def test_a_work_kept_during_a_long_pass_is_served_next(self, sweep, hold, registry):
        for number in range(3):
            hold(f"Untitled {number}", qid=f"Q90{number}", url=None)
        answer = registry.work_facts

        def kept_meanwhile(qid):
            if len(registry.facts_asked) == 0:
                hold(url=None)
                sweep.nudge()
            return answer(qid)

        registry.work_facts = kept_meanwhile

        sweep.run()

        works = [qid for qid in registry.facts_asked if qid != DALI]
        assert works == ["Q902", ELEPHANTS, "Q901", "Q900"]

    def test_an_artist_given_their_item_after_their_work_was_looked_at_has_a_life_in_the_same_pass(
        self, sweep, service, services, store, hold, registry
    ):
        """An acceptance wakes two jobs at once: the other finds who the artist is when this one has gone on to the next work."""
        hold("Swans Reflecting Elephants", qid=SWANS, url=None)
        varo = service.add_artist(name="Remedios Varo")
        registry.facts_of_people["Q242128"] = RegistryPersonFacts(born=1908, died=1963, nationality=RegistryText("Spanish"))
        service.add_artwork(title="Useless Science", artist_id=varo.id, wikidata_qid=ELEPHANTS)
        answer = registry.work_facts

        def linked_meanwhile(qid):
            if qid == SWANS:
                services.identity.set_artist_identity(varo.id, "Q242128")
                sweep.nudge()
            return answer(qid)

        registry.work_facts = linked_meanwhile

        sweep.run()

        assert store.get_artist(varo.id).born == 1908
        # Each work's own question was answered the first time, and is not put again.
        assert registry.facts_asked == [ELEPHANTS, SWANS, DALI, "Q242128"]

    def test_with_nobody_to_ask_it_says_so_and_starts_nothing(self, make_sweep, caplog):
        with caplog.at_level(logging.INFO, logger="arrt.library.services.fact_sweep"):
            start_fact_sweep(make_sweep(registry=None, encyclopedia=None, sources=None))()

        assert [record.event for record in caplog.records] == ["facts.off"]
        assert FACT_SWEEP_THREAD_NAME not in {thread.name for thread in threading.enumerate()}

    def test_a_filled_label_is_announced_so_every_wall_showing_the_work_is_told(self, sweep, hold, service, dali):
        first, second = hold(url=None), hold("Untitled", qid=None, url=None)
        unattributed = service.add_artwork(title="The Elephants", artist_id=None, wikidata_qid=ELEPHANTS)
        heard = []
        service.subscribe(heard.append)

        sweep.run()

        # The second for its artist alone, whose life is on its label too.
        assert {(work_id, str(event.change)) for event in heard for work_id in event.work_ids} == {
            (first.id, "work.label_changed"),
            (second.id, "work.label_changed"),
            (unattributed.id, "work.label_changed"),
        }


def until(condition, *, seconds: float = 5.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("the job did not get there in time")
        time.sleep(0.01)
