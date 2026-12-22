"""The check that notices the drift probes have stopped running at all.

`assert_tests_ran.py` covers the run that happened and verified nothing. This
covers the run that never happened, which produces no report to inspect and no
skip to count — it is pure absence, and absence is indistinguishable from health
unless something goes looking.

Driven through `main` with hand-built run lists rather than against the GitHub
API, because every decision worth pinning is in how those lists are read: which
job counts for which tier, what a skipped job means, and where the boundary
between fresh and stale falls.
"""

import importlib.util
import io
import json
import pathlib
import runpy
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / ".github" / "scripts" / "check_drift_freshness.py"

NOW = datetime(2026, 8, 6, 12, 0, tzinfo=UTC)

MUSEUM = "Museum APIs (free)"
BINARY = "dezoomify-rs (free)"
#: The paid probe's job, which `api-drift.yml` no longer has: the
#: runs GitHub lists still hold it, from before.
GONE = "OpenRouter (spends money)"


def _load():
    """Import the script, which lives outside any package and has no importable name."""
    spec = importlib.util.spec_from_file_location("check_drift_freshness", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(days_ago: float, *jobs: tuple[str, str | None]) -> dict:
    """One workflow run, `days_ago` before NOW, carrying the given (job, conclusion) pairs."""
    when = NOW - timedelta(days=days_ago)
    return {
        "createdAt": when.isoformat().replace("+00:00", "Z"),
        "jobs": [{"name": name, "conclusion": conclusion} for name, conclusion in jobs],
    }


def test_the_free_tier_running_on_time_passes():
    guard = _load()
    runs = [_run(2, (MUSEUM, "success"), (BINARY, "success"))]

    assert guard.main(runs, NOW) == 0


def test_a_free_tier_that_has_never_run_fails(capsys):
    """The current state of this repo, and the first fault the check exists for.

    GitHub fires `schedule` only for workflows on the default branch, so a drift
    workflow sitting on an unmerged branch has run zero times. Nothing about that
    is visible anywhere: no red check, no absent artifact, just a workflow nobody
    has thought about since writing it.
    """
    guard = _load()

    assert guard.main([], NOW) == 1

    printed = capsys.readouterr().out
    assert "free API-drift probes have never completed" in printed
    assert "default branch" in printed, "the message must name the cause it is most likely to be"
    assert "Run workflow" in printed, "and the remedy, or it sends the reader nowhere"
    assert "That dispatch is free" in printed, "the remedy must say it costs nothing, or nobody will run it"


def test_the_free_tier_going_quiet_is_caught_though_a_later_run_held_the_paid_job(capsys):
    """A recent run is not a fresh tier: only a free job's success refreshes it.

    The runs GitHub lists still hold the paid job from before it left
    CI (the owner's ruling of 2026-11-20, CI makes no paid call). Its success
    three days ago says nothing about the weekly probes, and three Mondays have
    passed with nothing. Nor is the paid tier reported: CI no longer observes it.
    """
    guard = _load()
    runs = [_run(3, (GONE, "success")), _run(30, (MUSEUM, "success"))]

    assert guard.main(runs, NOW) == 1

    printed = capsys.readouterr().out
    assert "free API-drift probes last succeeded 30 days ago" in printed
    assert "paid" not in printed


def test_either_free_job_alone_proves_the_schedule_is_alive():
    """A museum outage must not read as a dead schedule.

    The free tier has two jobs against two unrelated dependencies. Whether a
    *probe* failed is a different question with a louder answer — an issue filed
    by `report_drift_failure.py`. This file only asks whether the cron still
    fires, and one succeeding job answers that.
    """
    guard = _load()
    runs = [_run(1, (MUSEUM, "failure"), (BINARY, "success"))]

    assert guard.main(runs, NOW) == 0


@pytest.mark.parametrize("conclusion", ["skipped", "failure", "cancelled", None])
def test_a_run_whose_tier_job_did_not_succeed_does_not_refresh_that_tier(conclusion, capsys):
    """A run's mere existence says nothing about whether it refreshed the tier: only a free job's success does.

    Counting a skipped, failed or cancelled job would let a run that verified
    nothing vouch for free probes that stopped firing weeks ago. The free tier
    has a real success behind it here, so only the recent non-success being
    miscounted could make this pass.
    """
    guard = _load()
    runs = [_run(1, (MUSEUM, conclusion)), _run(30, (MUSEUM, "success"))]

    assert guard.main(runs, NOW) == 1
    assert "free API-drift probes last succeeded 30 days ago" in capsys.readouterr().out


def test_the_boundary_is_inclusive_of_the_stated_limit():
    """Exactly at the limit is fresh; past it is not.

    Pinned because the two sides are one `>` apart and the stated number is the
    contract: "21 days" must mean a probe 21 days old still passes, or the
    documented interval is off by one from the enforced one.
    """
    guard = _load()

    at_limit = [_run(21, (MUSEUM, "success"))]
    assert guard.main(at_limit, NOW) == 0

    past_limit = [_run(21.5, (MUSEUM, "success"))]
    assert guard.main(past_limit, NOW) == 1


def test_the_thresholds_match_the_cadences_they_are_derived_from():
    """The numbers are reasoned from the crons, so the crons are where they are checked.

    Each threshold is "N missed runs of that tier". If somebody changes a cron
    without revisiting the threshold, the tier either nags on a healthy cadence
    or sleeps through several misses — and both are silent. Read from the workflow
    rather than restated here, so the two cannot drift apart.
    """
    guard = _load()
    workflow = (SCRIPT.parents[2] / ".github" / "workflows" / "api-drift.yml").read_text(encoding="utf-8")

    assert 'cron: "17 6 * * 1"' in workflow, "the free tier is no longer weekly — revisit STALE_AFTER['free']"
    # The paid tier left CI altogether, so the free tier is the one tier.
    assert workflow.count("cron:") == 1, "a second schedule: say which tier it runs, and give it a threshold"
    assert set(guard.STALE_AFTER) == set(guard.TIER_JOBS) == {"free"}

    assert guard.STALE_AFTER["free"] > timedelta(days=14), "a weekly probe must survive two ordinary misses"


def test_every_job_named_in_the_tier_map_exists_in_the_workflow():
    """Job names are the join key, and they are matched as strings.

    Renaming a job in `api-drift.yml` would silently make its tier read as
    never-run — the check would go red for a reason that has nothing to do with
    the schedule, and the message would send the operator to dispatch a workflow
    that is running perfectly well.
    """
    guard = _load()
    workflow = (SCRIPT.parents[2] / ".github" / "workflows" / "api-drift.yml").read_text(encoding="utf-8")

    for tier, names in guard.TIER_JOBS.items():
        for name in names:
            assert f'name: "{name}"' in workflow, f"{tier} maps to a job named {name!r}, which no longer exists"


def _run_the_script(monkeypatch, capsys, arguments: list[str], stdin: str) -> tuple[object, str]:
    """The script's own `__main__` block, in this process: its arguments, its stdin read and its `SystemExit`.

    What differs from a child process is the interpreter starting, which the one test
    that starts one proves; the code that reads the arguments and the pipe is run as it
    is, so a test of it can be reused from the test runner's cache.
    """
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *arguments])
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    return stopped.value.code, capsys.readouterr().out


