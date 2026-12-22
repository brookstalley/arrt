"""Every project, every CI job and the NAS image run one Python, built by one uv.

**Why this is a guard.** On 2026-11-08 GitHub moved `ubuntu-latest` from 24.04
to 26.04. The new image ships a system Python 3.14.4, and uv preferred it over
downloading its own build, so CI ran Ubuntu's SQLite where it had run uv's. One
curation test that drops a column from a real catalogue failed there and nowhere
else. Nothing in the repository had changed. The cure has three parts, and each
part is a copy that can drift on its own:

- **One version, exact to the patch.** The root `.python-version` is the pin. A
  project may carry its own copy only where something cannot see the root (the
  NAS image is built from `arrt/` alone), and that copy must say the same.
- **Only a Python uv installed.** Every `pyproject.toml` sets
  `python-preference = "only-managed"`, so no machine's own Python, and no
  machine's own SQLite, is ever picked up.
- **One uv.** The uv that resolves the pin is the uv the Dockerfile pins by
  image tag. Every `setup-uv` step in CI, in a workflow or a composite action,
  names that version. Each uv release knows its own list of Python builds, so
  another uv may resolve the same patch to another build, with another SQLite;
  an unpinned one moves with the action.
"""

import pathlib
import re
import tomllib

import yaml
from preferences.import_graph import imported_names
from repository import ROOT, checkout_files, git_in, projects

PIN = ROOT / ".python-version"
DOCKERFILE = ROOT / "arrt" / "Dockerfile"
GITHUB = ROOT / ".github"


def _ci_files() -> list[pathlib.Path]:
    """Every workflow and composite action, either extension: a step that pins nothing hides in the one not read."""
    found = [*GITHUB.glob("workflows/*.yml"), *GITHUB.glob("workflows/*.yaml"), *GITHUB.glob("actions/**/action.y*ml")]
    return sorted(found)


def _steps(document: dict) -> list[dict]:
    if "jobs" in document:
        return [step for job in document["jobs"].values() for step in job.get("steps", [])]
    return document.get("runs", {}).get("steps", [])


def _pin() -> str:
    return PIN.read_text(encoding="utf-8").strip()


def _dockerfile_uv() -> str:
    found = re.findall(r"^FROM ghcr\.io/astral-sh/uv:([^@\s]+)", DOCKERFILE.read_text(encoding="utf-8"), re.M)
    assert len(found) == 1, f"expected one uv image in {DOCKERFILE.name}, found {found}"
    return found[0]


def test_every_python_version_the_testament_manifest_names_is_the_pins():
    """`.testament.toml` names sites inside the project's own `.venv`, whose path carries the Python's minor version.

    Testament matches a site by its exact path, so after a bump to another minor version those
    declarations would match nothing and the causes they decline would come back as advice.
    """
    minor = ".".join(_pin().split(".")[:2])
    named = set(re.findall(r"/lib/python(\d+\.\d+)/", (ROOT / ".testament.toml").read_text(encoding="utf-8")))

    assert named, "the manifest names no site inside a virtualenv, so this guard holds nothing: remove it or restore them"
    assert named == {minor}, f".testament.toml names Python {sorted(named)} in a site path and the pin is {minor}"


def test_the_pin_names_one_exact_release():
    """`3.14` lets each machine take a different 3.14, which is the drift this file exists to stop."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", _pin()), f".python-version is {_pin()!r}, not an exact X.Y.Z"


def test_every_projects_own_pin_says_what_the_root_says():
    """A project without a copy inherits the root's; one with a copy must not disagree with it."""
    for project in projects():
        own = ROOT / project / ".python-version"
        if own.exists():
            assert own.read_text(encoding="utf-8").strip() == _pin(), f"{project}/.python-version disagrees with the root"


def test_every_pyproject_takes_only_a_python_uv_installed():
    for directory in [".", *projects()]:
        path = ROOT / directory / "pyproject.toml"
        settings = tomllib.loads(path.read_text(encoding="utf-8")).get("tool", {}).get("uv", {})
        assert settings.get("python-preference") == "only-managed", f"{path.relative_to(ROOT)} lets uv take a system Python"


