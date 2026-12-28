"""Topics as a registry knows them: a period, a movement, a subject or a medium.

The registry half of a Topic page (`build-plan-topics-and-destinations.md`):
what the topic is, the works it is known for, and its artists. Each is its own
call, as the Artist page's sections are, so a slow or failed one leaves the rest
of the page standing and says which it was.

**Kept per topic for a week, across restarts** (`persistence/kept.py`), as the
Artist page's sections are: a century's works took seven to twenty-six seconds
to ask for and some periods timed out (`wikidata-findings.md` § Topics), so a
topic asked once should not be slow again after a deploy. A failure is not
kept, and neither is an item the registry does not have, so the next visit asks
again.

**Held is the library's to say, and is said fresh each time.** The registry's
answer is kept; which of its works the library holds in circulation is
read from the catalogue on every call, so a work accepted a minute ago is
marked *Held* without forgetting the topic.

**Its works are pictures first, and each once**: made to hang before made to stand
(`library/forms.py`), renown deciding within each, and one entry for a work the
registry has several items for (`library/repeats.py`). The rule is laid over the
kept answer, never kept in it. A medium's works stand as renown has them, since
they are all of the kind somebody asked for.

**The library's half asks no registry at all.** `index` and `page` read the
facet rows the topic sweep (`topic_sweep.py`) writes, so Library › Topics and a
Topic page's *In your collection* draw at once, whatever Wikidata is doing; the
registry sections are asked for separately, as the Artist page's are.
"""

import logging
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from arrt.library.forms import WorkForm, made_to_hang_first, standing
from arrt.library.registry import (
    Registry,
    RegistrySimilar,
    RegistryTopic,
    RegistryTopicWork,
    RegistryUnavailable,
    TopicKind,
)
from arrt.library.repeats import one_entry_each
from arrt.library.services.artists import REGISTRY_KEPT_FOR, WantedItems, artist_ids_by_qid
from arrt.library.services.remembered import REMEMBERED, asked_again_in, checked_qid
from arrt.persistence.catalogue import CatalogueStore, TopicTally
from arrt.persistence.kept import JsonCodec, Kept, KeptAnswers
from arrt.persistence.records import ArtworkStatus, VocabularyKind

log = logging.getLogger(__name__)

#: How many of a topic's most renowned works the page lists. The registry adds
#: pictures to a list that has few (`registry.PICTURES_WANTED`).
WORKS_SHOWN: Final[int] = 50

#: How many of its artists it lists, as *Similar artists* does.
ARTISTS_SHOWN: Final[int] = 12

#: What every topic section says when `WIKIDATA_USER_AGENT` is unset: topics
#: exist only in the registry, so without it there are none. In the household's
#: words: the setting is named on Settings › Sources and Status, the operator's
#: pages, and not here.
TOPICS_NOT_CONFIGURED_NOTE: Final[str] = "Topics come from Wikidata, which is not set up on this server."

#: What a section says when the registry was asked and could not answer.
UNAVAILABLE_NOTE: Final[str] = "Wikidata could not be asked just now. Try again later."

#: The facet kind each topic kind is recorded under. A period is an `era`, the
#: shared vocabulary's word for it; the other three are the same word.
FACET_KINDS: Final[Mapping[TopicKind, VocabularyKind]] = {
    TopicKind.PERIOD: VocabularyKind.ERA,
    TopicKind.MOVEMENT: VocabularyKind.MOVEMENT,
    TopicKind.SUBJECT: VocabularyKind.SUBJECT,
    TopicKind.MEDIUM: VocabularyKind.MEDIUM,
}

#: The order Library › Topics lists the kinds in: the owner's, period first.
INDEX_ORDER: Final[tuple[TopicKind, ...]] = (TopicKind.PERIOD, TopicKind.MOVEMENT, TopicKind.SUBJECT, TopicKind.MEDIUM)

#: Which topic kind a facet kind is, for the facets that are topics.
_TOPIC_KINDS: Final[Mapping[VocabularyKind, TopicKind]] = {facet: topic for topic, facet in FACET_KINDS.items()}


