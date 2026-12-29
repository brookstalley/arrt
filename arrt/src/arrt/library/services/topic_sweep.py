"""Keeping the library's works' topics as facets, from what Wikidata says of them.

A work's topics come from the registry only (`build-plan-topics-and-destinations.md`
§ Requirements Confidence): its own QID gives its century, what it depicts or its
genre, the kind of work it is and any movement said of it; its artist's QID gives
the artist's movements, of which the work carries the ones that may be said of it
(`library/movements.py`). They are written as `work_facets` rows,
`sourced`, with `source_note` "Wikidata" and the topic's QID beside the label, so
the Artworks rail and Library › Topics read them without asking anything.

**What a pass asks about is decided from memory of this process's own passes.**
A work is asked about when this process has not yet asked, when its QID or its
artist's has changed since it last did, or when its answer is older than the
interval. So a start asks about every work once (one query per 200 QIDs:
`topics_of` over the owner's catalogue copy took about a second,
`wikidata-findings.md` § Topics), and an acceptance or a corrected QID costs a
question about that work alone. Nothing persists the memory: a sweep that
crashed costs one more question at the next start, and the facet rows are the
only state anyone reads.

**Each pass first matches the library to Wikidata** (`IdentityService.match`,
ruling 7's rules unchanged), so an artist an acceptance minted is linked without
anyone running a command, and a QID matched there is a changed QID to the topic
pass that follows: the same pass gives the work its artist's movements. Matching
has its own memory of what it asked (`MatchMemory`, over this sweep's clock and
interval), so an artist left ambiguous costs a name search once a day, or when
their name, years or works' QIDs change, not on every acceptance. A match calls
the identity service's `on_changed`, as a QID set by hand does, which wakes the
sweep once more: that pass finds nothing due and asks nothing. Matching that
fails, Wikidata unreachable included, is logged and the topic pass runs anyway.
`python -m arrt.identify`, run with the server stopped, writes the same file;
its QIDs reach the next start as changed QIDs.

**A pass replaces; it never adds.** A work's Wikidata rows are withdrawn and the
new answer written in one transaction (`CatalogueService.replace_sourced_facets`),
so a topic the registry no longer gives leaves the rail, and an `inferred` row is
never touched. A work whose QIDs were cleared loses its Wikidata rows without a
question being asked. A registry that cannot be asked replaces nothing and is
asked again in minutes, then less and less often (`periodic.asked_again_in`).

**The same thread warms what Library › Topics offers.** After each pass,
`warm` asks for the kept answers of `OFFERED_TOPICS` that are missing or a week
old, one topic at a time, so the first curator to open the 16th century does
not wait the twenty seconds its works take to ask for. What that costs Wikidata
is counted on `TopicService.warm_offered`; it stops at the first refusal.

**Off, and saying so once, without `WIKIDATA_USER_AGENT`.** No thread is started,
and the one line says why Library › Topics will stay as it is.
"""

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Final

from arrt import periodic
from arrt.counting import counted
from arrt.library.dates import stated_date
from arrt.library.movements import topics_of_a_work
from arrt.library.registry import ItemId, Registry, RegistryTopicsOf, RegistryUnavailable
from arrt.library.services.catalogue import CatalogueService, FacetClaim
from arrt.library.services.identity import IdentityReport, IdentityService, MatchMemory
from arrt.library.services.topics import FACET_KINDS, TopicWarming
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.records import Artwork

log = logging.getLogger(__name__)

#: What every row this sweep writes says it came from, and so which rows its
#: next answer replaces.
SOURCE_NOTE: Final[str] = "Wikidata"

#: How old a work's topics may get before a pass asks again, and how long the
#: sweep sleeps between passes when nothing wakes it. A day: a registry's facts
#: about a painting change rarely, and what changes in the library (an
#: acceptance, a QID set by hand) wakes the sweep at once.
INTERVAL_SECONDS: Final[float] = 86_400.0

#: How many works' topics are written in one transaction and announced at once: a
#: subscriber then acts once for the lot, and no other writer waits long for it.
WRITTEN_TOGETHER: Final[int] = 200

#: What the sweep's thread is called, in `journalctl` and in a stack dump, and
#: what a test looks for to say it was or was not started.
TOPIC_SWEEP_THREAD_NAME: Final[str] = "topic-sweep"

#: The sweep's key on the task board.
TOPIC_SWEEP_TASK: Final[str] = "topic_sweep"

