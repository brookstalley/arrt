"""The dezoomify wrapper, against the contract the real binary was observed to have.

The fakes here reproduce behaviours recorded from `dezoomify-rs 2.18.1`: a
zero-byte file left behind on total failure, a usable image left behind on a
partial one, both under exit code 1, and the saved-file announcement on stderr.
A fake that returned tidy exit codes would test a binary this product does not
have.
"""

import errno
import json
import logging
import os
import shutil
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from arrt import atomic
from arrt import clock as ambient
from arrt.library.acquisition.dezoomify import (
    JPEG_TILES_NAME,
    TILE_CACHE_MAX_AGE,
    DezoomifyUnavailable,
    TileCacheSweep,
    TileOutcome,
    reclaim_tile_cache,
    sweep_tile_cache,
    tile_fetch,
)
from arrt.library.sources.reading import JpegTiles
from arrt.persistence.records import FailureKind

ARGV_DUMP = "argv.json"


def _fake_binary(tmp_path: Path, body: str) -> Path:
    """A stand-in on disk, because the wrapper resolves and executes a real file."""
    script = tmp_path / "fake-dezoomify"
    script.write_text(
        "#!/bin/sh\n"
        # Every invocation records exactly what it was handed, which is what the
        # security assertion below reads. Written as one JSON array element per
        # argument so an argument containing spaces or `;` cannot be confused
        # with two arguments.
        f'python3 -c "import json,sys;'
        f"open(r'{tmp_path / ARGV_DUMP}','w').write(json.dumps(sys.argv[1:]))\" \"$@\"\n" + body
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _passed_argv(tmp_path: Path) -> list[str]:
    return json.loads((tmp_path / ARGV_DUMP).read_text())


def _run(tmp_path: Path, script: Path, url: str = "https://museum.example.com/info.json", **kwargs):
    defaults = {
        "destination": tmp_path / "out" / "work.jpg",
        "tile_cache": tmp_path / "tiles",
        "binary": str(script),
        "user_agent": "arrt/1.0 (probe)",
        "max_width": 8192,
        "max_height": 8192,
        "timeout_seconds": 30,
    }
    return tile_fetch(url, **{**defaults, **kwargs})


# The last argv element is the destination and the one before it is the URL.
SAVES_IMAGE = 'printf "x%.0s" $(seq 1 100) > "$(eval echo \\${$#})"\nexit 0\n'
ZERO_BYTE_THEN_FAIL = ': > "$(eval echo \\${$#})"\necho "[ERROR] Could not get any tile for the image." >&2\nexit 1\n'
PARTIAL = (
    'printf "x%.0s" $(seq 1 500) > "$(eval echo \\${$#})"\n'
    "echo \"[WARN ] Only 120 tiles out of 238 could be downloaded. The resulting image was still created in 'x'.\" >&2\n"
    "exit 1\n"
)
WRITES_NOTHING = 'echo "[WARN ] Reached end of input. Exiting..." >&2\nexit 0\n'

#: The last two lines `dezoomify-rs 2.18.1` wrote on a full disk, copied from an
#: observed run (2026-11-20: the generic dezoomer over sixteen 512 px tiles
#: served locally, writing to a 1 MiB HFS+ volume on macOS). It exited 1 and
#: left a truncated, non-empty file of 860,160 bytes.
FULL_DISK_LINES = (
    "[WARN ] Error when finalizing image: No space left on device (os error 28)\n"
    "[ERROR] Input/Output error: No space left on device (os error 28)\n"
)
#: The same run with the tile cache on that volume too: a line per tile it could
#: not cache, before the same two lines. One of them, copied from that run.
CACHE_FULL_LINE = (
    "[WARN ] Unable to write http://127.0.0.1:18765/tile_3_3.jpg to the tile cache mnt/cache: "
    "No space left on device (os error 28)\n"
)


def _emits(lines: str) -> str:
    """Shell that writes `lines` to stderr verbatim."""
    return "".join(f"printf '%s\\n' '{line}' >&2\n" for line in lines.splitlines())


FULL_DISK = 'printf "x%.0s" $(seq 1 500) > "$(eval echo \\${$#})"\n' + _emits(FULL_DISK_LINES) + "exit 1\n"
#: The observed run's last line with another `errno` in it (5, `EIO`), the
#: number and the system's words swapped and the rest as the binary wrote it: a
#: fault `atomic.DISK_FAULT_ERRNOS` does not hold today, for a test that adds it.
A_DISK_FAULT_WITH_NO_WORDS = (
    'printf "x%.0s" $(seq 1 500) > "$(eval echo \\${$#})"\n'
    + _emits(f"[ERROR] Input/Output error: {os.strerror(errno.EIO)} (os error {errno.EIO})\n")
    + "exit 1\n"
)
#: A finished image whose tiles could not be cached: the fetch worked.
CACHE_FULL_ONLY = SAVES_IMAGE.replace("exit 0\n", _emits(CACHE_FULL_LINE) + "exit 0\n")


#: The tests that run the wrapper's child process, which is what they test.
_RUNS_THE_CHILD = pytest.mark.uncacheable(
    "runs the wrapper's real child process against a stand-in binary: "
    "what the child is handed and how its exit is read are what is tested"
)


@_RUNS_THE_CHILD
class TestSecurityOfTheInvocation:
    """The plan's bar: assert on the argv passed, not on the absence of a crash."""

    def test_a_url_with_shell_metacharacters_arrives_as_one_inert_element(self, tmp_path):
        hostile = "https://museum.example.com/a;touch OWNED;$(whoami)/info.json"
        script = _fake_binary(tmp_path, SAVES_IMAGE)

        _run(tmp_path, script, url=hostile)

        argv = _passed_argv(tmp_path)
        # One element, byte-for-byte — not split on the space or the semicolon.
        assert hostile in argv
        assert argv.count(hostile) == 1
        assert not (tmp_path / "OWNED").exists()

    def test_the_url_is_never_concatenated_into_another_argument(self, tmp_path):
        url = "https://museum.example.com/info.json"
        script = _fake_binary(tmp_path, SAVES_IMAGE)

        _run(tmp_path, script, url=url)

        argv = _passed_argv(tmp_path)
        # A URL glued to a flag would still "contain" the URL, so the check is
        # that no *other* element carries it.
        assert [arg for arg in argv if url in arg] == [url]

    def test_the_url_is_fenced_off_from_the_options(self, tmp_path):
        """Argument injection, which the argv list above does nothing about.

        A URL beginning with `-` is read by the binary's *own* parser as a flag, so
        a museum composing one out of `config.iiif_url` could override `--max-width`
        or `--tile-cache` on the loader host. `check_fetchable` refuses it a caller
        earlier — a `-` string parses to no scheme — so there is no input reaching
        here that makes this separator change the outcome, and this assertion is
        structural for that reason. It is what stops the fence being deleted as
        redundant by someone who does not know the guarantee lives in another
        module. Dropping `"--"` from the argv fails this and nothing else.
        """
        url = "https://museum.example.com/info.json"
        script = _fake_binary(tmp_path, SAVES_IMAGE)

        _run(tmp_path, script, url=url)

        argv = _passed_argv(tmp_path)
        assert "--" in argv, "the end-of-options separator is gone"
        # Everything after it is positional: the URL, then the staged destination.
        assert argv[argv.index("--") + 1] == url
        assert argv.index("--") == len(argv) - 3

    def test_the_child_is_given_no_stdin_to_prompt_on(self, tmp_path, monkeypatch):
        # White-box on purpose, and for the same reason the argv assertion above
        # is: the property that matters is what the child is handed. Under pytest
        # the parent's own stdin is already closed, so a fake that tries to read
        # returns immediately whether or not this is wired correctly — a test
        # shaped that way passes with `stdin=None` and proves nothing.
        import subprocess as sp

        seen = {}
        real = sp.run

        def capture(*args, **kwargs):
            seen.update(kwargs)
            return real(*args, **kwargs)

        monkeypatch.setattr(sp, "run", capture)
        _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE))

        assert seen["stdin"] is sp.DEVNULL

    def test_an_image_index_is_always_supplied(self, tmp_path):
        # Omitting it is what sends the binary to an interactive prompt when a
        # source offers several images.
        script = _fake_binary(tmp_path, SAVES_IMAGE)
        _run(tmp_path, script)
        assert "--image-index" in _passed_argv(tmp_path)


