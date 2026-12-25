"""The Smithsonian's art museums through its Open Access API, as one image source behind the seam.

It finds a work's record in five art units (the American Art Museum, the
Portrait Gallery, the Hirshhorn, the Freer and Sackler, and Cooper Hewitt's
prints, drawings and posters), from the work's Wikidata item or by search, and
reports the record's original image. It needs an api.data.gov key and declines
without one. Every shape below was measured on 2026-12-23
(`smithsonian-api-findings.md`). Five of them decide what this module does:

**The key travels in the `X-Api-Key` header, never in an address.** The host tells
Heresay what a plugin reads by its address whole, and logs addresses, so a key in
the query would be told and written down. The image hosts are never sent it.

**The API spans every Smithsonian unit**, natural history and botany included,
so every search names the art units and every row's unit is checked again.
Cooper Hewitt is a design museum, and only its prints, drawings and posters are
wall art, so a row of its other kinds is left out.

**The image a record states is not the image served.** `deliveryService` is a
copy capped at 3,000 or 4,000 pixels, and the record's own width is the master
scan's; the High-resolution JPEG is the original, and answers with a redirect to
the Smithsonian's open-access bucket. So its size is read from its head there:
the redirect is asked for and not followed, its `Location` is checked to be that
bucket, and only then is the bucket read. The reader answers the download
address, and acquisition's fetch checks each hop of the same redirect.

**The museums' pages sit behind a challenge**, so none is read. The page Wikidata
gives (`si.edu/object/<record id>`, with or without `www.`) names the record, which the API answers
for by its `edanmdm:` form. A work found from such a page is reported under it,
exactly as the item spells it; one found by search under the same shape.

**A record the API does not hold is HTTP 404 saying so**, and the content route
takes a record only with its `edanmdm:` prefix.

Imports nothing from `arrt` but `arrt.library.sources`.
"""

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import SplitResult, parse_qsl, urlsplit

import httpx

from arrt.library.sources import (
    DEFAULT_PREVIEW_MAX_BYTES,
    AcquisitionMethod,
    Declined,
    FetchLocator,
    FoundImage,
    ImageGone,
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
    maker_life,
    one_line,
    own_size,
    read_image_size,
    read_preview,
)

log = logging.getLogger(__name__)

#: The name these instances are recorded under.
PROVIDER: Final[str] = "smithsonian"

#: The name a curator knows this source by, for every sentence that names it
#: (`names.museum_name`).
MUSEUM: Final[str] = "Smithsonian art museums"

#: The deployment's api.data.gov key. No default: the API answers nothing without one.
KEY_VARIABLE: Final[str] = "SMITHSONIAN_API_KEY"

#: The header the key travels in (measured), so no address this plugin asks carries it.
_KEY_HEADER: Final[str] = "X-Api-Key"

_API_HOST: Final[str] = "api.si.edu"
_API_ROOT: Final[str] = f"https://{_API_HOST}/openaccess/api/v1.0/"
_SEARCH_URL: Final[str] = f"{_API_ROOT}search"
_SEARCH_PATH: Final[str] = urlsplit(_SEARCH_URL).path
_CONTENT_PATH: Final[str] = urlsplit(f"{_API_ROOT}content/").path

#: The prefix the content route needs before a record id (measured: without it, 404).
_EDAN: Final[str] = "edanmdm:"

#: The art units, by the code a row carries and the prefix its record id starts
#: with. FSG's prefix is inferred: no Freer or Sackler row was answered.
_ART_UNITS: Final[Mapping[str, str]] = {"SAAM": "saam", "NPG": "npg", "HMSG": "hmsg", "FSG": "fsg", "CHNDM": "chndm"}

#: The one unit whose rows are filtered by kind, and the kinds kept: a design
#: museum's wallcoverings and chairs are not wall art. `Posters` is inferred.
_DESIGN_UNIT: Final[str] = "CHNDM"
_WALL_KINDS: Final[frozenset[str]] = frozenset({"Drawings", "Prints", "Posters"})

#: A record id of an art unit: its prefix, then the unit's own number
#: (`saam_1977.107.1`, `npg_NPG.76.106`, `chndm_1912-12-204-b`).
_RECORD_ID: Final[re.Pattern[str]] = re.compile(rf"(?:{'|'.join(sorted(_ART_UNITS.values()))})_[A-Za-z0-9][A-Za-z0-9._-]{{0,99}}")

