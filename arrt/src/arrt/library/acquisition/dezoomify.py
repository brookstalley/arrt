"""Driving `dezoomify-rs`, against the contract it actually has.

Every rule below was observed from the installed binary at 2.18.1 rather than read
out of its help text or inherited from the 2024 call site, and two of them
contradict what that call site assumed.

**Exit codes classify nothing.** `0` is returned both for a successful save and
for a run that read no input and wrote no file. `1` is returned both when no tile
could be fetched and when most tiles arrived and a usable image was written. The
two outcomes this product must tell apart — `partial_tiles`, which the catalogue
records as normal, and `failed` — share an exit code, so the classification is made
from the file on disk: absent or empty is a failure, present and non-empty is an
image, and the tile counts in the log say which kind of image it is.

**The success message goes to stderr, and it is a log line rather than an
interface.** The 2024 code parsed the saved filename out of stdout, which is empty
on every non-interactive path — that parse raises on success. Here the output path
is supplied and then stated, so nothing has to be parsed to know where the bytes
went.

**A partial image is kept.** The 2024 code deleted the output on any non-zero exit,
which discarded a real image built from most of its tiles and made
`Source.last_fetch_status = 'partial_tiles'` unreachable in practice.

**The destination is never written or removed here.** The binary fetches to a
staging path beside it, and promoting that is the caller's step. Clearing the
destination up front — which the binary's refusal to overwrite invites — would mean
a re-fetch that then failed had already destroyed the image the work was
displaying, while its `Original` row went on naming the deleted file.

**A full disk is the disk's fault, not the work's.** Observed at 2.18.1 on a
1 MiB volume (2026-11-20): the binary exits 1, its last line is
`[ERROR] Input/Output error: No space left on device (os error 28)`, and it
leaves a truncated, non-empty file, which by the file alone would read as a
partial image. So the `[ERROR]` line's `os error` is read first: a disk fault
(`atomic.DISK_FAULT_ERRNOS`) discards the file and raises the `OSError` the
acquisition queue pauses on, as a direct fetch's full disk does, with words
that say the disk is full.

**The binary is never given a shell, and never an unvalidated argument.** Its input
argument accepts a local path as readily as a URL, so callers pass URLs that have
already been through the fetch policy. `stdin` is closed and `--image-index` is
always supplied, because the binary prompts interactively both when its input is
missing and when a source offers several images — a prompt a service would either
block on or answer with EOF, which it reports as a silent success.

**The binary asks for PNG tiles wherever it may, and one museum refuses them.**
It ranks PNG first among the formats an `info.json` lists or its compliance level
implies (`FORMAT_ORDER`, at 2.18.1 and 2.20.0), and no option names a format. A
source that describes its tiles as JPEG (`JpegTiles`) is therefore given to the
binary as a level 0 `info.json` of this process's own writing, which implies JPEG
alone. That is the one local path it is handed, and nothing a source says chooses it.
"""

import errno
import json
import logging
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Final, Protocol

from arrt import atomic
from arrt.library.sources.reading import JpegTiles
from arrt.persistence.records import FailureKind

log = logging.getLogger(__name__)

#: How the binary announces a partial result. Read to report *how* partial, never
#: to decide whether the fetch worked — that question is answered by the file.
_PARTIAL: Final[re.Pattern[str]] = re.compile(r"Only (\d+) tiles? out of (\d+) could be downloaded")

#: The operating system's error the binary's own `[ERROR]` line ends with, as Rust
#: words an `io::Error`: `… No space left on device (os error 28)` (observed at
#: 2.18.1; the number is this machine's `errno`, which the binary shares).
_OS_ERROR: Final[re.Pattern[str]] = re.compile(r"\(os error (\d+)\)")

#: What a disk fault the binary met is called, in the household's words, by the
#: members of `atomic.DISK_FAULT_ERRNOS`, the set's owner. A member with no
#: words here is said in the system's (`_disk_words`).
_DISK_FAULT_WORDS: Final[dict[int, str]] = {
    errno.ENOSPC: "the disk is full",
    errno.EROFS: "the disk can no longer be written to",
}

#: Which image to take when a source offers several. Always passed: omitting it is
#: what sends the binary to an interactive prompt inside a service.
_IMAGE_INDEX: Final[str] = "0"

