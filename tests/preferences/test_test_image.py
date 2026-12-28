"""The test image carries what the suites run: the Playwright the lockfile pins, and node.

`.devcontainer/Dockerfile` installs Chromium with a pinned Playwright, so the
browser suite on testament's runners has its browser before any tree arrives.
The suite then runs the Playwright `arrt/uv.lock` installs. Each Playwright
release drives one Chromium build, and a mismatch makes every browser test fail
to launch on the runners while passing on a machine that installed its own.

The image also copies in node, for the test modules that run the shipped
client's JavaScript under it. They skip without it, so an image without node
would read as covering them while they never ran. Which modules those are is
derived from their source here, never listed, and each must be one whose skip
`tests/test_ci_runs_no_unprovisioned_skip.py` declares provisioned for node.
"""

import ast
import functools
import importlib.util
import pathlib
import re
import tomllib

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_DOCKERFILE = _ROOT / ".devcontainer" / "Dockerfile"
_LOCK = _ROOT / "arrt" / "uv.lock"
#: Where the tests this image runs live: the curation plane's, the root's and the contract's.
_TEST_ROOTS = ("arrt/tests", "tests", "contract/tests")
#: How each image that runs the curation suite gets node: its binary, from the pinned node image.
_COPIES_NODE = "COPY --from=node /usr/local/bin/node /usr/local/bin/node"


def _image_playwright() -> str | None:
    found = re.search(r"^ARG PLAYWRIGHT_VERSION=(\S+)$", _DOCKERFILE.read_text(encoding="utf-8"), re.MULTILINE)
    return found.group(1) if found else None


def _locked_playwright() -> str | None:
    packages = tomllib.loads(_LOCK.read_text(encoding="utf-8")).get("package", [])
    return next((package["version"] for package in packages if package.get("name") == "playwright"), None)


def test_both_versions_are_found_where_they_are_declared():
    """Without this, a reworded ARG or a dropped browser group would leave the check below comparing two Nones."""
    assert _image_playwright(), "no `ARG PLAYWRIGHT_VERSION=` line in .devcontainer/Dockerfile"
    assert _locked_playwright(), "no playwright package in arrt/uv.lock"


def test_the_image_installs_the_playwright_the_lockfile_pins():
    assert _image_playwright() == _locked_playwright(), (
        f".devcontainer/Dockerfile installs Playwright {_image_playwright()}, and arrt/uv.lock pins "
        f"{_locked_playwright()}. Set the Dockerfile's ARG PLAYWRIGHT_VERSION to the locked one."
    )


def _runs_node(tree: ast.AST) -> bool:
    """Whether a module asks for node on the PATH (`shutil.which("node")`) or runs it (a command whose first word is "node")."""
    for found in ast.walk(tree):
        if isinstance(found, ast.Call) and found.args:
            called = found.func.attr if isinstance(found.func, ast.Attribute) else getattr(found.func, "id", None)
            if called == "which" and isinstance(found.args[0], ast.Constant) and found.args[0].value == "node":
                return True
        if isinstance(found, ast.List | ast.Tuple) and found.elts:
            first = found.elts[0]
            if isinstance(first, ast.Constant) and first.value == "node":
                return True
    return False


@functools.cache
def node_modules(root: pathlib.Path = _ROOT, test_roots: tuple[str, ...] = _TEST_ROOTS) -> set[str]:
    """Every test module under `test_roots` that runs node, as a path from `root`."""
    return {
        path.relative_to(root).as_posix()
        for test_root in test_roots
        for path in sorted((root / test_root).rglob("*.py"))
        if _runs_node(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
    }


def _provisioned_for_node() -> set[str]:
    """The files the CI skip guard declares provisioned for node: each whose reason begins with it."""
    guard = _ROOT / "tests" / "test_ci_runs_no_unprovisioned_skip.py"
    spec = importlib.util.spec_from_file_location("test_ci_runs_no_unprovisioned_skip", guard)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {path for path, (_, reason) in module.PROVISIONED.items() if reason.startswith("node")}


def test_every_module_that_runs_node_is_declared_provisioned_for_it_and_no_other_is():
    """A new module that runs node is found here by its source, and needs the skip guard's word that CI has node."""
    running = node_modules()
    declared = _provisioned_for_node()
    assert running, "no test module runs node, so the image need not carry it: drop it there and here"
    assert running == declared, (
        f"these test modules run node: {sorted(running)}; tests/test_ci_runs_no_unprovisioned_skip.py's PROVISIONED "
        f"says CI's runs have node for {sorted(declared)}: undeclared {sorted(running - declared)}, "
        f"stale {sorted(declared - running)}"
    )


@pytest.mark.parametrize("image", [".devcontainer/Dockerfile", "arrt/Dockerfile"])
def test_each_image_the_curation_suite_runs_in_copies_node_in(image):
    assert node_modules(), "no test module runs node, so this check would hold of nothing"
    assert _COPIES_NODE in (_ROOT / image).read_text(encoding="utf-8").splitlines(), f"{image} does not copy node in"


@pytest.mark.parametrize(
    ("source", "runs"),
    [
        ('import shutil\nok = shutil.which("node")\n', True),
        ('import subprocess\nsubprocess.run(["node", "--check", "x.js"])\n', True),
        ('from shutil import which\nwhich("node")\n', True),
        ('graph.add_node("node", step)\nnode = 1\n', False),
        ('subprocess.run(["uv", "run", "node"])\n', False),
    ],
    ids=["asks for it", "runs it", "asks by a bare name", "a graph's node", "node not the command"],
)
def test_a_module_is_found_by_what_its_source_does_with_node(tmp_path, source, runs):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_seeded.py").write_text(source, encoding="utf-8")
    assert node_modules(tmp_path, ("tests",)) == ({"tests/test_seeded.py"} if runs else set())
