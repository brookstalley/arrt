"""Source plugins: loading them, leaving out the ones that cannot load, and containing faults.

The contract is `source-plugins.md`. The loader is driven with entry points built
here, which load through `EntryPoint.load` exactly as an installed plugin's do; one
test reads this distribution's real entry points, because a typo in
`pyproject.toml` would pass every test that builds its own.
"""

import ast
import importlib.metadata
import logging
import pathlib
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import plugin_fakes
import pytest
from fakes import FakeRegistry
from plugin_fakes import Answers, StubCollection, StubFinder, StubReader, claims_example

from arrt.http.routes.health import _health
from arrt.library import sources as sources_interface
from arrt.library.discovery.browse import CollectionBrowseFailure
from arrt.library.discovery.images import ImageQuery, ImageQueryUnanswerable, ImageSearchFailure, LinkGone
from arrt.library.discovery.pool import ImageSourcePool, SourcesNotAsked
from arrt.library.services.pictures import PictureStore
from arrt.library.services.watches import WatchesReading
from arrt.library.sources import API_VERSION, Declined, RecordFacts, SourceContext, SourceParts, SourcePlugin, TextCredit
from arrt.library.sources.loading import (
    ENTRY_POINT_GROUP,
    FAULT_LOGGER,
    PluginFaulted,
    PluginIdentity,
    PluginPart,
    PluginState,
    SourceRoster,
    load_sources,
)
from arrt.programming.clients import PlacementSurvey, WallsReading
from arrt.services.health import HealthReading, HealthService

SOURCES = pathlib.Path(__file__).resolve().parents[2] / "src" / "arrt" / "library" / "sources"


#: When a roster below records a fault and the health service reads it, unless a
#: test says otherwise. Passed in, so no test here reads the clock.
MOMENT = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)


def entry(name: str, target: str) -> importlib.metadata.EntryPoint:
    return importlib.metadata.EntryPoint(name=name, value=f"plugin_fakes:{target}", group=ENTRY_POINT_GROUP)


def context(**environ: str) -> SourceContext:
    return SourceContext(environ=environ, user_agent="arrt-tests/0", preview_max_bytes=1_000_000)


def states(roster) -> dict[str, tuple[PluginState, str | None]]:
    return {reading.name: (reading.state, reading.reason) for reading in roster.observe()}


# -- loading ------------------------------------------------------------------


def test_a_plugin_named_by_an_entry_point_loads_with_its_finder_and_collection():
    roster = load_sources(context(), entry_points=[entry("good", "GOOD")])

    assert [finder.provider for finder in roster.finders] == ["good"]
    assert roster.collection is not None
    assert roster.collection.provider == "good"
    assert states(roster) == {"good": (PluginState.LOADED, None)}


@pytest.mark.parametrize(
    ("name", "own"),
    [("alpha", "alpha"), ("beta.2", "beta.2"), ("../catalogue", None), ("a/b", None), ("..", None), (".hidden", None)],
)
def test_each_plugin_is_handed_a_directory_of_its_own_under_the_data_root_and_no_other(tmp_path, caplog, name, own):
    """1.2: `data_dir` is the plugin's name under the root, and a name that is not one plain segment gets none, said."""
    plugin_fakes.DIRECTORIES_HANDED.clear()

    load_sources(context(), entry_points=[entry(name, "DIRECTORY")], data_root=tmp_path / "sources")

    assert [None if own is None else tmp_path / "sources" / own] == plugin_fakes.DIRECTORIES_HANDED
    withheld = [r.plugin for r in caplog.records if getattr(r, "event", None) == "source.no_directory"]
    assert withheld == ([] if own is not None else [name])
    assert not (tmp_path / "sources").exists(), "the loader creates nothing; a plugin creates its directory when it writes"


def test_two_plugins_are_handed_two_directories_and_no_root_hands_none(tmp_path):
    plugin_fakes.DIRECTORIES_HANDED.clear()

    load_sources(context(), entry_points=[entry("one", "DIRECTORY"), entry("two", "DIRECTORY")], data_root=tmp_path)
    load_sources(context(), entry_points=[entry("three", "DIRECTORY")])

    assert [tmp_path / "one", tmp_path / "two", None] == plugin_fakes.DIRECTORIES_HANDED


def test_a_plugin_written_for_another_major_is_refused_by_name():
    roster = load_sources(context(), entry_points=[entry("future", "FUTURE")])

    state, reason = states(roster)["future"]
    assert state is PluginState.FAILED
    assert "written for source interface 2" in reason
    assert f"provides {API_VERSION[0]}.{API_VERSION[1]}" in reason
    assert roster.finders == ()


def test_a_factory_that_raises_leaves_the_plugin_out_and_the_rest_loaded():
    roster = load_sources(context(), entry_points=[entry("raising", "RAISING"), entry("good", "GOOD")])

    assert states(roster)["raising"] == (
        PluginState.FAILED,
        "its factory raised RuntimeError: the factory could not reach its service",
    )
    assert [finder.provider for finder in roster.finders] == ["good"]


def test_a_plugin_that_cannot_be_imported_is_left_out_and_named():
    broken = importlib.metadata.EntryPoint(name="gone", value="no_such_module:PLUGIN", group=ENTRY_POINT_GROUP)

    roster = load_sources(context(), entry_points=[broken])

    state, reason = states(roster)["gone"]
    assert state is PluginState.FAILED
    assert reason.startswith("it could not be imported: ModuleNotFoundError")


@pytest.mark.parametrize(
    ("target", "said"),
    [
        ("NOT_A_PLUGIN", "its entry point names a object, not a SourcePlugin"),
        ("NOT_PARTS", "its factory answered a str, not SourceParts or Declined"),
        ("MISNAMED", "its finder records images under 'somebody-else'"),
    ],
)
def test_a_plugin_that_breaks_the_interface_is_left_out_and_says_how(target, said):
    roster = load_sources(context(), entry_points=[entry("bad", target)])

    state, reason = states(roster)["bad"]
    assert state is PluginState.FAILED
    assert said in reason


def test_a_collection_recorded_under_another_name_is_refused_too():
    plugin = SourcePlugin(api_major=1, create=lambda _c: SourceParts(collection=StubCollection("elsewhere")))
    point = importlib.metadata.EntryPoint(name="mine", value="plugin_fakes:GOOD", group=ENTRY_POINT_GROUP)

    roster = load_sources(context(), entry_points=[_Fixed(point, plugin)])

    state, reason = states(roster)["mine"]
    assert state is PluginState.FAILED
    assert "its collection records images under 'elsewhere'" in reason


def test_two_distributions_registering_one_name_load_neither():
    roster = load_sources(context(), entry_points=[entry("good", "GOOD"), entry("good", "OTHER")])

    assert states(roster) == {"good": (PluginState.FAILED, "two installed distributions register this name; neither is loaded")}
    assert roster.finders == ()


def test_a_plugin_this_deployment_has_not_configured_declines_with_its_reason(caplog):
    with caplog.at_level(logging.INFO, logger="arrt.library.sources.loading"):
        roster = load_sources(context(), entry_points=[entry("configured", "CONFIGURED")])

    assert states(roster) == {"configured": (PluginState.DECLINED, "FAKE_SOURCE_KEY is unset")}
    assert "source plugin configured declined: FAKE_SOURCE_KEY is unset" in caplog.text
    assert roster.finders == ()


def test_a_plugin_is_given_the_deployments_user_agent_and_preview_ceiling():
    """What the startup wiring puts in the context, through the real entry point."""
    seen = []
    plugin = SourcePlugin(api_major=1, create=lambda given: seen.append(given) or Declined("only looking"))

    load_sources(
        SourceContext(environ={}, user_agent="arrt (+https://example.org)", preview_max_bytes=4096),
        entry_points=[_Fixed(entry("looking", "GOOD"), plugin)],
    )

    assert (seen[0].user_agent, seen[0].preview_max_bytes) == ("arrt (+https://example.org)", 4096)


