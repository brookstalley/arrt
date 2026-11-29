"""The registry reads no source: a source may read the registry, never the reverse.

Each registry module is read as source, not imported, so a module that reached
the plugin interface is named here even if nothing has imported it yet. Why the
direction holds is the registry's own (`arrt.library.registry.wikidata`,
`COMMONS_API`): the registry is the one thing every source may ask, so it can
depend on none of them.
"""

import ast
from pathlib import Path

import pytest

import arrt.library.registry

REGISTRY = Path(arrt.library.registry.__file__).parent
FORBIDDEN = "arrt.library.sources"


def imported(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return names


def test_the_registry_has_modules_to_read():
    assert {"__init__.py", "wikidata.py"} <= {path.name for path in REGISTRY.glob("*.py")}


@pytest.mark.parametrize("path", sorted(REGISTRY.glob("*.py")), ids=lambda path: path.name)
def test_no_registry_module_imports_a_source(path):
    reaching = [name for name in imported(path) if name == FORBIDDEN or name.startswith(f"{FORBIDDEN}.")]
    assert reaching == [], f"{path.name} imports {reaching}: a source may read the registry, never the reverse"
