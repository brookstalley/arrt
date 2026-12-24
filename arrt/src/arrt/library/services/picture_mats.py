"""The mat for a work the library does not hold, read from the picture its page shows.

A held work's mat is chosen when it arrives and kept with it. A work met on the way
through the registry has none, and its page would stand every picture in the same
brown. So the same rule that gives a held work the mat "from the picture"
(`acquisition/mat.py`) is laid over one small copy of the registry's.

**Asked for after the picture is on the page, and never waited for**: the answer
comes within `ANSWER_WITHIN_SECONDS` or is null. A copy still on its way then is
finished and its mat kept, so the next page to show the work has it.

**One copy a picture, whatever it says.** The copy goes into the picture store, where
every picture fetched from outside is kept for good, and is read from there ever
after. The answer is kept for a week with the registry's others, and so is that there
is none, where the file is no picture or too large a one. Not being able to ask is not
kept.
"""

import logging
import time
from dataclasses import dataclass
from functools import partial
from typing import Final

from arrt.library.acquisition.mat import derived_from
from arrt.library.registry import CommonsFile, RegistryUnavailable
from arrt.library.registry.pictures import SMALL_WIDTH, SmallPictures, small_copy_address
from arrt.library.services.artists import REGISTRY_KEPT_FOR
from arrt.library.services.asking import Asker
from arrt.library.services.pictures import PictureRefused, PictureStore
from arrt.library.services.registry_works import RegistryWorkService
from arrt.library.services.remembered import REMEMBERED, checked_qid
from arrt.persistence.kept import JsonCodec, Kept, KeptAnswers

log = logging.getLogger(__name__)

#: The longest a page is kept waiting for a mat.
ANSWER_WITHIN_SECONDS: Final[float] = 6.0

#: Whose picture it is, in the store: the source a scan from Commons is recorded under.
_COMMONS: Final[str] = "commons"

#: How many copies are fetched at once, and how many more may wait their turn.
#: Someone walking quickly through Wander leaves a dozen behind them, not hundreds.
_AT_ONCE: Final[int] = 3
_WAITING: Final[int] = 9


@dataclass(frozen=True, slots=True)
class PictureMat:
    """What one picture's mat is, or that it gives none."""

    #: As `#rrggbb`.
    mat: str | None


class PictureMatService:
    """Read a registry work's mat off its picture, once."""

    def __init__(
        self,
        works: RegistryWorkService,
        pictures: SmallPictures | None,
        *,
        kept: KeptAnswers,
        store: PictureStore,
        within_seconds: float = ANSWER_WITHIN_SECONDS,
    ) -> None:
        self._works = works
        self._pictures = pictures
        self._store = store
        self._within = within_seconds
        self._kept: Kept[str, PictureMat] = kept.namespace(
            "registry.picture_mat", codec=JsonCodec(PictureMat), max_age=REGISTRY_KEPT_FOR, size=REMEMBERED
        )
        self._asker: Asker[str, str | None] = Asker(name="picture-mats", at_once=_AT_ONCE, waiting=_WAITING)

    def mat(self, qid: str) -> str | None:
        """The mat of the picture the registry has of this work, as `#rrggbb`; None where there is none to give in time."""
        checked_qid(qid)
        if self._pictures is None:
            return None
        asked = {qid: partial(self._ask, qid, self._pictures)}
        return self._asker.ask(asked, until=time.monotonic() + self._within).found.get(qid)

    def _ask(self, qid: str, pictures: SmallPictures) -> str | None:
        known = self._works.known(qid).known
        if known is None or known.image is None:
            return None
        kept = self._kept.get(known.image)
        if kept is not None:
            return kept.mat
        return self._read(known.image, pictures)

    def _read(self, image: CommonsFile, pictures: SmallPictures) -> str | None:
        address = small_copy_address(image)
        stored = self._stored(address)
        try:
            copy = pictures.small_copy(image) if stored is None else stored
        except RegistryUnavailable as exc:
            log.warning("No mat could be read off %s: %s", image, exc, extra={"event": "picture_mat.unavailable"})
            return None
        mat = None if copy is None else derived_from(copy)
        # After its colour is read, never before: that is what refuses a file which
        # is no picture, or is small to fetch and vast to open, and keeping opens it.
        if stored is None and copy is not None and mat is not None:
            self._store_it(address, copy)
        self._kept.put(image, PictureMat(mat=mat))
        return mat

    def _stored(self, address: str) -> bytes | None:
        """The copy kept from an earlier asking, or None to fetch it."""
        try:
            held = self._store.find_for(_COMMONS, address, max_edge=SMALL_WIDTH)
            return None if held is None else held.read_bytes()
        except OSError as exc:
            log.warning("A kept picture could not be read: %s", exc, extra={"event": "picture.unreadable", "image_url": address})
            return None

    def _store_it(self, address: str, copy: bytes) -> None:
        """Keep the copy. A disk that refuses costs the next asker a fetch and this one nothing."""
        try:
            self._store.put(_COMMONS, address, copy)
        except (PictureRefused, OSError) as exc:
            log.warning("A picture could not be kept: %s", exc, extra={"event": "picture.unwritable", "image_url": address})
