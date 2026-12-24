"""Looking over the scans a Keep took before scans were compared with the picture that was pressed.

Those Keeps went by a scan's record alone, and some hang a detail, a book's cover or a
photograph of the room as the work (`likeness.py`). This compares each once, as a Keep
now does before it takes one, and where the scan seems another picture it puts the
question to the person: on Today, and on the work's page beside its other scans.

**It asks, and changes nothing.** The picture stays where it hangs until the person takes
another of the scans, or says that this is the right one, and is not asked about again.

**A scan somebody chose is never asked about.** Accepting a work in New arrivals is
choosing its scan with one's own eyes, so that acceptance closes the question before it
is put (`DiscoveryService.set_verdict`).

**What a scan shows is written on it as it is compared**, which is what makes this once.
Only a scan that could not be compared is tried again the next day: it is a small copy
from Commons and nothing else, one work at a time.
"""

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Final

from arrt import periodic
from arrt.counting import counted
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.discovery import DiscoveryService
from arrt.library.services.witness import PictureWitness
from arrt.persistence.discovery import DiscoveryStore
from arrt.persistence.discovery_records import CandidateImage, CandidateWork, ScanQuestion
from arrt.persistence.records import ArtworkStatus
from arrt.services.errors import NotFound, ServiceError
from arrt.services.store import store_write

log = logging.getLogger(__name__)

#: How long the job sleeps between passes.
INTERVAL_SECONDS: Final[float] = 86_400.0

#: How long a pass leaves Commons alone between two works it asked about.
PAUSE_SECONDS: Final[float] = 2.0

#: What the job's thread is called, and its key on the task board.
KEPT_SCANS_THREAD_NAME: Final[str] = "kept-scans"
KEPT_SCANS_TASK: Final[str] = "kept_scans"

#: How long a shutdown waits for a pass in flight, which waits on Commons at most.
_SHUTDOWN_JOIN_SECONDS: Final[float] = 5.0


@dataclass(frozen=True, slots=True)
class LookedOver:
    """What one pass found."""

    #: Works whose scan was compared, and of those the ones a person is asked about.
    compared: int = 0
    asked: int = 0
    #: Works left for the next pass, because there was nothing to compare with.
    waiting: int = 0


@dataclass(frozen=True, slots=True)
class OpenQuestion:
    """A held work whose scan seems to show something else, until a person says."""

    artwork_id: str
    title: str
    #: The candidate work whose scans there are to choose among.
    work_id: str


