"""The clock, the random source and the disk's free space have one owner, and the suite answers from it without the machine.

`arrt/clock.py` is where production reads the moment, draws an identity and asks how
much disk is free, so the suite replaces one place (`conftest.py` installs
`fakes.pinned_sources` for every test) and a test's result depends on what it does, not on when it ran. Three things
are held here, because each can break without a test noticing:

- a service built with no clock or id source stamps by whatever the owner answers,
  so replacing the owner reaches every default;
- the answers the suite installs are repeatable, never repeat within a test, and
  keep ordered what was written one after the other;
- production code asks the owner. A module that reads the machine directly goes
  round it, and a test that reaches that module can no longer be reused.
"""

import ast
import asyncio
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import uvicorn.server
from ambient_langgraph import langgraphs_ambient_reads
from fakes import PINNED_AT, counted_ids, pinned_sources
from langchain_core.messages import HumanMessage
from langgraph._internal._constants import CONFIG_KEY_TIMED_ATTEMPT_OBSERVER
from langgraph.checkpoint.base import id as checkpoint_id
from langgraph.graph import START, StateGraph, message
from langgraph.pregel import _checkpoint, _retry
from langgraph.runtime import Runtime
from mcp.server import streamable_http_manager
from serving import servers_ambient_reads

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
        free_bytes=lambda path: len(path.parts),
    )
    previous = ambient.install(sources)
    try:
        answers = (ambient.now(), ambient.wall_seconds(), ambient.new_id(), ambient.new_token(), ambient.new_secret())
        shuffled = ["a", "b", "c"]
        ambient.shuffler("any seed")(shuffled)
        free = ambient.free_bytes(Path("a", "b", "c"))
    finally:
        ambient.install(previous)

    assert answers == (PINNED_AT, 12.5, "an-id", "a-token", "a-secret")
    assert shuffled == ["c", "b", "a"]
    assert free == 3, "the path asked about reaches the installed answer"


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

    inside, outside = [within.new_id() for _ in range(20)], [beyond.new_id() for _ in range(20)]

    assert not set(inside) & set(outside)
    # Nor the first eight characters, which code names a record by: a selection's name carries
    # them and theme names are unique, so equal heads across the two owners would collide.
    assert not {name[:8] for name in inside} & {name[:8] for name in outside}


def test_a_served_application_reads_the_wall_clock_and_names_its_mcp_sessions_through_the_owner():
    """uvicorn's loop and the MCP session manager read the machine themselves; the harness answers both from the owner."""
    with servers_ambient_reads():
        assert uvicorn.server.time.time() == ambient.wall_seconds()
        assert uvicorn.server.time.monotonic is time.monotonic
        # The first identity this test draws from the owner, which a fresh test starts counting at.
        assert streamable_http_manager.uuid4().hex == pinned_sources().new_id().replace("-", "")

    assert uvicorn.server.time is time


def test_langgraph_stamps_and_names_what_it_makes_through_the_owner():
    """The suite's harness answers langgraph's own reads (`ambient_langgraph.py`), so a test that runs Ask's agent has the same
    stamps and ids on every run. Asked through langgraph's own functions, whose modules hold the names the harness replaces."""
    stamped = [_checkpoint.empty_checkpoint()["ts"], _checkpoint.create_checkpoint(_checkpoint.empty_checkpoint(), None, 1)["ts"]]
    messages = message.add_messages([], [HumanMessage("a"), HumanMessage("b")])

    assert all(datetime.fromisoformat(moment).date() == PINNED_AT.date() for moment in stamped), stamped
    # langchain names a message as it is made, and langgraph one that reaches it with no name.
    named = message.add_messages([], [HumanMessage("c", id=None)])
    owners = pinned_sources()
    assert [m.id for m in [*messages, *named]] == [f"lc_{owners.new_id()}" for _ in range(2)] + [owners.new_id()]
    assert _retry.time.monotonic is time.monotonic, "how long a test waits is the machine's"


