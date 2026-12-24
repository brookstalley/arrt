"""`python -m arrt heresay backfill`: read each museum record the Library holds once more, so Heresay is told it.

Arrt keeps no museum document after parsing it, so what Heresay holds is what
the tap copied from then on (`arrt.library.heresay.tap`). This reads every source
page the catalogue holds through the claiming plugin's own reader, on the same
tap over the same queue, and throws the locator away: the tap is what tells. Sending
is not here. The queue fills, and `HERESAY_SEND` decides whether the server's
sender takes it on.

What it holds to:

- **Every source row's address, once.** Archived works are included, and a
  page read for two works is read once. A page no installed plugin claims is
  counted and left, since nothing here knows how to read it (Wikidata's entities
  are the registry's, told as the matcher asks them).
- **One record per page says whether it is done** (`Outbox.mark_backfilled`). It is
  written as not finished before the page is asked, and as what came of it after, so
  a run killed part way through a page leaves it to be asked again. When it cannot
  be written, the page is not asked. That record is believed whenever there is one.
  The queue cannot stand in for it: the address a museum was asked at is not always
  the page's, and where it is, it is only the first of the documents some readers ask
  for. Only for a page with no record is the queue asked (`Outbox.has_fetch`): a page
  whose own address is a queued fetch was read by the running server.
- **A page is done when its record was told, as read or as gone, and the queue kept
  all of it.** What fails after the record (an image service) does not reopen the page.
  An answer that is not the record does, a museum's outage page under a 200 included:
  the reader stopped at it, where it goes on from a record (`reads.PageRead.record`).
- **Every page the museum answers ends.** A record whose reader stops at it for what
  it names (an image kept on some other host) looks from here like that outage page,
  and would be asked, told and counted toward `--limit` by every run. So the runs
  that stopped at a told record are counted, and the third sets the page aside
  (`MOST_TRIES`). A run in which the museum did not answer, or the queue did not keep
  what it said, is not counted: an outage uses no page up.
- **Paced by plugin, two seconds apart by default.** Every read a plugin makes
  goes to its own museum whatever host the page is on, so the plugin is what is
  paced. No museum here publishes a limit (`*-api-findings.md`), so the pace is
  the figure the operator may raise.
- **One page never ends the run.** A holder that says the page is gone, and any
  page counted failed, leave the walk going on, and each failed page is a log line
  of its own with its address and why. A queue that cannot be used at all stops it.
- **`--dry-run` asks nothing:** no reader is called and nothing is recorded. It
  counts what a run would read.
"""

import logging
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from enum import Enum
from typing import TextIO

from arrt.library.discovery.images import ImageSearchFailure, LinkGone
from arrt.library.heresay import reads
from arrt.library.sources.loading import NotAskedThisPass, Route
from arrt.library.sources.reading import Reader
from arrt.logs import scrub
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.heresay_outbox import Busy, Outbox, PageOutcome, Unusable

log = logging.getLogger(__name__)

#: The seconds between two reads of one plugin's museum, when the operator names none.
DEFAULT_PACE_SECONDS = 2.0

#: The runs that may stop at a page's told record before the page is set aside.
MOST_TRIES = 3

#: Works read from the catalogue at a time.
_PAGE = 200

#: What a page with no installed plugin is counted under.
UNCLAIMED = "(no plugin)"


@dataclass(slots=True)
class Tally:
    """What happened to the pages of one plugin."""

    #: Read: the page's record was told, whatever its image service did after; or its reader returned, telling nothing.
    read: int = 0
    #: Of those read, how many queued a fetch for Heresay.
    told: int = 0
    #: Read, and no fetch queued: the plugin has no label, or its label marks nothing here.
    not_told: int = 0
    #: The holder said the page is not there (told as a failed fetch where the label marks it).
    gone: int = 0
    #: Not finished: the holder gave no record the reader could use, or the queue could not keep it. Asked again next run.
    failed: int = 0
    #: Asked no more: `MOST_TRIES` runs stopped at its record, this one the last of them or all of them earlier.
    set_aside: int = 0
    #: Left alone because an earlier run finished it, or no run asked it and its address is already a queued fetch.
    already: int = 0
    #: Left alone because the plugin is installed and not loaded here, or no plugin claims the page.
    unreadable: int = 0
    #: A dry run only: what a run would read.
    would_read: int = 0


@dataclass(slots=True)
class Report:
    plugins: dict[str, Tally] = field(default_factory=dict)
    #: True when `--limit` ended the walk before the last page.
    limited: bool = False
    #: Why the walk stopped early, when the queue could not be used.
    stopped: str | None = None

    def of(self, plugin: str) -> Tally:
        return self.plugins.setdefault(plugin, Tally())


