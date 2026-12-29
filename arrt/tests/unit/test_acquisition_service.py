"""Acquiring a catalogued work's master image, and what each outcome records.

The fetch modules are tested beside this one; what is asserted here is the policy
that sits above them — which source is used, when a refusal is data about a source
rather than a fault, and what the catalogue holds afterwards.
"""

import errno
import logging
import re
import sqlite3
import stat
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from arrt import atomic
from arrt.library.acquisition.dezoomify import DezoomifyUnavailable, TileOutcome, TileResult
from arrt.library.acquisition.direct import HttpRefused
from arrt.library.acquisition.queue import AcquisitionPhase, AcquisitionState
from arrt.library.acquisition.service import (
    DEPLOYMENT_REMEDIES,
    AcquisitionOutcome,
    AcquisitionService,
    AcquisitionSettings,
    SourcePluginUnavailable,
    SourceRefused,
)
from arrt.library.acquisition.space import NotEnoughSpace
from arrt.library.acquisition.transport import no_transport
from arrt.library.discovery.images import ImageSearchFailure, LinkGone
from arrt.library.sources.artic import claims as artic_claims
from arrt.library.sources.loading import Route, SourceRoster
from arrt.library.sources.reading import FetchLocator, JpegTiles
from arrt.persistence import sqlite as sqlite_store
from arrt.persistence.records import (
    AcquisitionMethod,
    FailureKind,
    FetchOutcome,
    FetchStatus,
    RightsStatus,
    SourceClass,
)
from arrt.services.errors import ServiceError


def _png_header_claiming(width: int, height: int) -> bytes:
    """A PNG whose header claims `width` × `height` and whose body holds nothing.

    Pillow's guard reads the size from the header as the file is opened, so this
    stands for an image far too large to make in a test: what is refused at
    open never gets as far as its body.
    """
    import struct
    import zlib

    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b"")


def _jpeg_bytes(width: int = 120, height: int = 80) -> bytes:
    """A real JPEG: the service measures what it fetched, so a stand-in would make
    every success here depend on Pillow never being asked to open it."""
    from io import BytesIO

    buffer = BytesIO()
    Image.new("RGB", (width, height), (40, 40, 90)).save(buffer, format="JPEG")
    return buffer.getvalue()


def _serves(payload: bytes):
    @contextmanager
    def open_stream(_url: str):
        yield iter([payload])

    return open_stream


def _refuses(exc: Exception):
    @contextmanager
    def open_stream(_url: str):
        def gen():
            raise exc
            yield  # pragma: no cover - unreachable, keeps this a generator

        yield gen()

    return open_stream


@pytest.fixture
def acq_settings(tmp_path) -> AcquisitionSettings:
    return AcquisitionSettings(
        art_root=tmp_path,
        originals_path=tmp_path / "raw",
        tile_cache_path=tmp_path / "tile-cache",
        user_agent="arrt (test)",
        tile_binary="dezoomify-rs",
        tile_max_pixels=8192,
        tile_timeout_seconds=30,
        max_image_bytes=10_000_000,
        min_free_bytes=1,
    )


def _resolves_publicly(_host: str):
    """Stated rather than looked up, so a rule about sources is not a rule about DNS."""
    return ["93.184.216.34"]


def _claims_nothing(_url: str, _provider: str | None = None) -> Route:
    return Route()


def _acquisition(
    service, acq_settings, open_stream, *, resolve=_resolves_publicly, route=_claims_nothing, fetch_tiles=None
) -> AcquisitionService:
    # No plugin claims anything by default: every provider these tests use
    # records a URL the fetcher can read as it stands, so no reading is wanted.
    # The seam itself is covered in `TestResolvingTheTileTargetBeforeFetching`.
    # `fetch_tiles` is the service's own seam for the tiled path (`TileFetcher`): a test of
    # what the service does with a fetch's ending hands in `_Tiles`, and only a test of the
    # wrapper and the service together starts the child process (`TestTheRealChild`).
    options = {} if fetch_tiles is None else {"fetch_tiles": fetch_tiles}
    return AcquisitionService(service, acq_settings, open_stream=open_stream, resolve=resolve, route=route, **options)


@dataclass(frozen=True)
class _Arrives:
    """How one tile fetch ends, as the wrapper (`tile_fetch`) would report it."""

    outcome: TileOutcome
    data: bytes = b""
    fetched: int | None = None
    expected: int | None = None
    detail: str = ""


def _whole(width: int = 120, height: int = 80) -> _Arrives:
    """Every tile arrived, and the image is `width` by `height`."""
    return _Arrives(TileOutcome.COMPLETE, _jpeg_bytes(width, height), detail="every tile arrived")


def _gappy(width: int = 120, height: int = 80) -> _Arrives:
    """A real image with gaps: 120 of 238 tiles."""
    return _Arrives(
        TileOutcome.PARTIAL,
        _jpeg_bytes(width, height),
        fetched=120,
        expected=238,
        detail="120 of 238 tiles arrived; the image has gaps",
    )


def _nothing() -> _Arrives:
    """No tile arrived: the wrapper's FAILED, which carries no path."""
    return _Arrives(TileOutcome.FAILED, detail="Could not get any tile for the image.")


def _junk() -> _Arrives:
    """Every tile arrived and the bytes are not an image, which only the service's promotion finds out."""
    return _Arrives(TileOutcome.COMPLETE, b"not an image at all" * 5, detail="every tile arrived")


class _Tiles:
    """A tile fetcher standing at the service's seam (`TileFetcher`), ending each fetch as it is told to.

    It does what the wrapper does around the child: makes the destination's directory and the
    tile cache, and stages the bytes beside the destination under the staging name
    (`atomic.staging_path`), so the service promotes, discards or reclaims exactly what it
    would after a real fetch. Each call takes the next ending, and the last one repeats.
    """

    def __init__(self, *endings: _Arrives | Exception) -> None:
        self._endings = list(endings)
        self.calls: list[SimpleNamespace] = []

    def __call__(self, url, *, destination, tile_cache, jpeg=None, headers=(), **_settings) -> TileResult:
        self.calls.append(SimpleNamespace(url=url, destination=destination, tile_cache=tile_cache, jpeg=jpeg, headers=headers))
        ending = self._endings.pop(0) if len(self._endings) > 1 else self._endings[0]
        if isinstance(ending, Exception):
            raise ending
        destination.parent.mkdir(parents=True, exist_ok=True)
        tile_cache.mkdir(parents=True, exist_ok=True)
        if ending.outcome is TileOutcome.FAILED:
            return TileResult(ending.outcome, None, 0, None, None, ending.detail)
        staged = atomic.staging_path(destination, keep_suffix=True)
        staged.write_bytes(ending.data)
        return TileResult(ending.outcome, staged, len(ending.data), ending.fetched, ending.expected, ending.detail)


class _Reads:
    """A reader for the Art Institute's URLs that answers what a test gives it, and records what it was asked."""

    def __init__(self, answer: FetchLocator | Exception) -> None:
        self._answer = answer
        self.asked: list[str] = []

    def read(self, url: str) -> FetchLocator:
        self.asked.append(url)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


def _artic_reads(answer: FetchLocator | Exception):
    """A route under which the Art Institute's plugin is loaded and its reader answers `answer`."""
    return SourceRoster.of(readers={"artic": (artic_claims, _Reads(answer))}).route


def _artic_not_loaded():
    """A route under which the Art Institute's plugin is installed and declined, as on a keyless deployment."""
    return SourceRoster.of(unavailable={"artic": (artic_claims, "ARTIC_USER_AGENT is unset")}).route


def _work_with_source(service, *, method=AcquisitionMethod.DIRECT_HTTP, url="https://gallery.example.com/a.jpg", primary=True):
    work = service.add_artwork(title="Nighthawks")
    source = service.add_source(
        artwork_id=work.id,
        url=url,
        provider="gallery_site",
        source_class=SourceClass.CONTEMPORARY_WEB,
        acquisition_method=method,
        rights_status=RightsStatus.UNKNOWN,
        is_primary=primary,
    )
    return work, source


class TestASuccessfulDirectFetch:
    def test_the_work_holds_an_original_naming_real_bytes(self, service, acq_settings):
        work, _ = _work_with_source(service)
        acquisition = _acquisition(service, acq_settings, _serves(_jpeg_bytes()))

        result = acquisition.acquire(work.id)

        assert result.outcome is AcquisitionOutcome.ACQUIRED
        original = service.get_original(work.id)
        assert original is not None
        held = acq_settings.art_root / original.relative_path
        assert held.exists()
        assert held.stat().st_size == original.byte_size > 0

    def test_the_recorded_dimensions_are_the_images_own(self, service, acq_settings):
        work, _ = _work_with_source(service)
        acquisition = _acquisition(service, acq_settings, _serves(_jpeg_bytes(300, 200)))

        acquisition.acquire(work.id)

        original = service.get_original(work.id)
        assert (original.width, original.height) == (300, 200)

    def test_the_stored_path_is_relative_to_the_art_root(self, service, acq_settings):
        # Constraint 6: no absolute path ever reaches a record.
        work, _ = _work_with_source(service)
        acquisition = _acquisition(service, acq_settings, _serves(_jpeg_bytes()))

        acquisition.acquire(work.id)

        assert not Path(service.get_original(work.id).relative_path).is_absolute()

    def test_the_source_records_a_successful_fetch(self, service, acq_settings):
        work, source = _work_with_source(service)
        acquisition = _acquisition(service, acq_settings, _serves(_jpeg_bytes()))

        acquisition.acquire(work.id)

        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is FetchStatus.OK
        assert refreshed.last_fetched_at is not None

    def test_the_content_hash_matches_the_bytes_on_disk(self, service, acq_settings):
        import hashlib

        work, _ = _work_with_source(service)
        payload = _jpeg_bytes()
        acquisition = _acquisition(service, acq_settings, _serves(payload))

        acquisition.acquire(work.id)

        original = service.get_original(work.id)
        assert original.content_hash == hashlib.sha256(payload).hexdigest()


