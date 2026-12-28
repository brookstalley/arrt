"""The API contract's list of failure kinds is the code's.

`api-contract.md` names each `FailureKind` a queue cause can carry, for a reader
of `GET /api/acquisitions/causes`. It is a copy of the enum in
`arrt/src/arrt/persistence/records.py`, so it is held to it here: a kind added
to the code and not to the contract, or left in the contract after it is gone,
fails by name. Read from the source text, because this project does not import
the server.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORDS = ROOT / "arrt" / "src" / "arrt" / "persistence" / "records.py"
CONTRACT = ROOT / ".prawduct" / "artifacts" / "api-contract.md"


def kinds_in_the_code(source: str) -> set[str]:
    (enum,) = [node for node in ast.parse(source).body if isinstance(node, ast.ClassDef) and node.name == "FailureKind"]
    return {
        node.value.value
        for node in enum.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    }


def kinds_in_the_contract(text: str) -> set[str]:
    (listed,) = re.findall(r"\(`FailureKind`: ([^)]*)\)", text)
    return set(re.findall(r"`([a-z_]+)`", listed))


def test_the_contract_lists_exactly_the_failure_kinds_the_code_has():
    code = kinds_in_the_code(RECORDS.read_text())
    assert code, "no FailureKind member was read from records.py"
    assert kinds_in_the_contract(CONTRACT.read_text()) == code


def test_a_kind_the_contract_lacks_or_keeps_too_long_is_told_apart():
    source = 'class FailureKind:\n    """Doc."""\n\n    A = "unreachable"\n    B = "not_written"\n'
    assert kinds_in_the_code(source) == {"unreachable", "not_written"}
    assert kinds_in_the_contract("carries `kind` (`FailureKind`: `unreachable`, `gone`), with") == {"unreachable", "gone"}
