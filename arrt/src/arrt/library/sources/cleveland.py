"""The Cleveland Museum of Art's open-access API, as one image source behind the seam.

It finds a work's artwork at Cleveland from the work's Wikidata item or by a
search on its title and maker, and reports the artwork's print-size JPEG. It
needs no key. Every shape below was measured against the live API on 2026-12-22
(`cleveland-api-findings.md`). Five of them decide what this module does:

**A search hit is the whole record.** `GET /api/artworks/?title=…&artists=…`
answers `{"info": {"total": n}, "data": [record, …]}`, and each record is the one
`GET /api/artworks/<accession>` answers, key for key. So a searched work costs one
request, and no record is read after it.

**The print JPEG is what is reported and fetched**, never the TIFF. Each open
record's `images` holds a `web`, a `print` and a `full` file with their sizes; the
print is 3,400 px on its long side (four records of four), and the `full` TIFF of
*Stag at Sharkey's* is 250 MB. The stated sizes are strings, and the print's
matched the size in its own JPEG frame, so it is reported as stated, with no read
of the image (the live test holds the two equal).

**An in-copyright record has no images.** Picasso's *La Vie* is `Copyrighted`,
with `images: {}`; such a record offers nothing here. `share_license_status` is
read for what it says: `CC0` as public domain, `Copyrighted` as in copyright.

**A maker is a creator's `name`, with its qualifier.** Each creator gives the
name without dates ("George Bellows") and a `qualifier` ("attributed to") that is
kept before it, because an attributed work is not certainly the maker's and the
identity check should be told so. A record of no named maker has no creators.

**Wikidata names the museum's own accession.** The record of 1922.81 names the
item whose image is Cleveland's 1922.81 back. An item's page,
`clevelandart.org/art/<accession>` with or without `www`, is read for its
accession, and the image is reported under the page as the item spells it,
because that link is what identifies it (`source-plugins.md` § What a finder or
reader must report). A searched work is recorded under its API record URL.
"""

import logging
import re
from collections.abc import Mapping, Sequence
from typing import Any, Final, TypeGuard
from urllib.parse import urlsplit

import httpx

from arrt.library.sources import (
    DEFAULT_PREVIEW_MAX_BYTES,
    AcquisitionMethod,
    FetchLocator,
    FoundImage,
    ImageQuery,
    ImageQueryUnanswerable,
    ImageSearchFailure,
    ItemId,
    MakerLife,
    OutgoingRequest,
    RecordFacts,
    Registry,
    RegistryUnavailable,
    RightsStatus,
    SearchHit,
    SourceClass,
    SourceContext,
    SourceParts,
    SourcePlugin,
    TellFetch,
    TellSearch,
    TextCredit,
    maker_life,
    one_line,
    own_size,
    read_preview,
)

log = logging.getLogger(__name__)

#: The name these instances are recorded under.
PROVIDER: Final[str] = "cleveland"

#: The name a curator knows this source by, for every sentence that names it
#: (`names.museum_name`).
MUSEUM: Final[str] = "Cleveland Museum of Art"

_API_HOST: Final[str] = "openaccess-api.clevelandart.org"

#: The search, and the prefix every record's address follows.
_SEARCH_URL: Final[str] = f"https://{_API_HOST}/api/artworks/"
_SEARCH_PATH: Final[str] = urlsplit(_SEARCH_URL).path

#: The only host an image or a preview is read from. The record names it, and a
#: name from a JSON answer is checked rather than taken, because this plugin reads
#: what it names and its own requests pass no other guard. The prefix pins the
#: scheme, the host and the absence of a port and of credentials together.
_IMAGE_PREFIX: Final[str] = "https://openaccess-cdn.clevelandart.org/"

#: The museum's web pages, as Wikidata and the record spell them. Read for their
#: accession, never fetched.
_WEB_HOSTS: Final[frozenset[str]] = frozenset({"clevelandart.org", "www.clevelandart.org"})

#: An accession: a year, then dotted parts ("1922.1133", "1945.24", "1922.81" were
#: read). Letters, digits, dots and hyphens only, so one never leaves its path
#: segment, and at most 40 characters.
_ACCESSION: Final[str] = r"(?=[^/]{6,40}$)([12][0-9]{3}(?:\.[0-9A-Za-z]+)(?:[.\-][0-9A-Za-z]+)*)"

