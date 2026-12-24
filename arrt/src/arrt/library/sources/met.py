"""The Metropolitan Museum of Art's open-access API, as one image source behind the seam.

It finds a work's object at the Met, from the work's Wikidata item or by search,
and reports the object's original image. It needs no key. Every shape below was
measured against the live API on 2026-10-06 (`met-api-findings.md`). Four of
them decide what this module does:

**Only public-domain objects carry an image.** An in-copyright object answers
with empty `primaryImage` fields, though the Met's web pages show its picture.
Those pages sit behind a bot checkpoint, so reading them is a private plugin's
job, not this one's.

**This plugin records, and claims, only the API's object URL**, never the Met's
web page. Arrt routes a stored source by its URL, never by the plugin that found
it, so a web page claimed here would send a private page reader's rows to this
reader, which can only say "no image" for an in-copyright work. Disjoint shapes
let both plugins be installed in any order (`source-plugins.md` § One holder,
two plugins). The cost: the web page Wikidata gives stays a sighting while the
work is open, and this plugin's URL is not a page the item records, so its
instances get no title shortcut in the identity check.

**The search's order is not relevance.** A broad title (`Window`, 886 objects)
comes back in what looks like id order, so its first ten are a lottery. A title
search is therefore intersected with the artist's objects when the Met knows
the artist.

**No pixel size is given anywhere.** The original's size is read from its JPEG
header with a ranged request, which the image host honours; the start-of-frame
of *Wheat Field with Cypresses* sat at byte 40,798, behind its metadata.
"""

import logging
import re
from collections.abc import Mapping, Sequence
from typing import Any, Final
from urllib.parse import urlsplit

import httpx

from arrt.library.sources import (
    DEFAULT_PREVIEW_MAX_BYTES,
    AcquisitionMethod,
    FetchLocator,
    FoundImage,
    ImageGone,
    ImageQuery,
    ImageSearchFailure,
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
    jpeg_size,  # noqa: F401 -- a public name of this module, which callers outside it import
    one_line,
    own_size,
    read_image_size,
    read_preview,
)

log = logging.getLogger(__name__)

#: The name these instances are recorded under.
PROVIDER: Final[str] = "met"

#: The name a curator knows this source by, for every sentence that names it
#: (`names.museum_name`).
MUSEUM: Final[str] = "Metropolitan Museum of Art"

_API_HOST: Final[str] = "collectionapi.metmuseum.org"

#: Where one object is read, and the address every instance here is recorded
#: under (`object_url`). `/v1.1/objects` does not exist (HTTP 404, measured).
_OBJECT_PREFIX: Final[str] = f"https://{_API_HOST}/public/collection/v1/objects/"

#: `/v1/search` was retired on 2026-10-01; this one pages with `offset`/`limit`.
_SEARCH_URL: Final[str] = f"https://{_API_HOST}/public/collection/v1.1/search"
_SEARCH_PATH: Final[str] = urlsplit(_SEARCH_URL).path

#: The only host an image or preview is read from. The API names it, and a name
#: from a JSON answer is checked rather than taken, because this plugin reads
#: what it names and its own requests pass no other guard.
_IMAGE_HOST: Final[str] = "images.metmuseum.org"

#: Wikidata's form of a Met object id (P3634's own pattern).
_ID: Final[str] = r"([1-9][0-9]{0,8})"

#: The object's place in the API URL this plugin records and claims.
_API_OBJECT: Final[re.Pattern[str]] = re.compile(rf"/public/collection/v1/objects/{_ID}")

#: The object's place in the Met's web page, which Wikidata's preferred
#: formatter builds. Read for its id, never claimed.
_WEB_HOST: Final[str] = "www.metmuseum.org"
_WEB_OBJECT: Final[re.Pattern[str]] = re.compile(rf"/art/collection/search/{_ID}/?")

#: How many objects one work reads. Each is one request for the record and one
#: for the image's head, and it is the identity check above the seam, not this
#: number, that decides what survives.
_RESULT_LIMIT: Final[int] = 10

#: The most ids one search answers with, the API's own maximum. The title search
#: and the artist's objects are intersected, so each must reach far enough to
#: hold the other's members.
_SEARCH_LIMIT: Final[int] = 500

#: The Met's own words for an id it does not have, with HTTP 404. Any other 404
#: is an answer this plugin does not recognise.
_NOT_FOUND: Final[str] = "ObjectID not found"

_CONNECT_TIMEOUT_SECONDS: Final[float] = 5.0
_READ_TIMEOUT_SECONDS: Final[float] = 20.0