@dataclass(frozen=True, slots=True)
class OfferedTopic:
    """A topic Library › Topics offers whether or not any work is in it."""

    qid: str
    #: The name shown until Wikidata's own is asked: the item's English label.
    label: str
    kind: TopicKind


#: What Library › Topics offers before the library holds anything in it, so a
#: curator can open the 16th century without knowing to type its name.
#:
#: On the server, beside the held topics, because a topic's identity is its QID
#: and the server is what checks one and serves the index: the rule "a held
#: topic is not offered again" is then one comparison here, and the MCP tool and
#: the browser read the same list.
#:
#: Each QID checked against `Special:EntityData/<QID>.json` on 2026-10-08: its
#: English label is the one below, each century an instance of *century*
#: (Q578) with the years its name says, and each movement an instance of *art
#: movement* (Q968159) or *art style* (Q1792644), so the Topic page reads it as
#: a movement. A wrong QID here is a silently wrong page.
#:
#: The movements are a hand-kept list and lean toward whoever kept it: twelve
#: at most, by period. Deleting their lines removes them and changes nothing else.
OFFERED_TOPICS: Final[tuple[OfferedTopic, ...]] = (
    OfferedTopic("Q7049", "13th century", TopicKind.PERIOD),
    OfferedTopic("Q7034", "14th century", TopicKind.PERIOD),
    OfferedTopic("Q7018", "15th century", TopicKind.PERIOD),
    OfferedTopic("Q7017", "16th century", TopicKind.PERIOD),
    OfferedTopic("Q7016", "17th century", TopicKind.PERIOD),
    OfferedTopic("Q7015", "18th century", TopicKind.PERIOD),
    OfferedTopic("Q6955", "19th century", TopicKind.PERIOD),
    OfferedTopic("Q6927", "20th century", TopicKind.PERIOD),
    OfferedTopic("Q6939", "21st century", TopicKind.PERIOD),
    OfferedTopic("Q4692", "Renaissance", TopicKind.MOVEMENT),
    OfferedTopic("Q37853", "Baroque", TopicKind.MOVEMENT),
    OfferedTopic("Q122960", "Rococo", TopicKind.MOVEMENT),
    OfferedTopic("Q14378", "Neoclassicism", TopicKind.MOVEMENT),
    OfferedTopic("Q37068", "Romanticism", TopicKind.MOVEMENT),
    OfferedTopic("Q10857409", "realism", TopicKind.MOVEMENT),
    OfferedTopic("Q40415", "Impressionism", TopicKind.MOVEMENT),
    OfferedTopic("Q166713", "Post-impressionism", TopicKind.MOVEMENT),
    OfferedTopic("Q80113", "Expressionism", TopicKind.MOVEMENT),
    OfferedTopic("Q42934", "cubism", TopicKind.MOVEMENT),
    OfferedTopic("Q39427", "surrealism", TopicKind.MOVEMENT),
    OfferedTopic("Q177725", "abstract expressionism", TopicKind.MOVEMENT),
)


class TopicState(StrEnum):
    """Why a topic section says what it says."""

    #: The registry answered.
    KNOWN = "known"
    #: The registry was asked and has no such item.
    NOT_FOUND = "not_found"
    #: No registry is configured (`WIKIDATA_USER_AGENT` unset).
    NOT_CONFIGURED = "not_configured"
    #: The registry was asked and could not answer.
    UNAVAILABLE = "unavailable"


class WorkState(StrEnum):
    """What the library can do with one of a topic's works, as the Artist page marks it."""

    #: The library holds it in circulation.
    HELD = "held"
    #: Not held, and the registry has a free image of it.
    IMAGE_FOUND = "image_found"
    #: Not held, and the registry knows no image. Listed rather than hidden, so
    #: a curator sees what a Get cannot supply.
    NO_IMAGE = "no_image"


@dataclass(frozen=True, slots=True)
class TopicView:
    """The head of a Topic page: what the topic is, or why there is nothing to show."""

    state: TopicState
    #: A sentence for the curator when the state is not `KNOWN`.
    note: str | None = None
    known: RegistryTopic | None = None


