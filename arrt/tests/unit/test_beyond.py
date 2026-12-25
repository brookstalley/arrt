"""The works not held that a picture leads to (`library/services/beyond.py`), over a registry that answers, is slow, or fails."""

import threading
from dataclasses import replace

import pytest
from fakes import FakeRegistry
from galleries import a_picture
from registry_scenes import a_proposal, a_ref, a_topic, an_artist, an_entry, entries, in_a_topic

from arrt.library.forms import WorkForm
from arrt.library.reasons import Reason, ReasonKind
from arrt.library.registry import ItemId, RegistryCreator, RegistryText, RegistryUnavailable, RegistryWork, TopicKind
from arrt.library.services.beyond import OFFERED, BeyondService
from arrt.library.services.offers import NoOffers, OffersState, OfferState
from arrt.persistence.discovery_records import Verdict
from arrt.persistence.kept import KeptAnswers
from arrt.persistence.records import FacetDerivation, VocabularyKind
from arrt.services.errors import NotFound, ServiceError

MONET, DEGAS, MORISOT = "Q296", "Q46373", "Q105320"
IMPRESSIONISM, SUNRISE, SEA = "Q40415", "Q1187013", "Q165"

#: Long enough that only a hang reaches it.
_PATIENCE = 30.0


@pytest.fixture
def registry():
    return FakeRegistry(
        artists={
            MONET: an_artist(
                MONET,
                "Claude Monet",
                [
                    an_entry(SUNRISE, "Impression, Sunrise", year=1872),
                    an_entry("Q100", "Water Lilies", year=1906),
                    an_entry("Q101", "The Magpie", year=1868),
                    an_entry("Q102", "No picture of it", picture=False),
                ],
            )
        },
        topics={
            IMPRESSIONISM: a_topic(IMPRESSIONISM, "Impressionism", TopicKind.MOVEMENT),
            SEA: a_topic(SEA, "sea", TopicKind.SUBJECT),
        },
        topic_works={
            IMPRESSIONISM: [
                in_a_topic("Q200", "The Dance Class", maker=(DEGAS, "Edgar Degas"), year=1874),
                in_a_topic("Q201", "The Cradle", maker=(MORISOT, "Berthe Morisot"), year=1872),
                in_a_topic("Q202", "Unpictured", maker=(DEGAS, "Edgar Degas"), picture=False),
            ],
            SEA: [
                in_a_topic("Q100", "Water Lilies", maker=(MONET, "Claude Monet"), year=1906),
                in_a_topic("Q300", "The Wave"),
            ],
        },
    )


@pytest.fixture
def sunrise(services):
    """*Impression, Sunrise* as the library holds it once matched: its artist, its movement and its subject known."""
    work = a_picture(services, "Impression, Sunrise", artist="Claude Monet", date="1872", qid=SUNRISE)
    services.identity.set_artist_identity(work.artist_id, MONET)
    in_topic(services, work.id, VocabularyKind.MOVEMENT, "Impressionism", IMPRESSIONISM)
    in_topic(services, work.id, VocabularyKind.SUBJECT, "sea", SEA)
    return work


def in_topic(services, work_id: str, kind: VocabularyKind, value: str, qid: str) -> None:
    services.catalogue.record_facet(
        artwork_id=work_id, kind=kind, value=value, value_qid=qid, derivation=FacetDerivation.INFERRED
    )


def test_each_offer_is_a_picture_not_held_with_every_reason_that_is_true_of_it(services, sunrise):
    view = services.beyond.from_held(sunrise.id)

    assert (view.state, view.reason, view.complete) == (OffersState.READY, None, True)
    assert {offer.work.qid: set(offer.work.reasons) for offer in view.offers} == {
        "Q100": {Reason(ReasonKind.ARTIST, "Claude Monet"), Reason(ReasonKind.SUBJECT, "sea")},
        "Q101": {Reason(ReasonKind.ARTIST, "Claude Monet")},
        "Q200": {Reason(ReasonKind.MOVEMENT, "Impressionism")},
        "Q201": {Reason(ReasonKind.MOVEMENT, "Impressionism")},
        "Q300": {Reason(ReasonKind.SUBJECT, "sea")},
    }
    # Two reasons say more than one, so that work leads.
    first = view.offers[0].work
    assert (first.qid, first.title, first.artist, first.artist_qid, first.year) == (
        "Q100",
        "Water Lilies",
        "Claude Monet",
        MONET,
        1906,
    )
    assert first.image.startswith("https://commons.wikimedia.org/")