#: The sizes of one Art Institute image (its `info.json`, 2026-11-30).
JPEG = JpegTiles(width=6667, height=8288, tile_width=256, tile_height=128, scale_factors=(1, 2, 4))
SERVICE = "https://museum.example.com/iiif/2/an-image"


@_RUNS_THE_CHILD
class TestTilesAskedForAsJpeg:
    """A holder that refuses the PNG tiles it lists: the binary is handed a document, not the holder's URL."""

    def test_the_binary_is_given_a_level_0_document_for_the_checked_address(self, tmp_path):
        result = _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE), url=SERVICE, jpeg=JPEG)

        argv = _passed_argv(tmp_path)
        handed = Path(argv[argv.index("--") + 1])
        document = json.loads(handed.read_text())
        assert document["@id"] == SERVICE
        assert (document["width"], document["height"]) == (6667, 8288)
        assert document["tiles"] == [{"width": 256, "height": 128, "scaleFactors": [1, 2, 4]}]
        # Level 0 and JPEG alone: level 1 and 2 were not chosen because 2 implies PNG whatever `formats` says.
        assert document["profile"][0] == "http://iiif.io/api/image/2/level0.json"
        assert document["profile"][1]["formats"] == ["jpg"]
        assert document["@context"] == "http://iiif.io/api/image/2/context.json"
        assert result.outcome is TileOutcome.COMPLETE

    def test_the_document_is_in_the_tile_cache_by_absolute_path_so_reclaiming_takes_it(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE), url=SERVICE, jpeg=JPEG, tile_cache=Path("tiles"))

        argv = _passed_argv(tmp_path)
        handed = Path(argv[argv.index("--") + 1])
        assert handed.is_absolute()
        assert handed == (tmp_path / "tiles" / JPEG_TILES_NAME).resolve()

    def test_the_holders_url_reaches_the_binary_nowhere_else(self, tmp_path):
        _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE), url=SERVICE, jpeg=JPEG)

        assert not [arg for arg in _passed_argv(tmp_path) if SERVICE in arg]

    def test_a_retry_replaces_what_an_earlier_attempt_wrote(self, tmp_path):
        script = _fake_binary(tmp_path, ZERO_BYTE_THEN_FAIL)
        _run(tmp_path, script, url=f"{SERVICE}-old", jpeg=JPEG)
        _run(tmp_path, script, url=SERVICE, jpeg=JPEG)

        assert json.loads((tmp_path / "tiles" / JPEG_TILES_NAME).read_text())["@id"] == SERVICE

    def test_each_header_is_one_argument_of_its_own_beside_the_user_agent(self, tmp_path):
        script = _fake_binary(tmp_path, SAVES_IMAGE)
        _run(tmp_path, script, headers=(("AIC-User-Agent", "a name; $(whoami)"), ("X-Other", "two")))

        argv = _passed_argv(tmp_path)
        sent = [argv[i + 1] for i, arg in enumerate(argv) if arg == "--header"]
        assert sent == ["User-Agent: arrt/1.0 (probe)", "AIC-User-Agent: a name; $(whoami)", "X-Other: two"]

    def test_without_a_description_the_binary_reads_the_url_and_no_document_is_written(self, tmp_path):
        _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE), url=SERVICE)

        argv = _passed_argv(tmp_path)
        assert argv[argv.index("--") + 1] == SERVICE
        assert not (tmp_path / "tiles" / JPEG_TILES_NAME).exists()


