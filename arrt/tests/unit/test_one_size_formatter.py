"""A work's size is said in one unit, the household's, by one helper: `core/units.js`.

The label on a work's page said centimetres while *How big it is*, under it, said inches:
each formatted the size itself, and only one of them read the setting. A size is now said
through `sizeWords()`. This refuses one formatted in any other module: `cm` or `in` written
after an interpolated value.

Parametrised over every module under `static/`, read from the directory, so a screen added
later is read without anyone adding it here. What the helper says is `test_the_wall_label.py`.
"""

import re

import pytest

from arrt.http.pages import STATIC_DIR

HELPER = STATIC_DIR / "core" / "units.js"
MODULES = sorted(STATIC_DIR.rglob("*.js"))

#: A unit written straight after a value the module fills in, closing the words or before a
#: side's name. "in" is a word too, so it counts only where nothing but a side follows it.
SIZE = re.compile(r"\}\s?(?:cm\b|in(?:`| high\b| wide\b))")


def _code(text: str) -> str:
    """The module without its comments, which may quote what they refuse."""
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.DOTALL)


def formatted_sizes(text: str) -> list[str]:
    return [line.strip() for line in _code(text).splitlines() if SIZE.search(line)]


@pytest.mark.parametrize("module", [m for m in MODULES if m != HELPER], ids=lambda m: str(m.relative_to(STATIC_DIR)))
def test_no_module_but_the_helper_formats_a_size(module):
    found = formatted_sizes(module.read_text(encoding="utf-8"))
    assert found == [], f"{module.relative_to(STATIC_DIR)} says a size itself: use sizeWords() of core/units.js: {found}"


def test_the_modules_are_read_from_the_directory():
    """The parametrisation is not empty, and reaches the ones that say a size."""
    assert {"core/label.js", "core/size.js", "core/scale.js", "core/units.js"} <= {
        str(module.relative_to(STATIC_DIR)) for module in MODULES
    }


@pytest.mark.parametrize(
    "planted",
    [
        "return `${rounded(work.height_cm)} × ${rounded(work.width_cm)} cm`;",
        "const said = `${tall} in`;",
        "return `${inches(width)} in wide`;",
    ],
)
def test_a_planted_size_is_found(planted):
    assert formatted_sizes(f"export function x() {{\n  {planted}\n}}\n") == [planted]


@pytest.mark.parametrize(
    "innocent",
    [
        "return `${count} in Collection`;",
        "text: `Hang ${title} in the study`",
        "// a comment quoting `${height} cm` is not code",
        "return `${pixels.width} × ${pixels.height} px`;",
    ],
)
def test_what_is_not_a_size_is_not_found(innocent):
    assert formatted_sizes(innocent) == []