@pytest.mark.parametrize("doubted", [True, None], ids=["it may not be", "Commons did not say"])
def test_a_picture_that_may_not_be_of_the_work_is_not_offered_as_it(services, registry, sunrise, doubted):
    """The street copy of *Guernica*: neither its artist nor its topic leads to it."""
    monet = registry.artists[MONET]
    registry.artists[MONET] = replace(
        monet, works=tuple(replace(work, image_doubted=doubted if work.qid == "Q101" else False) for work in monet.works)
    )
    registry.topic_works_of[IMPRESSIONISM] = [
        replace(work, image_doubted=doubted if work.qid == "Q201" else False) for work in registry.topic_works_of[IMPRESSIONISM]
    ]

    assert {offer.work.qid for offer in services.beyond.from_held(sunrise.id).offers} == {"Q100", "Q200", "Q300"}


def test_each_offer_says_what_the_household_already_did_about_it(services, sunrise, discovery_store, run, monkeypatch):
    waiting = a_proposal(discovery_store, run, "The Magpie", "Claude Monet", qid="Q101", verdict=Verdict.PENDING)
    a_proposal(discovery_store, run, "The Dance Class", "Edgar Degas", qid=None, verdict=Verdict.REJECTED)
    a_proposal(discovery_store, run, "The Cradle", "Berthe Morisot", qid="Q201", verdict=Verdict.WANTED)
    monkeypatch.setattr(services.discovery, "works_awaiting_review", lambda: [waiting])
    monkeypatch.setattr(services.discovery, "items_being_got", lambda: frozenset({"Q300"}))

    offers = services.beyond.from_held(sunrise.id).offers

    assert {offer.work.qid: offer.state for offer in offers} == {
        "Q100": OfferState.IMAGE_FOUND,
        "Q101": OfferState.IN_REVIEW,
        # Turned down by its title and artist: the proposal was never matched to an item.
        "Q200": OfferState.DECLINED,
        "Q201": OfferState.WANTED,
        "Q300": OfferState.GETTING,
    }
    assert offers[-1].work.qid == "Q200"
    assert {offer.work.qid: offer.in_review.candidate_work_id for offer in offers if offer.in_review} == {"Q101": waiting.id}


def test_a_work_turned_down_under_another_title_is_known_by_its_item(services, sunrise, discovery_store, run):
    a_proposal(discovery_store, run, "Le Berceau", "B. Morisot", qid="Q201", verdict=Verdict.REJECTED)

    offers = services.beyond.from_held(sunrise.id).offers

    assert [offer.work.qid for offer in offers if offer.state is OfferState.DECLINED] == ["Q201"]


def test_a_work_nobody_named_is_offered_with_its_artist_and_turning_one_down_says_nothing_of_the_others(
    services, registry, sunrise, discovery_store, run
):
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", [an_entry("Q110", "Untitled"), an_entry("Q111", "Untitled")])
    a_proposal(discovery_store, run, "Untitled", "Claude Monet", qid="Q110", verdict=Verdict.REJECTED)

    offers = {offer.work.qid: offer for offer in services.beyond.from_held(sunrise.id).offers}

    assert (offers["Q111"].work.title, offers["Q111"].work.artist) == ("Untitled", "Claude Monet")
    assert (offers["Q110"].state, offers["Q111"].state) == (OfferState.DECLINED, OfferState.IMAGE_FOUND)


def test_a_work_with_two_reasons_leads_one_with_either(services, registry, sunrise):
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", entries("5", 12))
    both = in_a_topic("Q511", "Work 5-11", maker=(MONET, "Claude Monet"))
    registry.topic_works_of[SEA] = [*(in_a_topic(f"Q6{number}", f"Sea {number}") for number in range(11)), both]

    first = services.beyond.from_held(sunrise.id).offers[0].work

    assert first.qid == "Q511"
    assert {reason.kind for reason in first.reasons} == {ReasonKind.ARTIST, ReasonKind.SUBJECT}