#: The document written for a source described as JPEG tiles, in its tile cache. The
#: binary names a cached tile after its URL, so no tile can take this name.
JPEG_TILES_NAME: Final[str] = "arrt-info.json"


class TileOutcome(Enum):
    """What a dezoomify invocation produced, judged from the file it left."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class TileResult:
    """The outcome, and enough detail to record and explain it."""

    outcome: TileOutcome
    path: Path | None
    byte_size: int
    tiles_fetched: int | None
    tiles_expected: int | None
    detail: str
    #: What kind of failure it was (`FailureKind`), for one that holds no image.
    kind: FailureKind | None = None

    @property
    def usable(self) -> bool:
        """Whether an image exists to record, partial or not."""
        return self.outcome in (TileOutcome.COMPLETE, TileOutcome.PARTIAL)


class TileFetcher(Protocol):
    """What fetches a tiled image for acquisition: `tile_fetch`, unless a caller hands in another."""

    def __call__(
        self,
        url: str,
        *,
        destination: Path,
        tile_cache: Path,
        binary: str,
        user_agent: str,
        max_width: int,
        max_height: int,
        timeout_seconds: int,
        referer: str | None = None,
        jpeg: JpegTiles | None = None,
        headers: Sequence[tuple[str, str]] = (),
    ) -> TileResult: ...


class DezoomifyUnavailable(RuntimeError):
    """The binary is not installed or not on `PATH`.

    Distinct from a fetch failure: no source is at fault and retrying the work
    will not help, so the caller reports a deployment problem rather than
    recording a failed fetch against a URL that may be perfectly good.
    """


def tile_fetch(
    url: str,
    *,
    destination: Path,
    tile_cache: Path,
    binary: str,
    user_agent: str,
    max_width: int,
    max_height: int,
    timeout_seconds: int,
    referer: str | None = None,
    jpeg: JpegTiles | None = None,
    headers: Sequence[tuple[str, str]] = (),
) -> TileResult:
    """Fetch a tiled image beside `destination`, reporting what actually arrived.

    Returns the **staged** path, not `destination`. Promoting it is the caller's
    step; see the module docstring.

    `url` must already have passed the fetch policy; nothing here re-checks it,
    because a second opinion in a second place is how the two come to disagree.

    With `jpeg`, `url` is an image service's base URI and its tiles are asked for
    as JPEG; without it, `url` is what the binary reads. `headers` are sent with
    each of its requests, as `FetchLocator` checked them.
    """
    resolved = shutil.which(binary)
    if resolved is None:
        raise DezoomifyUnavailable(f"{binary!r} is not on PATH; tiled acquisition cannot run in this deployment.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    # Beside the destination, never the destination itself — and **the suffix stays
    # last**. The binary picks its output encoder from the file extension, so a
    # path ending `.partial` is refused outright: probed at 2.18.1, it exits 1 with
    # `The file extension ."partial" was not recognized as an image format` and
    # leaves a zero-byte file. Naming it `.<stem>.<token>.partial<suffix>` keeps
    # `.jpg` where the binary looks for it, and the token gives each attempt a
    # name of its own, so two fetches of one work never write one file.
    staged = atomic.staging_path(destination, keep_suffix=True)
    # Observed: given a cache directory that does not exist, the binary warns once
    # per tile and completes with an empty cache — losing exactly the
    # retry-without-refetching this directory exists for, and saying so only in
    # warnings nobody reads.
    tile_cache.mkdir(parents=True, exist_ok=True)
    # The binary refuses to overwrite, and a fresh name is never there to refuse.
    # What an earlier attempt killed mid-fetch left behind is cleared once it is
    # stale — the destination itself is not touched, so the image the work holds
    # is never at risk.
    atomic.sweep_stale(destination)

    argv = [
        resolved,
        "--max-width",
        str(max_width),
        "--max-height",
        str(max_height),
        "--image-index",
        _IMAGE_INDEX,
        "--tile-cache",
        str(tile_cache),
        "--header",
        f"User-Agent: {user_agent}",
    ]
    if referer is not None:
        argv += ["--header", f"Referer: {referer}"]
    for name, value in headers:
        argv += ["--header", f"{name}: {value}"]
    # Two separate guards, because these are two separate bug classes and only one
    # of them is about a shell. Passing each value as its own element is what makes
    # a URL carrying `;`, `$(...)` or a quote inert — it reaches the binary as data,
    # never as anything a shell reads. `--` ends the options, which is what stops the
    # *binary's own parser* reading a URL beginning with `-` as a flag and silently
    # overriding one of the settings above.
    #
    # Nothing reaching here can begin with `-` today: `check_fetchable` refuses any
    # scheme but http/https before this is called, and a `-` string parses to no
    # scheme at all. The fence is here anyway because that is a guarantee held in
    # another module, one caller away — and this URL is remote-derived, composed from
    # the museum's own `config.iiif_url`. Do not drop it as redundant: it is what
    # holds if `ALLOWED_SCHEMES` widens or a second caller arrives unguarded.
    argv += ["--", url if jpeg is None else str(_write_jpeg_tiles(url, jpeg, tile_cache)), str(staged)]

    try:
        completed = subprocess.run(  # noqa: S603 -- argv list, no shell, resolved binary
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        _discard(staged)
        return TileResult(
            outcome=TileOutcome.FAILED,
            path=None,
            byte_size=0,
            tiles_fetched=None,
            tiles_expected=None,
            detail=f"the tile fetch did not finish within {timeout_seconds}s",
            kind=FailureKind.TIMED_OUT,
        )

    messages = completed.stderr.decode("utf-8", errors="replace")
    disk = _disk_fault(messages) if completed.returncode != 0 else None
    if disk is not None:
        # Before the file is judged: what the binary left is truncated, and an
        # image read from it would be recorded as this work's.
        _discard(staged)
        raise OSError(disk, f"{_disk_words(disk)}: the tile fetch could not write the image ({_last_error(messages)})")
    fetched, expected = _tile_counts(messages)
    size = staged.stat().st_size if staged.exists() else 0

    if size <= 0:
        # Observed on total failure: exit 1 *and* a zero-byte file left behind.
        # Recording that path would persist a row naming an empty image, which is
        # the constraint the catalogue enforces on the way in.
        _discard(staged)
        return TileResult(
            outcome=TileOutcome.FAILED,
            path=None,
            byte_size=0,
            tiles_fetched=fetched,
            tiles_expected=expected,
            detail=_failure_detail(messages, completed.returncode),
            kind=FailureKind.TILES_FAILED,
        )

    # The binary's bytes are on the disk before anything names them: the
    # caller's promotion is a rename, and a rename of unsynced bytes can publish
    # an empty file after a power cut.
    atomic.sync_file(staged)

    if fetched is not None and expected is not None and fetched < expected:
        log.info(
            "tile fetch returned %s of %s tiles for %s",
            fetched,
            expected,
            url,
            extra={"event": "acquisition.tiles_partial", "tiles_fetched": fetched, "tiles_expected": expected},
        )
        return TileResult(
            outcome=TileOutcome.PARTIAL,
            path=staged,
            byte_size=size,
            tiles_fetched=fetched,
            tiles_expected=expected,
            detail=f"{fetched} of {expected} tiles arrived; the image has gaps",
        )

    if completed.returncode != 0:
        # An image, a non-zero exit, and no tile counts to read. The binary said
        # something went wrong in wording this code does not recognise — a
        # rephrased message in a later release is the likely cause, and this is
        # the branch that decides what a rephrasing costs.
        #
        # Called PARTIAL rather than COMPLETE deliberately. Complete is the
        # claim that would be *silently* wrong: it records a gappy image as
        # `ok` and reclaims the tiles that would have made the retry cheap.
        # Partial overstates at worst — the work is still held and still shown,
        # and the curator is told a retry may improve it.
        log.warning(
            "tile fetch of %s exited %s with an image and no tile counts",
            url,
            completed.returncode,
            extra={"event": "acquisition.tiles_uncounted", "returncode": completed.returncode},
        )
        return TileResult(
            outcome=TileOutcome.PARTIAL,
            path=staged,
            byte_size=size,
            tiles_fetched=None,
            tiles_expected=None,
            detail=(
                f"the fetch reported a problem this version does not recognise "
                f"(exit {completed.returncode}); the image may have gaps"
            ),
        )

    return TileResult(
        outcome=TileOutcome.COMPLETE,
        path=staged,
        byte_size=size,
        tiles_fetched=fetched,
        tiles_expected=expected,
        detail="every tile arrived",
    )


def reclaim_tile_cache(tile_cache: Path) -> None:
    """Drop a completed work's cached tiles.

    The cache earns its disk only while a fetch might be retried: its whole
    purpose is letting a partial download resume without re-fetching what already
    arrived. Once a work holds a complete image there is nothing left to resume,
    so the tiles are dead weight on the device this deployment's top operational
    risk is about. Kept after a *partial* fetch, which is the one case where they
    are worth exactly what they cost.
    """
    shutil.rmtree(tile_cache, ignore_errors=True)


#: How long a source's cached tiles are kept with nothing in them changing, whatever
#: the queue says of the source: longer than the whole automatic retry schedule
#: (the sum of `queue.RETRY_AFTER`, which a test holds this to), so no retry the
#: schedule makes finds its tiles gone, and short enough that tiles nothing will
#: ask for again leave the disk within the week.
TILE_CACHE_MAX_AGE: Final[timedelta] = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class TileCacheSweep:
    """What one sweep of the tile cache kept and removed: a count of sources' directories, and their bytes."""

    kept: int = 0
    kept_bytes: int = 0
    removed: int = 0
    removed_bytes: int = 0
    #: Entries the sweep meant to remove and could not (a permissions problem, a
    #: read-only mount); each is logged, and the next sweep tries again.
    unremovable: int = 0