_RECORD_PATH: Final[re.Pattern[str]] = re.compile(rf"/api/artworks/{_ACCESSION}")
_WEB_PATH: Final[re.Pattern[str]] = re.compile(r"/art/([^/]+?)/?")
_ACCESSION_ONLY: Final[re.Pattern[str]] = re.compile(_ACCESSION)

#: How many artworks one work reads. The identity check above the seam, not this
#: number, decides what survives.
_RESULT_LIMIT: Final[int] = 10

#: Cleveland's own words for an accession it does not have, with HTTP 404. Any
#: other 404 is an answer this plugin does not recognise.
_NOT_FOUND: Final[str] = "Artwork not found"

#: `share_license_status`, read for what it says. Any other value is unknown.
_RIGHTS: Final[Mapping[str, RightsStatus]] = {"CC0": RightsStatus.PUBLIC_DOMAIN, "Copyrighted": RightsStatus.IN_COPYRIGHT}

#: The creator role of the work's maker. A record crediting none is read from its first creator.
_ARTIST_ROLE: Final[str] = "artist"

_CONNECT_TIMEOUT_SECONDS: Final[float] = 5.0
_READ_TIMEOUT_SECONDS: Final[float] = 20.0


def record_url(accession: str) -> str:
    """The address a searched instance is recorded under, and the record this plugin's reader reads."""
    return f"{_SEARCH_URL}{accession}"


def claims(url: str) -> bool:
    """Whether `url` is a record or web page this plugin records: Cleveland's own hosts and shapes, nothing else."""
    return accession_of(url) is not None


def accession_of(url: str) -> str | None:
    """The accession an API record URL or a web page names, or None when `url` is neither."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    # Credentials are refused by `username` alone: a URL carrying a password has
    # a username too, the empty string for `https://:secret@…`, never None.
    if port is not None or parts.username is not None or parts.query or parts.fragment:
        return None
    if parts.scheme == "https" and parts.hostname == _API_HOST:
        match = _RECORD_PATH.fullmatch(parts.path)
        return match.group(1) if match else None
    if parts.scheme in ("http", "https") and parts.hostname in _WEB_HOSTS:
        page = _WEB_PATH.fullmatch(parts.path)
        accession = _ACCESSION_ONLY.fullmatch(page.group(1)) if page else None
        return accession.group(1) if accession else None
    return None


def _on_image_host(url: object) -> TypeGuard[str]:
    return isinstance(url, str) and url.startswith(_IMAGE_PREFIX)


def _pixels(value: object) -> int | None:
    """A stated size: Cleveland writes it as a string of digits ("3400")."""
    if isinstance(value, str) and value.isascii() and value.isdigit():
        number = int(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        number = value
    else:
        return None
    return number if number > 0 else None


def _client(transport: httpx.BaseTransport | None) -> httpx.Client:
    """The one client policy. A test passes a transport, never a client, so it runs under this policy too."""
    return httpx.Client(
        transport=transport,
        timeout=httpx.Timeout(
            connect=_CONNECT_TIMEOUT_SECONDS,
            read=_READ_TIMEOUT_SECONDS,
            write=_READ_TIMEOUT_SECONDS,
            pool=_READ_TIMEOUT_SECONDS,
        ),
        # No redirect is followed: the API answers in place, and an image host
        # that redirected would take a read somewhere `_on_image_host` never checked.
        follow_redirects=False,
    )


class _Api:
    """The questions this plugin asks Cleveland, shared by the finder and the reader."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None) -> None:
        self._http = _client(transport)
        self._headers = {"User-Agent": user_agent, "Accept": "application/json"}
        self._image_headers = {"User-Agent": user_agent, "Accept": "image/*"}

    def record(self, accession: str) -> Mapping[str, Any] | None:
        """The artwork's record, or None when Cleveland says it has no such accession."""
        what = f"read artwork {accession}"
        response = self._get(record_url(accession), what=what)
        if response.status_code == httpx.codes.NOT_FOUND:
            if _json(response).get("detail") == _NOT_FOUND:
                return None
            raise ImageSearchFailure(f"Cleveland answered HTTP 404 for artwork {accession} without saying it has none.")
        record = self._ok(response, what=what).get("data")
        if not isinstance(record, dict) or record.get("accession_number") != accession:
            # Not the record asked for: that is could-not-be-asked, never "no image".
            raise ImageSearchFailure(f"Cleveland answered the read of artwork {accession} without that artwork's record.")
        return record

    def search(self, title: str, artist: str) -> list[Mapping[str, Any]]:
        """The records of artworks with an image whose title and maker match, in Cleveland's order, at most `_RESULT_LIMIT`."""
        params = {"title": title, "artists": artist, "has_image": "1", "limit": str(_RESULT_LIMIT)}
        what = f"search for {title!r}"
        payload = self._ok(self._get(_SEARCH_URL, what=what, params=params), what=what)
        info, records = payload.get("info"), payload.get("data")
        total = info.get("total") if isinstance(info, dict) else None
        if not isinstance(total, int) or isinstance(total, bool) or not isinstance(records, list):
            raise ImageSearchFailure(f"Cleveland's search for {title!r} answered in a shape it does not document.")
        return [record for record in records if isinstance(record, dict)]

    def preview(self, url: str, *, max_bytes: int) -> bytes | None:
        """A preview on Cleveland's image host, read through the interface's bounded read, and nothing anywhere else.

        The one place this plugin reads an image, so the host check
        `security-model.md` § Source plugins claims has one owner.
        """
        return read_preview(
            self._http,
            url,
            max_bytes=max_bytes,
            allowed=_on_image_host,
            provider=PROVIDER,
            museum=MUSEUM,
            headers=self._image_headers,
        )

    def _get(self, url: str, *, what: str, params: Mapping[str, str] | None = None) -> httpx.Response:
        try:
            return self._http.get(url, params=params, headers=self._headers)
        except httpx.HTTPError as exc:
            raise ImageSearchFailure(f"Could not {what} at Cleveland: {exc}") from exc

    def _ok(self, response: httpx.Response, *, what: str) -> Mapping[str, Any]:
        if response.status_code != httpx.codes.OK:
            # A redirect lands here too: none is followed.
            raise ImageSearchFailure(f"Could not {what} at Cleveland: HTTP {response.status_code}.")
        payload = _json(response)
        if not payload:
            raise ImageSearchFailure(f"Could not {what} at Cleveland: the answer was not a JSON object.")
        return payload