#: The Smithsonian's object page, perhaps with a title slug and a colon before
#: the record id. Wikidata's formatter builds it on the bare host; the site and
#: a search hit reported here use `www.`. Both are the one site, and no other
#: `si.edu` host is: a unit's own site spells its pages another way.
_PAGE_HOST: Final[str] = "www.si.edu"
_PAGE_HOSTS: Final[frozenset[str]] = frozenset({_PAGE_HOST, "si.edu"})
_PAGE_PATH: Final[re.Pattern[str]] = re.compile(rf"/object/(?:[a-z0-9-]{{1,200}}:)?({_RECORD_ID.pattern})")

#: Where an image or preview is read, and the only places: the image delivery
#: host's two routes, and the open-access bucket a download redirects to.
_IMAGE_HOST: Final[str] = "ids.si.edu"
_DOWNLOAD_PATH: Final[str] = "/ids/download"
_DELIVERY_PATH: Final[str] = "/ids/deliveryService"
_ORIGINAL_HOST: Final[str] = "smithsonian-open-access.s3-us-west-2.amazonaws.com"
_ORIGINAL_PATH: Final[str] = "/media/"

#: The resource that is the original, by the label the record gives it.
_ORIGINAL_LABEL: Final[str] = "High-resolution JPEG"

#: The credits that name a maker, by label (case aside), and the one that names
#: whom a print is after. Every other credit (a sitter, a publisher, "formerly
#: attributed to") names someone who did not make the work.
_MAKER_ROLES: Final[frozenset[str]] = frozenset(
    {"artist", "designer", "maker", "engraver", "photographer", "printmaker", "lithographer"}
)
_AFTER_ROLE: Final[str] = "after"

#: A redirect, which the download route answers with and nothing here follows.
_REDIRECTS: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
_GONE: Final[frozenset[int]] = frozenset({httpx.codes.NOT_FOUND, httpx.codes.GONE})

#: Query parameters that would carry a key, so a request with one is never told.
_KEY_PARAMS: Final[frozenset[str]] = frozenset({"api_key", "apikey", "key"})

#: How many rows one work reads. Each costs two image requests; the identity
#: check above the seam, not this number, decides what survives.
_RESULT_LIMIT: Final[int] = 10

_CONNECT_TIMEOUT_SECONDS: Final[float] = 5.0
_READ_TIMEOUT_SECONDS: Final[float] = 20.0


def page_url(record_id: str) -> str:
    """The object page a record is reported under, and the one this plugin's reader reads."""
    return f"https://{_PAGE_HOST}/object/{record_id}"


def claims(url: str) -> bool:
    """An object page of an art unit's record on the Smithsonian's site: https, its host, the record's path, nothing else."""
    return record_id_of(url) is not None


def record_id_of(url: str) -> str | None:
    """The record id an object page names, or `None` for any other address."""
    parts = _parts(url)
    if parts is None or parts.hostname not in _PAGE_HOSTS or parts.query or parts.fragment:
        return None
    match = _PAGE_PATH.fullmatch(parts.path)
    return match.group(1) if match else None


def _parts(url: object) -> SplitResult | None:
    """`url` split, when it is https on the default port with no credentials; else `None`."""
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    # A password is never without a username: `https://:pw@host` splits with the username "".
    if parts.scheme != "https" or port is not None or parts.username is not None:
        return None
    return parts


def _on_delivery(url: str) -> bool:
    """A `deliveryService` image on the delivery host: the preview, and the image of a record with no original."""
    parts = _parts(url)
    return parts is not None and parts.hostname == _IMAGE_HOST and parts.path == _DELIVERY_PATH and not parts.fragment


def _on_download(url: str) -> bool:
    """The download route on the delivery host, which redirects to the original."""
    parts = _parts(url)
    return parts is not None and parts.hostname == _IMAGE_HOST and parts.path == _DOWNLOAD_PATH and not parts.fragment


def _on_original_host(url: str) -> bool:
    """An original in the open-access bucket, where the download route sends a read."""
    parts = _parts(url)
    return (
        parts is not None
        and parts.hostname == _ORIGINAL_HOST
        and parts.path.startswith(_ORIGINAL_PATH)
        and not parts.query
        and not parts.fragment
    )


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
        # No redirect is followed: the API answers in place, and the download
        # route's redirect is read and checked by hand (`_Api.size`).
        follow_redirects=False,
    )


@dataclass(frozen=True, slots=True)
class _Picture:
    """A record's image: the address acquisition fetches, its preview, and its rights."""

    image: str
    preview: str | None
    rights: RightsStatus


