"""The CI guard that tells a suite which ran from one which skipped itself.

`.github/scripts/assert_tests_ran.py` is the only thing standing between "this
job verified the thing it exists to verify" and "this job was green because every
test skipped". **Every CI job that runs a suite depends on it** — the API-drift
probes and the browser suite — and each of those suites is *designed* to skip when
its dependency is absent, which is correct on a developer's machine and is
precisely the trap in CI. The invariant is stated rather than a count of today's
jobs, because the count is the part that goes stale: the last test in this file is
what actually holds it, by deriving the list from the workflow files.

So the guard is load-bearing, and until this file it had no test: a guard that
stopped working would itself be invisible, reporting the same silent green it
exists to refuse. That is the failure shape it was written against, one level up.

It is exercised by calling `main` with real JUnit XML rather than by running CI,
because the two root element shapes pytest emits are handled here by hand and
nothing else pins which one is being read.
"""

import importlib.util
import json
import pathlib

import pytest
from repository import INVOCATION as _INVOCATION

GUARD = pathlib.Path(__file__).resolve().parents[1] / ".github" / "scripts" / "assert_tests_ran.py"


def _load():
    """Import the guard, which lives outside any package and has no importable name."""
    spec = importlib.util.spec_from_file_location("assert_tests_ran", GUARD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report(tmp_path, body: str) -> pathlib.Path:
    path = tmp_path / "results.xml"
    path.write_text(body, encoding="utf-8")
    return path


#: pytest has emitted both of these as the root element across versions, and the
#: guard handles the pair by hand. Parametrising over both is what stops a
#: refactor quietly supporting only the one this repo happens to produce today.
_SUITE = '<testsuite name="pytest" tests="{tests}" skipped="{skipped}" failures="0" errors="0">{cases}</testsuite>'
NESTED = f"<testsuites>{_SUITE}</testsuites>"
BARE = _SUITE
SHAPES = pytest.mark.parametrize("shape", [NESTED, BARE], ids=["testsuites-root", "testsuite-root"])

PASSING_CASE = '<testcase classname="tests.live.test_a" name="test_it_still_holds"/>'
SKIPPED_CASE = (
    '<testcase classname="tests.live.test_a" name="test_it_still_holds">'
    '<skipped message="dezoomify-rs is not installed"/>'
    "</testcase>"
)
#: pytest reports an expected failure as a `<skipped>` element and counts it in
#: the suite's `skipped` attribute, telling the two apart only by `type`.
XFAIL_CASE = (
    '<testcase classname="tests.unit.test_identity" name="test_a_reversed_name_is_accepted">'
    '<skipped type="pytest.xfail" message="artist identity is order-sensitive"/>'
    "</testcase>"
)


@SHAPES
def test_a_suite_that_really_ran_is_allowed_through(tmp_path, shape):
    guard = _load()
    report = _report(tmp_path, shape.format(tests=1, skipped=0, cases=PASSING_CASE))

    assert guard.main(report) == 0


@SHAPES
def test_a_suite_that_skipped_itself_fails_the_job(tmp_path, shape):
    """The whole point: a green run that made no request must not read as success."""
    guard = _load()
    report = _report(tmp_path, shape.format(tests=1, skipped=1, cases=SKIPPED_CASE))

    assert guard.main(report) == 1


def test_the_failure_names_which_dependency_was_missing(tmp_path, capsys):
    """ "1 test(s) skipped" sends nobody anywhere; the reason is the whole value.

    Asserted on the emitted line rather than only on the exit code, because a
    guard that fails the job without saying why leaves an operator reading every
    workflow in the repo to find which install broke.
    """
    guard = _load()
    report = _report(tmp_path, NESTED.format(tests=1, skipped=1, cases=SKIPPED_CASE))

    guard.main(report)

    printed = capsys.readouterr().out
    assert "tests.live.test_a::test_it_still_holds" in printed
    assert "dezoomify-rs is not installed" in printed


@SHAPES
def test_an_expected_failure_is_not_read_as_a_missing_dependency(tmp_path, shape, capsys):
    """An `xfail` ran and failed as recorded. It is the opposite of unprovisioned.

    pytest gives it a `<skipped>` element and counts it in the suite's `skipped`
    attribute, so a guard reading that attribute cannot tell a documented
    expected failure from an absent secret. This one is told apart by `type`.

    Found the day the default suites first got a CI leg: the curation suite
    carries one `xfail` for an order-sensitivity in artist identity, and the job
    went red naming a dependency that was never missing. Until then no CI job ran
    a suite that contained an `xfail`, so the defect had nowhere to show.
    """
    guard = _load()
    report = _report(tmp_path, shape.format(tests=2, skipped=1, cases=PASSING_CASE + XFAIL_CASE))

    assert guard.main(report) == 0
    printed = capsys.readouterr().out
    assert "xfailed 1" in printed, "an expected failure must be reported, not silently discounted"
    assert "::error::" not in printed


#: pytest-rerunfailures writes a retried test as two cases of one name: a bare one for the attempt it retried, which
#: holds no outcome, then the final attempt's own. The suite's `tests` counts the test once (observed with
#: pytest-rerunfailures 16.7 and `--junitxml`), which the drift jobs' `--reruns 1` produces.
RETRIED_ATTEMPT = '<testcase classname="tests.live.test_a" name="test_it_still_holds"/>'
FAILED_FINAL = (
    '<testcase classname="tests.live.test_a" name="test_it_still_holds">'
    '<failure message="httpx.ConnectTimeout: timed out">E   httpx.ConnectTimeout: timed out</failure>'
    "</testcase>"
)


@SHAPES
def test_a_probe_that_was_retried_and_passed_counts_as_a_probe_that_ran(tmp_path, shape, capsys):
    """The retried attempt is a bare case, which is not a skip and not a missing run."""
    guard = _load()
    report = _report(tmp_path, shape.format(tests=1, skipped=0, cases=RETRIED_ATTEMPT + PASSING_CASE))

    assert guard.main(report) == 0
    assert "::error::" not in capsys.readouterr().out


@SHAPES
def test_a_probe_that_was_retried_and_then_skipped_still_fails_the_job_by_name(tmp_path, shape, capsys):
    """A retry does not turn a skip into a pass: the bare attempt beside it must not hide the final attempt's skip.

    Re-break: have the guard pass over a skipped case whose name was seen earlier in the report and this fails.
    """
    guard = _load()
    report = _report(tmp_path, shape.format(tests=1, skipped=1, cases=RETRIED_ATTEMPT + SKIPPED_CASE))

    assert guard.main(report) == 1
    assert "skipped in CI: tests.live.test_a::test_it_still_holds" in capsys.readouterr().out


@SHAPES
def test_a_probe_that_was_retried_and_failed_again_is_ran_and_left_to_the_judge(tmp_path, shape, capsys):
    """Whether a red probe fails the job is `judge_drift_probes.py`'s, this guard's is whether anything ran."""
    guard = _load()
    report = _report(tmp_path, shape.format(tests=1, skipped=0, cases=RETRIED_ATTEMPT + FAILED_FINAL))

    assert guard.main(report) == 0
    assert "ran 1" in capsys.readouterr().out


@SHAPES
def test_a_real_skip_beside_an_expected_failure_still_fails_the_job(tmp_path, shape, capsys):
    """The distinction must not become a hole: one xfail cannot cover for a skip.

    This is the mutation the fix invites — classify by type, then count the
    wrong bucket — and it would leave a job green whenever a documented xfail
    happened to sit in the same suite as an unprovisioned test.
    """
    guard = _load()
    report = _report(tmp_path, shape.format(tests=3, skipped=2, cases=PASSING_CASE + XFAIL_CASE + SKIPPED_CASE))

    assert guard.main(report) == 1
    printed = capsys.readouterr().out
    assert "dezoomify-rs is not installed" in printed
    assert "1 test(s) skipped" in printed, "the count must exclude the xfail, or it misstates what is wrong"


#: testament's merged JUnit, which CI reads now that the suites run on the pool,
#: carries no `type` on a `<skipped>`: an expected failure is told apart only by its
#: message, `[<phase>] xfail: <reason>`. The case below is that shape exactly, copied
#: from a pool run of `arrt/tests/unit/test_schedule.py` (2026-11-18).
TESTAMENT_XFAIL_CASE = (
    '<testcase classname="arrt.tests.unit.test_schedule" name="test_three_walls">'
    '<skipped message="[call] xfail: #374\'s limit, #436: the pass builds one wall at a time">'
    "[call] xfail: #374's limit</skipped>"
    "</testcase>"
)
#: A genuine skip whose reason happens to mention xfail, the input a loose match
#: (`"xfail" in message`) would wave through.
SKIP_MENTIONING_XFAIL_CASE = (
    '<testcase classname="tests.live.test_a" name="test_it_still_holds">'
    '<skipped message="[setup] skipped: no key, so the xfail check never ran"/>'
    "</testcase>"
)


@SHAPES
def test_testaments_expected_failure_is_not_read_as_a_missing_dependency(tmp_path, shape, capsys):
    guard = _load()
    report = _report(tmp_path, shape.format(tests=2, skipped=1, cases=PASSING_CASE + TESTAMENT_XFAIL_CASE))

    assert guard.main(report) == 0
    printed = capsys.readouterr().out
    assert "xfailed 1" in printed
    assert "::error::" not in printed


@SHAPES
def test_a_skip_that_only_mentions_xfail_still_fails_the_job(tmp_path, shape, capsys):
    guard = _load()
    report = _report(
        tmp_path, shape.format(tests=3, skipped=2, cases=PASSING_CASE + TESTAMENT_XFAIL_CASE + SKIP_MENTIONING_XFAIL_CASE)
    )

    assert guard.main(report) == 1
    printed = capsys.readouterr().out
    assert "no key, so the xfail check never ran" in printed
    assert "1 test(s) skipped" in printed


#: testament writes an xfail with no reason as `[call] xfail`, no colon, and keeps
#: only the last line of a multi-line reason in `message`; the element's text keeps
#: the first. Both read from testament 0.55.0's JUnit writer.
TESTAMENT_XFAIL_NO_REASON_CASE = (
    '<testcase classname="arrt.tests.unit.test_a" name="test_b"><skipped message="[call] xfail">[call] xfail</skipped></testcase>'
)
TESTAMENT_XFAIL_MULTILINE_CASE = (
    '<testcase classname="arrt.tests.unit.test_a" name="test_c">'
    '<skipped message="and its second line">[call] xfail: a reason on two lines\nand its second line</skipped>'
    "</testcase>"
)


@SHAPES
@pytest.mark.parametrize(
    "case", [TESTAMENT_XFAIL_NO_REASON_CASE, TESTAMENT_XFAIL_MULTILINE_CASE], ids=["no-reason", "multi-line"]
)
def test_testaments_other_xfail_shapes_are_expected_failures(tmp_path, shape, case, capsys):
    guard = _load()
    report = _report(tmp_path, shape.format(tests=2, skipped=1, cases=PASSING_CASE + case))

    assert guard.main(report) == 0
    assert "xfailed 1" in capsys.readouterr().out


def _suites(*named: tuple[str, int, int]) -> str:
    """A testament-shaped report: one `<testsuite>` per suite, as (name, tests, skipped)."""
    body = "".join(
        f'<testsuite name="{name}" tests="{tests}" skipped="{skipped}" failures="0" errors="0">'
        + PASSING_CASE * (tests - skipped)
        + SKIPPED_CASE * skipped
        + "</testsuite>"
        for name, tests, skipped in named
    )
    return f"<testsuites>{body}</testsuites>"


def test_every_named_suite_that_ran_passes(tmp_path):
    guard = _load()
    report = _report(tmp_path, _suites(("governance", 2, 0), ("browser", 1, 0)))

    assert guard.main(report, required_suites=["governance", "browser"]) == 0


def test_a_named_suite_that_collected_nothing_fails_the_job(tmp_path, capsys):
    """One empty suite in a merged report must not hide behind the others' counts."""
    guard = _load()
    report = _report(tmp_path, _suites(("governance", 2, 0), ("browser", 0, 0)))

    assert guard.main(report, required_suites=["governance", "browser"]) == 1
    assert "browser" in capsys.readouterr().out


def test_a_named_suite_missing_from_the_report_fails_the_job(tmp_path, capsys):
    guard = _load()
    report = _report(tmp_path, _suites(("governance", 2, 0)))

    assert guard.main(report, required_suites=["governance", "contract"]) == 1
    assert "contract" in capsys.readouterr().out


def test_the_suites_are_read_from_the_manifest(tmp_path):
    guard = _load()
    manifest = tmp_path / "m.toml"
    manifest.write_text('[suites.governance]\nadapter = "pytest"\n[suites.browser]\nadapter = "pytest"\n', encoding="utf-8")

    assert guard.suites_in(manifest) == ["governance", "browser"]


def test_suite_level_skips_with_no_case_detail_still_fail_the_job(tmp_path, capsys):
    """A report the classifier cannot read must not thereby win a pass.

    The `type` attribute is the only thing separating an xfail from a missing
    dependency, so a report that declares skips at suite level and carries no
    `<skipped>` case elements — another tool's output, a truncated file — is
    unclassifiable. It fails, because the safe direction for an unknown is to
    refuse rather than to wave through.
    """
    guard = _load()
    report = _report(tmp_path, NESTED.format(tests=4, skipped=2, cases=PASSING_CASE))

    assert guard.main(report) == 1
    assert "no testcase detail" in capsys.readouterr().out


def test_a_marker_that_selected_nothing_fails_the_job(tmp_path, capsys):
    """Zero collected is the other silent green — a typo'd `-m` verifies nothing.

    The message is asserted, not only the exit code, and that is not fussiness:
    two branches refuse this report — "no tests collected" and "nothing ran" —
    so an exit code alone cannot tell which fired, and the two send an operator
    to opposite places. One means the marker expression matched nothing, the
    other that everything it matched was skipped.
    """
    guard = _load()
    report = _report(tmp_path, NESTED.format(tests=0, skipped=0, cases=""))

    assert guard.main(report) == 1
    assert "marker expression selected nothing" in capsys.readouterr().out


def test_a_report_that_was_never_written_fails_the_job(tmp_path):
    """pytest writes the file even when everything fails, so absence means it never ran."""
    guard = _load()

    assert guard.main(tmp_path / "nothing-here.xml") == 1


def test_a_report_with_no_testsuite_fails_the_job(tmp_path):
    """Well-formed XML that is not a pytest report must not be read as a pass."""
    guard = _load()
    report = _report(tmp_path, "<hello/>")

    assert guard.main(report) == 1


def test_every_workflow_that_runs_a_suite_calls_the_guard():
    """The guard is worth nothing where it is not wired, and wiring is easy to omit.

    Derived from the workflow files rather than from a list written here: a new
    workflow that runs pytest and forgets the guard is exactly the regression
    this asserts, and a hardcoded list of today's workflows could not see it.

    **Both spellings of the extension**, because GitHub accepts either and a
    guard that walks only one has a hole exactly the width of someone typing
    `.yaml`.

    **What this does NOT catch, stated rather than left to be discovered:** it
    matches per *file*, so a second pytest job added to a workflow that already
    calls the guard elsewhere would pass unseen. Closing that needs a YAML parse,
    and pyyaml is not a dependency of this plane — adding one for a single test
    buys less than it costs. The Critic reviews new jobs; this holds the case
    where a whole workflow forgets.
    """
    directory = GUARD.parents[2] / ".github" / "workflows"
    workflows = sorted(set(directory.glob("*.yml")) | set(directory.glob("*.yaml")))
    assert workflows, "no workflows found — this test is asserting nothing"

    for workflow in workflows:
        text = workflow.read_text(encoding="utf-8")
        if "pytest" not in text:
            continue
        assert "assert_tests_ran.py" in text, f"{workflow.name} runs pytest but never checks that anything actually ran"


def _ci_pytest_invocations(directory: pathlib.Path) -> list[tuple[str, str]]:
    """Every line in a workflow directory that actually runs pytest.

    Shared by the two tests below so there is one scan rather than a scan and a
    copy of it — a test that re-implements the loop it names defends nothing,
    which is how the comment skip below came to be asserted and undefended at the
    same time.

    **Both spellings of the extension**, because GitHub accepts either and a walk
    over one has a hole exactly the width of someone typing `.yaml`.

    Comment lines are skipped: a workflow may legitimately document the unscoped
    *local* command in prose — `api-drift.yml` does — and nothing runs a comment.
    """
    workflows = sorted(set(directory.glob("*.yml")) | set(directory.glob("*.yaml")))
    assert workflows, f"no workflows found in {directory} — the caller is asserting nothing"
    found = []
    for workflow in workflows:
        for line in workflow.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or not _INVOCATION.search(stripped):
                continue
            found.append((workflow.name, stripped))
    return found


def _is_scoped(line: str) -> bool:
    """Whether an invocation names a path before its flags.

    The path comes first by convention, and it is the token that is neither the
    command nor an option nor an option's value.
    """
    # A quoted `run:` value closes its quote after the last argument, and a lone
    # quote is not a path.
    after = _INVOCATION.split(line, maxsplit=1)[1].replace('"', " ").replace("'", " ").split()
    return bool(after) and not after[0].startswith("-")


def test_every_ci_pytest_invocation_scopes_a_path():
    """An unscoped run collects the whole tree, and this guard fails on any skip.

    Five suites here are deselected by a marker expression in `addopts` — the
    browser one and the four live/eval ones — and their modules `importorskip`
    at collection when the opt-in group is absent, which it is in CI. So a job
    running `pytest -m live_museum` with no path still *collects* those modules,
    lands their skips in the report, and this guard fails the job while every
    probe passed. The alarm then cries wolf until nobody reads it, which is
    strictly worse than not having wired it.

    **Asserted rather than remembered because it has now been found and
    hand-fixed twice in one bundle** — `browser.yml` on 2026-08-05 and all three
    `api-drift.yml` jobs hours later, the second time by Critic review rather than
    by anyone noticing. A defect that recurs across files in one day is one a
    reviewer should not have to catch a third time.

    Matched textually rather than through a YAML parse, for the reason the test
    above gives: pyyaml is not a dependency of this plane.

    **Every line carrying the command counts, whatever precedes it**, and that
    breadth is the correction rather than the original design. The first version
    matched two prefixes — `run: uv run pytest` and `- uv run pytest` — and its
    docstring claimed an invocation it did not match "would simply not match the
    prefix and would be reported". It would not: an unmatched line never enters
    the list, so it is skipped in silence. That is a coverage hole, not a loss of
    precision, and it sat exactly where `CLAUDE.md` and `docs/testing.md` point —
    every command they document is written `cd arrt && uv run pytest …`, which the prefixes
    missed, as would any invocation inside a `run: |` block. A guard against a
    thrice-recurring defect, blind to the form the documentation teaches.

    Comment lines are skipped, because a workflow may legitimately document the
    unscoped *local* command in prose — `api-drift.yml` does — and nothing runs a
    comment.

    **What is still not checked, stated as the limitation it is.** The breadth
    above is about which lines are *collected*; the assertion below reads the
    first token after the command on that one line, so a shell continuation —
    `uv run pytest \\` with the arguments on the next line — collects and then
    passes, because the token it inspects is the backslash. No workflow here is
    written that way and the check would have to grow a line-joining pass to
    cover it.

    Written out because the previous version of this docstring overstated its
    reach in exactly this way, and that is the more dangerous half of the defect
    it describes: a guard whose stated limitation is not its real one cannot warn
    you, so the limit gets recorded rather than rounded off.
    """
    invocations = _ci_pytest_invocations(GUARD.parents[2] / ".github" / "workflows")
    assert invocations, "no pytest invocations found in any workflow — this test is asserting nothing"

    for name, line in invocations:
        assert _is_scoped(line), (
            f"{name}: `{line}` runs pytest with no path scope, so it collects the whole tree — "
            "the opt-in suites' import skips will land in the report and fail the guard"
        )


def test_a_documented_command_in_a_comment_does_not_fail_the_scope_check(tmp_path):
    """The comment skip is a branch, and a branch is not covered by running near it.

    Its failure mode is a false red on a workflow whose prose documents the
    *local* invocation — which is unscoped on purpose, because no guard reads a
    report at a terminal.

    **This drives the real scan**, which is the whole point and is what the first
    version of this test got wrong: it re-implemented the loop in its own body, so
    deleting the comment skip from the actual scanner turned nothing red and the
    branch stayed undefended while a docstring claimed otherwise. The Critic
    caught it by simulating exactly that mutation. Both tests call
    `_ci_pytest_invocations` now — that one over `.github/workflows`, this one
    over a fixture — so there is one loop and mutating it is visible from here.

    The fixture is a workflow whose comment carries the unscoped local form and
    whose step carries the scoped CI form: with the branch removed the comment
    yields `-m` as its first token and is reported.
    """
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "probe.yml").write_text(
        "jobs:\n"
        "  j:\n"
        "    steps:\n"
        "      # Locally this is right: `uv run pytest -m live_museum -n0`\n"
        "      - run: uv run pytest tests/live -m live_museum -n0 --junitxml=results.xml\n",
        encoding="utf-8",
    )

    collected = _ci_pytest_invocations(workflows)

    assert [line for _, line in collected] == [
        "- run: uv run pytest tests/live -m live_museum -n0 --junitxml=results.xml"
    ], f"the commented local command was read as a CI invocation: {collected}"
    assert all(_is_scoped(line) for _, line in collected)


