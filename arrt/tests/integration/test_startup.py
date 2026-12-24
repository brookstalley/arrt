"""What the process does before it starts answering.

`reconcile()` has its own tests, but a repair the entry point never calls is the
same defect as no repair — and it looks identical from the repair's unit tests.
That gap is not hypothetical: a normaliser has been fully
tested and entirely unwired, and only removing the call and re-running the suite
showed it. So the call is asserted here, through `main()` itself.
"""

import importlib.metadata
import re
import sqlite3
from dataclasses import replace
from decimal import Decimal

import pytest
from fakes import FakeRegistry

import arrt.__main__ as entry_point
from arrt.art_root import MARKER_NAME, ArtRootError
from arrt.config import (
    _SECRET_FIELDS,
    DEFAULT_ACQUISITION_USER_AGENT,
    DEFAULT_BACKUP_INTERVAL_SECONDS,
    DEFAULT_BACKUP_KEEP,
    DEFAULT_DISCOVERY_MAX_OUTPUT_TOKENS,
    DEFAULT_DISCOVERY_MODEL,
    DEFAULT_DISCOVERY_SEARCH_RESULTS,
    DEFAULT_INPUT_COST_USD_PER_MTOK,
    DEFAULT_MAX_IMAGE_BYTES,
    DEFAULT_MIN_FREE_BYTES,
    DEFAULT_OFFERED_WORKS_PER_RUN,
    DEFAULT_OUTPUT_COST_USD_PER_MTOK,
    DEFAULT_PHASE1_INPUT_TOKENS,
    DEFAULT_PHASE1_OUTPUT_TOKENS,
    DEFAULT_PHASE1_SEARCH_ALLOWANCE,
    DEFAULT_PHASE2_SEARCHES_PER_WORK,
    DEFAULT_PREVIEW_MAX_BYTES,
    DEFAULT_QUALITY_MINIMUM_PX,
    DEFAULT_ROTATION_INTERVAL_SECONDS,
    DEFAULT_ROTATION_SHUFFLE,
    DEFAULT_SEARCH_COST_USD,
    DEFAULT_TILE_BINARY,
    DEFAULT_TILE_MAX_PIXELS,
    DEFAULT_TILE_TIMEOUT_SECONDS,
    ConfigError,
    HeresaySettings,
    Settings,
)
from arrt.library.dimensions import Units
from arrt.library.discovery.phase_one import OpenRouterEngine
from arrt.library.facade import LibraryFacade
from arrt.library.heresay.sender import Sender
from arrt.library.registry import RegistrySimilar
from arrt.library.services.artists import RegistryState
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.discovery import DiscoveryService
from arrt.persistence.file import open_catalogue_file
from arrt.persistence.migrations import DEFAULT_WALL_NAME
from arrt.persistence.sqlite import SqliteCatalogue
from arrt.persistence.sqlite_discovery import SqliteDiscovery
from arrt.programming.display import DisplayService, DisplaySettings

#: A key shaped like the real thing, so a naive redaction that only hides values
#: it recognises as secret-looking cannot pass by accident.
SECRET = "sk-or-v1-0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


def _defaults(art_root, **overrides) -> Settings:
    """The shipped defaults over a scratch tree, with anything a test cares about
    overridden by name.

    Constructed rather than resolved: `from_env` loads a real `.env`, found from
    the config module's own directory upward, so a test that went through it
    would run against the developer's own machine — and would then pass or fail
    depending on whether *they* happen to hold a key. The 2026-08-05 precedence
    fix does not close that: a key nobody exported is exactly the case the file
    still fills.
    """
    return replace(
        Settings(
            art_root=art_root,
            catalogue_path=art_root / "catalogue.sqlite",
            host="127.0.0.1",
            port=0,
            wall_name=DEFAULT_WALL_NAME,
            acquisition_user_agent=DEFAULT_ACQUISITION_USER_AGENT,
            tile_binary=DEFAULT_TILE_BINARY,
            tile_max_pixels=DEFAULT_TILE_MAX_PIXELS,
            tile_timeout_seconds=DEFAULT_TILE_TIMEOUT_SECONDS,
            max_image_bytes=DEFAULT_MAX_IMAGE_BYTES,
            min_free_bytes=DEFAULT_MIN_FREE_BYTES,
            preview_max_bytes=DEFAULT_PREVIEW_MAX_BYTES,
            rotation_interval_seconds=DEFAULT_ROTATION_INTERVAL_SECONDS,
            rotation_shuffle=DEFAULT_ROTATION_SHUFFLE,
            environment_settings={},
            backup_dir=None,
            backup_interval_seconds=DEFAULT_BACKUP_INTERVAL_SECONDS,
            backup_keep=DEFAULT_BACKUP_KEEP,
            quality_minimum_px=DEFAULT_QUALITY_MINIMUM_PX,
            phase1_search_allowance=DEFAULT_PHASE1_SEARCH_ALLOWANCE,
            phase2_searches_per_work=DEFAULT_PHASE2_SEARCHES_PER_WORK,
            offered_works_per_run=DEFAULT_OFFERED_WORKS_PER_RUN,
            search_cost_usd=Decimal(DEFAULT_SEARCH_COST_USD),
            input_cost_usd_per_mtok=Decimal(DEFAULT_INPUT_COST_USD_PER_MTOK),
            output_cost_usd_per_mtok=Decimal(DEFAULT_OUTPUT_COST_USD_PER_MTOK),
            phase1_input_tokens=DEFAULT_PHASE1_INPUT_TOKENS,
            phase1_output_tokens=DEFAULT_PHASE1_OUTPUT_TOKENS,
            discovery_model=DEFAULT_DISCOVERY_MODEL,
            discovery_max_output_tokens=DEFAULT_DISCOVERY_MAX_OUTPUT_TOKENS,
            discovery_search_results=DEFAULT_DISCOVERY_SEARCH_RESULTS,
        ),
        **overrides,
    )