def test_a_plugin_reads_its_own_settings_from_the_environment_it_is_given():
    roster = load_sources(context(FAKE_SOURCE_KEY="set"), entry_points=[entry("configured", "CONFIGURED")])

    assert [finder.provider for finder in roster.finders] == ["configured"]


def test_order_names_the_preferred_plugins_and_the_rest_follow_by_name():
    points = [entry("good", "GOOD"), entry("other", "OTHER"), entry("configured", "CONFIGURED")]

    roster = load_sources(context(FAKE_SOURCE_KEY="set"), entry_points=points, order=("other",))

    assert [finder.provider for finder in roster.finders] == ["other", "configured", "good"]
    assert [reading.name for reading in roster.observe()] == ["other", "configured", "good"]


def test_the_collection_is_the_most_preferred_plugins_that_offers_one():
    points = [entry("other", "OTHER"), entry("good", "GOOD")]

    roster = load_sources(context(), entry_points=points, order=("other", "good"))

    # `other` is preferred but offers no collection, so the run supplements from `good`.
    assert roster.collection is not None
    assert roster.collection.provider == "good"


@pytest.mark.parametrize(
    ("target", "said"),
    [
        ("RAISING_PROVIDER", "its parts raised while being checked: RuntimeError: the provider property broke"),
        ("NOT_A_FINDER", "its finder is a str, which is not a Finder"),
        ("UNCLEAR_ABOUT_IMAGES", "its finder's offers_images is not a bool"),
        ("READER_WITHOUT_CLAIMS", "it provides a reader and declares no claims"),
        ("CLAIMS_WITHOUT_READER", "it declares claims and provides no reader"),
    ],
)
def test_parts_that_break_the_interface_leave_the_plugin_out_and_arrt_running(target, said):
    """Each would otherwise reach startup or a run as an exception nobody contains."""
    name = "claimer" if target == "CLAIMS_WITHOUT_READER" else "x"

    roster = load_sources(context(), entry_points=[entry(name, target), entry("good", "GOOD")], order=())

    (failed,) = [reading for reading in roster.observe() if reading.state is PluginState.FAILED]
    assert failed.name == name
    assert said in failed.reason
    assert [finder.provider for finder in roster.finders] == ["good"]


def test_a_plugins_error_text_loses_its_query_strings_before_anyone_reads_it(caplog):
    """An HTTP client's error names the URL it asked, and a key often travels in the query."""
    with caplog.at_level(logging.INFO, logger=FAULT_LOGGER):
        roster = load_sources(context(), entry_points=[entry("leaky", "LEAKY")], order=())

    (reading,) = roster.observe()
    assert "sk-live-123" not in reading.reason
    assert "https://api.example.net/v1/search?…" in reading.reason
    assert "sk-live-123" not in caplog.text


def test_a_name_in_the_order_that_no_plugin_has_is_said_out_loud(caplog):
    """A misspelt name would otherwise reorder the sources in silence."""
    with caplog.at_level(logging.WARNING, logger=FAULT_LOGGER):
        load_sources(context(), entry_points=[entry("good", "GOOD")], order=("comons", "good"))

    assert "SOURCE_ORDER names comons, which no installed plugin is" in caplog.text


def test_each_plugin_is_named_in_the_journal_before_its_factory_runs(caplog):
    """So a factory that hangs leaves its name behind rather than a startup that stops."""
    seen = []
    plugin = SourcePlugin(api_major=1, create=lambda _c: seen.append(list(caplog.messages)) or Declined("looking"))

    with caplog.at_level(logging.INFO, logger=FAULT_LOGGER):
        load_sources(context(), entry_points=[_Fixed(entry("slow", "GOOD"), plugin)], order=())

    assert "loading source plugin slow" in seen[0]


# -- containing faults --------------------------------------------------------


@pytest.mark.plugin_fault_expected
def test_a_finder_that_faults_is_counted_as_not_asked_and_the_others_answers_stand(caplog):
    moment = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
    roster = load_sources(
        context(), entry_points=[entry("faulty", "FAULTY"), entry("good", "GOOD")], order=(), now=lambda: moment
    )
    pool = ImageSourcePool(roster.finders)

    with caplog.at_level(logging.ERROR, logger="arrt.library.sources.loading"):
        answer = pool.find_images(ImageQuery(title="Nighthawks", artist="Edward Hopper"))

    assert answer.unreachable == ("faulty",)
    assert [image.provider for image in answer.images] == ["good"]
    faulty = next(reading for reading in roster.observe() if reading.name == "faulty")
    assert (faulty.faults, faulty.last_fault_at) == (1, moment)
    assert faulty.last_fault == "KeyError: 'a field the page no longer has'"
    assert [getattr(record, "event", None) for record in caplog.records] == ["source.plugin_fault"]


def test_cannot_answer_passes_through_as_itself_and_is_not_a_fault():
    roster = load_sources(context(), entry_points=[entry("unanswerable", "UNANSWERABLE")])

    with pytest.raises(ImageQueryUnanswerable):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))
    assert roster.observe()[0].faults == 0


@pytest.mark.plugin_fault_expected
def test_every_call_a_plugin_answers_is_contained():
    """Preview, reading and browse as well as search: every way in, not the one remembered."""
    fault = ValueError("unexpected")
    plugin = SourcePlugin(
        api_major=1,
        create=lambda _c: SourceParts(
            finder=StubFinder("wobbly", raises=fault),
            reader=StubReader(raises=fault),
            collection=StubCollection("wobbly", raises=fault),
        ),
        claims=claims_example,
    )
    roster = load_sources(context(), entry_points=[_Fixed(entry("wobbly", "GOOD"), plugin)], order=(), now=lambda: MOMENT)
    finder, collection = roster.finders[0], roster.collection
    reader = roster.route("https://example.org/works/1").reader

    assert finder.fetch_preview("https://wobbly.example/p.jpg") is None
    with pytest.raises(ImageSearchFailure, match="wobbly plugin faulted"):
        reader.read("https://example.org/works/1")
    with pytest.raises(CollectionBrowseFailure, match="wobbly plugin faulted"):
        collection.browse([], per_query=3)
    assert roster.observe()[0].faults == 3


@pytest.mark.plugin_fault_expected
@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (None, "find_images answered a NoneType, not a list of FoundImage"),
        ("a string", "find_images answered a str, not a list of FoundImage"),
        ([object()], "find_images answered a object among its images"),
    ],
)
def test_a_finder_answer_of_the_wrong_shape_is_a_contained_fault(answer, said):
    plugin = SourcePlugin(api_major=1, create=lambda _c: SourceParts(finder=Answers("shapeless", answer)))
    roster = load_sources(context(), entry_points=[_Fixed(entry("shapeless", "GOOD"), plugin)], order=(), now=lambda: MOMENT)

    with pytest.raises(ImageSearchFailure, match="shapeless plugin faulted"):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    assert said in roster.observe()[0].last_fault


@pytest.mark.plugin_fault_expected
def test_an_image_recorded_under_another_plugins_name_is_a_contained_fault():
    """It would be stored, and fetched, as the other plugin's."""
    other = StubFinder("artic").find_images(ImageQuery(title="Nighthawks"))
    plugin = SourcePlugin(api_major=1, create=lambda _c: SourceParts(finder=Answers("impostor", other)))
    roster = load_sources(context(), entry_points=[_Fixed(entry("impostor", "GOOD"), plugin)], order=(), now=lambda: MOMENT)

    answer = ImageSourcePool((*roster.finders, StubFinder("good"))).find_images(ImageQuery(title="Nighthawks"))

    assert answer.unreachable == ("impostor",)
    assert "recorded under 'artic'" in roster.observe()[0].last_fault