def test_an_invocation_with_uvs_own_options_is_still_scanned(tmp_path):
    """`uv run --group raster pytest` is an invocation, and it is the one that skips itself.

    A suite behind an optional group is the one that skips without it, and it is
    run in exactly this form. A scan keyed on the literal `uv run pytest` never
    collects it, so an unscoped run of it would pass this file in silence. The
    fixture carries it unscoped, so collecting it is what fails it.

    The last two lines carry `pytest` inside an option's value. Read with a bare
    word boundary, the first splits at `pytest-cov` and reports `pytest` as its
    scope, and the second splits at `./pytest` and reports `pytest` as its scope
    too: two unscoped runs passed as scoped.

    The last three are quoted, as YAML needs a `run:` value to be when it holds
    `: ` or starts with a special character. A boundary of whitespace alone
    never sees the words beside a quote, so these were not collected at all, and
    the closing quote of a bare `"uv run pytest"` must not read as its path.
    """
    lines = [
        "- run: uv run --group raster pytest -v --junitxml=results.xml",
        "- run: uv run --project ../elsewhere --with foo==1.0 pytest -v --junitxml=results.xml",
        "- run: uv run --with pytest-cov pytest -v --junitxml=results.xml",
        "- run: uv run --project ./pytest pytest -v --junitxml=results.xml",
        '- run: "uv run pytest -m browser -n0"',
        "- run: 'uv run pytest -k x'",
        '- run: "uv run pytest"',
    ]
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "probe.yml").write_text(
        "jobs:\n  j:\n    steps:\n" + "".join(f"      {line}\n" for line in lines), encoding="utf-8"
    )

    collected = _ci_pytest_invocations(workflows)

    assert [line for _, line in collected] == lines
    assert not any(_is_scoped(line) for _, line in collected)


