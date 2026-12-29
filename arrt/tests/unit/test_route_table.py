"""The JSON routes' registration order and shape: what FastAPI matches, by what name, answering with what.

FastAPI tries routes in the order they were registered, and the routes are declared in
one module per resource (`arrt.http.routes`) and assembled in `arrt.http.api`. Splitting a router across
files is a move that can silently reorder it, change a handler's name (which is its
operation id) or drop a response model, and every one of those still answers requests.
This table is what the router answered with when it was one file; a route added,
removed or moved is a line changed here, in the same commit.
"""

import ast
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI

from arrt.http import api, routes

#: (method, path, handler name, response model) in registration order. A handler that
#: answers with a file or a stream names no model.
RECORDED: tuple[tuple[str, str, str, str | None], ...] = (
    ("GET", "/api/works", "list_works", "WorkPageOut"),
    ("POST", "/api/works/archive", "archive_works", "ArchivedWorksOut"),
    ("GET", "/api/works/{artwork_id}", "get_work", "WorkDetailOut"),
    ("POST", "/api/works/{artwork_id}/acquisition/retry", "retry_acquisition", "AcquisitionStateOut"),
    ("GET", "/api/better-scans", "list_better_scans", "BetterScansListOut"),
    ("GET", "/api/works/{artwork_id}/better-scans", "get_better_scans", "BetterScansOut"),
    ("POST", "/api/works/{artwork_id}/better-scans", "look_for_better_scans", "BetterScansOut"),
    ("POST", "/api/works/{artwork_id}/better-scans/{key}", "take_better_scan", "BetterScansOut"),
    ("GET", "/api/works/{artwork_id}/better-scans/{key}/picture", "get_better_scan_picture", None),
    ("POST", "/api/works/{artwork_id}/earlier-image", "use_earlier_image", "BetterScansOut"),
    ("GET", "/api/acquisitions", "list_acquisitions", "AcquisitionQueueOut"),
    ("GET", "/api/acquisitions/causes", "list_failure_causes", "FailureCausesOut"),
    ("GET", "/api/acquisitions/causes/works", "list_cause_works", "CauseWorksOut"),
    ("POST", "/api/acquisitions/causes/retry", "retry_failure_cause", "RetryCauseOut"),
    ("POST", "/api/works/{artwork_id}/wikidata", "set_work_identity", "WorkDetailOut"),
    ("GET", "/api/artists", "list_artists", "ArtistListOut"),
    ("GET", "/api/artists/{artist_id}", "get_artist", "HeldArtistOut"),
    ("GET", "/api/artists/{artist_id}/registry", "get_artist_registry", "ArtistRegistryOut"),
    ("GET", "/api/registry/artists/{qid}", "get_registry_artist", "ArtistRegistryOut"),
    ("GET", "/api/registry/search", "search_registry", "RegistrySearchOut"),
    ("GET", "/api/registry/artists/{qid}/similar", "get_similar_artists", "SimilarArtistsOut"),
    ("GET", "/api/registry/works/{qid}", "get_registry_work", "RegistryWorkPageOut"),
    ("GET", "/api/registry/works/{qid}/mat", "get_registry_work_mat", "RegistryWorkMatOut"),
    ("GET", "/api/registry/works/{qid}/look", "get_registry_work_look", "LookOut"),
    ("GET", "/api/registry/works/{qid}/look/pictures/{key}", "get_registry_work_look_picture", None),
    ("GET", "/api/topics", "list_topics", "TopicsOut"),
    ("GET", "/api/registry/topics", "search_topics", "TopicSearchOut"),
    ("GET", "/api/topics/{qid}", "get_topic", "TopicPageOut"),
    ("GET", "/api/topics/{qid}/registry", "get_topic_registry", "TopicRegistryOut"),
    ("GET", "/api/topics/{qid}/works", "get_topic_works", None),
    ("GET", "/api/topics/{qid}/artists", "get_topic_artists", "TopicArtistsOut"),
    ("POST", "/api/artists/{artist_id}/wikidata", "set_artist_identity", "ArtistOut"),
    ("POST", "/api/works/{artwork_id}/archive", "archive_work", "WorkDetailOut"),
    ("POST", "/api/works/{artwork_id}/restore", "restore_work", "WorkDetailOut"),
    ("GET", "/api/themes", "list_themes", "ThemeListOut"),
    ("GET", "/api/themes/{theme_id}", "get_theme", "ThemeDetailOut"),
    ("POST", "/api/themes", "create_theme", "ThemeOut"),
    ("POST", "/api/themes/{theme_id}", "edit_theme", "ThemeOut"),
    ("DELETE", "/api/themes/{theme_id}", "delete_theme", "ThemeListOut"),
    ("POST", "/api/themes/{theme_id}/default", "make_default_theme", "ThemeListOut"),
    ("POST", "/api/themes/{theme_id}/works", "add_to_theme", "ThemeDetailOut"),
    ("POST", "/api/themes/{theme_id}/works/bulk", "add_selection_to_theme", "ThemeAdditionOut"),
    ("POST", "/api/themes/{theme_id}/works/remove", "remove_selection_from_theme", "ThemeRemovalOut"),
    ("DELETE", "/api/themes/{theme_id}/works/{artwork_id}", "remove_from_theme", "ThemeDetailOut"),
    ("POST", "/api/themes/{theme_id}/works/{artwork_id}/position", "move_in_theme", "ThemeDetailOut"),
    ("POST", "/api/themes/{theme_id}/activate", "activate_theme", "ManifestOut"),
    ("GET", "/api/walls", "list_walls", "WallListOut"),
    ("POST", "/api/walls", "create_wall", "WallOut"),
    ("POST", "/api/walls/{wall_id}", "rename_wall", "WallOut"),
    ("DELETE", "/api/walls/{wall_id}", "delete_wall", "WallListOut"),
    ("POST", "/api/walls/{wall_id}/client", "assign_wall", "WallAssignmentOut"),
    ("POST", "/api/walls/{wall_id}/display", "assign_display", "WallAssignmentOut"),
    ("GET", "/api/works/{artwork_id}/mat", "get_work_mat", "WorkMatOut"),
    ("POST", "/api/works/{artwork_id}/mat", "set_work_mat", "WorkMatOut"),
    ("PUT", "/api/walls/{wall_id}/mat", "set_mat_mode", "WallOut"),
    ("PUT", "/api/walls/{wall_id}/playback", "set_playback", "WallOut"),
    ("PUT", "/api/walls/{wall_id}/dark-hours", "set_dark_hours", "WallOut"),
    ("POST", "/api/walls/{wall_id}/labels", "add_label", "LabelAssignmentOut"),
    ("DELETE", "/api/walls/{wall_id}/labels/{label_id}", "remove_label", "WallOut"),
    ("DELETE", "/api/walls/{wall_id}/client", "unassign_wall", "WallOut"),
    ("DELETE", "/api/walls/{wall_id}/theme", "clear_wall", "WallOut"),
    ("POST", "/api/walls/{wall_id}/selection", "hang_selection", "ManifestOut"),
    ("POST", "/api/walls/{wall_id}/not-again", "not_this_one_again", "NotAgainOut"),
    ("GET", "/api/exclusions", "list_exclusions", "ExcludedWorkListOut"),
    ("DELETE", "/api/exclusions/{artwork_id}", "allow_again", "ExcludedWorkListOut"),
    ("GET", "/api/works/{artwork_id}/placements", "work_placements", "WorkPlacementsOut"),
    ("GET", "/api/history", "list_history", "HistoryPageOut"),
    ("GET", "/api/clients", "list_clients", "ClientListOut"),
    ("POST", "/api/clients", "add_client", "ClientOut"),
    ("POST", "/api/clients/{client_id}", "rename_client", "ClientOut"),
    ("DELETE", "/api/clients/{client_id}", "remove_client", "ClientListOut"),
    ("POST", "/api/clients/{client_id}/token", "issue_client_token", "ClientTokenOut"),
    ("POST", "/api/walls/{wall_id}/next", "step_wall", "NextOut"),
    ("GET", "/api/scenes/live", "get_scenes", "ScenesOut"),
    ("POST", "/api/scenes", "draft_scene", "SceneOut"),
    ("PUT", "/api/scenes/{scene_id}/pins/{wall_id}", "pin_scene", "SceneOut"),
    ("DELETE", "/api/scenes/{scene_id}/pins/{wall_id}", "unpin_scene", "SceneOut"),
    ("POST", "/api/scenes/{scene_id}/apply", "apply_scene", "SceneOut"),
    ("POST", "/api/scenes/{scene_id}/release", "release_scene", "SceneOut"),
    ("DELETE", "/api/scenes/{scene_id}", "discard_scene", "ScenesOut"),
    ("GET", "/api/manifest", "get_manifest", "ManifestOut"),
    ("GET", "/api/health", "get_health", "HealthOut"),
    ("GET", "/api/sources", "get_sources", "SourcesOut"),
    ("GET", "/api/sources/yields", "get_source_yields", "SourceYieldsOut"),
    ("GET", "/api/estimate", "get_estimate", "EstimateOut"),
    ("GET", "/api/budget", "get_budget", "BudgetOut"),
    ("POST", "/api/runs", "start_run", "RunOut"),
    ("POST", "/api/gets", "start_get", "GetOut"),
    ("GET", "/api/runs", "list_runs", "RunListOut"),
    ("GET", "/api/runs/{run_id}", "get_run", "RunViewOut"),
    ("POST", "/api/runs/{run_id}/approve", "approve_run", "RunViewOut"),
    ("POST", "/api/runs/{run_id}/decline", "decline_run", "RunViewOut"),
    ("POST", "/api/runs/{run_id}/cancel", "cancel_run", "RunViewOut"),
    ("GET", "/api/spend", "get_spend_history", "SpendHistoryOut"),
    ("GET", "/api/runs/{run_id}/spend", "get_run_spend", "SpendOut"),
    ("POST", "/api/runs/resolve", "start_resolve_run", "RunOut"),
    ("GET", "/api/runs/{run_id}/candidates", "list_candidates", "CandidatePageOut"),
    ("GET", "/api/candidates/{work_id}", "get_candidate", "CandidateCardOut"),
    ("GET", "/api/candidates/{work_id}/images", "list_candidate_images", "InstanceListingOut"),
    ("POST", "/api/candidates/{work_id}/verdict", "set_verdict", "VerdictOut"),
    ("POST", "/api/candidates/{work_id}/want", "want_candidate", "CandidateWorkOut"),
    ("GET", "/api/wanted", "list_wanted", "WantedListingOut"),
    ("GET", "/api/sightings/hosts", "sighting_hosts", "SightingHostsOut"),
    ("GET", "/api/candidates/{work_id}/wikidata-matches", "wikidata_matches", "WorkMatchesOut"),
    ("PUT", "/api/candidates/{work_id}/wikidata-item", "pick_wikidata_item", "CandidateWorkOut"),
    ("POST", "/api/candidate-images/{image_id}/select", "select_candidate_image", "SelectedImageOut"),
    ("POST", "/api/candidate-images/{image_id}/reject", "reject_candidate_image", "CandidateWorkOut"),
    ("GET", "/api/candidate-images/{image_id}/preview", "get_candidate_preview", None),
    ("GET", "/api/works/{artwork_id}/thumbnail", "get_thumbnail", None),
    ("GET", "/api/works/{artwork_id}/wall-preview", "get_wall_preview", None),
    ("GET", "/api/affinities", "list_affinities", "AffinityListOut"),
    ("POST", "/api/affinities", "set_affinity", "AffinityOut"),
    ("DELETE", "/api/affinities/{affinity_id}", "delete_affinity", "AffinityOut"),
    ("GET", "/api/settings", "list_settings", "SettingListOut"),
    ("POST", "/api/settings/{key}", "set_setting", "SettingOut"),
    ("GET", "/api/unattended", "unattended_standing", "UnattendedOut"),
    ("GET", "/api/watches", "list_watches", "WatchListOut"),
    ("GET", "/api/watches/{watch_id}", "get_watch", "WatchOut"),
    ("POST", "/api/watches", "create_watch", "WatchOut"),
    ("POST", "/api/watches/{watch_id}", "update_watch", "WatchOut"),
    ("DELETE", "/api/watches/{watch_id}", "delete_watch", "WatchOut"),
    ("POST", "/api/works/{artwork_id}/commentary", "set_work_commentary", "WorkDetailOut"),
    ("GET", "/api/works/{artwork_id}/mat/candidates/estimate", "estimate_mat_candidates", "MatCandidatesEstimateOut"),
    ("POST", "/api/works/{artwork_id}/mat/candidates", "offer_mat_candidates", "MatCandidatesOut"),
    ("GET", "/api/system/about", "get_about", "AboutOut"),
    ("GET", "/api/system/logs", "get_logs", "LogsOut"),
    ("GET", "/api/system/tasks", "get_tasks", "TasksOut"),
    ("PUT", "/api/works/{artwork_id}/note", "set_work_note", "WorkDetailOut"),
    ("GET", "/api/works/{artwork_id}/picture", "get_picture", None),
    ("GET", "/api/search", "search_held", "HeldSearchOut"),
    ("GET", "/api/works/{artwork_id}/related", "get_related_works", "RelatedOut"),
    ("GET", "/api/works/{artwork_id}/life", "get_work_life", "WorkLifeOut"),
    ("GET", "/api/today", "get_today", "TodayOut"),
    ("GET", "/api/today/finds", "get_today_finds", "TodayFindsOut"),
    ("GET", "/api/works/{artwork_id}/beyond", "get_beyond_work", "BeyondOut"),
    ("GET", "/api/registry/works/{qid}/beyond", "get_beyond_registry_work", "BeyondOut"),
)


