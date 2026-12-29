"""A better scan of a work already held: looked for when somebody asks, compared, taken, and gone back from.

The owner, 2026-12-29: a bigger scan is looked for when somebody asks, checked to
show the same picture, and the old file kept so it can be undone; a museum's own is
taken on the curator's press, and any other is compared by the curator first
(`upgrades.md`). Nothing here runs on a schedule, and nothing is spent: the museums
are asked what a look at the work asks (`look.py`), and the comparing is this
machine's.

**Better is bigger, by a fifth, up to what a wall is ever given.** A scan's long
edge counts only as far as the presentation master keeps it
(`PRESENTATION_MASTER_LONG_EDGE_PX`), since the rest is thrown away when that is
made, and it is measured by the size it would be held at, not the size its source has
(`size_held`). A fifth is where the measured gains parted: of 21 of the owner's works on
2026-12-29, two could be had at two and three times their size and two at 1.08 and
1.12 times, which no eye would find on a wall.

**A find is compared with the image held**, which the curator has already accepted as
the work, and not with the picture Wikidata names, which a Get has to make do with. One
that does not show it is left out and counted. One that nothing could settle (an object
photographed from another side, a preview that would not open) waits for the curator's
eye, whoever published it.

**Whose scan it is decides who has to look.** A museum's own record named the work and
its maker, and phase 2 compared them (`phase_two.py`). A file found through the work's
Wikidata item (`FoundImage.from_registry`), as Commons' are, was put there by anybody,
and carries no record of its own to compare: the server refuses it until told the
curator has compared the two.

**Nothing is written until a scan is taken.** What a search found lives in memory, as a
look's answers do, and asking again is free. Taking one adds the source and puts the
work at the front of the acquisition queue, which fetches it and replaces the image held
only with a whole and bigger one (`AcquisitionService.acquire`, `better_only`). How that
went is read back from the queue and the source each time it is asked for, so a page
cannot be told of a success the catalogue does not hold.

This learns nothing of walls: which works are too small for one is Programming's, and
whoever asks names the works (`architecture.md` § Direction).
"""

import logging
import threading
from collections import OrderedDict, deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Final

from arrt import clock as ambient
from arrt.library.acquisition.queue import AcquisitionPhase, AcquisitionQueue
from arrt.library.acquisition.service import size_held
from arrt.library.discovery.phase_two import JudgedImage
from arrt.library.forms import WorkForm
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.likeness import Pictured, compare, glance
from arrt.library.services.look import LookPicture, LookService, LookState, LookView, SourceState
from arrt.library.services.pictures import TIERS, PictureStore
from arrt.library.services.previews import BROWSER_MAX_EDGE_PX, ENLARGED_MAX_EDGE_PX, RenderedPreview, kept_preview
from arrt.library.services.quality import PRESENTATION_MASTER_LONG_EDGE_PX
from arrt.library.services.registry_works import RegistryWorkService
from arrt.logs import look_context
from arrt.persistence.discovery_records import likeness_rank
from arrt.persistence.records import Artwork, ArtworkStatus, FetchStatus, Original, ReplacedOriginal, RightsStatus, SourceClass
from arrt.services.errors import NotFound, ServiceError

log = logging.getLogger(__name__)

#: How many times the held image's long edge a scan's must be to be worth taking.
WORTH_TAKING: Final[float] = 1.2

#: How many works are searched for at once. Each source is still asked about one work at
#: a time (`LookService`), so this only keeps one slow museum from holding up what the
#: others could be answering meanwhile.
WORKS_AT_ONCE: Final[int] = 4

#: How long one work's search waits for the museums before it answers without the ones
#: still silent, which it names.
SEARCH_SECONDS: Final[float] = 90.0

#: The most works one request may ask about. A search asks every configured museum about
#: each, so a whole library is asked for a page at a time.
MAX_WORKS_ASKED: Final[int] = 100

#: The most works whose searches are remembered, the least recently asked for dropped first.
MAX_SEARCHES: Final[int] = 512