def test_the_entry_point_reads_stdin_and_exits_nonzero():
    """The workflow pipes `gh` output in and reads the exit code — so drive both.

    Every test above calls `main` directly, which leaves the argument parsing,
    the stdin read and the `SystemExit` untested; a script whose logic is perfect
    and whose entry point is broken fails the job for no reason anyone can see in
    the output. Run as a subprocess because that is what CI does.
    """
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--now", "2026-08-06T12:00:00Z"],
        input="[]",
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "never completed successfully" in result.stdout


def test_the_entry_point_exits_zero_on_a_healthy_pair(monkeypatch, capsys):
    """The other half: a passing check must not fail the job."""
    runs = json.dumps([_run(2, (MUSEUM, "success"))])

    code, printed = _run_the_script(monkeypatch, capsys, ["--now", "2026-08-06T12:00:00Z"], runs)

    assert code == 0, printed


# -- known-blocked rows: the file's age is this check's; a blocked run's freshness is the job's -------

BLOCKED = SCRIPT.parents[1] / "known-blocked.json"
WRITTEN = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
#: The day the real rows were last renewed, which the real file is checked as of (`test_known_blocked.py`'s `RENEWED`);
#: `WRITTEN` stays the day the fixture rows below are checked as of.
RENEWED = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def _healthy_at(now: datetime) -> list[dict]:
    """Both free jobs succeeding recently, as of `now`."""
    return [
        {
            "createdAt": (now - timedelta(days=2)).isoformat().replace("+00:00", "Z"),
            "jobs": [{"name": MUSEUM, "conclusion": "success"}, {"name": BINARY, "conclusion": "success"}],
        },
    ]