def _table(router: Any) -> list[tuple[str, str, str, str | None]]:
    return [
        (
            ", ".join(sorted(route.methods)),
            route.path,
            route.name,
            route.response_model.__name__ if isinstance(route.response_model, type) else None,
        )
        for route in router.routes
    ]


def _first_difference(found: list[tuple[str, str, str, str | None]]) -> str:
    for place, (want, got) in enumerate(zip(RECORDED, found, strict=False)):
        if want != got:
            return f"at place {place} the table has {want} and the router has {got}"
    return f"the table has {len(RECORDED)} routes and the router has {len(found)}"


def test_the_router_registers_the_recorded_routes_in_the_recorded_order():
    found = _table(api.router)

    assert found == list(RECORDED), _first_difference(found)


def test_the_openapi_document_describes_each_recorded_route_once_with_its_model():
    app = FastAPI()
    app.include_router(api.router)
    paths = app.openapi()["paths"]

    described = [(method.upper(), path) for path, operations in paths.items() for method in operations]
    assert sorted(described) == sorted(
        (method, path) for method, path, _, _ in RECORDED
    ), "a route is missing from, or extra in, the document"
    operation_ids = [operation["operationId"] for operations in paths.values() for operation in operations.values()]
    assert len(set(operation_ids)) == len(operation_ids), "two operations share an id"
    for method, path, name, model in RECORDED:
        operation = paths[path][method.lower()]
        assert operation["operationId"].startswith(name + "_"), f"{method} {path} is no longer the handler {name}"
        if model is not None:
            schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
            assert schema["$ref"].endswith("/" + model), f"{method} {path} answers with something other than {model}"