def test_a_work_accepted_since_is_offered_no_more_and_the_topics_are_not_asked_again(services, registry, sunrise):
    services.beyond.from_held(sunrise.id)
    asked = len(registry.topic_sections_asked)
    a_picture(services, "Water Lilies", artist="Claude Monet", qid="Q100")

    view = services.beyond.from_held(sunrise.id)

    assert "Q100" not in {offer.work.qid for offer in view.offers}
    assert len(registry.topic_sections_asked) == asked


def test_a_part_that_failed_costs_only_itself(services, registry, sunrise, monkeypatch):
    def refused(topic, *, limit):
        raise RegistryUnavailable("Wikidata answered HTTP 504.")

    monkeypatch.setattr(registry, "topic_works", refused)

    view = services.beyond.from_held(sunrise.id)

    assert (view.state, view.complete) == (OffersState.READY, False)
    assert {offer.work.qid for offer in view.offers} == {"Q100", "Q101"}


@pytest.mark.parametrize("cleared", [set(), {"Q200"}], ids=["none looked into", "one of them"])
def test_a_work_is_not_said_to_lead_nowhere_while_commons_cannot_be_asked(services, registry, sunrise, cleared):
    """With a picture somebody has looked into there is an answer, and nothing to ask again for while the page waits."""

    def looked(works):
        return [replace(work, image_doubted=False if work.qid in cleared else None) for work in works]

    monet = registry.artists[MONET]
    registry.artists[MONET] = replace(monet, works=tuple(looked(monet.works)))
    registry.topic_works_of.update({qid: looked(works) for qid, works in registry.topic_works_of.items()})

    view = services.beyond.from_held(sunrise.id)

    assert ({offer.work.qid for offer in view.offers}, view.complete) == (cleared, True)
    assert (view.state, view.reason) == (
        (OffersState.READY, None) if cleared else (OffersState.UNAVAILABLE, NoOffers.REGISTRY_UNAVAILABLE)
    )


def test_nor_while_a_part_of_the_answer_is_still_to_come(services, registry, sunrise, monkeypatch):
    """Its artist has nothing else, and its topics did not answer: asked again a little later, they may."""
    registry.artists[MONET] = replace(registry.artists[MONET], works=())

    def refused(topic, *, limit):
        raise RegistryUnavailable("Wikidata answered HTTP 504.")

    monkeypatch.setattr(registry, "topic_works", refused)

    view = services.beyond.from_held(sunrise.id)

    assert (view.state, view.reason, view.complete) == (OffersState.UNAVAILABLE, NoOffers.REGISTRY_UNAVAILABLE, False)


def test_a_slow_part_is_left_out_and_its_answer_is_there_the_next_time(services, store, registry, sunrise, tmp_path):
    """The subject's works are held back until the first answer is in hand; the rest are kept already, so they are not late."""
    services.artists.works_by_qid(MONET)
    services.topics.works(IMPRESSIONISM)
    let_go = threading.Event()
    answers, asked = registry.topic_works, []

    def slowly(topic, *, limit):
        asked.append(topic.qid)
        assert let_go.wait(_PATIENCE)
        return answers(topic, limit=limit)

    registry.topic_works = slowly
    kept = KeptAnswers(tmp_path / "beyond.sqlite")
    beyond = BeyondService(
        store,
        registry,
        artists=services.artists,
        topics=services.topics,
        works=services.registry_works,
        undertakings=services.discovery,
        kept=kept,
        within_seconds=1.0,
    )
    try:
        early = beyond.from_held(sunrise.id)
    finally:
        let_go.set()
    late = beyond.from_held(sunrise.id)
    kept.close()

    assert (early.state, early.complete) == (OffersState.READY, False)
    assert {offer.work.qid for offer in early.offers} == {"Q100", "Q101", "Q200", "Q201"}
    assert late.complete
    assert "Q300" in {offer.work.qid for offer in late.offers}
    assert asked == [SEA]