#: How long a shutdown waits for a pass in flight. A pass waiting on Wikidata
#: holds no lock while it waits, so a bound is enough.
_SHUTDOWN_JOIN_SECONDS: Final[float] = 5.0

#: Works read per page while walking the catalogue.
_PAGE: Final[int] = 500


@dataclass(frozen=True, slots=True)
class TopicSweepResult:
    """What one pass asked about and changed."""

    #: Works whose topics were due: new to this process, re-identified, or stale.
    due: int = 0
    #: Of those, the works with a QID or an artist's QID, which the registry was asked about.
    asked: int = 0
    #: Rows withdrawn and rows the works now carry, across every due work.
    withdrawn: int = 0
    written: int = 0
    #: True when the registry could not be asked, so nothing was replaced.
    unavailable: bool = False
    #: What matching found before the topic pass; None when it did not run or did not finish.
    identity: IdentityReport | None = None


@dataclass(frozen=True, slots=True)
class _Asked:
    """What this process last asked about a work, and when."""

    work_qid: str | None
    artist_qid: str | None
    at: float


class TopicSweep:
    """Write each work's registry topics as its facets, replacing what was there."""

    def __init__(
        self,
        store: CatalogueStore,
        catalogue: CatalogueService,
        registry: Registry | None,
        *,
        interval_seconds: float = INTERVAL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        warm: Callable[[], TopicWarming] | None = None,
        identity: IdentityService | None = None,
    ) -> None:
        self._store = store
        #: Matches works and artists to the registry before each pass; None matches nothing.
        self._identity = identity
        self._matching = MatchMemory(interval_seconds=interval_seconds, clock=clock)
        #: `TopicService.warm_offered`, called after each pass; None warms nothing.
        self._warm = warm
        self._catalogue = catalogue
        self._registry = registry
        self._interval = interval_seconds
        self._clock = clock
        self._asked: dict[str, _Asked] = {}
        #: Set by `nudge`, so a waiting loop runs a pass now rather than at the interval.
        self._wake = threading.Event()
        #: One pass at a time: a nudge arriving mid-pass runs the next one.
        self._lock = threading.Lock()
        #: Passes running that Wikidata did not answer.
        self._silences = 0
        #: Set by `stop`: a pass in flight stops between registry calls and asks nothing more.
        self._stopping = threading.Event()

    @property
    def configured(self) -> bool:
        """Whether there is a registry to ask. Without one the sweep does nothing."""
        return self._registry is not None

    def stop(self) -> None:
        """Ask a pass in flight to stop at its next registry call, and a waiting loop to wake.

        Matching can make one name search per open artist, a network call each,
        so a shutdown that only waited would outlast its bound by every search
        left, and the pass would go on writing to a store being closed.
        """
        self._stopping.set()
        self._wake.set()

    @property
    def interval_seconds(self) -> float:
        """How long the sweep sleeps between passes when nothing wakes it."""
        return self._interval

    def nudge(self) -> None:
        """Ask for a pass soon: a work was accepted or a QID changed. Never blocks, never asks anything itself."""
        self._wake.set()

    def wait_for_work(self) -> None:
        """Wait until nudged, or until the next pass is due, whichever is sooner.

        The nudge is cleared on the way out, before the next pass reads
        anything: a nudge landing after that wakes the pass after, and one
        landing before it is covered by the pass about to run.
        """
        self._wake.wait(self.due_in())
        self._wake.clear()

    def due_in(self) -> float:
        """How many seconds to the next pass with no nudge: the interval, or sooner after one Wikidata did not answer.

        A new artist's item is what their life is looked up by, so a minute's
        refusal at the acceptance is asked again in minutes and not next day.
        """
        return periodic.asked_again_in(self._silences, longest=self._interval) if self._silences else self._interval

    def run(self) -> TopicSweepResult:
        """Bring every due work's topics up to date. Safe to call at any time, any number of times."""
        registry = self._registry
        if registry is None:
            return TopicSweepResult()
        with self._lock:
            silences, self._silences = self._silences, 0
            # Before anything is read for the topics, so what it matches is seen below.
            matched = self._match(after=silences)
            if self._stopping.is_set():
                return TopicSweepResult(identity=matched)
            log.debug("sweeping topics", extra={"event": "topics.sweep_started"})
            artist_qids = {artist.id: artist.wikidata_qid for artist in self._store.list_artists()}
            now = self._clock()
            paired = [(work, artist_qids.get(work.artist_id or "")) for work in self._all_works()]
            due = [(work, artist_qid) for work, artist_qid in paired if self._due(work, artist_qid, now)]
            identified = [(work, artist_qid) for work, artist_qid in due if work.wikidata_qid or artist_qid]
            try:
                answer = (
                    registry.topics_of(
                        sorted({work.wikidata_qid for work, _ in identified if work.wikidata_qid}),
                        sorted({artist_qid for _, artist_qid in identified if artist_qid}),
                    )
                    if identified
                    else RegistryTopicsOf()
                )
            except RegistryUnavailable as exc:
                self._silences = silences + 1
                log.warning(
                    "Wikidata could not be asked for the library's topics; the next pass asks again",
                    extra={"event": "topics.sweep_unavailable", "due": len(due), "reason": str(exc)},
                )
                return TopicSweepResult(due=len(due), asked=len(identified), unavailable=True, identity=matched)
            withdrawn = written = 0
            for some in batched(due, WRITTEN_TOGETHER, strict=False):
                with self._catalogue.announcing_together():
                    for work, artist_qid in some:
                        replaced = self._catalogue.replace_sourced_facets(
                            work.id, source_note=SOURCE_NOTE, claims=claims_for(answer, work, artist_qid)
                        )
                        withdrawn += replaced.withdrawn
                        written += replaced.written
                for work, artist_qid in some:
                    self._asked[work.id] = _Asked(work_qid=work.wikidata_qid, artist_qid=artist_qid, at=now)
            result = TopicSweepResult(due=len(due), asked=len(identified), withdrawn=withdrawn, written=written, identity=matched)
        # At INFO on every pass, including one with nothing due: a periodic job
        # that logs only when it acts cannot be told from one that died.
        log.info(
            "swept the library's topics",
            extra={
                "event": "topics.swept",
                "due": result.due,
                "asked": result.asked,
                "withdrawn": result.withdrawn,
                "written": result.written,
            },
        )
        return result

    def _match(self, *, after: int) -> IdentityReport | None:
        """Match what is due to the registry, `after` so many silences; never raises, so the topic pass after it always runs."""
        if self._identity is None:
            return None
        try:
            return self._identity.match(memory=self._matching, stopping=self._stopping.is_set)
        except RegistryUnavailable as exc:
            self._silences = after + 1
            log.warning(
                "Wikidata could not be asked to match the library; topics are still swept, and the next pass asks again",
                extra={"event": "identity.match_unavailable", "reason": str(exc)},
            )
        except Exception:  # prawduct:allow prawduct/broad-except -- a matching fault must not cost the library its topic pass
            log.exception(
                "matching the library to Wikidata failed; topics are still swept, and the next pass tries again",
                extra={"event": "identity.match_error"},
            )
        return None

    def warm(self) -> TopicWarming:
        """Warm the offered topics' kept answers, on the sweep's own thread; nothing without a registry."""
        if self._registry is None or self._warm is None:
            return TopicWarming()
        # Not under the pass's lock: a warming waits on Wikidata for a topic at a
        # time, and a pass a nudge asks for should not wait behind it.
        warming = self._warm()
        # At INFO on every pass, as the sweep's own line is, including one that
        # found everything fresh: a pass that asked nothing is still a pass.
        log.info(
            "warmed the topics Library › Topics offers",
            extra={
                "event": "topics.warmed",
                "warmed": warming.warmed,
                "fresh": warming.fresh,
                "stopped_early": warming.stopped,
                "reason": warming.reason,
            },
        )
        return warming

    def _due(self, work: Artwork, artist_qid: str | None, now: float) -> bool:
        asked = self._asked.get(work.id)
        if asked is None:
            return True
        if (asked.work_qid, asked.artist_qid) != (work.wikidata_qid, artist_qid):
            return True
        return now - asked.at >= self._interval

    def _all_works(self) -> list[Artwork]:
        """Every work in the catalogue, archived included: a facet says what a work is, and the rail filters by status."""
        works: list[Artwork] = []
        offset = 0
        while True:
            page = self._store.list_artworks(WorkQuery(), limit=_PAGE, offset=offset)
            works.extend(page.artworks)
            offset += len(page.artworks)
            if not page.artworks or offset >= page.total:
                return works


