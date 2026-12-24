"""One small copy of a Commons picture, for reading its colours.

It is kept, as every picture fetched from outside is, by what stands in front of this
(`library/services/small_copies.py`), so one is fetched once.

The registry names a work's picture as a `Special:FilePath` URL, which answers with
a redirect: twice today, once inside Commons and once to the host that serves the
drawn copy. A browser may show the picture and may not read it, because that
redirect carries no CORS header, so the server reads it.

**Every address is checked before it is asked.** The first is built from a file
name this server read off the registry, and each one after it is the one Commons
answered with; only `https` on Wikimedia's own hosts is followed, and only a few
times. **What comes back is bounded**: its type must be a picture's, its bytes are
counted as they arrive and refused past `MAX_BYTES`, and the whole of it, redirects
included, has `TIMEOUT_SECONDS`.
"""

import time
from typing import Final, Protocol

import httpx

from arrt.library.registry import RASTER_TYPES, CommonsFile, RegistryUnavailable

#: The width of the copy asked for: one Commons draws anyway, for its own pages, so
#: asking costs it nothing new. About 45 kB for a painting.
SMALL_WIDTH: Final[int] = 330

#: The most a copy that size may weigh: over twenty times a painting's.
MAX_BYTES: Final[int] = 1024 * 1024

#: The longest the whole of it may take.
TIMEOUT_SECONDS: Final[float] = 10.0

#: The most redirects followed: one more than Commons answered with on 2026-12-24.
_MAX_REDIRECTS: Final[int] = 3

_FILE_PATH: Final[str] = "https://commons.wikimedia.org/wiki/Special:FilePath/"

#: Where Commons serves a file as it was given.
_FILE_HOST: Final[str] = "upload.wikimedia.org"

#: Commons itself, and the two hosts that serve its files and their drawn copies.
_HOSTS: Final[frozenset[str]] = frozenset({"commons.wikimedia.org", _FILE_HOST, "thumb.wikimedia.org"})

#: What a drawn copy is served as. A file narrower than the copy comes as it is.
_PICTURE_TYPES: Final[frozenset[str]] = RASTER_TYPES | {"image/gif"}


def small_copy_address(image: CommonsFile) -> str:
    """Where the small copy of this file is asked for, which is also what it is kept under."""
    return str(httpx.URL(image).copy_with(params={"width": str(SMALL_WIDTH)}))


def is_file(address: str, image: CommonsFile) -> bool:
    """Whether `address` is where Commons serves this very file, whole, and not a copy it draws of it."""
    served = httpx.URL(address)
    return served.host == _FILE_HOST and "/thumb/" not in served.path and _named(served) == _named(httpx.URL(image))


def _named(address: httpx.URL) -> str:
    """The file's name at the end of an address, which one writes with spaces and another with underscores."""
    return address.path.rpartition("/")[2].replace("_", " ")


class SmallPictures(Protocol):
    """Where a small copy of a registry work's picture is read."""

    def small_copy(self, image: CommonsFile) -> bytes | None:
        """The picture's bytes at about `SMALL_WIDTH`, or None when what is there is no picture, or too large a one.

        Raises `RegistryUnavailable` when it could not be had this time, a file
        Commons does not have included: it can be uploaded.
        """
        ...


class CommonsPictures:
    """The `SmallPictures` over Wikimedia Commons."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "image/*"},
            transport=transport,
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
        )

    def small_copy(self, image: CommonsFile) -> bytes | None:
        if not image.startswith(_FILE_PATH):
            raise ValueError(f"{image!r} is not a Commons file path.")
        by = time.monotonic() + TIMEOUT_SECONDS
        address = httpx.URL(small_copy_address(image))
        try:
            for _ in range(_MAX_REDIRECTS + 1):
                if not _is_commons(address):
                    raise RegistryUnavailable(
                        f"Commons sent a picture's reader to {address.host}, which is not one of its hosts."
                    )
                with self._http.stream("GET", address) as response:
                    if response.next_request is None:
                        return _read(response, by=by)
                    address = response.next_request.url
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise RegistryUnavailable(f"Commons could not be reached for a picture: {exc}") from exc
        raise RegistryUnavailable(f"Commons redirected a picture's reader more than {_MAX_REDIRECTS} times.")

    def close(self) -> None:
        self._http.close()


def _is_commons(address: httpx.URL) -> bool:
    return address.scheme == "https" and address.host in _HOSTS and address.port is None and not address.userinfo


def _read(response: httpx.Response, *, by: float) -> bytes | None:
    if response.status_code != httpx.codes.OK:
        raise RegistryUnavailable(f"Commons answered HTTP {response.status_code} for a picture.")
    if response.headers.get("content-type", "").partition(";")[0].strip().lower() not in _PICTURE_TYPES:
        return None
    body = bytearray()
    for chunk in response.iter_bytes():
        body += chunk
        if len(body) > MAX_BYTES:
            return None
        if time.monotonic() > by:
            raise RegistryUnavailable(f"A picture from Commons took longer than {TIMEOUT_SECONDS:g} seconds.")
    return bytes(body)
