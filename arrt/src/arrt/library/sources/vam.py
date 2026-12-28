"""The Victoria and Albert Museum's collections API and IIIF image server, as one image source.

It finds a work's object at the V&A from the work's Wikidata item or by a search
on its title and maker, and reports the object's image from the museum's IIIF
image service. It needs no key. Every shape below was measured against the live
API on 2026-12-22 (`vam-api-findings.md`). Five of them decide what this module
does:

**The search matches loosely and orders well.** `q_actor` matches any word of
the maker's name ("John Constable" finds 26,307 objects, The Constable Press
first), and the hits come in order of how well they match `q`, the title: the
painting asked for came first. So a search reads its first page, and the identity
check above the seam, not this module, decides which hit is the work.

**Most of the collection is not wall art.** `objectType` is free text ("Oil
painting", "drawing", "Chalice", "Woodblock print"). Of the imaged objects, a
little over half are paintings, prints, drawings, watercolours, posters and
photographs; the rest are dress, fabric, ceramics and the like. A search keeps
only the hits whose type names one of those (`_TWO_DIMENSIONAL`). A work found
through its Wikidata item is read whatever its type: the item's link is the
claim, judged above the seam.

**A hit does not say a print is after someone.** The search's `_primaryMaker`
names Constable for a print David Lucas made after him; the record's maker
`note` ("After") says so. So each kept hit's record is read, and the work is
reported as "David Lucas after John Constable", which the identity check reads as
Lucas's. Names are written surname first ("Constable, John (RA)") and are
reported in reading order, without the bracketed honour.

**The image server serves at most 2,500 px.** Each `info.json` declares
`maxWidth` and `maxHeight` 2500, and `full/full` served a 2500 x 1942 original
whole. An in-copyright work is served small (Duncan Grant's 1976 print at 768 px).
The original's size is read from `info.json`, and asked for in one request when
nothing declared is below it, as tiles otherwise.

**Nothing read states a work's rights.** Each image's `copyright` is the V&A's
over its photograph, on an 1823 painting and a 1976 print alike, so rights are
recorded as unknown.

A searched work is recorded under its API record URL. A work found by item is
reported under the page as the item spells it (`collections.vam.ac.uk/item/O<n>`,
with or without a slug), because that link is what identifies it
(`source-plugins.md` § What a finder or reader must report).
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
    ImageService,
    ItemId,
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
    height_by_width,
    one_line,
    read_preview,
)

log = logging.getLogger(__name__)

#: The name these instances are recorded under.
PROVIDER: Final[str] = "vam"

#: The name a curator knows this source by, for every sentence that names it
#: (`names.museum_name`).
MUSEUM: Final[str] = "Victoria and Albert Museum"

_API_HOST: Final[str] = "api.vam.ac.uk"
_RECORD_PREFIX: Final[str] = f"https://{_API_HOST}/v2/object/"
_SEARCH_URL: Final[str] = f"https://{_API_HOST}/v2/objects/search"
_SEARCH_PATH: Final[str] = urlsplit(_SEARCH_URL).path

#: The museum's web pages, as Wikidata and the record spell them. Read for their
#: number, never fetched.
_WEB_HOST: Final[str] = "collections.vam.ac.uk"

#: The only place an image service, an image or a preview is read from. The
#: record names it, and a name from a JSON answer is checked rather than taken,
#: because this plugin reads what it names and its own requests pass no other
#: guard. The prefix pins the scheme, the host and the absence of a port and of
#: credentials together.
_IMAGE_PREFIX: Final[str] = "https://framemark.vam.ac.uk/collections/"

#: An image service's base, as a record names it: one asset id under the prefix.
_SERVICE: Final[re.Pattern[str]] = re.compile(re.escape(_IMAGE_PREFIX) + r"[0-9A-Za-z]{1,40}/?")

#: An object's system number ("O56227").
_NUMBER: Final[str] = r"(O[1-9][0-9]{0,9})"
_NUMBER_ONLY: Final[re.Pattern[str]] = re.compile(_NUMBER)
_RECORD_PATH: Final[re.Pattern[str]] = re.compile(rf"/v2/object/{_NUMBER}")
#: `/item/O56227`, with a trailing slash, and with the slug the site adds after it.
_WEB_PATH: Final[re.Pattern[str]] = re.compile(rf"/item/{_NUMBER}(?:/(?:[0-9a-z]+(?:-[0-9a-z]+)*/?)?)?")

#: The words of an `objectType` that make an object one a wall can hang: the six
#: kinds this source searches for, and the print processes the V&A names as types
#: of their own ("Woodblock print", "Etching"). Matched word by word, singular or
#: plural, so "Oil painting" and "Watercolour drawing" are kept and "Photographic
#: negative" and "Fashion design" are not.
_TWO_DIMENSIONAL: Final[frozenset[str]] = frozenset(
    {
        "painting",
        "print",
        "drawing",
        "watercolour",
        "watercolor",
        "poster",
        "photograph",
        "engraving",
        "etching",
        "woodcut",
        "lithograph",
    }
)
#: Whole types that name a painting without the word: a Constable oil sketch is
#: typed "Oil".
_TWO_DIMENSIONAL_TYPES: Final[frozenset[str]] = frozenset({"oil", "oil sketch"})

#: A maker's note saying the work is a copy after them.
_AFTER: Final[str] = "after"

#: How many hits one search asks for, and how many of the kept ones are read.
#: Each read is a record and an image service, and the identity check above the
#: seam, not this number, decides what survives.
_PAGE_SIZE: Final[int] = 20
_RESULT_LIMIT: Final[int] = 10

#: The longest side asked for in one request: the largest measured to be served
#: whole, which is also the cap every `info.json` read declares.
_DIRECT_MAX_SIDE: Final[int] = 2500

#: The longest side a preview is asked at.
_PREVIEW_SIZE: Final[int] = 400

#: The V&A's own words for an object it does not have, with HTTP 404. Any other
#: 404 is an answer this plugin does not recognise.
_NOT_FOUND: Final[str] = "Object not found"

_CONNECT_TIMEOUT_SECONDS: Final[float] = 5.0
_READ_TIMEOUT_SECONDS: Final[float] = 20.0


def record_url(number: str) -> str:
    """The address a searched instance is recorded under, and the record this plugin's reader reads."""
    return f"{_RECORD_PREFIX}{number}"


