"""Reading: from a URL a plugin recognises to how its image is fetched.

A finder answers "where is an image of this work"; a reader answers "given this
page, how are its pixels got". They depend on different things, the holder and the
protocol, which is why a plugin may provide either (`source-plugins.md` § Finding
and reading are different jobs). Arrt does the fetching itself, through its own
address checks and size bounds, so a reader says *how* and never fetches the image.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable

#: The headers a locator may carry: `From`, or a holder's own `…-User-Agent` (the Art
#: Institute's `AIC-User-Agent`). They say who is calling, which is all they are for,
#: so no credential or transport header can be one: the binary is handed its headers as
#: arguments, which any process on the machine can read.
_IDENTIFYING: Final[re.Pattern[str]] = re.compile(r"from|[a-z0-9]+(?:-[a-z0-9]+)*-user-agent", re.IGNORECASE)

#: What such a header may say: printable ASCII, so that a value cannot end its own
#: line and begin another header.
_HEADER_VALUE: Final[re.Pattern[str]] = re.compile(r"[ -~]+")


class LocatorKind(StrEnum):
    """How Arrt is to fetch what a reader found."""

    #: An image URL, fetched over HTTP.
    DIRECT = "direct"
    #: A URL `dezoomify-rs` reads: a IIIF `info.json`, a Google Arts & Culture
    #: page, or another format it supports. With `jpeg`, an image service's base URI.
    TILES = "tiles"
    #: The page is the one the reader expected, and it shows no image. Not the
    #: same as could-not-be-asked: the holder answered, and said there is nothing.
    NONE = "none"


@dataclass(frozen=True, slots=True)
class JpegTiles:
    """A IIIF image's tiles, described so that they are asked for as JPEG (1.8).

    For a holder whose image service says it serves PNG and refuses it.
    `dezoomify-rs` asks for PNG wherever an `info.json`, or the compliance level
    it names, allows it, and has no option that says otherwise, so such a
    holder's tiles are described to it here instead of by the holder.

    **Sizes only, and no address.** The tiles are asked for under the locator's
    own URL, which is the one Arrt checks before it fetches.
    """

    #: The original's size, in pixels.
    width: int
    height: int
    #: One tile's size, in pixels.
    tile_width: int
    tile_height: int
    #: How many times smaller than the original each zoom level is.
    scale_factors: tuple[int, ...]

    def __post_init__(self) -> None:
        sizes = (self.width, self.height, self.tile_width, self.tile_height, *self.scale_factors)
        if not self.scale_factors or not all(type(size) is int and size > 0 for size in sizes):
            raise ValueError("JPEG tiles are described in whole numbers above zero, with at least one scale factor.")


@dataclass(frozen=True, slots=True)
class FetchLocator:
    """A reader's answer: what to fetch, and how; or why there is nothing to fetch."""

    kind: LocatorKind
    #: The address to fetch. Set for `DIRECT` and `TILES`, never for `NONE`.
    url: str | None = None
    #: Why a `NONE` page shows no image, in the holder's terms.
    reason: str | None = None
    #: The tiles, for a `TILES` image service whose tiles are to be asked for as
    #: JPEG (1.8): `url` is then the service's base URI. None leaves the choice to
    #: `dezoomify-rs`, which is right for every holder that serves what it declares.
    jpeg: JpegTiles | None = None
    #: Headers sent with each request for a `TILES` image (1.8), as name and value:
    #: how a holder asks to be told who is calling, where it has a header of its own
    #: for that. Only such a header is taken (`_IDENTIFYING`).
    headers: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if (self.kind is LocatorKind.NONE) != (self.url is None):
            raise ValueError("A locator carries a URL to fetch exactly when it is not NONE.")
        if self.kind is LocatorKind.NONE and not self.reason:
            raise ValueError("A NONE locator says why the page shows no image.")
        if self.jpeg is not None and (self.kind is not LocatorKind.TILES or not isinstance(self.jpeg, JpegTiles)):
            raise ValueError("Only a TILES locator describes JPEG tiles, and it describes them with JpegTiles.")
        if self.headers and self.kind is not LocatorKind.TILES:
            raise ValueError("Only a TILES locator carries headers.")
        if self.jpeg is not None and (self.url or "").endswith(("/info.json", "/")):
            raise ValueError("A locator that describes JPEG tiles gives the image service's base URI, not its info.json.")
        for name, value in self.headers:
            if not _IDENTIFYING.fullmatch(name):
                raise ValueError(f"A locator carries only headers that say who is calling: {name!r} is not one.")
            if not _HEADER_VALUE.fullmatch(value):
                raise ValueError(f"A locator's header is one line of printable ASCII: {name}'s is not.")

    @classmethod
    def direct(cls, url: str) -> FetchLocator:
        return cls(LocatorKind.DIRECT, url=url)

    @classmethod
    def tiles(cls, url: str, *, jpeg: JpegTiles | None = None, headers: tuple[tuple[str, str], ...] = ()) -> FetchLocator:
        return cls(LocatorKind.TILES, url=url, jpeg=jpeg, headers=headers)

    @classmethod
    def none(cls, reason: str) -> FetchLocator:
        return cls(LocatorKind.NONE, reason=reason)


@runtime_checkable
class Reader(Protocol):
    """A plugin's reader: the URLs its plugin claims, turned into something Arrt can fetch.

    Which URLs those are is declared on the plugin (`SourcePlugin.claims`), not
    here, because Arrt needs to know which plugin a URL needs even when that
    plugin is not loaded: an Art Institute source with no `ARTIC_USER_AGENT` set
    is a fault in this deployment, and saying so means naming the plugin.
    """

    def read(self, url: str) -> FetchLocator:
        """How the image at a claimed URL is fetched.

        Raises `ImageSearchFailure` when the holder could not be asked, or answered
        with something other than the page expected (a page saying "this site is
        unavailable" is that, never "no image"), and `LinkGone` (1.6) when the
        holder says the page is not there: a 404 or 410, or its own "no such
        object". May do I/O; it is called once per acquisition, not to decide
        whether the URL is this plugin's.
        """
