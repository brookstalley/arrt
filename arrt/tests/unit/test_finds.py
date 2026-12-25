"""Today's finds (`library/services/finds.py`): gathered by a job, read by a page, another eight each day."""

import threading
from dataclasses import replace
from datetime import date, timedelta
from itertools import pairwise

import pytest
from fakes import FakeRegistry
from galleries import a_picture
from registry_scenes import a_proposal, a_topic, an_artist, an_entry, entries, in_a_topic

from arrt.library.forms import WorkForm
from arrt.library.reasons import Reason, ReasonKind
from arrt.library.registry import ItemId, RegistryPerson, RegistryText, RegistryUnavailable, TopicKind
from arrt.library.services.finds import _BEGINNINGS, FINDS_TASK, SHOWN, Gathering, start_finds
from arrt.library.services.first_edition import FIRST_EDITION
from arrt.library.services.offers import NoOffers, OffersState
from arrt.periodic import Outcome
from arrt.persistence.discovery_records import InitiatedBy, Verdict
from arrt.persistence.records import FacetDerivation, VocabularyKind
from arrt.services.tasks import TaskBoard

A_DAY = timedelta(days=1)
MONET, DEGAS, GOYA, KLEE = "Q296", "Q46373", "Q5432", "Q44007"
IMPRESSIONISM, SEA = "Q40415", "Q165"


@pytest.fixture
def registry():
    return FakeRegistry(
        artists={
            MONET: an_artist(MONET, "Claude Monet", entries("1", 12)),
            DEGAS: an_artist(DEGAS, "Edgar Degas", entries("2", 12)),
            KLEE: an_artist(KLEE, "Paul Klee", entries("4", 12)),
        },
        topics={
            IMPRESSIONISM: a_topic(IMPRESSIONISM, "Impressionism", TopicKind.MOVEMENT),
            SEA: a_topic(SEA, "sea", TopicKind.SUBJECT),
        },
        topic_works={
            IMPRESSIONISM: [
                in_a_topic(f"Q3{number}", f"Painting {number}", maker=(f"Q8{number}", f"Painter {number}"))
                for number in range(12)
            ],
            SEA: [in_a_topic(f"Q5{number}", f"Seascape {number}") for number in range(12)],
        },
        people={"Paul Klee": [RegistryPerson(qid=ItemId(KLEE), label=RegistryText("Paul Klee"))]},
        topics_found={"Sea": [a_topic(SEA, "sea", TopicKind.SUBJECT)]},
    )


def held_by(services, artist: str, qid: str) -> None:
    work = a_picture(services, f"A work of {artist}", artist=artist)
    services.identity.set_artist_identity(work.artist_id, qid)


@pytest.fixture
def held(services):
    """One Monet, in Impressionism, and one Degas: both artists matched."""
    held_by(services, "Claude Monet", MONET)
    held_by(services, "Edgar Degas", DEGAS)
    in_topic(services, "Impressionism", IMPRESSIONISM, VocabularyKind.MOVEMENT)
    return services


def in_topic(services, value: str, qid: str, kind: VocabularyKind) -> None:
    work = services.catalogue.list_artworks().entries[0].artwork
    services.catalogue.record_facet(
        artwork_id=work.id, kind=kind, value=value, value_qid=qid, derivation=FacetDerivation.INFERRED
    )


def qids(view) -> list[str]:
    return [offer.work.qid for offer in view.offers]


def reasons(view) -> set[Reason]:
    return {reason for offer in view.offers for reason in offer.work.reasons}


def following(view) -> list[str]:
    """The offers that follow from what is held or loved, and not from the date alone."""
    return [offer.work.qid for offer in view.offers if {reason.kind for reason in offer.work.reasons} != {ReasonKind.CHOSEN}]


def chosen(view) -> list[str]:
    """The offers there is no reason for but the date."""
    return [qid for qid in qids(view) if qid not in following(view)]


# -- what is offered -----------------------------------------------------------