async def _a_turn_of_a_graph() -> dict[str, Any]:
    """What a langgraph run says of itself: when it first tried its node, and when each timed attempt began and ended."""
    told: dict[str, Any] = {"attempts": []}

    async def node(state: dict[str, Any], runtime: Runtime[None]) -> dict[str, Any]:
        told["first_attempt"] = runtime.execution_info.node_first_attempt_time
        return {}

    graph = StateGraph(dict)
    graph.add_node("node", node, timeout=60)
    graph.add_edge(START, "node")
    compiled = graph.compile()
    config = {"configurable": {CONFIG_KEY_TIMED_ATTEMPT_OBSERVER: told["attempts"].append}}
    await compiled.ainvoke({}, config)
    return told


def test_langgraphs_runs_are_timed_by_the_owner_not_the_machine():
    """Asked of a run rather than of the names the harness replaces, so a release that moves the read elsewhere fails here."""
    told = asyncio.run(_a_turn_of_a_graph())

    assert told["first_attempt"] == ambient.wall_seconds() == PINNED_AT.timestamp()
    stamps = [a.context.started_at for a in told["attempts"]] + [a.finished_at for a in told["attempts"] if a.finished_at]
    assert len(stamps) >= 2
    assert {moment.date() for moment in stamps} == {PINNED_AT.date()}


def test_langgraphs_ids_start_over_in_every_test_and_never_repeat_within_one():
    with langgraphs_ambient_reads():
        first = [str(checkpoint_id.uuid6(clock_seq=-2)) for _ in range(5)]
    with langgraphs_ambient_reads():
        again = [str(checkpoint_id.uuid6(clock_seq=-2)) for _ in range(5)]

    assert first == again
    assert first == sorted(set(first)), "two ids of one test tie or run backwards, which loses the order checkpoints were made in"


#: Every name the harness replaces, and what it was when this file was collected, before any test's harness was on.
_LANGGRAPHS_NAMES: list[tuple[Any, str]] = [
    (checkpoint_id, "time"),
    (checkpoint_id, "random"),
    (checkpoint_id, "_last_v6_timestamp"),
    (_checkpoint, "datetime"),
    (_retry, "time"),
    (_retry, "datetime"),
    (message, "uuid"),
]
_AS_COLLECTED = [getattr(module, name) for module, name in _LANGGRAPHS_NAMES]


def test_the_harness_puts_langgraphs_reads_back_when_the_test_ends(monkeypatch):
    for (module, name), machine in zip(_LANGGRAPHS_NAMES, _AS_COLLECTED, strict=True):
        monkeypatch.setattr(module, name, machine)

    with langgraphs_ambient_reads():
        checkpoint_id.uuid6()
        replaced = [getattr(module, name) for module, name in _LANGGRAPHS_NAMES]

    assert all(now is not machine for now, machine in zip(replaced, _AS_COLLECTED, strict=True))
    left = [getattr(module, name) for module, name in _LANGGRAPHS_NAMES]
    assert all(now is machine for now, machine in zip(left, _AS_COLLECTED, strict=True)), left


def test_the_suites_secrets_are_as_long_as_a_real_one_and_never_repeat():
    sources = pinned_sources()
    secrets = [sources.new_secret() for _ in range(20)]

    assert len(set(secrets)) == 20
    assert {len(secret) for secret in secrets} == {43}


def test_the_suites_wall_clock_holds_still_at_the_pinned_moment():
    """A file's age is measured against it, so a file the test just wrote is never older than it."""
    sources = pinned_sources()

    assert sources.wall_seconds() == sources.wall_seconds() == PINNED_AT.timestamp()


#: What a module reads the machine with, as a dotted name: the clock, the random source, the
#: identity draws and the file system's free space. A name counts **called or not**:
#: `clock=time.time` as a default reads the machine on every call just as `time.time()` does.
#: Interval clocks (`time.monotonic`, `time.perf_counter`) are not on it, since nothing is
#: stamped with them.
_MACHINE_READS = frozenset(
    {
        "datetime.now", "datetime.utcnow", "datetime.today", "date.today",
        "time.time", "time.time_ns",
        "uuid.uuid1", "uuid.uuid4", "uuid1", "uuid4",
        "os.urandom", "urandom",
        "random.random", "random.choice", "random.choices", "random.shuffle", "random.sample", "random.randint",
        "random.randrange", "random.uniform", "random.getrandbits", "random.seed", "random.Random",
        "shutil.disk_usage", "disk_usage", "os.statvfs", "statvfs",
    }
)  # fmt: skip

