"""Turning a catalogued work's source into a held original.

This is the operation the fetch paths exist to serve, and everything policy-shaped
lives here rather than in them: which source is used, whether there is room to
start, what a failure is recorded as, and what is reclaimed afterwards. The
modules beside this one know how to get bytes; none of them knows what a work is.

**Every outcome is recorded, including the ones that are not failures.** A tiled
fetch that returns most of its tiles produces a usable image with gaps, which the
catalogue records as `partial_tiles` — a normal outcome, not an error — and the
work goes on the wall. Recording that faithfully is what lets a curator ask for a
re-fetch later on evidence rather than on suspicion.

**A refusal is data about a source, not a fault in the process.** A URL the fetch
policy rejects, a body over the ceiling, a museum that has gone away: each records
a failed fetch against the source and returns, so one bad source in a batch never
ends the pass over the works behind it. The things that *do* raise are the ones no
source is responsible for — the binary being absent, the disk being too full to
start, and a provider whose URLs need resolving having no resolver wired — because
retrying the work cannot fix any of them. The dividing line is not severity but
blame: a `failed` row against a URL that is perfectly good sends whoever reads it
to a museum to look for a problem that is in this deployment.
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Final

from PIL import Image

from arrt import atomic
from arrt.library.acquisition.dezoomify import (
    DezoomifyUnavailable,
    TileCacheSweep,
    TileFetcher,
    TileOutcome,
    reclaim_tile_cache,
    sweep_tile_cache,
    tile_fetch,
)
from arrt.library.acquisition.direct import StreamOpener, direct_fetch
from arrt.library.acquisition.master import JPEG_QUALITY
from arrt.library.acquisition.space import NotEnoughSpace, require_free_space
from arrt.library.acquisition.urls import Resolver, UrlRefused, check_fetchable, system_resolver
from arrt.library.discovery.images import ImageSearchFailure, LinkGone
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.imaging import REDUCIBLE, ImageHeader, decodes_at_most, inspect, reduce_jpeg
from arrt.library.sources.loading import PluginFaulted, Route
from arrt.library.sources.names import museum_name
from arrt.library.sources.reading import FetchLocator, JpegTiles, LocatorKind
from arrt.logs import scrub
from arrt.persistence.records import AcquisitionMethod, FailureKind, FetchOutcome, FetchStatus, Original, Source
from arrt.services.errors import ServiceError

log = logging.getLogger(__name__)

#: What a work's master image is called on disk. The work's own id, because a
#: title is not unique, not stable, and not a filename — the 2024 tree keyed files
#: by title and could not hold two works with the same name.
_FILENAME: Final[str] = "{artwork_id}.jpg"

#: What an image that replaces a whole one is called: by its own bytes too, so the
#: one it replaces keeps its file and can be gone back to.
_REPLACEMENT_FILENAME: Final[str] = "{artwork_id}-{content_hash:.16}.jpg"


class SourcePluginUnavailable(RuntimeError):
    """A source needs a plugin that is installed here and not loaded.

    The plugin claims the source's URL, so it is the only thing that can read
    it, and it declined or failed at startup. No source is at fault and retrying
    the work cannot help, so this reaches the caller as a deployment fault rather
    than a failed fetch, which would send whoever reads it to a museum that is
    fine. The message carries the plugin's own reason, which names the setting.
    """


class SourceRefused(ServiceError):
    """No source of the work could be chosen to fetch from: a refusal about the work, which `kind` names.

    Raised rather than recorded, since no source was fetched to record it
    against; the acquisition queue records it as the work's failure, under its kind.
    """

    def __init__(self, message: str, *, kind: FailureKind) -> None:
        super().__init__(message)
        self.kind = kind


#: The conditions acquisition **raises for rather than records**, gathered so the
#: journal line below follows the condition instead of the caller. Every one of
#: them breaks acquisition for the whole deployment rather than for one source: a
#: full disk, a missing binary, a provider whose image service cannot be asked.
#:
#: Membership here is the same judgement `_record_failure` is the other side of.
#: A new raise-rather-record condition belongs in this tuple, **with a remedy in
#: `DEPLOYMENT_REMEDIES`**, and a condition that turns out to be one source's
#: fault belongs in neither. Public because the acquisition queue pauses on
#: exactly these.
DEPLOYMENT_FAULTS: Final[tuple[type[Exception], ...]] = (
    NotEnoughSpace,
    DezoomifyUnavailable,
    SourcePluginUnavailable,
)

#: What an operator changes to make each deployment fault stop, keyed by the
#: condition's name as the queue's pause and `acquisition.deployment_fault`
#: carry it. Held here, beside the conditions, so the Work page, Activity › Queue
#: and MCP say the same sentence: a remedy written at each surface is three
#: chances to drift, and the one that drifts is the one an operator reads.
DEPLOYMENT_REMEDIES: Final[Mapping[str, str]] = {
    # In the household's words, as the host's faults below are: the Work page and
    # Activity › Queue show it, and whoever reads it there frees the disk. The
    # reserve it falls short of is a setting, and a household page names none.
    NotEnoughSpace.__name__: (
        "The disk the library is kept on is short of free space. Free some space on it: the queue tries again every "
        "15 minutes and carries on by itself once there is room. No work is counted as failed meanwhile."
    ),
    # These two are the server's setup, which only whoever looks after the
    # server can change; the household is told so and is told where to look,
    # and the settings themselves are the setup notes' (`.env.example`) and the
    # journal's (`acquisition.deployment_fault`), never a household page's.
    DezoomifyUnavailable.__name__: (
        "This server is not set up to fetch pictures a museum serves in tiles: the program that fetches them, "
        "dezoomify-rs, is not installed where Arrt looks for it. Whoever looks after the server installs it; the "
        "queue tries again every 15 minutes. Every source fetched in tiles is affected, and no source is at fault."
    ),
    SourcePluginUnavailable.__name__: (
        "The museum's source plugin is installed and not set up on this server, so its works cannot be fetched. "
        "Whoever looks after the server sets it up: System › Status lists the plugin and what it is missing. Every "
        "source that plugin reads is affected, and no source is at fault."
    ),
    # The host's faults the acquisition queue pauses on when one surfaces
    # mid-work (`queue._is_host_fault`), keyed by the name its pause carries: the
    # `errno` for a disk, since an `OSError` by its type name is any surprise
    # (`note_error` pauses on those, and they have no remedy to invent). Said in
    # the household's words: whoever reads these looks after the disk, not the
    # configuration.
    "ENOSPC": (
        "The disk the library is kept on is full. Free some space on it: the queue tries again every 15 minutes "
        "and carries on by itself once there is room. No work is counted as failed meanwhile."
    ),
    "EROFS": (
        "The disk the library is kept on can no longer be written to, which usually means the disk has a fault. "
        "Have the disk checked: the queue tries again every 15 minutes and carries on by itself once it can write. "
        "No work is counted as failed meanwhile."
    ),
    "StorageFault": (
        "The library's database could not be written: something else has it locked, or the disk under it has a "
        "fault. Close anything else that has the library open, or restart Arrt: the queue tries again every 15 "
        "minutes and carries on by itself once it can write. No work is counted as failed meanwhile."
    ),
}


def remedy_for(condition: str) -> str | None:
    """What an operator changes to clear a deployment fault, by the condition's name; None for anything else."""
    return DEPLOYMENT_REMEDIES.get(condition)