def test_a_route_is_registered_only_from_a_resource_module():
    for route in api.router.routes:
        assert route.endpoint.__module__.startswith("arrt.http.routes."), f"{route.name} is defined outside the resource modules"


def test_the_router_keeps_the_prefix_the_application_reads():
    assert api.router.prefix == "/api"
    assert all(route.path.startswith("/api/") for route in api.router.routes)


def test_a_route_with_no_place_in_the_registration_order_refuses_the_start(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(api, "_REGISTRATION_ORDER", tuple(name for name in api._REGISTRATION_ORDER if name != "get_run"))

    with pytest.raises(RuntimeError, match="get_run"):
        api._assembled()


def test_a_place_in_the_registration_order_with_no_route_refuses_the_start(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(api, "_REGISTRATION_ORDER", (*api._REGISTRATION_ORDER, "a_route_nobody_wrote"))

    with pytest.raises(RuntimeError, match="a_route_nobody_wrote"):
        api._assembled()


def test_a_route_placed_twice_in_the_registration_order_refuses_the_start(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(api, "_REGISTRATION_ORDER", (*api._REGISTRATION_ORDER, "get_run"))

    with pytest.raises(RuntimeError, match="twice"):
        api._assembled()


def test_two_resource_modules_naming_a_route_alike_refuse_the_start(monkeypatch: pytest.MonkeyPatch):
    twin = APIRouter()
    twin.add_api_route("/api/another", lambda: None, name="get_run")
    monkeypatch.setattr(api, "_RESOURCES", (*api._RESOURCES, SimpleNamespace(router=twin)))

    with pytest.raises(RuntimeError, match="get_run"):
        api._assembled()


#: The modules every resource module may import from: what two resources share, and what every one needs.
SHARED = frozenset({"arrt.http.routes.common", "arrt.http.routes.shapes"})
ROUTES = "arrt.http.routes"
API = "arrt.http.api"


def _absolute(module: str, node: ast.ImportFrom) -> str:
    """The module an import names, a relative one resolved against the package of `module`."""
    if node.level == 0:
        return node.module or ""
    base = module.split(".")[: -node.level]
    return ".".join([*base, *([node.module] if node.module else [])])


class _Crossings(ast.NodeVisitor):
    """What one module's imports reach in the route modules that it should not."""

    def __init__(self, module: str) -> None:
        self.module = module
        self.is_resource = module.startswith(ROUTES + ".") and module not in SHARED
        self.modules_bound: set[str] = set()
        self.found: list[str] = []

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        source = _absolute(self.module, node)
        if source != ROUTES and not source.startswith(ROUTES + "."):
            return
        for alias in node.names:
            if alias.name.startswith("_"):
                self.found.append(f"{self.module} imports the private name {alias.name} from {source}")
            if self.module == API and (alias.asname or "").startswith("_"):
                self.found.append(f"{self.module} binds {source}.{alias.name} under the private name {alias.asname}")
            if source == ROUTES:
                self.modules_bound.add(alias.asname or alias.name)
            self._sibling(source if source != ROUTES else f"{ROUTES}.{alias.name}")

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name.startswith(ROUTES + "."):
                self.modules_bound.add(alias.asname or alias.name)
                self._sibling(alias.name)

    def visit_Assign(self, node: ast.Assign) -> None:
        exported = [target for target in node.targets if isinstance(target, ast.Name) and target.id == "__all__"]
        if self.module == API and exported and isinstance(node.value, ast.List | ast.Tuple):
            self.found.extend(
                f"{self.module} exports the private name {element.value}"
                for element in node.value.elts
                if isinstance(element, ast.Constant) and str(element.value).startswith("_")
            )

    def _sibling(self, named: str) -> None:
        if self.is_resource and named not in SHARED and named != self.module:
            self.found.append(f"{self.module} imports from the sibling resource {named}")

    def read_through_modules(self, tree: ast.AST) -> None:
        """A private name read off a route module bound whole: `walls._wall`, as an import of `_wall` would be."""
        self.found.extend(
            f"{self.module} reads the private name {ast.unparse(node.value)}.{node.attr}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and ast.unparse(node.value) in self.modules_bound and node.attr.startswith("_")
        )


def _crossings(sources: Mapping[str, str]) -> list[str]:
    """Every import by which one route module, or `api`, reaches another's private name, or a resource its sibling.

    `sources` maps a module's dotted name to its text. The name checked is the
    name imported, never the alias it is bound to, so `_x as y` is refused and
    `x as _x` is not; `api` binds nothing under a private alias, since what it
    binds is what a test would read through it, and its `__all__` names nothing
    private.
    """
    found: list[str] = []
    for module, text in sorted(sources.items()):
        tree = ast.parse(text)
        crossings = _Crossings(module)
        crossings.visit(tree)
        crossings.read_through_modules(tree)
        found.extend(crossings.found)
    return found


def _route_sources() -> dict[str, str]:
    package = Path(routes.__file__).parent
    found = {f"{ROUTES}.{path.stem}": path.read_text() for path in sorted(package.glob("*.py")) if path.stem != "__init__"}
    found[API] = Path(api.__file__).read_text()
    return found


def test_no_route_module_imports_another_modules_private_name():
    """What two route modules share is public where it lives (`shapes`, `common`), and `api` re-exports nothing private.

    A private name imported across modules is a helper that moved with the first
    handler that used it and is now another resource's internals: the next edit to
    it, made for its own resource, changes a sibling's answer with nothing to say so.
    """
    sources = _route_sources()

    # Every resource module the application assembles is read, so a module this misses cannot pass by being absent.
    assert {resource.__name__ for resource in api._RESOURCES} | SHARED | {API} <= set(sources)
    crossings = _crossings(sources)
    assert not crossings, "\n".join(crossings)


@pytest.mark.parametrize(
    ("module", "text", "refused"),
    [
        ("arrt.http.routes.health", "from arrt.http.routes.shapes import _instant\n", "private name _instant"),
        ("arrt.http.routes.health", "from arrt.http.routes.common import _services as services\n", "private name _services"),
        ("arrt.http.routes.health", "from .shapes import _instant\n", "private name _instant from arrt.http.routes.shapes"),
        ("arrt.http.routes.health", "from arrt.http.routes.walls import wall_wait\n", "sibling resource arrt.http.routes.walls"),
        ("arrt.http.routes.health", "from arrt.http.routes import walls\n", "sibling resource arrt.http.routes.walls"),
        ("arrt.http.routes.health", "import arrt.http.routes.walls\n", "sibling resource arrt.http.routes.walls"),
        ("arrt.http.routes.health", "def f():\n    from arrt.http.routes.shapes import _set_by\n", "private name _set_by"),
        ("arrt.http.routes.health", "import arrt.http.routes.shapes\narrt.http.routes.shapes._set_by(None)\n", "shapes._set_by"),
        (
            "arrt.http.api",
            "from arrt.http.routes import walls\nwalls._wall_wait(None)\n",
            "reads the private name walls._wall_wait",
        ),
        ("arrt.http.api", "from arrt.http.routes.walls import _wall\n", "private name _wall"),
        ("arrt.http.api", "from arrt.http.routes.shapes import work_out as _work\n", "under the private name _work"),
        ("arrt.http.api", '__all__ = ["router", "_health"]\n', "exports the private name _health"),
    ],
)
def test_a_private_name_crossing_route_modules_is_refused_by_name(module: str, text: str, refused: str):
    found = _crossings({module: text})

    assert len(found) == 1, found
    assert refused in found[0]


@pytest.mark.parametrize(
    ("module", "text"),
    [
        ("arrt.http.routes.health", "from arrt.http.routes.shapes import instant_out as _instant\n"),
        ("arrt.http.routes.health", "from arrt.http.routes.common import API_PREFIX\n"),
        ("arrt.http.routes.shapes", "from arrt.http.models import WorkOut\n"),
        ("arrt.http.api", "from arrt.http.routes import walls\nwalls.router\n"),
        ("arrt.http.api", '__all__ = ["router"]\n'),
    ],
)
def test_a_public_name_or_a_private_alias_in_a_resource_module_is_not_a_crossing(module: str, text: str):
    assert _crossings({module: text}) == []