@_RUNS_THE_CHILD
class TestClassification:
    def test_a_saved_image_is_complete(self, tmp_path):
        script = _fake_binary(tmp_path, SAVES_IMAGE)
        result = _run(tmp_path, script)
        assert result.outcome is TileOutcome.COMPLETE
        assert result.usable
        assert result.byte_size == 100

    def test_exit_one_with_a_real_image_is_partial_not_failed(self, tmp_path):
        # The observed shape: most tiles arrived, the image is usable, exit is 1.
        script = _fake_binary(tmp_path, PARTIAL)
        result = _run(tmp_path, script)
        assert result.outcome is TileOutcome.PARTIAL
        assert result.usable
        assert (result.tiles_fetched, result.tiles_expected) == (120, 238)

    def test_a_partial_image_is_kept_on_disk(self, tmp_path):
        # The 2024 code deleted this file, which made `partial_tiles`
        # unrecordable in practice.
        script = _fake_binary(tmp_path, PARTIAL)
        result = _run(tmp_path, script)
        assert result.path is not None
        assert result.path.exists()
        assert result.path.stat().st_size == 500

    def test_exit_one_with_a_zero_byte_file_is_failed(self, tmp_path):
        script = _fake_binary(tmp_path, ZERO_BYTE_THEN_FAIL)
        result = _run(tmp_path, script)
        assert result.outcome is TileOutcome.FAILED
        assert not result.usable
        assert result.kind is FailureKind.TILES_FAILED

    def test_the_zero_byte_file_is_removed_not_left_to_be_found(self, tmp_path):
        script = _fake_binary(tmp_path, ZERO_BYTE_THEN_FAIL)
        result = _run(tmp_path, script)
        assert result.path is None
        assert not (tmp_path / "out" / "work.jpg").exists()

    def test_a_removal_that_cannot_happen_is_logged_rather_than_raised(self, tmp_path, caplog, monkeypatch):
        """This module promises one bad source never ends the pass over the works
        behind it, and its own cleanup was the one path that could break that.

        Discarding an unusable output used to unlink without a guard, so a
        read-only mount or a permissions problem raised `OSError` out of
        `tile_fetch`, through `_acquire_tiled` — which catches nothing — and ended
        the whole acquisition, over a leftover file, on the path that exists to
        clean up after a failure. The sibling helpers in `direct.py` and
        `service.py` already logged and carried on; this one did not.
        """
        import arrt.library.acquisition.dezoomify as module

        script = _fake_binary(tmp_path, ZERO_BYTE_THEN_FAIL)
        real_unlink = Path.unlink

        def refuses(self, *args, **kwargs):
            # The staged name, not the destination: the binary writes to
            # `.<stem>.<token>.partial<suffix>` and it is the staged file that is discarded.
            if self.name.startswith(".work.") and self.name.endswith(".partial.jpg"):
                raise PermissionError("read-only file system")
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", refuses)

        with caplog.at_level("WARNING", logger=module.__name__):
            result = _run(tmp_path, script)

        # Still a reported failure rather than an exception, which is the contract.
        assert result.outcome is TileOutcome.FAILED
        assert not result.usable
        assert "could not remove" in caplog.text

    def test_exit_zero_with_no_file_is_failed(self, tmp_path):
        # The trap the probe found: reading no input and writing nothing exits 0.
        script = _fake_binary(tmp_path, WRITES_NOTHING)
        result = _run(tmp_path, script)
        assert result.outcome is TileOutcome.FAILED

    def test_a_failure_carries_the_binarys_own_reason(self, tmp_path):
        script = _fake_binary(tmp_path, ZERO_BYTE_THEN_FAIL)
        result = _run(tmp_path, script)
        assert "Could not get any tile" in result.detail

    def test_an_unrecognised_failure_message_is_called_partial_not_complete(self, tmp_path):
        # An image, a non-zero exit, and no tile counts to read — the shape a
        # reworded message in a later release produces. Complete is the claim
        # that would be silently wrong, recording a gappy image as `ok` and
        # reclaiming the tiles a retry would have used.
        rephrased = _fake_binary(
            tmp_path,
            'printf "x%.0s" $(seq 1 100) > "$(eval echo \\${$#})"\n'
            'echo "[WARN ] 120/238 tiles retrieved; output written with gaps." >&2\n'
            "exit 1\n",
        )
        result = _run(tmp_path, rephrased)

        assert result.outcome is TileOutcome.PARTIAL
        assert result.usable
        assert (result.tiles_fetched, result.tiles_expected) == (None, None)
        assert "does not recognise" in result.detail

    def test_a_full_disk_is_raised_as_the_disk_saying_it_is_full(self, tmp_path):
        """Not a partial image from what the binary left, nor a failure counted against the work: the disk's fault."""
        script = _fake_binary(tmp_path, FULL_DISK)

        with pytest.raises(OSError, match="the disk is full") as raised:
            _run(tmp_path, script)

        assert raised.value.errno == errno.ENOSPC
        assert raised.value.errno in atomic.DISK_FAULT_ERRNOS, "the queue pauses only on these"
        assert "No space left on device" in str(raised.value)
        assert not list((tmp_path / "out").iterdir()), "the truncated file was left to be found"

    def test_a_disk_fault_with_no_words_of_its_own_is_raised_with_the_systems(self, tmp_path, monkeypatch):
        """A member added to the set before its words: the disk's `OSError` in the system's words, never a `KeyError`."""
        monkeypatch.setattr(atomic, "DISK_FAULT_ERRNOS", atomic.DISK_FAULT_ERRNOS | {errno.EIO})
        script = _fake_binary(tmp_path, A_DISK_FAULT_WITH_NO_WORDS)

        with pytest.raises(OSError, match="the tile fetch could not write the image") as raised:
            _run(tmp_path, script)

        assert raised.value.errno == errno.EIO
        assert type(raised.value) is OSError
        assert str(raised.value.strerror).startswith(f"the disk refused the write ({os.strerror(errno.EIO)})")
        assert not list((tmp_path / "out").iterdir()), "the truncated file was left to be found"

    def test_a_tile_cache_that_could_not_be_written_is_no_fault_when_the_image_was(self, tmp_path):
        script = _fake_binary(tmp_path, CACHE_FULL_ONLY)

        result = _run(tmp_path, script)

        assert result.outcome is TileOutcome.COMPLETE

    def test_a_timeout_is_a_failure_and_says_so(self, tmp_path):
        script = _fake_binary(tmp_path, "sleep 5\nexit 0\n")
        result = _run(tmp_path, script, timeout_seconds=1)
        assert result.outcome is TileOutcome.FAILED
        assert "did not finish" in result.detail
        assert result.kind is FailureKind.TIMED_OUT