def _journal_deployment_fault(exc: Exception, *, artwork_id: str) -> None:
    """Journal a fault that is the deployment's rather than the caller's.

    These refusals reach the caller as an exception, and a tool boundary answers
    it with a failure envelope and **no log line** — correct for the ordinary
    case, where a bad id is the caller's problem and the caller is told. It is
    wrong here: a missing binary, a full disk or an unset user agent breaks
    *every* acquisition in the deployment, and the only person who can fix it is
    the operator, who is not holding the result.

    **Emitted here rather than at a surface, so the signal follows the condition
    and not the route in.** In the MCP binding it would be harmless only while MCP was the sole caller: a
    browser acquisition route would inherit the refusal without the journal line
    and leave an operator debugging "nothing acquires" on a full disk against
    silence — the exact failure this event exists to break. A surface still owns
    the operator-facing *remedy*, which is a different thing and belongs where
    the words are written.

    `condition` is the exception's own type name, so the journal cannot drift
    from what was actually raised.
    """
    log.error(
        "acquisition refused before it started: %s",
        exc,
        extra={
            "event": "acquisition.deployment_fault",
            "condition": type(exc).__name__,
            "artwork_id": artwork_id,
        },
    )


class AcquisitionOutcome(Enum):
    """How an attempt ended, from the catalogue's point of view."""

    ACQUIRED = "acquired"
    PARTIAL = "partial"
    FAILED = "failed"
    #: The fetch worked and was refused anyway, because promoting it would have
    #: lowered the quality of the image the work already holds, or because it was
    #: asked for as a better scan and is not one. Distinct from
    #: `FAILED` on purpose: the source answered correctly, and recording this as a
    #: failure would put a `failed` status on a working source and send whoever
    #: reads it to a museum that is fine.
    KEPT_HELD = "kept_held"


@dataclass(frozen=True, slots=True)
class AcquisitionResult:
    """What happened, in terms a curator or an agent can act on."""

    artwork_id: str
    source_id: str
    outcome: AcquisitionOutcome
    detail: str
    relative_path: str | None = None
    byte_size: int = 0
    width: int | None = None
    height: int | None = None
    #: What the fetch said, as the source's `last_fetch_outcome` records it.
    #: `FAILED` for an attempt that recorded nothing finer.
    fetch_outcome: FetchOutcome = FetchOutcome.FAILED
    #: The source plugin whose reader answered, when one did.
    plugin: str | None = None
    #: What kind of failure a failed attempt met (`FailureKind`), when it was one
    #: the queue's schedule retries; what Activity › Queue groups it by.
    failure_kind: FailureKind | None = None

    @property
    def acquired(self) -> bool:
        """Whether *this attempt* is the one the work's held image came from.

        `KEPT_HELD` is deliberately false here even though the work does hold an
        image afterwards: the one caller is the tile-cache reclaim, and reclaiming
        on a refused promotion would throw away the tiles of the very fetch that
        was told to try again. "The work has an image" and "this attempt produced
        it" are different questions, and only the second one has callers.
        """
        return self.outcome in (AcquisitionOutcome.ACQUIRED, AcquisitionOutcome.PARTIAL)