#: Whole modules whose every use is a draw from the machine's entropy.
_ENTROPY_MODULES = frozenset({"secrets"})

#: What `from <module> import <name>` brings in that reads the machine when it is called.
_IMPORTED_READS = {
    "time": {"time", "time_ns"},
    "uuid": {"uuid1", "uuid4"},
    "os": {"urandom", "statvfs"},
    "shutil": {"disk_usage"},
    "random": {
        "random", "choice", "choices", "shuffle", "sample", "randint", "randrange", "uniform", "getrandbits", "seed",
        "Random",
    },
    "secrets": {"token_bytes", "token_hex", "token_urlsafe", "choice", "randbelow", "randbits"},
}  # fmt: skip


def _dotted(node: ast.expr) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join([node.id, *reversed(parts)])


def _reads_of_the_machine(source: str) -> list[int]:
    """The line of every read of the machine in `source`: a name used as a call, a default or an argument.

    Read from the syntax tree, not from lines of text, so a docstring or a comment that names
    `uuid4` is not a read and `default_factory=datetime.now` is.
    """
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            name = _dotted(node)
            if name is None:
                continue
            tail = ".".join(name.split(".")[-2:])
            if name in _MACHINE_READS or tail in _MACHINE_READS or name.split(".")[0] in _ENTROPY_MODULES:
                found.append(node.lineno)
        elif isinstance(node, ast.Name) and node.id in _MACHINE_READS:
            found.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.module in _IMPORTED_READS:
            if any(alias.name in _IMPORTED_READS[node.module] for alias in node.names):
                found.append(node.lineno)
    return sorted(set(found))


#: One case for each way of spelling a read, each of which the guard must see, and the near
#: misses it must not: what a fixed pattern of call shapes did not catch is what these are for.
_SPELLINGS = {
    "datetime.now called": "import datetime\nx = datetime.datetime.now(datetime.UTC)\n",
    "datetime.now as a default factory": "from datetime import datetime\nf = field(default_factory=datetime.now)\n",
    "datetime.utcnow": "from datetime import datetime\nx = datetime.utcnow()\n",
    "datetime.today": "from datetime import datetime\nx = datetime.today()\n",
    "date.today": "from datetime import date\nx = date.today()\n",
    "time.time called": "import time\nx = time.time()\n",
    "time.time as a default": "import time\ndef f(clock=time.time):\n    pass\n",
    "time.time_ns": "import time\nx = time.time_ns()\n",
    "from time import time": "from time import time\n",
    "uuid.uuid4 called": "import uuid\nx = uuid.uuid4()\n",
    "uuid.uuid1": "import uuid\nx = uuid.uuid1()\n",
    "from uuid import uuid4": "from uuid import uuid4\nx = uuid4\n",
    "os.urandom": "import os\nx = os.urandom(8)\n",
    "random.random": "import random\nx = random.random()\n",
    "random.choice": "import random\nx = random.choice([1])\n",
    "random.shuffle": "import random\nrandom.shuffle([])\n",
    "random.sample": "import random\nx = random.sample([1], 1)\n",
    "random.randint": "import random\nx = random.randint(1, 2)\n",
    "random.Random(seed)": "import random\nx = random.Random(1)\n",
    "from random import shuffle": "from random import shuffle\n",
    "secrets.token_urlsafe": "import secrets\nx = secrets.token_urlsafe(32)\n",
    "secrets.choice": "import secrets\nx = secrets.choice([1])\n",
    "shutil.disk_usage called": "import shutil\nx = shutil.disk_usage(path).free\n",
    "from shutil import disk_usage": "from shutil import disk_usage\n",
    "os.statvfs": "import os\nx = os.statvfs(path).f_bavail\n",
}  # fmt: skip

_NOT_READS = {
    "an interval clock": "import time\nx = time.monotonic() + time.perf_counter()\ntime.sleep(1)\n",
    "a comment naming uuid4": "# a fresh uuid4, drawn at random, as time.time() is read\nx = 1\n",
    "a docstring naming datetime.now": 'def f():\n    """Read from the machine (`datetime.now`, `uuid4`)."""\n',
    "the owner's own calls": "from arrt import clock as ambient\nx = ambient.now() + ambient.wall_seconds() + ambient.new_id()\n",
    "the owner's free space": "from arrt import clock as ambient\nx = ambient.free_bytes(path)\n",
    "a file's own size": "import os\nx = os.stat(path).st_size + shutil.copyfile(a, b)\n",
    "an annotation naming random.Random": "import random\ndef f(rng: 'random.Random'):\n    pass\n",
}  # fmt: skip