def claims_for(answer: RegistryTopicsOf, work: Artwork, artist_qid: str | None) -> Sequence[FacetClaim]:
    """A work's topics as facet claims: its own, then the movements that may be said of it, in the registry's order.

    Its movements are its own, or else its artist's that they are known for and
    that were going when it was made (`library/movements.py`).

    Two items of one kind with one name (two "landscape"s) are one facet value,
    which a work carries once; `record_facet` keeps the first it is given, so
    the QID beside the value is the same on every pass.
    """
    date = stated_date(work.date_created)
    refs = topics_of_a_work(
        () if work.wikidata_qid is None else answer.works.get(ItemId(work.wikidata_qid), ()),
        () if artist_qid is None else answer.artists.get(ItemId(artist_qid), ()),
        made=None if date is None else (date.first, date.last),
    )
    return tuple(FacetClaim(kind=FACET_KINDS[ref.kind], value=ref.label, value_qid=ref.qid) for ref in refs)


def run_topic_sweeps(
    sweep: TopicSweep,
    *,
    stop: threading.Event,
    after_pass: Callable[[], None] = lambda: None,
    board: periodic.Board | None = None,
) -> None:
    """Sweep once, then whenever nudged or every interval, until `stop` is set.

    `after_pass` is called once per completed pass: the seam a test counts passes by.
    """
    periodic.run(_job(sweep), stop=stop, after_pass=after_pass, board=board)