def size_held(offered: tuple[int, int], method: AcquisitionMethod, *, ceiling: int) -> tuple[int, int]:
    """The size a scan offered at this one is held at, under the `ceiling` a side (`tile_max_pixels`).

    A tiled image is kept at sizes that halve, and the fetch assembles the largest that
    fits: 9,043 px came back at 4,521 (Chicago's *Silver Sun*, 2026-12-29). Any other is
    fetched whole and reduced to the ceiling itself, which is done only to a JPEG: one in
    another format is refused when it comes (`REDUCIBLE`), and no source says beforehand
    which it will send.
    """
    width, height = offered
    longest = max(width, height)
    if longest <= ceiling:
        return offered
    if method is AcquisitionMethod.DEZOOMIFY:
        while max(width, height) > ceiling:
            width, height = width // 2, height // 2
        return width, height
    return round(width * ceiling / longest), round(height * ceiling / longest)


@dataclass(frozen=True, slots=True)
class AcquisitionSettings:
    """Where acquisition writes, what it may spend, and what it refuses.

    Passed in for the reason every settings object in the server is: a service
    that resolved its own configuration could not be handed a second deployment
    in a test, and would make every caller share one.
    """

    art_root: Path
    originals_path: Path
    tile_cache_path: Path
    user_agent: str
    tile_binary: str
    #: The pixel ceiling, per side, on **both** fetch routes: the tiled fetch
    #: assembles no more, and a direct fetch's image over it is reduced to it if
    #: it is a JPEG and refused if not (`_bounded`).
    tile_max_pixels: int
    tile_timeout_seconds: int
    max_image_bytes: int
    min_free_bytes: int

    def __post_init__(self) -> None:
        """Refuse a tree outside `ART_ROOT` at wiring time rather than mid-fetch.

        Every catalogue path is relative to `ART_ROOT`, so an original written
        anywhere else has no representable path. Caught here it names both
        directories at startup; caught where the row is written it is a
        `ValueError` from `relative_to` thrown partway through an acquisition.
        """
        for directory in (self.originals_path, self.tile_cache_path):
            if not directory.is_relative_to(self.art_root):
                raise ServiceError(f"The acquisition directory at {directory} must sit inside ART_ROOT at {self.art_root}.")


@dataclass(frozen=True, slots=True)
class _Bounded:
    """A staged image within the pixel ceiling, and, when it was reduced to it, what had arrived."""

    staged: Path
    header: ImageHeader
    #: The size and format that arrived, when they were over the ceiling.
    reduced_from: str | None = None


