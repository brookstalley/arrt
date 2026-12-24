"""Filling what a kept work's label leaves empty: its date, medium, size and description, and its artist's life.

A work is accepted with what its museum's record said (`DiscoveryService._accept`),
which a finder had just read. This job is everything that costs a request of its
own, so that accepting waits for none of it, and it is the whole of it for a work
accepted before Arrt kept such a record. One pass takes each work in circulation
that still lacks something, newest first, and asks in this order, stopping when
nothing is missing:

1. **the museum the picture came from**, where its record was never read. Only the
   answer at the accepted source's own address counts: the museum's other picture
   of that title is not this one;
2. **Wikidata**, by the work's item, for its date, medium and size, and by its
   artist's for their nationality and years;
3. **Wikipedia**, for the description alone, by the article the item links.

What each says goes through `CatalogueService.fill_work` and `fill_artist`, which
write only empty facts and never one that someone took out (`facts.py`).

**What was asked is remembered in the catalogue** (`FactLookup`), so a work no
source describes is not asked about again until its item or its source changes, or
half a year has passed; a second pass over a library with nothing new asks
nothing. What could not be asked is not remembered, and is asked next pass.

**It is paced, because everybody else's servers answer it.** One question at a
time, `PAUSE_SECONDS` between works; a museum that does not answer is not asked
again in the pass; and three works running that Wikimedia does not answer about
end the pass. A museum that stays down holds its works back for `PATIENCE` passes
and no longer: Wikidata's answer now is worth more than a better one never.

**An acceptance is served first.** A pass over a large library takes an hour or
more, so one that is woken in the middle reads the list again, and the work just
kept is at the head of it.
"""

import html
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from arrt import clock as ambient
from arrt import periodic
from arrt.counting import counted
from arrt.library.discovery.images import ImageQuery
from arrt.library.discovery.phase_two import CONFIDENT
from arrt.library.discovery.pool import AskOutcome, ImageSourcePool
from arrt.library.registry import ItemId, Registry, RegistryUnavailable
from arrt.library.registry.wikipedia import LICENCE, SOURCE, Encyclopedia
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.facts import from_registry, held_facts, open_facts
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.records import (
    Artist,
    Artwork,
    ArtworkStatus,
    FactLookup,
    RecordFacts,
    Source,
    TextCredit,
    WorkOrder,
)

log = logging.getLogger(__name__)

#: How long the job sleeps between passes when nothing wakes it.
INTERVAL_SECONDS: Final[float] = 86_400.0

#: How long a pass waits between two works that each cost a question.
PAUSE_SECONDS: Final[float] = 2.0

#: How long "nobody knows" stands before it is asked again.
ASK_AGAIN_AFTER: Final[timedelta] = timedelta(days=180)

#: How many of its daily passes a museum may be unreachable for before its works
#: go on to Wikidata without it.
PATIENCE: Final[int] = 3

#: How many works in a row Wikimedia may fail to answer about before the pass ends.
_FAILURES_THAT_END_A_PASS: Final[int] = 3

#: What the job's thread is called, and its key on the task board.
FACT_SWEEP_THREAD_NAME: Final[str] = "fact-sweep"
FACT_SWEEP_TASK: Final[str] = "fact_sweep"

#: How long a shutdown waits for a pass in flight, which holds no lock while it asks.
_SHUTDOWN_JOIN_SECONDS: Final[float] = 5.0

#: How long a run may keep a museum from this job before the work waits a pass.
_RUN_FIRST_SECONDS: Final[float] = 30.0

#: Works read per page while walking the catalogue.
_PAGE: Final[int] = 500


@dataclass(frozen=True, slots=True)
class FactSweepResult:
    """What one pass asked about and filled."""

    #: Works something was asked about, and works whose label gained something.
    asked: int = 0
    filled: int = 0
    #: Facts written, across the works and their artists.
    facts: int = 0
    #: Works left for a later pass because something could not be asked.
    waiting: int = 0
    #: True when the pass ended early because Wikimedia did not answer.
    unavailable: bool = False


@dataclass(slots=True)
class _Tally:
    asked: int = 0
    filled: int = 0
    facts: int = 0
    waiting: int = 0


@dataclass(frozen=True, slots=True)
class _HeldBack:
    """A museum that did not answer about a work: in how many passes, and until when it is left alone."""

    passes: int
    until: datetime