# -- the record of where the suites ran (`--decision`) -----------------------------------
#
# `tests.yml` hands the guard `pool_or_fallback.py`'s record. A fallback may leave out
# exactly the suites the manifest says need a labelled runner, and only when the record's
# attempts earn it; a pool run may leave out nothing. These drive the real guard on real
# files, with the repository's own manifest.

MANIFEST = GUARD.parents[2] / ".testament.toml"
_UNREACHABLE = {"step": "install", "curl_exit": 22, "http_status": 503, "detail": "curl: (22) 503"}
_INSTALLED = {"step": "install", "curl_exit": 0, "http_status": 200}
_UNAVAILABLE_RUN = {
    "step": "run",
    "exit_code": 75,
    "verdict": "unavailable",
    "verdict_reason": "coordinator_unreachable",
    "retryable": True,
    "has_envelope": True,
}
_PASSED_RUN = {"step": "run", "exit_code": 0, "verdict": "passed", "verdict_reason": "passed", "has_envelope": True}
_FAILED_RUN = {"step": "run", "exit_code": 1, "verdict": "failed", "verdict_reason": "tests_failed", "has_envelope": True}
_FALLBACK_REPORTS = {s: f"fallback/{s}.xml" for s in ("governance", "curation", "contract")}
#: A record the driver writes when the console answers 503 for ten minutes: two attempts
#: whose times and waits account for the budget. The fallback tests below use it, so each
#: fails for the reason it names, not for a record that never earned its fallback.
_EARNED = [
    {**_UNREACHABLE, "started_s": 0, "ended_s": 1, "waited_s": 599},
    {**_UNREACHABLE, "started_s": 600, "ended_s": 601},
]
#: What a fallback leaves out, as `pool_or_fallback.fallback_plan` words it for the manifest:
#: the browser suite for want of Chrome, the real-Player suite by the owner's ruling of
#: 2026-11-20. Named `_EXCUSED` before the real-Player suite joined it. The image suite,
#: which CI never runs in either mode, in the driver's own words (`NOT_CI`).
_NOT_CI = _load()._decider().NOT_CI
_EXCUSED = {
    "browser": "needs a runner labelled chrome, which only the pool has",
    "player": "is the pool's alone, so GitHub's minutes are not spent on it (the owner's ruling of 2026-11-20)",
    "image": _NOT_CI["image"],
}


