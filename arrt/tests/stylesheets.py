"""The client's stylesheets, as the page loads them.

`app.css` holds the tokens and the shared rules, and `styles/` one file for the
frame, one for the shared pieces and one for each front screen. Every check that
reads the CSS reads it through here: a check pointed at `app.css` alone would stay
green over a fault in any of the others.
"""

import re
from pathlib import Path

from arrt.http.pages import STATIC_DIR

#: Where the tokens are declared, and the only file that may.
TOKENS = STATIC_DIR / "app.css"


def stylesheets() -> list[Path]:
    """Every stylesheet the client ships, read from the directory so a new one is never missed."""
    return [TOKENS, *sorted(path for path in STATIC_DIR.rglob("*.css") if path != TOKENS)]


def served_at(path: Path) -> str:
    """The address a stylesheet, or any client file, is served at."""
    return f"/static/{path.relative_to(STATIC_DIR).as_posix()}"


def without_comments(css: str) -> str:
    """Comments blanked to their newlines, so a line number still points at the file."""
    return re.sub(r"/\*.*?\*/", lambda match: "\n" * match.group(0).count("\n"), css, flags=re.DOTALL)