class AcquisitionService:
    """Acquire the master image for a catalogued work."""

    def __init__(
        self,
        catalogue: CatalogueService,
        settings: AcquisitionSettings,
        *,
        open_stream: StreamOpener,
        route: Callable[[str, str | None], Route],
        resolve: Resolver = system_resolver,
        fetch_tiles: TileFetcher = tile_fetch,
    ) -> None:
        self._catalogue = catalogue
        self._settings = settings
        #: Which plugin a source's URL needs, and its reader if that plugin is
        #: loaded (`SourceRoster.route`). **Required rather than defaulted:** a
        #: default that claimed nothing is indistinguishable from correctly wired
        #: plugins right up to the moment a museum source fails, which is the trap
        #: this product has been bitten by twice.
        self._route = route
        #: Injected for the same reason `PreviewCache` injects its fetch: the
        #: transport belongs behind the image seam, and a service that also made
        #: HTTP requests could not be exercised without a network.
        self._open_stream = open_stream
        #: The other half of the same seam. Deciding whether a host is publicly
        #: routable is not answerable without asking what it resolves to, so the
        #: policy reaches DNS — and a service that reached it unconditionally
        #: would make every rule above it depend on the network the suite runs
        #: on, including the rules that have nothing to do with hosts.
        self._resolve = resolve
        #: The tiled path's fetch, as `open_stream` is the direct path's: the
        #: real `dezoomify-rs` unless a caller hands in another. The plugin-testing
        #: helper (`library/sources/testing.py`) hands in one that stops where
        #: the host would fetch, so neither path can run a fetch inside a plugin
        #: author's tests whatever the private methods here are called.
        self._fetch_tiles = fetch_tiles

    @property
    def max_side(self) -> int:
        """The most pixels a side an image is held at (`size_held`)."""
        return self._settings.tile_max_pixels

    def on_disk(self, relative_path: str) -> bool:
        """Whether a file a row records, relative to the art root, is there: what a restore without its images lacks."""
        return (self._settings.art_root / relative_path).is_file()

    def sweep_tile_cache(self, *, keep: Callable[[str], bool], now: datetime) -> TileCacheSweep:
        """Remove every source's cached tiles but those `keep` names, by id, that changed in the last week.

        Which sources keep theirs is the queue's to say (`AcquisitionQueue.sweep_tile_cache`):
        it alone knows which works it will fetch again on its own.
        """
        return sweep_tile_cache(self._settings.tile_cache_path, keep=keep, now=now)

    def acquire(self, artwork_id: str, *, source_id: str | None = None, better_only: bool = False) -> AcquisitionResult:
        """Fetch this work's image and record what came back.

        `source_id` names which source to use; omitting it takes the work's
        primary, and a work with no primary source is a refusal rather than a
        guess — "which of these is the right one" is exactly the judgement
        acceptance already made, and re-making it here could silently disagree.

        `better_only` is a fetch asked for as a better scan of the image held:
        what comes back replaces it only if it is whole and bigger, whatever its
        source said of its size.
        """
        try:
            return self._acquire(artwork_id, source_id=source_id, better_only=better_only)
        except DEPLOYMENT_FAULTS as exc:
            _journal_deployment_fault(exc, artwork_id=artwork_id)
            raise

    def _acquire(self, artwork_id: str, *, source_id: str | None, better_only: bool) -> AcquisitionResult:
        source = self._select_source(artwork_id, source_id=source_id)

        # Before anything is fetched, and before the URL is even looked at: a disk
        # with no headroom is not a fact about this source, and checking it after
        # a 900 MB download would be checking it too late to prevent anything.
        require_free_space(self._settings.originals_path, required_bytes=self._settings.min_free_bytes)

        destination = self._settings.originals_path / _FILENAME.format(artwork_id=artwork_id)
        # The provider only helps name a plugin whose claims could not be read;
        # every URL a loaded or declined plugin claims is routed by the URL alone.
        route = self._route(source.url, source.provider)
        if route.plugin is not None and route.reader is None:
            # Raised rather than recorded, like a missing tile binary: the plugin
            # that reads this URL is installed and not loaded, no source is at
            # fault, and retrying the work cannot fix it.
            raise SourcePluginUnavailable(
                route.unavailable or f"the {museum_name(route.plugin, route.museum)} source plugin is not loaded"
            )
        if route.reader is not None:
            return self._acquire_read(
                source,
                plugin=route.plugin or "",
                declared=route.museum,
                read=route.reader.read,
                destination=destination,
                better_only=better_only,
            )
        if source.provider and not route.plugin:
            # Fetched as recorded: no installed plugin claims this URL. Ordinary
            # for a 2024 seed row (`google_arts_culture` was never a plugin) and for
            # a Commons image URL; logged so a source whose plugin was uninstalled
            # is traceable, since nothing can tell that case from the first two.
            log.info(
                "fetching a source as recorded: no installed plugin claims its URL",
                extra={"event": "acquisition.unclaimed", "provider": source.provider, "source_id": source.id},
            )
        if source.acquisition_method is AcquisitionMethod.DEZOOMIFY:
            # The recorded URL is the one the tile fetcher reads. It is checked
            # here because it is about to be fetched; a URL a reader resolved is
            # checked in `_acquire_read` for the same reason.
            try:
                url = check_fetchable(source.url, resolve=self._resolve)
            except UrlRefused as exc:
                return self._record_failure(source, f"the source URL was refused: {exc}", kind=FailureKind.URL_REFUSED)
            return self._acquire_tiled(source, url=url, destination=destination, better_only=better_only)
        if source.acquisition_method is AcquisitionMethod.DIRECT_HTTP:
            # Checked here rather than before the dispatch, and the difference is
            # not tidiness. `Source.url` identifies the object and is *not*
            # necessarily fetchable — for a provider whose tiles are resolved,
            # nothing ever fetches it. Gating every method on it charged a DNS
            # lookup for an address no tiled fetch would use, and recorded "the
            # source URL was refused" against a source whose provenance link
            # being unreachable says nothing about whether its image can be got.
            # That `failed` row is exactly the misattribution the resolution seam
            # exists to prevent. This is the one path that really does fetch it.
            try:
                url = check_fetchable(source.url, resolve=self._resolve)
            except UrlRefused as exc:
                return self._record_failure(source, f"the source URL was refused: {exc}", kind=FailureKind.URL_REFUSED)
            return self._acquire_direct(source, url=url, destination=destination, better_only=better_only)
        # `api` is a declared method with no producer: nothing in this deployment
        # records a source that carries it, because the one museum client in the
        # product resolves to tiled URLs. Saying so is the honest answer — a path
        # that guessed at a shape no source has would be a fetch nobody could
        # have tested against a real response.
        return self._record_failure(
            source,
            f"no fetch path is built for acquisition_method={source.acquisition_method.value!r}; "
            "no source in this deployment records it",
            kind=FailureKind.NO_FETCH_PATH,
        )

    def _acquire_read(
        self,
        source: Source,
        *,
        plugin: str,
        declared: str | None,
        read: Callable[[str], FetchLocator],
        destination: Path,
        better_only: bool,
    ) -> AcquisitionResult:
        """Fetch a source whose URL a loaded plugin's reader claims, the way the reader says.

        The recorded URL identifies the object; what is fetched is what the reader
        answers, which for a museum serving IIIF is its image service and not the
        page. `check_fetchable` runs on the answer, because the answer is the
        address this path fetches and no record holds it. The recorded URL is not
        checked: gating a fetch on a provenance link nobody fetches recorded
        failures against sources that were never at fault.
        """
        # The museum, not the plugin id: these sentences are recorded against
        # the source and read by a curator.
        museum = museum_name(plugin, declared)
        try:
            locator = read(source.url)
        except ImageSearchFailure as exc:
            detail, outcome = _read_failure(exc, museum)
            return self._record_failure(source, detail, outcome, plugin)
        if locator.kind is LocatorKind.NONE:
            return self._record_failure(
                source,
                f"the {museum} plugin found no image for this source: {locator.reason}",
                FetchOutcome.NONE_HELD,
                plugin,
            )
        try:
            url = check_fetchable(locator.url or "", resolve=self._resolve)
        except UrlRefused as exc:
            return self._record_failure(
                source,
                f"the address the {museum} plugin read was refused: {exc}",
                FetchOutcome.FAILED,
                plugin,
                kind=FailureKind.URL_REFUSED,
            )
        if url != source.url:
            # Logged because the fetch that follows is against an address no
            # record holds: without this line a failed fetch cannot be attributed
            # to a bad read versus a holder that went away, and the recorded
            # failure names only the URL the source carries.
            log.info(
                "read a source's URL into what to fetch",
                extra={
                    "event": "acquisition.source_read",
                    "provider": source.provider,
                    "plugin": plugin,
                    "source_id": source.id,
                    "recorded_url": scrub(source.url),
                    "fetch_url": scrub(url),
                    "locator": locator.kind.value,
                    # How the tiles are asked for, which `fetch_url` does not say. Names
                    # only: a header's value is who is calling.
                    "jpeg_tiles": locator.jpeg is not None,
                    "headers": [name for name, _ in locator.headers],
                },
            )
        if locator.kind is LocatorKind.TILES:
            return self._acquire_tiled(
                source, url=url, destination=destination, better_only=better_only, jpeg=locator.jpeg, headers=locator.headers
            )
        return self._acquire_direct(source, url=url, destination=destination, better_only=better_only)

    def _acquire_tiled(
        self,
        source: Source,
        *,
        url: str,
        destination: Path,
        better_only: bool,
        jpeg: JpegTiles | None = None,
        headers: Sequence[tuple[str, str]] = (),
    ) -> AcquisitionResult:
        # Its own directory per source, which is what makes the reclaim below
        # precise: one shared cache could only ever be emptied wholesale, taking
        # the tiles of a fetch that is still worth resuming.
        tile_cache = self._settings.tile_cache_path / source.id
        # `DezoomifyUnavailable` is deliberately allowed to propagate rather than
        # recorded against the source: no URL is at fault, and a `failed` row here
        # would send whoever reads it to a museum rather than to the deployment
        # that is missing a binary.
        result = self._fetch_tiles(
            url,
            destination=destination,
            tile_cache=tile_cache,
            binary=self._settings.tile_binary,
            user_agent=self._settings.user_agent,
            max_width=self._settings.tile_max_pixels,
            max_height=self._settings.tile_max_pixels,
            timeout_seconds=self._settings.tile_timeout_seconds,
            jpeg=jpeg,
            headers=headers,
        )

        if not result.usable:
            return self._record_failure(source, result.detail, kind=result.kind)

        status = FetchStatus.OK if result.outcome is TileOutcome.COMPLETE else FetchStatus.PARTIAL_TILES
        recorded = self._record_success(
            source,
            staged=result.path,
            destination=destination,
            byte_size=result.byte_size,
            content_hash=_hash_file(result.path),
            status=status,
            detail=result.detail,
            better_only=better_only,
        )
        if recorded.outcome is not AcquisitionOutcome.FAILED and result.outcome is TileOutcome.COMPLETE:
            # After the image is held, not before: a promotion that fails on
            # unreadable bytes leaves the work wanting a retry, and the tiles are
            # what makes that retry cheap. Reclaimed only when there is genuinely
            # nothing left to resume, as when every tile came and the image was
            # no better than the one held.
            reclaim_tile_cache(tile_cache)
        return recorded

    def _acquire_direct(self, source: Source, *, url: str, destination: Path, better_only: bool) -> AcquisitionResult:
        result = direct_fetch(
            url,
            destination=destination,
            open_stream=self._open_stream,
            max_bytes=self._settings.max_image_bytes,
        )
        if not result.usable:
            return self._record_failure(source, result.detail, kind=result.kind)
        return self._record_success(
            source,
            staged=result.path,
            destination=destination,
            byte_size=result.byte_size,
            content_hash=result.content_hash,
            status=FetchStatus.OK,
            detail=result.detail,
            better_only=better_only,
        )

    def _record_success(
        self,
        source: Source,
        *,
        staged: Path | None,
        destination: Path,
        byte_size: int,
        content_hash: str | None,
        status: FetchStatus,
        detail: str,
        better_only: bool,
    ) -> AcquisitionResult:
        """Promote a staged fetch to the held original, or discard it and say why.

        **Nothing before this point may touch `destination`, and this is why.** A
        re-fetch is an ordinary operation — the surface actively invites one after
        a partial result — so a failing retry must cost the work nothing. Both
        fetch paths therefore stage, and the file the work is displaying is
        replaced only once the new bytes have been proved readable. Otherwise a
        failed retry leaves an `Original` row naming a file that was deleted to
        make room for bytes that never arrived, and the tool tip promising "a
        failed fetch replaces nothing" is false at exactly the moment a curator
        relies on it.

        **The same promise has a second half, and staging alone does not keep
        it.** A fetch that succeeds *partially* is not a failure and reaches this
        method with usable bytes — so before staging was ever involved, a gappy
        re-fetch would promote straight over a complete master a work was already
        displaying. A retry is the operation most likely to produce one, because
        the surface recommends retrying after a partial result. So quality is
        compared here, and a result that would lower it is discarded with the held
        image untouched.

        **A whole image is never overwritten.** What replaces it is given a file
        of its own, and the one replaced is kept, row and file, until the next
        replacement, so a scan that turns out worse to look at can be gone back
        from (`CatalogueService.exchange_original`).
        """
        assert staged is not None  # noqa: S101 -- guarded by `usable` above
        assert content_hash is not None  # noqa: S101 -- guarded by `usable` above
        # Derived rather than passed alongside `status`. Both call sites computed
        # it from `status` by the same rule, and taking the pair made the
        # disagreement representable — `status=OK` with `outcome=PARTIAL` would
        # have recorded a complete Original while telling the caller it had gaps,
        # and nothing rejected it. Made unrepresentable here while there are two
        # fetch paths rather than after a third arrives.
        outcome = AcquisitionOutcome.ACQUIRED if status is FetchStatus.OK else AcquisitionOutcome.PARTIAL
        # The fine outcome of a fetch that held an image is its coarse status by
        # another name (`FetchOutcome.OK`, `PARTIAL_TILES`).
        fetched = FetchOutcome(status.value)
        if refusal := self._would_lower_quality(source.artwork_id, incoming=status, better_only=better_only):
            _discard(staged)
            return self._kept_held(source, status=status, refusal=refusal)
        try:
            bounded = self._bounded(staged=staged, destination=destination)
        except Image.DecompressionBombError:
            # An image, and one with more pixels than this process decodes:
            # Pillow refuses to open it at all, so it cannot be reduced. Told
            # apart from bytes that are no image, because the museum served a
            # real picture and a smaller one of it would be held.
            _discard(staged)
            return self._record_failure(
                source,
                f"the fetched image has more pixels than this server decodes (more than {decodes_at_most()})",
                kind=FailureKind.TOO_LARGE,
            )
        except Exception as exc:  # prawduct:allow prawduct/broad-except -- attacker-influenced bytes, reported not raised
            if isinstance(exc, OSError) and exc.errno in atomic.DISK_FAULT_ERRNOS:
                # The reduction's write met a full or read-only disk: the disk's
                # fault, which the queue pauses on, never this source's.
                _discard(staged)
                raise
            # Bytes arrived and are not an image this process can read. A failed
            # acquisition rather than a held original: a row naming an undecodable
            # file passes every later check by size and fails at render time.
            #
            # Broad on purpose. The imaging seam raises what Pillow raises, and
            # that is deliberately not one family — `UnidentifiedImageError` and a
            # truncated file give `OSError`, a `La`-mode image gives `ValueError`,
            # and an image engineered to exhaust memory gives
            # `DecompressionBombError`, which derives straight from `Exception`
            # and is answered by name above. These bytes came from a URL
            # discovery found, which the security model treats as
            # attacker-influenceable, so a narrower catch would let a chosen
            # failure escape, orphaning the staged file and failing the call
            # instead of the work.
            # Logged with its type and traceback before it becomes a recorded
            # fetch failure. Without this a `TypeError` from a future edit to
            # the imaging seam reads in the journal as a museum serving bad
            # bytes, and the one thing that would identify it as ours is
            # nowhere. `direct.py` waives the same rule and logs the same way.
            log.warning(
                "measuring the fetched image for %s raised %s",
                source.artwork_id,
                type(exc).__name__,
                exc_info=True,
                extra={
                    "event": "acquisition.unreadable",
                    "artwork_id": source.artwork_id,
                    "provider": source.provider,
                    "error": type(exc).__name__,
                },
            )
            _discard(staged)
            return self._record_failure(source, f"the fetched bytes are not a readable image: {exc}", kind=FailureKind.UNREADABLE)
        if isinstance(bounded, str):
            _discard(staged)
            return self._record_failure(source, bounded, kind=FailureKind.TOO_LARGE)
        staged, header = bounded.staged, bounded.header
        width, height = header.width, header.height
        if bounded.reduced_from is not None:
            byte_size = staged.stat().st_size
            content_hash = _hash_file(staged)
            detail = f"{detail}; reduced from {bounded.reduced_from} to the {self._settings.tile_max_pixels} px ceiling"

        held = self._held_on_disk(source.artwork_id)
        if better_only and held is not None and max(width, height) <= max(held.width, held.height):
            _discard(staged)
            return self._kept_held(
                source,
                status=status,
                refusal=(
                    f"the scan came back {width}×{height}, no bigger than the {held.width}×{held.height} image this work "
                    "holds; the held image is kept and nothing was replaced"
                ),
            )
        relative = self._hold(
            source, held, staged, destination, width=width, height=height, size=byte_size, digest=content_hash, status=status
        )
        self._catalogue.record_fetch(source.id, status=status, outcome=fetched)
        if not source.is_primary:
            # The source that produced the held original is what `is_primary`
            # means, so acquiring from a different one moves it rather than
            # leaving the catalogue asserting something that is no longer true.
            self._catalogue.set_primary_source(source.id)
        log.info(
            "acquired %s from %s as %s (%s bytes, %sx%s)",
            source.artwork_id,
            source.provider,
            status.value,
            byte_size,
            width,
            height,
            extra={
                "event": "acquisition.acquired",
                "artwork_id": source.artwork_id,
                "provider": source.provider,
                "outcome": str(status),
                "byte_size": byte_size,
                "width": width,
                "height": height,
                "reduced": bounded.reduced_from is not None,
            },
        )
        return AcquisitionResult(
            artwork_id=source.artwork_id,
            source_id=source.id,
            outcome=outcome,
            detail=detail,
            relative_path=relative,
            byte_size=byte_size,
            width=width,
            height=height,
            fetch_outcome=fetched,
        )

    def _held_on_disk(self, artwork_id: str) -> Original | None:
        """The image the work holds, when its file is there; a row that outlived its file protects nothing."""
        held = self._catalogue.get_original(artwork_id)
        return held if held is not None and self.on_disk(held.relative_path) else None

    def _hold(
        self,
        source: Source,
        held: Original | None,
        staged: Path,
        destination: Path,
        *,
        width: int,
        height: int,
        size: int,
        digest: str,
        status: FetchStatus,
    ) -> str:
        """Make the staged image the one the work holds, and answer its path under the art root.

        In place of an image with missing tiles, of the very same bytes, or of
        none on the disk, nothing is kept: there is nothing there to go back to.
        In place of any other the image replaced is kept with its file, and the
        one kept until now makes way: its file goes, unless acquisition never
        named it.
        """
        keeps = held is not None and held.fetch_status is not FetchStatus.PARTIAL_TILES and held.content_hash != digest
        before = self._catalogue.replaced_original(source.artwork_id)
        if keeps or (before is not None and before.relative_path == self._relative(destination)):
            destination = destination.with_name(_REPLACEMENT_FILENAME.format(artwork_id=source.artwork_id, content_hash=digest))
        # The staged file is whole and synced (both fetch paths sync it), so this
        # is the last step of the shared writer: rename, then sync the directory.
        atomic.promote(staged, destination)
        original = self._catalogue.record_original(
            artwork_id=source.artwork_id,
            source_id=source.id,
            path=self._relative(destination),
            width=width,
            height=height,
            byte_size=size,
            content_hash=digest,
            fetch_status=status,
            keep_replaced=keeps,
        )
        # What the catalogue names is read again: somebody may have gone back to the
        # earlier image while this one was fetched, and its file is then the one kept.
        after = self._catalogue.replaced_original(source.artwork_id)
        named = {original.relative_path} | ({after.relative_path} if after is not None else set())
        for path in {each.relative_path for each in (held, before) if each is not None} - named:
            # Only a file acquisition named itself. One the 2024 library brought
            # may be the only copy there is, so it stays on the disk, unnamed.
            if Path(path).name.startswith(source.artwork_id):
                _discard(self._settings.art_root / path)
        return original.relative_path

    def _relative(self, path: Path) -> str:
        """A file's path as the catalogue records it, from the art root."""
        return str(path.relative_to(self._settings.art_root))

    def _kept_held(self, source: Source, *, status: FetchStatus, refusal: str) -> AcquisitionResult:
        """A fetch that came back and was refused: record that it happened, and that the held image stays.

        The attempt is recorded even though its bytes are thrown away. It
        happened, and `last_fetch_status` means the source's *most recent*
        attempt — so skipping it would leave `sources` showing a fetch date
        that predates the retry a curator was just told to make, and this
        outcome's own notice sends them to that read.

        Recording it cannot weaken the guard, and the reason is the whole
        point of the new column: the comparison reads `Original.fetch_status`
        — a fact about the held bytes — while this writes only the `Source`
        row. The two were one field before, which is exactly how a partial
        came to overwrite a complete master.
        """
        fetched = FetchOutcome(status.value)
        self._catalogue.record_fetch(source.id, status=status, outcome=fetched)
        log.info(
            "kept the held original for %s: %s",
            source.artwork_id,
            refusal,
            extra={
                "event": "acquisition.kept_held",
                "artwork_id": source.artwork_id,
                "provider": source.provider,
                "outcome": str(status),
            },
        )
        return AcquisitionResult(
            artwork_id=source.artwork_id,
            source_id=source.id,
            outcome=AcquisitionOutcome.KEPT_HELD,
            detail=refusal,
            fetch_outcome=fetched,
        )

    def _bounded(self, *, staged: Path, destination: Path) -> _Bounded | str:
        """The staged image held to the pixel ceiling, or why it cannot be: one rule for both fetch routes.

        Within the ceiling it is the image as it came. Over it, a JPEG is reduced
        to it, written to a staging file of its own, and the image that came is
        discarded: the held original is the bounded image, as a tiled fetch's
        already is. Any other format over it is refused, by its size and format,
        because reducing it would mean decoding it whole, which is the hazard the
        ceiling exists for. An original held before the ceiling bounded this
        route is never revisited: rewriting it would change its hash and remake
        every master made from it.

        Raises what the imaging seam raises for bytes it cannot read.
        """
        ceiling = self._settings.tile_max_pixels
        header = inspect(staged)
        if max(header.width, header.height) <= ceiling:
            return _Bounded(staged=staged, header=header)
        served = f"{header.width}×{header.height} {header.format or 'image'}"
        if header.format not in REDUCIBLE:
            return (
                f"the source served a {served}, past the {ceiling} px ceiling; only a JPEG is reduced to the ceiling, "
                "so it was not kept"
            )
        with atomic.staged(destination) as (reduced, into):
            reduce_jpeg(staged, into, max_side=ceiling, quality=JPEG_QUALITY)
        try:
            header = inspect(reduced)
        except BaseException:  # prawduct:allow prawduct/broad-except -- cleanup-and-reraise; the reduced file must not strand
            _discard(reduced)
            raise
        _discard(staged)
        return _Bounded(staged=reduced, header=header, reduced_from=served)

    def _would_lower_quality(self, artwork_id: str, *, incoming: FetchStatus, better_only: bool) -> str | None:
        """Say why this result must not replace the held original, or nothing.

        Only the complete/partial distinction is read. Pixel count deliberately is
        not: a complete fetch from a smaller scan is a legitimate re-acquisition —
        a curator moving a work to a different institution's file — and refusing it
        would have this guard second-guess a choice acceptance already made.

        Two partial results replace each other freely. Neither is authoritative,
        the second may hold more tiles than the first, and no tile count survives
        into either row to compare — so the only honest options are to allow it or
        to freeze the work at its first partial forever. A better scan
        (`better_only`) is a whole one, so there a partial replaces neither.
        """
        if incoming is not FetchStatus.PARTIAL_TILES:
            return None
        held = self._catalogue.get_original(artwork_id)
        if held is None:
            # Nothing to lower. A work's first image is an improvement on no image
            # even with gaps in it, which is why `partial_tiles` is a recorded
            # outcome rather than a refusal.
            return None
        if not self.on_disk(held.relative_path):
            # The row survives its file: a botched sync, a hand-deleted tree, a
            # restore that missed one. Refusing here would protect an image that
            # is not there and leave the work with nothing on the strength of a
            # row — and preparation already treats a missing master as a failure
            # needing a re-acquisition, which is exactly the call being refused.
            # A gappy image beats a dangling row, so this is the same case as
            # holding nothing at all.
            return None
        if held.fetch_status is FetchStatus.PARTIAL_TILES:
            return (
                "the scan came back with missing tiles; the held image is kept and nothing was replaced" if better_only else None
            )
        # `None` lands here with `OK`, and that is the protective reading rather
        # than an oversight: a row written before the column existed cannot be told
        # apart from a complete one, and treating it as partial would let exactly
        # the oldest originals be overwritten by a gappy fetch.
        held_quality = "complete" if held.fetch_status is FetchStatus.OK else "of unrecorded completeness"
        return (
            f"the fetch came back with missing tiles, and this work already holds an image {held_quality}; "
            "the held image is kept and nothing was replaced"
        )

    def _record_failure(
        self,
        source: Source,
        detail: str,
        outcome: FetchOutcome = FetchOutcome.FAILED,
        plugin: str | None = None,
        *,
        kind: FailureKind | None = None,
    ) -> AcquisitionResult:
        # Scrubbed once, here, because every recorded failure passes through and
        # many carry a URL: one a plugin's reader answered, or its words about one.
        # A query string is where a paid source's key travels, and this detail is
        # journalled and shown on the Work page and in MCP.
        detail = scrub(detail)
        # The coarse status from the outcome, never beside it: the one rule
        # joining the two columns (`FetchOutcome.fetch_status`).
        self._catalogue.record_fetch(source.id, status=outcome.fetch_status, outcome=outcome)
        log.info(
            "acquisition of %s from %s failed: %s",
            source.artwork_id,
            source.provider,
            detail,
            extra={
                "event": "acquisition.failed",
                "outcome": str(outcome),
                "plugin": plugin,
                "failure_kind": None if kind is None else str(kind),
            },
        )
        return AcquisitionResult(
            artwork_id=source.artwork_id,
            source_id=source.id,
            outcome=AcquisitionOutcome.FAILED,
            detail=detail,
            fetch_outcome=outcome,
            plugin=plugin,
            failure_kind=kind,
        )

    def _select_source(self, artwork_id: str, *, source_id: str | None) -> Source:
        sources = self._catalogue.list_sources(artwork_id)
        if not sources:
            # No id in it: this sentence is stored as the work's last failure and
            # read on its Work page. The queue groups it with the older
            # "Artwork 'x' …" rows as one cause (`queue._unnamed`).
            raise SourceRefused("The work has no source to acquire from.", kind=FailureKind.NO_SOURCE)
        if source_id is not None:
            for source in sources:
                if source.id == source_id:
                    return source
            raise SourceRefused(f"Source {source_id!r} does not belong to artwork {artwork_id!r}.", kind=FailureKind.NO_SOURCE)
        for source in sources:
            if source.is_primary:
                return source
        if len(sources) == 1:
            # Not a guess: one source is the only source, so naming it changes
            # nothing a curator decided.
            return sources[0]
        raise SourceRefused(
            f"Artwork {artwork_id!r} has {len(sources)} sources and none is primary; name one with source_id.",
            kind=FailureKind.NO_PRIMARY,
        )