class TestFailuresAreRecordedNotRaised:
    def test_a_refused_url_records_a_failed_fetch(self, service, acq_settings):
        # A `file://` source is the case the fetch policy exists for, and it must
        # arrive as data about the source rather than as an exception.
        work, source = _work_with_source(service, url="file:///etc/passwd")
        acquisition = _acquisition(service, acq_settings, _serves(_jpeg_bytes()))

        result = acquisition.acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "refused" in result.detail
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is FetchStatus.FAILED

    def test_a_refused_url_is_never_fetched(self, service, acq_settings):
        reached = []

        @contextmanager
        def open_stream(url: str):
            reached.append(url)
            yield iter([_jpeg_bytes()])

        work, _ = _work_with_source(service, url="https://127.0.0.1/a.jpg")
        _acquisition(service, acq_settings, open_stream).acquire(work.id)

        assert reached == []

    def test_a_transport_failure_records_a_failed_fetch(self, service, acq_settings):
        work, _ = _work_with_source(service)
        acquisition = _acquisition(service, acq_settings, _refuses(RuntimeError("connection reset")))

        result = acquisition.acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "connection reset" in result.detail

    def test_a_failed_fetch_leaves_a_previously_held_image_alone(self, service, acq_settings):
        # The promise the notice makes to a curator: retrying costs nothing it
        # already has.
        work, _ = _work_with_source(service)
        _acquisition(service, acq_settings, _serves(_jpeg_bytes(300, 200))).acquire(work.id)
        held = service.get_original(work.id)

        _acquisition(service, acq_settings, _refuses(RuntimeError("boom"))).acquire(work.id)

        after = service.get_original(work.id)
        assert (after.content_hash, after.width, after.height) == (held.content_hash, 300, 200)
        assert (acq_settings.art_root / after.relative_path).exists()

    def test_bytes_that_are_not_an_image_are_a_failure_not_an_original(self, service, acq_settings):
        # Size alone would pass this: it is a non-empty file that no renderer
        # could ever open.
        work, _ = _work_with_source(service)
        acquisition = _acquisition(service, acq_settings, _serves(b"this is not a JPEG" * 10))

        result = acquisition.acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "not a readable image" in result.detail
        assert service.get_original(work.id) is None

    def test_undecodable_bytes_are_removed_rather_than_left_on_disk(self, service, acq_settings):
        work, _ = _work_with_source(service)
        _acquisition(service, acq_settings, _serves(b"not a JPEG" * 10)).acquire(work.id)

        assert list((acq_settings.originals_path).glob("*")) == []


class TestTheDiskFillingMidFetch:
    def test_a_disk_that_fills_during_a_direct_fetch_reaches_the_caller_and_records_nothing(
        self, service, acq_settings, monkeypatch
    ):
        """The queue pauses on it and counts it against no work, so the work's source must not be marked failed either."""
        from arrt import atomic

        work, source = _work_with_source(service)

        def full(destination, token):
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(atomic, "_create_staging", full)
        acquisition = _acquisition(service, acq_settings, _serves(_jpeg_bytes()))

        with pytest.raises(OSError, match="No space left") as raised:
            acquisition.acquire(work.id)

        assert raised.value.errno == errno.ENOSPC
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is not FetchStatus.FAILED


class TestTheFreeSpaceGuard:
    def test_a_disk_below_the_floor_refuses_before_anything_is_fetched(self, service, acq_settings):
        from dataclasses import replace

        reached = []

        @contextmanager
        def open_stream(url: str):
            reached.append(url)
            yield iter([_jpeg_bytes()])

        work, _ = _work_with_source(service)
        # A floor above the free space the suite's disk answers (`fakes.PINNED_FREE_BYTES`), so the guard fires.
        greedy = replace(acq_settings, min_free_bytes=2**62)

        with pytest.raises(NotEnoughSpace, match="short"):
            _acquisition(service, greedy, open_stream).acquire(work.id)

        assert reached == [], "the guard has to run before the fetch, not after it"

    def test_the_refusal_names_the_shortfall(self, service, acq_settings):
        from dataclasses import replace

        work, _ = _work_with_source(service)
        with pytest.raises(NotEnoughSpace, match="GiB"):
            _acquisition(service, replace(acq_settings, min_free_bytes=2**62), _serves(b"")).acquire(work.id)

    def test_the_floor_is_held_to_the_free_space_the_owner_answers(self, service, acq_settings, the_sources_are):
        """Refused a byte short of the floor and acquired at it, with the disk asked only about a path that exists."""
        gib = 1024**3
        asked: list[tuple[Path, bool]] = []

        def free_bytes(path: Path) -> int:
            asked.append((path, path.exists()))  # whether it exists when asked: the acquisition creates the tree
            return 5 * gib

        the_sources_are(free_bytes=free_bytes)
        work, _ = _work_with_source(service)
        assert not acq_settings.originals_path.exists()

        with pytest.raises(NotEnoughSpace, match=re.escape("5.00 GiB free where 6.00 GiB is required (1.00 GiB short)")):
            _acquisition(service, replace(acq_settings, min_free_bytes=6 * gib), _serves(b"")).acquire(work.id)
        acquired = _acquisition(service, replace(acq_settings, min_free_bytes=5 * gib), _serves(_jpeg_bytes())).acquire(work.id)

        assert acquired.outcome is AcquisitionOutcome.ACQUIRED
        assert asked, "the guard never asked how much space is free"
        assert all(existed for _, existed in asked), f"the guard asked about a path nothing had created: {asked}"

    def test_the_suites_disk_answers_the_pinned_free_space(self, service, acq_settings):
        """Every test that acquires passes the guard on the same figure, never on what this machine's disk holds today."""
        from fakes import PINNED_FREE_BYTES

        work, _ = _work_with_source(service)

        with pytest.raises(NotEnoughSpace):
            _acquisition(service, replace(acq_settings, min_free_bytes=PINNED_FREE_BYTES + 1), _serves(b"")).acquire(work.id)
        acquired = _acquisition(service, replace(acq_settings, min_free_bytes=PINNED_FREE_BYTES), _serves(_jpeg_bytes()))

        assert acquired.acquire(work.id).outcome is AcquisitionOutcome.ACQUIRED

    @pytest.mark.uncacheable("its subject is the production free-space read, which asks this machine's file system")
    def test_the_guard_does_not_require_the_tree_to_exist_yet(self, service, acq_settings, the_sources_are):
        # First acquisition on a fresh deployment: `raw/` has not been created,
        # and "no space" would be a wrong answer to the question asked. Asked of the
        # machine's own read, which refuses a path that does not exist.
        from arrt import clock as ambient

        the_sources_are(free_bytes=ambient.SYSTEM.free_bytes)
        work, _ = _work_with_source(service)
        assert not acq_settings.originals_path.exists()

        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.ACQUIRED


class TestTheDeploymentFaultsReachTheJournal:
    """The three conditions acquisition raises for, journalled at the raise.

    Each one breaks *every* acquisition in the deployment — a full disk, a
    missing binary, a provider whose image service cannot be asked — and the
    person who can fix it is the operator, not whoever is holding the result.

    **Driven through `acquire()` with no binding anywhere in the picture**,
    because that is the whole point of where the line lives. Emitted by
    the MCP binding, the signal would follow the route in rather
    than the condition, and a test at that layer could not fail for any other
    caller. A browser acquisition route would inherit the refusal
    and not the line, leaving an operator debugging "nothing acquires" on a full
    disk against silence.
    """

    @staticmethod
    def _faults(caplog):
        return [record for record in caplog.records if getattr(record, "event", None) == "acquisition.deployment_fault"]

    def test_a_full_disk_is_journalled_with_its_condition_and_work(self, service, acq_settings, caplog):
        from dataclasses import replace

        work, _ = _work_with_source(service)
        greedy = replace(acq_settings, min_free_bytes=2**62)

        with caplog.at_level(logging.ERROR), pytest.raises(NotEnoughSpace):
            _acquisition(service, greedy, _serves(_jpeg_bytes())).acquire(work.id)

        assert [record.condition for record in self._faults(caplog)] == ["NotEnoughSpace"]
        assert self._faults(caplog)[0].artwork_id == work.id

    def test_a_missing_tile_binary_is_journalled(self, service, acq_settings, caplog):
        from dataclasses import replace

        work, _ = _work_with_source(service, method=AcquisitionMethod.DEZOOMIFY)
        absent = replace(acq_settings, tile_binary=str(acq_settings.art_root / "no-such-dezoomify"))

        with caplog.at_level(logging.ERROR), pytest.raises(DezoomifyUnavailable):
            _acquisition(service, absent, _serves(b"")).acquire(work.id)

        assert [record.condition for record in self._faults(caplog)] == ["DezoomifyUnavailable"]
        assert self._faults(caplog)[0].artwork_id == work.id

    def test_a_source_whose_plugin_is_not_loaded_is_journalled(self, service, acq_settings, caplog):
        """The plugin that reads this URL is installed and declined: the museum is fine, the deployment is not."""
        work, _ = _work_with_source(
            service,
            method=AcquisitionMethod.DEZOOMIFY,
            url="https://api.artic.edu/api/v1/artworks/91194",
        )

        acquisition = _acquisition(service, acq_settings, _serves(b""), route=_artic_not_loaded())

        with caplog.at_level(logging.ERROR), pytest.raises(SourcePluginUnavailable, match="ARTIC_USER_AGENT is unset"):
            acquisition.acquire(work.id)

        assert [record.condition for record in self._faults(caplog)] == ["SourcePluginUnavailable"]
        assert self._faults(caplog)[0].artwork_id == work.id

    def test_a_refusal_that_is_one_source_s_fault_is_not_journalled_as_a_deployment_fault(self, service, acq_settings, caplog):
        """The other side of the same judgement, and the reason the tuple is narrow.

        A source that simply will not fetch is recorded against that source and
        read from the catalogue afterwards. Journalling it here would fill an
        operator's log with the ordinary usage failures these three lines exist
        to be findable among.
        """
        work, _ = _work_with_source(service, url="https://gallery.example.com/gone.jpg")

        with caplog.at_level(logging.ERROR):
            result = _acquisition(service, acq_settings, _refuses(OSError("connection reset"))).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert self._faults(caplog) == []


