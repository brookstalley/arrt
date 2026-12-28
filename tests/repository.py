"""What the guards that scan this repository share: its projects, and how CI runs pytest.

A project is a directory holding a `pyproject.toml` this checkout carries
(`checkout_files`), the root's own aside. Derived rather than listed, so a project that leaves the repository
leaves every scan with it, and a new one joins them without an edit.
"""

import functools
import os
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


@functools.cache
def checkout_files(root: pathlib.Path = ROOT) -> tuple[str, ...]:
    """Every file a commit of this checkout would carry: tracked, or untracked and not ignored, and on disk.

    **The one place the guards ask git which files this checkout holds.** Each guard
    that scans the repository's files reads this list, so the question is put once
    per process and not once per guard, and a runner that cannot reuse a guard's
    result for a read of this checkout's own git state has one site to name.

    Untracked files are listed because CI checks what is committed, and a file not
    yet staged is committed by the next `git add`: a guard that read the index alone
    passed here on a file CI then refused. Ignored files are not, by git's own
    rules, since no commit carries them. A tracked file deleted from the working tree
    is dropped, because the guards read each file they are given.

    `root` is for a test's own repository, which is read through `git_in`; this
    checkout is read as the machine configures git.
    """
    listing = ("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if root == ROOT:
        listed = subprocess.run(["git", *listing], cwd=ROOT, capture_output=True, check=True, text=True).stdout
    else:
        listed = git_in(root, *listing).stdout
    return tuple(name for name in listed.split("\0") if name and (root / name).exists())


def projects(root: pathlib.Path = ROOT) -> list[str]:
    """Each project's directory, relative to the repository root. Never empty: a scan over none checks nothing."""
    found = sorted(
        str(pathlib.PurePosixPath(name).parent)
        for name in checkout_files(root)
        if name.endswith("pyproject.toml") and name != "pyproject.toml"
    )
    assert found, "no project's pyproject.toml is in the checkout; a scan over the projects would cover nothing"
    return found


#: The variables that point git at a repository other than the one it was started in.
_POINTS_ELSEWHERE = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)


def git_in(repository: pathlib.Path, *arguments: str, check: bool = True) -> "subprocess.CompletedProcess[str]":
    """Run git in a repository a test made in a temporary directory, reading nothing of the machine.

    **The one way a test starts git on a repository of its own.** The child reads no
    system or global configuration, no system attributes and no ignore or attributes
    file under the user's configuration directory, and the instant every commit and tag
    it makes is dated is fixed, so what it does is the same on every machine and at
    every moment. Only the variables that name another repository are shed, not every
    `GIT_*`: that would shed the isolation with them. Never for this checkout, which
    is read as the machine configures git (`checkout_files`).
    """
    environment = {name: value for name, value in os.environ.items() if name not in _POINTS_ELSEWHERE}
    environment.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ATTR_NOSYSTEM": "1",
            "XDG_CONFIG_HOME": os.devnull,
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_AUTHOR_DATE": "@0 +0000",
            "GIT_COMMITTER_DATE": "@0 +0000",
        }
    )
    return subprocess.run(["git", *arguments], cwd=repository, env=environment, capture_output=True, check=check, text=True)


def projects_present() -> list[str]:
    """Each directory one level down that holds a `pyproject.toml`, read from the tree alone.

    For parametrising at collection. A git call there runs at import, outside any
    test, so the test runner counts it against every test in the process and
    reuses none of their results. The tree is what a runner is shipped, so this
    names every project it carries; a test that parametrises over it also checks,
    inside the test, that it covers `projects()`, since a project nested deeper or
    present here but ignored is where the two part.
    """
    return sorted(path.parent.name for path in ROOT.glob("*/pyproject.toml"))


#: `uv run`, anything uv itself takes, then `pytest`. **Whatever sits between is
#: the point.** Matching the literal `uv run pytest` skips every `uv run --group
#: <name> pytest …` in silence, and a suite that needs a group is the kind that
#: skips itself when the group is absent. A pattern spelling out which options may
#: appear skips the next option it does not know in the same silence, so nothing
#: between the two words is constrained.
#:
#: Each word stands alone, bounded by anything that is not a name or path
#: character. A word boundary alone stops inside `pytest-cov` or `./pytest`,
#: which an option's value may carry, and the line then splits at the wrong
#: word. A boundary of whitespace alone never sees a quoted `run:` value, which
#: YAML needs whenever it holds `: `. Shared by both scans of the workflows: the
#: scope guard and the CI-scope guard.
INVOCATION = re.compile(r"(?<![\w./-])uv run(?![\w./-]).*?(?<![\w./-])pytest(?![\w./-])")