class _Api:
    """The questions this plugin asks the Smithsonian, shared by the finder and the reader."""

    def __init__(self, *, key: str, user_agent: str, transport: httpx.BaseTransport | None) -> None:
        self._http = _client(transport)
        self._headers = {"User-Agent": user_agent, "Accept": "application/json", _KEY_HEADER: key}
        # The key goes to the API alone; an image host is never sent it.
        self._image_headers = {"User-Agent": user_agent, "Accept": "image/*"}

    def search(self, query: str) -> list[Mapping[str, Any]]:
        """The rows the search answers for `query`, in its order, at most `_RESULT_LIMIT`."""
        payload = self._ok(self._get(_SEARCH_URL, what="search", params={"q": query, "rows": str(_RESULT_LIMIT)}), what="search")
        rows = payload.get("rows")
        if not isinstance(rows, list):
            raise ImageSearchFailure("The Smithsonian's search answered without its rows.")
        return [row for row in rows if isinstance(row, dict)]

    def record(self, record_id: str) -> Mapping[str, Any] | None:
        """The record, or `None` when the Smithsonian says it holds none."""
        asked = f"{_EDAN}{record_id}"
        response = self._get(f"{_API_ROOT}content/{asked}", what=f"read record {record_id}")
        if response.status_code == httpx.codes.NOT_FOUND:
            said = _json(response).get("response")
            if isinstance(said, dict) and "not found" in str(said.get("error", "")):
                return None
            raise ImageSearchFailure(f"The Smithsonian answered HTTP 404 for record {record_id} without saying it has none.")
        payload = self._ok(response, what=f"read record {record_id}")
        if payload.get("url") != asked:
            # Not the record asked for: that is could-not-be-asked, never "no image".
            raise ImageSearchFailure(f"The Smithsonian answered the read of record {record_id} without that record.")
        return payload

    def preview(self, url: str, *, max_bytes: int) -> bytes | None:
        """A preview from the delivery service, read through the interface's bounded read, and nothing anywhere else."""
        return read_preview(
            self._http,
            url,
            max_bytes=max_bytes,
            allowed=_on_delivery,
            provider=PROVIDER,
            museum=MUSEUM,
            headers=self._image_headers,
        )

    def size(self, image: str) -> tuple[int, int] | None:
        """An image's pixel size, read from a bounded head of it, the original's in the bucket the download sends to.

        Raises `ImageGone` when the host says the image is not there, and
        `ImageSearchFailure` for any other refusal, a redirect anywhere but the
        bucket, or a transport failure.
        """
        if _on_download(image):
            return read_image_size(self._http, self._located(image), allowed=_on_original_host, headers=self._image_headers)
        return read_image_size(self._http, image, allowed=_on_delivery, headers=self._image_headers)

    def _located(self, download: str) -> str:
        """Where the download route sends a read, asked with no redirect followed and checked before it is read."""
        try:
            with self._http.stream("GET", download, headers=self._image_headers, follow_redirects=False) as response:
                status, location = response.status_code, response.headers.get("location")
        except httpx.HTTPError as exc:
            raise ImageSearchFailure(f"Could not ask the Smithsonian's image host where an original is: {exc}") from exc
        if status in _GONE:
            raise ImageGone(f"The Smithsonian's image host answered HTTP {status} for an original.")
        if status not in _REDIRECTS or not isinstance(location, str) or not _on_original_host(location):
            raise ImageSearchFailure(
                f"The Smithsonian's image host answered HTTP {status} for an original, "
                "not the redirect to its open-access bucket."
            )
        return location

    def _get(self, url: str, *, what: str, params: Mapping[str, str] | None = None) -> httpx.Response:
        try:
            return self._http.get(url, params=params, headers=self._headers)
        except httpx.HTTPError as exc:
            raise ImageSearchFailure(f"Could not {what} at the Smithsonian: {exc}") from exc

    def _ok(self, response: httpx.Response, *, what: str) -> Mapping[str, Any]:
        if response.status_code != httpx.codes.OK:
            # A redirect lands here too: none is followed.
            raise ImageSearchFailure(f"Could not {what} at the Smithsonian: HTTP {response.status_code}.")
        said = _json(response).get("response")
        if not isinstance(said, dict):
            # A 200 that is not the API's answer (a challenge, an error page) is
            # could-not-be-asked, never "holds nothing".
            raise ImageSearchFailure(f"Could not {what} at the Smithsonian: the answer was not the API's.")
        return said