@pytest.mark.plugin_fault_expected
def test_a_claims_check_that_raises_claims_nothing_and_is_counted():
    def broken(_url: str) -> bool:
        raise ValueError("bad pattern")

    roster = SourceRoster.of(
        readers={"broken": (broken, StubReader()), "good": (claims_example, StubReader())}, now=lambda: MOMENT
    )

    route = roster.route("https://example.org/works/1")

    assert route.plugin == "good"
    assert {r.name: r.faults for r in roster.observe()} == {"broken": 1, "good": 0}


# -- the health panel ---------------------------------------------------------


@pytest.mark.plugin_fault_expected
def test_the_health_reading_states_each_plugin_with_the_age_of_its_last_fault():
    moment = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
    roster = load_sources(
        context(),
        entry_points=[entry("faulty", "FAULTY"), entry("raising", "RAISING"), entry("configured", "CONFIGURED")],
        now=lambda: moment,
    )
    with pytest.raises(ImageSearchFailure):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    reading = _health_of(roster, now=moment + timedelta(seconds=42))
    out = {source.name: source for source in _health(reading).sources}

    assert out["faulty"].state == "loaded"
    assert out["faulty"].faults == 1
    assert out["faulty"].last_fault_age_seconds == 42
    assert "1 fault since startup, the last 42 seconds ago" in out["faulty"].description
    assert out["raising"].state == "failed"
    assert "was not loaded: its factory raised RuntimeError" in out["raising"].description
    assert out["configured"].state == "declined"
    assert (
        out["configured"].description == "The configured plugin is installed and not configured here: FAKE_SOURCE_KEY is unset."
    )


def test_a_loaded_plugin_with_no_faults_says_so_and_carries_no_fault_age():
    roster = load_sources(context(), entry_points=[entry("good", "GOOD")])

    (good,) = _health(_health_of(roster)).sources

    assert good.description == "The good plugin is loaded, with no faults since startup."
    assert (good.last_fault_at, good.last_fault_age_seconds, good.last_fault) == (None, None, None)


# -- the built-in plugins ------------------------------------------------------


def test_this_distribution_registers_the_built_in_plugins_as_entry_points():
    """Read from the installed metadata: the injected tests above cannot see a typo in pyproject."""
    installed = {point.name: point for point in importlib.metadata.entry_points(group=ENTRY_POINT_GROUP)}

    assert {
        "commons",
        "artic",
        "wikidata",
        "met",
        "smk",
        "navigart",
        "nga",
        "yale",
        "getty",
        "rijksmuseum",
        "cleveland",
        "vam",
        "smithsonian",
    } <= set(installed)
    for name in (
        "commons",
        "artic",
        "wikidata",
        "met",
        "smk",
        "navigart",
        "nga",
        "yale",
        "getty",
        "rijksmuseum",
        "cleveland",
        "vam",
        "smithsonian",
    ):
        assert isinstance(installed[name].load(), SourcePlugin), name


def test_the_built_in_plugins_load_through_the_real_entry_points():
    roster = load_sources(
        SourceContext(
            environ={"ARTIC_USER_AGENT": "arrt-tests/0", "WIKIDATA_USER_AGENT": "arrt-tests/0"},
            user_agent="arrt-tests/0",
            preview_max_bytes=1_000_000,
            registry=FakeRegistry(),
        ),
    )

    # Named by the default order first, then the rest by name.
    assert [finder.provider for finder in roster.finders][:3] == ["commons", "artic", "cleveland"]
    assert roster.collection is not None
    assert roster.collection.provider == "artic"


def test_each_installed_plugin_says_which_distribution_and_version_it_came_from(tmp_path):
    """Read from the installed metadata, for loaded, declined and page-only plugins alike."""
    version = importlib.metadata.version("arrt")
    roster = load_sources(
        SourceContext(
            environ={"WIKIDATA_USER_AGENT": "arrt-tests/0"},
            user_agent="arrt-tests/0",
            preview_max_bytes=1_000_000,
            registry=FakeRegistry(),
        ),
        data_root=tmp_path,
    )
    identity = {reading.name: reading.identity for reading in roster.observe()}

    for name in ("met", "smk", "navigart", "nga", "yale", "getty", "rijksmuseum", "cleveland", "vam"):
        assert identity[name] == PluginIdentity(
            distribution="arrt", version=version, api_major=1, provides=(PluginPart.FINDS_IMAGES, PluginPart.READS)
        ), name
    assert identity["wikidata"].provides == (PluginPart.FINDS_PAGES,)
    # Declined: where it came from is known, and it provides nothing here.
    assert identity["artic"] == PluginIdentity(distribution="arrt", version=version, api_major=1, provides=())
    assert identity["smithsonian"] == PluginIdentity(distribution="arrt", version=version, api_major=1, provides=())


def test_a_plugin_registered_by_hand_or_unimportable_says_what_could_be_read():
    broken = importlib.metadata.EntryPoint(name="gone", value="no_such_module:PLUGIN", group=ENTRY_POINT_GROUP)

    roster = load_sources(
        context(), entry_points=[entry("good", "GOOD"), broken, entry("twice", "GOOD"), entry("twice", "OTHER")]
    )
    identity = {reading.name: reading.identity for reading in roster.observe()}

    assert identity["good"].distribution is None
    assert identity["good"].api_major == API_VERSION[0]
    assert identity["good"].provides  # loaded, so its parts are read
    assert identity["gone"] == PluginIdentity()
    assert identity["twice"] == PluginIdentity(api_major=None)


def test_a_name_two_packages_register_names_neither_as_its_origin():
    """Both entries carry a real package, so the rule, not a missing package, is what empties it."""
    met = next(point for point in importlib.metadata.entry_points(group=ENTRY_POINT_GROUP) if point.name == "met")
    assert met.dist is not None

    roster = load_sources(context(), entry_points=[met, met])

    (reading,) = roster.observe()
    assert reading.state is PluginState.FAILED
    assert reading.identity == PluginIdentity()


def test_a_package_whose_metadata_cannot_be_read_costs_its_origin_and_not_startup():
    class _Unreadable:
        @property
        def metadata(self):
            raise RuntimeError("corrupt METADATA")

        version = "0"

    point = _Fixed(entry("good", "GOOD"), _plugin_from("GOOD"))
    point.dist = _Unreadable()

    roster = load_sources(context(), entry_points=[point])

    (reading,) = roster.observe()
    assert reading.state is PluginState.LOADED
    assert (reading.identity.distribution, reading.identity.version) == (None, None)


@pytest.mark.parametrize(
    ("name", "environ", "said"),
    [
        ("artic", {}, "ARTIC_USER_AGENT is unset"),
        ("smithsonian", {}, "SMITHSONIAN_API_KEY is unset"),
        ("commons", {"WIKIDATA_USER_AGENT": "arrt-tests/0"}, "no registry is configured"),
        ("commons", {}, "WIKIDATA_USER_AGENT is unset"),
        ("wikidata", {"WIKIDATA_USER_AGENT": "arrt-tests/0"}, "no registry is configured"),
    ],
)
def test_a_built_in_plugin_declines_when_its_setting_is_missing(name, environ, said):
    """Commons declines without a registry even when its user agent is set: it finds by item."""
    plugin = next(p for p in importlib.metadata.entry_points(group=ENTRY_POINT_GROUP) if p.name == name).load()

    answer = plugin.create(SourceContext(environ=environ, user_agent="arrt-tests/0", preview_max_bytes=1_000_000, registry=None))

    assert isinstance(answer, Declined)
    assert said in answer.reason