def test_finds_come_from_what_is_held_each_for_a_true_reason(held):
    held.finds.gather()

    view = held.finds.today()

    assert (view.state, view.reason) == (OffersState.READY, None)
    assert len(qids(view)) == len(set(qids(view))) == SHOWN
    assert reasons(view) == {
        Reason(ReasonKind.ARTIST, "Claude Monet"),
        Reason(ReasonKind.ARTIST, "Edgar Degas"),
        Reason(ReasonKind.MOVEMENT, "Impressionism"),
    }
    for offer in view.offers:
        [reason] = offer.work.reasons
        if reason.kind is ReasonKind.ARTIST:
            assert offer.work.artist == reason.value
    artists = [offer.work.artist for offer in view.offers]
    assert max(artists.count(artist) for artist in set(artists)) == 2


@pytest.mark.parametrize("doubted", [True, None], ids=["it may not be", "Commons did not say"])
def test_a_find_is_never_a_picture_that_may_not_be_of_the_work(held, registry, doubted):
    """However well known: a day of eight is made of the others."""
    for artist in (MONET, DEGAS):
        known = registry.artists[artist]
        registry.artists[artist] = replace(known, works=tuple(replace(work, image_doubted=doubted) for work in known.works))

    held.finds.gather()

    assert reasons(held.finds.today()) == {Reason(ReasonKind.MOVEMENT, "Impressionism")}


def test_the_days_finds_are_pictures_where_there_are_eight(held, registry):
    """Forty statues better known than any painting, and enough paintings behind them."""
    statues = [
        in_a_topic(f"Q9{number}", f"Statue {number}", maker=(f"Q7{number}", f"Sculptor {number}"), form=WorkForm.OBJECT)
        for number in range(40)
    ]
    registry.topic_works_of[IMPRESSIONISM] = [*statues, *registry.topic_works_of[IMPRESSIONISM]]

    held.finds.gather()

    assert {offer.work.form for offer in held.finds.today().offers} == {WorkForm.PICTURE}
    assert len(held.finds.today().offers) == SHOWN


def test_a_day_with_few_pictures_is_filled_up_with_sculpture_to_eight(held, registry):
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", entries("1", 1))
    registry.artists[DEGAS] = an_artist(DEGAS, "Edgar Degas", [an_entry("Q20", "Little Dancer", form=WorkForm.OBJECT)])
    registry.topic_works_of[IMPRESSIONISM] = [
        in_a_topic(f"Q9{number}", f"Statue {number}", maker=(f"Q7{number}", f"Sculptor {number}"), form=WorkForm.OBJECT)
        for number in range(20)
    ]

    held.finds.gather()

    offers = held.finds.today().offers
    # The artist held is reason enough for a sculpture; the movement is not, and only fills the day.
    assert [offer.work.artist for offer in offers[:2]] == ["Claude Monet", "Edgar Degas"]
    assert [offer.work.form for offer in offers] == [WorkForm.PICTURE] + [WorkForm.OBJECT] * (SHOWN - 1)


def test_a_loved_artists_sculpture_is_reason_enough_and_a_loved_subjects_is_not(services, registry):
    registry.artists[KLEE] = an_artist(KLEE, "Paul Klee", [an_entry("Q40", "A puppet", form=WorkForm.OBJECT)])
    registry.topic_works_of[SEA] = [
        in_a_topic("Q90", "Neptune", maker=("Q70", "A Sculptor"), form=WorkForm.OBJECT),
        *(in_a_topic(f"Q5{number}", f"Seascape {number}", maker=(f"Q6{number}", f"Painter {number}")) for number in range(12)),
    ]
    services.taste.set_affinity(kind="artist", value="Paul Klee", sentiment="loves", open_to_more=True)
    services.taste.set_affinity(kind="subject", value="Sea", sentiment="loves", open_to_more=True)

    services.finds.gather()

    kept = services.finds._editions.get(services.finds._day().isoformat())
    assert [work.title for work in kept.works if work.form is WorkForm.OBJECT] == ["A puppet"]


def test_a_print_in_three_museums_is_one_find(held, registry):
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", [an_entry(f"Q1{number}", "The Wave") for number in range(3)])

    held.finds.gather()

    assert [offer.work.title for offer in held.finds.today().offers].count("The Wave") == 1


def test_what_is_loved_is_followed_though_nothing_of_it_is_held(services):
    services.taste.set_affinity(kind="artist", value="Paul Klee", sentiment="loves", open_to_more=True)
    services.taste.set_affinity(kind="subject", value="Sea", sentiment="likes", open_to_more=True)

    services.finds.gather()

    # By the household's own word, which is what a page can say it said.
    assert reasons(services.finds.today()) == {Reason(ReasonKind.TASTE, "Paul Klee"), Reason(ReasonKind.TASTE, "Sea")}