def start_topic_sweep(sweep: TopicSweep, *, board: periodic.Board | None = None) -> Callable[[], None]:
    """Run the sweep on a daemon thread, returning the call that stops it; or say once that topics are off.

    With no registry nothing is started, and the line saying so is the only one
    the sweep ever writes about it. The loop is `arrt.periodic`'s, and the halt
    asks a pass in flight to stop at its next registry call (`TopicSweep.stop`).
    """
    if not sweep.configured:
        log.info(
            "topics are off: WIKIDATA_USER_AGENT is unset, so the library's works are not given topics",
            extra={"event": "topics.off"},
        )
        return lambda: None
    return periodic.start(_job(sweep), board=board)


def _job(sweep: TopicSweep) -> periodic.Job:
    return periodic.Job(
        task=TOPIC_SWEEP_TASK,
        title="Topic sweep",
        schedule=(
            f"{periodic.every(sweep.interval_seconds)}, when a work is accepted or a work's or artist's Wikidata item changes, "
            "and sooner after Wikidata did not answer"
        ),
        thread_name=TOPIC_SWEEP_THREAD_NAME,
        run_pass=lambda _stop: _sweep_pass(sweep),
        interval_seconds=sweep.interval_seconds,
        wait=sweep.wait_for_work,
        wake=sweep.stop,
        failed_event="topics.sweep_error",
        failed_message="a topic sweep failed; the next one will try again",
        wedged_event="topics.sweep_wedged",
        wedged_message="a topic sweep did not stop when asked and is still running",
        join_seconds=_SHUTDOWN_JOIN_SECONDS,
    )


def _sweep_pass(sweep: TopicSweep) -> str:
    """The library's topics, then the offered topics' warming, each failing apart; what they did, in words.

    Apart, because a warming that fails must not cost the facets their pass, nor
    the facets the warming. Each failure is logged here with its traceback, so a
    pass with one raises `periodic.Logged` and is not logged again.
    """
    said: list[str] = []
    failed = False
    try:
        swept = sweep.run()
    except Exception:  # prawduct:allow prawduct/broad-except -- a background loop that dies stops keeping topics, silently
        log.exception("a topic sweep failed; the next one will try again", extra={"event": "topics.sweep_error"})
        said.append("the sweep raised (see the log)")
        failed = True
    else:
        said.append(_swept_words(swept))
    try:
        warming = sweep.warm()
    except Exception:  # prawduct:allow prawduct/broad-except -- a background loop that dies stops keeping topics, silently
        log.exception("warming the offered topics failed; the next pass will try again", extra={"event": "topics.warm_error"})
        said.append("warming the offered topics raised (see the log)")
        failed = True
    else:
        said.append(f"{counted(warming.warmed, 'offered topic')} warmed")
    words = "; ".join(said)
    if failed:
        raise periodic.Logged(words)
    return words


def _swept_words(swept: TopicSweepResult) -> str:
    if swept.unavailable:
        return f"{counted(swept.due, 'work')} due, and Wikidata could not be asked"
    return f"{counted(swept.due, 'work')} due, {swept.asked} asked about, {counted(swept.written, 'topic')} written"