class TestChoosingTheSource:
    def test_the_primary_source_is_used_when_none_is_named(self, service, acq_settings):
        work, primary = _work_with_source(service)
        service.add_source(
            artwork_id=work.id,
            url="https://other.example.com/b.jpg",
            provider="http",
            source_class=SourceClass.CONTEMPORARY_WEB,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            rights_status=RightsStatus.UNKNOWN,
        )
        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id)

        assert result.source_id == primary.id

    def test_a_named_source_overrides_the_primary(self, service, acq_settings):
        work, _ = _work_with_source(service)
        other = service.add_source(
            artwork_id=work.id,
            url="https://other.example.com/b.jpg",
            provider="http",
            source_class=SourceClass.CONTEMPORARY_WEB,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            rights_status=RightsStatus.UNKNOWN,
        )
        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id, source_id=other.id)

        assert result.source_id == other.id

    def test_acquiring_from_a_second_source_moves_the_primary_flag(self, service, acq_settings):
        # `is_primary` means "produced the held original", so it has to follow
        # the image rather than stay where acceptance first put it.
        work, first = _work_with_source(service)
        other = service.add_source(
            artwork_id=work.id,
            url="https://other.example.com/b.jpg",
            provider="http",
            source_class=SourceClass.CONTEMPORARY_WEB,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            rights_status=RightsStatus.UNKNOWN,
        )
        _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id, source_id=other.id)

        sources = {s.id: s for s in service.list_sources(work.id)}
        assert sources[other.id].is_primary
        assert not sources[first.id].is_primary

    def test_a_failed_fetch_does_not_move_the_primary_flag(self, service, acq_settings):
        work, first = _work_with_source(service)
        other = service.add_source(
            artwork_id=work.id,
            url="https://other.example.com/b.jpg",
            provider="http",
            source_class=SourceClass.CONTEMPORARY_WEB,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            rights_status=RightsStatus.UNKNOWN,
        )
        _acquisition(service, acq_settings, _refuses(RuntimeError("boom"))).acquire(work.id, source_id=other.id)

        sources = {s.id: s for s in service.list_sources(work.id)}
        assert sources[first.id].is_primary
        assert not sources[other.id].is_primary

    def test_a_work_with_no_source_is_refused_by_name(self, service, acq_settings):
        work = service.add_artwork(title="Nighthawks")
        with pytest.raises(SourceRefused, match="no source") as refused:
            _acquisition(service, acq_settings, _serves(b"")).acquire(work.id)
        # Stored as the work's last failure and read on its Work page: no id in it.
        assert work.id not in str(refused.value)
        assert refused.value.kind is FailureKind.NO_SOURCE

    def test_a_source_belonging_to_another_work_is_refused(self, service, acq_settings):
        work, _ = _work_with_source(service)
        _other_work, other_source = _work_with_source(service, url="https://elsewhere.example.com/c.jpg")

        with pytest.raises(SourceRefused, match="does not belong") as refused:
            _acquisition(service, acq_settings, _serves(b"")).acquire(work.id, source_id=other_source.id)
        assert refused.value.kind is FailureKind.NO_SOURCE

    def test_several_sources_with_no_primary_refuse_rather_than_guess(self, service, acq_settings):
        # Which source is right is the judgement acceptance already made; making
        # it again here could silently disagree with it.
        work, _ = _work_with_source(service, primary=False)
        service.add_source(
            artwork_id=work.id,
            url="https://other.example.com/b.jpg",
            provider="http",
            source_class=SourceClass.CONTEMPORARY_WEB,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            rights_status=RightsStatus.UNKNOWN,
        )
        with pytest.raises(SourceRefused, match="none is primary") as refused:
            _acquisition(service, acq_settings, _serves(b"")).acquire(work.id)
        assert refused.value.kind is FailureKind.NO_PRIMARY

    def test_a_single_source_with_no_primary_flag_is_used(self, service, acq_settings):
        # One source is the only source, so using it invents no judgement.
        work, only = _work_with_source(service, primary=False)
        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id)
        assert result.source_id == only.id


class TestTheApiMethodHasNoProducer:
    def test_an_api_source_is_refused_in_words_rather_than_silently_mishandled(self, service, acq_settings):
        work, _ = _work_with_source(service, method=AcquisitionMethod.API)

        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "no fetch path is built" in result.detail
        assert "api" in result.detail


class TestTiledAcquisition:
    """What the service records for a tile fetch's ending, with the fetcher at its seam."""

    def _tiled_work(self, service):
        return _work_with_source(
            service,
            method=AcquisitionMethod.DEZOOMIFY,
            url="https://www.artic.edu/iiif/2/abc/info.json",
        )

    @pytest.mark.parametrize(
        ("arrives", "outcome", "status"),
        [
            (_whole(200, 150), AcquisitionOutcome.ACQUIRED, FetchStatus.OK),
            # `partial_tiles` is a normal outcome: the work goes on the wall with
            # gaps rather than being treated as a failure.
            (_gappy(200, 150), AcquisitionOutcome.PARTIAL, FetchStatus.PARTIAL_TILES),
        ],
        ids=["complete", "partial"],
    )
    def test_a_tile_fetch_is_recorded_as_it_ended_and_the_image_is_held(self, service, acq_settings, arrives, outcome, status):
        work, source = self._tiled_work(service)

        result = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(arrives)).acquire(work.id)

        assert result.outcome is outcome
        assert result.acquired
        assert service.get_original(work.id) is not None
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is status

    @pytest.mark.parametrize(
        ("arrives", "cache_stays"),
        [(_whole(), False), (_gappy(), True)],
        ids=["a complete fetch reclaims its tiles", "a partial one keeps them so a retry is cheap"],
    )
    def test_the_tile_cache_is_reclaimed_after_a_complete_fetch_and_kept_after_a_partial_one(
        self, service, acq_settings, arrives, cache_stays
    ):
        work, source = self._tiled_work(service)

        _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(arrives)).acquire(work.id)

        assert (acq_settings.tile_cache_path / source.id).is_dir() is cache_stays

    def test_each_source_caches_tiles_under_its_own_id(self, service, acq_settings):
        # One shared cache could only be emptied wholesale, taking the tiles of a
        # fetch that is still worth resuming.
        first, first_source = self._tiled_work(service)
        second, second_source = self._tiled_work(service)
        tiles = _Tiles(_gappy())
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=tiles)

        acquisition.acquire(first.id)
        acquisition.acquire(second.id)

        assert [call.tile_cache for call in tiles.calls] == [
            acq_settings.tile_cache_path / first_source.id,
            acq_settings.tile_cache_path / second_source.id,
        ]
        assert (acq_settings.tile_cache_path / first_source.id).is_dir()
        assert (acq_settings.tile_cache_path / second_source.id).is_dir()

    def test_a_missing_binary_raises_rather_than_blaming_the_source(self, service, acq_settings):
        from arrt.library.acquisition.dezoomify import DezoomifyUnavailable

        work, source = self._tiled_work(service)
        absent = replace(acq_settings, tile_binary="/nonexistent/dezoomify-rs")

        with pytest.raises(DezoomifyUnavailable):
            _acquisition(service, absent, _serves(b"")).acquire(work.id)

        # Nothing recorded against the source: no URL is at fault, and a `failed`
        # row here would send a reader to a museum rather than to the deployment.
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is None