def claims(url: str) -> bool:
    """Whether `url` is a record or web page this plugin records: the V&A's own hosts and shapes, nothing else."""
    return number_of(url) is not None


def number_of(url: str) -> str | None:
    """The system number an API record URL or a web page names, or None when `url` is neither."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if port is not None or parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        return None
    if parts.scheme == "https" and parts.hostname == _API_HOST:
        match = _RECORD_PATH.fullmatch(parts.path)
    elif parts.scheme in ("http", "https") and parts.hostname == _WEB_HOST:
        match = _WEB_PATH.fullmatch(parts.path)
    else:
        return None
    return match.group(1) if match else None


def _on_image_host(url: object) -> TypeGuard[str]:
    return isinstance(url, str) and url.startswith(_IMAGE_PREFIX)


def _two_dimensional(object_type: object) -> bool:
    if not isinstance(object_type, str):
        return False
    folded = " ".join(object_type.casefold().split())
    words = {word.removesuffix("s") for word in re.findall(r"[^\W\d_]+", folded)}
    return folded in _TWO_DIMENSIONAL_TYPES or not words.isdisjoint(_TWO_DIMENSIONAL)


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
        # No redirect is followed: both hosts answer in place, and a redirect
        # would take a read somewhere `_on_image_host` never checked.
        follow_redirects=False,
    )


class _Api:
    """The questions this plugin asks the V&A, shared by the finder and the reader."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None) -> None:
        self._http = _client(transport)
        self._headers = {"User-Agent": user_agent, "Accept": "application/json"}
        self._image_headers = {"User-Agent": user_agent, "Accept": "image/*"}

    def record(self, number: str) -> Mapping[str, Any] | None:
        """The object's answer (`meta` and `record`), or None when the V&A says it has no such object."""
        what = f"read object {number}"
        response = self._get(record_url(number), what=what)
        if response.status_code == httpx.codes.NOT_FOUND:
            if _json(response).get("detail") == _NOT_FOUND:
                return None
            raise ImageSearchFailure(f"The V&A answered HTTP 404 for object {number} without saying it has none.")
        payload = self._ok(response, what=what)
        record = payload.get("record")
        if not isinstance(record, dict) or record.get("systemNumber") != number or not isinstance(payload.get("meta"), dict):
            # Not the record asked for: that is could-not-be-asked, never "no image".
            raise ImageSearchFailure(f"The V&A answered the read of object {number} without that object's record.")
        return payload

    def search(self, title: str, artist: str) -> list[Mapping[str, Any]]:
        """The first page of imaged objects matching the title and maker, in the V&A's order."""
        params = {"q": title, "q_actor": artist, "images_exist": "1", "page_size": str(_PAGE_SIZE)}
        what = f"search for {title!r}"
        payload = self._ok(self._get(_SEARCH_URL, what=what, params=params), what=what)
        info, records = payload.get("info"), payload.get("records")
        count = info.get("record_count") if isinstance(info, dict) else None
        if not isinstance(count, int) or isinstance(count, bool) or not isinstance(records, list):
            raise ImageSearchFailure(f"The V&A's search for {title!r} answered in a shape it does not document.")
        return [record for record in records if isinstance(record, dict)]

    def service(self, base: str, *, number: str) -> ImageService:
        """The image service at `base`, read from its `info.json`, on the V&A's image server only."""
        if _SERVICE.fullmatch(base) is None:
            raise ImageSearchFailure(f"The V&A's record of object {number} names an image service this plugin does not read.")
        what = f"read the image service of object {number}"
        service = ImageService.from_info(self._ok(self._get(f"{base.rstrip('/')}/info.json", what=what), what=what))
        if service.id != base.rstrip("/"):
            raise ImageSearchFailure(f"The image service of object {number} describes another image ({service.id}).")
        return service

    def preview(self, url: str, *, max_bytes: int) -> bytes | None:
        """A rendering on the V&A's image server, read through the interface's bounded read, and nothing anywhere else.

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
            raise ImageSearchFailure(f"Could not {what} at the V&A: {exc}") from exc

    def _ok(self, response: httpx.Response, *, what: str) -> Mapping[str, Any]:
        if response.status_code != httpx.codes.OK:
            # A redirect lands here too: none is followed.
            raise ImageSearchFailure(f"Could not {what} at the V&A: HTTP {response.status_code}.")
        payload = _json(response)
        if not payload:
            raise ImageSearchFailure(f"Could not {what} at the V&A: the answer was not a JSON object.")
        return payload


def _json(response: httpx.Response) -> Mapping[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _image_base(answer: Mapping[str, Any]) -> object:
    """The image service the record's `meta` names, or None when the object has no image."""
    images = answer["meta"].get("images")
    return images.get("_iiif_image") if isinstance(images, dict) else None


