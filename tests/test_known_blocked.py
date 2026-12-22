"""`.github/known-blocked.json`, the file itself: its shape, and that every row of it holds today.

The judge and the freshness check read the file through `known_blocked.py`; their
tests cover what they do with a row. This covers the rows that are actually in the
repository, because a row that names a renamed probe, or whose expiry was typed a
year out, excuses nothing or everything and nothing else would say so.

This reads `arrt/tests/live/` (the probes the rows name) from the repository root:
the server image's test stage carries only some repository-root files, and this is
a root governance test, which runs from a checkout, not from that image.
"""

import ast
import importlib.util
import json
import pathlib
import re
import sys
from datetime import date, timedelta

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".github" / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("known_blocked", SCRIPTS / "known_blocked.py")
known_blocked = importlib.util.module_from_spec(spec)
spec.loader.exec_module(known_blocked)

#: The day the first rows were written, from the owner's ruling, which the fixture rows below are checked as of.
WRITTEN = date(2026, 11, 19)

#: The day the real rows were last renewed, which is the day they are checked as of. Renewing a row means measuring
#: the probe again and moving this date with the new expiry, so the sixty-day limit is held to the day of the
#: measurement and a renewal cannot reach past it. The fixture rows below keep `WRITTEN`: they are not the file's.
RENEWED = date(2026, 12, 22)


def test_the_rows_in_the_repository_all_hold_on_the_day_they_were_written():
    rows, problems = known_blocked.check(known_blocked.BLOCKED_FILE, RENEWED)

    assert problems == []
    assert len(rows) == 4


def test_every_row_names_a_probe_that_exists_in_the_live_suite():
    document = json.loads(known_blocked.BLOCKED_FILE.read_text(encoding="utf-8"))
    live = ROOT / "arrt" / "tests" / "live"

    for row in document["blocked"]:
        file = row["test"].split("::")[0]
        assert (ROOT / "arrt" / file).parent == live, f"{row['test']} is not under arrt/tests/live"
        assert known_blocked.test_exists(ROOT / "arrt", row["test"]) is None, row["test"]


def test_no_row_is_more_than_sixty_days_past_the_day_it_was_written():
    """The plan's `[DECISION]`: an expiry no more than 60 days out, so blocked cannot become permanent.

    "Written" is the day the row was last written, which a renewal moves to the day of its new measurement (`RENEWED`).
    """
    rows, _ = known_blocked.check(known_blocked.BLOCKED_FILE, RENEWED)

    assert known_blocked.MAX_DAYS == 60
    assert all(row.expires <= RENEWED + timedelta(days=60) for row in rows)


def test_every_row_names_the_issue_where_the_museums_refusals_are_worked():
    """#110, the dezoomify job's Art Institute probe among them: the refusal is the museum's, whichever job meets it.

    #150 is the OpenRouter job, whose probes skip, and a row excuses only red.
    """
    rows, _ = known_blocked.check(known_blocked.BLOCKED_FILE, RENEWED)

    assert {row.issue for row in rows} == {110}


def test_the_rows_are_the_probes_that_ask_the_art_institutes_image_host_and_each_is_intermittent():
    """The three the 2026-11-16 run failed (run 43902569784) and the 2026-11-23 run passed, and one red on 2026-11-30."""
    rows, _ = known_blocked.check(known_blocked.BLOCKED_FILE, RENEWED)

    assert sorted(row.test.split("::")[1] for row in rows) == sorted(
        [
            "test_the_search_response_still_carries_the_masters_dimensions_not_the_previews",
            "test_every_iiif_response_is_still_843_pixels_wide",
            "test_the_resolved_image_service_is_really_a_iiif_endpoint",
            "test_the_art_institutes_tiles_are_fetched_as_jpeg_through_its_reader",
        ]
    )
    assert all(row.intermittent for row in rows)


def test_every_row_cites_the_run_its_probe_was_red_in():
    """A row written before its probe was ever red excuses the first red, which is the one the probe is for."""
    rows, _ = known_blocked.check(known_blocked.BLOCKED_FILE, RENEWED)

    assert rows
    for row in rows:
        assert re.search(r"\brun \d{8,}\b", row.reason), row.test


#: What a probe calls to put the refusing body in its failure message, by the name each live module gives it.
BODY_PRINTERS = {"_says", "_preview_of", "_what_the_image_host_says"}