class TestTheRealChild:
    """The wrapper and the service together, with a stand-in binary in place of dezoomify-rs.

    Everything the service does with a fetch's ending is held above, with the fetcher at its
    seam, and everything the wrapper does with a child's ending is held in
    `test_acquisition_dezoomify.py`. What only these show is that the two agree: what the
    wrapper reads off a child process is what the service records and the queue acts on.
    A stand-in binary is why each test here starts a child, and why there are three.
    """

    @staticmethod
    def _binary(tmp_path: Path, body: str) -> str:
        script = tmp_path / "fake-dezoomify"
        script.write_text("#!/bin/sh\n" + body)
        script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
        return str(script)

    def _tiled_work(self, service):
        return _work_with_source(
            service,
            method=AcquisitionMethod.DEZOOMIFY,
            url="https://www.artic.edu/iiif/2/abc/info.json",
        )

    @pytest.mark.parametrize(
        ("said", "outcome", "status"),
        [
            ("", AcquisitionOutcome.ACQUIRED, FetchStatus.OK),
            (
                'echo "[WARN ] Only 120 tiles out of 238 could be downloaded." >&2\nexit 1\n',
                AcquisitionOutcome.PARTIAL,
                FetchStatus.PARTIAL_TILES,
            ),
        ],
        ids=["it exits clean", "it says only some tiles arrived"],
    )
    def test_what_the_child_ended_with_is_what_the_service_records(self, service, acq_settings, tmp_path, said, outcome, status):
        (tmp_path / "seed.jpg").write_bytes(_jpeg_bytes(200, 150))
        body = f'cp "{tmp_path / "seed.jpg"}" "$(eval echo \\${{$#}})"\n' + (said or "exit 0\n")
        work, source = self._tiled_work(service)

        result = _acquisition(service, replace(acq_settings, tile_binary=self._binary(tmp_path, body)), _serves(b"")).acquire(
            work.id
        )

        assert result.outcome is outcome
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is status
        assert service.get_original(work.id) is not None

    def test_a_tile_fetch_onto_a_full_disk_pauses_the_queue_saying_the_disk_is_full(self, service, store, acq_settings, tmp_path):
        """Through the queue, as a household meets it: a pause whose detail says the disk is full, no failure counted.

        The stand-in writes the truncated file and the two last lines
        `dezoomify-rs 2.18.1` wrote on a full disk, copied from an observed run
        (`test_acquisition_dezoomify.py`'s `FULL_DISK_LINES`). Until this, the
        file alone decided, and a truncated image was recorded as partial.
        """
        from arrt.library.acquisition.queue import AcquisitionQueue, QueuePause

        (tmp_path / "seed.jpg").write_bytes(_jpeg_bytes(200, 150))
        lines = (
            "[WARN ] Error when finalizing image: No space left on device (os error 28)",
            "[ERROR] Input/Output error: No space left on device (os error 28)",
        )
        binary = self._binary(
            tmp_path,
            f'head -c 600 "{tmp_path / "seed.jpg"}" > "$(eval echo \\${{$#}})"\n'
            + "".join(f"printf '%s\\n' '{line}' >&2\n" for line in lines)
            + "exit 1\n",
        )
        work, source = self._tiled_work(service)
        acquisition = _acquisition(service, replace(acq_settings, tile_binary=binary), _serves(b""))

        class _NeverPrepared:
            def prepare(self, artwork_id, *, force=False):
                raise AssertionError("nothing was fetched, so nothing is prepared")

        queue = AcquisitionQueue(store, service, acquisition, _NeverPrepared())
        passed = queue.run()

        assert isinstance(passed.paused, QueuePause)
        assert passed.paused.condition == "ENOSPC"
        assert "the disk is full" in passed.paused.detail
        assert passed.paused.remedy is not None
        assert "is full" in passed.paused.remedy
        assert (passed.failed, passed.gave_up) == (0, 0), "the disk's fault was counted against the work"
        assert service.get_original(work.id) is None
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is None


class TestWiring:
    def test_a_tree_outside_the_art_root_is_refused_at_construction(self, tmp_path):
        with pytest.raises(ServiceError, match="must sit inside ART_ROOT"):
            AcquisitionSettings(
                art_root=tmp_path,
                originals_path=Path("/elsewhere/raw"),
                tile_cache_path=tmp_path / "tile-cache",
                user_agent="x",
                tile_binary="dezoomify-rs",
                tile_max_pixels=8192,
                tile_timeout_seconds=30,
                max_image_bytes=1,
                min_free_bytes=1,
            )

    def test_a_tile_cache_outside_the_art_root_is_refused_too(self, tmp_path):
        with pytest.raises(ServiceError, match="must sit inside ART_ROOT"):
            AcquisitionSettings(
                art_root=tmp_path,
                originals_path=tmp_path / "raw",
                tile_cache_path=Path("/elsewhere/tiles"),
                user_agent="x",
                tile_binary="dezoomify-rs",
                tile_max_pixels=8192,
                tile_timeout_seconds=30,
                max_image_bytes=1,
                min_free_bytes=1,
            )


class TestAFailedRetryCostsTheWorkNothing:
    """The promise `retry_acquisition`'s tip makes, asserted on both fetch paths.

    The surface tells a curator that "a failed attempt replaces nothing", and the
    partial-result notice actively invites the retry that would test it. Both
    routes are covered here because the guarantee held on one path only by
    accident of where staging happened to live.
    """

    def test_a_failed_direct_retry_keeps_the_held_image_and_its_row(self, service, acq_settings):
        work, _ = _work_with_source(service)
        _acquisition(service, acq_settings, _serves(_jpeg_bytes(300, 200))).acquire(work.id)
        held = service.get_original(work.id)
        held_file = acq_settings.art_root / held.relative_path

        _acquisition(service, acq_settings, _refuses(RuntimeError("museum went away"))).acquire(work.id)

        assert held_file.exists(), "the row still names this file, so deleting it strands the record"
        assert service.get_original(work.id).content_hash == held.content_hash

    def test_a_failed_tiled_retry_keeps_the_held_image_and_its_row(self, service, acq_settings):
        work, source = _work_with_source(
            service,
            method=AcquisitionMethod.DEZOOMIFY,
            url="https://www.artic.edu/iiif/2/abc/info.json",
        )
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_whole(300, 200), _nothing()))
        acquisition.acquire(work.id)
        held = service.get_original(work.id)
        held_file = acq_settings.art_root / held.relative_path
        assert held_file.exists()

        result = acquisition.acquire(work.id, source_id=source.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert held_file.exists(), "the failing retry deleted the image the work was displaying"
        assert service.get_original(work.id).content_hash == held.content_hash

    def test_unreadable_new_bytes_leave_the_held_image_in_place(self, service, acq_settings):
        # The other route to the same divergence: the fetch succeeds, the bytes
        # turn out not to be an image, and the promotion must not have happened.
        work, _ = _work_with_source(service)
        _acquisition(service, acq_settings, _serves(_jpeg_bytes(300, 200))).acquire(work.id)
        held = service.get_original(work.id)
        held_file = acq_settings.art_root / held.relative_path

        result = _acquisition(service, acq_settings, _serves(b"a 200 response that is not an image" * 5)).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert held_file.read_bytes(), "the held image was replaced by bytes that are not an image"
        assert service.get_original(work.id).content_hash == held.content_hash

    def test_a_decompression_bomb_is_recorded_rather_than_raised(self, service, acq_settings, monkeypatch):
        # `DecompressionBombError` derives from `Exception`, not `OSError`, and the
        # bytes that trigger it are chosen by whoever controls the source — so a
        # narrower catch fails the call and strands the staged file. It is told
        # apart from bytes that are no image: it is an image, and too large.
        work, _ = _work_with_source(service)
        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 16)

        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes(400, 400))).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "more pixels than this server decodes" in result.detail
        assert "not a readable image" not in result.detail
        assert list(acq_settings.originals_path.glob("*")) == [], "the staged file was orphaned"

    def test_a_failing_promotion_keeps_the_tiles_a_retry_would_use(self, service, acq_settings):
        work, source = _work_with_source(
            service,
            method=AcquisitionMethod.DEZOOMIFY,
            url="https://www.artic.edu/iiif/2/abc/info.json",
        )

        result = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_junk())).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert (acq_settings.tile_cache_path / source.id).is_dir(), "the retry lost its head start"