def test_an_outage_is_said_and_is_not_an_empty_answer(services, registry, sunrise):
    registry.failing = True

    view = services.beyond.from_held(sunrise.id)

    assert (view.state, view.reason, list(view.offers)) == (OffersState.UNAVAILABLE, NoOffers.REGISTRY_UNAVAILABLE, [])


def test_a_work_nobody_has_matched_leads_nowhere_and_asks_nothing(services, registry):
    unmatched = a_picture(services, "Unmatched", artist="Somebody")

    view = services.beyond.from_held(unmatched.id)

    assert (view.state, view.reason) == (OffersState.UNAVAILABLE, NoOffers.NOTHING_TO_GO_ON)
    assert (registry.asked_about, registry.topic_sections_asked) == ([], [])


def test_no_artist_is_offered_more_than_four_times_and_no_answer_is_longer_than_a_page(services, registry, sunrise):
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", entries("5", 9))
    registry.topic_works_of[IMPRESSIONISM] = [
        in_a_topic(f"Q6{number}", f"Painting {number}", maker=(f"Q7{number // 6}", f"Painter {number // 6}"))
        for number in range(30)
    ]

    offers = services.beyond.from_held(sunrise.id).offers

    makers = [offer.work.artist for offer in offers]
    assert len(offers) == OFFERED
    assert max(makers.count(maker) for maker in set(makers)) == 4


def test_the_same_picture_leads_to_the_same_works_and_another_by_the_artist_to_others(services, registry):
    """Four of an artist's twenty-four are shown: one answer for all five of these would hide the rest for good."""
    registry.artists[MONET] = an_artist(MONET, "Claude Monet", entries("5", 24))
    works = [a_picture(services, f"Haystack {number}", artist="Claude Monet", qid=f"Q10{number}").id for number in range(5)]
    services.identity.set_artist_identity(services.catalogue.get_artwork(works[0]).artist.id, MONET)

    def offered(work_id: str) -> tuple[str, ...]:
        return tuple(offer.work.qid for offer in services.beyond.from_held(work_id).offers)

    answers = [offered(work_id) for work_id in works]

    assert [offered(work_id) for work_id in works] == answers
    assert {len(answer) for answer in answers} == {4}
    assert len({frozenset(answer) for answer in answers}) > 1


def test_a_work_is_followed_out_by_the_subject_fewest_held_works_share(services, registry, sunrise):
    """A portrait of a man with a pear leads to pears."""
    for number, held in enumerate((3, 2, 1)):
        qid = f"Q90{number}"
        registry.topics[qid] = a_topic(qid, f"subject {number}", TopicKind.SUBJECT)
        in_topic(services, sunrise.id, VocabularyKind.SUBJECT, f"subject {number}", qid)
        for other in range(held + 1):
            work = a_picture(services, f"Other {number}-{other}")
            in_topic(services, work.id, VocabularyKind.SUBJECT, f"subject {number}", qid)

    services.beyond.from_held(sunrise.id)

    asked = {qid for section, qid in registry.topic_sections_asked if section == "works"}
    assert asked == {IMPRESSIONISM, SEA, "Q902"}


def test_a_work_is_followed_out_by_what_it_is_of_and_never_by_its_genre_or_what_is_in_it(services, registry):
    """*The Magpie* led to an Annunciation as "Same subject: landscape", and a Vermeer to a beheading by an earring."""
    magpie = a_picture(services, "The Magpie in Winter", artist="Claude Monet")
    for qid, subject in (
        ("Q191163", "landscape painting"),
        ("Q107425", "landscape"),
        ("Q148993", "earring"),
        ("Q30", "fence"),
        ("Q31", "snow"),
        ("Q32", "Étretat"),
        ("Q33", "winter"),
    ):
        registry.topics[qid] = a_topic(qid, subject, TopicKind.SUBJECT)
        in_topic(services, magpie.id, VocabularyKind.SUBJECT, subject, qid)

    services.beyond.from_held(magpie.id)

    # What its title names, then a place by name; the snow is true too, and comes third.
    assert [qid for section, qid in sorted(registry.topic_sections_asked) if section == "works"] == ["Q32", "Q33"]