@dataclass(frozen=True, slots=True)
class TopicWork:
    """One of a topic's works, with what the library holds of it."""

    work: RegistryTopicWork
    state: WorkState
    #: The library's works in circulation that are this one. Usually one;
    #: several when held works share a QID, which the page shows rather than hides.
    held: Sequence[str] = ()
    #: A wanted work names this item. Beside `state` rather than a fourth value
    #: of it, so a reader branching on held, image found or no image is unchanged.
    wanted: bool = False


@dataclass(frozen=True, slots=True)
class TopicWorksView:
    """*Representative works*: pictures made to hang and then the rest, the most renowned first, or why there are none."""

    state: TopicState
    note: str | None = None
    works: Sequence[TopicWork] = ()
    #: The library's artist for each listed maker it holds, by QID, so a maker
    #: links to the library's own Artist page.
    artists: Mapping[str, str] = field(default_factory=dict)
    #: False while Wikidata is still being asked who made them: the works are
    #: listed and their makers are not yet said. Every view but the last of
    #: `works_in_stages` is incomplete; a kept answer is complete at once.
    complete: bool = True


@dataclass(frozen=True, slots=True)
class TopicArtistsView:
    """*Artists*: whose works in the topic are most famous first, their own fame breaking ties, each marked if held."""

    state: TopicState
    note: str | None = None
    people: Sequence[RegistrySimilar] = ()
    #: The library's artist for each listed artist it holds, by QID.
    held: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TopicSearchView:
    """Topics a typed name finds, or why the search could not be made."""

    state: TopicState
    note: str | None = None
    topics: Sequence[RegistryTopic] = ()


@dataclass(frozen=True, slots=True)
class HeldTopic:
    """A topic the library's works are in, and how many of them."""

    qid: str
    #: The registry's name for it, as the facet rows recorded it.
    label: str
    works: int


@dataclass(frozen=True, slots=True)
class TopicGroup:
    """Every topic of one kind the library's works are in, by name."""

    kind: TopicKind
    topics: Sequence[HeldTopic] = ()
    #: `OFFERED_TOPICS` of this kind that no held work is in, in its order: a
    #: held topic is listed once, under `topics`, with its count.
    offered: Sequence[OfferedTopic] = ()


@dataclass(frozen=True, slots=True)
class TopicIndex:
    """Library › Topics: every topic the library's works are in, grouped by kind, one group per kind."""

    #: `KNOWN` with a registry configured; `NOT_CONFIGURED` without one, when the
    #: groups hold whatever an earlier configuration recorded and nothing renews it.
    state: TopicState
    note: str | None = None
    groups: Sequence[TopicGroup] = ()


@dataclass(frozen=True, slots=True)
class TopicPage:
    """The library's half of a Topic page: the topic as the facets name it, and the works in it."""

    qid: str
    state: TopicState
    note: str | None = None
    #: The name the facet rows hold, or None where no work of the library's is in it.
    label: str | None = None
    #: The kinds the library's works carry it under, in `INDEX_ORDER`. Usually
    #: one; two where, say, a movement is also what a work is said to be of.
    kinds: tuple[TopicKind, ...] = ()
    #: The library's works in circulation in it, by title.
    work_ids: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class TopicWarming:
    """What one warming pass over `OFFERED_TOPICS` did."""

    #: Topics asked about, because a kept answer was missing or a week old.
    warmed: int = 0
    #: Topics whose kept answers were both fresh, so nothing was asked.
    fresh: int = 0
    #: True when Wikidata could not be asked, so the rest of the list waits for the next pass.
    stopped: bool = False
    reason: str | None = None


