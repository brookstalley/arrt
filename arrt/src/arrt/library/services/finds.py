"""Works not held that today offers, chosen from what the household holds and what it says it loves.

**A daily job asks and the page reads.** Each day has an edition of its own,
gathered before the day begins and kept on disk (`persistence/kept.py`), so
opening the page never asks the registry and never waits. A pass gathers today's
if it is missing, and tomorrow's: the date turns over at the household's
midnight, whenever the server was started.

**Another eight tomorrow.** An edition takes first what no recent one showed, so
the same eight come up two days running only when there are no others.

**Where the finds come from.** A few of the artists held, of the movements and
subjects held works are in, and of what the household said it loves, dealt anew
each day: their works as the registry lists them, the ones with a picture. What
it said it wants no more of is not asked about. A work the library holds,
has waiting, wants or was refused is left out, both when an edition is gathered
and each time it is read, so a work accepted at noon is not still offered at one.

**Pictures made to hang**, and no work twice (`offers.py` § the module). A sculpture
is among them where the household has or loves its artist, and otherwise only on a
day that would show fewer than `SHOWN`.

**A library with nothing in it is offered somewhere to begin.** The first three days
are pictures this server carries the names of (`first_edition.py`), so the first
page a person opens has art on it, before a pass has run and with Wikidata silent.
After them come well known pictures of a few movements, others each day
(`_BEGINNINGS`), and the carried ones again whenever a day has nothing else. They
were chosen by the date and by nothing the household did, and that is the reason
each gives.

**Keeping the first picture takes none of the others away.** One work leads to two
by its painter, or to nothing until it is matched, and a day of two where there were
eight is a poor answer to somebody's first act. So until what is held and loved fills
a day by itself (`SHOWN`), the date goes on choosing eight, and up to four that follow
from what is there stand first beside them. A day that began so ends so: what it was
showing stays on it, less what the household took, and the day after may be all their
own. An outage changes neither.

**What it costs the registry.** At most a dozen artists and topics a day, one at
a time, and one asked about within the week answers from what was kept.
"""

import logging
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import partial
from typing import Final