def source_pages(catalogue: CatalogueStore) -> Iterator[tuple[str, str]]:
    """Each distinct source address the catalogue holds, as (address, provider), first seen first. Archived works too."""
    seen: set[str] = set()
    offset = 0
    while True:
        page = catalogue.list_artworks(WorkQuery(), limit=_PAGE, offset=offset)
        for artwork in page.artworks:
            for source in catalogue.list_sources(artwork.id):
                if source.url not in seen:
                    seen.add(source.url)
                    yield source.url, source.provider
        offset += _PAGE
        if offset >= page.total or not page.artworks:
            return


#: The outcomes after which a page's record was told.
_DONE = frozenset({PageOutcome.READ, PageOutcome.GONE})


class _Step(Enum):
    """What a visit to one page came to."""

    LEFT = "left"
    READ = "read"
    LIMITED = "limited"


class _PageFailed(Exception):
    """One page's read that did not finish: logged with this message, and asked again by the next run unless set aside.

    `at_its_record` when the reader stopped at a record that was told, which is a
    try the page has few of.
    """

    def __init__(self, why: str, *, at_its_record: bool = False) -> None:
        super().__init__(why)
        self.at_its_record = at_its_record


class Backfill:
    """One walk over the pages, over a queue and the plugins' routes."""

    def __init__(
        self,
        outbox: Outbox,
        *,
        route: Callable[[str, str | None], Route],
        sleep: Callable[[float], None],
        monotonic: Callable[[], float],
        pace_seconds: float = DEFAULT_PACE_SECONDS,
        limit: int | None = None,
        dry_run: bool = False,
    ) -> None:
        self._outbox = outbox
        self._route = route
        self._sleep = sleep
        self._monotonic = monotonic
        self._pace = pace_seconds
        self._limit = limit
        self._dry_run = dry_run
        #: When each plugin's museum was last asked, on `monotonic`.
        self._last: dict[str, float] = {}

    def run(self, pages: Iterator[tuple[str, str]]) -> Report:
        report = Report()
        reading = 0
        for url, provider in pages:
            try:
                step = self._visit(url, provider, report, may_read=self._limit is None or reading < self._limit)
            except Unusable as exc:
                report.stopped = str(exc)
                break
            if step is _Step.LIMITED:
                report.limited = True
                break
            reading += step is _Step.READ
        for plugin, tally in sorted(report.plugins.items()):
            log.info(
                "heresay backfill summary for a plugin",
                extra={"event": "heresay.backfill_plugin", "plugin": plugin, "dry_run": self._dry_run, **_counts(tally)},
            )
        return report

    def _visit(self, url: str, provider: str, report: Report, *, may_read: bool) -> _Step:
        """One page: counted and left, or read (or counted as one a run would read)."""
        route = self._route(url, provider)
        if route.plugin is None:
            report.of(UNCLAIMED).unreadable += 1
            return _Step.LEFT
        tally = report.of(route.plugin)
        if route.reader is None:
            tally.unreadable += 1
            return _Step.LEFT
        if self._settled(url, tally):
            return _Step.LEFT
        if not may_read:
            return _Step.LIMITED
        if self._dry_run:
            tally.would_read += 1
            return _Step.READ
        return self._ask(url, route.plugin, route.reader, tally)

    def _ask(self, url: str, plugin: str, reader: Reader, tally: Tally) -> _Step:
        """One page asked for, with its record written before and after."""
        try:
            self._outbox.mark_backfilled(url, PageOutcome.ASKED)
        except Busy as exc:
            # Not asked, so it is no part of `--limit`: asked with no record of
            # it, a page whose address is then queued would pass for a finished one.
            self._failed(url, plugin, tally, str(exc))
            return _Step.LEFT
        try:
            self._read(url, plugin, reader, tally)
        except _PageFailed as exc:
            if self._record_failure(url, exc) is PageOutcome.SET_ASIDE:
                self._set_aside(url, plugin, tally, str(exc))
            else:
                self._failed(url, plugin, tally, str(exc))
        return _Step.READ

    def _record_failure(self, url: str, failure: _PageFailed) -> PageOutcome:
        """The outcome the page is left with, counting the run when it stopped at the page's record."""
        # Held for now, the record still says asked and not finished, which the
        # next run reads as failed, and a try goes uncounted.
        with suppress(Busy):
            if failure.at_its_record:
                return self._outbox.mark_tried(url, most=MOST_TRIES)
            self._outbox.mark_backfilled(url, PageOutcome.FAILED)
        return PageOutcome.FAILED

    @staticmethod
    def _failed(url: str, plugin: str, tally: Tally, why: str) -> None:
        tally.failed += 1
        log.warning(
            "the heresay backfill could not finish a page, so the next run asks it again",
            extra={"event": "heresay.backfill_page_failed", "plugin": plugin, "page": scrub(url), "error": scrub(why)},
        )

    @staticmethod
    def _set_aside(url: str, plugin: str, tally: Tally, why: str) -> None:
        tally.set_aside += 1
        log.warning(
            "the heresay backfill set a page aside: every try stopped at its record, so no later run asks it",
            extra={
                "event": "heresay.backfill_page_set_aside",
                "plugin": plugin,
                "page": scrub(url),
                "tries": MOST_TRIES,
                "error": scrub(why),
            },
        )

    def _settled(self, url: str, tally: Tally) -> bool:
        """Whether the page is left alone for what an earlier read made of it, counted as that."""
        if not self._outbox.path.exists():
            return False
        # A dry run writes nothing to a queue the server is using: no table, no index.
        writing = not self._dry_run
        recorded = self._outbox.backfilled(url, making_table=writing)
        if recorded is PageOutcome.SET_ASIDE:
            tally.set_aside += 1
            return True
        done = self._outbox.has_fetch(url, making_index=writing) if recorded is None else recorded in _DONE
        tally.already += done
        return done

    def _read(self, url: str, plugin: str, reader: Reader, tally: Tally) -> None:
        """Read one page and record what came of it. Raises `_PageFailed` when a later run should ask it again."""
        last = self._last.get(plugin)
        if last is not None:
            wait = last + self._pace - self._monotonic()
            if wait > 0:
                self._sleep(wait)
        before = self._outbox.counts()
        refused: ImageSearchFailure | NotAskedThisPass | None = None
        with reads.watching() as asked:
            try:
                reader.read(url)
            except (ImageSearchFailure, NotAskedThisPass) as exc:
                refused = exc
        self._last[plugin] = self._monotonic()
        after = self._outbox.counts()
        if after.lost > before.lost:
            state = "is full" if after.full > before.full else "could not be written"
            raise _PageFailed(f"Heresay's queue {state}, so what the page said was not kept")
        if refused is None:
            outcome = PageOutcome.READ
        elif isinstance(refused, LinkGone) or asked.record() is reads.Telling.GONE:
            outcome = PageOutcome.GONE
        elif asked.record() is reads.Telling.READ:
            outcome = PageOutcome.READ
        else:
            at_its_record = asked.record() is reads.Telling.STOPPED
            raise _PageFailed(str(refused) or type(refused).__name__, at_its_record=at_its_record) from refused
        # Counted once it is recorded: a record another connection holds the file
        # against leaves the page to the next run, and it is not both.
        try:
            self._outbox.mark_backfilled(url, outcome)
        except Busy as exc:
            raise _PageFailed(str(exc)) from exc
        if outcome is PageOutcome.GONE:
            tally.gone += 1
            return
        told = after.queued > before.queued
        tally.read += 1
        tally.told += told
        tally.not_told += not told