def test_a_tier_whose_only_failures_are_unexpired_known_blocked_probes_counts_fresh(capsys):
    """The judge ends such a job `success`, so the tier is fresh by the conclusion it carries.

    With the real file, unexpired as of the day it was written, the check passes and says what is excused.
    """
    guard = _load()

    assert guard.main(_healthy_at(RENEWED), RENEWED, BLOCKED) == 0

    printed = capsys.readouterr().out
    assert printed.count("known-blocked: tests/live/") == 4
    assert "(#110) is excused until 2027-02-20" in printed


def test_an_expired_row_fails_the_check_naming_it_though_every_tier_is_fresh(capsys):
    """Trips on the file alone: both tiers ran on time and succeeded; only the day after the expiry differs."""
    guard = _load()
    after = datetime(2027, 2, 21, 12, 0, tzinfo=UTC)

    assert guard.main(_healthy_at(after), after, BLOCKED) == 1

    printed = capsys.readouterr().out
    assert "::error::known-blocked tests/live/test_artic_shapes_are_still_real.py::" in printed
    assert "expired on 2027-02-20" in printed


def test_a_row_refused_for_its_expiry_or_its_probe_fails_the_check_by_name(tmp_path, capsys):
    guard = _load()
    live = tmp_path / "arrt" / "tests" / "live"
    live.mkdir(parents=True)
    (live / "test_p.py").write_text("def test_probe(): pass\n")
    path = tmp_path / "known-blocked.json"
    rows = [
        {"test": "tests/live/test_p.py::test_probe", "issue": 5, "expires": "2027-06-01", "reason": "r"},
        {"test": "tests/live/test_p.py::test_renamed", "issue": 5, "expires": "2026-12-01", "reason": "r"},
    ]
    path.write_text(json.dumps({"blocked": rows}))

    assert guard.blocked_rows(path, WRITTEN, tmp_path / "arrt") == 1

    printed = capsys.readouterr().out
    assert "test_probe: expires 2027-06-01, more than 60 days after 2026-11-19" in printed
    assert "test_renamed: names test_renamed, which tests/live/test_p.py does not define" in printed


def test_without_a_blocked_file_the_tiers_alone_decide_as_before():
    guard = _load()

    assert guard.main(_healthy_at(WRITTEN), WRITTEN) == 0
    assert guard.main([], WRITTEN) == 1


def test_a_blocked_probe_does_not_make_a_never_run_tier_fresh(capsys):
    """Excusing a probe is not evidence the schedule is alive: no successful run, still a failure."""
    guard = _load()

    assert guard.main([], RENEWED, BLOCKED) == 1
    assert "have never completed successfully" in capsys.readouterr().out


def test_the_entry_point_checks_the_blocked_file_it_is_given(monkeypatch, capsys):
    runs = json.dumps(_healthy_at(RENEWED))

    fresh_code, fresh_printed = _run_the_script(
        monkeypatch, capsys, ["--now", "2026-12-22T12:00:00Z", "--blocked", str(BLOCKED)], runs
    )
    expired_code, expired_printed = _run_the_script(
        monkeypatch,
        capsys,
        ["--now", "2027-02-21T12:00:00Z", "--blocked", str(BLOCKED)],
        json.dumps(_healthy_at(datetime(2027, 2, 21, 12, 0, tzinfo=UTC))),
    )

    assert fresh_code == 0, fresh_printed
    assert expired_code == 1
    assert "expired on 2027-02-20" in expired_printed


def test_the_workflow_hands_the_freshness_check_the_blocked_file():
    workflow = (SCRIPT.parents[2] / ".github" / "workflows" / "drift-freshness.yml").read_text(encoding="utf-8")

    assert "check_drift_freshness.py --blocked .github/known-blocked.json" in workflow