def object_url(object_id: int) -> str:
    """The address an instance of this object is recorded under, and the one this plugin's reader reads."""
    return f"{_OBJECT_PREFIX}{object_id}"


def claims(url: str) -> bool:
    """Whether `url` is the API object URL this plugin records: https, the API's host, the object's path, nothing else."""
    return _api_id(url) is not None


def _api_id(url: str) -> int | None:
    return _object_id(url, host=_API_HOST, path=_API_OBJECT)


def _web_id(url: str) -> int | None:
    return _object_id(url, host=_WEB_HOST, path=_WEB_OBJECT)


def _object_id(url: str, *, host: str, path: re.Pattern[str]) -> int | None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.hostname != host or port is not None or parts.query or parts.fragment:
        return None
    match = path.fullmatch(parts.path)
    return int(match.group(1)) if match else None


def _on_image_host(url: object) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return parts.scheme == "https" and parts.hostname == _IMAGE_HOST and port is None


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
    """The two questions this plugin asks the Met's API, shared by the finder and the reader."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None) -> None:
        self._http = _client(transport)
        self._headers = {"User-Agent": user_agent, "Accept": "application/json"}
        # The image host answers HTTP 406 to `Accept: application/json` (measured
        # 2026-10-06), so an image is asked for as one.
        self._image_headers = {"User-Agent": user_agent, "Accept": "image/*"}

    def preview(self, url: str, *, max_bytes: int) -> bytes | None:
        """A preview on the Met's image host, read through the interface's bounded read, and nothing anywhere else.

        With `size`, the one place this plugin reads an image, so the host check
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

    def size(self, url: str) -> tuple[int, int] | None:
        """An original's pixel size, read from a ranged head of it on the Met's image host and nowhere else.

        Raises `ImageGone` when the host says the image is not there, and
        `ImageSearchFailure` for any other refusal or a transport failure.
        """
        return read_image_size(self._http, url, allowed=_on_image_host, headers=self._image_headers)

    def object(self, object_id: int) -> Mapping[str, Any] | None:
        """The object's record, or None when the Met says it has no such object."""
        response = self._get(object_url(object_id), what=f"read object {object_id}")
        if response.status_code == httpx.codes.NOT_FOUND:
            if _json(response).get("message") == _NOT_FOUND:
                return None
            raise ImageSearchFailure(f"The Met answered HTTP 404 for object {object_id} without saying it has none.")
        payload = self._ok(response, what=f"read object {object_id}")
        if payload.get("objectID") != object_id:
            # Not the record asked for: that is could-not-be-asked, never "no image".
            raise ImageSearchFailure(f"The Met answered the read of object {object_id} without that object's record.")
        return payload

    def search(self, query: str, *, field: str) -> tuple[list[int], bool]:
        """The ids of objects with images whose `field` matches `query`, in the Met's order, and whether that is all of them.

        One page of `_SEARCH_LIMIT`. A match larger than that is cut, and says
        so, because an absence from a cut list is not evidence of anything.
        """
        params = {field: "true", "hasImages": "true", "q": query, "limit": str(_SEARCH_LIMIT)}
        response = self._get(_SEARCH_URL, what=f"search for {query!r}", params=params)
        payload = self._ok(response, what=f"search for {query!r}")
        total, ids = payload.get("total"), payload.get("objectIDs")
        if total == 0 and ids is None:
            return [], True
        if (
            not isinstance(total, int)
            or not isinstance(ids, list)
            or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids)
        ):
            raise ImageSearchFailure(f"The Met's search for {query!r} answered in a shape it does not document.")
        return ids, total <= len(ids)

    def _get(self, url: str, *, what: str, params: Mapping[str, str] | None = None) -> httpx.Response:
        try:
            return self._http.get(url, params=params, headers=self._headers)
        except httpx.HTTPError as exc:
            raise ImageSearchFailure(f"Could not {what} at the Met: {exc}") from exc

    def _ok(self, response: httpx.Response, *, what: str) -> Mapping[str, Any]:
        if response.status_code != httpx.codes.OK:
            # A redirect lands here too: none is followed.
            raise ImageSearchFailure(f"Could not {what} at the Met: HTTP {response.status_code}.")
        payload = _json(response)
        if not payload:
            raise ImageSearchFailure(f"Could not {what} at the Met: the answer was not a JSON object.")
        return payload