def _json(response: httpx.Response) -> Mapping[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _print(record: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The record's print-size file, or None when the record offers no image (in copyright, or never photographed)."""
    images = record.get("images")
    printed = images.get("print") if isinstance(images, dict) else None
    return printed if isinstance(printed, dict) else None


def _artist(creators: object) -> str | None:
    """The work's maker, with Cleveland's qualifier before the name; None for a record of no named maker."""
    if not isinstance(creators, list):
        return None
    named = [creator for creator in creators if isinstance(creator, dict)]
    if not named:
        return None
    maker = next((creator for creator in named if creator.get("role") == _ARTIST_ROLE), named[0])
    name = maker.get("name")
    if not isinstance(name, str) or not name.strip():
        # The description is the name with its dates after it: "George Bellows (American, 1882–1925)".
        described = maker.get("description")
        name = described.split(" (", 1)[0] if isinstance(described, str) else ""
    name = " ".join(name.split())
    if not name or name.startswith("Unknown"):
        return None
    qualifier = maker.get("qualifier")
    if isinstance(qualifier, str) and qualifier.strip():
        return f"{' '.join(qualifier.split())} {name}"
    return name


def _facts(record: Mapping[str, Any]) -> RecordFacts:
    """What the record says of the work; its description only where the record itself is CC0, as Cleveland's open data is.

    The credit links to the page the record names, so that is one of Cleveland's own or there is no credit.
    """
    creators = record.get("creators")
    makers = [maker for maker in creators if isinstance(maker, dict)] if isinstance(creators, list) else []
    # One maker, unqualified: "workshop of" is kept beside the name, not in it.
    life = maker_life(makers[0].get("description")) if len(makers) == 1 and not makers[0].get("qualifier") else MakerLife()
    page = record.get("url")
    description = record.get("description")
    told = (
        isinstance(description, str)
        and bool(description.strip())
        and record.get("share_license_status") == "CC0"
        and isinstance(page, str)
        and claims(page)
    )
    return RecordFacts(
        date=one_line(record.get("creation_date")),
        medium=one_line(record.get("technique")),
        dimensions=own_size(record.get("measurements")),
        description=description if told else None,
        credit=TextCredit(source=MUSEUM, url=str(page), licence="CC0") if told else None,
        nationality=life.nationality,
        born=life.born,
        died=life.died,
    )


class ClevelandFinder:
    """Cleveland's open-access images of a work, found by Wikidata item or by search."""

    def __init__(
        self,
        *,
        user_agent: str,
        registry: Registry | None = None,
        transport: httpx.BaseTransport | None = None,
        preview_max_bytes: int = DEFAULT_PREVIEW_MAX_BYTES,
    ) -> None:
        self._api = _Api(user_agent=user_agent, transport=transport)
        self._registry = registry
        self._preview_max_bytes = preview_max_bytes

    @property
    def provider(self) -> str:
        return PROVIDER

    def find_images(self, query: ImageQuery) -> Sequence[FoundImage]:
        """Every open-access image Cleveland holds for this work, unjudged."""
        pages = self._recorded_pages(query.qid) if query.qid is not None else {}
        if pages:
            how = "wikidata"
            found = []
            for accession, page in list(pages.items())[:_RESULT_LIMIT]:
                record = self._api.record(accession)
                if record is None:
                    log.info(
                        "Cleveland has no artwork a Wikidata item names",
                        extra={"event": "cleveland.no_record", "provider": PROVIDER, "accession": accession},
                    )
                    continue
                image = self._image(record, url=page)
                if image is not None:
                    found.append(image)
        else:
            how = "title and artist"
            found = [image for record in self._searched(query) if (image := self._searched_image(record)) is not None]
        log.info(
            "searched a museum collection for a work",
            extra={
                "event": "phase_two.searched",
                "provider": PROVIDER,
                "work_title": query.title,
                "by": how,
                "instances_usable": len(found),
            },
        )
        return found

    def fetch_preview(self, url: str) -> bytes | None:
        """The preview bytes, read against the preview ceiling, or `None` (`read_preview`)."""
        return self._api.preview(url, max_bytes=self._preview_max_bytes)

    def _recorded_pages(self, qid: ItemId) -> dict[str, str]:
        """The accessions the work's item names a Cleveland page of, each with the page as the item first spells it."""
        if self._registry is None:
            return {}
        try:
            pages = self._registry.pages_about(qid)
        except RegistryUnavailable as exc:
            raise ImageSearchFailure(f"Wikidata could not be asked for {qid}'s Cleveland pages: {exc}") from exc
        recorded: dict[str, str] = {}
        for page in pages:
            accession = accession_of(page)
            if accession is not None:
                recorded.setdefault(accession, page)
        return recorded

    def _searched(self, query: ImageQuery) -> list[Mapping[str, Any]]:
        """The records a title and maker search answers. A search wants both: a title alone matches too much to read."""
        title, artist = query.title.strip(), (query.artist or "").strip()
        if not title:
            raise ImageQueryUnanswerable("Cleveland is searched by a work's title, and this work has none.")
        if not artist:
            raise ImageQueryUnanswerable("Cleveland is searched by a work's maker and title, and this work names no maker.")
        return self._api.search(title, artist)

    def _searched_image(self, record: Mapping[str, Any]) -> FoundImage | None:
        accession = record.get("accession_number")
        if not isinstance(accession, str) or _ACCESSION_ONLY.fullmatch(accession) is None:
            log.warning(
                "skipping a Cleveland search hit whose answer is not the shape measured",
                extra={"event": "cleveland.unexpected_artwork", "provider": PROVIDER},
            )
            return None
        return self._image(record, url=record_url(accession))

    def _image(self, record: Mapping[str, Any], *, url: str) -> FoundImage | None:
        """The record's print JPEG, reported under `url`; None when the record offers none."""
        printed = _print(record)
        if printed is None:
            return None
        original = printed.get("url")
        width, height = _pixels(printed.get("width")), _pixels(printed.get("height"))
        title = record.get("title")
        if not _on_image_host(original) or width is None or height is None or not isinstance(title, str):
            log.warning(
                "skipping a Cleveland artwork whose answer is not the shape measured",
                extra={"event": "cleveland.unexpected_artwork", "provider": PROVIDER, "found_url": url},
            )
            return None
        images = record.get("images")
        web = images.get("web") if isinstance(images, dict) else None
        preview = web.get("url") if isinstance(web, dict) else None
        status = record.get("share_license_status")
        return FoundImage(
            url=url,
            provider=PROVIDER,
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            title=" ".join(title.split()),
            artist=_artist(record.get("creators")),
            preview_url=preview if _on_image_host(preview) else None,
            estimated_width=width,
            estimated_height=height,
            rights_status=_RIGHTS.get(status, RightsStatus.UNKNOWN) if isinstance(status, str) else RightsStatus.UNKNOWN,
            facts=_facts(record),
        )


class ClevelandReader:
    """Read a Cleveland record URL or web page into its artwork's print JPEG, fetched over plain HTTP."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None = None) -> None:
        self._api = _Api(user_agent=user_agent, transport=transport)

    def read(self, url: str) -> FetchLocator:
        accession = accession_of(url)
        if accession is None:
            raise ImageSearchFailure(f"{url!r} is not a Cleveland record or artwork page, so there is no record to read.")
        record = self._api.record(accession)
        if record is None:
            return FetchLocator.none(f"Cleveland has no artwork {accession}.")
        printed = _print(record)
        if printed is None:
            return FetchLocator.none(f"Cleveland offers no open-access image of artwork {accession}.")
        original = printed.get("url")
        if not _on_image_host(original):
            raise ImageSearchFailure(f"Cleveland named an image for artwork {accession} off its image host.")
        return FetchLocator.direct(original)


def _create(context: SourceContext) -> SourceParts:
    """Cleveland, found by Wikidata item when a registry is configured and by search always.

    It never declines: the API needs no key, and it names itself with the
    deployment's own agent (`ACQUISITION_USER_AGENT`).
    """
    # Both parts on the host's transport, so whatever this plugin reads is told
    # as its label says (`tells`).
    return SourceParts(
        finder=ClevelandFinder(
            user_agent=context.user_agent,
            registry=context.registry,
            transport=context.transport,
            preview_max_bytes=context.preview_max_bytes,
        ),
        reader=ClevelandReader(user_agent=context.user_agent, transport=context.transport),
    )


def _search_results(answer: object) -> list[SearchHit | None]:
    """What the search returned: each record of `data`, in Cleveland's order, under its record address and title."""
    records = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(records, list):
        return []
    hits: list[SearchHit | None] = []
    for record in records:
        accession = record.get("accession_number") if isinstance(record, dict) else None
        if not isinstance(accession, str) or _ACCESSION_ONLY.fullmatch(accession) is None:
            hits.append(None)
            continue
        title = record.get("title")
        hits.append(SearchHit(url=record_url(accession), title=title if isinstance(title, str) and title.strip() else None))
    return hits


def tells(request: OutgoingRequest) -> TellFetch | TellSearch | None:
    """Which requests Heresay is told of: one artwork's record, and the collection's search.

    - **A GET of one artwork's record** is the museum's own (`world`): its address
      names the accession and none of the words a curator or a run supplied.
    - **The search**, a GET whose `title` parameter is the work's title, is a
      search: `title` is its query and the maker and the rest its scope.
    - The image host's prints and previews are not text, and are never told.
    """
    if request.method != "GET":
        return None
    try:
        parts = urlsplit(request.url)
    except ValueError:
        return None
    if parts.scheme != "https" or parts.hostname != _API_HOST:
        return None
    if parts.path == _SEARCH_PATH:
        return TellSearch(results=_search_results, query_param="title")
    if not parts.query and _RECORD_PATH.fullmatch(parts.path):
        return TellFetch(audience="world")
    return None


#: What the `cleveland` entry point names. Written for interface major 1 as a
#: literal, as a plugin outside this repository would write it.
PLUGIN: Final[SourcePlugin] = SourcePlugin(api_major=1, create=_create, claims=claims, tells=tells)