def test_a_loved_subject_is_not_followed_to_a_movement_of_the_same_name(services, registry):
    a_picture(services, "Unmatched", artist="Somebody")
    registry.topics_found["Sea"] = [a_topic(IMPRESSIONISM, "sea", TopicKind.MOVEMENT)]
    services.taste.set_affinity(kind="subject", value="Sea", sentiment="loves", open_to_more=True)

    services.finds.gather()

    assert reasons(services.finds.today()) == {Reason(ReasonKind.CHOSEN)}


def test_a_loved_name_two_people_share_is_followed_to_neither(services, registry):
    a_picture(services, "Unmatched", artist="Somebody")
    registry.people["Paul Klee"].append(RegistryPerson(qid=ItemId(GOYA), label=RegistryText("Paul Klee")))
    services.taste.set_affinity(kind="artist", value="Paul Klee", sentiment="loves", open_to_more=True)

    services.finds.gather()

    assert reasons(services.finds.today()) == {Reason(ReasonKind.CHOSEN)}
    assert registry.asked_about == []


@pytest.mark.parametrize("sentiment", ["cool", "loves"])
def test_what_the_household_wants_no_more_of_is_not_asked_about(held, registry, sentiment):
    """Someone may love Degas and have enough of him: the two are separate facts."""
    held.taste.set_affinity(kind="artist", value="edgar degas", sentiment=sentiment, open_to_more=False)
    held.taste.set_affinity(kind="movement", value="Impressionism", sentiment=sentiment, open_to_more=False)

    held.finds.gather()

    # Two by Monet are not a day, so the date's own fill it.
    assert reasons(held.finds.today()) == {Reason(ReasonKind.ARTIST, "Claude Monet"), Reason(ReasonKind.CHOSEN)}
    assert DEGAS not in registry.asked_about


def test_a_topic_too_broad_to_be_a_reason_is_not_asked_about(services, registry):
    work = a_picture(services, "Held")
    for kind, qid, label in (
        (VocabularyKind.SUBJECT, "Q191163", "landscape painting"),
        (VocabularyKind.MOVEMENT, "Q38166", "modern art"),
        (VocabularyKind.SUBJECT, SEA, "sea"),
    ):
        services.catalogue.record_facet(
            artwork_id=work.id, kind=kind, value=label, value_qid=qid, derivation=FacetDerivation.INFERRED
        )

    services.finds.gather()

    assert {qid for _, qid in registry.topic_sections_asked} == {SEA}


def test_what_the_household_has_acted_on_is_left_out_as_soon_as_it_has(held, discovery_store, run, monkeypatch):
    held.finds.gather()
    first = held.finds.today().offers
    waiting, wanted, declined, getting, taken = [offer.work for offer in first[:5]]
    a_proposal(discovery_store, run, wanted.title, wanted.artist, qid=wanted.qid, verdict=Verdict.WANTED)
    a_proposal(discovery_store, run, declined.title, declined.artist, qid=None, verdict=Verdict.REJECTED)
    in_review = a_proposal(discovery_store, run, waiting.title, waiting.artist, qid=waiting.qid, verdict=Verdict.PENDING)
    monkeypatch.setattr(held.discovery, "works_awaiting_review", lambda: [in_review])
    monkeypatch.setattr(held.discovery, "items_being_got", lambda: frozenset({getting.qid}))
    a_picture(held, taken.title, artist=taken.artist, qid=taken.qid)

    now = qids(held.finds.today())

    assert not {work.qid for work in (waiting, wanted, declined, getting, taken)} & set(now)
    # The ones left stay where they were, and others stand in for the five.
    assert now[:3] == [offer.work.qid for offer in first[5:]]
    assert len(now) == SHOWN


# -- another eight tomorrow ----------------------------------------------------


def test_the_page_is_the_same_all_day_and_none_comes_back_the_next(held, shared_clock):
    held.finds.gather()
    today = qids(held.finds.today())
    shared_clock.advance(timedelta(hours=9))
    held.finds.gather()
    assert qids(held.finds.today()) == today

    shared_clock.advance(timedelta(hours=9))

    # Gathered yesterday: the first person up does not wait for the job.
    tomorrow = held.finds.today()
    assert tomorrow.state is OffersState.READY
    assert not set(qids(tomorrow)) & set(today)