def _stub_settings(monkeypatch, art_root, **overrides) -> None:
    """Make `from_env` yield those defaults, so `main()` runs against them.

    The art root is marked, which is what an operator's one-time
    `python -m arrt --init` does. Without it startup now refuses — a
    directory that is neither marked nor holding a catalogue is a mistyped
    `ART_ROOT`, and the server will not turn one into a second empty collection.
    Every test below is about what startup *logs* and *wires*, so each one wants
    a root that already exists rather than the refusal, which
    `tests/unit/test_art_root.py` covers on its own terms.
    """
    art_root.mkdir(parents=True, exist_ok=True)
    (art_root / MARKER_NAME).write_text("marked for the tests", encoding="utf-8")
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls: _defaults(art_root, **overrides)))


def test_the_plane_moves_the_catalogue_onto_walls_before_it_serves(tmp_path, monkeypatch):
    """A surface must not answer from a catalogue still in a shape the code left behind.

    The order matters as much as the step: a migration that ran after
    `uvicorn.run` would run at shutdown, which is to say never — and every
    request in between would be asking a store for tables the file does not have.

    This test asserted the *repair* — the promote-the-oldest pass — until
    2026-08-12. That repair is gone, and what took its place at the same point in
    the sequence is the move onto walls, so the ordering claim is re-pointed
    rather than dropped.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    path = art_root / "catalogue.sqlite"

    # The file every existing deployment has: a boolean on the theme, and one
    # directive row for the whole installation. Written with raw SQL because the
    # store no longer knows how to make one.
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            "CREATE TABLE themes (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT,"
            " is_active INTEGER NOT NULL, created_at TEXT NOT NULL);"
            "CREATE UNIQUE INDEX themes_one_active ON themes(is_active) WHERE is_active = 1;"
            "CREATE TABLE directive (id INTEGER PRIMARY KEY CHECK (id = 1), sequence INTEGER NOT NULL,"
            " pinned_work_id TEXT);"
            "INSERT INTO directive (id, sequence, pinned_work_id) VALUES (1, 4, NULL);"
        )
        moment = _a_moment().isoformat()
        connection.execute("INSERT INTO themes VALUES ('t1', 'Late night', NULL, 1, ?)", (moment,))
        connection.execute("INSERT INTO themes VALUES ('t2', 'Daylight', NULL, 0, ?)", (moment,))
        connection.commit()
    finally:
        connection.close()

    _stub_settings(monkeypatch, art_root)

    served: list[str] = []

    def capture(app, **kwargs) -> None:
        # Read through a second connection to the same file, so this observes what
        # a request arriving at this moment would observe.
        opened = open_catalogue_file(path)
        observer = SqliteCatalogue(opened)
        try:
            catalogue = CatalogueService(observer)
            display = DisplayService(
                observer,
                LibraryFacade(
                    catalogue, DiscoveryService(SqliteDiscovery(opened), catalogue), label_units=lambda: Units.IMPERIAL
                ),
                DisplaySettings(art_root=art_root, rotation_interval_seconds=180, shuffle=True),
            )
            wall = observer.list_walls()[0]
            hanging = display.hanging_on(wall.id)
            served.append("nothing" if hanging is None else hanging.name)
        finally:
            observer.close()

    monkeypatch.setattr(entry_point.uvicorn, "run", capture)

    entry_point.main()

    assert served == ["Late night"], "the catalogue had not been moved onto walls when the server started"


def _a_moment():
    from datetime import UTC, datetime

    return datetime(2026, 7, 20, 9, 30, tzinfo=UTC)


def test_startup_logs_the_resolved_root_and_no_screens_geometry(tmp_path, monkeypatch, caplog):
    """A misconfiguration should be one journal line away rather than a mystery.

    The operational spec requires the server to log its resolved `ART_ROOT` at
    startup. Asserted through `main()` because a log line nothing emits reads
    exactly like one nobody looked for. No screen's geometry is logged: each
    Player knows its own and draws its own mat.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(
        monkeypatch,
        art_root,
        rotation_interval_seconds=931,
        rotation_shuffle=False,
        # A quality minimum no default could produce, so a line built from the
        # constants rather than the resolved settings would show.
        quality_minimum_px=1234,
        # And likewise every discovery value: the estimate below is arithmetic
        # over all of them, so a line built from the constants rather than the
        # resolved settings cannot reproduce it.
        phase1_search_allowance=3,
        phase2_searches_per_work=4,
        offered_works_per_run=9,
        search_cost_usd=Decimal("0.002"),
        input_cost_usd_per_mtok=Decimal("3.00"),
        output_cost_usd_per_mtok=Decimal("5.00"),
        phase1_input_tokens=200_000,
        phase1_output_tokens=20_000,
        discovery_model="probe/model-under-test",
        discovery_max_output_tokens=1234,
        discovery_search_results=6,
        # A key shaped like a real one. The server is about to log its
        # configuration, and this is the value that must not appear.
        openrouter_api_key=SECRET,
    )
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("INFO"):
        entry_point.main()

    logged = caplog.text
    assert str(art_root) in logged
    assert f"feeds={art_root}/theme-manifest-{{wall_id}}.v2.json" in logged
    assert "rotation=931s" in logged
    assert "shuffle=False" in logged
    # A wrong minimum is otherwise visible only as scans labelled oddly in the
    # grid, which reads as a catalogue problem rather than a configuration one.
    assert "quality_minimum=1234px" in logged
    # No screen's geometry: the television's and the mat's are the Player's now.
    for gone in ("tv_panel=", "artwork_box=", "px per inch", "ready="):
        assert gone not in logged, gone
    # The e-paper panel belongs to a Player too, and the server must hold
    # no fact about it.
    #
    # **Matched on digit boundaries, because a bare substring search matches the
    # test's own scratch directory.** `caplog.text` carries `art_root=<tmp_path>`,
    # and pytest names that directory after its own PID — so `pytest-10729`
    # contains "1072" and this assertion failed for a reason that had nothing to
    # do with the panel, on whichever runs the PID happened to spell one of
    # these numbers. Intermittent, and it reads exactly like the leak it is
    # written to catch. `\b` also makes the claim the sharper one: the panel's
    # dimension as a number, rather than its digits inside a longer one.
    for leaked in (1448, 1072):
        assert not re.search(rf"\b{leaked}\b", logged), f"a display-plane panel dimension reached this plane's log: {leaked}"
    # What discovery may spend, and the estimate derived from it. A curator is
    # asked to authorise against that figure, so the numbers behind it are worth
    # a journal line — they are also the ones most likely to go stale, because
    # provider prices move underneath a deployment that never changes.
    assert "gate=" not in logged, "no run stops for approval, so there is no gate to log"
    assert "phase1_searches=3" in logged
    assert "phase2_searches_per_work=4" in logged
    # The supplement's bound, and the one field here whose "off" is otherwise
    # invisible: a run offering nothing because this is zero looks exactly like one
    # whose collection held nothing. The zero case renders as a word instead, and is
    # asserted by `test_a_supplement_switched_off_says_disabled_rather_than_zero`.
    assert "offered_works_per_run=9" in logged
    # 200,000 input at $3/M is $0.60 and 20,000 output at $5/M is $0.10; three
    # searches at $0.002 add $0.006. Computed here rather than copied, so the
    # assertion fails if the composition changes rather than tracking it.
    assert "phase1_estimate=$0.706" in logged
    # Which model spends the money, and how much output it reserves. The
    # reservation is a correctness value — the provider prices it before
    # accepting a call — so a deployment running an unintended one should be a
    # journal read rather than an unexplained refusal at full credit.
    assert "model=probe/model-under-test" in logged
    assert "max_output_tokens=1234" in logged
    assert "search_results=6" in logged