@dataclass(slots=True)
class _Asked:
    """Whether a work has cost anybody a question."""

    anything: bool = False


class FactSweep:
    """Fill the empty facts of the works in circulation, from whoever knows them."""

    def __init__(
        self,
        store: CatalogueStore,
        catalogue: CatalogueService,
        registry: Registry | None,
        encyclopedia: Encyclopedia | None,
        sources: ImageSourcePool | None,
        *,
        interval_seconds: float = INTERVAL_SECONDS,
        pause_seconds: float = PAUSE_SECONDS,
        now: Callable[[], datetime] = ambient.now,
    ) -> None:
        self._store = store
        self._catalogue = catalogue
        self._registry = registry
        self._encyclopedia = encyclopedia
        self._sources = sources
        self._interval = interval_seconds
        self._pause = pause_seconds
        self._now = now
        self._held_back: dict[str, _HeldBack] = {}
        #: Works the last look at them failed on, which go last: three at the
        #: head of the list would otherwise end every pass before it began.
        self._failed: set[str] = set()
        self._wake = threading.Event()
        #: One pass at a time: a nudge arriving mid-pass is served inside it.
        self._lock = threading.Lock()
        self._stopping = threading.Event()

    @property
    def configured(self) -> bool:
        """Whether there is anyone to ask."""
        return self._registry is not None or self._sources is not None

    @property
    def interval_seconds(self) -> float:
        """How long the job sleeps between passes when nothing wakes it."""
        return self._interval

    def stop(self) -> None:
        """Ask a pass in flight to end after the question it is asking, and a waiting loop to wake."""
        self._stopping.set()
        self._wake.set()

    def nudge(self) -> None:
        """Ask for a pass soon: a work was accepted or an item changed. Never blocks, never asks anything itself."""
        self._wake.set()

    def wait_for_work(self) -> None:
        """Wait until nudged, or for the interval; cleared on the way out, so a later nudge wakes the pass after."""
        self._wake.wait(self._interval)
        self._wake.clear()

    def run(self) -> FactSweepResult:
        """Fill what can be filled. Safe to call at any time, any number of times."""
        with self._lock:
            tally = _Tally()
            unavailable = self._fill_all(tally)
        result = FactSweepResult(
            asked=tally.asked, filled=tally.filled, facts=tally.facts, waiting=tally.waiting, unavailable=unavailable
        )
        # At INFO on every pass, including one with nothing to ask: a periodic
        # job that logs only when it acts cannot be told from one that died.
        log.info(
            "filled the empty facts of the library's works",
            extra={
                "event": "facts.swept",
                "asked": result.asked,
                "filled": result.filled,
                "facts": result.facts,
                "waiting": result.waiting,
                "unavailable": result.unavailable,
            },
        )
        return result

    def _fill_all(self, tally: _Tally) -> bool:
        """Every work, newest first; True when Wikimedia's silence ended the pass."""
        tried: set[str] = set()
        silent: set[str] = set()
        failures = 0
        works = self._works()
        while not self._stopping.is_set():
            work = next((work for work in works if work.id not in tried), None)
            if work is None:
                return False
            tried.add(work.id)
            asked_before = tally.asked
            try:
                answered = self._fill(work, silent, tally)
            except RegistryUnavailable as exc:
                tally.waiting += 1
                failures += 1
                self._failed.add(work.id)
                log.warning(
                    "a work's facts could not be looked up; the next pass asks again",
                    extra={"event": "facts.lookup_unavailable", "artwork_id": work.id, "reason": str(exc)},
                )
                if failures >= _FAILURES_THAT_END_A_PASS:
                    return True
            except (
                Exception
            ):  # prawduct:allow prawduct/broad-except -- one work nobody foresaw must not keep every other from its facts
                failures += 1
                self._failed.add(work.id)
                if failures >= _FAILURES_THAT_END_A_PASS:
                    # Three running is not about the works: the pass itself is broken, and the job says so.
                    raise
                tally.waiting += 1
                log.exception(
                    "filling a work's label failed; the pass goes on to the next work",
                    extra={"event": "facts.work_failed", "artwork_id": work.id},
                )
            else:
                self._failed.discard(work.id)
                failures = 0 if answered else failures
            if tally.asked > asked_before:
                self._stopping.wait(self._pause)
            if self._wake.is_set():
                self._wake.clear()
                works = self._works()
        return False

    def _fill(self, work: Artwork, silent: set[str], tally: _Tally) -> bool:
        """One work, and its artist; whether Wikimedia answered about either."""
        asked = _Asked()
        written = 0
        answered = False
        self._remember_held(work)
        try:
            settled, facts = self._from_museum(work, silent, asked)
            written += facts
            if not settled:
                tally.waiting += 1
                return False
            if self._registry is not None:
                said, facts = self._from_registry(work, self._registry, asked)
                written += facts
                knows, facts = self._artist_from_registry(work, self._registry, asked)
                written += facts
                answered = said or knows
        finally:
            # Counted however it ended: what was asked was asked, and what was
            # written before a failure stays.
            tally.asked += asked.anything
            tally.filled += written > 0
            tally.facts += written
        return answered

    # -- the three sources -----------------------------------------------------

    def _from_museum(self, work: Artwork, silent: set[str], asked: _Asked) -> tuple[bool, int]:
        """The accepted source's own record: whether that question is settled, and how many facts it gave."""
        lookup = self._asked_lately(work)
        if not open_facts(work, lookup):
            return True, 0
        source = next((source for source in self._store.list_sources(work.id) if source.is_primary), None)
        pool = self._sources
        if (
            source is None
            or pool is None
            or source.provider not in pool.image_providers
            or (lookup is not None and lookup.source_url == source.url)
        ):
            return True, 0
        held = self._held_back.get(work.id)
        if held is not None and self._now() < held.until:
            return False, 0
        facts = None if source.provider in silent else self._record_at(source, work, pool, asked)
        if facts is None:
            silent.add(source.provider)
            passes = 1 if held is None else held.passes + 1
            if passes < PATIENCE:
                self._held_back[work.id] = _HeldBack(passes, until=self._now() + timedelta(seconds=self._interval / 2))
                return False, 0
        self._held_back.pop(work.id, None)
        written = len(self._catalogue.fill_work(work.id, facts, source_url=source.url))
        if facts is not None and work.artist_id is not None and (source.confidence or 0.0) >= CONFIDENT:
            written += len(self._catalogue.fill_artist(work.artist_id, facts))
        return True, written

    def _record_at(self, source: Source, work: Artwork, pool: ImageSourcePool, asked: _Asked) -> RecordFacts | None:
        """What the source's holder says of the picture at the source's own address; None when it could not be asked."""
        if not pool.wait_for_runs(source.provider, timeout=_RUN_FIRST_SECONDS):
            return None
        asked.anything = True
        artist = None if work.artist_id is None else self._store.get_artist(work.artist_id)
        answer = pool.ask(
            source.provider,
            ImageQuery(
                title=work.title,
                artist=None if artist is None else artist.name,
                qid=None if work.wikidata_qid is None else ItemId(work.wikidata_qid),
            ),
        )
        # Before the outcome: a finder that gave the record and then failed gave the record.
        for image in answer.images:
            if image.url == source.url:
                return image.facts if image.facts is not None else RecordFacts()
        return None if answer.outcome is AskOutcome.UNREACHABLE else RecordFacts()

    def _from_registry(self, work: Artwork, registry: Registry, asked: _Asked) -> tuple[bool, int]:
        """Wikidata's facts of the work, then Wikipedia's paragraph: whether they answered, and how many facts they gave."""
        qid = work.wikidata_qid
        lookup = self._store.get_fact_lookup(work.id)
        if qid is None or not self._open(work) or (lookup is not None and lookup.wikidata_qid == qid):
            return False, 0
        asked.anything = True
        said = registry.work_facts(qid)
        written = 0
        if said is not None:
            written = len(self._catalogue.fill_work(work.id, from_registry(said)))
            if said.article is not None and "description" in self._open(work):
                written += self._from_encyclopedia(work, said.article, qid)
        # Only now: a work whose article could not be asked for is asked about again.
        self._catalogue.fill_work(work.id, qid=qid)
        return True, written

    def _from_encyclopedia(self, work: Artwork, article: str, qid: str) -> int:
        if self._encyclopedia is None:
            return 0
        opening = self._encyclopedia.opening(article, about=qid)
        if opening is None:
            return 0
        credit = TextCredit(source=SOURCE, url=opening.url, licence=LICENCE)
        # Escaped, because a description is read as HTML and this is not.
        said = RecordFacts(description=html.escape(opening.text, quote=False), credit=credit)
        return len(self._catalogue.fill_work(work.id, said))

    def _artist_from_registry(self, work: Artwork, registry: Registry, asked: _Asked) -> tuple[bool, int]:
        """Wikidata's facts of the work's artist, once however many of their works are held."""
        artist = None if work.artist_id is None else self._store.get_artist(work.artist_id)
        if artist is None:
            return False, 0
        self._remember_held(artist)
        lookup = self._asked_lately(artist)
        qid = artist.wikidata_qid
        if qid is None or not open_facts(artist, lookup) or (lookup is not None and lookup.wikidata_qid == qid):
            return False, 0
        asked.anything = True
        said = registry.person_facts(qid)
        facts = None if said is None else RecordFacts(nationality=said.nationality, born=said.born, died=said.died)
        return True, len(self._catalogue.fill_artist(artist.id, facts, qid=qid))

    # -- what is due -----------------------------------------------------------

    def _works(self) -> list[Artwork]:
        """The works in circulation, newest first, those that failed last time after the rest. An archived one shows no label."""
        works: list[Artwork] = []
        while True:
            page = self._store.list_artworks(
                WorkQuery(status=ArtworkStatus.ACCEPTED), limit=_PAGE, offset=len(works), order=WorkOrder.NEWEST
            )
            works.extend(page.artworks)
            if not page.artworks or len(works) >= page.total:
                return sorted(works, key=lambda work: work.id in self._failed)

    def _open(self, work: Artwork) -> frozenset[str]:
        """The facts still to fill, of the work as it is now: what one source filled is not asked of the next."""
        return open_facts(self._store.get_artwork(work.id) or work, self._store.get_fact_lookup(work.id))

    def _remember_held(self, subject: Artwork | Artist) -> None:
        """Note the facts held now, so that one taken out later is known to have been there. Asks nobody."""
        lookup = self._store.get_fact_lookup(subject.id)
        if held_facts(subject) <= (frozenset() if lookup is None else lookup.had):
            return
        if isinstance(subject, Artwork):
            self._catalogue.fill_work(subject.id)
        else:
            self._catalogue.fill_artist(subject.id)

    def _asked_lately(self, subject: Artwork | Artist) -> FactLookup | None:
        """What was asked about this subject recently enough to stand; older questions are forgotten, and put again."""
        lookup = self._store.get_fact_lookup(subject.id)
        if lookup is None or self._now() - lookup.looked_at < ASK_AGAIN_AFTER or not open_facts(subject, lookup):
            return lookup
        return self._catalogue.forget_asked(subject.id)