def _counts(tally: Tally) -> dict[str, int]:
    return {
        "read": tally.read,
        "told": tally.told,
        "not_told": tally.not_told,
        "gone": tally.gone,
        "failed": tally.failed,
        "set_aside": tally.set_aside,
        "already": tally.already,
        "unreadable": tally.unreadable,
        "would_read": tally.would_read,
    }


def describe(report: Report, *, dry_run: bool, out: TextIO) -> None:
    """The per-plugin summary, one line each, then what ended the walk early."""
    if not report.plugins:
        print("No source page is held, so there is nothing to read.", file=out)
    for plugin, tally in sorted(report.plugins.items()):
        if dry_run:
            print(
                f"{plugin:<12} would read {tally.would_read}; set aside after {MOST_TRIES} tries {tally.set_aside}; "
                f"already read {tally.already}; not readable here {tally.unreadable}",
                file=out,
            )
        else:
            print(
                f"{plugin:<12} read {tally.read}; told {tally.told}; not told {tally.not_told}; gone {tally.gone}; "
                f"failed {tally.failed}; set aside after {MOST_TRIES} tries {tally.set_aside}; "
                f"already read {tally.already}; not readable here {tally.unreadable}",
                file=out,
            )
    if report.limited:
        print("Stopped at --limit; a later run goes on from here.", file=out)
    if report.stopped is not None:
        print(f"Stopped because Heresay's queue cannot be used: {report.stopped}", file=out)
    if dry_run:
        print("Dry run: no museum was asked and nothing was marked.", file=out)