def test_a_supplement_switched_off_says_disabled_rather_than_zero(tmp_path, monkeypatch, caplog):
    """The other arm of the field above, which is the whole reason it is a word.

    `offered_works_per_run=0` is a number an operator reads past. The setting's
    entire problem is that switching it off is invisible downstream — a run offers
    nothing and the journal cannot distinguish that from an empty collection or
    from every candidate being declined — so the startup line is the one place the
    deployment states it, and it has to state it in a form that stops the eye.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root, offered_works_per_run=0)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("INFO"):
        entry_point.main()

    assert "offered_works_per_run=disabled" in caplog.text
    assert "offered_works_per_run=0" not in caplog.text, "the number is what nobody reads"


def test_the_secret_list_is_not_empty():
    """The parametrisation below draws from `_SECRET_FIELDS`; an empty set would run no case at all."""
    assert _SECRET_FIELDS


@pytest.mark.parametrize("field", sorted(_SECRET_FIELDS))
def test_startup_never_writes_the_api_key_to_the_journal(field, tmp_path, monkeypatch, caplog):
    """The server holds secrets, and the journal is where secrets leak.

    One case per name in `_SECRET_FIELDS`, the set the redaction itself reads, so
    a secret added to the settings is checked the day it is declared rather than
    when someone remembers this test.

    The repository is public and logging is turned *up* during a failure, which
    is exactly when someone is reading over a shoulder. Presence is still
    reported — "is the key even set" is the first question a discovery
    misconfiguration raises — but the value never is.

    This asserts the whole startup path rather than the redaction helper alone,
    because a helper that redacts correctly protects nothing if a line
    somewhere else logs the settings object whole.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root, **{field: SECRET})
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("INFO"):
        entry_point.main()

    assert caplog.text.strip(), "a vacuous pass: nothing was logged at all"
    assert SECRET not in caplog.text
    assert "0123456789abcdef" not in caplog.text, "nor any fragment of it"
    assert "openrouter_key=<set>" in caplog.text, "presence is reported, which is the useful half"