def _read_failure(exc: ImageSearchFailure, museum: str) -> tuple[str, FetchOutcome]:
    """What a reader's failure is recorded as, in words and as an outcome: three answers, each retried differently.

    The narrowest first, since `LinkGone` and `PluginFaulted` are both
    `ImageSearchFailure`s, and anything else of that family is the third.
    """
    if isinstance(exc, LinkGone):
        # The holder answered: the page is not there. Settled, not asked again.
        return f"the {museum} plugin read that this source's page is gone: {exc}", FetchOutcome.LINK_GONE
    if isinstance(exc, PluginFaulted):
        # The plugin, not the holder: asking again cannot help until it is replaced.
        fault = type(exc.__cause__).__name__ if exc.__cause__ is not None else "a fault"
        return f"the {museum} plugin faulted while reading this source: {fault}", FetchOutcome.FAULTED
    # The plugin *was* asked and could not answer. That is about this source and
    # this attempt, and says nothing about the image.
    return f"the {museum} plugin could not read this source: {exc}", FetchOutcome.UNASKED


def _hash_file(path: Path | None) -> str:
    """Hash a file the fetch path did not hash while writing it.

    The tiled path cannot: the bytes are assembled by another process, so there
    is no stream to hash as it passes. The direct path hashes while streaming and
    never reaches here.
    """
    import hashlib

    assert path is not None  # noqa: S101 -- only called for a usable result
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _discard(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning(
            "could not remove the unusable image at %s: %s",
            path,
            exc,
            extra={"event": "acquisition.cleanup_failed", "file": path.name, "errno": exc.errno},
        )


__all__ = [
    "DEPLOYMENT_FAULTS",
    "DEPLOYMENT_REMEDIES",
    "AcquisitionOutcome",
    "AcquisitionResult",
    "AcquisitionService",
    "AcquisitionSettings",
    "NotEnoughSpace",
    "SourceRefused",
    "remedy_for",
]
