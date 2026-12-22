"""Where code and tests live: no code at the root, and every test sits in its plane's `tests/`.

Two preferences in `project-preferences.md` § Testing and § File organization,
which went two Norm Health sweeps with no mechanism. Both are structural, so both
get a test rather than a reviewer's memory.
"""

import pathlib

from repository import checkout_files, git_in, projects

_REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]

#: The root holds no modules. Code goes in a plane package or a plane's `tools/`;
#: the root is the governance suite, its CI scripts and tool configuration.
_ROOT_MODULES: frozenset[str] = frozenset()


def _test_trees(root: pathlib.Path) -> tuple[str, ...]:
    """Each project's test tree and the root's, derived from the projects present.

    `testpaths = ["tests"]` in every `pyproject.toml` means a `test_*.py` anywhere
    else is never collected, so it would look like a test and guard nothing.
    Asked inside the test, because `projects()` calls git, and a call at import
    counts against every test in the process.
    """
    return ("tests/", *(f"{project}/tests/" for project in projects(root)))


def _the_listing_is_not_vacuous() -> None:
    assert len(checkout_files()) > 100, "the file listing returned almost nothing; the check would be vacuous"


def new_root_modules(root: pathlib.Path = _REPOSITORY_ROOT) -> list[str]:
    """Each module at the root of `root`'s checkout that `_ROOT_MODULES` does not hold."""
    return sorted({name for name in checkout_files(root) if "/" not in name and name.endswith(".py")} - _ROOT_MODULES)


def misplaced_test_modules(root: pathlib.Path = _REPOSITORY_ROOT) -> list[str]:
    """Each `test_*.py` in `root`'s checkout outside every plane's `tests/`."""
    test_trees = _test_trees(root)
    return [
        name
        for name in checkout_files(root)
        if pathlib.PurePosixPath(name).name.startswith("test_") and name.endswith(".py") and not name.startswith(test_trees)
    ]


def test_nothing_new_is_added_at_the_root():
    _the_listing_is_not_vacuous()
    present = new_root_modules()

    assert (
        not present
    ), f"new modules at the repository root: {present}. New code goes in a project's package (its src/) or its tools/."


def test_every_test_module_lives_in_its_planes_test_tree():
    _the_listing_is_not_vacuous()
    misplaced = misplaced_test_modules()

    assert not misplaced, f"test modules outside a plane's tests/, which pytest never collects: {misplaced}"


def test_each_check_reads_a_file_nobody_has_staged_and_no_file_git_ignores(tmp_path: pathlib.Path):
    """CI reads the files once they are committed, so the checks read them before; an ignored file is never committed."""
    git_in(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("scratch/\n/ignored_*.py\n", encoding="utf-8")
    (tmp_path / "plane" / "src").mkdir(parents=True)
    (tmp_path / "plane" / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    git_in(tmp_path, "add", ".gitignore", "plane/pyproject.toml")
    (tmp_path / "unstaged.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "ignored_module.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "plane" / "src" / "test_unstaged.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "plane" / "scratch").mkdir()
    (tmp_path / "plane" / "scratch" / "test_ignored.py").write_text("x = 1\n", encoding="utf-8")

    assert new_root_modules(tmp_path) == ["unstaged.py"]
    assert misplaced_test_modules(tmp_path) == ["plane/src/test_unstaged.py"]