class TopicService:
    """Ask the registry about a topic, and say what the library holds of it."""

    def __init__(self, store: CatalogueStore, registry: Registry | None, *, kept: KeptAnswers, wanted: WantedItems) -> None:
        self._store = store
        self._registry = registry
        self._wanted = wanted
        self._topics: Kept[str, RegistryTopic] = kept.namespace(
            "registry.topic", codec=JsonCodec(RegistryTopic), max_age=REGISTRY_KEPT_FOR, size=REMEMBERED
        )
        # Each named for the rule its answers follow: one kept under an earlier
        # rule's name is never read as this one's, and is thrown away when it ages out.
        self._works: Kept[str, tuple[RegistryTopicWork, ...]] = kept.namespace(
            "registry.topic_works.looked_into",
            codec=JsonCodec(tuple[RegistryTopicWork, ...]),
            max_age=REGISTRY_KEPT_FOR,
            size=REMEMBERED,
            sooner=asked_again_in,
        )
        self._named: Kept[str, tuple[RegistryTopic, ...]] = kept.namespace(
            "registry.topics_named",
            codec=JsonCodec(tuple[RegistryTopic, ...]),
            max_age=REGISTRY_KEPT_FOR,
            size=REMEMBERED,
        )
        self._artists: Kept[str, tuple[RegistrySimilar, ...]] = kept.namespace(
            "registry.topic_artists.by_fame",
            codec=JsonCodec(tuple[RegistrySimilar, ...]),
            max_age=REGISTRY_KEPT_FOR,
            size=REMEMBERED,
        )

    def index(self) -> TopicIndex:
        """Every topic the library's works in circulation are in, by kind, each with how many. No network."""
        state, note = self._configured()
        tallies = self._store.topic_tallies(status=ArtworkStatus.ACCEPTED)
        held: dict[TopicKind, list[HeldTopic]] = {kind: [] for kind in INDEX_ORDER}
        for tally in tallies:
            kind = _TOPIC_KINDS.get(tally.kind)
            if kind is not None:
                held[kind].append(HeldTopic(qid=tally.qid, label=tally.label, works=tally.works))
        # By QID across every kind: a movement a work is said to depict is still
        # the movement, and is not offered beside itself. Nothing is offered
        # without a registry, since every page it opened would say only that.
        holding = {topic.qid for topics in held.values() for topic in topics}
        offers = OFFERED_TOPICS if self._registry is not None else ()
        return TopicIndex(
            state=state,
            note=note,
            groups=tuple(
                TopicGroup(
                    kind=kind,
                    topics=tuple(held[kind]),
                    offered=tuple(offer for offer in offers if offer.kind is kind and offer.qid not in holding),
                )
                for kind in INDEX_ORDER
            ),
        )

    def page(self, qid: str) -> TopicPage:
        """The topic as the library's facets name it, and its works in circulation. No network.

        A topic no held work is in answers with no label and no works, rather
        than refusing: a Topic page reached by search is ordinary, and its
        registry sections still have something to say.
        """
        qid = checked_qid(qid)
        state, note = self._configured()
        tallies = [
            tally for tally in self._store.topic_tallies(status=ArtworkStatus.ACCEPTED, qid=qid) if tally.kind in _TOPIC_KINDS
        ]
        kinds = {_TOPIC_KINDS[tally.kind] for tally in tallies}
        return TopicPage(
            qid=qid,
            state=state,
            note=note,
            label=_label(tallies),
            kinds=tuple(kind for kind in INDEX_ORDER if kind in kinds),
            work_ids=tuple(self._store.works_with_topic(qid, status=ArtworkStatus.ACCEPTED, kinds=tuple(FACET_KINDS.values()))),
        )

    def _configured(self) -> tuple[TopicState, str | None]:
        if self._registry is None:
            return TopicState.NOT_CONFIGURED, TOPICS_NOT_CONFIGURED_NOTE
        return TopicState.KNOWN, None

    def topic(self, qid: str) -> TopicView:
        """What this item is as a topic: its name, description, kinds and, for a period, its years."""
        qid = checked_qid(qid)
        if self._registry is None:
            return TopicView(state=TopicState.NOT_CONFIGURED, note=TOPICS_NOT_CONFIGURED_NOTE)
        try:
            known = self._known(qid, self._registry)
        except RegistryUnavailable as exc:
            log.warning("Could not ask Wikidata about topic %s: %s", qid, exc)
            return TopicView(state=TopicState.UNAVAILABLE, note=UNAVAILABLE_NOTE)
        if known is None:
            return TopicView(state=TopicState.NOT_FOUND, note=_not_found(qid))
        return TopicView(state=TopicState.KNOWN, known=known)

    def works(self, qid: str) -> TopicWorksView:
        """The topic's works of visual art, pictures first and by renown, each with what marks it: held, wanted, its image."""
        stages = self.works_in_stages(qid)
        last = next(stages)
        for view in stages:
            last = view
        return last

    def works_in_stages(self, qid: str) -> Iterator[TopicWorksView]:
        """`works`, yielded as each of Wikidata's answers lands; the last view yielded is the answer, and complete.

        The kept answer is read first, so a topic asked before (or warmed by
        `warm_offered`) is one complete view at once. Otherwise the works are
        yielded when their ranking lands, without makers, and again when the
        makers do. Only the complete answer is kept. The QID is checked here,
        before anything is yielded, so a malformed one raises at the call.
        """
        return self._works_in_stages(checked_qid(qid))

    def _works_in_stages(self, qid: str) -> Iterator[TopicWorksView]:
        if self._registry is None:
            yield TopicWorksView(state=TopicState.NOT_CONFIGURED, note=TOPICS_NOT_CONFIGURED_NOTE)
            return
        registry = self._registry
        try:
            known = self._known(qid, registry)
            if known is None:
                yield TopicWorksView(state=TopicState.NOT_FOUND, note=_not_found(qid))
                return
            listed = self._works.get(qid)
            if listed is not None:
                yield self._works_view(listed, known.kind, complete=True)
                return
            # Asked outside the memory's lock, as the Artist page's half is:
            # another page must not wait on this one's query.
            try:
                for stage in registry.topic_works_in_stages(known, limit=WORKS_SHOWN):
                    if stage.complete:
                        self._works.put(qid, stage.works)
                    yield self._works_view(stage.works, known.kind, complete=stage.complete)
            except RegistryUnavailable as exc:
                last = self._works.last(qid)
                if last is None:
                    raise
                log.warning(
                    "Wikidata could not be asked again; its last answer stands: %s",
                    exc,
                    extra={"event": "registry.last_answer"},
                )
                yield self._works_view(last, known.kind, complete=True)
        except RegistryUnavailable as exc:
            log.warning("Could not ask Wikidata for the works of topic %s: %s", qid, exc)
            yield TopicWorksView(state=TopicState.UNAVAILABLE, note=UNAVAILABLE_NOTE)

    def _works_view(self, ranked: Sequence[RegistryTopicWork], kind: TopicKind, *, complete: bool) -> TopicWorksView:
        # "Held" means in circulation, as on the Artist page, so an archived
        # work is not marked.
        holdings = self._store.circulating_ids_by_qid()
        listed = _once_each(ranked if kind is TopicKind.MEDIUM else made_to_hang_first(ranked), held=holdings)
        wanted = self._wanted.wanted_qids()
        ours = artist_ids_by_qid(self._store)
        makers = {creator.qid for work in listed for creator in work.creators}
        return TopicWorksView(
            state=TopicState.KNOWN,
            works=tuple(_marked(work, holdings.get(work.qid, ()), wanted=work.qid in wanted) for work in listed),
            artists={qid: ours[qid] for qid in sorted(makers) if qid in ours},
            complete=complete,
        )

    def warm_offered(self) -> TopicWarming:
        """Ask for each offered topic's kept answers (the topic and its works) that are missing or a week old.

        One topic at a time, never in parallel, and the pass stops at the first
        answer saying Wikidata cannot be asked (an outage and a refusal for too
        many questions both arrive as `RegistryUnavailable`): the next question
        of a refused run is the one that gets refused.

        **What it costs Wikidata.** Each answer is kept for `REGISTRY_KEPT_FOR`
        (a week) and a fresh one is skipped without a question, so a topic costs
        at most three queries a week: its item, its ranked works and their
        makers. The 21 offered topics are at most 63 a week, about nine a day,
        and a topic a curator opened in the meantime is already fresh. One whose
        pictures Commons would not say anything of (`remembered.asked_again_in`) is asked
        for again at the next pass.
        """
        if self._registry is None:
            return TopicWarming()
        registry = self._registry
        warmed = fresh = 0
        for offer in OFFERED_TOPICS:
            known = self._topics.get(offer.qid)
            if known is not None and self._works.get(offer.qid) is not None:
                fresh += 1
                continue
            try:
                if known is None:
                    known = self._known(offer.qid, registry)
                if known is not None:
                    works = tuple(registry.topic_works(known, limit=WORKS_SHOWN))
                    self._works.put(offer.qid, works)
            except RegistryUnavailable as exc:
                return TopicWarming(warmed=warmed, fresh=fresh, stopped=True, reason=str(exc))
            warmed += 1
        return TopicWarming(warmed=warmed, fresh=fresh)

    def artists(self, qid: str) -> TopicArtistsView:
        """The topic's artists, the fame of their works in it first, their own breaking ties, each marked if held."""
        qid = checked_qid(qid)
        if self._registry is None:
            return TopicArtistsView(state=TopicState.NOT_CONFIGURED, note=TOPICS_NOT_CONFIGURED_NOTE)
        registry = self._registry
        try:
            known = self._known(qid, registry)
            if known is None:
                return TopicArtistsView(state=TopicState.NOT_FOUND, note=_not_found(qid))
            people = self._artists.get(qid)
            if people is None:
                people = tuple(registry.topic_artists(known, limit=ARTISTS_SHOWN))
                self._artists.put(qid, people)
        except RegistryUnavailable as exc:
            log.warning("Could not ask Wikidata for the artists of topic %s: %s", qid, exc)
            return TopicArtistsView(state=TopicState.UNAVAILABLE, note=UNAVAILABLE_NOTE)
        ours = artist_ids_by_qid(self._store)
        return TopicArtistsView(
            state=TopicState.KNOWN,
            people=people,
            held={person.qid: ours[person.qid] for person in people if person.qid in ours},
        )

    def named(self, text: str) -> TopicSearchView:
        """Topics the registry finds for a typed name: periods, movements, media, and subjects something depicts.

        Kept for a week by what was typed, ignoring case, as the registry's own
        search is: the masthead asks this beside that search on every word, and
        Wikidata has refused a run of questions before (`wikidata-findings.md`).
        """
        wanted = text.strip()
        if self._registry is None:
            return TopicSearchView(state=TopicState.NOT_CONFIGURED, note=TOPICS_NOT_CONFIGURED_NOTE)
        if not wanted:
            return TopicSearchView(state=TopicState.KNOWN)
        key = wanted.casefold()
        found = self._named.get(key)
        if found is None:
            try:
                found = tuple(self._registry.topics_named(wanted))
            except RegistryUnavailable as exc:
                log.warning("Could not search Wikidata for topics named %r: %s", wanted, exc)
                return TopicSearchView(state=TopicState.UNAVAILABLE, note=UNAVAILABLE_NOTE)
            self._named.put(key, found)
        return TopicSearchView(state=TopicState.KNOWN, topics=found)

    def _known(self, qid: str, registry: Registry) -> RegistryTopic | None:
        kept = self._topics.get(qid)
        if kept is not None:
            return kept
        known = registry.topic(qid)
        if known is not None:
            # A missing item is not kept: it can be created, and a curator
            # who mistyped will try again with the right one.
            self._topics.put(qid, known)
        return known