#: What the threads that search are called, in the journal and in a stack dump.
SEARCH_THREAD_NAME: Final[str] = "better-scans"


class SearchState(StrEnum):
    """Where the search for a better scan of one work stands."""

    #: Nobody has asked since the server started.
    NOT_LOOKED = "not_looked"
    LOOKING = "looking"
    LOOKED = "looked"
    #: There is nothing to ask with, or nothing to compare with; `note` says which.
    CANNOT = "cannot"
    #: The search met a fault of the server's own; it can be asked for again.
    BROKE = "broke"


class ScanProgress(StrEnum):
    """What has become of a scan somebody may take."""

    #: Not taken, or no longer being fetched because something else was asked of the work.
    OFFERED = "offered"
    #: Taken, and waiting its turn, being fetched, or due another try.
    COMING = "coming"
    #: Taken, and the queue gave up on it.
    FAILED = "failed"
    #: Taken, and what came back was no bigger than the image held, or not whole.
    NOT_BETTER = "not_better"


@dataclass(frozen=True, slots=True)
class BetterScan:
    """A bigger scan of a held work, as a source offered it."""

    #: The picture store's key for its preview, which names it to every surface.
    key: str
    judged: JudgedImage
    #: The size it would be held at, which can be less than its source has (`size_held`).
    width: int
    height: int
    #: Whether it shows the picture the image held does; `None` where nobody could say.
    same_picture: bool | None
    progress: ScanProgress = ScanProgress.OFFERED
    #: Why it is waiting or failed, in the queue's words.
    detail: str | None = None

    @property
    def museums_own(self) -> bool:
        """Whether a holder's own record named the work, rather than the item somebody filed the picture under."""
        found = self.judged.found
        return found.source_class is SourceClass.INSTITUTIONAL and not found.from_registry

    @property
    def needs_comparing(self) -> bool:
        """Whether the curator must compare it with the image held before it is taken."""
        return not (self.museums_own and self.same_picture is True)


@dataclass(frozen=True, slots=True)
class BetterScans:
    """What is known of better scans of one work, and the image it can go back to."""

    artwork_id: str
    title: str
    state: SearchState
    #: Why it cannot be searched for, in a sentence.
    note: str | None = None
    #: The image held now.
    held: Original | None = None
    #: What can be taken, best first.
    scans: tuple[BetterScan, ...] = ()
    #: Bigger pictures left out: they do not show what the image held shows, or gave no preview to tell by.
    left_out: int = 0
    #: The sources that had not answered, by their names.
    silent: tuple[str, ...] = ()
    looked_at: datetime | None = None
    #: The image held before the last replacement, when it is kept and its file is there.
    before: ReplacedOriginal | None = None


@dataclass(frozen=True, slots=True)
class _Taken:
    """Which scan was taken last, the source it became, and when."""

    key: str
    source_id: str
    at: datetime


@dataclass(slots=True)
class _Search:
    """One work's search, held in memory."""

    artwork_id: str
    state: SearchState = SearchState.LOOKING
    note: str | None = None
    found: tuple[BetterScan, ...] = ()
    left_out: int = 0
    silent: tuple[str, ...] = ()
    looked_at: datetime | None = None
    taken: _Taken | None = field(default=None)


def _daemon_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name=SEARCH_THREAD_NAME, daemon=True).start()


