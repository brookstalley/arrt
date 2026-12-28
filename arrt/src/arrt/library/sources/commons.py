"""Wikimedia Commons, as one image source behind the seam, reached from a Wikidata item.

Commons answers only a query that names the work's Wikidata item, and says it
cannot answer any other (`ImageQueryUnanswerable`) rather than that it holds
nothing. It offers two kinds of file for the item, each an instance of the one
work: the item's image (P18), read through the registry, first; then each file
whose structured data says it is a digital representation of the item (P6243),
found by one search for that statement (`haswbstatement:P6243=<item>`, at most
`REPRODUCTIONS_ASKED`). A file that is both is offered once. Each passes the
same checks: a raster image, fetched at most `DOWNLOAD_WIDTH` wide, its rights
read from Commons' own flag. A framed photograph or a view of a room is offered
too, as the item's image is, because the statement says the file shows the
work. It never searches Commons by title: a title search returns photographs of
museum walls, posters and details of other works, while both kinds of file
above are tied to the item by an editor.

**What the identity check compares is Wikidata's item, not a museum record.**
Each instance carries the item's label and first creator (`from_registry`), so
the review card says what was compared rather than that a holder catalogued
it. Neither kind of file says whether it is a faithful reproduction or a photo
of a gallery: the statement marks gallery photographs as often as scans, and
Commons' PD-Art tag marks some of them too (`wikidata-findings.md` § Commons).

Every shape below was measured against the live API (`wikidata-findings.md`
§ Commons, 2026-10-02, and the search for reproductions, 2026-12-22). Three of
them decide what this module does:

**The original can be far too large to fetch.** Starry Night's original is a
44,567 x 35,291 JPEG of 696,195,208 bytes, past the acquisition path's 512 MiB
ceiling, and decoding it would need gigabytes of memory on a Pi. Commons serves a
scaled rendering of any file, so a file wider than `DOWNLOAD_WIDTH` is fetched as
that rendering and reported at the rendering's size, which is the size that will
arrive.

**Renderings come only in fixed widths, and 3840 is the widest.** A request for
any other width is answered with the next fixed width, while `thumbwidth` reports
the width asked for, so a size computed from a non-standard request is wrong. A
URL for a wider rendering is refused with HTTP 400. So both widths used here are
fixed widths, and the reported size is the one Commons returns for them.

**The metadata endpoint is one constant address, asked with no redirect
followed**, as the registry client asks Wikidata. The image URLs it returns
(`upload.wikimedia.org`, `thumb.wikimedia.org`) are fetched later by the
acquisition path's checked transport, one hop at a time, like every other source's.
"""

import logging
from collections.abc import Mapping, Sequence
from typing import Any, Final
from urllib.parse import parse_qs, unquote, urlsplit, urlunsplit

import httpx

from arrt.library.sources import (
    DEFAULT_PREVIEW_MAX_BYTES,
    AcquisitionMethod,
    Declined,
    FoundImage,
    ImageQuery,
    ImageQueryUnanswerable,
    ImageSearchFailure,
    OutgoingRequest,
    Registry,
    RegistryUnavailable,
    RightsStatus,
    SourceClass,
    SourceContext,
    SourceParts,
    SourcePlugin,
    TellFetch,
    read_preview,
    retry_after,
)

log = logging.getLogger(__name__)

#: The name these instances are recorded under.
PROVIDER: Final[str] = "commons"

#: The name a curator knows this source by, for every sentence that names it
#: (`names.museum_name`).
MUSEUM: Final[str] = "Wikimedia Commons"

API_URL: Final[str] = "https://commons.wikimedia.org/w/api.php"

#: The widest rendering Commons serves (measured: 3840 answered, 5000 and 7680
#: refused with HTTP 400). It is also the panel's width, so for today's walls a
#: wider file adds nothing a wall can show.
DOWNLOAD_WIDTH: Final[int] = 3840

#: A fixed rendering width close to the 843 px previews the Art Institute serves.
PREVIEW_WIDTH: Final[int] = 960

#: The most files the search for a work's reproductions (P6243) asks for. The
#: most measured for one work was two; a bound keeps a work that a batch upload
#: tagged hundreds of times from filling the review with near-identical files.
REPRODUCTIONS_ASKED: Final[int] = 10

#: What Commons is asked of each file: its size, address, type and rights.
_IMAGE_PROPS: Final[Mapping[str, str]] = {
    "prop": "imageinfo",
    "iiprop": "size|url|mime|extmetadata",
    "iiextmetadatafilter": "Copyrighted|LicenseShortName",
}

