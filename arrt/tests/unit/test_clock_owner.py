"""The clock and the random source have one owner, and the suite answers from it without the machine.

`arrt/clock.py` is where production reads the moment and draws an identity, so the
suite replaces one place (`conftest.py` installs `fakes.pinned_sources` for every
test) and a test's result depends on what it does, not on when it ran. Three things
are held here, because each can break without a test noticing:

- a service built with no clock or id source stamps by whatever the owner answers,
  so replacing the owner reaches every default;
- the answers the suite installs are repeatable, never repeat within a test, and
  keep ordered what was written one after the other;
- production code asks the owner. A module that reads the machine directly goes
  round it, and a test that reaches that module can no longer be reused.
"""

import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import uvicorn.server
from fakes import PINNED_AT, counted_ids, pinned_sources
from mcp.server import streamable_http_manager
from serving import _the_servers_ambient_reads

from arrt import clock as ambient
from arrt.library.services.catalogue import CatalogueService

SOURCE = Path(__file__).resolve().parents[2] / "src" / "arrt"


def test_a_service_built_without_a_clock_or_id_source_stamps_by_what_the_owner_answers(store, the_moment_is):
    """The defaults are bound once, and still follow an owner replaced afterwards."""
    catalogue = CatalogueService(store)
    instant = datetime(2031, 4, 5, 6, 7, 8, tzinfo=UTC)
    the_moment_is(lambda: instant)

    work = catalogue.add_artwork(title="Nighthawks")

    assert work.created_at == instant


def test_installing_returns_what_answered_before_so_it_can_be_put_back():
    first = pinned_sources()
    previous = ambient.install(first)
    try:
        assert ambient.current() is first
        assert ambient.install(previous) is first
    finally:
        ambient.install(previous)
    assert ambient.current() is previous


def test_every_read_goes_to_the_installed_sources():
    sources = ambient.Sources(
        now=lambda: PINNED_AT,
        wall_seconds=lambda: 12.5,
        new_id=lambda: "an-id",
        new_token=lambda: "a-token",
        new_secret=lambda: "a-secret",
        shuffler=lambda seed: lambda items: items.reverse(),
    )
    previous = ambient.install(sources)
    try:
        answers = (ambient.now(), ambient.wall_seconds(), ambient.new_id(), ambient.new_token(), ambient.new_secret())
        shuffled = ["a", "b", "c"]
        ambient.shuffler("any seed")(shuffled)
    finally:
        ambient.install(previous)

    assert answers == (PINNED_AT, 12.5, "an-id", "a-token", "a-secret")
    assert shuffled == ["c", "b", "a"]


def test_the_machines_sources_are_what_runs_when_nothing_is_installed():
    """Production installs nothing, so these are its answers: the system's own, not the suite's."""
    assert ambient.SYSTEM.wall_seconds.__module__ == "time"
    assert ambient.SYSTEM.now is not pinned_sources().now


def test_the_suites_moments_step_forward_so_two_writes_in_a_row_are_ordered():
    sources = pinned_sources()

    moments = [sources.now() for _ in range(3)]

    assert moments == [PINNED_AT + timedelta(microseconds=step) for step in (1, 2, 3)]


def test_two_tests_making_the_same_calls_get_the_same_values():
    """Whichever ran first, so a result cached for one is the other's."""
    first, second = pinned_sources(), pinned_sources()

    def drawn(sources: ambient.Sources) -> list[object]:
        return [sources.now(), sources.new_id(), sources.new_token(), sources.new_secret(), sources.new_id()]

    assert drawn(first) == drawn(second)