def _decision(tmp_path, mode, attempts, reports=None, not_run=None, verdict=None) -> pathlib.Path:
    path = tmp_path / "decision.json"
    record = {
        "mode": mode,
        "why": "w",
        "verdict": verdict,
        "attempts": attempts,
        "reports": reports or {},
        "not_run": not_run or {},
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _fallback_reports(tmp_path, suites=("governance", "curation", "contract"), tests=2):
    (tmp_path / "fallback").mkdir(exist_ok=True)
    for suite in suites:
        (tmp_path / "fallback" / f"{suite}.xml").write_text(_suites((suite, tests, 0)), encoding="utf-8")


def test_an_earned_fallback_without_the_browser_and_real_player_suites_passes(tmp_path, capsys):
    guard = _load()
    _fallback_reports(tmp_path)
    decision = _decision(tmp_path, "fallback", _EARNED, _FALLBACK_REPORTS, _EXCUSED)

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 0
    printed = capsys.readouterr().out
    assert "without the browser and real-Player suites" in printed
    assert "::warning::the browser suite did not run" in printed
    assert "::warning::the player suite did not run: is the pool's alone" in printed


def test_a_pool_run_missing_the_browser_suite_still_fails(tmp_path, capsys):
    """'Browser not run' belongs to an earned fallback; a pool run carrying no browser suite is the old red."""
    guard = _load()
    report = _report(tmp_path, _suites(("governance", 2, 0), ("curation", 2, 0), ("contract", 2, 0)))
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], verdict="passed")

    assert guard.main_with_decision(report, MANIFEST, decision) == 1
    assert "browser (not in the report)" in capsys.readouterr().out