#: The file types the acquisition path can decode. Commons also holds SVG, PDF,
#: DjVu and video, none of which is a picture of a painting at a size.
_RASTER: Final[frozenset[str]] = frozenset({"image/jpeg", "image/png", "image/tiff", "image/webp"})

_TIMEOUT_SECONDS: Final[float] = 20.0

_FILE_PATH_PREFIX: Final[str] = "https://commons.wikimedia.org/wiki/Special:FilePath/"

#: Where Commons serves the files and renderings its API names (measured 2026-10-02):
#: a rendering on `thumb`, and on `upload` an original no wider than the width asked.
_IMAGE_HOSTS: Final[frozenset[str]] = frozenset({"upload.wikimedia.org", "thumb.wikimedia.org"})


def _client(transport: httpx.BaseTransport | None) -> httpx.Client:
    """The one client policy, on the host's transport when it hands one over (1.7)."""
    return httpx.Client(transport=transport, timeout=httpx.Timeout(_TIMEOUT_SECONDS, connect=10.0), follow_redirects=False)


class CommonsFinder:
    """The files a work's Wikidata item names as its image, or Commons says represent it, as Commons holds them."""

    def __init__(
        self,
        *,
        registry: Registry,
        user_agent: str,
        client: httpx.Client | None = None,
        preview_max_bytes: int = DEFAULT_PREVIEW_MAX_BYTES,
    ) -> None:
        self._registry = registry
        self._headers = {"User-Agent": user_agent, "Accept": "application/json"}
        self._preview_max_bytes = preview_max_bytes
        self._http = client or _client(None)

    @property
    def provider(self) -> str:
        return PROVIDER

    def find_images(self, query: ImageQuery) -> Sequence[FoundImage]:
        if query.qid is None:
            raise ImageQueryUnanswerable("Commons looks a work up by its Wikidata item, and this work has none.")
        try:
            work = self._registry.work(query.qid)
        except RegistryUnavailable as exc:
            raise ImageSearchFailure(f"Wikidata could not be asked about {query.qid}: {exc}") from exc
        if work is None:
            return ()
        offered = self._offered(self._files(work.image, query.qid), query)
        if not offered:
            return ()
        previews = self._previews([title for title, _, _ in offered], query)
        creator = work.creators[0].name if work.creators else None
        return tuple(
            FoundImage(
                url=url,
                provider=PROVIDER,
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DIRECT_HTTP,
                title=work.title,
                artist=creator,
                preview_url=_without_query(previews[title].get("thumburl")) if title in previews else None,
                estimated_width=width,
                estimated_height=height,
                rights_status=_rights(info.get("extmetadata")),
                # The title and artist are the item's: what the identity check
                # compares is Wikidata, and no museum record (phase 2's rationale).
                from_registry=True,
            )
            for title, (url, width, height), info in offered
        )

    def _files(self, image: str | None, qid: str) -> dict[str, Mapping[str, Any]]:
        """Every file offered for the item, by title: its image (P18) first, then each reproduction (P6243), each once."""
        files: dict[str, Mapping[str, Any]] = {}
        if image is not None:
            files.update(self._image_infos([f"File:{_file_name(image)}"], width=DOWNLOAD_WIDTH))
        for title, info in self._reproductions(qid):
            files.setdefault(title, info)
        return files

    def _offered(
        self, files: Mapping[str, Mapping[str, Any]], query: ImageQuery
    ) -> list[tuple[str, tuple[str, int | None, int | None], Mapping[str, Any]]]:
        """The files that are raster images Commons gave an address for, with what of each to fetch."""
        offered = []
        for title, info in files.items():
            mime = info.get("mime")
            if mime not in _RASTER:
                log.info(
                    "skipping a Commons file that is not a raster image",
                    extra={"event": "commons.not_raster", "work_title": query.title, "mime": mime},
                )
                continue
            chosen = self._what_to_fetch(info)
            if chosen is not None:
                offered.append((title, chosen, info))
        return offered

    def _previews(self, titles: Sequence[str], query: ImageQuery) -> Mapping[str, Mapping[str, Any]]:
        """Each file's preview rendering, by title, asked in one request; none when Commons could not be asked."""
        try:
            return self._image_infos(titles, width=PREVIEW_WIDTH)
        except ImageSearchFailure as exc:
            # A missing preview degrades the review card; it says nothing about
            # the images, which were already found and sized.
            log.warning(
                "could not ask Commons for a preview rendering: %s",
                exc,
                extra={"event": "phase_two.preview_failed", "provider": PROVIDER, "work_title": query.title},
            )
            return {}

    def fetch_preview(self, url: str) -> bytes | None:
        """The preview bytes, read against the preview ceiling, or `None` (`read_preview`), only on Wikimedia's image hosts."""
        return read_preview(
            self._http,
            url,
            max_bytes=self._preview_max_bytes,
            allowed=_on_image_host,
            provider=PROVIDER,
            museum=MUSEUM,
            headers=self._headers,
        )

    def _what_to_fetch(self, info: Mapping[str, Any]) -> tuple[str, int | None, int | None] | None:
        """The original when it is no wider than the widest rendering, else that rendering.

        A file that narrow is a few megabytes at most, and the acquisition path's
        own byte ceiling still applies when it is fetched.

        Either way the size reported is the size of what will be fetched, since
        that is what the wall will show. None when Commons gave no file URL.
        """
        width, height = _integer(info.get("width")), _integer(info.get("height"))
        original = _without_query(info.get("url"))
        if original is None:
            return None
        if width is None or height is None:
            # Without the original's size nothing says whether a rendering exists
            # or how large it is, so no size is reported and phase 2 discards the
            # instance as one it cannot judge against the floor.
            return original, None, None
        if width <= DOWNLOAD_WIDTH:
            return original, width, height
        rendering = _without_query(info.get("thumburl"))
        if rendering is None:
            raise ImageSearchFailure("Commons answered without a rendering of a file too large to fetch whole.")
        return rendering, _integer(info.get("thumbwidth")), _integer(info.get("thumbheight"))

    def _image_infos(self, titles: Sequence[str], *, width: int) -> dict[str, Mapping[str, Any]]:
        """What Commons says about each file, with a rendering at `width`, by its page title; a file it lacks is absent.

        One request for all of them. Each title is one Commons spelled, from
        the registry's file name or a search's answer, so the answer's titles
        are the ones asked.
        """
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            **_IMAGE_PROPS,
            "iiurlwidth": str(width),
            "titles": "|".join(titles),
        }
        pages = self._pages(params)
        if pages is None or not pages:
            raise ImageSearchFailure("Commons' answer carried no page for the file asked about.")
        return {title: info for title, info in pages if info is not None}

    def _reproductions(self, qid: str) -> list[tuple[str, Mapping[str, Any]]]:
        """The files Commons' structured data says are a digital representation of `qid` (P6243), in its order.

        One CirrusSearch query in the file namespace, asking each file's
        `imageinfo` at `DOWNLOAD_WIDTH` in the same request. An answer with no
        `query` at all is how Commons says nothing matched (measured
        2026-12-22).
        """
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "generator": "search",
            "gsrsearch": f"haswbstatement:P6243={qid}",
            "gsrnamespace": "6",
            "gsrlimit": str(REPRODUCTIONS_ASKED),
            **_IMAGE_PROPS,
            "iiurlwidth": str(DOWNLOAD_WIDTH),
        }
        pages = self._pages(params, ranked=True)
        return [(title, info) for title, info in pages or () if info is not None]

    def _pages(self, params: Mapping[str, str], *, ranked: bool = False) -> list[tuple[str, Mapping[str, Any] | None]] | None:
        """Each page Commons answered, as its title and its first `imageinfo`, or `None` for a file it lacks.

        `None` overall when the answer is the bare `batchcomplete` Commons sends
        for a search that matched nothing. Only `missing` says Commons has no
        such file; any other shape is an answer this source does not recognise,
        which could not be asked rather than holds nothing
        (`procurement-corpus.md` § Gaps, 5). `ranked` orders a search's pages by
        their `index`, the rank Commons gave them, which the list's order is not.
        """
        answer = self._answer(params)
        if "query" not in answer and answer.get("batchcomplete") is True:
            return None
        pages = answer.get("query", {}).get("pages") if isinstance(answer.get("query"), Mapping) else None
        if not isinstance(pages, list):
            raise ImageSearchFailure("Commons' answer was not the imageinfo shape it documents.")
        read = []
        for position, page in enumerate(pages):
            title, info = _page(page)
            rank = page.get("index") if ranked else None
            read.append((rank if isinstance(rank, int) else position, title, info))
        return [(title, info) for _, title, info in sorted(read, key=lambda entry: entry[0])]

    def _answer(self, params: Mapping[str, str]) -> Mapping[str, Any]:
        """Commons' parsed answer to one API request, or why it could not be asked."""
        try:
            response = self._http.get(API_URL, params=params, headers=self._headers)
        except httpx.HTTPError as exc:
            raise ImageSearchFailure(f"Commons could not be reached: {exc}") from exc
        if response.status_code != httpx.codes.OK:
            # A redirect lands here too: the endpoint is asked with none followed.
            raise ImageSearchFailure(
                f"Commons answered HTTP {response.status_code}.", retry_after=retry_after(response.headers.get("retry-after"))
            )
        try:
            answer = response.json()
        except ValueError as exc:
            raise ImageSearchFailure("Commons' answer was not the imageinfo shape it documents.") from exc
        if not isinstance(answer, Mapping) or "error" in answer:
            raise ImageSearchFailure("Commons' answer was not the imageinfo shape it documents.")
        return answer