def _built_in_modules() -> list[str]:
    """The file of every plugin this distribution registers, read from its installed entry points.

    Derived rather than listed, so a built-in added to `pyproject.toml` is held to
    the rule below without anyone remembering to name it here.
    """
    modules = [
        point.value.split(":")[0]
        for point in importlib.metadata.entry_points(group=ENTRY_POINT_GROUP)
        if point.dist is not None and point.dist.name == "arrt"
    ]
    return sorted(f"{module.rsplit('.', 1)[1]}.py" for module in modules if module.startswith("arrt.library.sources."))


def test_the_built_in_plugin_modules_are_read_from_the_entry_points():
    """An empty or short list would let the guard below pass over nothing."""
    assert _built_in_modules() == [
        "artic.py",
        "cleveland.py",
        "commons.py",
        "getty.py",
        "met.py",
        "navigart.py",
        "nga.py",
        "rijksmuseum.py",
        "smithsonian.py",
        "smk.py",
        "vam.py",
        "wikidata.py",
        "yale.py",
    ]


#: Every module in the sources package that is not a built-in plugin, by name, with
#: why the rule below does not bind it. A module added here is a decision; one added
#: to the package and listed in neither this table nor the entry points fails
#: `test_every_module_of_the_package_is_a_built_in_or_named_as_not_one`.
NOT_A_PLUGIN: dict[str, str] = {
    "__init__.py": "the interface itself: it re-exports from where Arrt keeps each name",
    "plugin.py": "the interface's types, which import the types they are made of",
    "reading.py": "the interface's reader types",
    "iiif.py": "the IIIF parsers a plugin may use (1.3), which import the interface's failure and locator from where they live",
    "previews.py": "the bounded image reads a plugin may use (1.9), which import the interface's failure from where it lives",
    "record_text.py": "the label-line readers a plugin may use (1.11), which import nothing",
    "names.py": "the host's museum names, read by every sentence the server writes; gathers the built-ins' own",
    "loading.py": "the host's loader and containment: Arrt's own, never imported by a plugin",
    "testing.py": (
        "the helper plugin authors' tests import (`source-plugins.md` § Testing): it runs the host's own phase "
        "two, pool, loader and acquisition so that a test of a plugin reaches the host's verdicts, which is "
        "reaching past the interface by design. No plugin imports it, and the interface does not"
    ),
}

#: The modules above that import nothing from `arrt`: the rule has nothing to say of them,
#: and they are named only so the list is whole.
IMPORTS_NOTHING: frozenset[str] = frozenset({"reading.py", "record_text.py"})


def _offences(module: str, source: str) -> list[str]:
    """How `source`, the text of `module`, imports from `arrt` anything but the interface."""
    offences = []
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            # `from .loading import …` reaches past the interface as surely as
            # the absolute spelling does, and reads nothing like it.
            offences.append(f"{module} imports {'.' * node.level}{node.module or ''} relatively")
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        offences += [f"{module} imports {n}" for n in names if n.split(".")[0] == "arrt" and n != "arrt.library.sources"]
    return offences


def test_the_built_in_plugins_import_nothing_from_arrt_but_the_interface():
    """They are the examples a plugin author copies, so they may not reach past it."""
    offences = []
    for module in _built_in_modules():
        offences += _offences(module, (SOURCES / module).read_text(encoding="utf-8"))

    assert offences == []


@pytest.mark.parametrize(
    "planted",
    [
        "from arrt.library.discovery.phase_two import _confidence",
        "import arrt.library.discovery.phase_two",
        "from arrt.library.sources.loading import load_sources",
        "from arrt.library.sources.testing import host",
        "from .loading import load_sources",
    ],
)
def test_a_built_in_reaching_past_the_interface_is_refused_however_it_spells_it(planted):
    """The rule above is red with one planted: phase two's internals, the loader, the helper, a relative import."""
    assert _offences("planted.py", planted) != []


def test_the_interface_itself_is_not_an_offence():
    assert _offences("fine.py", "from arrt.library.sources import FoundImage, ImageQuery\nimport httpx") == []


def test_every_module_of_the_package_is_a_built_in_or_named_as_not_one():
    """The rule's exclusions are by name: a module in neither list is a decision nobody made."""
    present = {path.name for path in SOURCES.glob("*.py")}

    assert present == set(_built_in_modules()) | set(NOT_A_PLUGIN)
    assert not set(NOT_A_PLUGIN) & set(_built_in_modules()), "a built-in is never excused from the rule"


