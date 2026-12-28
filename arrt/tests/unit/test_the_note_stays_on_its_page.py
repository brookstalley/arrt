"""The private note is read and written by a work's own page, and by nothing else in the client.

The server keeps it off every wall, label and model (`security-model.md` § The private
note); this holds the browser to the same, since a second screen that drew `detail.note`
would show it to whoever is standing at that screen.
"""

import re
from pathlib import Path

import arrt.http

STATIC = Path(arrt.http.__file__).parent / "static"
#: The note's route, its field on the dossier, and the module that draws it.
NOTE = re.compile(r"/note[`\"'?]|note_updated_at|\bnoteField\b|detail\.note\b|arrt\.note\.")


def _who(sources: dict[str, str]) -> set[str]:
    return {name for name, text in sources.items() if NOTE.search(text)}


def test_only_the_works_page_touches_the_note() -> None:
    sources = {str(path.relative_to(STATIC)): path.read_text(encoding="utf-8") for path in STATIC.rglob("*.js")}

    assert _who(sources) == {"core/note.js", "screens/work.js"}


def test_a_second_reader_is_caught() -> None:
    assert _who({"screens/today.js": "api(`${path}/note`)", "core/label.js": "detail.note", "core/hang.js": "noteworthy"}) == {
        "screens/today.js",
        "core/label.js",
    }
