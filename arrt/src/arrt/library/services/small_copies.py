"""The small copies of the registry's pictures, fetched once and then kept.

A page's wall is coloured from one, and a scan is compared with one. Both ask here, so a
picture is fetched from Commons once whoever wants it first, and goes where every picture
fetched from outside goes: into the picture store, for good.

**Once, too, when both ask at the same moment**, as the page of a work not held does: it
asks for its mat and for its look side by side. Whoever asks first fetches, whoever asks
meanwhile waits for that and is told the same, a failure included, and nobody waits on
another picture. A failure is not kept, so the next to ask fetches again.

**It answers as Commons does** (`registry.pictures.SmallPictures`), so nothing that reads
a copy knows whether it was fetched or found.

**What is no picture, or is small to fetch and vast to open, is None and is not kept.**
Keeping a file opens it, so that is settled first, from its header alone, for everybody
who would go on to open it.
"""

import logging
import threading
from concurrent.futures import Future
from io import BytesIO
from typing import Final

from PIL import Image

from arrt.library.registry import CommonsFile
from arrt.library.registry.pictures import SMALL_WIDTH, SmallPictures, small_copy_address
from arrt.library.services.imaging import UNREADABLE
from arrt.library.services.pictures import PictureRefused, PictureStore

log = logging.getLogger(__name__)

#: Whose picture it is, in the store: the source a scan from Commons is recorded under.
_COMMONS: Final[str] = "commons"

#: The most pixels a copy may open to: a hundred times what one 330 wide has, and few
#: enough that a file made to swell in memory cannot fill it.
MAX_PIXELS: Final[int] = 16_000_000


class KeptSmallPictures:
    """`SmallPictures` that asks Commons for each copy once, and keeps it."""

    def __init__(self, commons: SmallPictures, store: PictureStore) -> None:
        self._commons = commons
        self._store = store
        #: What each fetch under way will answer, by the address it is of. The lock is
        #: held to read and change this alone, never while anything is fetched.
        self._coming: dict[str, Future[bytes | None]] = {}
        self._lock = threading.Lock()

    def small_copy(self, image: CommonsFile) -> bytes | None:
        """One small copy of the picture, or None where the file is no picture that can be opened here.

        Raises:
            RegistryUnavailable: it is not held, and Commons did not answer.
        """
        address = small_copy_address(image)
        held = self._held(address)
        if held is not None:
            return held
        with self._lock:
            coming = self._coming.get(address)
            if coming is None:
                mine = self._coming[address] = Future[bytes | None]()
        if coming is not None:
            return coming.result()
        try:
            # Looked for again: a fetch that ended since the look above has kept it.
            copy = self._held(address) or self._fetched(image, address)
        except BaseException as exc:  # prawduct:allow prawduct/broad-except -- told to whoever waits, and raised
            self._forget(address)
            mine.set_exception(exc)
            raise
        self._forget(address)
        mine.set_result(copy)
        return copy

    def _forget(self, address: str) -> None:
        with self._lock:
            del self._coming[address]

    def _fetched(self, image: CommonsFile, address: str) -> bytes | None:
        copy = self._commons.small_copy(image)
        if copy is None or not _can_be_opened(copy):
            return None
        try:
            self._store.put(_COMMONS, address, copy)
        except PictureRefused:
            return None
        except OSError as exc:
            # A disk that refuses costs the next asker a fetch, and this one nothing.
            log.warning("A picture could not be kept: %s", exc, extra={"event": "picture.unwritable", "image_url": address})
        return copy

    def _held(self, address: str) -> bytes | None:
        try:
            path = self._store.find_for(_COMMONS, address, max_edge=SMALL_WIDTH)
            return None if path is None else path.read_bytes()
        except OSError as exc:
            log.warning("A kept picture could not be read: %s", exc, extra={"event": "picture.unreadable", "image_url": address})
            return None


def _can_be_opened(copy: bytes) -> bool:
    try:
        with Image.open(BytesIO(copy)) as image:
            return image.width * image.height <= MAX_PIXELS
    except UNREADABLE:
        return False
