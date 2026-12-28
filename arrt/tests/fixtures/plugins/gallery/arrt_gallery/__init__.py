"""Two source plugins for a gallery's artist page, for the tests of an artist at a gallery.

Written against `arrt.library.sources` alone, as a plugin from outside this
repository is. Neither touches the network: each reads `works.html`, a page in
the shape `procurement-corpus.md` § Run 6 records for an Artlogic works listing
(one `li` a work, with `data-width` and `data-height`, a link to the work's own
page, the image, and a caption giving the artist, title and year), with a
cookie banner above it, which is all a search's excerpt of such a page carried.
The artist and the gallery are invented; `gallery.example.org` is a reserved
name.

- `gallery` (1.10) lists the page's works (`list_works`), finds a work on the
  page when a run's pages include it (`find_images`), and reads its pages.
- `unlisting` (1.9) claims its own host's pages and finds works on them, and has
  no `list_works`: a plugin written before 1.10, which loads and is never asked.

`CONTROL` is what the test reads back and steers.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path
from typing import Final
from urllib.parse import urljoin, urlsplit

from arrt.library.sources import (
    AcquisitionMethod,
    FetchLocator,
    FoundImage,
    ImageQuery,
    ImageSearchFailure,
    RightsStatus,
    SourceClass,
    SourceContext,
    SourceParts,
    SourcePlugin,
)

GALLERY_HOST: Final = "gallery.example.org"
UNLISTING_HOST: Final = "unlisting.example.org"
#: The artist page `works.html` is, on each plugin's host.
ARTIST_PATH: Final = "/artists/7-iris-fennimore/works/"
GALLERY_PAGE: Final = f"https://{GALLERY_HOST}{ARTIST_PATH}"
UNLISTING_PAGE: Final = f"https://{UNLISTING_HOST}{ARTIST_PATH}"
ARTIST: Final = "Iris Fennimore"

PAGE: Final = (Path(__file__).parent / "works.html").read_text(encoding="utf-8")

_ITEM = re.compile(
    r'<li class="item" data-width="(?P<width>\d+)" data-height="(?P<height>\d+)">\s*'
    r'<a href="(?P<href>[^"]+)"><img src="(?P<img>[^"]+)"[^>]*></a>\s*'
    r'<div class="caption"><span class="artist">(?P<artist>[^<]+)</span>, <span class="title">(?P<title>[^<]+)</span>',
)


@dataclass
class Control:
    """What the test steers, and what it reads back."""

    #: Each `list_works` call `gallery` was asked, as (page, artist).
    listed: list[tuple[str, str]] = field(default_factory=list)
    #: Each title `find_images` was asked about, by plugin.
    found: dict[str, list[str]] = field(default_factory=dict)
    #: When set, `gallery`'s `list_works` raises this instead of answering.
    list_fails: Exception | None = None


CONTROL: Final = Control()


@dataclass(frozen=True, slots=True)
class _Item:
    url: str
    image: str
    title: str
    artist: str
    width: int
    height: int


def _items(page: str) -> tuple[_Item, ...]:
    """The works the page lists, in its order."""
    return tuple(
        _Item(
            url=urljoin(page, match["href"]),
            image=unescape(match["img"]).split("?", 1)[0],
            title=unescape(match["title"]).strip(),
            artist=unescape(match["artist"]).strip(),
            width=int(match["width"]),
            height=int(match["height"]),
        )
        for match in _ITEM.finditer(PAGE)
    )


def _image(provider: str, item: _Item) -> FoundImage:
    return FoundImage(
        url=item.url,
        provider=provider,
        source_class=SourceClass.CONTEMPORARY_WEB,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP,
        title=item.title,
        artist=item.artist,
        preview_url=f"{item.image}?w=800",
        estimated_width=item.width,
        estimated_height=item.height,
        rights_status=RightsStatus.IN_COPYRIGHT,
    )


def _is_artist_page(url: str, host: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.hostname == host and parts.path == ARTIST_PATH


def _claims(host: str) -> Callable[[str], bool]:
    def claims(url: str) -> bool:
        try:
            return (urlsplit(url).hostname or "") == host
        except ValueError:
            return False

    return claims


class _Finder:
    """Finds a work on the artist page when a run's pages include it."""

    def __init__(self, provider: str, host: str) -> None:
        self._provider = provider
        self._host = host

    @property
    def provider(self) -> str:
        return self._provider

    def find_images(self, query: ImageQuery) -> Sequence[FoundImage]:
        CONTROL.found.setdefault(self._provider, []).append(query.title)
        return [
            _image(self._provider, item)
            for page in query.pages
            if _is_artist_page(page, self._host)
            for item in _items(page)
            if item.title == query.title
        ]

    def fetch_preview(self, url: str) -> bytes | None:
        return None


class GalleryFinder(_Finder):
    """`gallery`'s finder: it also lists the page's works for an artist (1.10)."""

    def list_works(self, page: str, artist: str) -> Sequence[FoundImage]:
        CONTROL.listed.append((page, artist))
        if CONTROL.list_fails is not None:
            raise CONTROL.list_fails
        if not _is_artist_page(page, GALLERY_HOST):
            message = f"{page} is not an artist's works page"
            raise ImageSearchFailure(message)
        wanted = artist.casefold()
        return [_image("gallery", item) for item in _items(page) if item.artist.casefold() == wanted]


class _Reader:
    def read(self, url: str) -> FetchLocator:
        return FetchLocator.direct(url)


def _gallery(context: SourceContext) -> SourceParts:
    return SourceParts(finder=GalleryFinder("gallery", GALLERY_HOST), reader=_Reader())


def _unlisting(context: SourceContext) -> SourceParts:
    return SourceParts(finder=_Finder("unlisting", UNLISTING_HOST), reader=_Reader())


GALLERY: Final = SourcePlugin(api_major=1, api_minor=10, create=_gallery, claims=_claims(GALLERY_HOST), museum="Example Gallery")
UNLISTING: Final = SourcePlugin(
    api_major=1, api_minor=9, create=_unlisting, claims=_claims(UNLISTING_HOST), museum="Unlisting Gallery"
)