def test_finds_go_on_being_new_until_there_are_no_others(held, shared_clock):
    """Thirty-six works lead out of this library, and an artist's no more than two a day: none is seen twice in three days."""
    seen: list[str] = []
    for _ in range(3):
        held.finds.gather()
        seen.extend(qids(held.finds.today()))
        shared_clock.advance(A_DAY)

    assert len(seen) == len(set(seen)) == 3 * SHOWN


def test_a_painter_of_two_pictures_does_not_bring_them_back_while_others_wait(services, registry, shared_clock):
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", entries("1", 2))
    held_by(services, "Claude Monet", MONET)
    in_topic(services, "Impressionism", IMPRESSIONISM, VocabularyKind.MOVEMENT)
    services.finds.gather()
    first = {reason.kind for reason in reasons(services.finds.today())}
    assert first == {ReasonKind.ARTIST, ReasonKind.MOVEMENT}
    shared_clock.advance(A_DAY)

    second = qids(services.finds.today())

    # Six of the movement's twelve were not shown: they lead, and what was shown yesterday makes up the eight.
    assert {qid[:2] for qid in second[:6]} == {"Q3"}


@pytest.mark.parametrize("left", [0, 5, 11])
def test_a_picture_turned_down_does_not_hold_its_painters_place(services, registry, discovery_store, run, left):
    """Two a day by one artist, and only two of these three can be the first two dealt."""
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", entries("1", 12))
    held_by(services, "Claude Monet", MONET)
    for number in set(range(12)) - {left}:
        a_proposal(discovery_store, run, f"Work 1-{number}", "Claude Monet", qid=f"Q1{number}", verdict=Verdict.REJECTED)

    services.finds.gather()

    assert following(services.finds.today()) == [f"Q1{left}"]


def test_when_there_are_no_others_the_longest_ago_come_back(services, registry, shared_clock):
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", entries("1", 3))
    held_by(services, "Claude Monet", MONET)

    shown = []
    for _ in range(4):
        services.finds.gather()
        shown.append(following(services.finds.today()))
        shared_clock.advance(A_DAY)

    # Two a day by one artist, of three: each day leads with the one the day before left out.
    assert all(len(day) == 2 for day in shown)
    assert all(after[0] not in before for before, after in pairwise(shown))


# -- a library with nothing in it ----------------------------------------------