def test_a_pool_run_without_the_real_player_suite_fails_by_name(tmp_path, capsys):
    """A pull request whose pool run held no real-Player test must not read as one that did."""
    guard = _load()
    report = _report(tmp_path, _suites(("governance", 2, 0), ("curation", 2, 0), ("browser", 2, 0), ("contract", 2, 0)))
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], verdict="passed")

    assert guard.main_with_decision(report, MANIFEST, decision) == 1
    assert "these suites ran no test: player (not in the report)" in capsys.readouterr().out


def test_a_pool_run_whose_real_player_test_skipped_fails(tmp_path, capsys):
    guard = _load()
    report = _report(
        tmp_path, _suites(("governance", 2, 0), ("curation", 2, 0), ("browser", 2, 0), ("player", 1, 1), ("contract", 2, 0))
    )
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], verdict="passed")

    assert guard.main_with_decision(report, MANIFEST, decision) == 1


def test_a_pool_run_with_every_suite_passes(tmp_path):
    guard = _load()
    report = _report(
        tmp_path, _suites(("governance", 2, 0), ("curation", 2, 0), ("browser", 2, 0), ("player", 1, 0), ("contract", 2, 0))
    )
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], verdict="passed")

    assert guard.main_with_decision(report, MANIFEST, decision) == 0