def test_a_deployment_with_no_key_says_so_rather_than_looking_configured(tmp_path, monkeypatch, caplog):
    """`<unset>` and `<set>` must be distinguishable, or the line answers nothing."""
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root, openrouter_api_key=None)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("INFO"):
        entry_point.main()

    assert "openrouter_key=<unset>" in caplog.text


# -- which engine a deployment gets ---------------------------------------------


def test_a_key_buys_a_real_engine(tmp_path):
    """The one wiring that turns discovery on. Asserted through the entry point's
    own resolver rather than by reading configuration, because an engine built
    correctly somewhere nothing calls is the defect this file exists for."""
    art_root = tmp_path / "art"
    settings = replace(_defaults(art_root), openrouter_api_key=SECRET)

    engine = entry_point._engine(settings)

    assert isinstance(engine, OpenRouterEngine)
    assert engine.unavailable_reason is None, "a deployment holding a key can start a run"


def test_no_key_refuses_to_discover_rather_than_faking_it(tmp_path):
    """Deliberately not a stand-in. A convincing double reachable from a real
    deployment writes invented works into a real catalogue, and the curator's
    evidence that discovery worked becomes the product fabricating it."""
    settings = replace(_defaults(tmp_path / "art"), openrouter_api_key=None)

    engine = entry_point._engine(settings)

    assert not isinstance(engine, OpenRouterEngine)
    reason = engine.unavailable_reason
    assert reason is not None
    assert "OPENROUTER_API_KEY" in reason, "the refusal names the one thing that fixes it"
    assert "art_discovery" in reason, "and what still works meanwhile"


def test_the_configured_model_reaches_the_engine(tmp_path):
    """A value read from configuration and then not passed on is the wiring bug
    this file exists to catch — the deployment's model must be the one that runs."""
    settings = replace(_defaults(tmp_path / "art"), openrouter_api_key=SECRET, discovery_model="probe/model-under-test")

    assert entry_point._engine(settings).model == "probe/model-under-test"


# -- one JSON object per line, including uvicorn's own -------------------------


def test_uvicorn_is_given_no_logging_config_of_its_own(tmp_path, monkeypatch):
    """Otherwise the journal carries plain text beside the server's JSON.

    uvicorn's default config attaches text handlers to `uvicorn` and
    `uvicorn.access` with `propagate: False`, so the startup banner, every access
    line and every unhandled ASGI traceback would leave the process unparseable
    — and `journalctl | jq 'select(.run_id == …)'`, the documented way to
    reconstruct a run, aborts on the first non-JSON line. On a product whose
    defining failure mode is silence, that is the diagnostic path failing quietly.

    Asserted at the call rather than by scraping output because the damage is
    done by uvicorn's config install, which happens inside `run` — there is no
    later moment at which a test could observe the handlers this prevents.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root)
    passed: dict = {}

    def capture(app, **kwargs) -> None:
        passed.update(kwargs)

    monkeypatch.setattr(entry_point.uvicorn, "run", capture)

    entry_point.main()

    assert "log_config" in passed, "uvicorn was left to install its own text handlers"
    assert passed["log_config"] is None


def test_the_entry_point_asks_for_the_topic_sweep(tmp_path, monkeypatch):
    """`create_app` sweeps topics only when asked, and this entry point is the one that asks.

    Without that one argument a deployment never gives its works topics, and
    every test of the sweep still passes.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root)
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert built["sweep_topics"] is True


def test_the_entry_point_asks_for_labels_to_be_filled_in_and_gives_the_job_an_encyclopedia(tmp_path, monkeypatch):
    """Off unless asked for, as every job is; and without a Wikipedia client it would fill in no description."""
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root, wikidata_user_agent="arrt tests (+https://example.org)")
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs, services=services)
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert built["fill_facts"] is True
    encyclopedia = built["services"].fact_sweep._encyclopedia
    assert encyclopedia._http.headers["User-Agent"] == "arrt tests (+https://example.org)"


def test_the_entry_point_asks_for_the_scans_already_kept_to_be_looked_over(tmp_path, monkeypatch):
    """Without that one argument nothing kept before scans were compared is ever asked about, and every other test passes."""
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root)
    built: dict = {}
    monkeypatch.setattr(entry_point, "create_app", lambda _services, **kwargs: built.update(kwargs))
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert built["look_over_scans"] is True


