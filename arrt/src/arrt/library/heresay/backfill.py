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
- **A page already read is not read again.** The address a museum was asked at is
  not the page's, so a fetch cannot say which page it was made for: each page a
  run reads is marked in the queue's file (`Outbox.mark_backfilled`), and a page
  whose own address is a queued fetch (`Outbox.has_fetch`) is left too. A page that
  could not be asked is not marked, so the next run asks it again.
- **Paced by plugin, two seconds apart by default.** Every read a plugin makes
  goes to its own museum whatever host the page is on, so the plugin is what is
  paced. No museum here publishes a limit (`*-api-findings.md`), so the pace is
  the figure the operator may raise.
- **One page never ends the run.** A holder that says the page is gone, one that
  could not be asked, and a queue write another connection holds for now are each
  counted and the walk goes on. A queue that cannot be used at all stops it.
- **`--dry-run` asks nothing:** no reader is called and nothing is marked. It
  counts what a run would read.
"""

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum
from typing import TextIO

from arrt.library.discovery.images import ImageSearchFailure, LinkGone
from arrt.library.sources.loading import NotAskedThisPass, Route
from arrt.library.sources.reading import Reader
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.heresay_outbox import Busy, Outbox, Unusable

log = logging.getLogger(__name__)

#: The seconds between two reads of one plugin's museum, when the operator names none.
DEFAULT_PACE_SECONDS = 2.0

#: Works read from the catalogue at a time.
_PAGE = 200

#: What a page with no installed plugin is counted under.
UNCLAIMED = "(no plugin)"


@dataclass(slots=True)
class Tally:
    """What happened to the pages of one plugin."""

    #: Read: the holder answered, and the plugin's reader returned.
    read: int = 0
    #: Of those read, how many queued a fetch for Heresay.
    told: int = 0
    #: Read, and no fetch queued: the plugin has no label, or its label marks nothing here.
    not_told: int = 0
    #: The holder said the page is not there (told as a failed fetch where the label marks it).
    gone: int = 0
    #: Could not be asked, or the queue could not be written for now; asked again next run.
    failed: int = 0
    #: Left alone because an earlier run read it, or its address is already a queued fetch.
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


class _Step(Enum):
    """What a visit to one page came to."""

    LEFT = "left"
    READ = "read"
    LIMITED = "limited"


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
        if self._already(url):
            tally.already += 1
            return _Step.LEFT
        if not may_read:
            return _Step.LIMITED
        if self._dry_run:
            tally.would_read += 1
            return _Step.READ
        try:
            self._read(url, route.plugin, route.reader, tally)
        except Busy:
            tally.failed += 1
        return _Step.READ

    def _already(self, url: str) -> bool:
        if not self._outbox.path.exists():
            return False
        # A dry run writes nothing to a queue the server is using: no table, no index.
        writing = not self._dry_run
        return self._outbox.backfilled(url, making_table=writing) or self._outbox.has_fetch(url, making_index=writing)

    def _read(self, url: str, plugin: str, reader: Reader, tally: Tally) -> None:
        last = self._last.get(plugin)
        if last is not None:
            wait = last + self._pace - self._monotonic()
            if wait > 0:
                self._sleep(wait)
        queued = self._outbox.counts().queued
        told = False
        try:
            reader.read(url)
        except LinkGone:
            outcome = "gone"
        except ImageSearchFailure, NotAskedThisPass:
            # A reader that fails on a record the museum says is not there (a
            # 404 or 410) has had that told as a failed fetch by the tap, so the
            # page is done: asking again would tell the same thing twice. A
            # failure the tap did not tell is the holder not answering, and the
            # next run asks it again.
            if self._outbox.counts().queued == queued:
                tally.failed += 1
                self._last[plugin] = self._monotonic()
                return
            outcome = "gone"
        else:
            outcome = "read"
            told = self._outbox.counts().queued > queued
        self._last[plugin] = self._monotonic()
        # Counted once the page is marked: a mark another connection holds the
        # file against leaves the page to the next run, and it is not both.
        self._outbox.mark_backfilled(url, outcome)
        if outcome == "gone":
            tally.gone += 1
        else:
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
                f"{plugin:<12} would read {tally.would_read}; already read {tally.already}; "
                f"not readable here {tally.unreadable}",
                file=out,
            )
        else:
            print(
                f"{plugin:<12} read {tally.read}; told {tally.told}; not told {tally.not_told}; gone {tally.gone}; "
                f"failed {tally.failed}; already read {tally.already}; not readable here {tally.unreadable}",
                file=out,
            )
    if report.limited:
        print("Stopped at --limit; a later run goes on from here.", file=out)
    if report.stopped is not None:
        print(f"Stopped because Heresay's queue cannot be used: {report.stopped}", file=out)
    if dry_run:
        print("Dry run: no museum was asked and nothing was marked.", file=out)