def _title(record: Mapping[str, Any]) -> str:
    """The record's first title; the empty string for an untitled object, never a title made up for it."""
    titles = record.get("titles")
    for entry in titles if isinstance(titles, list) else ():
        text = entry.get("title") if isinstance(entry, dict) else None
        if isinstance(text, str) and text.strip():
            return " ".join(text.split())
    return ""


def _reading_order(name: str) -> str:
    """A V&A name in reading order: "Constable, John (RA)" is "John Constable".

    A bracketed honour or role after the name is dropped. A name with one comma
    is surname first; one with none or several is left as written ("Carl Norman &
    Co.").
    """
    name = " ".join(name.split())
    while name.endswith(")") and " (" in name:
        name = name.rsplit(" (", 1)[0].rstrip()
    surname, comma, given = name.partition(",")
    if comma and "," not in given and surname.strip() and given.strip():
        return f"{given.strip()} {surname.strip()}"
    return name


def _makers(record: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Each named maker of the record, in reading order, with its note; people first, then organisations and groups."""
    makers: list[tuple[str, str]] = []
    for key in ("artistMakerPerson", "artistMakerOrganisations", "artistMakerPeople"):
        entries = record.get(key)
        for entry in entries if isinstance(entries, list) else ():
            name = entry.get("name") if isinstance(entry, dict) else None
            text = name.get("text") if isinstance(name, dict) else None
            if not isinstance(text, str) or not text.strip() or text.strip().startswith("Unknown"):
                continue
            note = entry.get("note")
            makers.append((_reading_order(text), " ".join(note.split()) if isinstance(note, str) else ""))
    return makers


def _artist(record: Mapping[str, Any]) -> str | None:
    """The work's maker in the V&A's words; a copy is the copyist's "after" its master; None for an unknown hand.

    A maker noted "After" made the design another maker copied, so the print
    O45648 is "David Lucas after John Constable": the identity check reads only
    Lucas as its maker. Any other note is kept before the name, as an attribution
    is, because the identity check should be told the work is not plainly theirs.
    """
    makers = _makers(record)
    after = [name for name, note in makers if note.casefold() == _AFTER]
    made = [(name, note) for name, note in makers if note.casefold() != _AFTER]
    maker = f"{made[0][1]} {made[0][0]}".strip() if made else None
    if after:
        return f"{maker} after {after[0]}" if maker else f"after {after[0]}"
    return maker


#: What the V&A writes beside a measurement of the work itself: nothing, or that it is unframed.
_OWN_PARTS: Final[frozenset[str]] = frozenset({"", "unframed", "without frame"})


def _facts(record: Mapping[str, Any]) -> RecordFacts:
    """What the record says of the work.

    No description: the V&A states no licence for its text in an answer. A
    measurement noted as an estimate, a frame's or a mount's is not the work's
    size; the V&A notes nothing beside the work's own.
    """
    dates = [entry.get("date") for entry in _entries(record, "productionDates")]
    printed = [one_line(date.get("text")) for date in dates if isinstance(date, dict)]
    own = [
        entry
        for entry in _entries(record, "dimensions")
        if entry.get("unit") == "cm" and str(entry.get("part") or "").strip().casefold() in _OWN_PARTS
    ]
    return RecordFacts(
        date=printed[0] if len(printed) == 1 else None,
        medium=one_line(record.get("materialsAndTechniques")),
        dimensions=height_by_width(
            [entry.get("value") for entry in own if entry.get("dimension") == "Height"],
            [entry.get("value") for entry in own if entry.get("dimension") == "Width"],
        ),
    )


def _entries(record: Mapping[str, Any], key: str) -> list[dict[str, Any]]:
    entries = record.get(key)
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []


class VamFinder:
    """The V&A's images of a work, found by Wikidata item or by search."""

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
        """Every image the V&A serves of this work, in copyright or not, unjudged."""
        pages = self._recorded_pages(query.qid) if query.qid is not None else {}
        if pages:
            how, objects = "wikidata", pages
        else:
            how, objects = "title and artist", {number: record_url(number) for number in self._searched(query)}
        found = []
        for number, url in list(objects.items())[:_RESULT_LIMIT]:
            image = self._image(number, url=url)
            if image is not None:
                found.append(image)
        log.info(
            "searched a museum collection for a work",
            extra={
                "event": "phase_two.searched",
                "provider": PROVIDER,
                "work_title": query.title,
                "by": how,
                "objects_read": min(len(objects), _RESULT_LIMIT),
                "instances_usable": len(found),
            },
        )
        return found

    def fetch_preview(self, url: str) -> bytes | None:
        """The preview bytes, read against the preview ceiling, or `None` (`read_preview`)."""
        return self._api.preview(url, max_bytes=self._preview_max_bytes)

    def _recorded_pages(self, qid: ItemId) -> dict[str, str]:
        """The objects the work's item names a V&A page of, each with the page as the item first spells it."""
        if self._registry is None:
            return {}
        try:
            pages = self._registry.pages_about(qid)
        except RegistryUnavailable as exc:
            raise ImageSearchFailure(f"Wikidata could not be asked for {qid}'s V&A pages: {exc}") from exc
        recorded: dict[str, str] = {}
        for page in pages:
            number = number_of(page)
            if number is not None:
                recorded.setdefault(number, page)
        return recorded

    def _searched(self, query: ImageQuery) -> list[str]:
        """The two-dimensional hits of a title and maker search, by system number, in the V&A's order."""
        title, artist = query.title.strip(), (query.artist or "").strip()
        if not title:
            raise ImageQueryUnanswerable("The V&A is searched by a work's title, and this work has none.")
        if not artist:
            raise ImageQueryUnanswerable("The V&A is searched by a work's maker and title, and this work names no maker.")
        numbers: list[str] = []
        for hit in self._api.search(title, artist):
            number = hit.get("systemNumber")
            if not isinstance(number, str) or _NUMBER_ONLY.fullmatch(number) is None:
                log.warning(
                    "skipping a V&A search hit whose answer is not the shape measured",
                    extra={"event": "vam.unexpected_object", "provider": PROVIDER},
                )
            elif _two_dimensional(hit.get("objectType")) and number not in numbers:
                numbers.append(number)
        return numbers

    def _image(self, number: str, *, url: str) -> FoundImage | None:
        """The object's image, reported under `url`; None when the V&A has no such object or shows no image of it."""
        answer = self._api.record(number)
        if answer is None:
            log.info(
                "the V&A has no object a Wikidata item or its search names",
                extra={"event": "vam.no_record", "provider": PROVIDER, "object": number},
            )
            return None
        base = _image_base(answer)
        if base is None:
            return None
        if not _on_image_host(base):
            log.warning(
                "skipping a V&A object whose image is named off the image server",
                extra={"event": "vam.unexpected_object", "provider": PROVIDER, "object": number},
            )
            return None
        service = self._api.service(base, number=number)
        record = answer["record"]
        whole = service.serves_original and max(service.width, service.height) <= _DIRECT_MAX_SIDE
        return FoundImage(
            url=url,
            provider=PROVIDER,
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP if whole else AcquisitionMethod.DEZOOMIFY,
            title=_title(record),
            artist=_artist(record),
            preview_url=service.preview_url(_PREVIEW_SIZE),
            estimated_width=service.width,
            estimated_height=service.height,
            rights_status=RightsStatus.UNKNOWN,
            facts=_facts(record),
        )


class VamReader:
    """Read a V&A record URL or web page into its object's image, through its IIIF image service."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None = None) -> None:
        self._api = _Api(user_agent=user_agent, transport=transport)

    def read(self, url: str) -> FetchLocator:
        number = number_of(url)
        if number is None:
            raise ImageSearchFailure(f"{url!r} is not a V&A record or object page, so there is no record to read.")
        answer = self._api.record(number)
        if answer is None:
            return FetchLocator.none(f"The V&A has no object {number}.")
        base = _image_base(answer)
        if base is None:
            return FetchLocator.none(f"The V&A shows no image of object {number}.")
        if not _on_image_host(base):
            raise ImageSearchFailure(f"The V&A named an image service for object {number} off its image server.")
        return self._api.service(base, number=number).locator(direct_max_side=_DIRECT_MAX_SIDE)


def _create(context: SourceContext) -> SourceParts:
    """The V&A, found by Wikidata item when a registry is configured and by search always.

    It never declines: the API needs no key, and it names itself with the
    deployment's own agent (`ACQUISITION_USER_AGENT`).
    """
    # Both parts on the host's transport, so whatever this plugin reads is told
    # as its label says (`tells`).
    return SourceParts(
        finder=VamFinder(
            user_agent=context.user_agent,
            registry=context.registry,
            transport=context.transport,
            preview_max_bytes=context.preview_max_bytes,
        ),
        reader=VamReader(user_agent=context.user_agent, transport=context.transport),
    )


def _search_results(answer: object) -> list[SearchHit | None]:
    """What the search returned: each of its `records`, in the V&A's order, under its record address and title."""
    records = answer.get("records") if isinstance(answer, dict) else None
    if not isinstance(records, list):
        return []
    hits: list[SearchHit | None] = []
    for hit in records:
        number = hit.get("systemNumber") if isinstance(hit, dict) else None
        if not isinstance(number, str) or _NUMBER_ONLY.fullmatch(number) is None:
            hits.append(None)
            continue
        title = hit.get("_primaryTitle")
        hits.append(SearchHit(url=record_url(number), title=title if isinstance(title, str) and title.strip() else None))
    return hits


def tells(request: OutgoingRequest) -> TellFetch | TellSearch | None:
    """Which requests Heresay is told of: one object's record, and the collection's search.

    - **A GET of one object's record** is the museum's own (`world`): its address
      names the object and none of the words a curator or a run supplied.
    - **The search**, a GET whose `q` parameter is the work's title, is a search:
      `q` is its query and the maker and the rest its scope.
    - An image service's `info.json` describes an image, not the object, and the
      images are not text, so neither is told.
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
        return TellSearch(results=_search_results, query_param="q")
    if not parts.query and _RECORD_PATH.fullmatch(parts.path):
        return TellFetch(audience="world")
    return None


#: What the `vam` entry point names. Written for interface major 1 as a literal,
#: as a plugin outside this repository would write it.
PLUGIN: Final[SourcePlugin] = SourcePlugin(api_major=1, create=_create, claims=claims, tells=tells)