def test_the_entry_point_asks_for_todays_finds(tmp_path, monkeypatch):
    """`create_app` gathers finds only when asked, and this entry point is the one that asks.

    Without that one argument a deployment says it is gathering for ever, and
    every test of the finds still passes.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root)
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert built["gather_finds"] is True


def test_the_entry_point_asks_for_the_acquisition_queue(tmp_path, monkeypatch):
    """`create_app` starts the acquisition queue only when asked, and this entry point is the one that asks.

    Without that one argument an accepted work is never fetched or prepared on
    a deployment, and every test of the queue still passes.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root)
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert built["acquire_queue"] is True


def test_uvicorns_own_default_is_what_makes_that_argument_necessary():
    """Read from uvicorn itself, so the reason cannot outlive the behaviour.

    The argument above is only worth passing while uvicorn's default actually
    installs text handlers that do **not** propagate — non-propagating is the
    load-bearing half, because a propagating logger would reach the server's JSON
    handler and no argument would be needed. If upstream ever changes this, the
    justification evaporates and this fails, which is the point: a workaround
    whose cause has gone is a line nobody can later explain.

    Deliberately not asserted by applying the config: `dictConfig` mutates
    process-wide logging state, and a test that installed uvicorn's handlers
    would leave every later test in this session logging through them.
    """
    from uvicorn.config import LOGGING_CONFIG

    loggers = LOGGING_CONFIG["loggers"]

    assert loggers["uvicorn"]["handlers"], "uvicorn no longer installs handlers of its own"
    assert loggers["uvicorn"]["propagate"] is False, "uvicorn's loggers now propagate; log_config=None is moot"
    assert loggers["uvicorn.access"]["propagate"] is False
    formatters = LOGGING_CONFIG["formatters"]
    assert all(
        "json" not in str(spec).lower() for spec in formatters.values()
    ), "uvicorn's default formatters are now JSON, which would make this plane's override unnecessary"


# -- the art-root guard, as the process actually reaches it ----------------------


def _unmarked_settings(monkeypatch, art_root) -> None:
    """`from_env` yielding an art root that is NOT marked, unlike `_stub_settings`.

    The distinction is the whole point of the two tests below. `_stub_settings`
    marks the root, because every test using it is about what startup logs and
    wires and each one wants the server to get past the guard. That made the guard
    a no-op wherever it was exercised: `prepare` returned at its first branch in
    all seven, so deleting the call from `main` broke nothing any suite could see.
    """
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls: _defaults(art_root)))
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)


def test_startup_refuses_an_art_root_that_is_neither_marked_nor_holds_a_catalogue(tmp_path, monkeypatch):
    """The guard, driven through the process rather than through its own function.

    `test_art_root.py` is thorough about `prepare` and imports it directly, so it
    says nothing about whether the product calls it — which is the half that
    actually stops a mistyped `ART_ROOT` becoming a second empty collection.
    Deleting the call from `main` restores the defect exactly, and until this test
    nothing turned red.
    """
    art_root = tmp_path / "mistyped"
    _unmarked_settings(monkeypatch, art_root)

    with pytest.raises(ArtRootError):
        entry_point.main()


def test_startup_creates_nothing_when_it_refuses(tmp_path, monkeypatch):
    """A refusal that still made the directory would leave a decoy at the typo'd path."""
    art_root = tmp_path / "mistyped"
    _unmarked_settings(monkeypatch, art_root)

    with pytest.raises(ArtRootError):
        entry_point.main()

    assert not art_root.exists()


def test_startup_with_init_creates_the_root_and_serves(tmp_path, monkeypatch):
    """The other half of the wiring: the flag has to reach `prepare` as well.

    Hardcoding `initialise=True` at the call site is the second mutation that
    survived both suites — the refusal would never fire for anyone, and every
    test above would still pass because none of them takes that path.
    """
    art_root = tmp_path / "fresh"
    _unmarked_settings(monkeypatch, art_root)

    entry_point.main(["--init"])

    assert (art_root / MARKER_NAME).is_file()