def test_a_pool_run_without_the_image_suite_passes_and_says_so_by_name(tmp_path, capsys):
    """CI never asks the pool for the image suite (`NOT_CI`), so a pool run lacks it, by name and with why."""
    guard = _load()
    report = _report(
        tmp_path, _suites(("governance", 2, 0), ("curation", 2, 0), ("browser", 2, 0), ("player", 1, 0), ("contract", 2, 0))
    )
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], verdict="passed")

    assert guard.main_with_decision(report, MANIFEST, decision) == 0
    assert f"::warning::the image suite was not asked for: it {_NOT_CI['image']}" in capsys.readouterr().out


def test_a_pool_run_may_lack_only_the_suites_ci_never_asks_for(tmp_path, capsys, monkeypatch):
    """The excuse is `NOT_CI`'s by name: with it empty, the same pool run fails on the image suite."""
    guard = _load()
    report = _report(
        tmp_path, _suites(("governance", 2, 0), ("curation", 2, 0), ("browser", 2, 0), ("player", 1, 0), ("contract", 2, 0))
    )
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], verdict="passed")
    decider = guard._decider()
    monkeypatch.setattr(decider, "NOT_CI", {})
    monkeypatch.setattr(guard, "_decider", lambda: decider)

    assert guard.main_with_decision(report, MANIFEST, decision) == 1
    assert "these suites ran no test: image (not in the report)" in capsys.readouterr().out