class KeptScans:
    """Find the works a Keep hung a doubtful scan of, and take a person's answer."""

    def __init__(
        self,
        store: DiscoveryStore,
        discovery: DiscoveryService,
        catalogue: CatalogueService,
        witness: PictureWitness,
        *,
        fetch: Callable[[str, str], object],
        pause_seconds: float = PAUSE_SECONDS,
    ) -> None:
        self._store = store
        self._discovery = discovery
        self._catalogue = catalogue
        self._witness = witness
        #: Fetches a work's picture from the source named: the acquisition queue's retry.
        self._fetch = fetch
        self._pause = pause_seconds

    def look_over(self, stop: threading.Event) -> LookedOver:
        """Compare the scan of every work a Keep accepted that nothing has compared yet."""
        compared = asked = waiting = 0
        for work in self._store.list_kept_works_with_a_doubtful_scan():
            if stop.is_set():
                break
            images = self._store.list_candidate_images(work.id)
            held = self._held(work, images)
            if held is None:
                continue
            shows = held.shows_picture
            if shows is None:
                shows = self._compare(work, held, images)
                stop.wait(self._pause)
                if shows is None:
                    waiting += 1
                    continue
                compared += 1
            if not shows:
                self._write(work.id, ScanQuestion.ASKED)
                asked += 1
        log.info(
            "looked over the scans already kept",
            extra={"event": "kept_scans.looked_over", "compared": compared, "asked": asked, "waiting": waiting},
        )
        return LookedOver(compared=compared, asked=asked, waiting=waiting)

    def questions(self) -> Sequence[OpenQuestion]:
        """The works to ask about: in circulation, still hung from the scan in doubt, by title."""
        found = []
        for work in self._store.list_works_with_a_scan_question():
            artwork_id = work.artwork_id
            if artwork_id is not None and self._held(work, self._store.list_candidate_images(work.id)) is not None:
                title = self._catalogue.get_artwork(artwork_id).artwork.title
                found.append(OpenQuestion(artwork_id=artwork_id, title=title, work_id=work.id))
        return tuple(found)

    def question_about(self, artwork_id: str) -> OpenQuestion | None:
        """The question there is about one held work, or `None`."""
        return next((question for question in self.questions() if question.artwork_id == artwork_id), None)

    def choose(self, artwork_id: str, candidate_image_id: str) -> None:
        """Take the person's answer: the scan in question is the right one, or another is to be fetched in its place.

        The picture on the wall stays until the other has come, and stays if it never does.
        """
        question = self.question_about(artwork_id)
        if question is None:
            raise ServiceError(f"Nothing is asked about the scan of {self._title_of(artwork_id)!r} now. Look at the work again.")
        images = self._store.list_candidate_images(question.work_id)
        chosen = next((image for image in images if image.id == candidate_image_id and image.rejected_at is None), None)
        if chosen is None:
            raise NotFound(f"No scan with id {candidate_image_id!r} can be chosen for {question.title!r}.")
        primary = self._primary_url(artwork_id)
        if chosen.url != primary:
            source = next((source for source in self._catalogue.list_sources(artwork_id) if source.url == chosen.url), None)
            if source is None:
                raise NotFound(f"{question.title!r} has no source at the address of the scan {candidate_image_id!r}.")
            self._fetch(artwork_id, source.id)
        self._write(question.work_id, ScanQuestion.ANSWERED)

    def _compare(self, work: CandidateWork, held: CandidateImage, images: Sequence[CandidateImage]) -> bool | None:
        """Compare every scan of a work with its picture, writing what each shows, and answer for the one held."""
        pictured = self._witness.of(work.wikidata_qid)
        if pictured is None:
            return None
        answer = None
        for image in images:
            shows = self._witness.shows(pictured, stored=image.preview_path)
            if shows is None:
                continue
            self._discovery.record_comparison(image.id, shows_picture=shows)
            if image.id == held.id:
                answer = shows
        return answer

    def _held(self, work: CandidateWork, images: Sequence[CandidateImage]) -> CandidateImage | None:
        """The scan a work in circulation hangs from, where that is still the one its Keep took."""
        if work.artwork_id is None:
            return None
        if self._catalogue.get_artwork(work.artwork_id).artwork.status is not ArtworkStatus.ACCEPTED:
            return None
        primary = self._primary_url(work.artwork_id)
        return next((image for image in images if image.is_selected and image.url == primary), None)

    def _primary_url(self, artwork_id: str) -> str | None:
        return next((source.url for source in self._catalogue.list_sources(artwork_id) if source.is_primary), None)

    def _title_of(self, artwork_id: str) -> str:
        return self._catalogue.get_artwork(artwork_id).artwork.title

    def _write(self, candidate_work_id: str, question: ScanQuestion) -> None:
        with self._store.transaction():
            work = self._discovery.get_candidate_work(candidate_work_id)
            store_write(self._store.update_candidate_work, replace(work, scan_question=question))


def start_kept_scans(kept: KeptScans, *, board: periodic.Board | None = None) -> Callable[[], None]:
    """Run the job on a daemon thread, returning the call that stops it."""
    return periodic.start(
        periodic.Job(
            task=KEPT_SCANS_TASK,
            title="Scans already kept",
            schedule=periodic.every(INTERVAL_SECONDS),
            thread_name=KEPT_SCANS_THREAD_NAME,
            run_pass=lambda stop: _words(kept.look_over(stop)),
            interval_seconds=INTERVAL_SECONDS,
            failed_event="kept_scans.error",
            failed_message="looking over the scans already kept failed; the next pass will try again",
            wedged_event="kept_scans.wedged",
            wedged_message="looking over the scans already kept did not stop when asked and is still running",
            join_seconds=_SHUTDOWN_JOIN_SECONDS,
        ),
        board=board,
    )


def _words(looked: LookedOver) -> str:
    said = [f"{counted(looked.compared, 'scan')} compared", f"{counted(looked.asked, 'question')} asked"]
    if looked.waiting:
        said.append(f"{counted(looked.waiting, 'work')} with nothing to compare with")
    return ", ".join(said)