def _json(response: httpx.Response) -> Mapping[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


#: What makes the years beside a maker's name less than certain, as the Met
#: prints them: "Netherlandish, Breda (?) ca. 1525–1569 Brussels". Its own year
#: fields hold 1525 and say nothing of it.
_UNSURE: Final[re.Pattern[str]] = re.compile(r"\bca?\.|\?|\b(?:about|active|after|before|circa|or|probably)\b", re.IGNORECASE)


def _facts(record: Mapping[str, Any]) -> RecordFacts:
    """What the record says of the work; the Met's records hold no description.

    The maker's nationality and years only where the record names one maker and
    says nothing before the name ("Workshop of"), and the years only where the
    Met's own printed line does not doubt them.
    """
    makers = record.get("constituents")
    alone = isinstance(makers, list) and len(makers) == 1 and not record.get("artistPrefix") and not record.get("artistSuffix")
    sure = alone and not _UNSURE.search(str(record.get("artistDisplayBio") or ""))
    return RecordFacts(
        date=one_line(record.get("objectDate")),
        medium=one_line(record.get("medium")),
        dimensions=own_size(record.get("dimensions")),
        nationality=one_line(record.get("artistNationality")) if alone else None,
        born=_year(record.get("artistBeginDate")) if sure else None,
        died=_year(record.get("artistEndDate")) if sure else None,
    )


def _year(value: object) -> int | None:
    """A four-figure year as the Met spells one; the Met writes 9999 for a maker still living."""
    found = re.fullmatch(r"\d{4}", value.strip()) if isinstance(value, str) else None
    return None if found is None or found.group() == "9999" else int(found.group())


class MetFinder:
    """The Met's public-domain originals of a work, found by Wikidata item or by search."""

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
        """Every public-domain original the Met holds for this work, unjudged."""
        ids = self._recorded_ids(query.qid) if query.qid is not None else []
        how = "wikidata"
        if not ids:
            ids, how = self._searched_ids(query)
        read = ids[:_RESULT_LIMIT]
        found = []
        for object_id in read:
            record = self._api.object(object_id)
            image = None if record is None else self._image(object_id, record)
            if image is not None:
                found.append(image)
        log.info(
            "searched a museum collection for a work",
            extra={
                "event": "phase_two.searched",
                "provider": PROVIDER,
                "work_title": query.title,
                "by": how,
                "objects_matched": len(ids),
                "objects_read": len(read),
                "instances_usable": len(found),
            },
        )
        return found

    def fetch_preview(self, url: str) -> bytes | None:
        """The preview bytes, read against the preview ceiling, or `None` (`read_preview`)."""
        return self._api.preview(url, max_bytes=self._preview_max_bytes)

    def _recorded_ids(self, qid: ItemId) -> list[int]:
        """The Met objects the work's Wikidata item names, or none when it names none or no registry is configured."""
        if self._registry is None:
            return []
        try:
            pages = self._registry.pages_about(qid)
        except RegistryUnavailable as exc:
            raise ImageSearchFailure(f"Wikidata could not be asked for {qid}'s Met objects: {exc}") from exc
        ids: list[int] = []
        for page in pages:
            # Both of P3634's formatters are read, so a change in which one
            # Wikidata ranks first changes nothing here.
            object_id = _web_id(page) or _api_id(page)
            if object_id is not None and object_id not in ids:
                ids.append(object_id)
        return ids

    def _searched_ids(self, query: ImageQuery) -> tuple[list[int], str]:
        """Objects titled as the work, narrowed to the artist's when the Met knows the artist; and how they were chosen.

        **An empty answer says the Met holds nothing**, so one is given only
        when the lists behind it are whole. An artist the Met finds nothing for,
        perhaps spelt another way, and an intersection of lists cut at one page,
        leave the title's own first results instead, for the identity check to
        judge.
        """
        titled, titles_whole = self._api.search(query.title, field="title")
        if not titled or not query.artist:
            return titled, "title"
        by_artist, artist_whole = self._api.search(query.artist, field="artistOrCulture")
        if not by_artist:
            return titled, "title, the artist unknown to the Met"
        artists = set(by_artist)
        narrowed = [object_id for object_id in titled if object_id in artists]
        if not narrowed and not (titles_whole and artist_whole):
            return titled, "title, the artist's objects too many to narrow by"
        return narrowed, "title and artist"

    def _image(self, object_id: int, record: Mapping[str, Any]) -> FoundImage | None:
        original = record.get("primaryImage")
        if not original:
            # In copyright, or never photographed: the API offers no image.
            return None
        title = record.get("title")
        if not _on_image_host(original) or not isinstance(title, str) or not title.strip():
            log.warning(
                "skipping a Met object whose answer is not the shape measured",
                extra={"event": "met.unexpected_object", "provider": PROVIDER, "object_id": object_id},
            )
            return None
        artist = record.get("artistDisplayName")
        preview = record.get("primaryImageSmall")
        try:
            size = self._size(original)
        except ImageGone:
            # The record named it, and the host says it is gone: this object
            # offers nothing, and the rest of the work's search stands. Any other
            # refusal says nothing about the image, so it fails the search as
            # could-not-be-asked.
            log.warning(
                "skipping a Met object whose image the image host says is gone",
                extra={"event": "met.image_gone", "provider": PROVIDER, "object_id": object_id},
            )
            return None
        return FoundImage(
            url=object_url(object_id),
            provider=PROVIDER,
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            title=title.strip(),
            artist=artist.strip() if isinstance(artist, str) and artist.strip() else None,
            preview_url=preview if _on_image_host(preview) else None,
            estimated_width=size[0] if size else None,
            estimated_height=size[1] if size else None,
            rights_status=RightsStatus.PUBLIC_DOMAIN if record.get("isPublicDomain") is True else RightsStatus.UNKNOWN,
            facts=_facts(record),
        )

    def _size(self, url: str) -> tuple[int, int] | None:
        """The original's pixel size from its header, or None when the head holds no frame.

        Without a size phase 2 cannot judge the image against the floor and
        leaves it out, as it does Commons' unsized files. A host that cannot be
        read is could-not-be-asked, because the image was named and nothing
        was learned about it.
        """
        return self._api.size(url)


class MetReader:
    """Read a Met object's API URL into its original image, fetched over plain HTTP."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None = None) -> None:
        self._api = _Api(user_agent=user_agent, transport=transport)

    def read(self, url: str) -> FetchLocator:
        object_id = _api_id(url)
        if object_id is None:
            raise ImageSearchFailure(f"{url!r} is not a Met API object URL, so there is no record to read.")
        record = self._api.object(object_id)
        if record is None:
            return FetchLocator.none(f"The Met has no object {object_id}.")
        original = record.get("primaryImage")
        if not original:
            return FetchLocator.none(f"The Met offers no open-access image of object {object_id}.")
        if not _on_image_host(original):
            raise ImageSearchFailure(f"The Met named an image for object {object_id} off its image host.")
        return FetchLocator.direct(original)


def _create(context: SourceContext) -> SourceParts:
    """The Met, found by Wikidata item when a registry is configured and by search always.

    It never declines: the API needs no key, and it names itself with the
    deployment's own agent (`ACQUISITION_USER_AGENT`).
    """
    # Both parts on the host's transport, so whatever this plugin reads is told
    # as its label says (`tells`).
    return SourceParts(
        finder=MetFinder(
            user_agent=context.user_agent,
            registry=context.registry,
            transport=context.transport,
            preview_max_bytes=context.preview_max_bytes,
        ),
        reader=MetReader(user_agent=context.user_agent, transport=context.transport),
    )


def _search_results(answer: object) -> list[SearchHit | None]:
    """What the search returned: its `objectIDs`, in the Met's order, each as the object's record address.

    The Met's search answers with ids alone, so no result carries a title, and
    Heresay takes none without one. The search is still told, with its query and
    scope as the Met received them and its results counted as left out, so a
    reader of it knows the Met returned them.
    """
    ids = answer.get("objectIDs") if isinstance(answer, dict) else None
    if not isinstance(ids, list):
        return []
    return [
        SearchHit(url=object_url(i), title=None) if isinstance(i, int) and not isinstance(i, bool) and i > 0 else None
        for i in ids
    ]


def tells(request: OutgoingRequest) -> TellFetch | TellSearch | None:
    """Which requests Heresay is told of: one object's record, and the collection's search.

    - **A GET of one object's record** is the Met's own (`world`): its address
      names the object and none of the words a curator or a run supplied.
    - **The search**, a GET whose `q` parameter is a title or an artist's name,
      is a search: `q` is its query and the other parameters its scope.
    - The image host's originals and previews are not text, and are never told.
    """
    if request.method != "GET":
        return None
    if _api_id(request.url) is not None:
        return TellFetch(audience="world")
    try:
        parts = urlsplit(request.url)
    except ValueError:
        return None
    if parts.scheme == "https" and parts.hostname == _API_HOST and parts.path == _SEARCH_PATH:
        return TellSearch(results=_search_results, query_param="q")
    return None


#: What the `met` entry point names. Written for interface major 1 as a literal,
#: as a plugin outside this repository would write it.
PLUGIN: Final[SourcePlugin] = SourcePlugin(api_major=1, create=_create, claims=claims, tells=tells)