class TestARetryNeverLowersTheQualityOfWhatIsHeld:
    """Constraint 16, and the half of the retry promise staging does not keep.

    Staging covers the fetch that *fails*. A fetch that succeeds *partially* is
    not a failure — it arrives with usable bytes and a real image — so it reached
    promotion on the same path a complete one does and overwrote whatever the work
    was displaying. That is the data-loss shape: the curator is told retrying is
    safe, retries a work holding a complete master, and is handed back a gappy one
    with nothing recording that it used to be whole.

    The seeds below differ in *dimensions* rather than only in bytes, so an
    assertion can tell which image survived rather than only that some image did.
    """

    def _tiled_work(self, service):
        return _work_with_source(
            service,
            method=AcquisitionMethod.DEZOOMIFY,
            url="https://www.artic.edu/iiif/2/abc/info.json",
        )

    def test_a_partial_refetch_does_not_replace_a_complete_master(self, service, acq_settings):
        work, source = self._tiled_work(service)
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_whole(400, 300), _gappy(120, 90)))
        acquisition.acquire(work.id)
        held = service.get_original(work.id)
        held_file = acq_settings.art_root / held.relative_path

        result = acquisition.acquire(work.id, source_id=source.id)

        assert result.outcome is AcquisitionOutcome.KEPT_HELD
        assert not result.acquired
        # The image itself, not merely a row pointing at one: dimensions identify
        # which of the two seeds is on disk.
        with Image.open(held_file) as image:
            assert image.size == (400, 300), "the gappy re-fetch overwrote the complete master"
        reread = service.get_original(work.id)
        assert (reread.content_hash, reread.width) == (held.content_hash, 400)
        assert reread.fetch_status is FetchStatus.OK
        # **The two columns say different things, which is why splitting them fixed this.**
        # `Source.last_fetch_status` is the source's *most recent* attempt, so a refused
        # partial belongs on it: otherwise `sources` shows a fetch date older than the retry
        # a curator was just told to make. `Original.fetch_status` is a fact about the held
        # bytes, which this attempt did not change, so it must not move (asserted above).
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is FetchStatus.PARTIAL_TILES
        assert refreshed.last_fetched_at is not None
        # The refused bytes are discarded, not left beside the original.
        remaining = sorted(p.name for p in acq_settings.originals_path.glob("*"))
        assert remaining == [Path(held.relative_path).name], "the refused fetch was orphaned on disk"
        # And the tiles stay, so asking again is still cheap.
        assert (acq_settings.tile_cache_path / source.id).is_dir()

    @pytest.mark.parametrize(
        ("held", "arrives", "outcome", "width", "status"),
        [
            # There is nothing to lower: a gappy image beats no image, which is why
            # `partial_tiles` is a recorded outcome rather than a refusal.
            (None, _gappy(120, 90), AcquisitionOutcome.PARTIAL, 120, FetchStatus.PARTIAL_TILES),
            # The guard must not freeze a work at the first gappy image it got.
            (_gappy(120, 90), _whole(400, 300), AcquisitionOutcome.ACQUIRED, 400, FetchStatus.OK),
            # Neither is authoritative and the second may hold more tiles; refusing would
            # freeze the work at its first partial with no way forward.
            (_gappy(120, 90), _gappy(360, 240), AcquisitionOutcome.PARTIAL, 360, FetchStatus.PARTIAL_TILES),
            # Pixel count is deliberately not compared. Moving a work to another
            # institution's complete file is a choice acceptance already made, and a guard
            # that second-guessed it would refuse a legitimate re-acquisition.
            (_whole(400, 300), _whole(160, 120), AcquisitionOutcome.ACQUIRED, 160, FetchStatus.OK),
        ],
        ids=[
            "a first partial is held",
            "a complete replaces a partial",
            "a partial replaces a partial",
            "a smaller complete is allowed",
        ],
    )
    def test_what_a_refetch_does_to_the_image_a_work_holds(self, service, acq_settings, held, arrives, outcome, width, status):
        work, source = self._tiled_work(service)
        endings = [arrives] if held is None else [held, arrives]
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(*endings))
        if held is not None:
            acquisition.acquire(work.id)

        result = acquisition.acquire(work.id, source_id=source.id) if held is not None else acquisition.acquire(work.id)

        assert result.outcome is outcome
        reread = service.get_original(work.id)
        assert (reread.width, reread.fetch_status) == (width, status)
        assert (acq_settings.art_root / reread.relative_path).is_file()

    def test_a_partial_does_not_replace_an_original_of_unrecorded_completeness(self, service, acq_settings):
        """Rows written before `fetch_status` existed — the seeded 2024 corpus —
        cannot be told from complete ones, so they get the protective reading."""
        work, source = self._tiled_work(service)
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_whole(400, 300), _gappy(120, 90)))
        acquisition.acquire(work.id)
        held = service.get_original(work.id)
        # Exactly what the seed writes, and what a pre-column row reads back as.
        service.record_original(
            artwork_id=work.id,
            source_id=source.id,
            path=held.relative_path,
            width=held.width,
            height=held.height,
            byte_size=held.byte_size,
            content_hash=held.content_hash,
            fetch_status=None,
        )
        assert service.get_original(work.id).fetch_status is None

        result = acquisition.acquire(work.id, source_id=source.id)

        assert result.outcome is AcquisitionOutcome.KEPT_HELD
        assert "unrecorded completeness" in result.detail
        assert service.get_original(work.id).width == 400

    def test_a_partial_is_promoted_when_the_held_row_names_a_file_that_is_gone(self, service, acq_settings):
        """A row outliving its file is the one case where refusing protects nothing.

        The guard's premise is that the work already holds a better image. When the
        bytes are gone — a botched sync, a restore that missed one — the premise is
        false, and refusing would leave the work with a dangling row instead of a
        gappy picture. Preparation already treats a missing master as a failure
        wanting exactly this re-acquisition.
        """
        work, source = self._tiled_work(service)
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_whole(400, 300), _gappy(120, 90)))
        acquisition.acquire(work.id)
        held = service.get_original(work.id)
        (acq_settings.art_root / held.relative_path).unlink()

        result = acquisition.acquire(work.id, source_id=source.id)

        assert result.outcome is AcquisitionOutcome.PARTIAL
        reread = service.get_original(work.id)
        assert (reread.width, reread.fetch_status) == (120, FetchStatus.PARTIAL_TILES)
        assert (acq_settings.art_root / reread.relative_path).is_file()

    def test_a_direct_refetch_is_unaffected_because_it_cannot_come_back_partial(self, service, acq_settings):
        """The direct path records `ok` or nothing at all, so the guard never
        fires on it — asserted so a later change that makes direct fetches partial
        cannot quietly skip the comparison."""
        work, _ = _work_with_source(service)
        _acquisition(service, acq_settings, _serves(_jpeg_bytes(400, 300))).acquire(work.id)

        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes(160, 120))).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.ACQUIRED
        assert service.get_original(work.id).fetch_status is FetchStatus.OK


class TestTheImageAWorkHadBefore:
    """An image replaced is kept with its file, one deep, and only where there is something to go back to."""

    @pytest.fixture
    def work(self, service):
        work, _ = _work_with_source(service, method=AcquisitionMethod.DEZOOMIFY, url="https://www.artic.edu/iiif/2/abc/info.json")
        return work.id

    @staticmethod
    def _files(acq_settings) -> set[tuple[int, int]]:
        """The size of every image on the disk, so a file nobody names is seen."""
        found = set()
        for path in acq_settings.originals_path.glob("*"):
            with Image.open(path) as image:
                found.add(image.size)
        return found

    def test_only_a_whole_image_of_other_bytes_is_kept(self, service, acq_settings, work):
        endings = _Tiles(_gappy(120, 90), _whole(200, 150), _whole(200, 150), _whole(400, 300))
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=endings)

        acquisition.acquire(work)
        acquisition.acquire(work)
        assert service.replaced_original(work) is None, "an image with gaps in it is nothing to go back to"
        assert self._files(acq_settings) == {(200, 150)}
        acquisition.acquire(work)
        assert service.replaced_original(work) is None, "nor is the very image that replaced it"
        assert self._files(acq_settings) == {(200, 150)}
        acquisition.acquire(work)
        assert (service.replaced_original(work).width, service.get_original(work).width) == (200, 400)
        assert self._files(acq_settings) == {(200, 150), (400, 300)}

    def test_no_file_is_left_that_the_catalogue_does_not_name(self, service, acq_settings, work):
        """Through replacements, a going back, and the same bytes fetched again."""
        sizes = [(200, 150), (400, 300), (800, 600), (800, 600), (300, 225)]
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(*(_whole(*size) for size in sizes)))

        for _ in sizes[:3]:
            acquisition.acquire(work)
        assert self._files(acq_settings) == {(400, 300), (800, 600)}
        acquisition.acquire(work)
        assert self._files(acq_settings) == {(400, 300), (800, 600)}
        service.exchange_original(work)
        acquisition.acquire(work)

        named = {service.get_original(work).width, service.replaced_original(work).width}
        assert {width for width, _ in self._files(acq_settings)} == named == {300, 400}

    def test_going_back_while_a_scan_is_fetched_loses_neither_image(self, service, acq_settings, work):
        first, second, third = _whole(200, 150), _whole(400, 300), _whole(800, 600)

        class _AndGoesBack(_Tiles):
            def __call__(self, *args, **kwargs):
                fetched = super().__call__(*args, **kwargs)
                if len(self.calls) == 3:
                    service.exchange_original(work)
                return fetched

        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_AndGoesBack(first, second, third))
        for _ in range(3):
            acquisition.acquire(work)

        assert service.get_original(work).width == 800
        before = service.replaced_original(work)
        assert before.width == 200, "the image held when the third arrived"
        assert acquisition.on_disk(before.relative_path)

    def test_a_file_acquisition_never_named_stays_on_the_disk(self, service, acq_settings, work):
        """What the 2024 library brought may be the only copy there is."""
        brought = acq_settings.originals_path / "Hopper - Nighthawks.jpg"
        brought.parent.mkdir(parents=True, exist_ok=True)
        brought.write_bytes(_jpeg_bytes(100, 75))
        service.record_original(
            artwork_id=work, source_id=service.list_sources(work)[0].id, path=str(brought.relative_to(acq_settings.art_root)),
            width=100, height=75, byte_size=brought.stat().st_size, content_hash="brought", fetch_status=None,
        )  # fmt: skip
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_whole(200, 150), _whole(400, 300)))

        acquisition.acquire(work)
        assert service.replaced_original(work).width == 100
        acquisition.acquire(work)

        assert service.replaced_original(work).width == 200
        assert brought.is_file()

    @pytest.mark.parametrize(
        ("held", "arrives", "replaced"),
        [
            (_whole(200, 150), _whole(201, 150), True),
            (_whole(200, 150), _whole(200, 180), False),
            (_whole(200, 150), _whole(160, 120), False),
            (_whole(200, 150), _gappy(400, 300), False),
            # Without `better_only` this one replaces it (the class above).
            (_gappy(200, 150), _gappy(400, 300), False),
        ],
        ids=["bigger", "no longer on its long edge", "smaller", "bigger with gaps", "gaps in place of gaps"],
    )
    def test_a_better_scan_is_whole_and_bigger_or_nothing_changes(self, service, acq_settings, work, held, arrives, replaced):
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(held, arrives))
        acquisition.acquire(work)
        before = service.get_original(work)

        result = acquisition.acquire(work, source_id=before.source_id, better_only=True)

        assert result.outcome is (AcquisitionOutcome.ACQUIRED if replaced else AcquisitionOutcome.KEPT_HELD)
        assert (service.get_original(work) != before) is replaced
        assert (service.replaced_original(work) is not None) is replaced
        assert len(self._files(acq_settings)) == (2 if replaced else 1)


