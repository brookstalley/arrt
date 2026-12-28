"""Every lint waiver says why, in one form, in every plane.

A per-line `noqa` is how this repository records a deliberate exception to a rule
it otherwise holds everywhere (the owner's 2026-10-05 ruling to select every rule
ruff has). A waiver without its reason is an exception nobody can audit: it reads
the same whether it was argued for or copied from the line above. The form is the
one the logging row in `project-preferences.md` specifies, `# noqa: CODES --
reason`, or a `noqa` paired with a prawduct pragma, which carries its own reason.

Comments are found with the tokenizer, so a docstring that mentions `# noqa` is
prose and not a waiver.
"""

import io
import pathlib
import re
import tokenize

from repository import checkout_files, git_in

_REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]

_REASONED = re.compile(r"# noqa: [A-Z]+[0-9]+(?:, [A-Z]+[0-9]+)*(?: -- \S|  # prawduct:allow \S+ -- \S)")


def _python_files(root: pathlib.Path = _REPOSITORY_ROOT) -> list[pathlib.Path]:
    return [root / name for name in checkout_files(root) if name.endswith(".py")]


def waivers_without_reason(root: pathlib.Path = _REPOSITORY_ROOT) -> list[str]:
    """`path:line` for every unreasoned waiver in the Python files a commit of `root` would carry."""
    return [
        f"{path.relative_to(root)}:{line}"
        for path in _python_files(root)
        for line in unreasoned_waivers(path.read_text(encoding="utf-8"))
    ]


def unreasoned_waivers(source: str) -> list[int]:
    """The line numbers of every `noqa` comment not in the reasoned form."""
    found = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and "noqa" in token.string and not _REASONED.search(token.string):
            found.append(token.start[0])
    return found


def test_every_waiver_says_why():
    assert len(_python_files()) > 100, "the file listing found almost no Python; the check would be vacuous"
    offenders = waivers_without_reason()

    assert not offenders, "waivers without a reason (`# noqa: CODE -- why`):\n" + "\n".join(offenders)


def test_the_check_knows_a_reason_from_its_absence():
    assert unreasoned_waivers("x = 1  # noqa: E501\n") == [1]
    assert unreasoned_waivers("x = 1  # noqa: E501 - single dash\n") == [1]
    assert unreasoned_waivers("x = 1  # noqa\n") == [1]
    assert unreasoned_waivers("x = 1  # noqa: E501 -- the URL cannot wrap\n") == []
    assert unreasoned_waivers("x = 1  # noqa: BLE001, S110 -- both\n") == []
    assert (
        unreasoned_waivers(
            "try:\n    pass\nexcept Exception:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- why\n    pass\n"
        )
        == []
    )
    assert unreasoned_waivers('"""Mentions # noqa in prose."""\n') == []


def test_a_waiver_in_a_file_nobody_has_staged_is_read(tmp_path: pathlib.Path):
    """CI reads the file once it is committed, so the check reads it before; a file git ignores is never committed."""
    git_in(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("scratch/\n", encoding="utf-8")
    (tmp_path / "scratch").mkdir()
    (tmp_path / "unstaged.py").write_text("x = 1  # noqa: E501\n", encoding="utf-8")
    (tmp_path / "scratch" / "ignored.py").write_text("x = 1  # noqa: E501\n", encoding="utf-8")

    assert waivers_without_reason(tmp_path) == ["unstaged.py:1"]
