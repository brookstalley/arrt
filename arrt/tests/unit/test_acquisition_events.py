"""Every line acquisition writes to the journal names its event, so the journal can be counted and not only read.

How many fetches came back partial, how often a mat fell back to the dominant
colour, how many works were acquired today: questions an operator asks of the
journal by counting one event, which a sentence of prose cannot answer however
it is worded. So each `log` call under `arrt/src/arrt/library/acquisition/`
passes `extra={"event": "<area>.<what>", ...}` with the fields the question
needs, and `observability-strategy.md` lists the event.
"""

import ast
import logging
from pathlib import Path

import pytest
from PIL import Image

from arrt.library.acquisition import mat

#: The package this guard holds: acquisition alone, its own scope. A wider rule
#: is a sweep over every module of the server, with its own count of sites.
ACQUISITION = Path(__file__).resolve().parents[2] / "src" / "arrt" / "library" / "acquisition"

#: The calls that write a line, on a module's logger or on `logging` itself.
_LEVELS = frozenset({"debug", "info", "warning", "error", "exception", "critical", "log"})

_WHAT_TO_DO = (
    "Each journal line in arrt/src/arrt/library/acquisition/ names its event: pass "
    'extra={"event": "acquisition.<what>", ...} (or "mat.<what>", "preparation.<what>") as a dict written at the '
    "call, with the fields an operator would count or filter by (artwork_id, outcome, plugin, sizes), and add the "
    "event to the acquisition tables in .prawduct/artifacts/observability-strategy.md."
)


def _loggers(tree: ast.Module) -> set[str]:
    """The names a module binds to a logger (`log = logging.getLogger(__name__)`), and `logging` itself."""
    names = {"logging"}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and node.value.func.attr == "getLogger"
        ):
            names.update(target.id for target in node.targets if isinstance(target, ast.Name))
    return names


def _names_its_event(call: ast.Call) -> bool:
    for keyword in call.keywords:
        if keyword.arg == "extra" and isinstance(keyword.value, ast.Dict):
            for key, value in zip(keyword.value.keys, keyword.value.values, strict=True):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "event"
                    and isinstance(value, ast.Constant)
                    and isinstance(value.value, str)
                    and "." in value.value
                ):
                    return True
    return False


def unevented(source: str, *, name: str) -> list[str]:
    """Each journal call in `source` that names no event, as `name:line`."""
    tree = ast.parse(source)
    loggers = _loggers(tree)
    return [
        f"{name}:{node.lineno}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in _LEVELS
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in loggers
        and not _names_its_event(node)
    ]


def _journal_calls(source: str) -> int:
    tree = ast.parse(source)
    loggers = _loggers(tree)
    return sum(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in _LEVELS
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in loggers
        for node in ast.walk(tree)
    )


_MODULES = sorted(ACQUISITION.glob("*.py"))


def test_the_guard_reads_the_acquisition_modules_and_finds_their_journal_calls():
    # A guard that read no file, or found no call in the files it read, would pass
    # on any code at all.
    assert {path.name for path in _MODULES} >= {"service.py", "queue.py", "direct.py", "dezoomify.py", "mat.py"}
    assert sum(_journal_calls(path.read_text()) for path in _MODULES) >= 40


@pytest.mark.parametrize("module", _MODULES, ids=[path.name for path in _MODULES])
def test_every_journal_line_names_its_event(module):
    found = unevented(module.read_text(), name=module.name)

    assert found == [], f"{', '.join(found)}: a journal line with no event. {_WHAT_TO_DO}"


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ('log = logging.getLogger(__name__)\nlog.info("acquired %s", work)\n', ["seeded.py:2"]),
        ('log = logging.getLogger(__name__)\nlog.warning("x", extra={"artwork_id": a})\n', ["seeded.py:2"]),
        ('log = logging.getLogger(__name__)\nlog.info("x", extra=fields)\n', ["seeded.py:2"]),
        ('log = logging.getLogger(__name__)\nlog.info("x", extra={"event": name})\n', ["seeded.py:2"]),
        ('logging.warning("x")\n', ["seeded.py:1"]),
        ('_journal = logging.getLogger("arrt")\n_journal.error("x")\n', ["seeded.py:2"]),
        ('log = logging.getLogger(__name__)\nlog.info("x", extra={"event": "acquisition.acquired"})\n', []),
        ('log = logging.getLogger(__name__)\nlog.exception("x", extra={"event": "mat.fell_back", "why": w})\n', []),
    ],
    ids=[
        "prose",
        "fields-and-no-event",
        "extra-built-elsewhere",
        "event-not-written-at-the-call",
        "the-root-logger",
        "a-logger-of-another-name",
        "an-event",
        "an-event-among-fields",
    ],
)
def test_the_guard_finds_each_shape_of_a_line_with_no_event(source, found):
    assert unevented(source, name="seeded.py") == found


def test_a_mat_that_fell_back_is_journalled_with_why(tmp_path, caplog):
    """How often a mat falls back, and why, is a count of one event: the question that made these events."""
    path = tmp_path / "work.jpg"
    Image.new("RGB", (64, 48), (120, 90, 60)).save(path, format="JPEG")

    with caplog.at_level(logging.INFO):
        mat.MatEngine(None, image_max_edge=64).choose(path)

    (said,) = [record for record in caplog.records if getattr(record, "event", None) == "mat.fell_back"]
    assert (said.image, said.why) == ("work.jpg", "not_configured")