def test_a_picture_of_nothing_is_followed_by_two_movements_and_one_of_something_by_one(services, registry):
    """Newman's *Black Fire I* led to Newman alone: the rarest of his movements has nobody else a picture may be shown by."""
    movements = {"Q177725": "abstract expressionism", "Q1164982": "Color Field", "Q1972942": "New York School"}
    abstract, figured = (a_picture(services, title, artist="Somebody") for title in ("Black Fire I", "The Sea"))
    for qid, name in movements.items():
        registry.topics[qid] = a_topic(qid, name, TopicKind.MOVEMENT)
        for work in (abstract, figured):
            in_topic(services, work.id, VocabularyKind.MOVEMENT, name, qid)
    in_topic(services, figured.id, VocabularyKind.SUBJECT, "sea", SEA)

    services.beyond.from_held(abstract.id)
    followed = {qid for section, qid in registry.topic_sections_asked if section == "works"}
    registry.topic_sections_asked.clear()
    services.beyond.from_held(figured.id)

    assert followed == {"Q177725", "Q1164982"}
    assert {qid for section, qid in registry.topic_sections_asked if section == "works"} == {SEA}


def test_a_self_portrait_leads_to_the_artists_works_and_to_other_pictures_of_them(services, registry):
    """One person is both who made it and who it is of: two questions, and neither answers for the other."""
    registry.topics[MONET] = a_topic(MONET, "Claude Monet", TopicKind.SUBJECT)
    registry.topic_works_of[MONET] = [in_a_topic("Q400", "Claude Monet Reading", maker=("Q39931", "Auguste Renoir"), year=1873)]
    work = a_picture(services, "Self-Portrait with a Beret", artist="Claude Monet", date="1886", qid="Q401")
    services.identity.set_artist_identity(work.artist_id, MONET)
    in_topic(services, work.id, VocabularyKind.SUBJECT, "Claude Monet", MONET)

    view = services.beyond.from_held(work.id)

    assert (view.state, view.complete) == (OffersState.READY, True)
    assert {offer.work.qid: set(offer.work.reasons) for offer in view.offers} == {
        SUNRISE: {Reason(ReasonKind.ARTIST, "Claude Monet")},
        "Q100": {Reason(ReasonKind.ARTIST, "Claude Monet")},
        "Q101": {Reason(ReasonKind.ARTIST, "Claude Monet")},
        "Q400": {Reason(ReasonKind.SUBJECT, "Claude Monet")},
    }


def test_a_work_with_nothing_to_say_but_a_genre_an_earring_and_modern_art_leads_nowhere(services, registry):
    work = a_picture(services, "Untold", artist="Somebody")
    in_topic(services, work.id, VocabularyKind.SUBJECT, "portrait", "Q134307")
    in_topic(services, work.id, VocabularyKind.SUBJECT, "earring", "Q148993")
    in_topic(services, work.id, VocabularyKind.MOVEMENT, "modern art", "Q38166")

    view = services.beyond.from_held(work.id)

    assert (view.reason, registry.topic_sections_asked) == (NoOffers.NOTHING_TO_GO_ON, [])


