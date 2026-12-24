"""Whether the scans a search finds show the picture the work's page showed.

A Get, a look and the pass over works already kept all ask here, so none of them can
judge a scan apart from the others. What is compared, and how, is `likeness.py`; this
finds the two pictures.

**The picture the page showed is the one Wikidata names for the work**, read as the
small copy a page's wall is coloured from, so it is fetched once for both
(`small_copies.py`). **The scan is the
preview already kept for review**, so comparing one asks nothing of its museum.

**What cannot be compared is not a match, and says so by answering nothing.** Wikidata
names no picture, Commons does not answer, a preview would not come: each leaves the
question open, for a person to settle by eye.
"""

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Final

from arrt import clock as ambient
from arrt.library.forms import WorkForm
from arrt.library.registry import RegistryUnavailable, RegistryWork
from arrt.library.registry.pictures import SmallPictures
from arrt.library.services.likeness import Glance, Pictured, glance, pictured, shows
from arrt.library.services.pictures import TIERS, PictureStore
from arrt.library.services.registry_works import RegistryWorkService

log = logging.getLogger(__name__)

#: The most works whose picture is kept ready in memory, as the 37 kB it is compared by.
REMEMBERED: Final[int] = 64

#: How long Commons is left alone about a picture it would not give: long enough that a
#: look's several sources do not each wait on it, short enough that the next Keep asks.
REFUSED_FOR: Final[timedelta] = timedelta(minutes=1)


class PictureWitness:
    """Say of a scan whether it shows the picture a work's page showed."""

    def __init__(
        self,
        works: RegistryWorkService,
        small: SmallPictures | None,
        pictures: PictureStore,
        *,
        now: Callable[[], datetime] = ambient.now,
    ) -> None:
        self._works = works
        self._small = small
        self._pictures = pictures
        self._now = now
        #: Held across the fetch, so that a look's sources, which answer together, wait
        #: for one reading of the picture rather than each making their own.
        self._reading = threading.Lock()
        self._read: OrderedDict[str, Glance] = OrderedDict()
        self._refused: dict[str, datetime] = {}

    def of(self, qid: str | None) -> Pictured | None:
        """The work as its page showed it, or `None` where nothing is known to compare a scan with."""
        if qid is None or self._small is None:
            return None
        work = self._works.known(qid).known
        if work is None:
            return None
        in_the_round = work.form is WorkForm.OBJECT
        seen = pictured(
            self._glance(work, self._small), height_cm=work.height_cm, width_cm=work.width_cm, in_the_round=in_the_round
        )
        return seen if seen.glance is not None or seen.shape is not None else None

    def shows(self, work: Pictured | None, *, stored: str | None) -> bool | None:
        """Whether the scan whose preview is kept at `stored` shows the work's picture, or `None` when nobody can say."""
        if work is None or stored is None:
            return None
        path = self._pictures.find(stored, max_edge=TIERS[0])
        return None if path is None else self.shows_file(work, path)

    def shows_file(self, work: Pictured, path: Path) -> bool | None:
        """`shows`, of a picture already on disk."""
        return shows(glance(path), work)

    def _glance(self, work: RegistryWork, small: SmallPictures) -> Glance | None:
        """The work's picture as Commons draws it small, or `None` when there is none to be had this time."""
        image = work.image
        if image is None:
            return None
        with self._reading:
            kept = self._read.get(image)
            if kept is not None:
                self._read.move_to_end(image)
                return kept
            refused = self._refused.get(image)
            if refused is not None and self._now() - refused < REFUSED_FOR:
                return None
            self._refused = {file: at for file, at in self._refused.items() if self._now() - at < REFUSED_FOR}
            try:
                copy = small.small_copy(image)
            except RegistryUnavailable as exc:
                log.warning(
                    "could not read a work's picture to compare its scans with: %s",
                    exc,
                    extra={"event": "likeness.no_reference", "qid": work.qid},
                )
                copy = None
            seen = None if copy is None else glance(copy)
            if seen is None:
                self._refused[image] = self._now()
                return None
            self._read[image] = seen
            while len(self._read) > REMEMBERED:
                self._read.popitem(last=False)
            return seen
