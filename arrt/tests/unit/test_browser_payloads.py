"""Every builder the browser suite's stubs come from can still be built, checked in the default suite.

`tests/browser/payloads.py` builds each stub from the API's real `*Out` model, so
a model that gains a required field refuses the stub at construction. Only the
browser suite imports that module, and it needs the browser group and Chromium,
so the default suite stays green and the failure shows up only where the browser
suite runs: on the pool, and never in CI's fallback. Building every builder here
moves that failure into the default suite.

The module imports nothing from Playwright, so this costs milliseconds. It is
loaded from its path because the browser tests import it as a bare `payloads`,
from their own directory on `sys.path`.
"""

import importlib.util
import inspect
import pathlib
import re
from collections.abc import Callable
from types import ModuleType

import pytest

PAYLOADS = pathlib.Path(__file__).resolve().parent.parent / "browser" / "payloads.py"

#: The module's own convention for a builder; its docstring states it.
BUILDER = re.compile(r"an?_[a-z0-9_]+")

#: The module's public functions that are not builders. Every other public
#: function must be one, so a builder renamed out of the convention is refused
#: rather than quietly left out.
HELPERS = frozenset({"fields_offered"})


def _payloads() -> ModuleType:
    spec = importlib.util.spec_from_file_location("browser_payloads_under_test", PAYLOADS)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {PAYLOADS}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _builders(module: ModuleType) -> dict[str, Callable[[], object]]:
    """Each builder defined in the module itself, so an imported helper never counts as one."""
    return {
        name: member
        for name, member in vars(module).items()
        if BUILDER.fullmatch(name) and inspect.isfunction(member) and member.__module__ == module.__name__
    }


PAYLOADS_MODULE = _payloads()
BUILDERS = _builders(PAYLOADS_MODULE)


def test_the_builders_are_found():
    """A derivation that matched nothing would leave the test below parametrised over nothing, and green."""
    assert {"a_catalogue_work", "an_artist", "a_run", "a_look"} <= BUILDERS.keys()


def test_every_public_function_is_a_builder_or_a_named_helper():
    """A builder renamed out of `a_`/`an_` would otherwise drop out of the test below without a word."""
    public = {
        name
        for name, member in vars(PAYLOADS_MODULE).items()
        if not name.startswith("_") and inspect.isfunction(member) and member.__module__ == PAYLOADS_MODULE.__name__
    }
    assert public - BUILDERS.keys() == HELPERS


@pytest.mark.parametrize("name", sorted(BUILDERS))
def test_every_builder_builds_with_no_arguments(name: str):
    """Each builder constructs its model or models, with every argument at its default."""
    builder = BUILDERS[name]
    needs = [
        parameter.name
        for parameter in inspect.signature(builder).parameters.values()
        if parameter.default is parameter.empty and parameter.kind not in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD)
    ]
    assert not needs, f"{name} needs {needs}: give each a default, so the default suite can build it"
    assert builder() is not None