@pytest.mark.parametrize("module", sorted(IMPORTS_NOTHING))
def test_a_module_excused_for_importing_nothing_imports_nothing(module):
    assert _offences(module, (SOURCES / module).read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("module", sorted(set(NOT_A_PLUGIN) - IMPORTS_NOTHING))
def test_a_module_excused_by_reaching_past_the_interface_still_does(module):
    """An excuse nothing needs is a hole in the rule nobody remembers: the helper is excused because it reaches phase two."""
    assert len(NOT_A_PLUGIN[module]) > 20
    assert _offences(
        module, (SOURCES / module).read_text(encoding="utf-8")
    ), f"{module} imports nothing past the interface: take it out of NOT_A_PLUGIN so the rule binds it"


# -- helpers ------------------------------------------------------------------


def _plugin_from(target: str) -> object:
    return entry("x", target).load()


class _Fixed:
    """An entry point whose `load` returns a given object: for plugins built inside a test."""

    def __init__(self, point: importlib.metadata.EntryPoint, plugin: object) -> None:
        self.name = point.name
        self._plugin = plugin

    def load(self) -> object:
        return self._plugin


class _NoWalls:
    """The two display questions the health service asks, answered with no walls, no Players and no feed held back."""

    def read_wall_reports(self) -> WallsReading:
        return WallsReading(
            survey=PlacementSurvey(clients={}, displays={}, walls=[], label_outputs=[], readings={}, faults={}), reports={}
        )

    def feeds_over_bound(self) -> dict[str, int]:
        return {}


#: A tree no file is ever written to, inside this one: what the health service
#: reads there is the absence of a backup and a store, and a read outside the
#: repository would keep the test from being reused from the runner's cache.
_ABSENT = pathlib.Path(__file__).parent / "absent"


def _health_of(roster, *, now: datetime = MOMENT) -> HealthReading:
    """The reading the real health service takes, so the fault's age is its arithmetic, not this file's."""
    service = HealthService(
        _NoWalls(),
        backup_receipt_path=_ABSENT / "backup-receipt.json",
        sources=roster,
        yields=dict,
        pictures=PictureStore(_ABSENT / "art" / "pictures", art_root=_ABSENT / "art", now=lambda: now),
        watches=WatchesReading,
        now=lambda: now,
    )
    return service.observe()


# -- a plugin's words, scrubbed wherever they leave the containment -----------

SECRET = "sk-live-123"
LEAKING_URL = f"https://api.example.net/v1/search?key={SECRET}&q=x"


class TestAPluginsWordsLoseTheirQueryStringsOnEveryWayOut:
    """An HTTP client's message names the URL it asked, key and all, and the built-ins pass such messages on."""

    def test_through_the_pools_journal_when_a_finder_could_not_be_asked(self, caplog):
        finder = StubFinder("leaky", raises=ImageSearchFailure(f"Could not search: 401 for url {LEAKING_URL}"))
        roster = SourceRoster.of(finders=[finder, StubFinder("good")])

        with caplog.at_level(logging.WARNING):
            answer = ImageSourcePool(roster.finders).find_images(ImageQuery(title="Nighthawks"))

        assert answer.unreachable == ("leaky",)
        assert "api.example.net/v1/search?…" in caplog.text
        assert SECRET not in caplog.text

    def test_through_a_cannot_answer_which_keeps_its_kind(self):
        finder = StubFinder("leaky", raises=ImageQueryUnanswerable(f"only by item, see {LEAKING_URL}"))
        roster = SourceRoster.of(finders=[finder])

        with pytest.raises(ImageQueryUnanswerable) as raised:
            roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

        assert SECRET not in str(raised.value)

    def test_through_a_browse_failure(self):
        collection = StubCollection("leaky", raises=CollectionBrowseFailure(f"browse failed at {LEAKING_URL}"))
        roster = SourceRoster.of(collection=collection)

        with pytest.raises(CollectionBrowseFailure) as raised:
            roster.collection.browse([], per_query=3)

        assert SECRET not in str(raised.value)

    def test_through_a_readers_failure(self):
        roster = SourceRoster.of(
            readers={"leaky": (claims_example, StubReader(raises=ImageSearchFailure(f"401 for url {LEAKING_URL}")))},
        )

        with pytest.raises(ImageSearchFailure) as raised:
            roster.route("https://example.org/w/1").reader.read("https://example.org/w/1")

        assert SECRET not in str(raised.value)
        assert raised.value.__cause__ is None
        assert raised.value.__suppress_context__

    @pytest.mark.plugin_fault_expected
    def test_through_a_contained_fault_its_log_line_and_the_panel(self, caplog):
        finder = StubFinder("leaky", raises=KeyError(f"no field in {LEAKING_URL}"))
        roster = SourceRoster.of(finders=[finder], now=lambda: MOMENT)

        with caplog.at_level(logging.ERROR, logger=FAULT_LOGGER), pytest.raises(ImageSearchFailure):
            roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

        assert SECRET not in roster.observe()[0].last_fault
        assert SECRET not in caplog.text

    def test_through_a_decline_reason_on_the_health_reading(self):
        plugin = SourcePlugin(api_major=1, create=lambda _c: Declined(f"the key at {LEAKING_URL} was refused"))
        roster = load_sources(context(), entry_points=[_Fixed(entry("leaky", "GOOD"), plugin)], order=())

        (out,) = _health(_health_of(roster)).sources

        assert SECRET not in out.reason
        assert SECRET not in out.description

    def test_a_message_with_nothing_to_scrub_is_the_plugins_own_exception(self):
        failure = ImageSearchFailure("the collection is down")
        roster = SourceRoster.of(finders=[StubFinder("plain", raises=failure)])

        with pytest.raises(ImageSearchFailure) as raised:
            roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

        assert raised.value is failure


def test_claimants_follow_the_order_the_loader_was_given():
    """Two plugins claiming one URL: the one first in `SOURCE_ORDER` reads it, through the real loader."""
    first = SourcePlugin(api_major=1, create=lambda _c: SourceParts(reader=StubReader()), claims=claims_example)
    second = SourcePlugin(api_major=1, create=lambda _c: SourceParts(reader=StubReader()), claims=claims_example)
    points = [_Fixed(entry("alpha", "GOOD"), first), _Fixed(entry("beta", "GOOD"), second)]

    assert load_sources(context(), entry_points=points, order=("beta", "alpha")).route("https://example.org/1").plugin == "beta"
    assert load_sources(context(), entry_points=points, order=("alpha", "beta")).route("https://example.org/1").plugin == "alpha"


# -- 1.4: a plugin names the museum it answers for ---------------------------------


def test_a_plugin_that_names_its_museum_is_called_by_that_name():
    from arrt.library.sources.names import museum_name

    load_sources(context(), entry_points=[entry("good", "NAMED")])

    assert museum_name("good") == "Tate"


def test_a_plugin_that_declined_is_still_called_by_its_museum():
    """Its rows outlive its configuration, and every sentence about them names it."""
    from arrt.library.sources.names import museum_name

    roster = load_sources(context(), entry_points=[entry("configured", "NAMED_DECLINING")])

    assert states(roster)["configured"][0] is PluginState.DECLINED
    assert museum_name("configured") == "The Whitney Museum of American Art"


@pytest.mark.parametrize("target", ["BLANK_NAMED", "LONG_NAMED", "CONTROL_NAMED", "NOT_TEXT_NAMED"])
def test_a_name_that_is_not_one_short_line_of_text_is_refused_and_the_id_stands(caplog, target):
    from arrt.library.sources.names import museum_name

    roster = load_sources(context(), entry_points=[entry("good", target)])

    assert museum_name("good") == "good"
    # Refusing the name costs the plugin nothing else.
    assert states(roster) == {"good": (PluginState.LOADED, None)}
    assert [r.plugin for r in caplog.records if getattr(r, "event", None) == "source.museum_refused"] == ["good"]


def test_the_names_are_the_installed_plugins_of_the_latest_load():
    """A plugin no longer installed is called by its id again, not by a name it once gave."""
    from arrt.library.sources.names import museum_name

    load_sources(context(), entry_points=[entry("good", "NAMED")])
    load_sources(context(), entry_points=[entry("good", "GOOD")])

    assert museum_name("good") == "good"


def test_a_built_in_is_called_by_the_name_its_module_declares():
    from arrt.library.sources.names import museum_name

    load_sources(context(), entry_points=[entry("good", "NAMED")])

    assert museum_name("met") == "Metropolitan Museum of Art"


def test_a_plugin_s_reading_carries_the_museum_it_declared():
    """The listing reads each plugin's name from its own reading, not from what the last load declared."""
    roster = load_sources(context(), entry_points=[entry("good", "NAMED"), entry("other", "OTHER")])

    identities = {reading.name: reading.identity.museum for reading in roster.observe()}
    assert identities == {"good": "Tate", "other": None}


# -- what a finder said before it failed reaches the pool ----------------------------


class _SaysThenFails(StubFinder):
    """A finder whose generator yields one image and then raises what it is told to."""

    def __init__(self, provider: str, raises: Exception) -> None:
        super().__init__(provider)
        self._then = raises

    def find_images(self, query):
        yield from super().find_images(query)
        raise self._then


def test_an_image_a_finder_yielded_before_it_could_not_be_asked_reaches_the_pool():
    """`SourceAnswer` says a finder that yields and then raises has said those; through the containment too."""
    roster = SourceRoster.of(finders=[_SaysThenFails("halfway", ImageSearchFailure("page two did not load")), StubFinder("good")])

    answer = ImageSourcePool(roster.finders).find_images(ImageQuery(title="Nighthawks"))

    assert answer.unreachable == ("halfway",)
    assert sorted(image.provider for image in answer.images) == ["good", "halfway"]


@pytest.mark.plugin_fault_expected
def test_what_a_finder_yielded_before_it_faulted_is_not_kept():
    """A fault is an answer outside the interface, and nothing said beside it is trusted."""
    roster = SourceRoster.of(finders=[_SaysThenFails("broken", KeyError("gone")), StubFinder("good")])

    answer = ImageSourcePool(roster.finders).find_images(ImageQuery(title="Nighthawks"))

    assert answer.unreachable == ("broken",)
    assert [image.provider for image in answer.images] == ["good"]


# -- answers checked beyond their type -----------------------------------------------


def _image(provider: str, **fields) -> object:
    from arrt.library.sources import AcquisitionMethod, FoundImage, SourceClass

    return FoundImage(
        **{
            "url": f"https://{provider}.example/1",
            "provider": provider,
            "source_class": SourceClass.INSTITUTIONAL,
            "acquisition_method": AcquisitionMethod.DIRECT_HTTP,
            "title": "Nighthawks",
            **fields,
        }
    )


@pytest.mark.plugin_fault_expected
@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"estimated_width": "2201"}, "estimated_width is '2201', not a positive int or None"),
        ({"estimated_height": 0}, "estimated_height is 0, not a positive int or None"),
        ({"estimated_width": True}, "estimated_width is True, not a positive int or None"),
        ({"title": "T" * 2001}, "title is 2,001 characters, past 2,000"),
        ({"artist": "A" * 2001}, "artist is 2,001 characters, past 2,000"),
        ({"title": None}, "title is a NoneType, not text"),
        ({"culture": "C" * 2001}, "culture is 2,001 characters, past 2,000"),
        ({"culture": 7}, "culture is a int, not text"),
        ({"from_registry": 1}, "from_registry is 1, not a bool"),
        ({"from_registry": "yes"}, "from_registry is 'yes', not a bool"),
    ],
)
def test_an_image_whose_size_or_words_break_the_interface_is_a_contained_fault(fields, said):
    plugin = SourcePlugin(api_major=1, create=lambda _c: SourceParts(finder=Answers("sloppy", [_image("sloppy", **fields)])))
    roster = load_sources(context(), entry_points=[_Fixed(entry("sloppy", "GOOD"), plugin)], order=(), now=lambda: MOMENT)

    with pytest.raises(ImageSearchFailure, match="sloppy plugin faulted"):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    assert said in roster.observe()[0].last_fault