def test_startup_names_every_image_source_it_wires_in_order(tmp_path, monkeypatch, caplog):
    """Commons first, then the Art Institute, then the rest by name: the order breaks ties, so it is worth reading.

    The Wikidata plugin loads too, with the same user agent, and is not named:
    it finds pages, not images, and the line says which sources can supply one.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root, wikidata_user_agent="arrt-tests/0")
    # Each plugin reads its own setting from the environment, as a plugin from
    # outside this repository has to: `Settings` cannot carry a field for it.
    monkeypatch.setenv("ARTIC_USER_AGENT", "arrt-tests/0")
    monkeypatch.setenv("WIKIDATA_USER_AGENT", "arrt-tests/0")
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)
    data_roots = []
    real_load = entry_point.load_sources

    def load_sources(context, **kwargs):
        data_roots.append(kwargs.get("data_root"))
        return real_load(context, **kwargs)

    monkeypatch.setattr(entry_point, "load_sources", load_sources)

    with caplog.at_level("INFO"):
        entry_point.main()

    sources = "commons,artic,cleveland,getty,met,navigart,nga,rijksmuseum,smk,vam,yale"
    assert f"phase2 image_sources={sources} pictures={art_root / 'pictures'} fetching=on" in caplog.text
    assert data_roots == [art_root / "sources"], "each plugin's directory is under ART_ROOT/sources, never the art root"
    assert "source plugin wikidata loaded" in caplog.text


def test_startup_with_no_image_source_says_which_settings_would_add_one(tmp_path, monkeypatch, caplog):
    """A deployment where every installed plugin declined.

    The built-ins `met`, `smk`, `getty`, `rijksmuseum`, `cleveland` and `vam` need no setting and search without a
    registry, so they never decline; this is a deployment without them, as one
    that uninstalled them is. Every other
    built-in is installed and left unconfigured. `navigart`, `nga` and `yale`
    need no setting either, and find a work only through Wikidata, so with no
    registry each loads as a reader alone and is named as one that finds no image.
    """
    art_root = tmp_path / "art"
    art_root.mkdir()
    _stub_settings(monkeypatch, art_root)
    installed = importlib.metadata.entry_points
    searchers = {"met", "smk", "getty", "rijksmuseum", "cleveland", "vam"}
    monkeypatch.setattr(
        importlib.metadata, "entry_points", lambda **kwargs: [p for p in installed(**kwargs) if p.name not in searchers]
    )
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("INFO"):
        entry_point.main()

    # Each plugin's own reason, in preference order, rather than a sentence that
    # knows which plugins exist: a third plugin's reason would be missing from that.
    assert (
        "phase2 image_sources=none (commons: WIKIDATA_USER_AGENT is unset, and Commons is reached only through a "
        "work's Wikidata item; artic: ARTIC_USER_AGENT is unset, and the Art Institute is never asked anonymously; "
        "navigart: loaded, and finds no image; "
        "nga: loaded, and finds no image; "
        "smithsonian: SMITHSONIAN_API_KEY is unset, and the Smithsonian's Open Access API answers nothing without a key; "
        "wikidata: no registry is configured (WIKIDATA_USER_AGENT is unset), and pages are read from a work's item; "
        "yale: loaded, and finds no image) "
        f"pictures={art_root / 'pictures'} fetching=off"
    ) in caplog.text


def test_the_registry_pages_answer_from_what_the_last_process_kept(tmp_path, monkeypatch):
    """The kept answers file is opened by `main` and reaches the registry pages.

    Two processes over one art root: the first is asked about an artist's
    similar artists with the registry up, the second with it down. Every
    service test passes a file of its own, so without this a `main` that
    wired none would leave every page keeping answers for the process alone.
    """
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    rembrandt = RegistrySimilar(qid="Q5598", name="Rembrandt", sitelinks=200, images=900)
    answered: list = []

    def run(registry) -> None:
        def capture(services, **kwargs):
            answered.append(services.artists.similar("Q43270"))
            return object()

        monkeypatch.setattr(entry_point, "_registry", lambda settings, outbox: registry)
        monkeypatch.setattr(entry_point, "create_app", capture)
        monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)
        entry_point.main()

    run(FakeRegistry(similar={"Q43270": [rembrandt]}))
    run(FakeRegistry(failing=True))

    assert [(view.state, view.people) for view in answered] == [(RegistryState.KNOWN, (rembrandt,))] * 2
    assert (art_root / "kept-answers.sqlite").is_file()


def test_the_entry_point_backs_up_the_catalogue_when_a_backup_directory_is_set(tmp_path, monkeypatch):
    """`BACKUP_DIR` set → a backup job reaches the application, writing to it, the receipt beside the catalogue."""
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root, backup_dir=tmp_path / "backups", backup_interval_seconds=3600, backup_keep=7)
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    job = built["backup"]
    assert job is not None
    assert built["backup_interval_seconds"] == 3600
    result = job.run()
    assert result.path.parent == tmp_path / "backups"
    assert (art_root / "backup-status.json").is_file()


def test_the_health_panel_reads_the_receipt_the_entry_point_s_backup_writes(tmp_path, monkeypatch):
    """The writer is built here and the panel's reader in the container, each naming the receipt's path itself.

    A pass that wrote its receipt where the panel does not look would leave the
    panel saying no backup was ever recorded while every pass succeeded, so the
    pass is run and the panel read through the services this start built.
    """
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root, backup_dir=tmp_path / "backups")
    built: dict = {}
    read: list = []

    def capture(services, **kwargs):
        built.update(kwargs, services=services)
        return object()

    def serve(app, **kwargs):
        # While serving, before the entry point closes the catalogue the panel reads.
        result = built["backup"].run()
        read.append((result, built["services"].health.observe().backup))

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", serve)

    entry_point.main()

    [(result, reading)] = read
    assert reading.problem is None
    assert reading.completed_at is not None, f"the panel read no receipt at {reading.path} after a pass succeeded"
    assert reading.contents is not None
    assert reading.contents["path"] == str(result.path)
    assert reading.describe().startswith("The Library was last backed up")


def test_the_entry_point_takes_no_backup_when_no_directory_is_set(tmp_path, monkeypatch):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert built["backup"] is None


def test_startup_gives_each_source_plugin_the_deployments_user_agent(tmp_path, monkeypatch):
    """Through `main`, with a value that is not the default, so a wiring that passed
    the default or nothing at all would fail here rather than pass by coincidence."""
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root, acquisition_user_agent="arrt-tests (+https://example.org/house)")
    given = []
    real = entry_point.load_sources
    monkeypatch.setattr(entry_point, "load_sources", lambda context, **kw: given.append(context) or real(context, **kw))
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert [context.user_agent for context in given] == ["arrt-tests (+https://example.org/house)"]


def test_startup_builds_the_services_over_the_plugins_it_loaded(tmp_path, monkeypatch):
    """Through `main`, with every source setting at a value that is not its default.

    Each line of the wiring has to show here: the order, the preview ceiling, the
    collection and the roster itself. Without this test each of them could be
    deleted with every suite green.
    """
    art_root = tmp_path / "art"
    _stub_settings(
        monkeypatch, art_root, wikidata_user_agent="arrt-tests/0", source_order=("artic", "commons"), preview_max_bytes=4321
    )
    monkeypatch.setenv("ARTIC_USER_AGENT", "arrt-tests/0")
    monkeypatch.setenv("WIKIDATA_USER_AGENT", "arrt-tests/0")
    contexts, seen = [], {}
    real = entry_point.load_sources

    def capture(services, **kwargs):
        # Read here, while the catalogue is open: `main` closes it on the way out.
        seen["loaded"] = [
            health.reading.name for health in services.health.observe().sources if health.reading.state.value == "loaded"
        ]
        seen["route"] = services.acquisition._route("https://www.artic.edu/artworks/91194").plugin
        seen["collection"] = services.runner._offers._collection.provider
        return object()

    monkeypatch.setattr(entry_point, "load_sources", lambda context, **kw: contexts.append(context) or real(context, **kw))
    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert seen["loaded"][:2] == ["artic", "commons"], "SOURCE_ORDER did not reach the loader"
    assert contexts[0].preview_max_bytes == 4321
    assert seen["route"] == "artic", "the roster did not reach acquisition"
    assert seen["collection"] == "artic", "the roster's collection did not reach the runner"


def test_labels_state_dimensions_in_the_deployments_units(tmp_path, monkeypatch):
    """Through `main`, at metric, which is not the default, so a dropped argument shows."""
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root, environment_settings={"label_units": "metric"})
    seen = {}

    def capture(services, **kwargs):
        seen["units"] = services.clients._library._label_units()
        seen["locked"] = [state.locked for state in services.settings.describe() if state.setting.key == "label_units"]
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    assert seen["units"] is Units.METRIC, "LABEL_UNITS did not reach the labels"
    assert seen["locked"] == [True], "a setting the environment gives must be locked"


def _built_by_main(tmp_path, monkeypatch, **overrides) -> dict:
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root, **overrides)
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)
    entry_point.main()
    return built


def test_the_entry_point_gives_ask_its_configured_model_limit_and_web_search(tmp_path, monkeypatch):
    """Ask's settings reach the agent, each at a value no default would produce."""
    built = _built_by_main(
        tmp_path,
        monkeypatch,
        openrouter_api_key="sk-test",
        ask_model="example/some-other-model",
        ask_step_limit=3,
        searxng_url="http://searxng.invalid:8080",
    )

    assert built["ask_model"].model_name == "example/some-other-model"
    assert built["ask_step_limit"] == 3
    assert [tool.name for tool in built["ask_tools"]] == ["threetears.web_search"]