def test_a_pool_record_that_excuses_a_suite_fails(tmp_path, capsys):
    """Even with every suite in the report: the excuse itself is the defect, so the per-suite check cannot rescue it."""
    guard = _load()
    report = _report(
        tmp_path, _suites(("governance", 2, 0), ("curation", 2, 0), ("browser", 2, 0), ("player", 1, 0), ("contract", 2, 0))
    )
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], not_run=_EXCUSED, verdict="passed")

    assert guard.main_with_decision(report, MANIFEST, decision) == 1
    assert "a run on the pool must hold every suite" in capsys.readouterr().out


def test_a_fallback_after_a_failed_verdict_fails(tmp_path, capsys):
    guard = _load()
    _fallback_reports(tmp_path)
    decision = _decision(tmp_path, "fallback", [_INSTALLED, _FAILED_RUN, _UNAVAILABLE_RUN], _FALLBACK_REPORTS, _EXCUSED)

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "do not earn" in capsys.readouterr().out


def test_a_fallback_after_one_retryable_blip_fails(tmp_path, capsys):
    """A record whose only trouble is one unavailable run, three seconds in, has not waited out the ten minutes."""
    guard = _load()
    _fallback_reports(tmp_path)
    blip = [{**_INSTALLED, "started_s": 0, "ended_s": 1}, {**_UNAVAILABLE_RUN, "started_s": 1, "ended_s": 4}]
    decision = _decision(tmp_path, "fallback", blip, _FALLBACK_REPORTS, _EXCUSED)

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "do not earn" in capsys.readouterr().out


def test_a_fallback_that_excuses_more_than_the_browser_suite_fails(tmp_path, capsys):
    guard = _load()
    _fallback_reports(tmp_path, ("governance", "contract"))
    reports = {k: v for k, v in _FALLBACK_REPORTS.items() if k != "curation"}
    decision = _decision(tmp_path, "fallback", _EARNED, reports, {**_EXCUSED, "curation": "slow"})

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "excuses only ['browser', 'image', 'player']" in capsys.readouterr().out


def test_a_fallback_whose_suite_collected_nothing_fails(tmp_path, capsys):
    guard = _load()
    _fallback_reports(tmp_path, ("governance", "contract"))
    _fallback_reports(tmp_path, ("curation",), tests=0)
    decision = _decision(tmp_path, "fallback", _EARNED, _FALLBACK_REPORTS, _EXCUSED)

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "No tests were collected" in capsys.readouterr().out


def test_a_fallback_whose_suite_wrote_no_report_fails(tmp_path, capsys):
    guard = _load()
    _fallback_reports(tmp_path, ("governance", "curation"))
    decision = _decision(tmp_path, "fallback", _EARNED, _FALLBACK_REPORTS, _EXCUSED)

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "contract.xml does not exist" in capsys.readouterr().out


def test_a_fallback_report_named_for_another_suite_fails(tmp_path, capsys):
    """A report under the right file name must hold the suite it is named for, or one suite's tests stand in for another's."""
    guard = _load()
    _fallback_reports(tmp_path, ("governance", "curation"))
    (tmp_path / "fallback" / "contract.xml").write_text(_suites(("pytest", 2, 0)), encoding="utf-8")
    decision = _decision(tmp_path, "fallback", _EARNED, _FALLBACK_REPORTS, _EXCUSED)

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "contract (not in the report)" in capsys.readouterr().out


def test_a_record_of_nothing_ran_fails(tmp_path, capsys):
    guard = _load()
    decision = _decision(tmp_path, "none", [{**_INSTALLED, "curl_exit": 22, "http_status": 401, "detail": "refused"}])

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "::error::Nothing ran." in capsys.readouterr().out


def test_no_record_at_all_fails(tmp_path, capsys):
    guard = _load()

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, tmp_path / "decision.json") == 1
    assert "recorded no decision" in capsys.readouterr().out


def test_an_unknown_mode_fails(tmp_path, capsys):
    guard = _load()
    decision = _decision(tmp_path, "elsewhere", [_UNREACHABLE])

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    assert "none of pool, fallback and none" in capsys.readouterr().out