class TestTheTileCache:
    @_RUNS_THE_CHILD
    def test_the_cache_directory_is_created_before_invoking(self, tmp_path):
        # Observed: given a missing directory the binary warns per tile and
        # caches nothing, losing the retry this directory exists for.
        cache = tmp_path / "tiles" / "nested"
        script = _fake_binary(tmp_path, SAVES_IMAGE)
        _run(tmp_path, script, tile_cache=cache)
        assert cache.is_dir()

    @_RUNS_THE_CHILD
    def test_the_cache_path_is_passed_to_the_binary(self, tmp_path):
        cache = tmp_path / "tiles"
        script = _fake_binary(tmp_path, SAVES_IMAGE)
        _run(tmp_path, script, tile_cache=cache)
        argv = _passed_argv(tmp_path)
        assert argv[argv.index("--tile-cache") + 1] == str(cache)

    def test_reclaiming_removes_the_tree(self, tmp_path):
        cache = tmp_path / "tiles"
        cache.mkdir()
        (cache / "a-tile.png").write_bytes(b"x")
        reclaim_tile_cache(cache)
        assert not cache.exists()

    def test_reclaiming_a_cache_that_is_already_gone_is_not_an_error(self, tmp_path):
        reclaim_tile_cache(tmp_path / "never-existed")