class TestResolvingTheTileTargetBeforeFetching:
    """The seam that shipped broken: what a source records vs. what gets fetched.

    A source from a museum records the object's page — that is what a curator
    follows to check provenance — and the tile fetcher cannot read it. Nothing
    crossed this boundary in a test, so each side stayed self-consistent against a
    URL shape the other never produced, and no artic work could be acquired.
    """

    def _artic_work(self, service):
        """A source exactly as acceptance records one from the museum client."""
        work = service.add_artwork(title="Golden Bird")
        source = service.add_source(
            artwork_id=work.id,
            url="https://api.artic.edu/api/v1/artworks/91194",
            provider="artic",
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DEZOOMIFY,
            rights_status=RightsStatus.PUBLIC_DOMAIN,
            is_primary=True,
        )
        return work, source

    def test_the_fetcher_is_given_the_resolved_url_journalled_with_both_and_the_recorded_one_is_left_alone(
        self, service, acq_settings, caplog
    ):
        """The regression test for the defect itself, and the two records that make it attributable.

        A failed tile fetch is otherwise unattributable: the recorded failure names the URL the
        source carries, which is never the one fetched, so without the journal there is no way to
        tell a bad resolution from a museum that went away. And resolution is for this fetch; it
        must not rewrite what the source says, which is the provenance a curator follows.
        """
        work, source = self._artic_work(service)
        tiles = _Tiles(_whole(200, 150))

        with caplog.at_level(logging.INFO):
            result = _acquisition(
                service,
                acq_settings,
                _serves(b""),
                route=_artic_reads(FetchLocator.tiles("https://www.artic.edu/iiif/2/c8024369")),
                fetch_tiles=tiles,
            ).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.ACQUIRED
        assert [call.url for call in tiles.calls] == ["https://www.artic.edu/iiif/2/c8024369"]
        resolved = [r for r in caplog.records if r.__dict__.get("event") == "acquisition.source_read"]
        assert len(resolved) == 1
        assert resolved[0].__dict__["recorded_url"] == "https://api.artic.edu/api/v1/artworks/91194"
        assert resolved[0].__dict__["fetch_url"] == "https://www.artic.edu/iiif/2/c8024369"
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.url == "https://api.artic.edu/api/v1/artworks/91194"

    def test_a_provider_that_needed_no_resolution_is_not_journalled_as_resolved(self, service, acq_settings, caplog):
        """Pass-through is not a resolution, and a record saying so would be noise."""
        work, _ = _work_with_source(service, method=AcquisitionMethod.DEZOOMIFY, url="https://www.artic.edu/iiif/2/abc/info.json")

        with caplog.at_level(logging.INFO):
            _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_whole(200, 150))).acquire(work.id)

        assert not [r for r in caplog.records if r.__dict__.get("event") == "acquisition.source_read"]

    def test_a_provider_needing_resolution_with_none_wired_never_reaches_the_fetcher(self, service, acq_settings):
        """The old behaviour, now refused: an identity URL must not be fetched.

        Raised rather than recorded, like a missing tile binary: no source is at
        fault, so a `failed` row against this URL would send its reader to the
        museum instead of to the wiring.
        """
        work, source = self._artic_work(service)
        tiles = _Tiles(_whole(200, 150))

        with pytest.raises(SourcePluginUnavailable):
            _acquisition(service, acq_settings, _serves(b""), route=_artic_not_loaded(), fetch_tiles=tiles).acquire(work.id)

        assert tiles.calls == [], "the fetcher was run against an unresolved identity URL"
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is None, "a wiring fault must not be recorded against the source"

    def test_a_provider_that_cannot_be_asked_records_a_failure_against_the_source(self, service, acq_settings):
        work, source = self._artic_work(service)
        tiles = _Tiles(_whole(200, 150))

        result = _acquisition(
            service,
            acq_settings,
            _serves(b""),
            route=_artic_reads(ImageSearchFailure("could not reach the collection")),
            fetch_tiles=tiles,
        ).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "could not reach the collection" in result.detail
        assert tiles.calls == []
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is FetchStatus.FAILED

    @pytest.mark.parametrize("jpeg", [None, JpegTiles(6667, 8288, tile_width=256, tile_height=256, scale_factors=(1, 2))])
    def test_the_fetcher_is_given_the_tiles_the_reader_described_and_none_when_it_described_none(
        self, service, acq_settings, jpeg
    ):
        """A holder that refuses PNG tiles is fetched only if what its reader said of them reaches the fetcher."""
        work, _ = self._artic_work(service)
        tiles = _Tiles(_whole(200, 150))
        locator = FetchLocator.tiles("https://www.artic.edu/iiif/2/c8024369", jpeg=jpeg)

        _acquisition(service, acq_settings, _serves(b""), route=_artic_reads(locator), fetch_tiles=tiles).acquire(work.id)

        assert [call.jpeg for call in tiles.calls] == [jpeg]

    def test_the_fetcher_is_given_the_headers_the_reader_answered_with(self, service, acq_settings):
        """A holder that asks a caller to say who it is, in a header of its own, is told on the tile requests too."""
        work, _ = self._artic_work(service)
        tiles = _Tiles(_whole(200, 150))
        locator = FetchLocator.tiles("https://www.artic.edu/iiif/2/c8024369", headers=(("AIC-User-Agent", "a name"),))

        _acquisition(service, acq_settings, _serves(b""), route=_artic_reads(locator), fetch_tiles=tiles).acquire(work.id)

        assert [call.headers for call in tiles.calls] == [(("AIC-User-Agent", "a name"),)]

    def test_the_journal_names_how_tiles_were_asked_for_and_never_who_asked(self, service, acq_settings, caplog):
        work, _ = self._artic_work(service)
        jpeg = JpegTiles(10, 10, tile_width=5, tile_height=5, scale_factors=(1,))
        locator = FetchLocator.tiles(
            "https://www.artic.edu/iiif/2/c8", jpeg=jpeg, headers=(("AIC-User-Agent", "who@example.org"),)
        )

        with caplog.at_level(logging.INFO):
            _acquisition(
                service, acq_settings, _serves(b""), route=_artic_reads(locator), fetch_tiles=_Tiles(_whole(200, 150))
            ).acquire(work.id)

        [read] = [r for r in caplog.records if r.__dict__.get("event") == "acquisition.source_read"]
        assert (read.__dict__["jpeg_tiles"], read.__dict__["headers"]) == (True, ["AIC-User-Agent"])
        assert not [r for r in caplog.records if "who@example.org" in str(r.__dict__)]

    def test_a_resolved_url_is_checked_before_it_is_fetched(self, service, acq_settings):
        """A URL this deployment did not record is exactly the kind to check."""
        work, _ = self._artic_work(service)
        tiles = _Tiles(_whole(200, 150))

        result = _acquisition(
            service,
            acq_settings,
            _serves(b""),
            route=_artic_reads(FetchLocator.tiles("file:///etc/passwd")),
            fetch_tiles=tiles,
        ).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert tiles.calls == []


# -- what a fetch said, kept beside the coarse status ----------------------------------

#: v0.11.0's `FetchStatus`, frozen here as that release shipped it: what an older
#: release reads `last_fetch_status` with (`FetchStatus(value)`, which refuses
#: any other word). A copy on purpose: the point is that the code here may not
#: grow it.
_V0_11_FETCH_STATUS = frozenset({"ok", "partial_tiles", "failed"})

_ARTIC_PAGE = "https://www.artic.edu/artworks/27992"


def _artic_work(service):
    return _work_with_source(service, method=AcquisitionMethod.DEZOOMIFY, url=_ARTIC_PAGE)


def _source_of(service, work):
    (source,) = service.list_sources(work.id)
    return source


class TestWhatTheFetchSaid:
    @pytest.mark.parametrize(
        ("answer", "outcome"),
        [
            (FetchLocator.none("the page shows no image"), FetchOutcome.NONE_HELD),
            (LinkGone("the Art Institute answered 410 for the page"), FetchOutcome.LINK_GONE),
            (ImageSearchFailure("the Art Institute could not be asked"), FetchOutcome.UNASKED),
            pytest.param(
                RuntimeError("a field the page no longer has"),
                FetchOutcome.FAULTED,
                marks=pytest.mark.plugin_fault_expected,
                id="a-fault",
            ),
        ],
        ids=["none-held", "link-gone", "unasked", "a-fault"],
    )
    def test_each_answer_a_reader_gives_is_recorded_as_itself_beside_failed(self, service, acq_settings, answer, outcome):
        work, _ = _artic_work(service)
        acquisition = _acquisition(service, acq_settings, _serves(b""), route=_artic_reads(answer))

        result = acquisition.acquire(work.id)

        assert (result.outcome, result.fetch_outcome, result.plugin) == (AcquisitionOutcome.FAILED, outcome, "artic")
        source = _source_of(service, work)
        assert (source.last_fetch_status, source.last_fetch_outcome) == (FetchStatus.FAILED, outcome)

    @pytest.mark.plugin_fault_expected
    def test_a_fault_is_worded_as_a_fault_and_not_as_could_not_be_asked(self, service, acq_settings, caplog):
        work, _ = _artic_work(service)
        acquisition = _acquisition(service, acq_settings, _serves(b""), route=_artic_reads(KeyError("image_id")))

        with caplog.at_level(logging.ERROR):
            detail = acquisition.acquire(work.id).detail

        assert detail == "the Art Institute of Chicago plugin faulted while reading this source: KeyError"

    def test_a_fetch_that_holds_the_image_records_ok(self, service, acq_settings):
        work, _ = _work_with_source(service)

        result = _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id)

        assert result.fetch_outcome is FetchOutcome.OK
        source = _source_of(service, work)
        assert (source.last_fetch_status, source.last_fetch_outcome) == (FetchStatus.OK, FetchOutcome.OK)

    def test_a_fetch_failing_after_an_unasked_one_replaces_its_outcome(self, service, acq_settings):
        """The outcome is the last fetch's: a later failure of another kind does not leave the earlier one standing."""
        work, _ = _artic_work(service)
        _acquisition(service, acq_settings, _serves(b""), route=_artic_reads(ImageSearchFailure("down"))).acquire(work.id)

        _acquisition(service, acq_settings, _serves(b""), route=_artic_reads(FetchLocator.none("none"))).acquire(work.id)

        assert _source_of(service, work).last_fetch_outcome is FetchOutcome.NONE_HELD