def test_every_row_that_says_a_refused_probe_prints_the_refusing_body_names_a_probe_that_does():
    """The reason's own claim, held by the probe's source: the sentence outlives a probe that stops printing the body.

    Re-break: take the call out of any one of the four probes and its row fails here, by name.
    """
    rows, _ = known_blocked.check(known_blocked.BLOCKED_FILE, RENEWED)

    claiming = [row for row in rows if "prints the refusing body" in row.reason]
    assert claiming, "no row makes the claim, so this test holds nothing"
    for row in claiming:
        path, function = row.test.split("::")
        module = ast.parse((ROOT / "arrt" / path).read_text(encoding="utf-8"))
        probe = next(node for node in ast.walk(module) if isinstance(node, ast.FunctionDef) and node.name == function)
        called = {node.func.id for node in ast.walk(probe) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        assert called & BODY_PRINTERS, f"{row.test} is said to print the refusing body and calls none of {sorted(BODY_PRINTERS)}"


def test_a_reason_never_states_a_cause_the_record_does_not():
    """Where the cause is unestablished the reason says so, so a guess cannot get into the file unmarked."""
    rows, _ = known_blocked.check(known_blocked.BLOCKED_FILE, RENEWED)

    for row in rows:
        assert "not established" in row.reason or "inference" in row.reason, row.test


# -- the refusals, one input each ----------------------------------------------------------------


@pytest.fixture
def tree(tmp_path):
    live = tmp_path / "arrt" / "tests" / "live"
    live.mkdir(parents=True)
    (live / "test_x.py").write_text("def test_a(): pass\n\nclass TestC:\n    def test_m(self): pass\n")
    return tmp_path / "arrt"


def _file(tmp_path, document) -> pathlib.Path:
    path = tmp_path / "known-blocked.json"
    path.write_text(document if isinstance(document, str) else json.dumps(document))
    return path


GOOD = {"test": "tests/live/test_x.py::test_a", "issue": 7, "expires": "2026-12-01", "reason": "why"}


def test_a_good_row_is_returned(tmp_path, tree):
    rows, problems = known_blocked.check(_file(tmp_path, {"blocked": [GOOD]}), WRITTEN, tree)

    assert problems == []
    assert rows[0].issue == 7 and rows[0].expires == date(2026, 12, 1)


@pytest.mark.parametrize(
    ("over", "words"),
    [
        ({"issue": "110"}, "has no issue"),
        ({"issue": True}, "has no issue"),
        ({"expires": "next month"}, "not a YYYY-MM-DD date"),
        ({"expires": None}, "not a YYYY-MM-DD date"),
        ({"expires": "2026-11-18"}, "expired on 2026-11-18"),
        ({"expires": "2027-01-19"}, "more than 60 days"),
        ({"test": "tests/live/test_x.py::test_b"}, "does not define"),
        ({"test": "tests/live/test_x.py::test_a[1]"}, "parametrization"),
        ({"test": "tests/live/test_x.py"}, "is not `<file>.py::<function>`"),
        ({"test": "tests/live/test_x.py::NoClass::test_m"}, "does not define"),
        ({"test": "../outside.py::test_a"}, "not a file under arrt/"),
        ({"surprise": 1}, "unknown field(s) surprise"),
        ({"reason": ""}, "empty reason"),
    ],
)
def test_a_refused_row_is_named_and_not_returned(tmp_path, tree, over, words):
    row = {**GOOD, **over}

    rows, problems = known_blocked.check(_file(tmp_path, {"blocked": [row]}), WRITTEN, tree)

    assert rows == []
    assert len(problems) == 1 and words in problems[0], problems
    assert problems[0].startswith(f"known-blocked {row['test']}:")


def test_a_class_method_row_is_found(tmp_path, tree):
    row = {**GOOD, "test": "tests/live/test_x.py::TestC::test_m"}

    assert known_blocked.check(_file(tmp_path, {"blocked": [row]}), WRITTEN, tree)[1] == []


def test_a_row_with_no_expiry_at_all_is_named(tmp_path, tree):
    row = {k: v for k, v in GOOD.items() if k != "expires"}

    assert "has no expires" in known_blocked.check(_file(tmp_path, {"blocked": [row]}), WRITTEN, tree)[1][0]


def test_a_row_is_intermittent_only_when_it_says_so(tmp_path, tree):
    path = tmp_path / "known-blocked.json"
    row = {"test": "tests/live/test_x.py::test_a", "issue": 5, "expires": "2026-12-01", "reason": "not established"}
    for said, read in (({}, False), ({"intermittent": True}, True), ({"intermittent": False}, False)):
        path.write_text(json.dumps({"blocked": [{**row, **said}]}))
        rows, problems = known_blocked.check(path, WRITTEN, tree)
        assert problems == []
        assert [each.intermittent for each in rows] == [read]


@pytest.mark.parametrize("wrong", ["true", 1, 0, None, []])
def test_an_intermittent_that_is_not_true_or_false_refuses_the_row(tmp_path, tree, wrong):
    path = tmp_path / "known-blocked.json"
    row = {"test": "tests/live/test_x.py::test_a", "issue": 5, "expires": "2026-12-01", "reason": "r", "intermittent": wrong}
    path.write_text(json.dumps({"blocked": [row]}))

    rows, problems = known_blocked.check(path, WRITTEN, tree)

    assert rows == []
    assert len(problems) == 1 and "not true or false" in problems[0]


def test_a_probe_listed_twice_is_named(tmp_path, tree):
    problems = known_blocked.check(_file(tmp_path, {"blocked": [GOOD, GOOD]}), WRITTEN, tree)[1]

    assert any("is listed twice" in p for p in problems)


@pytest.mark.parametrize(
    ("document", "words"),
    [("{not json", "is not JSON"), ({"rows": []}, 'must be an object with a "blocked" list'), ([GOOD], "must be an object")],
)
def test_a_file_that_is_not_the_shape_is_one_problem(tmp_path, tree, document, words):
    rows, problems = known_blocked.check(_file(tmp_path, document), WRITTEN, tree)

    assert rows == [] and len(problems) == 1 and words in problems[0]


def test_a_missing_file_is_a_problem_not_an_empty_list(tmp_path, tree):
    """No file would otherwise read as 'nothing is blocked', which is a quiet success for a deleted file."""
    rows, problems = known_blocked.check(tmp_path / "known-blocked.json", WRITTEN, tree)

    assert rows == [] and "does not exist" in problems[0]