@pytest.mark.parametrize("source", list(_SPELLINGS.values()), ids=list(_SPELLINGS))
def test_the_guard_sees_each_way_of_spelling_a_read_of_the_machine(source):
    assert _reads_of_the_machine(source), f"not seen: {source!r}"


@pytest.mark.parametrize("source", list(_NOT_READS.values()), ids=list(_NOT_READS))
def test_the_guard_leaves_alone_what_does_not_read_the_machine(source):
    assert _reads_of_the_machine(source) == []


#: Source files that are allowed to read the machine, and why: the owner, and a built-in plugin
#: that may not import it. Every other module asks it. The list is what `test_production_reads...` exempts, so it holds only
#: what that test enforces.
_MAY_READ_THE_MACHINE = {
    "clock.py": "the owner itself, which is where the machine is read",
    "library/sources/nga.py": (
        "a built-in plugin, which imports nothing from arrt but the interface "
        "(`test_source_plugins.py::test_the_built_in_plugins_import_nothing_from_arrt_but_the_interface`), "
        "so it cannot take the owner; its `clock=` parameter is how a test gives it a moment"
    ),
}


def _direct_reads_in(path: Path) -> list[str]:
    return [f"{path.relative_to(SOURCE)}:{line}" for line in _reads_of_the_machine(path.read_text())]


def test_production_reads_the_moment_and_draws_identities_through_the_owner():
    """Every module under `arrt/src/arrt` but the owner: no call, default or reference reads the machine, free space included."""
    reads = [
        read
        for path in sorted(SOURCE.rglob("*.py"))
        if str(path.relative_to(SOURCE)) not in _MAY_READ_THE_MACHINE
        for read in _direct_reads_in(path)
    ]

    assert not reads, f"read the machine directly instead of `arrt.clock`: {reads}"


@pytest.mark.parametrize("name", sorted(_MAY_READ_THE_MACHINE))
def test_a_module_exempted_from_the_guard_still_reads_the_machine(name):
    """So the list shrinks as modules move: an entry whose module reads nothing is removed, and the guard is looking."""
    assert _direct_reads_in(SOURCE / name), f"{name} no longer reads the machine; remove it from _MAY_READ_THE_MACHINE"


def test_a_moment_set_after_other_replacements_keeps_them(the_sources_are, the_moment_is):
    """Each replacement builds on what answers now, so `the_moment_is` does not undo `the_sources_are`."""
    the_sources_are(new_id=lambda: "an-id-the-test-chose")
    the_moment_is(lambda: PINNED_AT + timedelta(days=3))

    assert (ambient.new_id(), ambient.now()) == ("an-id-the-test-chose", PINNED_AT + timedelta(days=3))


def test_replacements_made_in_the_other_order_hold_too(the_sources_are, the_moment_is):
    the_moment_is(lambda: PINNED_AT + timedelta(days=3))
    the_sources_are(new_id=lambda: "an-id-the-test-chose")

    assert (ambient.new_id(), ambient.now()) == ("an-id-the-test-chose", PINNED_AT + timedelta(days=3))


@pytest.mark.uncacheable("its subject is the production identity and staging-name sources, which draw from the machine's entropy")
def test_the_production_identities_are_random_uuids_and_the_staging_names_are_32_hex_digits_that_never_repeat():
    """What a deployed server mints, asked of the machine's own sources: the suite's are counted, and a test that
    reads them cannot say whether these are shaped as a record's identity and a staging file's name must be."""
    ids = [ambient.SYSTEM.new_id() for _ in range(20)]
    tokens = [ambient.SYSTEM.new_token() for _ in range(20)]

    assert {(uuid.UUID(name).version, uuid.UUID(name).variant) for name in ids} == {(4, uuid.RFC_4122)}
    assert all(re.fullmatch(r"[0-9a-f]{32}", token) for token in tokens), tokens
    assert len(set(ids)) == len(ids)
    assert len(set(tokens)) == len(tokens)