@pytest.mark.parametrize("outcome", list(FetchOutcome))
def test_every_outcome_leaves_a_coarse_status_an_older_release_reads(service, settings, outcome):
    """A row with an outcome holds one of v0.11.0's three statuses, `failed` for every non-success."""
    _work, source = _work_with_source(service)

    service.record_fetch(source.id, status=outcome.fetch_status, outcome=outcome)

    connection = sqlite3.connect(settings.catalogue_path)
    try:
        ((status, said),) = connection.execute(
            'SELECT "last_fetch_status", "last_fetch_outcome" FROM sources WHERE "id" = ?', (source.id,)
        ).fetchall()
    finally:
        connection.close()
    assert said == str(outcome)
    assert status in _V0_11_FETCH_STATUS
    assert (status == "failed") == (outcome not in (FetchOutcome.OK, FetchOutcome.PARTIAL_TILES))


def test_an_outcome_whose_coarse_status_disagrees_is_refused(service):
    _work, source = _work_with_source(service)

    with pytest.raises(ValueError, match="has status failed, not ok"):
        service.record_fetch(source.id, status=FetchStatus.OK, outcome=FetchOutcome.UNASKED)


def test_a_fetch_recorded_with_no_outcome_clears_the_last_one(service):
    _work, source = _work_with_source(service)
    service.record_fetch(source.id, status=FetchStatus.FAILED, outcome=FetchOutcome.LINK_GONE)

    updated = service.record_fetch(source.id, status=FetchStatus.FAILED)

    assert updated.last_fetch_outcome is None


class TestReadingAnOutcomeBack:
    """The column is built to grow, and an older release writes the coarse one alone: both are read for what they are."""

    @staticmethod
    def _row(**columns):
        return {
            "id": "s1",
            "artwork_id": "a1",
            "url": "https://gallery.example.com/a.jpg",
            "provider": "gallery_site",
            "source_class": "institutional",
            "acquisition_method": "direct_http",
            "rights_status": "unknown",
            "is_primary": 1,
            "confidence": None,
            "selection_rationale": None,
            "last_fetched_at": None,
            **columns,
        }

    def test_an_outcome_beside_a_coarse_status_written_after_it_is_not_read(self):
        """Rolled back, a release that writes no outcome fetched it ok; rolled forward, `unasked` is an older fetch's."""
        source = sqlite_store._source(self._row(last_fetch_status="ok", last_fetch_outcome="unasked"))

        assert (source.last_fetch_status, source.last_fetch_outcome) == (FetchStatus.OK, None)

    def test_an_outcome_a_newer_release_wrote_reads_as_unclassified(self):
        source = sqlite_store._source(self._row(last_fetch_status="failed", last_fetch_outcome="throttled"))

        assert (source.last_fetch_status, source.last_fetch_outcome) == (FetchStatus.FAILED, None)

    def test_a_stored_outcome_that_is_not_text_is_refused(self):
        with pytest.raises(TypeError, match="is text"):
            sqlite_store._source(self._row(last_fetch_status="failed", last_fetch_outcome=3))

    def test_a_row_from_before_the_column_reads_as_no_outcome(self):
        source = sqlite_store._source(self._row(last_fetch_status="failed"))

        assert source.last_fetch_outcome is None


# -- the remedies a household page shows --------------------------------------