def test_the_image_installs_the_pinned_python_and_names_no_version_of_its_own():
    """The image copies the pin in and installs from it. A version written on the line would be a second pin."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    installs = re.findall(r"^RUN uv python install(.*)$", text, re.M)
    assert installs == [""], f"the image should run a bare `uv python install`, found {installs}"
    before_the_install = text.split("RUN uv python install")[0]
    assert "COPY .python-version" in before_the_install, "the pin is not in the image when Python is installed"
    assert (ROOT / "arrt" / ".python-version").exists(), "the image is built from arrt/, which then holds no pin"


def test_every_ci_job_runs_the_uv_the_image_runs():
    steps = [
        (path.relative_to(ROOT), step)
        for path in _ci_files()
        for step in _steps(yaml.safe_load(path.read_text(encoding="utf-8")))
        if str(step.get("uses", "")).startswith("astral-sh/setup-uv")
    ]
    assert steps, "no setup-uv step was found, so nothing here was checked"
    for name, step in steps:
        pinned = (step.get("with") or {}).get("version")
        assert pinned == _dockerfile_uv(), f"a setup-uv step in {name} pins uv {pinned}, not the image's {_dockerfile_uv()}"


def test_every_image_in_the_tree_runs_the_uv_the_deploy_image_runs():
    """The testament pool's image (`.devcontainer/Dockerfile`) as well as the deploy image.

    Agents run the suites on the pool, so an image that kept an older uv after a
    bump would resolve a different Python there than here and in CI — the
    failure this file exists for, moved to where the tests run. Every Dockerfile
    in the checkout (`dockerfiles`), so the next image is held with no edit here.
    """
    listed = dockerfiles()
    images = [ROOT / name for name in listed]
    assert DOCKERFILE in images and len(images) >= 2, f"expected the deploy image and the pool's, found {listed}"
    for image in images:
        found = re.findall(r"^FROM ghcr\.io/astral-sh/uv:([^@\s]+)", image.read_text(encoding="utf-8"), re.M)
        assert found == [
            _dockerfile_uv()
        ], f"{image.relative_to(ROOT)} pins uv {found}, not the deploy image's {_dockerfile_uv()}"


def dockerfiles(root: pathlib.Path = ROOT) -> list[str]:
    """Each Dockerfile a commit of `root` would carry: tracked, or untracked and not ignored."""
    return [name for name in checkout_files(root) if name.endswith("Dockerfile")]


def test_an_image_nobody_has_staged_is_held_and_an_ignored_one_is_not(tmp_path: pathlib.Path):
    """CI reads the image once it is committed, so the check reads it before; an ignored one is never committed."""
    git_in(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("scratch/\n", encoding="utf-8")
    for directory in ("image", "scratch"):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")

    assert dockerfiles(tmp_path) == ["image/Dockerfile"]


def _floor(pyproject: pathlib.Path) -> tuple[int, ...]:
    """The lowest Python a project admits, from `requires-python`, which here is always one `>=` bound."""
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["requires-python"]
    assert declared.startswith(">="), f"{pyproject} requires {declared!r}; this reads only a `>=` bound"
    return tuple(int(part) for part in declared.removeprefix(">=").split("."))


def test_the_root_admits_no_python_older_than_the_server_it_parses():
    """The guards parse the server's source with the root's interpreter, which cannot read a newer grammar.

    `ast.parse` reads only its own interpreter's grammar and older ones, so a
    root that admits an older Python than the server fails on source the
    server's own suite reads fine. The server's formatter writes 3.14-only
    syntax by itself (`except A, B:`), so this is not hypothetical.
    """
    assert _floor(ROOT / "pyproject.toml") >= _floor(ROOT / "arrt" / "pyproject.toml")


def test_the_guards_read_syntax_only_the_servers_python_has(tmp_path: pathlib.Path):
    """A module in the unparenthesised `except` form black writes for py314 is read, not refused."""
    module = tmp_path / "planted.py"
    module.write_text("from arrt.library import facade\n\ntry:\n    pass\nexcept TypeError, ValueError:\n    pass\n")
    assert "arrt.library.facade" in set(imported_names(module))