def test_with_no_key_ask_has_no_model_and_with_no_searxng_no_web_search(tmp_path, monkeypatch):
    built = _built_by_main(tmp_path, monkeypatch)

    assert built["ask_model"] is None
    assert built["ask_tools"] == []


@pytest.mark.parametrize("set_in_env", [True, False])
def test_startup_names_a_retired_setting_still_set_and_says_nothing_otherwise(tmp_path, monkeypatch, caplog, set_in_env):
    """`RESOLUTION_FLOOR_INCHES` is no longer read, and a `.env` outlives the code
    that read it. Startup says so by name, once, at WARNING — and says nothing
    when it is not set, so the line is never noise a reader learns to skip."""
    if set_in_env:
        monkeypatch.setenv("RESOLUTION_FLOOR_INCHES", "11.34")
    else:
        monkeypatch.delenv("RESOLUTION_FLOOR_INCHES", raising=False)
    _stub_settings(monkeypatch, tmp_path / "art")
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("INFO"):
        entry_point.main()

    retired = [record for record in caplog.records if getattr(record, "event", None) == "config.retired_setting"]
    if set_in_env:
        [record] = retired
        assert record.levelname == "WARNING"
        assert record.getMessage().startswith("RESOLUTION_FLOOR_INCHES is no longer read")
        assert "QUALITY_MINIMUM_PX" in record.getMessage()
    else:
        assert retired == []