def _page(page: object) -> tuple[str, Mapping[str, Any] | None]:
    """One page's title and first `imageinfo`, `None` for a file Commons says it lacks, or why it is not one."""
    if not isinstance(page, Mapping) or not isinstance(page.get("title"), str):
        raise ImageSearchFailure("Commons described a file in a shape it does not document.")
    if page.get("missing"):
        return page["title"], None
    infos = page.get("imageinfo")
    info = infos[0] if isinstance(infos, list) and infos else None
    if not isinstance(info, Mapping):
        raise ImageSearchFailure("Commons described the file in a shape it does not document.")
    return page["title"], info


def _file_name(image: str) -> str:
    """The file's name from the registry's `Special:FilePath` URL."""
    if not image.startswith(_FILE_PATH_PREFIX):
        raise ImageSearchFailure(f"The registry's image is not a Commons file path: {image!r}.")
    return unquote(image[len(_FILE_PATH_PREFIX) :])


def _on_image_host(url: object) -> bool:
    """Whether `url` is on one of Wikimedia's image hosts, the only place this plugin reads a preview from."""
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return parts.scheme == "https" and parts.hostname in _IMAGE_HOSTS and port is None and parts.username is None


def _without_query(url: object) -> str | None:
    """An image URL with Commons' tracking parameters removed, or None when there is no URL."""
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _rights(metadata: object) -> RightsStatus:
    """Commons' own `Copyrighted` flag, read for what it says and nothing more."""
    if not isinstance(metadata, Mapping):
        return RightsStatus.UNKNOWN
    flag = metadata.get("Copyrighted", {})
    value = flag.get("value") if isinstance(flag, Mapping) else None
    if value == "False":
        return RightsStatus.PUBLIC_DOMAIN
    if value == "True":
        return RightsStatus.IN_COPYRIGHT
    return RightsStatus.UNKNOWN