def sweep_tile_cache(
    tile_cache: Path, *, keep: Callable[[str], bool], now: datetime, max_age: timedelta = TILE_CACHE_MAX_AGE
) -> TileCacheSweep:
    """Remove every source's cached tiles except those `keep` names that changed within `max_age`.

    Each directory under `tile_cache` is one source's, named by its id
    (`AcquisitionService._acquire_tiled`), and `keep` is asked of that name;
    anything else in it (a file, a directory naming no source) is asked too,
    and kept only if `keep` says so. A directory's age is its newest entry's,
    one level down, which is where the binary writes its tiles: a fetch that
    wrote one tile an hour ago is an hour old, however old the directory is.

    Never raised from: a removal that fails is counted as `unremovable` and
    logged, since one stuck directory must not stop the rest being reclaimed,
    nor the queue that sweeps after each pass. A cache that cannot be listed
    is logged and swept as empty, since the server sweeps it at startup,
    before it serves, and a folder of reclaimable tiles must not keep it from
    serving; the next sweep tries again.
    """
    if not tile_cache.is_dir():
        return TileCacheSweep()
    try:
        entries = sorted(tile_cache.iterdir())
    except OSError as exc:
        log.exception(
            "could not list the tile cache at %s, so nothing in it was swept",
            tile_cache,
            extra={"event": "acquisition.tile_cache_sweep_failed", "errno": exc.errno},
        )
        return TileCacheSweep()
    kept = kept_bytes = removed = removed_bytes = unremovable = 0
    for entry in entries:
        size, newest = _measure(entry)
        if keep(entry.name) and now - newest <= max_age:
            kept, kept_bytes = kept + 1, kept_bytes + size
            continue
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink(missing_ok=True)
        except OSError as exc:
            unremovable += 1
            log.warning(
                "could not remove the cached tiles at %s: %s",
                entry,
                exc,
                extra={"event": "acquisition.tile_cache_unremovable", "entry": entry.name, "errno": exc.errno},
            )
            continue
        removed, removed_bytes = removed + 1, removed_bytes + size
    return TileCacheSweep(kept=kept, kept_bytes=kept_bytes, removed=removed, removed_bytes=removed_bytes, unremovable=unremovable)