_CREDIT = TextCredit(source="Tidy Museum", url="https://tidy.example/1", licence="CC0")


@pytest.mark.parametrize(
    ("facts", "said"),
    [
        ({"date": "1942"}, "they are a dict, not RecordFacts"),
        (RecordFacts(date=1942), "the date is not text of at most 2,000 characters"),
        (RecordFacts(medium="M" * 2001), "the medium is not text of at most 2,000 characters"),
        (RecordFacts(description="D" * 20_001, credit=_CREDIT), "the description is not text of at most 20,000 characters"),
        (RecordFacts(born="1882"), "born is '1882', not a year"),
        (RecordFacts(died=True), "died is True, not a year"),
        (RecordFacts(credit="Tidy Museum"), "the credit is a str, not a TextCredit"),
        (RecordFacts(credit=replace(_CREDIT, licence="")), "the credit does not name a source, a page and a licence"),
        (RecordFacts(credit=replace(_CREDIT, url="javascript:alert(1)")), "the credit's page is not an https address"),
        (RecordFacts(credit=replace(_CREDIT, url='https://a.example/"onclick=x')), "the credit's page is not an https address"),
    ],
)
def test_facts_arrt_cannot_keep_are_dropped_and_the_image_stands(facts, said, caplog):
    """A credit's page becomes a link in a browser, and the texts are set on a label."""
    roster = SourceRoster.of(finders=[Answers("sloppy", [_image("sloppy", facts=facts)])])

    with caplog.at_level("WARNING"):
        found = list(roster.finders[0].find_images(ImageQuery(title="Nighthawks")))

    assert found == [_image("sloppy")]
    (line,) = [r for r in caplog.records if getattr(r, "event", None) == "source.plugin_facts_refused"]
    assert line.plugin == "sloppy"
    assert line.getMessage().endswith(said)


def test_sound_facts_arrive_as_the_plugin_gave_them():
    facts = RecordFacts(date="1942", medium="M" * 2000, description="D" * 20_000, credit=_CREDIT, born=1882, died=1967)
    roster = SourceRoster.of(finders=[Answers("tidy", [_image("tidy", facts=facts)])])

    (found,) = roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    assert found.facts == facts


def test_an_image_at_the_bounds_passes():
    """The edges the checks above refuse past: a 1 px side, no size at all, and exactly the longest text."""
    found = _image("tidy", estimated_width=1, estimated_height=None, title="T" * 2000, artist="A" * 2000, culture="C" * 2000)
    roster = SourceRoster.of(finders=[Answers("tidy", [found])])

    assert list(roster.finders[0].find_images(ImageQuery(title="Nighthawks"))) == [found]


@pytest.mark.plugin_fault_expected
def test_a_preview_past_the_deployments_ceiling_is_a_failed_preview_and_a_fault():
    """A 20 MB body against the 16 MB default: the finder was told to stop reading at the ceiling."""
    from arrt.library.discovery.images import DEFAULT_PREVIEW_MAX_BYTES

    class Oversized(StubFinder):
        def fetch_preview(self, url):
            return b"x" * (20 * 1024 * 1024)

    plugin = SourcePlugin(api_major=1, create=lambda _c: SourceParts(finder=Oversized("big")))
    roster = load_sources(
        SourceContext(environ={}, user_agent="arrt-tests/0", preview_max_bytes=DEFAULT_PREVIEW_MAX_BYTES),
        entry_points=[_Fixed(entry("big", "GOOD"), plugin)],
        now=lambda: MOMENT,
    )

    assert roster.finders[0].fetch_preview("https://big.example/p.jpg") is None
    assert "past this deployment's preview_max_bytes of 16,777,216" in roster.observe()[0].last_fault


def test_a_preview_at_the_ceiling_is_kept():
    class Exact(StubFinder):
        def fetch_preview(self, url):
            return b"x" * 4096

    roster = SourceRoster.of(finders=[Exact("exact")], preview_max_bytes=4096)

    assert roster.finders[0].fetch_preview("https://exact.example/p.jpg") == b"x" * 4096


@pytest.mark.plugin_fault_expected
def test_a_readers_reason_past_the_bound_is_a_contained_fault():
    from arrt.library.sources import FetchLocator

    roster = SourceRoster.of(
        readers={"wordy": (claims_example, StubReader(answer=FetchLocator.none("R" * 2001)))}, now=lambda: MOMENT
    )

    with pytest.raises(ImageSearchFailure, match="wordy plugin faulted"):
        roster.route("https://example.org/works/1").reader.read("https://example.org/works/1")
    assert "read answered a reason that is not text of at most 2,000 characters" in roster.observe()[0].last_fault


def test_two_plugins_claiming_one_url_are_said_once_per_pair_naming_both(caplog):
    roster = SourceRoster.of(readers={"met": (claims_example, StubReader()), "met_pages": (claims_example, StubReader())})

    with caplog.at_level(logging.WARNING, logger=FAULT_LOGGER):
        first = roster.route("https://example.org/works/1")
        roster.route("https://example.org/works/2")

    assert first.plugin == "met", "the first in order reads it"
    overlaps = [r for r in caplog.records if getattr(r, "event", None) == "source.claims_overlap"]
    assert [(r.plugin, r.other) for r in overlaps] == [("met", "met_pages")]
    assert "met and met_pages both claim https://example.org/works/1" in overlaps[0].getMessage()


def test_one_plugin_claiming_a_url_says_nothing_of_overlap(caplog):
    roster = SourceRoster.of(readers={"met": (claims_example, StubReader()), "other": (lambda _url: False, StubReader())})

    with caplog.at_level(logging.WARNING, logger=FAULT_LOGGER):
        assert roster.route("https://example.org/works/1").plugin == "met"

    assert not [r for r in caplog.records if getattr(r, "event", None) == "source.claims_overlap"]


# -- 1.5: a plugin says which minor it needs ------------------------------------------


def test_the_interface_is_1_12():
    assert API_VERSION == (1, 12)


@pytest.mark.parametrize(
    ("minor", "loads"),
    [(0, True), *((minor, True) for minor in range(4, 13)), (13, False)],
)
def test_a_plugin_needing_a_newer_minor_is_refused_naming_both_versions(minor, loads):
    plugin = SourcePlugin(api_major=1, create=plugin_fakes._good, api_minor=minor)

    roster = load_sources(context(), entry_points=[_Fixed(entry("good", "GOOD"), plugin)])

    state, reason = states(roster)["good"]
    if loads:
        assert (state, reason) == (PluginState.LOADED, None)
    else:
        assert state is PluginState.FAILED
        assert reason == "it needs source interface 1.13, and this Arrt is 1.12"
        assert roster.finders == ()