class TestSomewhereToBegin:
    @pytest.fixture
    def registry(self, registry):
        """Every movement a library may begin with lists twelve paintings and a better known statue."""
        for place, qid in enumerate(_BEGINNINGS, start=10):
            registry.topics[qid] = a_topic(qid, f"Movement {place}", TopicKind.MOVEMENT)
            registry.topic_works_of[qid] = [
                in_a_topic(f"Q6{place}99", f"Statue {place}", maker=(f"Q7{place}99", f"Sculptor {place}"), form=WorkForm.OBJECT),
                *(
                    in_a_topic(
                        f"Q6{place}{number:02}",
                        f"Painting {place}-{number}",
                        maker=(f"Q7{place}{number:02}", f"Painter {number}"),
                    )
                    for number in range(12)
                ),
            ]
        return registry

    def test_the_first_page_has_pictures_before_any_pass_and_with_wikidata_silent(self, services, registry):
        """The first minute: nothing gathered, and a registry that will never answer."""
        registry.failing = True

        view = services.finds.today()

        assert (view.state, view.reason, len(view.offers)) == (OffersState.READY, None, SHOWN)
        assert reasons(view) == {Reason(ReasonKind.CHOSEN)}
        assert set(qids(view)) <= {work.qid for work in FIRST_EDITION}
        # And the pass that comes after does not swap the page under the reader.
        services.finds.gather()
        assert qids(services.finds.today()) == qids(view)

    def test_the_three_first_days_deal_every_picture_the_server_carries(self, services, registry, shared_clock):
        seen: list[str] = []
        for _ in range(3):
            services.finds.gather()
            seen.extend(qids(services.finds.today()))
            shared_clock.advance(A_DAY)

        assert sorted(seen) == sorted(work.qid for work in FIRST_EDITION)
        # The registry is asked first by the third pass, which gathers the fourth day too.
        assert len([asked for asked, _ in registry.topic_sections_asked if asked == "works"]) == 4

    def test_one_turned_down_is_replaced_on_the_first_page_too(self, services, registry, discovery_store, run):
        registry.failing = True
        first = services.finds.today().offers[0].work
        a_proposal(discovery_store, run, first.title, first.artist, qid=first.qid, verdict=Verdict.REJECTED)

        now = qids(services.finds.today())

        assert first.qid not in now
        assert len(now) == SHOWN

    def test_with_wikidata_silent_for_good_there_are_still_pictures_every_day(self, services, registry, shared_clock):
        registry.failing = True
        for _ in range(5):
            services.finds.gather()
            assert len(services.finds.today().offers) == SHOWN
            shared_clock.advance(A_DAY)

    def test_a_library_with_nothing_in_it_is_offered_pictures_from_several_movements(self, services, shared_clock):
        # The three days the server's own pictures fill, and then the registry's.
        for _ in range(3):
            services.finds.gather()
            shared_clock.advance(A_DAY)
        done = services.finds.gather()

        view = services.finds.today()
        assert (view.state, len(view.offers), done.reason) == (OffersState.READY, SHOWN, None)
        assert {offer.work.form for offer in view.offers} == {WorkForm.PICTURE}
        assert len({qid[:4] for qid in qids(view)}) == 4
        # Nobody here has or loves anything yet, so nothing but the date is claimed.
        assert reasons(view) == {Reason(ReasonKind.CHOSEN)}

    def test_a_different_handful_every_day(self, services, shared_clock):
        seen: list[str] = []
        for _ in range(7):
            services.finds.gather()
            seen.extend(qids(services.finds.today()))
            shared_clock.advance(A_DAY)

        assert len(seen) == len(set(seen)) == 7 * SHOWN

    def test_keeping_the_first_picture_takes_none_of_the_others_away(self, services, registry):
        """Two more by its painter come beside them, first, and the page is the same at the next pass."""
        services.finds.gather()
        began = [offer.work for offer in services.finds.today().offers]
        kept = began[2]
        registry.artists[kept.artist_qid] = an_artist(kept.artist_qid, kept.artist, entries("7", 12))
        a_picture(services, kept.title, artist=kept.artist, qid=kept.qid)
        services.identity.set_artist_identity(services.catalogue.list_artworks().entries[0].artwork.artist_id, kept.artist_qid)

        services.finds.gather()

        now = services.finds.today()
        assert [offer.work.reasons for offer in now.offers[:2]] == [(Reason(ReasonKind.ARTIST, kept.artist),)] * 2
        assert len(following(now)) == 2
        assert chosen(now)[:7] == [work.qid for work in began if work is not kept]
        assert len(chosen(now)) == SHOWN
        services.finds.gather()
        assert qids(services.finds.today()) == qids(now)

    def test_the_first_day_keeps_its_pictures_though_what_is_held_could_fill_it(self, services):
        """A collection brought in at noon: the day goes on as it began, with four beside it, and tomorrow is its own."""
        services.finds.gather()
        began = qids(services.finds.today())
        held_by(services, "Claude Monet", MONET)
        in_topic(services, "Impressionism", IMPRESSIONISM, VocabularyKind.MOVEMENT)

        services.finds.gather()

        now = services.finds.today()
        assert chosen(now) == began
        assert len(following(now)) == 4

    def test_a_library_that_fills_a_day_by_itself_is_offered_nothing_by_the_date(self, services, shared_clock):
        services.finds.gather()
        held_by(services, "Claude Monet", MONET)
        in_topic(services, "Impressionism", IMPRESSIONISM, VocabularyKind.MOVEMENT)
        services.finds.gather()
        shared_clock.advance(A_DAY)

        tomorrow = services.finds.today()

        assert (len(tomorrow.offers), chosen(tomorrow)) == (SHOWN, [])

    @pytest.mark.parametrize("matched", [True, False], ids=["one painter", "nothing matched"])
    @pytest.mark.parametrize("silent", [False, True], ids=["answering", "silent from the first keep"])
    def test_a_small_library_never_has_fewer_than_an_empty_one(self, services, registry, shared_clock, matched, silent):
        """Whether anything follows from the one work held, and whether Wikidata goes on answering, for a week."""
        services.finds.gather()
        if matched:
            held_by(services, "Claude Monet", MONET)
        else:
            a_picture(services, "Unmatched", artist="Somebody")
        registry.failing = silent
        for _ in range(7):
            services.finds.gather()
            now = services.finds.today()
            assert (now.state, len(chosen(now))) == (OffersState.READY, SHOWN)
            makers = [offer.work.artist_qid for offer in now.offers]
            assert max(makers.count(maker) for maker in makers) <= 2
            assert len(following(now)) == (2 if matched and not silent else 0)
            shared_clock.advance(A_DAY)

    def test_no_painter_has_more_than_two_across_what_follows_and_what_the_date_chose(self, services, shared_clock):
        """The server carries one Klee, and a held one leads to two: the day it is dealt has it and one more."""
        [senecio] = [work.qid for work in FIRST_EDITION if work.artist_qid == KLEE]
        held_by(services, "Paul Klee", KLEE)
        klees = {}
        for _ in range(3):
            services.finds.gather()
            offers = services.finds.today().offers
            klees[senecio in qids(services.finds.today())] = sum(offer.work.artist_qid == KLEE for offer in offers)
            shared_clock.advance(A_DAY)

        assert klees == {True: 2, False: 2}

    def test_what_the_date_chose_in_an_outage_is_chosen_again_after_it(self, services, registry, shared_clock):
        a_picture(services, "Unmatched", artist="Somebody")
        for _ in range(2):
            services.finds.gather()
            shared_clock.advance(A_DAY)
        registry.failing = True
        # The fourth day is the first the registry is asked for.
        assert services.finds.gather().reason is NoOffers.REGISTRY_UNAVAILABLE
        registry.failing = False

        services.finds.gather()
        shared_clock.advance(A_DAY)

        assert not {work.qid for work in FIRST_EDITION} & set(qids(services.finds.today()))

    def test_movements_that_list_too_few_are_made_up_with_the_pictures_the_server_carries(self, services, registry, shared_clock):
        for qid in _BEGINNINGS:
            registry.topic_works_of[qid] = registry.topic_works_of[qid][1:2]
        for _ in range(4):
            services.finds.gather()
            shared_clock.advance(A_DAY)

        now = qids(services.finds.today())

        assert len(now) == SHOWN
        assert len({work.qid for work in FIRST_EDITION} & set(now)) == 4

    def test_what_followed_in_the_morning_is_there_at_supper(self, services, registry):
        services.finds.gather()
        held_by(services, "Claude Monet", MONET)
        services.finds.gather()
        morning = following(services.finds.today())
        held_by(services, "Edgar Degas", DEGAS)
        services.taste.set_affinity(kind="artist", value="Claude Monet", sentiment="likes", open_to_more=False)

        services.finds.gather()

        assert following(services.finds.today())[:2] == morning
        assert Reason(ReasonKind.ARTIST, "Edgar Degas") in reasons(services.finds.today())

    def test_a_picture_the_date_chose_that_follows_too_says_what_it_follows_from(self, services, registry):
        """Once, where it stood, and with the reason that is about them first."""
        services.finds.gather()
        began = qids(services.finds.today())
        first = services.finds.today().offers[3].work
        registry.artists[first.artist_qid] = an_artist(first.artist_qid, first.artist, [an_entry(first.qid, first.title)])
        held_by(services, first.artist, first.artist_qid)

        services.finds.gather()

        now = services.finds.today()
        assert qids(now) == began
        assert now.offers[3].work.reasons == (Reason(ReasonKind.ARTIST, first.artist), Reason(ReasonKind.CHOSEN))

    def test_the_first_sweep_after_a_first_work_wakes_the_job(self, services):
        services.finds.gather()
        # The second pass finds both days gathered, and still has only somewhere to begin.
        services.finds.gather()
        services.finds.topics_swept()

        waiter = threading.Thread(target=services.finds.wait_for_work, daemon=True)
        waiter.start()
        waiter.join(30.0)

        assert not waiter.is_alive()

    def test_an_outage_does_not_take_them_away(self, services, registry):
        services.finds.gather()
        began = qids(services.finds.today())
        held_by(services, "Claude Monet", MONET)
        registry.failing = True

        assert services.finds.gather().reason is NoOffers.REGISTRY_UNAVAILABLE

        assert qids(services.finds.today()) == began