@pytest.mark.parametrize("condition", sorted(DEPLOYMENT_REMEDIES))
def test_no_remedy_a_household_page_shows_names_a_setting(condition):
    """The Work page, Activity › Queue and MCP show a paused work's remedy; none of them names a setting.

    Read as those surfaces read it, through a paused work's state, and driven
    from `DEPLOYMENT_REMEDIES` itself so a remedy added later is held too. A
    setting is an upper-case word with an underscore, or the `.env` file: the
    setup notes' and the journal's, not the household's (the owner's ruling of
    2026-10-11).
    """
    remedy = AcquisitionState("w-1", AcquisitionPhase.PAUSED, condition=condition).remedy

    assert remedy is not None
    assert not re.search(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b|\.env\b", remedy), remedy


def _png_bytes(width: int, height: int) -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    Image.new("RGB", (width, height), (40, 90, 40)).save(buffer, format="PNG")
    return buffer.getvalue()


#: A ceiling no deployment ships, so a check built from the default rather than the setting shows.
_CEILING = 64


@pytest.fixture
def ceiling(acq_settings, monkeypatch):
    """Acquisition at a 64 px ceiling, with Pillow bounded by it as the entry point bounds it.

    Pillow's limit and its warning filter are process-wide, so both are put back
    when the test ends: the limit by `monkeypatch`, the filters by `catch_warnings`.
    """
    import warnings

    from arrt.library.services.imaging import bound_decodes

    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", Image.MAX_IMAGE_PIXELS)
    with warnings.catch_warnings():
        bound_decodes(_CEILING)
        yield replace(acq_settings, tile_max_pixels=_CEILING)


def _tiled_source(service):
    return _work_with_source(service, method=AcquisitionMethod.DEZOOMIFY, url="https://www.artic.edu/iiif/2/abc/info.json")


#: Both fetch routes, each serving `payload`: one request, or tiles assembled by the fetcher.
_ROUTES = {
    "direct": (_work_with_source, lambda payload: {"open_stream": _serves(payload)}),
    "tiled": (
        _tiled_source,
        lambda payload: {"open_stream": _serves(b""), "fetch_tiles": _Tiles(_Arrives(TileOutcome.COMPLETE, payload))},
    ),
}


class TestThePixelCeiling:
    """One ceiling per side, on both routes: a JPEG over it is held at it, any other image over it is refused by name."""

    @pytest.mark.parametrize("route", list(_ROUTES))
    def test_an_over_ceiling_jpeg_is_held_at_the_ceiling_with_its_hash_and_size_recomputed(self, service, ceiling, route):
        import hashlib

        make, serving = _ROUTES[route]
        work, _ = make(service)
        served = _jpeg_bytes(120, 80)

        result = _acquisition(service, ceiling, **serving(served)).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.ACQUIRED, result.detail
        original = service.get_original(work.id)
        held = ceiling.art_root / original.relative_path
        with Image.open(held) as image:
            assert image.size == (64, 43)
            assert image.format == "JPEG"
        assert (original.width, original.height) == (64, 43)
        assert original.byte_size == held.stat().st_size != len(served)
        assert original.content_hash == hashlib.sha256(held.read_bytes()).hexdigest() != hashlib.sha256(served).hexdigest()
        assert [path.name for path in ceiling.originals_path.iterdir()] == [held.name], "a staged file was left behind"

    def test_a_portrait_is_held_at_the_ceiling_on_its_long_side(self, service, ceiling):
        work, _ = _work_with_source(service)

        _acquisition(service, ceiling, _serves(_jpeg_bytes(80, 120))).acquire(work.id)

        original = service.get_original(work.id)
        assert (original.width, original.height) == (43, 64)

    @pytest.mark.parametrize("route", list(_ROUTES))
    def test_an_over_ceiling_png_is_refused_by_name_and_nothing_is_held(self, service, ceiling, route):
        make, serving = _ROUTES[route]
        work, source = make(service)

        result = _acquisition(service, ceiling, **serving(_png_bytes(120, 80))).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "120×80 PNG" in result.detail, result.detail
        assert "64 px ceiling" in result.detail, result.detail
        assert service.get_original(work.id) is None
        refreshed = next(s for s in service.list_sources(work.id) if s.id == source.id)
        assert refreshed.last_fetch_status is FetchStatus.FAILED
        assert list(ceiling.originals_path.glob("*")) == [], "the refused bytes were left on disk"

    def test_a_png_within_the_ceiling_is_held_as_it_came(self, service, ceiling):
        work, _ = _work_with_source(service)
        served = _png_bytes(64, 40)

        result = _acquisition(service, ceiling, _serves(served)).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.ACQUIRED
        original = service.get_original(work.id)
        assert (ceiling.art_root / original.relative_path).read_bytes() == served

    def test_an_image_over_the_decode_limit_is_too_large_not_unreadable(self, service, ceiling):
        # 20,000 × 10,000 is 200 million pixels, over what Pillow's default
        # decodes (178,956,970), which bounds decodes at a ceiling this small:
        # Pillow refuses to open it, and the refusal is about its size.
        work, _ = _work_with_source(service)

        result = _acquisition(service, ceiling, _serves(_png_header_claiming(20_000, 10_000))).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.FAILED
        assert "more pixels than this server decodes" in result.detail, result.detail
        assert "178956970" in result.detail
        assert "not a readable image" not in result.detail
        assert list(ceiling.originals_path.glob("*")) == []

    def test_a_jpeg_over_four_times_a_small_ceiling_s_area_is_reduced_not_refused(self, service, ceiling):
        # 200 × 100 is 20,000 pixels, over four times the 64 px ceiling's area
        # (16,384) and far under Pillow's default: a lowered ceiling bounds what
        # is held, and does not make the image undecodable.
        work, _ = _work_with_source(service)

        result = _acquisition(service, ceiling, _serves(_jpeg_bytes(200, 100))).acquire(work.id)

        assert result.outcome is AcquisitionOutcome.ACQUIRED, result.detail
        original = service.get_original(work.id)
        assert (original.width, original.height) == (64, 32)

    def test_bytes_that_are_no_image_are_still_unreadable_under_the_ceiling(self, service, ceiling):
        work, _ = _work_with_source(service)

        result = _acquisition(service, ceiling, _serves(b"a 200 response that is not an image" * 5)).acquire(work.id)

        assert "not a readable image" in result.detail


class TestBoundingDecodes:
    """Pillow's process-wide guard is this server's number, set once at startup from the ceiling, never below Pillow's own."""

    @staticmethod
    def _opens(path: Path) -> bool:
        try:
            with Image.open(path):
                return True
        except Image.DecompressionBombError:
            return False

    def test_pillow_refuses_above_four_times_a_large_ceiling_s_area_and_says_nothing_below_it(self, monkeypatch, tmp_path):
        # 7,000 px per side is the smallest round ceiling whose four squares
        # (196 million) are over Pillow's default refusal point, so the number
        # built from the ceiling is the one that shows.
        import warnings

        from arrt.library.services.imaging import bound_decodes, decode_limit

        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", Image.MAX_IMAGE_PIXELS)
        within, over = tmp_path / "within.png", tmp_path / "over.png"
        within.write_bytes(_png_header_claiming(14_000, 14_000))  # exactly the limit: 196,000,000 pixels
        over.write_bytes(_png_header_claiming(14_001, 14_000))
        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter("always")
            bound_decodes(7_000)
            assert (self._opens(within), self._opens(over)) == (True, False)

        assert decode_limit(7_000) == 4 * 7_000 * 7_000
        assert [warning for warning in said if issubclass(warning.category, Image.DecompressionBombWarning)] == []

    def test_a_small_ceiling_leaves_every_image_pillow_s_default_opens_decodable(self, monkeypatch, tmp_path):
        """A held original between four times a lowered ceiling's area and Pillow's default still opens and decodes.

        Masters, mats and palettes are made again from the original a work
        holds, and an original held above the ceiling is left as it is: the
        ceiling bounds new fetches, never what is already held.
        """
        import warnings

        from arrt.library.services.imaging import PILLOW_DEFAULT_MAX_IMAGE_PIXELS, bound_decodes, decode_limit

        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", Image.MAX_IMAGE_PIXELS)
        held = tmp_path / "held.jpg"
        held.write_bytes(_jpeg_bytes(200, 100))  # 20,000 pixels: over 4 × 64², far under the floor
        at_the_floor, over_the_floor = tmp_path / "at.png", tmp_path / "over.png"
        at_the_floor.write_bytes(_png_header_claiming(2, PILLOW_DEFAULT_MAX_IMAGE_PIXELS))
        over_the_floor.write_bytes(_png_header_claiming(2, PILLOW_DEFAULT_MAX_IMAGE_PIXELS + 1))
        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter("always")
            bound_decodes(_CEILING)
            with Image.open(held) as image:
                image.load()
                assert image.size == (200, 100)
            assert (self._opens(at_the_floor), self._opens(over_the_floor)) == (True, False)

        assert decode_limit(_CEILING) == 2 * PILLOW_DEFAULT_MAX_IMAGE_PIXELS
        assert [warning for warning in said if issubclass(warning.category, Image.DecompressionBombWarning)] == []

    @pytest.mark.uncacheable("reads Pillow's limit in a fresh interpreter, since this process's is set by bound_decodes")
    def test_the_floor_is_the_limit_pillow_ships(self):
        """Read from a fresh interpreter, where nothing has set the process-wide limit yet."""
        import subprocess
        import sys

        from arrt.library.services.imaging import PILLOW_DEFAULT_MAX_IMAGE_PIXELS

        shipped = subprocess.run(
            [sys.executable, "-I", "-c", "from PIL import Image; print(Image.MAX_IMAGE_PIXELS)"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

        assert int(shipped) == PILLOW_DEFAULT_MAX_IMAGE_PIXELS


class TestEachFailureRecordsItsKind:
    """What kind of failure each failed attempt met, which Activity › Queue groups by and the journal carries."""

    @pytest.mark.parametrize(
        ("serving", "kind"),
        [
            (lambda: _refuses(HttpRefused(404)), FailureKind.HTTP_MISSING),
            (lambda: _refuses(HttpRefused(503)), FailureKind.HTTP_SERVER),
            (lambda: _refuses(OSError(errno.ECONNRESET, "Connection reset by peer")), FailureKind.UNREACHABLE),
            (lambda: _serves(b""), FailureKind.EMPTY),
            (lambda: _serves(b"x" * 10_000_001), FailureKind.TOO_LARGE),
            (lambda: _serves(b"a 200 response that is not an image" * 5), FailureKind.UNREADABLE),
            (lambda: no_transport, FailureKind.UNEXPECTED),
        ],
        ids=["404", "503", "reset", "empty", "over-the-byte-ceiling", "not-an-image", "no-transport-wired"],
    )
    def test_a_direct_failure_records_its_kind_and_journals_it(self, service, acq_settings, serving, kind, caplog):
        work, _ = _work_with_source(service)

        with caplog.at_level(logging.INFO):
            result = _acquisition(service, acq_settings, serving()).acquire(work.id)

        assert result.failure_kind is kind
        (failed,) = [record for record in caplog.records if getattr(record, "event", None) == "acquisition.failed"]
        assert failed.failure_kind == str(kind)

    def test_an_over_ceiling_png_and_a_decode_bomb_are_too_large(self, service, ceiling):
        png, _ = _work_with_source(service)
        bomb, _ = _work_with_source(service, url="https://gallery.example.com/b.jpg")

        assert _acquisition(service, ceiling, _serves(_png_bytes(120, 80))).acquire(png.id).failure_kind is FailureKind.TOO_LARGE
        assert _acquisition(service, ceiling, _serves(_png_header_claiming(20_000, 10_000))).acquire(bomb.id).failure_kind is (
            FailureKind.TOO_LARGE
        )

    def test_a_refused_url_and_a_method_with_no_path_record_theirs(self, service, acq_settings):
        refused, _ = _work_with_source(service, url="https://intranet.example.com/a.jpg")
        api, _ = _work_with_source(service, method=AcquisitionMethod.API, url="https://api.example.com/a")
        private = _acquisition(service, acq_settings, _serves(b""), resolve=lambda _host: ["127.0.0.1"])

        assert private.acquire(refused.id).failure_kind is FailureKind.URL_REFUSED
        assert _acquisition(service, acq_settings, _serves(b"")).acquire(api.id).failure_kind is FailureKind.NO_FETCH_PATH

    def test_a_tile_fetch_s_kind_is_recorded_as_the_fetcher_said_it(self, service, acq_settings):
        work, _ = _tiled_source(service)
        timed_out = TileResult(
            TileOutcome.FAILED, None, 0, None, None, "the tile fetch did not finish within 30s", FailureKind.TIMED_OUT
        )

        result = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=lambda *_a, **_k: timed_out).acquire(work.id)

        assert result.failure_kind is FailureKind.TIMED_OUT

    def test_an_answer_the_outcome_classifies_carries_no_kind(self, service, acq_settings):
        work, _ = _artic_work(service)

        result = _acquisition(
            service, acq_settings, _serves(b""), route=_artic_reads(ImageSearchFailure("the museum answered 503"))
        ).acquire(work.id)

        assert result.fetch_outcome is FetchOutcome.UNASKED
        assert result.failure_kind is None

    def test_a_success_carries_no_kind(self, service, acq_settings):
        work, _ = _work_with_source(service)

        assert _acquisition(service, acq_settings, _serves(_jpeg_bytes())).acquire(work.id).failure_kind is None


def _events(caplog, name):
    return [record for record in caplog.records if getattr(record, "event", None) == name]


class TestTheJournalCountsWhatAcquisitionDid:
    """Each outcome a journal reader counts is one event, with the fields the count is broken down by."""

    def test_an_acquisition_is_journalled_with_its_size(self, service, acq_settings, caplog):
        work, _ = _work_with_source(service)

        with caplog.at_level(logging.INFO):
            _acquisition(service, acq_settings, _serves(_jpeg_bytes(120, 80))).acquire(work.id)

        (said,) = _events(caplog, "acquisition.acquired")
        assert (said.artwork_id, said.provider, said.outcome) == (work.id, "gallery_site", "ok")
        assert (said.width, said.height, said.reduced) == (120, 80, False)
        assert said.byte_size == service.get_original(work.id).byte_size

    def test_one_reduced_to_the_ceiling_says_so(self, service, ceiling, caplog):
        work, _ = _work_with_source(service)

        with caplog.at_level(logging.INFO):
            _acquisition(service, ceiling, _serves(_jpeg_bytes(120, 80))).acquire(work.id)

        (said,) = _events(caplog, "acquisition.acquired")
        assert (said.width, said.height, said.reduced) == (64, 43, True)

    def test_a_partial_refetch_refused_is_journalled_as_the_held_image_kept(self, service, acq_settings, caplog):
        work, source = _tiled_source(service)
        acquisition = _acquisition(service, acq_settings, _serves(b""), fetch_tiles=_Tiles(_whole(400, 300), _gappy(120, 90)))
        acquisition.acquire(work.id)

        with caplog.at_level(logging.INFO):
            acquisition.acquire(work.id, source_id=source.id)

        (said,) = _events(caplog, "acquisition.kept_held")
        assert (said.artwork_id, said.outcome) == (work.id, "partial_tiles")
        assert _events(caplog, "acquisition.acquired") == []

    def test_bytes_that_are_no_image_are_journalled_as_unreadable(self, service, acq_settings, caplog):
        work, _ = _work_with_source(service)

        with caplog.at_level(logging.INFO):
            _acquisition(service, acq_settings, _serves(b"not an image at all" * 8)).acquire(work.id)

        (said,) = _events(caplog, "acquisition.unreadable")
        assert (said.artwork_id, said.error) == (work.id, "UnidentifiedImageError")