def start_fact_sweep(sweep: FactSweep, *, board: periodic.Board | None = None) -> Callable[[], None]:
    """Run the job on a daemon thread, returning the call that stops it; or say once that there is nobody to ask."""
    if not sweep.configured:
        log.info(
            "works' labels are not filled in: no image source is installed and WIKIDATA_USER_AGENT is unset",
            extra={"event": "facts.off"},
        )
        return lambda: None
    return periodic.start(_job(sweep), board=board)


def _job(sweep: FactSweep) -> periodic.Job:
    return periodic.Job(
        task=FACT_SWEEP_TASK,
        title="Label facts",
        schedule=f"{periodic.every(sweep.interval_seconds)}, and when a work is accepted or its Wikidata item changes",
        thread_name=FACT_SWEEP_THREAD_NAME,
        run_pass=lambda _stop: _words(sweep.run()),
        interval_seconds=sweep.interval_seconds,
        wait=sweep.wait_for_work,
        wake=sweep.stop,
        failed_event="facts.sweep_error",
        failed_message="filling works' labels failed; the next pass will try again",
        wedged_event="facts.sweep_wedged",
        wedged_message="filling works' labels did not stop when asked and is still running",
        join_seconds=_SHUTDOWN_JOIN_SECONDS,
    )


def _words(result: FactSweepResult) -> str:
    said = [f"{counted(result.asked, 'work')} looked up", f"{counted(result.facts, 'fact')} filled in"]
    if result.waiting:
        said.append(f"{counted(result.waiting, 'work')} waiting for a source to answer")
    if result.unavailable:
        said.append("stopped early because Wikimedia did not answer")
    return ", ".join(said)
