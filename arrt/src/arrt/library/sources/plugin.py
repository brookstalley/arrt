"""What a source plugin hands Arrt, and what Arrt hands it back.

A plugin is a Python distribution that registers one entry point in the
`arrt.sources` group. The entry point's name is the plugin's name, and the object
it names is a `SourcePlugin`: the interface major it was written for, and a
factory. Arrt calls the factory once at startup with a `SourceContext`, and the
factory answers with the plugin's parts or declines with a reason
(`source-plugins.md` § Loading).

The types are frozen and carry no behaviour, because they are the part of the
interface a plugin author reads first, and everything Arrt does with them belongs
to the loader.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

import httpx

from arrt.library.discovery.browse import CollectionBrowse
from arrt.library.discovery.images import Finder
from arrt.library.registry import Registry
from arrt.library.sources.reading import Reader

#: The interface version this Arrt provides, as `(major, minor)`. A plugin
#: declares the major it was written for, and one written for any other major is
#: refused by name rather than loaded: an in-process interface that changed shape
#: under a plugin fails inside a run, where nobody is looking. A minor release
#: only adds optional capabilities, so a plugin written for an older minor loads.
#:
#: 1.1 added `ImageQuery.pages`, the pages a run's web search read.
#: 1.2 added `SourceContext.data_dir`, a directory of the plugin's own on disk.
#: 1.3 added the IIIF parsers (`ImageService`, `CanvasImage`, `manifest_images`,
#: `manifest_metadata`), which a plugin may use and none must.
#: 1.4 added `SourcePlugin.museum`, the name a curator knows the source by.
#: 1.5 added `SourcePlugin.api_minor`, so a plugin that needs a newer minor than
#: this Arrt is refused at load by name rather than faulting on its first call,
#: and `SourcePlugin.deadlines`, for a plugin whose calls take longer than the
#: host's default deadlines.
#: 1.6 added `LinkGone`, a finder's or reader's answer that the holder says the
#: page is gone, which settles the work for that source where "could not be
#: asked" would have it asked again for ever. A plugin written for 1.5 never
#: raises it, and is treated exactly as before.
#: 1.7 added `SourceContext.transport`, the host's HTTP transport, and
#: `SourcePlugin.tells`, a label saying which requests the host tells Heresay of
#: (`TellFetch`, `TellSearch`, with `SearchHit` for a search's results, read off
#: `OutgoingRequest`). A plugin written for 1.6 builds its own clients and is told
#: of nothing, exactly as before.
#: 1.8 added `JpegTiles` and `FetchLocator.tiles(url, jpeg=...)`, for a holder whose
#: image service refuses the PNG tiles it says it serves, with `jpeg_tiles`, which
#: reads one from an `info.json`; and `headers=...`, for a holder with a header of
#: its own in which a caller says who it is. A plugin written for 1.7 gives neither,
#: and its tiles are fetched exactly as before.
#: 1.9 added `read_preview`, the bounded preview read every built-in finder's
#: `fetch_preview` is: the plugin's own host predicate first, no redirect, a body
#: past the ceiling refused; `read_image_size`, `jpeg_size`, `ImageGone` and
#: `IMAGE_HEAD_BYTES`, for an image's pixel size read from its head; and
#: `check_fetchable` with `UrlRefused`, the host's check that a URL names a public
#: address, for a plugin whose predicate must also keep off the LAN. A plugin
#: written for 1.8 reads its own previews, and is loaded exactly as before.
#: 1.10 added two defaulted fields of `FoundImage`: `culture`, the people a
#: makerless record names in the maker's place, and `from_registry`, which says
#: the title and artist are the work's Wikidata item's rather than a holder's
#: record. A plugin written for 1.9 sets neither, and its images are judged and
#: worded exactly as before. 1.10 also added `Finder.list_works`, an optional
#: method that lists the works a holder's page shows for an artist; a finder
#: without it is never asked, so a plugin written for 1.9 loads as before.
#: 1.11 added `FoundImage.facts`, a defaulted field: what the record a finder read
#: says of the work (`RecordFacts`, with `TextCredit` for a description's), and
#: `maker_life`, `own_size`, `height_by_width` and `one_line`, which read a holder's
#: label text for it. A plugin
#: written for 1.10 gives none, and a work accepted on its image has its facts
#: from Wikidata alone, as before.
#: 1.12 added `ImageSearchFailure.retry_after`, a defaulted keyword: how long the museum
#: asked to be left alone, which `retry_after` reads off its `Retry-After`. A plugin
#: written for 1.11 says nothing of it, and is asked again after Arrt's own wait.
API_VERSION: Final[tuple[int, int]] = (1, 12)


@dataclass(frozen=True, slots=True)
class SourceContext:
    """What Arrt gives a plugin's factory.

    **The environment is the plugin's own configuration**, read-only. Arrt's
    settings cannot carry a field for a plugin nobody here has written, so a
    plugin documents the variables it reads and reads them from here. Passed in,
    rather than read from `os.environ`, so a plugin can be built for a test
    against a deployment that is not the process's own.
    """

    environ: Mapping[str, str]
    #: How this deployment names itself to the sites it fetches from
    #: (`ACQUISITION_USER_AGENT`, with a truthful default). A plugin whose site
    #: asks callers to identify themselves with a contact address reads its own
    #: variable instead, as the Art Institute's does, and declines without it.
    user_agent: str
    #: The largest preview body a finder may read before refusing it. A plugin's
    #: `fetch_preview` must bound what it reads (the `Finder` protocol says why),
    #: and this is the bound this deployment chose.
    preview_max_bytes: int
    #: Wikidata, when this deployment has named itself to it, else `None`. A
    #: plugin that needs the registry declines without one.
    registry: Registry | None = None
    #: A directory of this plugin's own (`ART_ROOT/sources/<plugin name>/`, since
    #: 1.2), or `None` when the deployment gives it none. It may not exist yet,
    #: and the plugin creates it when it first writes. **It holds only what the
    #: plugin can fetch again**: it is not backed up, and deleting it costs a
    #: download, never a record. Arrt's loader hands each plugin its own, so no
    #: plugin is given another's. A plugin that needs one declines without one.
    data_dir: Path | None = None
    #: The host's HTTP transport for this plugin (1.7), or `None`. A plugin builds
    #: every `httpx.Client` it asks its museum with on it
    #: (`httpx.Client(transport=context.transport)`), and the host then tells
    #: Heresay what the plugin's `tells` label marks. It sends each request
    #: unchanged and answers with the museum's response unchanged; it only
    #: copies. `None` means a client of httpx's own, exactly as before 1.7.
    transport: httpx.BaseTransport | None = None


#: Who may read a told document in Heresay. `world`: the museum's own record,
#: which says nothing of this deployment. `product`: a document whose address
#: carries words this deployment wrote, such as a SPARQL query, so Heresay keeps
#: it as Arrt's own.
Audience = Literal["world", "product"]


@dataclass(frozen=True, slots=True)
class OutgoingRequest:
    """A request a plugin is about to send, as its `tells` label reads it (1.7)."""

    method: str
    url: str
    #: The request's body as sent, or empty for a request without one.
    body: bytes = b""


@dataclass(frozen=True, slots=True)
class TellFetch:
    """A label's answer for a request that reads one record: tell what it read (1.7).

    Only a GET for a record a plugin asked for by name is told this way. A
    search's response is never told as a fetch, because a record inside it is a
    search result.
    """

    audience: Audience


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One result a museum's search returned, as a `TellSearch`'s `results` reads it from the response (1.7).

    What the museum said, not what the plugin made of it: a result the plugin
    would not offer (no image, no dimensions) is still one the search returned.
    `title` is `None` where the museum gave none; Heresay takes no result without
    one, so the host drops it from what is told and counts it.
    """

    url: str
    title: str | None
    score: float | None = None
    snippet: str | None = None