def _once_each(works: Sequence[RegistryTopicWork], *, held: Mapping[str, Sequence[str]]) -> list[RegistryTopicWork]:
    """One entry for each work: the one the library holds, else one with a picture to show, else the best known."""

    def worse(work: RegistryTopicWork) -> tuple[bool, bool, int]:
        return work.qid not in held, work.image is None, standing(work.form, WorkForm.PICTURE)

    entries = one_entry_each(
        works,
        title=lambda work: work.title,
        maker=lambda work: work.creators[0].name if work.creators else None,
        image=lambda work: work.image,
    )
    return [min(entry, key=worse) for entry in entries]


def _marked(work: RegistryTopicWork, held: Sequence[str], *, wanted: bool) -> TopicWork:
    if held:
        return TopicWork(work=work, state=WorkState.HELD, held=tuple(held), wanted=wanted)
    return TopicWork(work=work, state=WorkState.IMAGE_FOUND if work.image is not None else WorkState.NO_IMAGE, wanted=wanted)


def _label(tallies: Sequence[TopicTally]) -> str | None:
    """One name for the topic where its rows hold more than one: the one most works carry, then the first by name."""
    if not tallies:
        return None
    return min(tallies, key=lambda tally: (-tally.works, tally.label.casefold(), tally.label)).label


def _not_found(qid: str) -> str:
    return f"Wikidata has no item {qid}. It may have been merged into another, or the address is mistyped."