#: The instant a sweep is judged at; each cached file's time is set against it.
_SWEPT_AT = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def _cached(cache, name, *, age, sizes=(100,)):
    """One source's cached tiles under `cache/name`, the newest `age` before `_SWEPT_AT` and the rest a year older."""
    directory = cache / name
    directory.mkdir(parents=True)
    for number, size in enumerate(sizes):
        tile = directory / f"tile-{number}.png"
        tile.write_bytes(b"x" * size)
        when = (_SWEPT_AT - age - (timedelta(days=365) if number else timedelta())).timestamp()
        os.utime(tile, (when, when))
    # The directory itself as old as its oldest tile: its age is read from what it holds.
    old = (_SWEPT_AT - timedelta(days=400)).timestamp()
    os.utime(directory, (old, old))
    return directory


class TestSweepingTheTileCache:
    def test_a_source_kept_and_changed_within_the_week_stays_and_everything_else_goes(self, tmp_path):
        cache = tmp_path / "tile-cache"
        fresh = _cached(cache, "kept-and-fresh", age=timedelta(days=6, hours=23), sizes=(100, 50))
        stale = _cached(cache, "kept-and-stale", age=timedelta(days=7, hours=1))
        unwanted = _cached(cache, "not-kept", age=timedelta(hours=1), sizes=(30,))
        stray = cache / "a-stray-file"
        stray.write_bytes(b"x" * 7)

        swept = sweep_tile_cache(cache, keep={"kept-and-fresh", "kept-and-stale"}.__contains__, now=_SWEPT_AT)

        assert fresh.is_dir()
        assert [path.exists() for path in (stale, unwanted, stray)] == [False, False, False]
        assert swept == TileCacheSweep(kept=1, kept_bytes=150, removed=3, removed_bytes=100 + 30 + 7)

    def test_a_directory_s_age_is_its_newest_tile_s_not_its_own(self, tmp_path):
        cache = tmp_path / "tile-cache"
        directory = _cached(cache, "source", age=timedelta(hours=1), sizes=(10, 10, 10))

        sweep_tile_cache(cache, keep=lambda _name: True, now=_SWEPT_AT)

        assert directory.is_dir()

    def test_the_age_limit_outlasts_the_whole_retry_schedule(self, tmp_path):
        """A source's tiles last, unchanged, from its first failure past the schedule's last retry, which resumes from them.

        Read from the schedule the queue follows (`RETRY_AFTER`), so a longer
        schedule fails here rather than the sweep quietly deleting what a
        scheduled retry would resume from.
        """
        from arrt.library.acquisition.queue import RETRY_AFTER

        whole_schedule = sum(RETRY_AFTER, timedelta())
        cache = tmp_path / "tile-cache"
        at_the_last_retry = _cached(cache, "a-at-the-last-retry", age=whole_schedule)
        past_the_limit = _cached(cache, "b-past-the-limit", age=TILE_CACHE_MAX_AGE + timedelta(minutes=1))

        sweep_tile_cache(cache, keep=lambda _name: True, now=_SWEPT_AT)

        assert whole_schedule < TILE_CACHE_MAX_AGE
        assert (at_the_last_retry.is_dir(), past_the_limit.exists()) == (True, False)

    def test_the_age_limit_is_the_week_an_operator_is_told(self):
        """The operator is told the cache reclaims anything unchanged for a week; a longer limit holds disk it promised back."""
        assert timedelta(days=7) == TILE_CACHE_MAX_AGE

    def test_a_cache_that_cannot_be_listed_is_an_empty_sweep_and_is_logged(self, tmp_path, monkeypatch, caplog):
        cache = tmp_path / "tile-cache"
        _cached(cache, "source", age=timedelta(days=30))
        real_iterdir = Path.iterdir

        def iterdir(self):
            if self == cache:
                raise PermissionError(errno.EACCES, "Permission denied", str(self))
            return real_iterdir(self)

        monkeypatch.setattr(Path, "iterdir", iterdir)

        with caplog.at_level(logging.WARNING):
            swept = sweep_tile_cache(cache, keep=lambda _name: False, now=_SWEPT_AT)

        assert swept == TileCacheSweep()
        failed_event = "acquisition.tile_cache_sweep_failed"
        (failed,) = [record for record in caplog.records if getattr(record, "event", None) == failed_event]
        assert failed.errno == errno.EACCES

    def test_a_cache_that_was_never_made_is_an_empty_sweep(self, tmp_path):
        assert sweep_tile_cache(tmp_path / "never-made", keep=lambda _name: True, now=_SWEPT_AT) == TileCacheSweep()

    def test_one_directory_that_cannot_be_removed_is_counted_and_logged_and_the_rest_are_swept(
        self, tmp_path, monkeypatch, caplog
    ):
        cache = tmp_path / "tile-cache"
        stuck = _cached(cache, "a-stuck", age=timedelta(hours=1))
        loose = _cached(cache, "b-loose", age=timedelta(hours=1))
        real_rmtree = shutil.rmtree

        def rmtree(path, *args, **kwargs):
            if Path(path) == stuck:
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            real_rmtree(path, *args, **kwargs)

        monkeypatch.setattr(shutil, "rmtree", rmtree)

        with caplog.at_level(logging.WARNING):
            swept = sweep_tile_cache(cache, keep=lambda _name: False, now=_SWEPT_AT)

        assert (stuck.is_dir(), loose.exists()) == (True, False)
        assert (swept.removed, swept.unremovable) == (1, 1)
        (said,) = [record for record in caplog.records if getattr(record, "event", None) == "acquisition.tile_cache_unremovable"]
        assert (said.entry, said.errno) == ("a-stuck", errno.EACCES)