from arrt import periodic
from arrt.counting import counted
from arrt.library.reasons import Reason, ReasonKind, shuffled, worth_saying
from arrt.library.registry import Registry, RegistryUnavailable, TopicKind
from arrt.library.services.artists import ArtistService, RegistryState
from arrt.library.services.first_edition import dealt_on, pixels_of
from arrt.library.services.offers import (
    Listed,
    NoOffers,
    Offer,
    OfferedWork,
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
from arrt.library.services.taste import TasteService
from arrt.library.services.topics import FACET_KINDS, TopicService, TopicState
from arrt.persistence.catalogue import CatalogueStore
from arrt.persistence.discovery_records import Affinity, AffinitySentiment
from arrt.persistence.folding import search_fold
from arrt.persistence.kept import JsonCodec, Kept, KeptAnswers
from arrt.persistence.records import ArtworkStatus, VocabularyKind

log = logging.getLogger(__name__)

#: How many finds a day shows, and how many more its edition keeps to stand in
#: for those accepted or turned down during it.
SHOWN: Final[int] = 8
_SPARE: Final[int] = 12

#: How many that follow from what is held stand beside the date's own `SHOWN`, on a
#: day the library cannot fill by itself, and how many its edition keeps.
_BESIDE: Final[int] = 4
_BESIDE_KEPT: Final[int] = 2 * _BESIDE

#: The most finds by one artist.
_EACH_ARTIST: Final[int] = 2

#: How many of each are asked about in a day: enough for eight finds of several kinds.
_LOVED_A_DAY: Final[int] = 4
_ARTISTS_A_DAY: Final[int] = 5
_TOPICS_A_DAY: Final[int] = 3

#: Where a library with nothing in it might begin: movements whose best known works
#: are mostly pictures made to hang, by many hands and from several countries, by
#: their Wikidata items. The works are whatever the registry lists in them. Measured
#: 2026-12-24: 42 to 50 pictures that can be seen in each (`wikidata-findings.md`).
_BEGINNINGS: Final[tuple[str, ...]] = (
    "Q40415",  # Impressionism
    "Q166713",  # Post-Impressionism
    "Q185905",  # ukiyo-e
    "Q1474884",  # High Renaissance
    "Q2352880",  # Dutch Golden Age painting
    "Q37068",  # Romanticism
    "Q164800",  # Symbolism
    "Q80113",  # Expressionism
    "Q37853",  # Baroque
    "Q184814",  # the Pre-Raphaelites
    "Q122960",  # Rococo
    "Q610877",  # Northern Renaissance
    "Q943853",  # Hudson River School
    "Q10857409",  # realism
    "Q3179819",  # Rinpa
    "Q678664",  # Persian miniature
)
_BEGINNINGS_A_DAY: Final[int] = 4

#: How far back an edition looks for what was shown, and how long one is kept.
_LOOKED_BACK: Final[int] = 21
_EDITIONS_KEPT_FOR: Final[timedelta] = timedelta(days=_LOOKED_BACK + 2)

#: The task board's key for the job, and its thread's name.
FINDS_TASK: Final[str] = "todays_finds"
FINDS_THREAD_NAME: Final[str] = "todays-finds"

INTERVAL_SECONDS: Final[float] = 86_400.0
#: The wait after a pass Wikidata did not answer the whole of: an outage passes.
_RETRY_SECONDS: Final[float] = 3_600.0
_SHUTDOWN_JOIN_SECONDS: Final[float] = 5.0


@dataclass(frozen=True, slots=True)
class Edition:
    """One day's finds: those the day shows (`_the_days`), and then those that stand in."""

    works: tuple[OfferedWork, ...]
    #: False when there were too few because the registry could not answer for
    #: some of them: shown while it is all there is, and gathered again.
    whole: bool = True
    #: True where the date chose any of them, there being too little to go on.
    beginning: bool = False


@dataclass(frozen=True, slots=True)
class FindsView:
    """Today's finds, or why there are none."""

    state: OffersState
    reason: NoOffers | None = None
    offers: Sequence[Offer] = ()


@dataclass(frozen=True, slots=True)
class Gathering:
    """What one pass did."""

    #: The days an edition was gathered for, with how many works each holds.
    gathered: Sequence[tuple[date, int]] = ()
    #: Why there was nothing to gather, when there was not.
    reason: NoOffers | None = None


#: A question whose answer is works to offer.
type _Question = Callable[[], Listed]


class FindsService:
    """Gather each day's finds, and read today's."""

    def __init__(
        self,
        store: CatalogueStore,
        registry: Registry | None,
        *,
        artists: ArtistService,
        topics: TopicService,
        taste: TasteService,
        undertakings: Undertakings,
        kept: KeptAnswers,
        day: Callable[[], date],
        interval_seconds: float = INTERVAL_SECONDS,
    ) -> None:
        self._store = store
        self._registry = registry
        self._artists = artists
        self._topics = topics
        self._taste = taste
        self._undertakings = undertakings
        self._day = day
        self._interval = interval_seconds
        self._editions: Kept[str, Edition] = kept.namespace(
            "today.finds", codec=JsonCodec(Edition), max_age=_EDITIONS_KEPT_FOR, size=2 * _LOOKED_BACK
        )
        #: Why the last pass left a day with nothing. In memory: a new process passes at once.
        self._why: NoOffers | None = None
        #: Whether the last pass left a day with only somewhere to begin.
        self._beginning = False
        self._wake = threading.Event()
        self._stopping = threading.Event()

    @property
    def configured(self) -> bool:
        """Whether there is a registry to find works in."""
        return self._registry is not None

    @property
    def interval_seconds(self) -> float:
        return self._interval

    # -- what the page reads ---------------------------------------------------

    def today(self) -> FindsView:
        """Today's finds as they stand now. The catalogue and the kept edition alone: the registry is never asked."""
        if self._registry is None:
            return FindsView(state=OffersState.UNAVAILABLE, reason=NoOffers.NOT_CONFIGURED)
        today = self._day()
        edition = self._editions.get(today.isoformat())
        if edition is None and not self._store.accepted_artwork_ids():
            # Nothing gathered, or nothing to be had: an empty library's page is never bare.
            edition = _first_edition(today)
        if edition is None:
            state = OffersState.GATHERING if self._why is None else OffersState.UNAVAILABLE
            return FindsView(state=state, reason=self._why)
        standing = Standing(self._store, self._undertakings)
        offers = [
            Offer(work=work, state=OfferState.IMAGE_FOUND, pixels=pixels_of(work))
            for work in _the_days(_untouched(standing, edition.works))
        ]
        return FindsView(state=OffersState.READY, offers=offers)

    # -- the job ---------------------------------------------------------------

    def gather(self) -> Gathering:
        """Today's edition if it is missing, and tomorrow's. Safe to call at any time; one that is whole is left alone."""
        if self._registry is None:
            return Gathering(reason=NoOffers.NOT_CONFIGURED)
        today = self._day()
        done: list[tuple[date, int]] = []
        why: NoOffers | None = None
        beginning = False
        for day in (today, today + timedelta(days=1)):
            edition = self._editions.get(day.isoformat())
            if self._stopping.is_set():
                continue
            if edition is not None and edition.whole and not (edition.beginning and self._questions(day)):
                beginning = beginning or edition.beginning
                continue
            found = self._gather_for(day, begun=edition if day == today and edition is not None and edition.beginning else None)
            if isinstance(found, NoOffers):
                why = why or found
            elif not self._stopping.is_set():
                self._editions.put(day.isoformat(), found)
                done.append((day, len(found.works)))
                beginning = beginning or found.beginning
                if not found.whole:
                    why = why or NoOffers.REGISTRY_UNAVAILABLE
        self._why, self._beginning = why, beginning
        # At INFO on every pass, including one that found both days gathered: a
        # periodic job that logs only when it acts cannot be told from one that died.
        log.info(
            "gathered works to offer",
            extra={
                "event": "finds.gathered",
                "editions": {day.isoformat(): works for day, works in done},
                "reason": None if why is None else str(why),
            },
        )
        return Gathering(gathered=tuple(done), reason=why)

    def _gather_for(self, day: date, *, begun: Edition | None) -> Edition | NoOffers:
        """The finds that follow from what is there, with the date's own while those are not a day.

        `begun` is what the day has been showing, where the date chose any of it: that stays.
        """
        found = self._edition(self._questions(day), day)
        follow, heard = ((), found is NoOffers.NOTHING_TO_GO_ON) if isinstance(found, NoOffers) else (found.works, found.whole)
        if begun is not None:
            by_date = begun
            # What followed this morning is there at supper, before what follows from the afternoon.
            follow = (*(work for work in begun.works if not _by_the_date(work)), *follow)
        elif len(follow) >= SHOWN or not (heard or self._began_lately(day)):
            # A day of its own; or, from a library that has had them, what an outage left of one.
            return found
        else:
            by_date = self._chosen(day)
            heard = heard and by_date.whole
        standing = Standing(self._store, self._undertakings)
        chosen = [work for work in _untouched(standing, by_date.works) if _by_the_date(work)]
        # The date's own first, so that a work which is both keeps its place, and one
        # that stands in never holds a place of its painter's from one that follows.
        works = _varied([*chosen[:SHOWN], *_untouched(standing, follow)[:_BESIDE_KEPT], *chosen[SHOWN:]])
        return Edition(works=tuple(works[: SHOWN + _SPARE]), whole=heard, beginning=True)

    def _chosen(self, day: date) -> Edition:
        """The date's own: the carried works while they are new here, and then the registry's, with the carried behind."""
        carried = _first_edition(day)
        if not self._shown_before(day).keys() & {work.qid for work in carried.works[:SHOWN]}:
            return carried
        begun = self._edition(self._beginnings(day), day)
        if isinstance(begun, NoOffers):
            return replace(carried, whole=begun is not NoOffers.REGISTRY_UNAVAILABLE)
        return replace(begun, works=(*begun.works, *carried.works), beginning=True)

    def _began_lately(self, day: date) -> bool:
        """Whether the date was still choosing, on `day` as it was last gathered or the day before."""
        lately = (self._editions.get(each.isoformat()) for each in (day, day - timedelta(days=1)))
        return any(edition is not None and edition.beginning for edition in lately)

    def _edition(self, questions: Sequence[_Question], day: date) -> Edition | NoOffers:
        if not questions:
            return NoOffers.NOTHING_TO_GO_ON
        standing, shown = Standing(self._store, self._undertakings), self._shown_before(day)

        def last_shown(work: OfferedWork) -> date:
            return shown.get(work.qid, date.min)

        lists: list[Sequence[OfferedWork]] = []
        failed: RegistryUnavailable | None = None
        whole = True
        for question in questions:
            if self._stopping.is_set():
                break
            try:
                # The untouched ones, those never shown first, before `gathered` takes
                # so many of each artist: else two shown yesterday would hold the
                # places of the forty that never were.
                listed = question()
                whole = whole and listed.whole
                offered = dealt(one_of_each(listed.works), seed=f"finds {day}")
                lists.append(sorted(_untouched(standing, offered), key=last_shown))
            except RegistryUnavailable as exc:
                # The rest are still asked: most answer from what is kept.
                failed, whole = exc, False
        if failed is not None:
            log.warning("Wikidata could not be asked for some of the finds: %s", failed, extra={"event": "finds.unavailable"})
        # A list with works left out because Commons did not answer is no more all there is
        # than one that did not come: the next pass asks for both again.
        if not whole and not any(lists):
            return NoOffers.REGISTRY_UNAVAILABLE
        # Never shown first, then the longest ago; a stable sort keeps the turns `gathered` took.
        fresh = worth_offering(sorted(gathered(lists, each_artist=_EACH_ARTIST), key=last_shown), enough=SHOWN)
        if not fresh:
            return NoOffers.NOTHING_TO_GO_ON
        return Edition(works=tuple(fresh[: SHOWN + _SPARE]), whole=whole or len(fresh) >= SHOWN)

    def _shown_before(self, day: date) -> dict[str, date]:
        """The last day each recent find was shown before `day`."""
        shown: dict[str, date] = {}
        for back in range(_LOOKED_BACK, 0, -1):
            earlier = day - timedelta(days=back)
            edition = self._editions.get(earlier.isoformat())
            if edition is not None:
                shown.update((work.qid, earlier) for work in _the_days(edition.works))
        return shown

    def _questions(self, day: date) -> list[_Question]:
        """What to look for works by on `day`: some of what is loved, of the artists held, and of the topics held."""
        judged = [each for each in self._taste.list_affinities() if each.kind in (VocabularyKind.ARTIST, *_FOLLOWED)]
        warm = (AffinitySentiment.LOVES, AffinitySentiment.LIKES)
        loved = {f"{each.kind} {each.value}": each for each in judged if each.sentiment in warm and each.open_to_more}
        # Warmth and wanting more are two facts: someone lukewarm on Magritte may
        # still be open to him, and someone who loves Monet may have enough.
        closed = {(each.kind, search_fold(each.value)) for each in judged if not each.open_to_more}
        with self._store.reading():
            artists = [
                artist.wikidata_qid
                for artist, _, _ in self._store.held_artists()
                if artist.wikidata_qid and (VocabularyKind.ARTIST, search_fold(artist.name)) not in closed
            ]
            topics = {
                tally.qid: tally
                for tally in self._store.topic_tallies(status=ArtworkStatus.ACCEPTED)
                if tally.kind in _FOLLOWED
                and worth_saying(_FOLLOWED[tally.kind], tally.label, tally.qid)
                and (tally.kind, search_fold(tally.label)) not in closed
            }
        return [
            *(partial(self._loved, loved[key]) for key in shuffled(loved, seed=f"{day} loved")[:_LOVED_A_DAY]),
            *(partial(self._by, qid) for qid in shuffled(artists, seed=f"{day} artists")[:_ARTISTS_A_DAY]),
            *(
                partial(self._in, qid, Reason(_FOLLOWED[topics[qid].kind], topics[qid].label))
                for qid in shuffled(topics, seed=f"{day} topics")[:_TOPICS_A_DAY]
            ),
        ]

    def _beginnings(self, day: date) -> list[_Question]:
        """A few of the movements a library might begin with, chosen by the day, which is all the reason there is."""
        return [
            partial(self._in, qid, Reason(ReasonKind.CHOSEN))
            for qid in shuffled(_BEGINNINGS, seed=f"{day} beginnings")[:_BEGINNINGS_A_DAY]
        ]

    def _loved(self, affinity: Affinity) -> Listed:
        """Works by, or in, something the household said it loves; none where its word names nothing certain."""
        reason = Reason(ReasonKind.TASTE, affinity.value)
        if affinity.kind is VocabularyKind.ARTIST:
            held = next(
                (artist.wikidata_qid for artist in self._store.list_artists() if _same(artist.name, affinity.value)), None
            )
            qid = held or self._artists.qid_of(affinity.value)
            return Listed() if qid is None else self._by(qid, reason)
        found = self._topics.named(affinity.value)
        if found.state is TopicState.UNAVAILABLE:
            raise RegistryUnavailable(found.note)
        kinds = {kind for kind, facet in FACET_KINDS.items() if facet is affinity.kind}
        topic = next(
            (topic for topic in found.topics if _same(topic.label, affinity.value) and kinds.intersection(topic.kinds)), None
        )
        return Listed() if topic is None else self._in(topic.qid, reason)

    def _by(self, artist_qid: str, reason: Reason | None = None) -> Listed:
        _, view = self._artists.works_by_qid(artist_qid)
        if view.state is RegistryState.UNAVAILABLE:
            raise RegistryUnavailable(view.note)
        return by_artist(view, reason=reason)

    def _in(self, topic_qid: str, reason: Reason) -> Listed:
        view = self._topics.works(topic_qid)
        if view.state is TopicState.UNAVAILABLE:
            raise RegistryUnavailable(view.note)
        return in_topic(view, reason)

    # -- the loop's side -------------------------------------------------------

    def topics_swept(self) -> None:
        """Hear that the library's works were matched and given topics: a day with nothing may have something to go on now."""
        if self._why is not None or self._beginning:
            self._wake.set()

    def stop(self) -> None:
        """Ask a pass in flight to stop before its next question, and a waiting loop to wake."""
        self._stopping.set()
        self._wake.set()

    def wait_for_work(self) -> None:
        """Wait a day, or an hour where today has nothing, or until told the library's topics changed."""
        self._wake.wait(self._interval if self._why is None else min(self._interval, _RETRY_SECONDS))
        self._wake.clear()


#: The kinds of topic followed to works not held, and the reason each gives. A
#: medium and a century are left out: "oil painting" and "the 19th century" are
#: true of half of everything.
_FOLLOWED: Final[dict[VocabularyKind, ReasonKind]] = {
    FACET_KINDS[TopicKind.MOVEMENT]: ReasonKind.MOVEMENT,
    FACET_KINDS[TopicKind.SUBJECT]: ReasonKind.SUBJECT,
}


def _first_edition(day: date) -> Edition:
    """The day's share of the works this server carries the names of, the same whenever it is asked for."""
    return Edition(works=dealt_on(day, SHOWN)[: SHOWN + _SPARE], beginning=True)


def _by_the_date(work: OfferedWork) -> bool:
    return any(reason.kind is ReasonKind.CHOSEN for reason in work.reasons)


def _the_days(works: Sequence[OfferedWork]) -> list[OfferedWork]:
    """The ones a day shows: `SHOWN`, or that many of the date's own with a few that follow before them."""
    chosen = [work for work in works if _by_the_date(work)]
    follow = [work for work in works if not _by_the_date(work)]
    return [*follow[:_BESIDE], *chosen[:SHOWN]] if chosen else follow[:SHOWN]


def _varied(works: Sequence[OfferedWork]) -> list[OfferedWork]:
    """These in their order, each once, no artist more than `_EACH_ARTIST` times, and the date the last reason any gives."""
    by_maker: Counter[str] = Counter()
    varied: list[OfferedWork] = []
    for work in one_of_each(works):
        maker = work.artist_qid or work.artist or work.qid
        by_maker[maker] += 1
        if by_maker[maker] <= _EACH_ARTIST:
            varied.append(replace(work, reasons=tuple(sorted(work.reasons, key=lambda each: each.kind is ReasonKind.CHOSEN))))
    return varied


def _untouched(standing: Standing, works: Sequence[OfferedWork]) -> list[OfferedWork]:
    """The works neither held nor waiting, wanted, being got or turned down."""
    return [offer.work for offer in standing.placed(works) if offer.state is OfferState.IMAGE_FOUND]


def _same(name: str, other: str) -> bool:
    return search_fold(name) == search_fold(other)


def start_finds(finds: FindsService, *, board: periodic.Board | None = None) -> Callable[[], None]:
    """Run the job on a daemon thread, returning the call that stops it; or say once that finds are off."""
    if not finds.configured:
        log.info(
            "finds are off: WIKIDATA_USER_AGENT is unset, so Today offers no works the library does not hold",
            extra={"event": "finds.off"},
        )
        return lambda: None
    return periodic.start(finds_job(finds), board=board)


def finds_job(finds: FindsService) -> periodic.Job:
    return periodic.Job(
        task=FINDS_TASK,
        title="Today's finds",
        schedule=f"{periodic.every(finds.interval_seconds)}, and every hour while today has none",
        thread_name=FINDS_THREAD_NAME,
        run_pass=lambda _stop: _said(finds.gather()),
        interval_seconds=finds.interval_seconds,
        wait=finds.wait_for_work,
        wake=finds.stop,
        failed_event="finds.error",
        failed_message="gathering works to offer failed; the next pass will try again",
        wedged_event="finds.wedged",
        wedged_message="gathering works to offer did not stop when asked and is still running",
        join_seconds=_SHUTDOWN_JOIN_SECONDS,
    )


#: What a pass that found nothing says on System › Tasks.
_NOTHING: Final[dict[NoOffers, str]] = {
    NoOffers.NOT_CONFIGURED: "Wikidata is not configured",
    NoOffers.REGISTRY_UNAVAILABLE: "Wikidata or Wikimedia Commons could not be asked",
}


def _said(done: Gathering) -> str:
    said = [f"{counted(works, 'work')} for {day.isoformat()}" for day, works in done.gathered]
    if done.reason is not None:
        said.append(_NOTHING[done.reason])
    return "; ".join(said) or "today's and tomorrow's were gathered already"
