"""Every stylesheet is loaded, closed, and reads only what something sets.

A rule left open does not fail to load: the browser reads every rule after it
as nested inside it, so a whole screen's styling silently stops applying while
everything else looks right. Concatenating two appended blocks at a merge is
the way it happens, so the check is structural and names the line. The other two
faults are as quiet: a file `index.html` does not link is a screen with no rules of
its own, and a custom property nobody sets makes its declaration nothing at all.
"""

import re
from pathlib import Path

import pytest
from stylesheets import served_at, stylesheets, without_comments

from arrt.http.pages import STATIC_DIR


@pytest.mark.parametrize("path", stylesheets(), ids=lambda path: path.name)
def test_every_rule_in_the_stylesheet_is_closed(path: Path):
    text = without_comments(path.read_text(encoding="utf-8"))
    open_blocks: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        for character in line:
            if character == "{":
                # Only an at-rule (@media, @supports) may hold another rule; these
                # stylesheets use no CSS nesting.
                assert all(
                    block.startswith("@") for block in open_blocks
                ), f"{path.name} line {number} opens a rule inside {open_blocks[-1]!r}, which was never closed"
                open_blocks.append(line.strip())
            elif character == "}":
                assert open_blocks, f"{path.name} line {number} closes a rule that was never opened"
                open_blocks.pop()
    assert not open_blocks, f"{path.name} ends with {open_blocks[-1]!r} still open"


def test_the_page_links_every_stylesheet_and_the_tokens_first():
    shell = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    linked = re.findall(r'<link rel="stylesheet" href="([^"]+)"', shell)
    shipped = [served_at(path) for path in stylesheets()]
    assert sorted(linked) == sorted(shipped), "index.html links one set of stylesheets and static/ holds another"
    assert linked[0] == "/static/app.css", "a screen's own rule is read after the shared one it refines"


def test_every_custom_property_a_rule_reads_is_set_somewhere():
    """In a stylesheet, or by a module: a room's inks and a tile's height are JavaScript's.

    A name nothing sets is a typo, and CSS answers a typo by dropping the whole
    declaration without a word.
    """
    css = "\n".join(without_comments(path.read_text(encoding="utf-8")) for path in stylesheets())
    modules = "\n".join(path.read_text(encoding="utf-8") for path in sorted(STATIC_DIR.rglob("*.js")))
    set_by_css = set(re.findall(r"(?<![\w-])(--[\w-]+)\s*:", css))
    set_by_modules = set(re.findall(r"(--[\w-]+)[\"'`:]", modules))
    read = set(re.findall(r"var\(\s*(--[\w-]+)", css))
    assert len(read) > 20, "no var() was parsed out of the stylesheets: this check would pass vacuously"
    unset = sorted(read - set_by_css - set_by_modules)
    assert not unset, f"read and never set: {unset}"
