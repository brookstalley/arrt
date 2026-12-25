"""The works not held that a picture leads to: by its artist, in its movement, of its subject.

The other half of *related*: that one stays in the library, and this one goes
out of it. It asks nothing new of the registry. An artist's works and a topic's
are what the Artist and Topic pages ask and keep for a week, so a picture whose
artist's page was opened is answered at once, and one nobody asked about waits
for at most `ANSWER_WITHIN_SECONDS` and shows what arrived.

**A picture leads to pictures, and a sculpture to sculpture** (`offers.py` § the
module). What a held work is comes from its own label and topics, so it costs no
question.

**A slow part never costs the rest.** `complete` is false when something was
still being asked or could not be: the answer is what there was, and asking
again a little later has the remainder.
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Final

from arrt.library.forms import WorkForm, form_held
from arrt.library.movements import topics_of_a_work
from arrt.library.reasons import Reason, ReasonKind, worth_saying
from arrt.library.registry import ItemId, Registry, RegistryText, RegistryTopicRef, RegistryUnavailable, TopicKind
from arrt.library.repeats import work_name
from arrt.library.services.artists import REGISTRY_KEPT_FOR, ArtistService, RegistryState
from arrt.library.services.asking import Asker
from arrt.library.services.offers import (
    Listed,
    NoOffers,
    Offer,
    OffersState,
    OfferState,
    Standing,
    Undertakings,
    by_artist,
    dealt,
    gathered,
    in_topic,
    one_of_each,
    worth_offering,
)
from arrt.library.services.registry_works import RegistryWorkService, RegistryWorkState
from arrt.library.services.remembered import REMEMBERED, checked_qid
from arrt.library.services.topics import FACET_KINDS, TopicService, TopicState
from arrt.library.subjects import telling_first
from arrt.persistence.catalogue import CatalogueStore
from arrt.persistence.kept import JsonCodec, Kept, KeptAnswers
from arrt.persistence.records import ArtworkStatus, VocabularyKind
from arrt.services.errors import NotFound

log = logging.getLogger(__name__)

#: How long an answer waits for the registry. A query it has not kept takes one
#: to seven seconds, and a rare one twenty (`wikidata-findings.md`).
ANSWER_WITHIN_SECONDS: Final[float] = 6.0

#: Questions asked of the registry side by side, and how many more may wait.
#: Wikidata asks a client to keep to five.
_AT_ONCE: Final[int] = 4
_WAITING: Final[int] = 12

#: How many works are offered, and how many by one artist.
OFFERED: Final[int] = 12
_EACH_ARTIST: Final[int] = 4

#: Fewer than this is a thin answer, and works of the other form fill it up to here.
_ENOUGH: Final[int] = 6

#: How many movements and subjects are followed out of one work, of those that are
#: a reason at all (`reasons.worth_saying`): "portrait" leads everywhere, and
#: "pear" leads somewhere. An abstract picture is of nothing, and a second movement
#: stands in for what it would have been of.
_MOVEMENTS: Final[int] = 1
_SUBJECTS: Final[int] = 2
_MOVEMENTS_OF_ONE_WITH_NO_SUBJECT: Final[int] = 2

#: The kinds of topic followed, and the reason each gives.
_REASONS: Final[Mapping[TopicKind, ReasonKind]] = {
    TopicKind.MOVEMENT: ReasonKind.MOVEMENT,
    TopicKind.SUBJECT: ReasonKind.SUBJECT,
}


@dataclass(frozen=True, slots=True)
class BeyondView:
    """The works a picture leads to outside the library, or why there are none."""

    state: OffersState
    reason: NoOffers | None = None
    offers: Sequence[Offer] = ()
    #: False while part of the answer was late or could not be had.
    complete: bool = True


#: One way out of a work: what it leads by, and the item. Never the item alone, since
#: a self-portrait's artist and its subject are one person and two questions.
type _Question = tuple[ReasonKind, str]


@dataclass(frozen=True, slots=True)
class _LeadsOut:
    """What leads out of one work: its artist, and the topics it is in."""

    #: What decides which of many it leads to, so one picture always leads to the same.
    seed: str
    itself: str | None
    artist_qid: str | None
    topics: Sequence[RegistryTopicRef]
    #: What it is called, whose words say which of its subjects it is of.
    title: str = ""
    #: What it goes by (`repeats.work_name`), so that another cast of it is not where it leads.
    name: str | None = None
    #: The form of work it leads to first: its own, or a picture where nothing says.
    wanted: WorkForm = WorkForm.PICTURE


class BeyondService:
    """Say which works not held a work leads to."""

    def __init__(
        self,
        store: CatalogueStore,
        registry: Registry | None,
        *,
        artists: ArtistService,
        topics: TopicService,
        works: RegistryWorkService,
        undertakings: Undertakings,
        kept: KeptAnswers,
        within_seconds: float = ANSWER_WITHIN_SECONDS,
    ) -> None:
        self._store = store
        self._registry = registry
        self._artists = artists
        self._topics = topics
        self._works = works
        self._undertakings = undertakings
        self._within = within_seconds
        self._work_topics: Kept[str, tuple[RegistryTopicRef, ...]] = kept.namespace(
            # Named for the rule: what was kept under an earlier one is never read as this one's.
            "registry.work_topics.known_for",
            codec=JsonCodec(tuple[RegistryTopicRef, ...]),
            max_age=REGISTRY_KEPT_FOR,
            size=REMEMBERED,
        )
        self._asker: Asker[_Question, Listed] = Asker(name="beyond", at_once=_AT_ONCE, waiting=_WAITING)
        self._facts: Asker[str, _LeadsOut] = Asker(name="beyond-facts", at_once=_AT_ONCE, waiting=_WAITING)

    def from_held(self, artwork_id: str) -> BeyondView:
        """Beyond a held work; an unknown id is refused."""
        with self._store.reading():
            work = self._store.get_artwork(artwork_id)
            if work is None:
                raise NotFound(f"No artwork with id {artwork_id!r} is in the Library.")
            artist = None if work.artist_id is None else self._store.get_artist(work.artist_id)
            facets = self._store.list_facets(artwork_id)
        kinds = {kind: topic for topic, kind in FACET_KINDS.items()}
        topics = [
            RegistryTopicRef(qid=ItemId(facet.value_qid), label=RegistryText(facet.value), kind=kinds[facet.kind])
            for facet in facets
            if facet.kind in kinds and facet.value_qid is not None
        ]
        return self._beyond(
            _LeadsOut(
                seed=artwork_id,
                itself=work.wikidata_qid,
                artist_qid=None if artist is None else artist.wikidata_qid,
                topics=topics,
                title=work.title,
                name=work_name(work.title, None if artist is None else artist.name),
                wanted=_led_to(
                    form_held(
                        work.medium,
                        [facet.value_qid for facet in facets if facet.kind is VocabularyKind.MEDIUM and facet.value_qid],
                    )
                ),
            ),
            until=time.monotonic() + self._within,
        )

    def from_registry(self, qid: str) -> BeyondView:
        """Beyond a work by its Wikidata item: the library's own work where it holds one, else what the registry says of it."""
        checked_qid(qid)
        held = self._store.circulating_ids_by_qid().get(qid, ())
        if held:
            return self.from_held(held[0])
        if self._registry is None:
            return BeyondView(state=OffersState.UNAVAILABLE, reason=NoOffers.NOT_CONFIGURED)
        registry, until = self._registry, time.monotonic() + self._within
        facts = self._facts.ask({qid: partial(self._leads_out_of, qid, registry)}, until=until)
        leads = facts.found.get(qid)
        if leads is None:
            return BeyondView(state=OffersState.UNAVAILABLE, reason=NoOffers.REGISTRY_UNAVAILABLE, complete=False)
        return self._beyond(leads, until=until)

    def _leads_out_of(self, qid: str, registry: Registry) -> _LeadsOut:
        view = self._works.known(qid)
        if view.state is RegistryWorkState.UNAVAILABLE:
            raise RegistryUnavailable(view.note)
        makers = () if view.known is None else view.known.creators
        artist_qid = makers[0].qid if makers else None
        topics = self._work_topics.get(qid)
        if topics is None:
            answer = registry.topics_of([qid], [] if artist_qid is None else [artist_qid])
            year = None if view.known is None else view.known.year
            topics = topics_of_a_work(
                answer.works.get(ItemId(qid), ()),
                answer.artists.get(artist_qid, ()) if artist_qid else (),
                made=None if year is None else (year, year),
            )
            self._work_topics.put(qid, topics)
        return _LeadsOut(
            seed=qid,
            itself=qid,
            artist_qid=artist_qid,
            topics=topics,
            title="" if view.known is None else view.known.title,
            name=None if view.known is None else work_name(view.known.title, makers[0].name if makers else None),
            wanted=_led_to(WorkForm.UNSAID if view.known is None else view.known.form),
        )

    def _beyond(self, leads: _LeadsOut, *, until: float) -> BeyondView:
        if self._registry is None:
            return BeyondView(state=OffersState.UNAVAILABLE, reason=NoOffers.NOT_CONFIGURED)
        questions: dict[_Question, Callable[[], Listed]] = {}
        if leads.artist_qid is not None:
            questions[(ReasonKind.ARTIST, leads.artist_qid)] = partial(self._by, leads.artist_qid)
        for topic in self._followed(leads):
            questions[(_REASONS[topic.kind], topic.qid)] = partial(self._in, topic)
        if not questions:
            return BeyondView(state=OffersState.UNAVAILABLE, reason=NoOffers.NOTHING_TO_GO_ON)
        answers = self._asker.ask(questions, until=until)
        if not answers.found:
            return BeyondView(state=OffersState.UNAVAILABLE, reason=NoOffers.REGISTRY_UNAVAILABLE, complete=False)
        wanted = leads.wanted
        lists = [
            # One entry for a work before the deal, so the likeliest is dealt and not whichever cast came up.
            dealt(one_of_each(answers.found[key].works, wanted=wanted), seed=leads.seed, wanted=wanted)
            for key in questions
            if key in answers.found
        ]
        works = [
            work
            for work in gathered(lists, each_artist=_EACH_ARTIST, wanted=wanted)
            if work.qid != leads.itself and (leads.name is None or work_name(work.title, work.artist) != leads.name)
        ]
        offers = Standing(self._store, self._undertakings).placed(works)
        # What was turned down stays reachable, and stands last: it fills no thin answer.
        declined = [offer for offer in offers if offer.state is OfferState.DECLINED]
        open_to = {offer.work.qid: offer for offer in offers if offer.state is not OfferState.DECLINED}
        chosen = worth_offering([offer.work for offer in open_to.values()], enough=_ENOUGH, wanted=wanted)
        ordered = [*(open_to[work.qid] for work in chosen), *declined]
        if not ordered and not (answers.complete and all(listed.whole for listed in answers.found.values())):
            # Nobody can say that it leads nowhere while something could not be asked. A list
            # that is only shorter for it is still an answer, and `complete`: what Commons
            # would not say of a picture it is not asked again for the minutes a page waits.
            return BeyondView(state=OffersState.UNAVAILABLE, reason=NoOffers.REGISTRY_UNAVAILABLE, complete=answers.complete)
        return BeyondView(state=OffersState.READY, offers=ordered[:OFFERED], complete=answers.complete)

    def _followed(self, leads: _LeadsOut) -> list[RegistryTopicRef]:
        """The topics worth following out: its movement the rarest in the library, and the two subjects that say most of it."""
        tallies = {tally.qid: tally.works for tally in self._store.topic_tallies(status=ArtworkStatus.ACCEPTED)}

        def rare(topic: RegistryTopicRef) -> int:
            return tallies.get(topic.qid, 0)

        def worth_following(kind: TopicKind) -> list[RegistryTopicRef]:
            of_kind = {topic.qid: topic for topic in leads.topics if topic.kind is kind}
            return [topic for topic in of_kind.values() if worth_saying(_REASONS[kind], topic.label, topic.qid)]

        movements = sorted(worth_following(TopicKind.MOVEMENT), key=lambda topic: (rare(topic), topic.label.casefold()))
        subjects = telling_first(worth_following(TopicKind.SUBJECT), title=leads.title, name=lambda topic: topic.label, rare=rare)
        most = _MOVEMENTS if subjects else _MOVEMENTS_OF_ONE_WITH_NO_SUBJECT
        return [*movements[:most], *subjects[:_SUBJECTS]]

    def _by(self, artist_qid: str) -> Listed:
        _, view = self._artists.works_by_qid(artist_qid)
        if view.state is RegistryState.UNAVAILABLE:
            raise RegistryUnavailable(view.note)
        return by_artist(view)

    def _in(self, topic: RegistryTopicRef) -> Listed:
        view = self._topics.works(topic.qid)
        if view.state is TopicState.UNAVAILABLE:
            raise RegistryUnavailable(view.note)
        return in_topic(view, Reason(_REASONS[topic.kind], topic.label))


def _led_to(form: WorkForm) -> WorkForm:
    """The form of work to lead to from one of this form: a wall hangs pictures, so anything but a known object leads to them."""
    return WorkForm.OBJECT if form is WorkForm.OBJECT else WorkForm.PICTURE