@dataclass(frozen=True, slots=True)
class TellSearch:
    """A label's answer for a request that searches the museum: tell it as a search (1.7).

    The host reads what the museum was asked off the request itself, so a query
    is told exactly as the museum received it and never as the plugin's
    paraphrase. For a request with no body, the query is the URL parameter
    `query_param` names, and the scope is every other parameter. For a request
    whose body is a JSON object, the body is the structured query, told whole as
    the scope, and the query is the `query_param` parameter, or empty when it
    names none. Anything else is not told.

    `results` reads the museum's parsed JSON response into the results it
    returned, in the museum's own order, with `None` for a place the museum
    filled with something that is not a result. It is plugin code, run on a
    response the plugin is reading anyway; whatever it raises tells nothing of
    that search, and the search goes on.
    """

    results: Callable[[object], Sequence[SearchHit | None]]
    query_param: str | None = None


#: A plugin's `tells` label: which of its requests the host tells Heresay of (1.7).
type Label = Callable[[OutgoingRequest], TellFetch | TellSearch | None]

#: How the host builds a plugin's transport from its name and its label (1.7). The
#: loader's, never a plugin's: a plugin is handed the result as `SourceContext.transport`.
type Tap = Callable[[str, Label], httpx.BaseTransport]


@dataclass(frozen=True, slots=True)
class SourceParts:
    """What a loaded plugin provides: any of a finder, a reader, and a collection to browse.

    **The finder's `provider` must be the plugin's name.** It is what every image
    the finder reports is recorded under, so a stored source row names the plugin
    that found it. A row whose plugin is installed and cannot be loaded is then a
    deployment fault naming it, and one whose plugin was uninstalled is journalled
    under that name when it is fetched as recorded.
    """

    finder: Finder | None = None
    #: Reads the URLs the plugin claims (`SourcePlugin.claims`). A plugin with a
    #: reader declares what it claims, and one that claims URLs provides a reader.
    reader: Reader | None = None
    collection: CollectionBrowse | None = None

    def __post_init__(self) -> None:
        if self.finder is None and self.reader is None and self.collection is None:
            # A plugin with nothing to offer that still loads would read as a
            # source on every startup line and answer nothing. Declining says why.
            raise ValueError("A plugin's parts need a finder, a reader or a collection; decline with a reason instead.")