# -- an errored test, and a suite whose collection failed ----------------------------------
#
# The pool's guard once printed "collected 4170, ran 4170, skipped 0, failed 0, errored 1"
# and exited 0 while the whole curation suite was missing: testament reports a suite that
# could not be collected as that suite with one errored case, so the suite seemed to have
# run one test. Each shape below is copied from an observed report (2026-11-25), with the
# host, the instant and the runner's paths left out: COLLECT_FAILED from `testament run
# --junit-xml` over a curation selection under a conftest that could not be imported;
# SETUP_ERROR from the same over test_counting.py beside a test whose fixture raised;
# PYTEST_COLLECTION from pytest's own `--junitxml -o junit_suite_name=curation` (the
# fallback's command) over a module that could not be imported.

COLLECT_FAILED = (
    '<testsuite name="curation" errors="1" failures="0" skipped="0" tests="1" time="4.998">'
    '<testcase classname="curation" name="collection" time="0.000">'
    "<error message=\"E   ModuleNotFoundError: No module named 'a_module_no_one_has_written'\">"
    "collection ended without a summary (pytest crashed or the plugin did not load) (pytest exit 4)\n"
    "ImportError while loading conftest 'arrt/tests/unit/conftest.py'."
    "</error></testcase></testsuite>"
)
SETUP_ERROR = (
    '<testsuite name="curation" errors="1" failures="0" skipped="0" tests="2" time="7.105">'
    '<testcase classname="arrt.tests.unit.test_counting.TestTheHelper" name="test_the_noun_agrees[0-works]" time="0.001" />'
    '<testcase classname="arrt.tests.unit.test_zz_guard_probe" name="test_errors_in_setup" time="0.001">'
    '<error message="arrt/tests/unit/test_zz_guard_probe.py:6: RuntimeError">[setup] @pytest.fixture\n'
    "E       RuntimeError: a fixture that cannot be set up</error></testcase></testsuite>"
)
PYTEST_COLLECTION = (
    '<testsuite name="curation" errors="1" failures="0" skipped="0" tests="1" time="0.103">'
    '<testcase classname="" name="test_broken" time="0.000">'
    "<error message=\"collection failure\">ImportError while importing test module 'test_broken.py'.\n"
    "E   ModuleNotFoundError: No module named 'a_module_no_one_has_written'</error></testcase></testsuite>"
)


def _with(*suites: str) -> str:
    return "<testsuites>" + "".join(suites) + "</testsuites>"


def _ran(name: str, tests: int = 2) -> str:
    return _suites((name, tests, 0))[len("<testsuites>") : -len("</testsuites>")]


def test_a_suite_whose_collection_failed_is_refused_by_name_beside_suites_that_ran(tmp_path, capsys):
    """The pool's shape: the other suites' thousands must not carry a suite that ran nothing."""
    guard = _load()
    report = _report(tmp_path, _with(_ran("governance", 4169), COLLECT_FAILED))

    assert guard.main(report, required_suites=["governance", "curation"]) == 1
    printed = capsys.readouterr().out
    assert "errored 1" in printed
    assert "these suites ran no test: curation" in printed
    assert "::error::errored in CI: curation::collection — E   ModuleNotFoundError" in printed


def test_an_errored_test_in_a_suite_that_otherwise_ran_is_refused_by_name(tmp_path, capsys):
    guard = _load()
    report = _report(tmp_path, _with(SETUP_ERROR))

    assert guard.main(report, required_suites=["curation"]) == 1
    printed = capsys.readouterr().out
    assert "::error::errored in CI: arrt.tests.unit.test_zz_guard_probe::test_errors_in_setup" in printed
    assert "these suites ran no test" not in printed


def test_an_errored_test_is_refused_with_no_suites_named(tmp_path, capsys):
    """The live probes' call names no suite; an error there is refused all the same."""
    guard = _load()
    report = _report(tmp_path, _with(SETUP_ERROR))

    assert guard.main(report) == 1
    assert "errored in CI" in capsys.readouterr().out


def test_a_pool_run_whose_curation_suite_failed_to_collect_fails(tmp_path, capsys):
    """Through the pool record CI hands the guard, with the repository's own manifest."""
    guard = _load()
    report = _report(tmp_path, _with(_ran("governance"), COLLECT_FAILED, _ran("browser"), _ran("player", 1), _ran("contract")))
    decision = _decision(tmp_path, "pool", [_INSTALLED, _PASSED_RUN], verdict="passed")

    assert guard.main_with_decision(report, MANIFEST, decision) == 1
    assert "these suites ran no test: curation" in capsys.readouterr().out


def test_a_fallback_whose_suite_failed_to_collect_fails(tmp_path, capsys):
    """The fallback's own pytest report of a module that could not be imported."""
    guard = _load()
    _fallback_reports(tmp_path, ("governance", "contract"))
    (tmp_path / "fallback" / "curation.xml").write_text(_with(PYTEST_COLLECTION), encoding="utf-8")
    decision = _decision(tmp_path, "fallback", _EARNED, _FALLBACK_REPORTS, _EXCUSED)

    assert guard.main_with_decision(tmp_path / "all.xml", MANIFEST, decision) == 1
    printed = capsys.readouterr().out
    assert "errored in CI: test_broken — collection failure" in printed
    assert "these suites ran no test: curation" in printed