def _json(response: httpx.Response) -> Mapping[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _mapping(value: object, *keys: str) -> Mapping[str, Any]:
    """`value[keys[0]][keys[1]]...`, or an empty mapping where any step is not one."""
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value if isinstance(value, dict) else {}


def _record_id(row: Mapping[str, Any]) -> str | None:
    """The row's record id, when it is an art unit's and its prefix is that unit's."""
    record_id = _mapping(row, "content", "descriptiveNonRepeating").get("record_ID")
    prefix = _ART_UNITS.get(str(row.get("unitCode")))
    if not isinstance(record_id, str) or prefix is None or not _RECORD_ID.fullmatch(record_id):
        return None
    return record_id if record_id.startswith(f"{prefix}_") else None


def _wall_art(row: Mapping[str, Any]) -> bool:
    """Whether the row's kind is one this plugin offers: every art unit's, and Cooper Hewitt's prints, drawings and posters."""
    if row.get("unitCode") != _DESIGN_UNIT:
        return True
    kinds = _mapping(row, "content", "indexedStructured").get("object_type")
    return isinstance(kinds, list) and not _WALL_KINDS.isdisjoint(k for k in kinds if isinstance(k, str))


def _artist(row: Mapping[str, Any]) -> str | None:
    """The makers the record credits, in its own words, with whom a print is after.

    Each credit's name is what precedes its first comma, which is where the
    unit's note on nationality and dates begins ("Thomas Eakins, American, b.
    Philadelphia..."). A print credited "After" a painter and to an engraver
    reads "Edward Lagarde after Winslow Homer", so the identity check takes it
    for the engraver's and not the painter's.
    """
    makers: list[str] = []
    after: list[str] = []
    for credit in _mapping(row, "content", "freetext").get("name") or []:
        if not isinstance(credit, dict) or not isinstance(credit.get("content"), str):
            continue
        name = credit["content"].split(",", 1)[0].strip()
        role = str(credit.get("label", "")).strip().casefold()
        if not name:
            continue
        if role in _MAKER_ROLES and name not in makers:
            makers.append(name)
        elif role == _AFTER_ROLE and name not in after:
            after.append(name)
    made = " and ".join(makers)
    if after:
        return f"{made} after {' and '.join(after)}".strip()
    return made or None


def _facts(row: Mapping[str, Any]) -> RecordFacts:
    """What the record's label lines say of the work: each only where the record prints one line of its kind."""
    text = _mapping(row, "content", "freetext")

    def printed(group: str, label: str) -> str | None:
        lines = [line for line in text.get(group) or [] if isinstance(line, dict) and line.get("label") == label]
        return one_line(lines[0].get("content")) if len(lines) == 1 else None

    date = printed("date", "Date")
    names = [credit for credit in text.get("name") or [] if isinstance(credit, dict)]
    # "Thomas Eakins, American, 1844–1916": what follows the name is the life.
    life = maker_life(str(names[0].get("content") or "").partition(", ")[2]) if len(names) == 1 else MakerLife()
    return RecordFacts(
        # The Hirshhorn prints its dates in brackets: "(c. 1899)".
        date=date[1:-1] if date and date.startswith("(") and date.endswith(")") else date,
        medium=printed("physicalDescription", "Medium"),
        dimensions=own_size(printed("physicalDescription", "Dimensions")),
        nationality=life.nationality,
        born=life.born,
        died=life.died,
    )


def _picture(row: Mapping[str, Any]) -> _Picture | None:
    """The record's first image: its original where it names one, else its delivery copy; `None` when it shows none."""
    media = _mapping(row, "content", "descriptiveNonRepeating", "online_media").get("media")
    for medium in media if isinstance(media, list) else []:
        if not isinstance(medium, dict) or medium.get("type") != "Images":
            continue
        delivery = medium.get("content")
        delivery = delivery if isinstance(delivery, str) and _on_delivery(delivery) else None
        original = next(
            (
                resource["url"]
                for resource in medium.get("resources") or []
                if isinstance(resource, dict)
                and resource.get("label") == _ORIGINAL_LABEL
                and isinstance(resource.get("url"), str)
                and _on_download(resource["url"])
            ),
            None,
        )
        image = original or delivery
        if image is None:
            continue
        cc0 = _mapping(medium, "usage").get("access") == "CC0"
        return _Picture(image=image, preview=delivery, rights=RightsStatus.PUBLIC_DOMAIN if cc0 else RightsStatus.UNKNOWN)
    return None


def _phrase(text: str) -> str:
    """`text` as the inside of a quoted phrase: no quote or backslash, which would end it or escape out of it."""
    return " ".join(re.sub(r'["\\]', " ", text).split())


def search_query(*, title: str, artist: str) -> str:
    """The search a work is found by: its title as a phrase, the artist's last word, the art units, an image."""
    surname = _phrase(artist).split()[-1:]
    terms = [f'"{_phrase(title)}"', *(f'"{word}"' for word in surname)]
    units = " OR ".join(_ART_UNITS)
    return " AND ".join([*terms, f"unit_code:({units})", "online_media_type:Images"])


class SmithsonianFinder:
    """The Smithsonian art museums' originals of a work, found by Wikidata item or by search."""

    def __init__(
        self,
        *,
        key: str,
        user_agent: str,
        registry: Registry | None = None,
        transport: httpx.BaseTransport | None = None,
        preview_max_bytes: int = DEFAULT_PREVIEW_MAX_BYTES,
    ) -> None:
        self._api = _Api(key=key, user_agent=user_agent, transport=transport)
        self._registry = registry
        self._preview_max_bytes = preview_max_bytes

    @property
    def provider(self) -> str:
        return PROVIDER

    def find_images(self, query: ImageQuery) -> Sequence[FoundImage]:
        """Every image the art units hold of this work, unjudged."""
        found: list[FoundImage] | None = None
        how = "wikidata"
        if query.qid is not None:
            found = self._by_item(query.qid)
        if found is None:
            found, how = self._by_search(query), "maker and title"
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

    def _by_item(self, qid: ItemId) -> list[FoundImage] | None:
        """The images of the records the item's pages name; `None` when it names none the Smithsonian holds."""
        if self._registry is None:
            return None
        try:
            pages = self._registry.pages_about(qid)
        except RegistryUnavailable as exc:
            raise ImageSearchFailure(f"Wikidata could not be asked for {qid}'s Smithsonian records: {exc}") from exc
        records = [
            (page, record)
            for page in pages
            if (record_id := record_id_of(page)) is not None and (record := self._api.record(record_id)) is not None
        ]
        if not records:
            return None
        return [image for page, record in records if (image := self._image(record, url=page)) is not None]

    def _by_search(self, query: ImageQuery) -> list[FoundImage]:
        """The art units' records with an image matching the work's title and maker, as the search matches them."""
        if not query.artist or not _phrase(query.artist):
            raise ImageQueryUnanswerable("The Smithsonian is searched by a work's maker, and this work names none.")
        if not _phrase(query.title):
            raise ImageQueryUnanswerable("The Smithsonian is searched by a work's title, and this work's is blank.")
        found = []
        for row in self._api.search(search_query(title=query.title, artist=query.artist))[:_RESULT_LIMIT]:
            unit = str(row.get("unitCode"))
            if unit not in _ART_UNITS or not _wall_art(row):
                # Another unit's, or a kind of object that is not wall art: the
                # search was asked for neither, and neither is offered.
                continue
            record_id = _record_id(row)
            if record_id is None:
                # Said, because a unit whose ids are not spelled as `_ART_UNITS`
                # has them (the Freer and Sackler's prefix is inferred) would
                # otherwise read as one that never holds the work.
                log.warning(
                    "skipping a Smithsonian art museum's search hit whose record id is not the shape measured",
                    extra={
                        "event": "smithsonian.unexpected_record",
                        "provider": PROVIDER,
                        "unit": unit,
                        "record": str(_mapping(row, "content", "descriptiveNonRepeating").get("record_ID")),
                    },
                )
                continue
            image = self._image(row, url=page_url(record_id))
            if image is not None:
                found.append(image)
        return found

    def _image(self, row: Mapping[str, Any], *, url: str) -> FoundImage | None:
        title = row.get("title")
        if not isinstance(title, str) or not title.strip():
            log.warning(
                "skipping a Smithsonian record whose answer is not the shape measured",
                extra={"event": "smithsonian.unexpected_record", "provider": PROVIDER, "record": url},
            )
            return None
        picture = _picture(row)
        if picture is None:
            return None
        try:
            size = self._api.size(picture.image)
        except ImageGone:
            # The record named it, and the host says it is gone: this record
            # offers nothing, and the rest of the work's search stands.
            log.warning(
                "skipping a Smithsonian record whose image the image host says is gone",
                extra={"event": "smithsonian.image_gone", "provider": PROVIDER, "record": url},
            )
            return None
        return FoundImage(
            url=url,
            provider=PROVIDER,
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            title=title.strip(),
            artist=_artist(row),
            preview_url=picture.preview,
            estimated_width=size[0] if size else None,
            estimated_height=size[1] if size else None,
            rights_status=picture.rights,
            facts=_facts(row),
        )


class SmithsonianReader:
    """Read a Smithsonian object page into its record's original, through the API and never the page."""

    def __init__(self, *, key: str, user_agent: str, transport: httpx.BaseTransport | None = None) -> None:
        self._api = _Api(key=key, user_agent=user_agent, transport=transport)

    def read(self, url: str) -> FetchLocator:
        record_id = record_id_of(url)
        if record_id is None:
            raise ImageSearchFailure(f"{url!r} is not a Smithsonian art museum's object page, so there is no record to read.")
        record = self._api.record(record_id)
        if record is None:
            return FetchLocator.none(f"The Smithsonian holds no record {record_id}.")
        picture = _picture(record)
        if picture is None:
            return FetchLocator.none(f"The Smithsonian offers no open-access image of record {record_id}.")
        return FetchLocator.direct(picture.image)


def _create(context: SourceContext) -> SourceParts | Declined:
    """The Smithsonian, found by Wikidata item when a registry is configured and by search always; declined without a key.

    `SMITHSONIAN_API_KEY` has no default: the API answers nothing without an
    api.data.gov key, and one is the deployment's own to register.
    """
    key = context.environ.get(KEY_VARIABLE, "").strip()
    if not key:
        return Declined(f"{KEY_VARIABLE} is unset, and the Smithsonian's Open Access API answers nothing without a key")
    if not (key.isascii() and key.isprintable() and " " not in key):
        return Declined(f"{KEY_VARIABLE} is not one word of printable ASCII, so it cannot be sent in a header")
    # Both parts on the host's transport, so whatever this plugin reads is told
    # as its label says (`tells`).
    return SourceParts(
        finder=SmithsonianFinder(
            key=key,
            user_agent=context.user_agent,
            registry=context.registry,
            transport=context.transport,
            preview_max_bytes=context.preview_max_bytes,
        ),
        reader=SmithsonianReader(key=key, user_agent=context.user_agent, transport=context.transport),
    )


def _search_results(answer: object) -> list[SearchHit | None]:
    """What the search returned: its rows, in the Smithsonian's order, each under its object page and title."""
    rows = _mapping(answer, "response").get("rows")
    if not isinstance(rows, list):
        return []
    hits: list[SearchHit | None] = []
    for row in rows:
        record_id = _record_id(row) if isinstance(row, dict) else None
        title = row.get("title") if isinstance(row, dict) else None
        hits.append(SearchHit(url=page_url(record_id), title=title if isinstance(title, str) else None) if record_id else None)
    return hits


def _carries_key(parts: SplitResult) -> bool:
    return any(name.casefold() in _KEY_PARAMS for name, _ in parse_qsl(parts.query, keep_blank_values=True))


def tells(request: OutgoingRequest) -> TellFetch | TellSearch | None:
    """Which requests Heresay is told of: one record, and the search; never one whose address carries a key.

    - **A GET of one record** (`content/edanmdm:<id>`) is the Smithsonian's own
      (`world`): its address names the record and none of a curator's words.
    - **The search**, a GET whose `q` parameter holds the title and the maker, is
      a search: `q` is its query and the other parameters its scope.
    - **An address carrying a key** is never told, whatever else it is: Heresay
      is told the address whole. This plugin sends its key in a header, so this
      guards a request it never makes.
    - The images and previews are not text, and are never told.
    """
    if request.method != "GET":
        return None
    parts = _parts(request.url)
    if parts is None or parts.hostname != _API_HOST or parts.fragment or _carries_key(parts):
        return None
    if parts.path.startswith(f"{_CONTENT_PATH}{_EDAN}") and _RECORD_ID.fullmatch(
        parts.path.removeprefix(f"{_CONTENT_PATH}{_EDAN}")
    ):
        return None if parts.query else TellFetch(audience="world")
    if parts.path == _SEARCH_PATH:
        return TellSearch(results=_search_results, query_param="q")
    return None


#: What the `smithsonian` entry point names. Written for interface major 1 as a
#: literal, as a plugin outside this repository would write it; it reads the
#: bounded image reads of 1.9.
PLUGIN: Final[SourcePlugin] = SourcePlugin(api_major=1, api_minor=9, create=_create, claims=claims, tells=tells)