def _measure(entry: Path) -> tuple[int, datetime]:
    """An entry's bytes and when it last changed: its own, or for a directory its newest entry's one level down.

    An entry that cannot be read (gone mid-sweep, unreadable) is zero bytes and
    as old as time, so the sweep removes it if it can.
    """
    try:
        own = entry.lstat()
    except OSError:
        return 0, datetime.min.replace(tzinfo=UTC)
    size, newest = own.st_size, own.st_mtime
    if entry.is_dir() and not entry.is_symlink():
        size = 0
        try:
            with os.scandir(entry) as children:
                for child in children:
                    try:
                        found = child.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    size += found.st_size
                    newest = max(newest, found.st_mtime)
        except OSError:
            # A directory that cannot be listed is judged by its own time and
            # counted as empty: the sweep still decides it, and removes it if
            # it is unwanted or old.
            return 0, datetime.fromtimestamp(own.st_mtime, UTC)
    return size, datetime.fromtimestamp(newest, UTC)


def _write_jpeg_tiles(url: str, jpeg: JpegTiles, tile_cache: Path) -> Path:
    """Write the `info.json` that has the binary ask for `url`'s tiles as JPEG, and say where.

    Level 0 implies JPEG and nothing else; level 2 implies PNG whatever `formats`
    says (`dezoomify-cli-findings.md`). `@id` is the URL the caller
    checked, so every tile is asked for under that address.
    """
    path = (tile_cache / JPEG_TILES_NAME).resolve()
    document = {
        "@context": "http://iiif.io/api/image/2/context.json",
        "@id": url,
        "protocol": "http://iiif.io/api/image",
        "width": jpeg.width,
        "height": jpeg.height,
        "tiles": [{"width": jpeg.tile_width, "height": jpeg.tile_height, "scaleFactors": list(jpeg.scale_factors)}],
        "profile": ["http://iiif.io/api/image/2/level0.json", {"formats": ["jpg"], "qualities": ["default"]}],
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _tile_counts(messages: str) -> tuple[int | None, int | None]:
    match = _PARTIAL.search(messages)
    if match is None:
        return None, None
    return int(match.group(1)), int(match.group(2))


def _last_error(messages: str) -> str | None:
    """The binary's own last `[ERROR]` line, without its tag; None when it printed none."""
    lines = [line for line in messages.splitlines() if line.strip()]
    for line in reversed(lines):
        if "[ERROR]" in line:
            return line.split("[ERROR]", 1)[1].strip()
    return None


def _disk_fault(messages: str) -> int | None:
    """The disk fault's `errno` the binary's last `[ERROR]` line names, or None for any other ending.

    Only the `[ERROR]` line: a warning that one tile could not be cached on a
    full disk is followed by a finished image when the output fits, and that
    fetch worked.
    """
    said = _last_error(messages)
    found = None if said is None else _OS_ERROR.search(said)
    if found is None:
        return None
    number = int(found.group(1))
    return number if number in atomic.DISK_FAULT_ERRNOS else None


def _disk_words(number: int) -> str:
    """A disk fault's words: the household's where `_DISK_FAULT_WORDS` has them, else the system's name for the `errno`.

    A lookup that raised here would end the queue's pass with a `KeyError`
    where it pauses on the disk's `OSError`, so a fault added to
    `atomic.DISK_FAULT_ERRNOS` before its words still pauses the queue with a
    sentence.
    """
    words = _DISK_FAULT_WORDS.get(number)
    return words if words is not None else f"the disk refused the write ({os.strerror(number)})"


def _failure_detail(messages: str, returncode: int) -> str:
    """The binary's own last word on why, so a recorded failure is readable."""
    said = _last_error(messages)
    return said if said is not None else f"the tile fetch failed (exit {returncode}) and wrote no image"


def _discard(path: Path) -> None:
    """Remove an unusable output so no later step mistakes it for an image.

    **A removal that fails is logged, not raised**, and the difference is the
    module docstring's promise that one bad source never ends the pass over the
    works behind it. This ran without the guard: a read-only mount or a
    permissions problem turned an unlink into an `OSError` that escaped
    `tile_fetch`, through `_acquire_tiled`, which catches nothing, and ended the
    whole acquisition — over a leftover file, on the path that exists to clean up
    after a failure. The two sibling helpers in `direct.py` and `service.py`
    already caught it; this one is now the same contract rather than the odd one.
    """
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning(
            "could not remove the unusable tile output at %s: %s",
            path,
            exc,
            extra={"event": "acquisition.cleanup_failed", "file": path.name, "errno": exc.errno},
        )