# -- when there is nothing -----------------------------------------------------


def test_before_the_first_pass_it_is_being_gathered(held, registry):
    view = held.finds.today()

    assert (view.state, view.reason, list(view.offers)) == (OffersState.GATHERING, None, [])
    assert registry.asked_about == []


def test_a_library_with_nothing_matched_is_offered_what_the_date_chose(services, registry):
    """As an empty one is: that nobody has matched a work yet is no reason to show less than before it came."""
    a_picture(services, "Unmatched", artist="Somebody")

    assert services.finds.gather().reason is None

    view = services.finds.today()
    assert (view.state, len(view.offers), reasons(view)) == (OffersState.READY, SHOWN, {Reason(ReasonKind.CHOSEN)})
    assert registry.topic_sections_asked == []


def test_an_outage_is_said_and_the_next_pass_gathers(held, registry):
    registry.failing = True
    held.finds.gather()
    assert (held.finds.today().state, held.finds.today().reason) == (OffersState.UNAVAILABLE, NoOffers.REGISTRY_UNAVAILABLE)

    registry.failing = False
    held.finds.gather()

    assert held.finds.today().state is OffersState.READY


def test_a_day_an_outage_left_thin_is_shown_and_gathered_again(held, registry, monkeypatch):
    def refused(topic, *, limit):
        raise RegistryUnavailable("Wikidata answered HTTP 504.")

    monkeypatch.setattr(registry, "topic_works", refused)
    held.finds.gather()
    thin = held.finds.today()
    assert (thin.state, len(thin.offers)) == (OffersState.READY, 4)

    monkeypatch.undo()
    done = held.finds.gather()

    assert len(done.gathered) == 2
    whole = qids(held.finds.today())
    assert len(whole) == SHOWN
    assert set(qids(thin)) <= set(whole)


