"""Whether the scans a search finds show the picture the work's page showed.

A Get and a look both ask here, so neither can judge a scan apart from the other. What
is compared, and how, is `likeness.py`; this finds the two pictures.

**The picture the page showed is the one Wikidata names for the work**, read as the
small copy a page's wall is coloured from, so it is fetched once for both
(`small_copies.py`). **The scan is the
preview already kept for review**, so comparing one asks nothing of its museum.

**What cannot be compared is not a match, and says so by answering nothing.** Wikidata
names no picture, Commons does not answer, a preview would not come: each leaves the
question open, for a person to settle by eye. **Which of them it was is logged**, one
`likeness.compared` a scan, with every other answer: a Keep that waits says only that it
could not be compared, and most of the causes put nothing else anywhere.
"""

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from arrt import clock as ambient
from arrt.library.forms import WorkForm
from arrt.library.registry import CommonsFile, RegistryUnavailable
from arrt.library.registry.pictures import SmallPictures
from arrt.library.services.likeness import Compared, Glance, Pictured, Why, compare, glance, pictured
from arrt.library.services.pictures import TIERS, PictureStore
from arrt.library.services.registry_works import RegistryWorkService, RegistryWorkState

log = logging.getLogger(__name__)

#: The most works whose picture is kept ready in memory, as the 37 kB it is compared by.
REMEMBERED: Final[int] = 64

#: How long Commons is left alone about a picture it would not give: long enough that a
#: look's several sources do not each wait on it, short enough that the next Keep asks.
REFUSED_FOR: Final[timedelta] = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class Pressed:
    """A work somebody asked for, by its item, and what a scan of it is compared with."""

    qid: str | None
    pictured: Pictured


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
        #: Held to read and change the two below, and never while a picture is fetched:
        #: that one picture is fetched once for all who ask is `small_copies.py`'s.
        self._lock = threading.Lock()
        self._read: OrderedDict[CommonsFile, Glance] = OrderedDict()
        self._refused: dict[CommonsFile, tuple[datetime, Why]] = {}

    def of(self, qid: str | None, *, to_judge: bool = False) -> Pressed:
        """The work as its page showed it, or why nothing is known to compare a scan with.

        `to_judge` is that a scan is about to be taken or left by the answer
        (`RegistryWorkService.known`); a look, which asks every few seconds, only tells.
        """
        if qid is None or self._small is None:
            return Pressed(qid, _nothing(Why.NO_PICTURE))
        view = self._works.known(qid, to_judge=to_judge)
        work = view.known
        if work is None:
            silent = view.state is RegistryWorkState.UNAVAILABLE
            return Pressed(qid, _nothing(Why.WIKIDATA_SILENT if silent else Why.NO_PICTURE))
        seen: Glance | Why
        if work.image is None:
            seen = Why.NO_PICTURE
        elif work.image_doubted:
            seen = Why.PICTURE_DOUBTED
        elif work.image_doubted is None:
            seen = Why.COMMONS_SILENT
        else:
            seen = self._glance(work.image, self._small, qid=qid)
        return Pressed(
            qid,
            pictured(
                seen if isinstance(seen, Glance) else None,
                height_cm=work.height_cm,
                width_cm=work.width_cm,
                in_the_round=work.form is WorkForm.OBJECT,
                without=seen if isinstance(seen, Why) else Why.NO_PICTURE,
            ),
        )

    def compare(self, work: Pressed, *, scan: str, stored: str | None, unkept: Why = Why.NO_PREVIEW) -> Compared:
        """Whether the scan at the address `scan`, whose preview is kept at `stored`, shows the work's picture.

        `unkept` is why nothing is kept, where the caller knows better than that it is not.
        """
        said = self._compared(work.pictured, stored, unkept)
        log.info(
            "a scan was compared with its work's picture",
            extra={
                "event": "likeness.compared",
                "qid": work.qid,
                "image_url": scan,
                "shows_picture": said.shows,
                "reason": said.why,
                "alike": None if said.laid is None else round(said.laid.alike, 3),
                "stretch": None if said.laid is None else round(said.laid.stretch, 3),
            },
        )
        return said

    def _compared(self, work: Pictured, stored: str | None, unkept: Why) -> Compared:
        if not work.says_something:
            return Compared(shows=None, why=work.without)
        path = None if stored is None else self._pictures.find(stored, max_edge=TIERS[0])
        if path is None:
            return Compared(shows=None, why=unkept)
        scan = glance(path)
        return Compared(shows=None, why=Why.PREVIEW_UNREADABLE) if scan is None else compare(scan, work)

    def _glance(self, image: CommonsFile, small: SmallPictures, *, qid: str) -> Glance | Why:
        """A work's picture as Commons draws it small, or why there is none to be had this time."""
        with self._lock:
            kept = self._read.get(image)
            if kept is not None:
                self._read.move_to_end(image)
                return kept
            self._refused = {file: (at, why) for file, (at, why) in self._refused.items() if self._now() - at < REFUSED_FOR}
            if image in self._refused:
                return self._refused[image][1]
        try:
            copy = small.small_copy(image)
        except RegistryUnavailable as exc:
            # Said once, by the first of those who waited on the one fetch.
            if self._refuse(image, Why.COMMONS_SILENT):
                log.warning(
                    "could not read a work's picture to compare its scans with: %s",
                    exc,
                    extra={"event": "likeness.no_reference", "qid": qid},
                )
            return Why.COMMONS_SILENT
        seen = None if copy is None else glance(copy)
        if seen is None:
            self._refuse(image, Why.PICTURE_UNREADABLE)
            return Why.PICTURE_UNREADABLE
        with self._lock:
            self._read[image] = seen
            while len(self._read) > REMEMBERED:
                self._read.popitem(last=False)
        return seen

    def _refuse(self, image: CommonsFile, why: Why) -> bool:
        """Leave Commons alone about this picture for a while; whether nobody had said so already."""
        with self._lock:
            first = image not in self._refused
            self._refused[image] = (self._now(), why)
        return first


def _nothing(why: Why) -> Pictured:
    """A work there is nothing to compare a scan with."""
    return Pictured(glance=None, shape=None, in_the_round=False, without=why)
