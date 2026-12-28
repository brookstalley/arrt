"""The interface a source plugin is written against, and the only one.

A plugin imports from here and nowhere else in `arrt`. Everything below is
re-exported from where Arrt keeps it, and anything a plugin reaches for elsewhere
in `arrt` is not part of the interface and may change in any release
(`source-plugins.md` § Versioning and errors). The built-in plugins beside this
file are held to the same rule by a test, because they are the examples an author
copies; the guide for writing one is `docs/source-plugins.md`.

The contracts each type carries are in its own docstring, not here: a copy here
would be a second statement free to disagree with the first.

**Testing a plugin as the host runs it** is `arrt.library.sources.testing`, a
helper for a plugin's own tests, imported by them on its own and never by a
plugin. It is deliberately not exported here: it drives the host's phase two,
pool and acquisition, which a plugin must not reach, and importing this package
does not import it (`source-plugins.md` § Testing).
"""

from arrt.library.acquisition.urls import UrlRefused, check_fetchable
from arrt.library.discovery.browse import (
    BrowseQuery,
    CollectionBrowse,
    CollectionBrowseFailure,
    OfferedGroup,
)
from arrt.library.discovery.images import (
    DEFAULT_PREVIEW_MAX_BYTES,
    Finder,
    FoundImage,
    FoundPage,
    ImageQuery,
    ImageQueryUnanswerable,
    ImageSearchFailure,
    LinkGone,
    retry_after,
)
from arrt.library.registry import ItemId, Registry, RegistryUnavailable
from arrt.library.sources.iiif import CanvasImage, ImageService, jpeg_tiles, manifest_images, manifest_metadata
from arrt.library.sources.plugin import (
    API_VERSION,
    Audience,
    Declined,
    OutgoingRequest,
    SearchHit,
    SourceContext,
    SourceFactory,
    SourceParts,
    SourcePlugin,
    TellFetch,
    TellSearch,
)
from arrt.library.sources.previews import IMAGE_HEAD_BYTES, ImageGone, jpeg_size, read_image_size, read_preview
from arrt.library.sources.reading import FetchLocator, JpegTiles, LocatorKind, Reader
from arrt.library.sources.record_text import MakerLife, height_by_width, maker_life, one_line, own_size
from arrt.persistence.records import AcquisitionMethod, RecordFacts, RightsStatus, SourceClass, TextCredit

__all__ = [
    "API_VERSION",
    "DEFAULT_PREVIEW_MAX_BYTES",
    "IMAGE_HEAD_BYTES",
    "AcquisitionMethod",
    "Audience",
    "BrowseQuery",
    "CanvasImage",
    "CollectionBrowse",
    "CollectionBrowseFailure",
    "Declined",
    "FetchLocator",
    "Finder",
    "FoundImage",
    "FoundPage",
    "ImageGone",
    "ImageQuery",
    "ImageQueryUnanswerable",
    "ImageSearchFailure",
    "ImageService",
    "ItemId",
    "JpegTiles",
    "LinkGone",
    "LocatorKind",
    "MakerLife",
    "OfferedGroup",
    "OutgoingRequest",
    "Reader",
    "RecordFacts",
    "Registry",
    "RegistryUnavailable",
    "RightsStatus",
    "SearchHit",
    "SourceClass",
    "SourceContext",
    "SourceFactory",
    "SourceParts",
    "SourcePlugin",
    "TellFetch",
    "TellSearch",
    "TextCredit",
    "UrlRefused",
    "check_fetchable",
    "height_by_width",
    "jpeg_size",
    "jpeg_tiles",
    "maker_life",
    "manifest_images",
    "manifest_metadata",
    "one_line",
    "own_size",
    "read_image_size",
    "read_preview",
    "retry_after",
]