def test_a_plugin_written_for_1_9_loads_and_its_images_are_judged_and_worded_as_before():
    """1.10 only appended two defaulted fields to `FoundImage`, so a 1.9 plugin's image, built positionally
    with every field 1.9 had, still builds; it carries no culture and is a holder's record."""
    from arrt.library.discovery.phase_two import UNATTRIBUTED_RECORD, PhaseTwoEngine
    from arrt.library.services.quality import QualityProfile
    from arrt.library.sources import AcquisitionMethod, FoundImage, RightsStatus, SourceClass

    written_for_1_9 = FoundImage(
        "https://older.example/1",
        "older",
        SourceClass.INSTITUTIONAL,
        AcquisitionMethod.DIRECT_HTTP,
        "Stirrup Spout Vessel",
        None,
        None,
        4044,
        5055,
        RightsStatus.PUBLIC_DOMAIN,
    )
    plugin = SourcePlugin(api_major=1, api_minor=9, create=lambda _c: SourceParts(finder=Answers("older", [written_for_1_9])))
    roster = load_sources(context(), entry_points=[_Fixed(entry("older", "GOOD"), plugin)], order=())

    assert states(roster)["older"] == (PluginState.LOADED, None)
    engine = PhaseTwoEngine(ImageSourcePool(roster.finders), profile=QualityProfile(minimum_long_edge_px=1000))
    (entry_,) = engine.resolve(ImageQuery(title="Stirrup Spout Vessel", artist="Moche culture")).instances
    assert (entry_.found.culture, entry_.found.from_registry, entry_.found.facts) == (None, False, None)
    assert entry_.confidence == UNATTRIBUTED_RECORD
    assert entry_.rationale.startswith("older holds this as 'Stirrup Spout Vessel', with no artist recorded, ")


@pytest.mark.parametrize("minor", ["5", -1, True])
def test_a_minor_that_is_not_a_whole_number_is_refused_by_name(minor):
    plugin = SourcePlugin(api_major=1, create=plugin_fakes._good, api_minor=minor)  # type: ignore[arg-type]

    roster = load_sources(context(), entry_points=[_Fixed(entry("good", "GOOD"), plugin)])

    said = f"it declares an interface minor of {minor!r}, which is not a whole number"
    assert states(roster)["good"] == (PluginState.FAILED, said)


def test_a_plugin_passing_a_keyword_this_arrt_does_not_take_is_told_it_may_need_a_newer_arrt():
    class _Unimportable:
        name = "newer"

        def load(self):
            return SourcePlugin(api_major=1, create=plugin_fakes._good, api_wish=7)  # type: ignore[call-arg]

    roster = load_sources(context(), entry_points=[_Unimportable()])

    state, reason = states(roster)["newer"]
    assert state is PluginState.FAILED
    assert reason.startswith("it could not be imported: TypeError")
    assert "unexpected keyword argument 'api_wish'" in reason
    assert reason.endswith("; it may need a newer Arrt than this one, which provides source interface 1.12")


def test_a_plugin_that_cannot_be_imported_for_another_reason_is_not_told_about_versions():
    broken = importlib.metadata.EntryPoint(name="gone", value="no_such_module:PLUGIN", group=ENTRY_POINT_GROUP)

    (reading,) = load_sources(context(), entry_points=[broken]).observe()

    assert "newer Arrt" not in reading.reason


# -- could not be asked, counted and said -------------------------------------------


def test_a_plugin_that_has_only_ever_been_could_not_be_asked_says_so_on_status():
    """A museum's redesign: its parser says "could not be asked" for every work, and none of it is a fault."""
    failing = StubFinder("moma", raises=ImageSearchFailure("the page had no work record"))
    roster = SourceRoster.of(finders=[failing], now=lambda: MOMENT)
    for _ in range(5):
        with pytest.raises(ImageSearchFailure):
            roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    (out,) = _health(_health_of(roster, now=MOMENT + timedelta(seconds=30))).sources

    assert out.faults == 0
    assert out.description == (
        "The moma plugin is loaded and has answered nothing since startup but that it could not be asked: "
        "5 times, the last 30 seconds ago (the page had no work record). Works it would have answered wait "
        "instead of being settled."
    )


def test_a_plugin_that_answered_and_sometimes_could_not_be_asked_says_both():
    flaky = StubFinder("flaky")
    roster = SourceRoster.of(finders=[flaky], now=lambda: MOMENT)
    list(roster.finders[0].find_images(ImageQuery(title="Nighthawks")))
    flaky._raises = ImageSearchFailure("timed out")
    with pytest.raises(ImageSearchFailure):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    (out,) = _health(_health_of(roster, now=MOMENT + timedelta(seconds=7))).sources

    assert out.description == (
        "The flaky plugin is loaded, with no faults since startup; it could not be asked once, "
        "the last 7 seconds ago (timed out)."
    )


def test_cannot_answer_is_an_answer_and_keeps_a_plugin_from_reading_as_only_could_not_be_asked():
    finder = StubFinder("byitem", raises=ImageQueryUnanswerable("by item only"))
    roster = SourceRoster.of(finders=[finder], now=lambda: MOMENT)
    with pytest.raises(ImageQueryUnanswerable):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    (reading,) = roster.observe()
    assert (reading.answered, reading.unasked) == (1, 0)


@pytest.mark.plugin_fault_expected
def test_a_plugin_with_faults_and_nothing_else_says_it_has_answered_nothing_else():
    roster = SourceRoster.of(finders=[StubFinder("broken", raises=KeyError("field"))], now=lambda: MOMENT)
    with pytest.raises(ImageSearchFailure):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    (out,) = _health(_health_of(roster, now=MOMENT + timedelta(seconds=3))).sources

    assert out.description.startswith("The broken plugin is loaded, with 1 fault since startup, the last 3 seconds ago")
    assert out.description.endswith(" It has answered nothing else since startup.")


# -- 1.6: the page is gone ------------------------------------------------------------


def _reading(roster, name):
    return next(reading for reading in roster.observe() if reading.name == name)


def test_link_gone_is_in_the_interface_and_is_a_failure_to_ask_to_anything_that_knows_no_better():
    """One word for a plugin to change, and an Arrt that predates it reads the dead link as before."""
    assert "LinkGone" in sources_interface.__all__
    assert issubclass(sources_interface.LinkGone, ImageSearchFailure)
    assert "PluginFaulted" not in sources_interface.__all__, "the host's own word, never a plugin's"


def test_a_finder_s_link_gone_passes_the_containment_as_itself_and_counts_as_an_answer():
    finder = StubFinder("good", raises=LinkGone("every Gallery page for Q1 answered 404"))
    roster = SourceRoster.of(finders=[finder])

    with pytest.raises(LinkGone, match="answered 404"):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    reading = _reading(roster, "good")
    assert (reading.answered, reading.unasked, reading.faults) == (1, 0, 0)


@pytest.mark.parametrize("said", ["HTTP 429", "HTTP 429 for https://example.org/?key=secret"], ids=["clean", "scrubbed"])
@pytest.mark.parametrize("contained", [True, False], ids=["contained", "asked by the pool alone"])
def test_a_plugin_s_own_kind_of_failure_that_never_calls_the_interface_s_initializer_is_one_like_any_other(said, contained):
    class OwnFailure(ImageSearchFailure):
        def __init__(self, status: str) -> None:
            Exception.__init__(self, status)

    class Busy(StubFinder):
        def find_images(self, query):
            raise OwnFailure(said)

    busy = Busy("busy")
    finders = SourceRoster.of(finders=(busy,)).finders if contained else (busy,)

    with pytest.raises(SourcesNotAsked) as failure:
        ImageSourcePool(finders).find_images(ImageQuery(title="Anything"))

    assert (failure.value.sources, failure.value.retry_after) == (("busy",), None)


