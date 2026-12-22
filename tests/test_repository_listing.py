"""The file listing every guard scans holds what a commit of this checkout would carry.

The guards that scan the repository's files read one listing (`checkout_files`).
CI checks what is committed, and the next `git add` commits a file nobody staged
yet, so a listing of git's index alone let a guard pass here on a file CI then
refused. Each guard has its own test that plants its violation in an untracked
file; these hold the listing itself, in a repository the test makes.
"""

import pathlib

from repository import checkout_files, git_in, projects


def _repository(root: pathlib.Path) -> pathlib.Path:
    """A repository with one committed file, ignore rules for a directory and a suffix, and nothing else."""
    git_in(root, "init", "-q")
    (root / ".gitignore").write_text("scratch/\n*.log\n", encoding="utf-8")
    (root / "committed.txt").write_text("kept\n", encoding="utf-8")
    git_in(root, "add", ".gitignore", "committed.txt")
    git_in(root, "commit", "-q", "-m", "start")
    return root


def test_the_listing_holds_tracked_and_untracked_files_and_no_ignored_one(tmp_path: pathlib.Path):
    root = _repository(tmp_path)
    (root / "new").mkdir()
    (root / "new" / "unstaged.py").write_text("x = 1\n", encoding="utf-8")
    (root / "scratch").mkdir()
    (root / "scratch" / "in_an_ignored_directory.py").write_text("x = 1\n", encoding="utf-8")
    (root / "run.log").write_text("ignored by suffix\n", encoding="utf-8")

    listed = checkout_files(root)

    assert "committed.txt" in listed
    assert "new/unstaged.py" in listed, "an untracked file the next `git add` would commit is missing"
    assert "scratch/in_an_ignored_directory.py" not in listed
    assert "run.log" not in listed


def test_a_tracked_file_deleted_from_the_working_tree_is_not_listed(tmp_path: pathlib.Path):
    """The guards open every file they are given, so one the index still names but the disk does not is dropped."""
    root = _repository(tmp_path)
    (root / "committed.txt").unlink()

    assert "committed.txt" not in checkout_files(root)
    assert ".gitignore" in checkout_files(root)


def test_a_project_nobody_has_staged_is_a_project(tmp_path: pathlib.Path):
    """`projects()` reads the same listing, so a new project joins every scan before its first commit."""
    root = _repository(tmp_path)
    (root / "committed_project").mkdir()
    (root / "committed_project" / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    git_in(root, "add", "committed_project/pyproject.toml")
    git_in(root, "commit", "-q", "-m", "a project")
    (root / "new_project").mkdir()
    (root / "new_project" / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (root / "scratch" / "ignored_project").mkdir(parents=True)
    (root / "scratch" / "ignored_project" / "pyproject.toml").write_text("[project]\n", encoding="utf-8")

    assert projects(root) == ["committed_project", "new_project"]