def test_the_entry_point_gives_the_guard_the_deployments_names(tmp_path, monkeypatch):
    """`CURATION_ALLOWED_HOSTS` reaches the application, or a listed name is refused by its own setting."""
    built = _built_by_main(tmp_path, monkeypatch, allowed_hosts=frozenset({"arrt.example"}))

    assert built["allowed_hosts"] == frozenset({"arrt.example"})


#: Heresay's key, shaped like an issued one, and an address the startup line must not carry either.
HERESAY_KEY = "hk_live_9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a3928"
HERESAY_URL = "https://heresay.operator-only.example"


def _heresay_settings(tmp_path, *, send: bool) -> HeresaySettings:
    key_file = tmp_path / "heresay.key"
    key_file.write_text(HERESAY_KEY + "\n", encoding="utf-8")
    return HeresaySettings(url=HERESAY_URL, key_file=key_file, environment="production", send=send)


def test_startup_with_sending_on_wires_the_sender_and_never_logs_the_key_or_the_address(tmp_path, monkeypatch, caplog):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root, heresay=_heresay_settings(tmp_path, send=True))
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        built["health"] = services.health
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("DEBUG"):
        entry_point.main()

    assert isinstance(built["heresay_sender"], Sender)
    assert "heresay sending=on environment=production" in caplog.text
    assert HERESAY_KEY not in caplog.text
    assert "9f8e7d6c5b4a" not in caplog.text, "nor any fragment of it"
    assert HERESAY_URL not in caplog.text
    # The health line reads the deployment's queue and this sender's state.
    assert built["health"].observe_heresay().sending == "starting"


def test_startup_with_sending_off_wires_no_sender_and_says_the_queue_still_fills(tmp_path, monkeypatch, caplog):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root, heresay=_heresay_settings(tmp_path, send=False))
    built: dict = {}

    def capture(services, **kwargs):
        built.update(kwargs)
        built["health"] = services.health
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    with caplog.at_level("INFO"):
        entry_point.main()

    assert built["heresay_sender"] is None
    assert "heresay sending=off (HERESAY_SEND is not on)" in caplog.text
    assert "the queue still fills" in caplog.text
    reading = built["health"].observe_heresay()
    assert (reading.sending, reading.waiting) == ("off", 0)


def test_startup_with_sending_on_and_a_key_file_that_cannot_be_read_refuses_by_name(tmp_path, monkeypatch):
    art_root = tmp_path / "art"
    missing = HeresaySettings(url=HERESAY_URL, key_file=tmp_path / "no-such.key", environment="production", send=True)
    _stub_settings(monkeypatch, art_root, heresay=missing)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: pytest.fail("served with no key"))

    with pytest.raises(ConfigError, match=r"HERESAY_KEY_FILE names .*no-such\.key, which cannot be read"):
        entry_point.main()


def test_the_entry_point_bounds_every_decode_by_the_configured_pixel_ceiling(tmp_path, monkeypatch, caplog):
    """Pillow's guard is process-wide, so the entry point sets it once, from `TILE_MAX_PIXELS`, before serving.

    A ceiling no deployment ships, so a limit built from the default shows. The
    limit and the warning filters are put back when the test ends.
    """
    import warnings

    from PIL import Image

    from arrt.library.services.imaging import decode_limit

    art_root = tmp_path / "art"
    art_root.mkdir()
    # Over 6,690 px, where four squares pass Pillow's default refusal point, so
    # the limit shown is the one built from the setting rather than the floor.
    _stub_settings(monkeypatch, art_root, tile_max_pixels=7000)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", Image.MAX_IMAGE_PIXELS)
    seen_at_serving: list[int | None] = []
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: seen_at_serving.append(Image.MAX_IMAGE_PIXELS))

    with warnings.catch_warnings(), caplog.at_level("INFO"):
        entry_point.main()

    assert seen_at_serving == [decode_limit(7000) // 2] == [2 * 7000 * 7000]
    assert f"max_side=7000px decode_limit={decode_limit(7000)}px" in caplog.text


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("0a8727ca5b1e9f0c3d2e4f60718293a4b5c6d7e8", "0a8727ca5b1e9f0c3d2e4f60718293a4b5c6d7e8"),
        ("  0A8727CA  ", "0a8727ca"),
        (None, None),
        ("", None),
        ("https://example.invalid/not-a-commit", None),
    ],
)
def test_about_says_the_commit_the_image_was_built_with_and_nothing_else(tmp_path, monkeypatch, given, said):
    """`ARG ARRT_COMMIT` reaches About through the entry point; a value that is not a commit is not recorded."""
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    if given is None:
        monkeypatch.delenv(entry_point.BUILD_COMMIT_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(entry_point.BUILD_COMMIT_VARIABLE, given)
    built: list = []
    monkeypatch.setattr(entry_point, "create_app", lambda services, **kwargs: built.append(services) or object())
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    (services,) = built
    assert services.system.about().commit == said