@dataclass(frozen=True, slots=True)
class Declined:
    """A factory's answer when this deployment has not configured the plugin.

    Not a failure. The Art Institute's plugin declines when `ARTIC_USER_AGENT` is
    unset, because asking the museum anonymously would misrepresent whoever runs
    this. The reason is logged at startup, so "why is this source missing" is
    answered where the operator first looks.
    """

    reason: str


#: The factory an entry point's `SourcePlugin` carries. It may raise; the loader
#: leaves a plugin whose factory raises out, and says so.
SourceFactory = Callable[[SourceContext], SourceParts | Declined]


@dataclass(frozen=True, slots=True)
class SourcePlugin:
    """The object an `arrt.sources` entry point names."""

    #: The interface major this plugin was written for (`API_VERSION[0]`).
    api_major: int
    create: SourceFactory
    #: Whether a URL is one this plugin's reader reads. **Static: no I/O, and no
    #: configuration**, because Arrt asks it of plugins that declined as well as of
    #: those that loaded. A source this plugin must read, recorded while it was
    #: configured, then reaches a deployment fault naming the plugin and its
    #: reason, rather than a fetch of a page no fetcher can read.
    claims: Callable[[str], bool] | None = None
    #: The museum or archive this plugin answers for, as a curator knows it
    #: ("Tate", not `tate`), shown wherever Arrt names the source (1.4). One
    #: line of plain text; anything else is refused at load and the plugin is
    #: named by its id, as one that declares nothing is. Static, like `claims`:
    #: a plugin that declines is still named by it.
    museum: str | None = None
    #: The interface minor this plugin needs (1.5): the newest capability it
    #: reads. A plugin needing a newer minor than this Arrt provides is refused at
    #: load, naming both versions, rather than loaded to fault on the first call
    #: that reads a field this Arrt does not have. `0` claims nothing past 1.0.
    #: Passing it to an Arrt older than 1.5 is a `TypeError` at import, so a
    #: plugin that must load on one passes it only when `"api_minor" in
    #: SourcePlugin.__dataclass_fields__`.
    api_minor: int = 0
    #: Seconds the host waits for each kind of call into this plugin, where its
    #: default is too short (1.5): any of `"finder"` (`find_images`), `"reader"`
    #: (`read`), `"preview"` (`fetch_preview`) and `"browse"`, each above zero and
    #: at most the host's ceiling of 3,600. A kind not named keeps the default: 60
    #: for a finder or a reader, 30 for a preview, 120 for a browse. A call past
    #: its deadline is "could not be asked". Anything else declared here (another
    #: key, a value out of bounds) leaves the plugin out at load, named. Static,
    #: like `claims`: declare the worst a call can take within the plugin's own
    #: bounds, because the host stops waiting there.
    deadlines: Mapping[str, float] | None = None
    #: Which of this plugin's requests the host tells Heresay about (1.7): a
    #: `TellFetch` for a request that reads a record, a `TellSearch` for one that
    #: searches the museum, or `None` for one that is not told. A request the label does not mark is never told, so a plugin
    #: without one tells nothing. Only a text response is told whatever the label
    #: says: an image, a tile or a preview never is. Static, like `claims`, and
    #: asked of every request the plugin sends on the host's transport, so it
    #: must be cheap. A label that raises tells nothing about that request, and
    #: the request goes on. A request's address is told whole (a search's scope
    #: is every parameter but its query), so a label answers `None` for one whose
    #: address carries a key or any other secret. Only a GET is told as a fetch,
    #: since a told fetch carries no body.
    tells: Label | None = None