def _integer(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _create(context: SourceContext) -> SourceParts | Declined:
    """Commons, reached through a work's Wikidata item, or why it cannot be.

    It needs the registry to find the item's image, and it names itself to
    Wikimedia with `WIKIDATA_USER_AGENT`, which has no default for the reason the
    registry gives (`wikidata-findings.md`).
    """
    user_agent = context.environ.get("WIKIDATA_USER_AGENT") or None
    if user_agent is None:
        return Declined("WIKIDATA_USER_AGENT is unset, and Commons is reached only through a work's Wikidata item")
    if context.registry is None:
        return Declined("no registry is configured, and Commons is reached only through a work's Wikidata item")
    # On the host's transport, so whatever this plugin reads is told as its label says (`tells`).
    return SourceParts(
        finder=CommonsFinder(
            registry=context.registry,
            user_agent=user_agent,
            client=_client(context.transport),
            preview_max_bytes=context.preview_max_bytes,
        )
    )


def tells(request: OutgoingRequest) -> TellFetch | None:
    """Which requests Heresay is told of: what Commons says about one file, and nothing else.

    **A GET of the API's `imageinfo` for files by name** is Commons' own record
    of those files (`world`): each name comes from the work's Wikidata item or
    from Commons' own search answer, not from any words a curator or a run
    supplied. The search for a work's reproductions names no file (`titles`),
    so it is not told. The renderings and previews it names are not text, and
    are never told.
    """
    if request.method != "GET":
        return None
    try:
        parts = urlsplit(request.url)
    except ValueError:
        return None
    if f"{parts.scheme}://{parts.netloc}{parts.path}" != API_URL:
        return None
    params = parse_qs(parts.query)
    asks_imageinfo = params.get("action") == ["query"] and params.get("prop") == ["imageinfo"] and "titles" in params
    return TellFetch(audience="world") if asks_imageinfo else None


#: What the `commons` entry point names. Written for interface major 1 as a
#: literal, as a plugin outside this repository would write it.
PLUGIN: Final[SourcePlugin] = SourcePlugin(api_major=1, create=_create, tells=tells)