class TestADayCommonsLeftThin:
    """It would not say what some pictures are of, and none of those is offered."""

    @pytest.fixture
    def kept_clock(self, shared_clock):
        return lambda: shared_clock().timestamp()

    @staticmethod
    def _looks_into(registry, *, first: int | None):
        """Have Commons say what the `first` pictures of each list are of, or all of them."""

        def looked(works):
            return tuple(
                replace(work, image_doubted=False if first is None or place < first else None) for place, work in enumerate(works)
            )

        for qid, known in registry.artists.items():
            registry.artists[qid] = replace(known, works=looked(known.works))
        for qid, works in registry.topic_works_of.items():
            registry.topic_works_of[qid] = list(looked(works))

    @pytest.mark.parametrize(("first", "found"), [(0, None), (1, 3)], ids=["none looked into", "a few"])
    def test_it_is_gathered_again_by_the_next_pass(self, held, registry, shared_clock, first, found):
        """As one an outage left thin, and not kept as all there is until tomorrow."""
        self._looks_into(registry, first=first)
        held.finds.gather()
        thin = held.finds.today()
        if found is None:
            assert (thin.state, thin.reason) == (OffersState.UNAVAILABLE, NoOffers.REGISTRY_UNAVAILABLE)
        else:
            assert (thin.state, len(thin.offers)) == (OffersState.READY, found)

        self._looks_into(registry, first=None)
        shared_clock.advance(timedelta(hours=1))
        held.finds.gather()

        assert len(held.finds.today().offers) == SHOWN

    @pytest.mark.parametrize("cut_short", ["the artists' works", "the movement's"])
    def test_whichever_list_was_cut_short(self, held, registry, shared_clock, cut_short):
        """The other kind has one work, and Commons has looked into that."""
        if cut_short == "the movement's":
            for qid in (MONET, DEGAS):
                registry.artists[qid] = replace(registry.artists[qid], works=registry.artists[qid].works[:1])
        else:
            registry.topic_works_of[IMPRESSIONISM] = registry.topic_works_of[IMPRESSIONISM][:1]
        self._looks_into(registry, first=1)
        held.finds.gather()
        assert len(held.finds.today().offers) == 3

        self._looks_into(registry, first=None)
        shared_clock.advance(timedelta(hours=1))
        held.finds.gather()

        assert len(held.finds.today().offers) > 3

    def test_a_day_with_enough_all_the_same_is_not(self, held, registry, shared_clock):
        self._looks_into(registry, first=8)
        held.finds.gather()
        today = qids(held.finds.today())
        assert len(today) == SHOWN

        shared_clock.advance(timedelta(hours=1))

        assert not held.finds.gather().gathered
        assert qids(held.finds.today()) == today