class TestWhatIsMadeToHang:
    """A picture leads to pictures: a statue is offered for its own artist, or where there is little else."""

    BOURGEOIS = "Q159409"

    @pytest.fixture
    def registry(self, registry):
        """A movement as Commons shows a modern one: of its works that can be seen, five are sculpture and four painting."""
        registry.topic_works_of[IMPRESSIONISM] = [
            *(
                in_a_topic(
                    f"Q70{number}", f"Monument {number}", maker=(f"Q80{number}", f"Sculptor {number}"), form=WorkForm.OBJECT
                )
                for number in range(5)
            ),
            in_a_topic("Q710", "Called a work of art", maker=("Q810", "Somebody"), form=WorkForm.UNSAID),
            *(in_a_topic(f"Q72{number}", f"Canvas {number}", maker=(f"Q82{number}", f"Painter {number}")) for number in range(4)),
        ]
        return registry

    def test_pictures_come_first_then_the_artists_own_sculpture_and_no_other(self, services, registry, sunrise):
        registry.artists[MONET] = an_artist(
            MONET,
            "Claude Monet",
            [an_entry("Q90", "A bust he made", form=WorkForm.OBJECT), an_entry("Q91", "The Magpie"), an_entry("Q92", "Regattas")],
        )

        offers = services.beyond.from_held(sunrise.id).offers

        forms = [offer.work.form for offer in offers]
        assert [offer.work.qid for offer in offers if offer.work.form is WorkForm.OBJECT] == ["Q90"]
        assert forms == sorted(forms, key=[WorkForm.PICTURE, WorkForm.OBJECT].index)
        assert len(forms) == 9

    def test_others_bring_a_thin_answer_up_to_six_and_no_further_the_unsaid_before_the_sculpture(
        self, services, registry, sunrise
    ):
        registry.artists[MONET] = an_artist(MONET, "Claude Monet", [])
        registry.topic_works_of[SEA] = []
        registry.topic_works_of[IMPRESSIONISM] = registry.topic_works_of[IMPRESSIONISM][:-1]

        offers = services.beyond.from_held(sunrise.id).offers

        assert [offer.work.form for offer in offers] == [WorkForm.PICTURE] * 3 + [WorkForm.UNSAID] + [WorkForm.OBJECT] * 2

    def test_an_answer_with_only_sculpture_in_it_is_not_emptied(self, services, registry, sunrise):
        registry.artists[MONET] = an_artist(MONET, "Claude Monet", [])
        registry.topic_works_of[SEA] = []
        registry.topic_works_of[IMPRESSIONISM] = registry.topic_works_of[IMPRESSIONISM][:5]

        offers = services.beyond.from_held(sunrise.id).offers

        assert len(offers) == 5

    def test_from_a_sculpture_the_preference_turns_round(self, services, registry):
        spider = a_picture(services, "Spider", artist="Louise Bourgeois", medium="Bronze and steel", qid="Q7577002")
        in_topic(services, spider.id, VocabularyKind.MOVEMENT, "Impressionism", IMPRESSIONISM)

        offers = services.beyond.from_held(spider.id).offers

        # The five sculptures, and the one that may be, to bring it to six.
        assert [offer.work.form for offer in offers] == [WorkForm.OBJECT] * 5 + [WorkForm.UNSAID]

    def test_a_sculpture_not_held_leads_to_sculpture_as_a_held_one_does(self, services, registry):
        registry.works["Q7577002"] = RegistryWork(
            qid=ItemId("Q7577002"), title=RegistryText("Spider"), sitelinks=4, form=WorkForm.OBJECT
        )
        registry.work_topics["Q7577002"] = [a_ref(IMPRESSIONISM, "Impressionism", TopicKind.MOVEMENT)]

        offers = services.beyond.from_registry("Q7577002").offers

        assert offers[0].work.form is WorkForm.OBJECT

    def test_an_artists_paintings_take_turns_though_all_their_bronzes_are_better_known(self, services, registry, sunrise):
        """Four of an artist's are offered. Paintings left in the order of their renown would be the same four from every work."""
        bronzes = [an_entry(f"Q60{number}", f"Bronze {number}", form=WorkForm.OBJECT) for number in range(24)]
        registry.artists[MONET] = an_artist(MONET, "Claude Monet", [*bronzes, *entries("5", 12)])
        registry.topic_works_of[SEA] = registry.topic_works_of[IMPRESSIONISM] = []

        offered = {offer.work.qid for offer in services.beyond.from_held(sunrise.id).offers}

        assert len(offered) == 4
        assert offered < {f"Q5{number}" for number in range(12)}
        assert offered != {f"Q5{number}" for number in range(4)}

    def test_one_work_with_several_items_is_offered_once_with_every_reason(self, services, registry, sunrise):
        registry.artists[MONET] = an_artist(MONET, "Claude Monet", [an_entry("Q90", "The Magpie", year=1868)])
        registry.topic_works_of[SEA] = [
            in_a_topic("Q91", "The Magpie", maker=(MONET, "Claude Monet"), year=1869),
            in_a_topic("Q92", "The Magpie", maker=("Q999", "Somebody Else")),
        ]

        magpies = [offer.work for offer in services.beyond.from_held(sunrise.id).offers if offer.work.title == "The Magpie"]

        assert [(work.artist, {reason.kind for reason in work.reasons}) for work in magpies] == [
            ("Claude Monet", {ReasonKind.ARTIST, ReasonKind.SUBJECT}),
            ("Somebody Else", {ReasonKind.SUBJECT}),
        ]

    def test_three_untitled_works_by_one_artist_are_all_offered(self, services, registry, sunrise):
        registry.artists[MONET] = an_artist(MONET, "Claude Monet", [an_entry(f"Q9{number}", "Untitled") for number in range(3)])

        offers = services.beyond.from_held(sunrise.id).offers

        assert {offer.work.qid for offer in offers if offer.work.title == "Untitled"} == {"Q90", "Q91", "Q92"}

    def test_a_work_does_not_lead_to_another_cast_of_itself(self, services, registry):
        maman = a_picture(services, "Maman", artist="Louise Bourgeois", medium="Bronze", qid="Q180887")
        services.identity.set_artist_identity(maman.artist_id, self.BOURGEOIS)
        registry.artists[self.BOURGEOIS] = an_artist(
            self.BOURGEOIS,
            "Louise Bourgeois",
            [
                an_entry("Q66913618", "Maman", form=WorkForm.OBJECT),
                an_entry("Q3523338", "The Welcoming Hands", form=WorkForm.OBJECT),
            ],
        )

        assert [offer.work.qid for offer in services.beyond.from_held(maman.id).offers] == ["Q3523338"]