@pytest.mark.parametrize("said", ["HTTP 429", "HTTP 429 for https://example.org/?key=secret"], ids=["clean", "scrubbed"])
def test_how_long_a_finder_was_asked_to_wait_leaves_the_containment_with_its_words(said):
    class Busy(StubFinder):
        def find_images(self, query):
            raise ImageSearchFailure(said, retry_after=timedelta(minutes=7))

    roster = SourceRoster.of(finders=(Busy("busy"),))

    with pytest.raises(ImageSearchFailure) as failure:
        roster.finders[0].find_images(ImageQuery(title="Anything"))

    assert "secret" not in str(failure.value)
    assert failure.value.retry_after == timedelta(minutes=7)


def test_a_finder_s_link_gone_carrying_a_key_is_scrubbed_and_keeps_its_kind():
    finder = StubFinder("good", raises=LinkGone("https://gallery.example/q?key=SECRET answered 410"))
    roster = SourceRoster.of(finders=[finder])

    with pytest.raises(LinkGone) as raised:
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))

    assert "SECRET" not in str(raised.value)


@pytest.mark.parametrize(
    ("raises", "kind", "counted"),
    [
        (LinkGone("the page answered 410"), LinkGone, "answered"),
        (ImageSearchFailure("the museum is down"), ImageSearchFailure, "unasked"),
        pytest.param(KeyError("image_id"), PluginFaulted, "faults", marks=pytest.mark.plugin_fault_expected),
    ],
    ids=["link-gone", "unasked", "fault"],
)
def test_a_reader_s_answer_reaches_acquisition_as_its_own_kind(raises, kind, counted):
    roster = SourceRoster.of(readers={"good": (claims_example, StubReader(raises=raises))})
    reader = roster.route("https://example.org/works/1").reader

    with pytest.raises(ImageSearchFailure) as raised:
        reader.read("https://example.org/works/1")

    assert type(raised.value) is kind, "acquisition tells these three apart by kind alone"
    reading = _reading(roster, "good")
    assert {name: getattr(reading, name) for name in ("answered", "unasked", "faults")} == {
        name: int(name == counted) for name in ("answered", "unasked", "faults")
    }


@pytest.mark.plugin_fault_expected
def test_a_finder_s_fault_is_a_plugin_fault_which_the_pool_reads_as_could_not_be_asked():
    roster = SourceRoster.of(finders=[StubFinder("good", raises=KeyError("title")), StubFinder("other")])

    with pytest.raises(PluginFaulted):
        roster.finders[0].find_images(ImageQuery(title="Nighthawks"))
    answer = ImageSourcePool(roster.finders).find_images(ImageQuery(title="Nighthawks"))

    assert (answer.unreachable, answer.gone) == (("good",), ())


# -- the guide's tables, held to the code ---------------------------------------------

#: The plugin author's guide. Outside `arrt/`: the image's test stage must carry it
#: (`arrt/Dockerfile`), three levels above this file as every root file it carries is.
GUIDE = pathlib.Path(__file__).resolve().parents[3] / "docs" / "source-plugins.md"


def _table_after(text: str, header: str) -> list[list[str]]:
    """The rows of the Markdown table whose header line is `header`, each cell stripped."""
    lines = text.splitlines()
    start = lines.index(header)
    rows = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows


def test_the_guide_states_the_interface_version_this_arrt_provides():
    text = GUIDE.read_text(encoding="utf-8")

    stated = re.findall(r"`API_VERSION` is `\((\d+), (\d+)\)`", text)

    assert stated == [tuple(str(part) for part in API_VERSION)], "the guide's version is the code's, said once"


def test_the_guide_s_outcomes_table_is_the_queue_s_rules_and_the_coarse_status_beside_each():
    from arrt.library.acquisition.queue import RETRY_RULES
    from arrt.persistence.records import FetchOutcome

    rows = _table_after(GUIDE.read_text(encoding="utf-8"), "| Outcome | From | Coarse status | Asked again |")

    tabled = {outcome.strip("`"): (status.strip("`"), rule.strip("`")) for outcome, _from, status, rule in rows}
    assert tabled == {str(outcome): (str(outcome.fetch_status), str(RETRY_RULES[outcome])) for outcome in FetchOutcome}


# -- 1.10: a finder that lists a page's works ----------------------------------------


class ListingFinder(StubFinder):
    """A `StubFinder` with `list_works`, answering whatever `answer` makes of the call."""

    def __init__(self, provider: str, answer) -> None:
        super().__init__(provider)
        self._answer = answer
        self.asked: list[tuple[str, str]] = []

    def list_works(self, page: str, artist: str):
        self.asked.append((page, artist))
        return self._answer(page, artist)


def listed_image(provider: str, n: int) -> sources_interface.FoundImage:
    return sources_interface.FoundImage(
        url=f"https://example.org/works/{n}",
        provider=provider,
        source_class=sources_interface.SourceClass.CONTEMPORARY_WEB,
        acquisition_method=sources_interface.AcquisitionMethod.DIRECT_HTTP,
        title=f"Work {n}",
        artist="An Artist",
    )


def listing_roster(finder) -> SourceRoster:
    return SourceRoster.of(finders=[finder], readers={finder.provider: (claims_example, StubReader())}, now=lambda: MOMENT)


PAGE = "https://example.org/artists/an-artist/works/"


def test_the_plugin_that_claims_a_page_is_asked_what_it_lists_there():
    finder = ListingFinder("gallery", lambda page, artist: [listed_image("gallery", 1), listed_image("gallery", 2)])

    listed = listing_roster(finder).list_works(PAGE, "An Artist", at_most=24)

    assert finder.asked == [(PAGE, "An Artist")]
    assert [found.title for found in listed or ()] == ["Work 1", "Work 2"]


def test_a_page_no_plugin_claims_or_whose_finder_cannot_list_is_answered_none():
    """`None` is "nobody here can be asked", apart from an empty list, which is a plugin saying the page lists nothing."""
    finder = ListingFinder("gallery", lambda page, artist: [])

    assert listing_roster(finder).list_works("https://elsewhere.example.net/artists/x/", "An Artist", at_most=24) is None
    assert listing_roster(StubFinder("gallery")).list_works(PAGE, "An Artist", at_most=24) is None
    assert listing_roster(finder).list_works(PAGE, "An Artist", at_most=24) == ()


def test_a_listing_is_read_no_further_than_asked():
    """A plugin answering without end costs a bounded read, not the process."""
    pulled = []

    def endless(page, artist):
        n = 0
        while True:
            n += 1
            pulled.append(n)
            yield listed_image("gallery", n)

    listed = listing_roster(ListingFinder("gallery", endless)).list_works(PAGE, "An Artist", at_most=25)

    assert len(listed or ()) == 25
    assert len(pulled) <= 26


@pytest.mark.plugin_fault_expected
@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(lambda page, artist: [sources_interface.FoundPage(PAGE)], id="a-page"),
        pytest.param(lambda page, artist: [listed_image("another", 1)], id="another-plugin-s-image"),
        pytest.param(lambda page, artist: None, id="not-a-list"),
    ],
)
def test_a_listing_outside_the_interface_is_a_fault_and_could_not_be_asked(answer):
    roster = listing_roster(ListingFinder("gallery", answer))

    with pytest.raises(ImageSearchFailure):
        roster.list_works(PAGE, "An Artist", at_most=24)

    assert {r.name: r.faults for r in roster.observe()} == {"gallery": 1}


def test_a_plugin_s_own_failure_to_list_is_could_not_be_asked_and_no_fault():
    def down(page, artist):
        raise ImageSearchFailure("the gallery answered 503")

    roster = listing_roster(ListingFinder("gallery", down))

    with pytest.raises(ImageSearchFailure, match="503"):
        roster.list_works(PAGE, "An Artist", at_most=24)

    assert {r.name: (r.faults, r.unasked) for r in roster.observe()} == {"gallery": (0, 1)}