def test_a_pass_stopped_half_way_keeps_nothing(held, registry, monkeypatch):
    """The server is stopping: a few works kept as the day's would be all of it after the restart."""
    answer = registry.artist

    def stopped_meanwhile(qid, **asked):
        held.finds.stop()
        return answer(qid, **asked)

    monkeypatch.setattr(registry, "artist", stopped_meanwhile)

    done = held.finds.gather()

    assert registry.asked_about != []
    assert done.gathered == ()
    assert held.finds.today().state is OffersState.GATHERING


def test_reading_the_page_never_asks_the_registry(held, registry):
    held.finds.gather()
    registry.failing = True
    asked = (len(registry.asked_about), len(registry.topic_sections_asked))

    assert held.finds.today().state is OffersState.READY
    assert (len(registry.asked_about), len(registry.topic_sections_asked)) == asked


# -- the job -------------------------------------------------------------------


def test_a_pass_that_finds_both_days_gathered_asks_nothing(held, registry):
    held.finds.gather()
    asked = len(registry.asked_about)

    assert held.finds.gather() == Gathering()
    assert len(registry.asked_about) == asked


def test_the_running_job_gathers_and_says_on_system_tasks_what_it_did(held):
    board = TaskBoard()
    gathered = threading.Event()
    gather = held.finds.gather

    def gather_and_tell():
        done = gather()
        gathered.set()
        return done

    held.finds.gather = gather_and_tell

    stop = start_finds(held.finds, board=board)
    try:
        assert gathered.wait(30.0)
    finally:
        # Ends the wait for tomorrow, and joins the thread, so the pass has been told of.
        stop()

    [task] = board.readings()
    assert (task.task, task.title, task.last_outcome) == (FINDS_TASK, "Today's finds", Outcome.OK)
    assert task.last_detail == "16 works for 2026-01-01; 16 works for 2026-01-02"
    assert held.finds.today().state is OffersState.READY


def test_a_day_is_the_households_as_the_first_pages_is(held):
    """Noon in Greenwich on the first is one in the morning of the second in Auckland."""
    held.settings.set("time_zone", "Pacific/Auckland", surface=InitiatedBy.WEB_UI)

    gathered = held.finds.gather().gathered

    assert [day for day, _ in gathered] == [date(2026, 1, 2), date(2026, 1, 3)]
    assert held.today.today().date == date(2026, 1, 2)


def test_a_day_with_nothing_of_its_own_is_tried_again_when_the_topics_were_swept(services, registry):
    """A new library has nothing matched until its first sweep, and the finds job starts beside it."""
    a_picture(services, "Unmatched", artist="Somebody")
    services.finds.gather()
    assert reasons(services.finds.today()) == {Reason(ReasonKind.CHOSEN)}
    held_by(services, "Claude Monet", MONET)
    woken = threading.Event()

    def waiting():
        services.finds.wait_for_work()
        woken.set()

    waiter = threading.Thread(target=waiting, daemon=True)
    waiter.start()
    # Each pass of the sweep's own loop is these two.
    services.topic_sweep.run()
    services.topic_sweep.warm()

    assert woken.wait(30.0)
    services.finds.gather()
    assert Reason(ReasonKind.ARTIST, "Claude Monet") in reasons(services.finds.today())


class TestWithNoRegistry:
    @pytest.fixture
    def registry(self):
        return None

    def test_it_says_so_and_the_job_does_not_run(self, services, caplog):
        view = services.finds.today()
        assert (view.state, view.reason) == (OffersState.UNAVAILABLE, NoOffers.NOT_CONFIGURED)

        before = threading.active_count()
        with caplog.at_level("INFO"):
            start_finds(services.finds)()
        assert threading.active_count() == before
        assert any("WIKIDATA_USER_AGENT" in record.getMessage() for record in caplog.records)