class TestFromTheRegistry:
    @pytest.fixture
    def wave(self, registry):
        """A work the library does not hold, by Monet, of the sea."""
        registry.works["Q100"] = RegistryWork(
            qid=ItemId("Q100"),
            title=RegistryText("Water Lilies"),
            sitelinks=40,
            creators=(RegistryCreator(qid=ItemId(MONET), name=RegistryText("Claude Monet")),),
        )
        registry.work_topics["Q100"] = [a_ref(SEA, "sea", TopicKind.SUBJECT)]
        registry.artist_topics[MONET] = [a_ref(IMPRESSIONISM, "Impressionism", TopicKind.MOVEMENT)]
        return "Q100"

    def test_a_work_not_held_leads_on_by_what_the_registry_says_of_it(self, services, wave):
        view = services.beyond.from_registry(wave)

        assert {offer.work.qid for offer in view.offers} == {SUNRISE, "Q101", "Q200", "Q201", "Q300"}

    def test_its_artists_movement_is_followed_only_if_it_was_going_when_the_work_was_made(self, services, registry, wave):
        """Kandinsky's pictures of 1912 led to the Bauhaus, which opened in 1919."""
        registry.works["Q100"] = replace(registry.works["Q100"], year=1790)

        view = services.beyond.from_registry(wave)

        assert {offer.work.qid for offer in view.offers} == {SUNRISE, "Q101", "Q300"}

    def test_what_the_registry_said_of_it_is_asked_once(self, services, registry, wave):
        services.beyond.from_registry(wave)
        services.beyond.from_registry(wave)

        assert len(registry.topics_asked) == 1

    def test_one_the_library_holds_leads_on_as_the_held_work_does(self, services, sunrise):
        assert services.beyond.from_registry(SUNRISE) == services.beyond.from_held(sunrise.id)

    def test_an_outage_is_said(self, services, registry, wave):
        registry.failing = True

        view = services.beyond.from_registry(wave)

        assert (view.state, view.reason) == (OffersState.UNAVAILABLE, NoOffers.REGISTRY_UNAVAILABLE)

    def test_a_malformed_item_is_refused(self, services):
        with pytest.raises(ServiceError):
            services.beyond.from_registry("Water Lilies")


def test_a_work_nobody_holds_is_refused_by_name(services):
    with pytest.raises(NotFound, match="no-such-work"):
        services.beyond.from_held("no-such-work")


class TestWithNoRegistry:
    @pytest.fixture
    def registry(self):
        return None

    def test_it_says_so_for_a_held_work_and_for_any_other(self, services):
        work = a_picture(services, "Alone", artist="Monet")

        for view in (services.beyond.from_held(work.id), services.beyond.from_registry("Q1")):
            assert (view.state, view.reason) == (OffersState.UNAVAILABLE, NoOffers.NOT_CONFIGURED)