@_RUNS_THE_CHILD
class TestDestination:
    def test_the_staged_name_keeps_the_real_suffix_last(self, tmp_path):
        # The binary picks its output encoder from the extension, so a staged path
        # ending `.partial` is refused outright and every tiled fetch fails. That
        # is the binary's behaviour and the live suite witnesses it — but the
        # *name* is this module's choice, pure Python, and belongs where the
        # command CLAUDE.md names as the authority will actually run it.
        destination = tmp_path / "out" / "work.jpg"
        result = _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE), destination=destination)

        assert result.path.parent == destination.parent
        assert result.path.name.startswith(".work.")
        assert result.path.name.endswith(".partial.jpg")
        assert result.path.suffix == destination.suffix

    def test_two_fetches_of_one_work_never_stage_at_one_name(self, tmp_path):
        """Two attempts at the same work at once must not hand the binary one path.

        The binary refuses a path that exists, so a shared name would fail the
        second attempt; and the first attempt's promotion would move whatever the
        second had written. Each attempt's name is its own, and neither run
        leaves the other's file in question.
        """
        destination = tmp_path / "out" / "work.jpg"
        script = _fake_binary(tmp_path, SAVES_IMAGE)

        first = _run(tmp_path, script, destination=destination)
        second = _run(tmp_path, script, destination=destination)

        assert first.outcome is second.outcome is TileOutcome.COMPLETE
        assert first.path != second.path
        assert first.path.exists()
        assert second.path.exists()

    def test_the_destination_is_never_touched(self, tmp_path):
        # A held image stands at the destination. Nothing here may remove it or
        # write over it: a retry that fails must cost the work nothing, and
        # promotion is the caller's step.
        destination = tmp_path / "out" / "work.jpg"
        destination.parent.mkdir(parents=True)
        destination.write_bytes(b"the image the work is displaying")

        result = _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE), destination=destination)

        assert result.outcome is TileOutcome.COMPLETE
        assert result.path != destination
        assert destination.read_bytes() == b"the image the work is displaying"

    def test_a_failed_retry_leaves_the_held_image_alone(self, tmp_path):
        destination = tmp_path / "out" / "work.jpg"
        destination.parent.mkdir(parents=True)
        destination.write_bytes(b"the image the work is displaying")

        result = _run(tmp_path, _fake_binary(tmp_path, ZERO_BYTE_THEN_FAIL), destination=destination)

        assert result.outcome is TileOutcome.FAILED
        assert destination.read_bytes() == b"the image the work is displaying"

    def test_a_stale_staged_file_is_cleared_so_a_retry_is_not_refused(self, tmp_path):
        # The stand-in refuses to overwrite, which is what the real binary does.
        # A fake that overwrote happily would pass with the clearing removed.
        destination = tmp_path / "out" / "work.jpg"
        # The debris goes wherever the wrapper *actually* stages, learned from a
        # run rather than spelled here. Spelling it is how this test came to seed
        # a path the code no longer touched after a rename: the fake had nothing
        # to refuse, and the branch below sat undefended behind a green test.
        observed = _run(tmp_path, _fake_binary(tmp_path, SAVES_IMAGE), destination=destination)
        staged = observed.path
        staged.write_bytes(b"debris from an interrupted attempt")
        refuses_to_overwrite = _fake_binary(
            tmp_path,
            'if [ -e "$(eval echo \\${$#})" ]; then\n'
            '  echo "[ERROR] Destination file already exists" >&2\n'
            "  exit 1\n"
            "fi\n" + SAVES_IMAGE,
        )

        result = _run(tmp_path, refuses_to_overwrite, destination=destination)

        assert result.outcome is TileOutcome.COMPLETE
        assert result.byte_size == 100
        assert result.path.read_bytes() != b"debris from an interrupted attempt"

    @pytest.mark.parametrize("age", [timedelta(hours=1), timedelta(days=3)])
    def test_debris_from_a_killed_attempt_is_swept_once_stale_and_never_sooner(self, tmp_path, age):
        """Each attempt stages under a fresh name, so nothing would ever claim a killed one's file.

        The next attempt removes it once it is older than any attempt runs, and
        leaves a younger one, which may be another attempt still at work. Two
        ages, either side of the line, so neither half passes by the other's
        accident.
        """
        destination = tmp_path / "out" / "work.jpg"
        script = _fake_binary(tmp_path, SAVES_IMAGE)
        debris = _run(tmp_path, script, destination=destination).path
        aged = ambient.wall_seconds() - age.total_seconds()
        os.utime(debris, (aged, aged))

        result = _run(tmp_path, script, destination=destination)

        assert result.outcome is TileOutcome.COMPLETE
        assert debris.exists() is (age < atomic.STALE_STAGING_AFTER)


class TestDeploymentFailures:
    def test_a_missing_binary_is_not_reported_as_a_fetch_failure(self, tmp_path):
        # No source is at fault, so recording a failed fetch against the URL
        # would blame a museum for a deployment problem.
        with pytest.raises(DezoomifyUnavailable, match="not on PATH"):
            _run(tmp_path, Path(tmp_path / "does-not-exist"))