class BetterScanService:
    """Look for bigger scans of held works, take one, and go back."""

    def __init__(
        self,
        *,
        catalogue: CatalogueService,
        works: RegistryWorkService,
        look: LookService,
        pictures: PictureStore,
        queue: AcquisitionQueue,
        art_root: Path,
        max_side: int,
        now: Callable[[], datetime] = ambient.now,
        spawn: Callable[[Callable[[], None]], None] = _daemon_thread,
        search_seconds: float = SEARCH_SECONDS,
    ) -> None:
        self._catalogue = catalogue
        self._works = works
        self._look = look
        self._pictures = pictures
        self._queue = queue
        self._art_root = art_root
        self._max_side = max_side
        self._now = now
        self._spawn = spawn
        self._search_seconds = search_seconds
        #: Guards everything below, and is never held while a museum is asked.
        self._lock = threading.Lock()
        self._searches: OrderedDict[str, _Search] = OrderedDict()
        self._waiting: deque[_Search] = deque()
        self._searching = 0

    # -- asking ------------------------------------------------------------------------

    def look_for(self, artwork_ids: Sequence[str]) -> Sequence[BetterScans]:
        """Start looking for better scans of these works, and answer at once with where each stands.

        A work already being looked for is left to it. One that cannot be looked
        for says why, and does not stop the others.
        """
        wanted = _named(artwork_ids)
        askable = [artwork_id for artwork_id in wanted if self._cannot(*self._as_held(artwork_id)) is None]
        with self._lock:
            for artwork_id in askable:
                known = self._searches.get(artwork_id)
                if known is not None and known.state is SearchState.LOOKING:
                    continue
                # What was taken outlives a new search: it is still on its way.
                search = _Search(artwork_id=artwork_id, taken=None if known is None else known.taken)
                self._searches[artwork_id] = search
                self._searches.move_to_end(artwork_id)
                self._waiting.append(search)
            self._forget_the_oldest()
            starting = min(len(self._waiting), WORKS_AT_ONCE - self._searching)
            self._searching += starting
        for _ in range(starting):
            self._start()
        log.info(
            "looking for better scans of %d works, %d of which cannot be looked for",
            len(wanted),
            len(wanted) - len(askable),
            extra={"event": "better_scans.asked", "works": len(wanted), "cannot": len(wanted) - len(askable)},
        )
        return [self.of(artwork_id) for artwork_id in wanted]

    def of(self, artwork_id: str) -> BetterScans:
        """What is known of better scans of this work now: read as often as a page polls, and asks nothing of anybody."""
        artwork, held = self._as_held(artwork_id)
        before = self._catalogue.replaced_original(artwork_id)
        blank = BetterScans(
            artwork_id=artwork_id,
            title=artwork.title,
            state=SearchState.NOT_LOOKED,
            held=held,
            before=before if before is not None and self._on_disk(before.relative_path) else None,
        )
        cannot = self._cannot(artwork, held)
        if cannot is not None:
            return replace(blank, state=SearchState.CANNOT, note=cannot)
        with self._lock:
            search = self._searches.get(artwork_id)
            # A copy, since the thread that searches writes to the one kept.
            search = None if search is None else replace(search)
        if search is None or held is None:
            return blank
        return replace(
            blank,
            state=search.state,
            note=search.note,
            # Asked again of the image held now: a scan taken since is no longer better than it.
            scans=tuple(self._as_it_stands(scan, search) for scan in search.found if self._betters(scan.judged, held)),
            left_out=search.left_out,
            silent=search.silent,
            looked_at=search.looked_at,
        )

    def of_each(self, artwork_ids: Sequence[str]) -> Sequence[BetterScans]:
        """`of` for each of these works, in the order given, once each."""
        return [self.of(artwork_id) for artwork_id in _named(artwork_ids)]

    def searched(self) -> Sequence[BetterScans]:
        """Every work searched for since the server started, the latest asked for first."""
        with self._lock:
            ids = list(reversed(self._searches))
        return [self.of(artwork_id) for artwork_id in ids]

    # -- taking one, and going back ------------------------------------------------------

    def take(self, artwork_id: str, key: str, *, compared: bool = False) -> BetterScans:
        """Fetch this scan in place of the image held, if it comes back whole and bigger.

        `compared` says the curator has looked at the two together. A scan that
        needs it (`BetterScan.needs_comparing`) is refused without it, whichever
        surface asks: the page draws the comparison, and an agent has to have
        shown it.
        """
        known = self.of(artwork_id)
        scan = next((each for each in known.scans if each.key == key), None)
        if scan is None:
            raise NotFound("That scan is not one the last search for this work found. Look again.")
        if scan.progress is ScanProgress.COMING:
            return known
        if scan.needs_comparing and not compared:
            why = "it is not from a museum's own record" if scan.same_picture else "Arrt could not tell if it is the same picture"
            raise ServiceError(f"This scan has to be compared with the one you have before it is taken: {why}.")
        source_id = self._source_for(artwork_id, scan)
        at = self._now()
        self._queue.retry(artwork_id, source_id=source_id, better_only=True)
        with self._lock:
            search = self._searches.get(artwork_id)
            if search is not None:
                search.taken = _Taken(key=key, source_id=source_id, at=at)
        log.info(
            "a better scan of %s was taken, from %s",
            artwork_id,
            scan.judged.found.provider,
            extra={
                "event": "better_scans.taken",
                "artwork_id": artwork_id,
                "provider": scan.judged.found.provider,
                "same_picture": scan.same_picture,
                "compared": compared,
            },
        )
        return self.of(artwork_id)

    def go_back(self, artwork_id: str) -> BetterScans:
        """Hold again the image this work held before its last replacement, keeping the one it holds now to go back to.

        Free, and the mat stands: the wall's copy is made again from the image,
        and nothing is asked of anybody.
        """
        before = self._catalogue.replaced_original(artwork_id)
        if before is None:
            raise ServiceError("This work has no earlier picture to go back to.")
        if not self._on_disk(before.relative_path):
            raise ServiceError("The earlier picture's file is no longer on the disk, so there is nothing to go back to.")
        state = self._queue.state_of([artwork_id]).get(artwork_id)
        if state is not None and state.phase is AcquisitionPhase.FETCHING:
            raise ServiceError("Its picture is being fetched now. Try again in a moment.")
        self._catalogue.exchange_original(artwork_id)
        self._queue.prepare_again(artwork_id)
        with self._lock:
            search = self._searches.get(artwork_id)
            if search is not None:
                search.taken = None
        log.info(
            "went back to the image %s held before",
            artwork_id,
            extra={"event": "better_scans.gone_back", "artwork_id": artwork_id},
        )
        return self.of(artwork_id)

    def picture(self, artwork_id: str, key: str, *, enlarged: bool = False) -> RenderedPreview | None:
        """The preview of a scan this work's last search found, or `None` for any other key; never by an address."""
        with self._lock:
            search = self._searches.get(artwork_id)
            found = () if search is None else search.found
        scan = next((each for each in found if each.key == key), None)
        if scan is None:
            return None
        path = self._preview(scan.judged, max_edge=ENLARGED_MAX_EDGE_PX if enlarged else BROWSER_MAX_EDGE_PX)
        rendered = None if path is None else kept_preview(path)
        if rendered is None:
            raise ServiceError("The picture this source gave could not be read. Look again later.")
        return rendered

    # -- the search ------------------------------------------------------------------------

    def _start(self) -> None:
        try:
            self._spawn(self._work)
        except Exception:  # prawduct:allow prawduct/broad-except -- an unstarted thread must not leave works looking for ever
            log.exception("could not start a thread to look for better scans", extra={"event": "better_scans.broke"})
            with self._lock:
                self._searching -= 1
                stranded = list(self._waiting) if self._searching == 0 else []
                for search in stranded:
                    _broke(search)
                self._waiting = deque(each for each in self._waiting if each not in stranded)

    def _work(self) -> None:
        """Search for each waiting work in turn, until none waits."""
        while True:
            with self._lock:
                if not self._waiting:
                    self._searching -= 1
                    return
                search = self._waiting.popleft()
            try:
                self._search(search)
            except Exception:  # prawduct:allow prawduct/broad-except -- one work's fault must not end the search for the rest
                log.exception(
                    "looking for a better scan of %s met an error nothing expected",
                    search.artwork_id,
                    extra={"event": "better_scans.broke", "artwork_id": search.artwork_id},
                )
                with self._lock:
                    _broke(search)

    def _search(self, search: _Search) -> None:
        artwork = self._catalogue.get_artwork(search.artwork_id).artwork
        held = self._catalogue.get_original(search.artwork_id)
        qid = artwork.wikidata_qid
        if qid is None or held is None:
            # Changed since it was asked for; `of` says why, from what the catalogue holds.
            self._finish(search, state=SearchState.LOOKED)
            return
        view = self._look.look(qid, hold=self._search_seconds, held_too=True)
        if view.state not in {LookState.ASKING, LookState.ANSWERED}:
            self._finish(search, state=SearchState.CANNOT, note=view.note)
            return
        with look_context(qid):
            found, left_out = self._compared(view, held, qid=qid)
        silent = tuple(
            source.provider for source in view.sources if source.state in {SourceState.ASKING, SourceState.UNREACHABLE}
        )
        self._finish(search, state=SearchState.LOOKED, found=found, left_out=left_out, silent=silent)
        log.info(
            "looked for a better scan of %s: %d found",
            search.artwork_id,
            len(found),
            extra={
                "event": "better_scans.looked",
                "artwork_id": search.artwork_id,
                "found": len(found),
                "left_out": left_out,
                "silent": list(silent),
            },
        )

    def _compared(self, view: LookView, held: Original, *, qid: str) -> tuple[tuple[BetterScan, ...], int]:
        """The finds that better the image held and may show it, best first, and how many bigger ones were left out."""
        bigger = [picture for picture in view.pictures if self._betters(picture.judged, held)]
        if not bigger:
            return (), 0
        known = self._works.known(qid).known
        work = Pictured(
            glance=glance(self._art_root / held.relative_path),
            shape=None,
            in_the_round=known is not None and known.form is WorkForm.OBJECT,
        )
        scans = [scan for picture in bigger if (scan := self._scan(picture, work)) is not None]
        # The look's own order stands among those alike, which is a Get's.
        scans.sort(key=lambda scan: (likeness_rank(shows_picture=scan.same_picture), not scan.museums_own))
        return tuple(scans), len(bigger) - len(scans)

    def _scan(self, picture: LookPicture, work: Pictured) -> BetterScan | None:
        """A bigger find as something that can be taken, or `None` where it shows another picture or cannot be looked at."""
        path = None if picture.key is None else self._preview(picture.judged, max_edge=TIERS[0])
        if picture.key is None or path is None:
            return None
        seen = glance(path)
        said = None if seen is None else compare(seen, work)
        log.info(
            "a scan was compared with the image held",
            extra={
                "event": "better_scans.compared",
                "image_url": picture.judged.found.url,
                "same_picture": None if said is None else said.shows,
                "reason": None if said is None else said.why,
                "alike": None if said is None or said.laid is None else round(said.laid.alike, 3),
            },
        )
        if said is not None and said.shows is False:
            return None
        width, height = self._held_at(picture.judged)
        return BetterScan(
            key=picture.key, judged=picture.judged, width=width, height=height, same_picture=None if said is None else said.shows
        )

    def _held_at(self, judged: JudgedImage) -> tuple[int, int]:
        """The size this scan would be held at, so what is offered is what comes."""
        found = judged.found
        offered = (found.estimated_width or 0, found.estimated_height or 0)
        return size_held(offered, found.acquisition_method, ceiling=self._max_side)

    def _betters(self, judged: JudgedImage, held: Original) -> bool:
        """Whether this scan would better the image held: a fifth longer, as far as a wall is ever given it.

        The very address the image came from is not asked again when this
        release fetched it whole: what it serves is what is held. One the 2024
        library recorded is, since that fetch may have asked for less.
        """
        found = judged.found
        claimed = min(max(self._held_at(judged)), PRESENTATION_MASTER_LONG_EDGE_PX)
        if claimed < WORTH_TAKING * max(held.width, held.height):
            return False
        if held.fetch_status is not FetchStatus.OK:
            return True
        return found.url != next(
            (source.url for source in self._catalogue.list_sources(held.artwork_id) if source.id == held.source_id), None
        )

    # -- what the rest reads ----------------------------------------------------------------

    def _as_it_stands(self, scan: BetterScan, search: _Search) -> BetterScan:
        """The scan with what became of it, read from the queue and its source rather than remembered."""
        taken = search.taken
        if taken is None or taken.key != scan.key:
            return scan
        state = self._queue.state_of([search.artwork_id]).get(search.artwork_id)
        if state is not None:
            gave_up = state.phase is AcquisitionPhase.GAVE_UP
            return replace(scan, progress=ScanProgress.FAILED if gave_up else ScanProgress.COMING, detail=state.detail)
        source = next((each for each in self._catalogue.list_sources(search.artwork_id) if each.id == taken.source_id), None)
        if source is None or source.last_fetched_at is None or source.last_fetched_at < taken.at:
            return scan
        # The queue owes the work nothing and the image held is still smaller: what came was refused, or nothing did.
        failed = source.last_fetch_status is FetchStatus.FAILED
        return replace(scan, progress=ScanProgress.FAILED if failed else ScanProgress.NOT_BETTER)

    def _as_held(self, artwork_id: str) -> tuple[Artwork, Original | None]:
        return self._catalogue.get_artwork(artwork_id).artwork, self._catalogue.get_original(artwork_id)

    def _cannot(self, artwork: Artwork, held: Original | None) -> str | None:
        """Why no better scan of this work can be looked for, or `None` when one can."""
        if artwork.status is not ArtworkStatus.ACCEPTED:
            return "Archived. Restore to look for a better scan."
        if held is None or not self._on_disk(held.relative_path):
            return "No picture here yet to compare a better one with."
        if artwork.wikidata_qid is None:
            return "Not matched to Wikidata, so the museums cannot be asked. Match on Wikidata, then look again."
        return None

    def _source_for(self, artwork_id: str, scan: BetterScan) -> str:
        """The work's source for this scan: the one it has at that address, or a new one."""
        found = scan.judged.found
        for source in self._catalogue.list_sources(artwork_id):
            if source.url == found.url:
                return source.id
        return self._catalogue.add_source(
            artwork_id=artwork_id,
            url=found.url,
            provider=found.provider,
            source_class=found.source_class,
            acquisition_method=found.acquisition_method,
            rights_status=RightsStatus.UNKNOWN if found.rights_status is None else found.rights_status,
            confidence=scan.judged.confidence,
            selection_rationale=scan.judged.rationale,
        ).id

    def _preview(self, judged: JudgedImage, *, max_edge: int) -> Path | None:
        """The kept preview of a find, fetched once if it is not kept yet; `None` when none can be had."""
        found = judged.found
        stored = None if found.preview_url is None else self._pictures.keep(found.provider, found.url, found.preview_url)
        return None if stored is None else self._pictures.find(stored, max_edge=max_edge)

    def _on_disk(self, relative_path: str) -> bool:
        return (self._art_root / relative_path).is_file()

    def _finish(
        self,
        search: _Search,
        *,
        state: SearchState,
        note: str | None = None,
        found: tuple[BetterScan, ...] = (),
        left_out: int = 0,
        silent: tuple[str, ...] = (),
    ) -> None:
        with self._lock:
            search.state, search.note, search.found = state, note, found
            search.left_out, search.silent, search.looked_at = left_out, silent, self._now()

    def _forget_the_oldest(self) -> None:
        """Keep at most `MAX_SEARCHES`, dropping the least recently asked for that is finished. Holds `_lock`."""
        over = len(self._searches) - MAX_SEARCHES
        for artwork_id in [each for each, search in self._searches.items() if search.state is not SearchState.LOOKING][
            : max(0, over)
        ]:
            del self._searches[artwork_id]


def _broke(search: _Search) -> None:
    search.state = SearchState.BROKE
    search.note = "The search met an error and stopped. Look again."


def _named(artwork_ids: Sequence[str]) -> list[str]:
    """The works a request names, once each, refusing none and too many."""
    wanted = list(dict.fromkeys(artwork_ids))
    if not wanted:
        raise ServiceError("Name at least one work.")
    if len(wanted) > MAX_WORKS_ASKED:
        raise ServiceError(f"At most {MAX_WORKS_ASKED} works can be named at once, and {len(wanted)} were.")
    return wanted