def test_the_suites_identities_are_uuids_that_never_repeat_and_never_meet_a_counted_one():
    """A migration's counted ids start at one; a row of the same table must not share one."""
    minted = [ambient.new_id() for _ in range(50)]
    sources = pinned_sources()
    drawn = [sources.new_id() for _ in range(50)]
    counted = counted_ids()
    first_counted = [counted() for _ in range(50)]

    assert len(set(drawn)) == 50
    assert {(uuid.UUID(name).version, uuid.UUID(name).variant) for name in drawn} == {
        (4, uuid.RFC_4122)
    }, "a minted identity is shaped as a random UUID, as `uuid4()` makes one"
    assert all(re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", name) for name in drawn + minted)
    assert not set(drawn) & set(first_counted)


def test_the_first_eight_characters_of_the_suites_identities_differ_as_a_real_ones_do():
    """Code names a record by the head of its id (a selection's name carries it), so ids that agreed there would collide."""
    sources = pinned_sources()

    heads = {sources.new_id()[:8] for _ in range(50)}

    assert len(heads) == 50


def test_a_fixture_wider_than_one_test_mints_identities_in_a_namespace_of_its_own():
    """Its rows and a test's rows, counted from one each, are never the same id."""
    within, beyond = pinned_sources(), pinned_sources(outside_a_test=True)

    assert not {within.new_id() for _ in range(20)} & {beyond.new_id() for _ in range(20)}


def test_a_served_application_reads_the_wall_clock_and_names_its_mcp_sessions_through_the_owner():
    """uvicorn's loop and the MCP session manager read the machine themselves; the harness answers both from the owner."""
    with _the_servers_ambient_reads():
        assert uvicorn.server.time.time() == ambient.wall_seconds()
        assert uvicorn.server.time.monotonic is time.monotonic
        # The first identity this test draws from the owner, which a fresh test starts counting at.
        assert streamable_http_manager.uuid4().hex == pinned_sources().new_id().replace("-", "")

    assert uvicorn.server.time is time


def test_the_suites_secrets_are_as_long_as_a_real_one_and_never_repeat():
    sources = pinned_sources()
    secrets = [sources.new_secret() for _ in range(20)]

    assert len(set(secrets)) == 20
    assert {len(secret) for secret in secrets} == {43}


def test_the_suites_wall_clock_holds_still_at_the_pinned_moment():
    """A file's age is measured against it, so a file the test just wrote is never older than it."""
    sources = pinned_sources()

    assert sources.wall_seconds() == sources.wall_seconds() == PINNED_AT.timestamp()


#: What reads the machine's clock or random source directly, wherever it is spelled.
_DIRECT_READ = re.compile(r"datetime\.now\(|\btime\.time\(\)|\buuid4\(|\bsecrets\.token_|os\.urandom\(|\brandom\.Random\(")

#: Source files that still read the machine themselves, and why each has not moved to the
#: owner. Each is a defect to remove, not a place the owner cannot reach: the entry goes
#: when its file takes `arrt.clock`.
_STILL_DIRECT = {
    "clock.py": "the owner itself, which is where the machine is read",
    "library/sources/loading.py": "the source roster's two clock defaults, in a file another branch is editing",
}


def _direct_reads_in(path: Path) -> list[str]:
    return [
        f"{path.relative_to(SOURCE)}:{number}"
        for number, line in enumerate(path.read_text().splitlines(), start=1)
        if _DIRECT_READ.search(line) and not line.lstrip().startswith("#")
    ]


def test_production_reads_the_moment_and_draws_identities_through_the_owner():
    reads = [
        read
        for path in sorted(SOURCE.rglob("*.py"))
        if str(path.relative_to(SOURCE)) not in _STILL_DIRECT
        for read in _direct_reads_in(path)
    ]

    assert not reads, f"read the machine directly instead of `arrt.clock`: {reads}"


@pytest.mark.parametrize("name", sorted(_STILL_DIRECT))
def test_a_file_listed_as_still_direct_still_reads_the_machine(name):
    """So the list shrinks as files move: an entry whose file no longer reads directly is removed."""
    assert (SOURCE / name).is_file()
    assert name == "clock.py" or _direct_reads_in(
        SOURCE / name
    ), f"{name} no longer reads the machine; remove it from _STILL_DIRECT"
