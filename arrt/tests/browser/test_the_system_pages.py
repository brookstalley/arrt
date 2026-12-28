"""System › Tasks, System › Logs and Status's *About*, in a real browser against a real server.

What each says is built through `payloads.py`, from the routes' own projections
over the services' readings, so a page is never shown an answer no server would
send. Where a test reads the real server instead, it says so.
"""

import json
from datetime import UTC, datetime

import pytest
from payloads import a_log_line, a_logs_reading, a_task, a_tasks_reading, an_about

expect = pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
).expect

COMMIT = "0a8727ca5b1e9f0c3d2e4f60718293a4b5c6d7e8"


def about(ui):
    return ui.page.locator("#view .about-reading")


def fact(panel, term):
    """The value a `facts()` list gives for `term`."""
    return panel.locator(f"dt:text-is('{term}') + dd")


# -- Status › About ------------------------------------------------------------------


def test_about_is_the_last_section_of_status_and_says_what_this_server_is(ui, a_health_reading):
    ui.serve("**/api/health", a_health_reading())
    ui.serve("**/api/system/about", an_about(commit=COMMIT))
    ui.open("#health")

    panel = about(ui)
    expect(panel.locator("h2")).to_have_text("About")
    expect(ui.page.locator("#view .panel").last).to_have_class("panel about-reading")
    expect(fact(panel, "Version")).to_have_text("0.11.0")
    expect(fact(panel, "Commit")).to_have_text(COMMIT)
    expect(fact(panel, "Running for")).to_have_text("3 hours")
    expect(fact(panel, "Python")).to_have_text("3.14.2")
    expect(fact(panel, "Player manifest")).to_have_text("Schema 2.0")
    expect(fact(panel, "Source plugins")).to_have_text("Interface 1.10")


def test_an_image_built_without_a_commit_says_so(ui, a_health_reading):
    ui.serve("**/api/health", a_health_reading())
    ui.serve("**/api/system/about", an_about(commit=None))
    ui.open("#health")

    expect(fact(about(ui), "Commit")).to_have_text("Not recorded")


@pytest.mark.parametrize("debug", [False, True])
def test_the_art_root_is_shown_only_under_debug(ui, a_health_reading, debug):
    ui.serve("**/api/health", a_health_reading())
    ui.serve("**/api/system/about", an_about(art_root="/srv/the-art-root"))
    ui.open(f"{'?debug' if debug else ''}#health")

    expect(fact(about(ui), "Version")).to_have_text("0.11.0")
    expect(fact(about(ui), "Art root")).to_have_count(1 if debug else 0)
    if not debug:
        expect(ui.view).not_to_contain_text("/srv/the-art-root")


def test_an_about_that_cannot_be_read_leaves_the_rest_of_status_standing(ui, a_health_reading):
    ui.serve("**/api/health", a_health_reading())
    ui.serve("**/api/system/about", (500, {"detail": "the version could not be read"}))
    ui.open("#health")

    expect(about(ui)).to_contain_text("This server's version and uptime could not be read", use_inner_text=True)
    expect(ui.page.locator("#view .troubles, #view .panel").first).to_be_visible()
    expect(ui.page.locator("#view .not-shown")).to_have_count(0)


def test_about_from_the_real_server_names_its_version(ui, seeded_service):
    """Unstubbed: the page reads the server the suite runs, which was built with no commit."""
    ui.open("#health")

    expect(fact(about(ui), "Commit")).to_have_text("Not recorded")
    expect(fact(about(ui), "Version")).not_to_be_empty()


# -- System › Tasks ------------------------------------------------------------------


def test_each_task_says_how_its_last_pass_went_and_a_failed_one_says_why(ui):
    ui.serve(
        "**/api/system/tasks",
        a_tasks_reading(
            a_task(
                outcome="failed",
                detail="[Errno 28] No space left on device",
                next_due_at=datetime(2026, 12, 23, 8, 0, tzinfo=UTC),
            ),
            a_task(
                "acquisition_queue",
                title="Fetching images",
                schedule="Every 30 seconds",
                wakes_early=True,
                outcome="ok",
                detail="Nothing waited",
                seconds=0.2,
                next_due_at=datetime(2026, 12, 22, 8, 0, 30, tzinfo=UTC),
            ),
            a_task("topic_sweep", title="Topic sweep", schedule="Every hour"),
        ),
    )
    ui.open("#tasks")

    expect(ui.page.locator("#view h1")).to_have_text("Tasks")
    rows = ui.page.locator("#view tbody tr")
    expect(rows).to_have_count(3)
    backup, queue, sweep = rows.nth(0), rows.nth(1), rows.nth(2)
    expect(backup.locator("td[data-label='Outcome']")).to_have_text("▲ Failed", use_inner_text=True)
    expect(backup.locator("td[data-label='What it did']")).to_have_text("[Errno 28] No space left on device")
    expect(backup.locator("td[data-label='Took']")).to_have_text("2 seconds")
    expect(queue.locator("td[data-label='Outcome']")).to_have_text("● Done", use_inner_text=True)
    expect(queue.locator("td[data-label='Took']")).to_have_text("Under a second")
    expect(queue.locator("td[data-label='Next run']")).to_contain_text("By ")
    expect(backup.locator("td[data-label='Next run']")).not_to_contain_text("By ")
    expect(sweep.locator("td[data-label='Last run']")).to_have_text("Not run yet")
    expect(sweep.locator("td[data-label='Next run']")).to_have_text("None due")


def test_a_pass_still_running_says_since_when(ui):
    ui.serve("**/api/system/tasks", a_tasks_reading(a_task(running=True)))
    ui.open("#tasks")

    row = ui.page.locator("#view tbody tr").first
    expect(row.locator("td[data-label='Last run']")).to_contain_text("Running since ")
    expect(row.locator("td[data-label='Outcome']")).to_have_text("Running")


def test_tasks_is_read_only(ui):
    ui.serve("**/api/system/tasks", a_tasks_reading(a_task(outcome="ok", detail="Copied the catalogue")))
    ui.open("#tasks")

    expect(ui.page.locator("#view tbody tr")).to_have_count(1)
    expect(ui.page.locator("#view button, #view input, #view select")).to_have_count(0)


def test_a_server_running_no_job_says_so(ui):
    ui.serve("**/api/system/tasks", a_tasks_reading())
    ui.open("#tasks")

    expect(ui.page.locator("#view .empty-lead")).to_have_text("No background job runs on this server.")


def test_tasks_that_cannot_be_read_say_why(ui):
    ui.serve("**/api/system/tasks", (500, {"detail": "the board is unreachable"}))
    ui.open("#tasks")

    expect(ui.page.locator("#error")).to_be_visible()
    expect(ui.page.locator("#view .not-shown")).to_have_count(1)


# -- System › Logs -------------------------------------------------------------------


def two_lines():
    return a_logs_reading(
        a_log_line(
            "GET https://museum.example/api?… failed",
            level="WARNING",
            logger="arrt.library.acquisition",
            event="acquisition.failed",
            fields={"work_id": "w-1"},
            at=datetime(2026, 12, 22, 9, 5, tzinfo=UTC),
        ),
        a_log_line("Backed up the catalogue", event="backup.done"),
        held=1234,
    )


def test_logs_lists_the_newest_lines_first_with_their_columns(ui):
    ui.serve("**/api/system/logs*", two_lines())
    ui.open("#logs")

    expect(ui.page.locator("#view h1")).to_have_text("Logs")
    expect(ui.page.locator("#view .page-facts")).to_have_text(
        "1,234 lines since this server started, at most the newest 2,000.", use_inner_text=True
    )
    rows = ui.page.locator("#view tbody tr")
    expect(rows.locator("td[data-label='Message']")).to_have_text(
        ["GET https://museum.example/api?… failed", "Backed up the catalogue"]
    )
    expect(rows.first.locator("td[data-label='Level']")).to_have_text("Warning")
    expect(rows.first.locator("td[data-label='Component']")).to_have_text("arrt.library.acquisition")
    expect(rows.first.locator("td[data-label='Event']")).to_have_text("acquisition.failed")
    expect(ui.page.locator("#view th")).to_have_text(["Time", "Level", "Component", "Event", "Message"])
    # A line's own fields are debug's: without the flag no cell carries them.
    expect(ui.page.locator("#view .raw-details")).to_have_count(0)


def test_a_line_s_own_fields_are_debug_s(ui):
    ui.serve("**/api/system/logs*", two_lines())
    ui.open("?debug#logs")

    first = ui.page.locator("#view tbody tr").first
    expect(ui.page.locator("#view th").last).to_have_text("Fields")
    first.locator("summary").click()
    expect(first.locator(".log-fields")).to_have_text(json.dumps({"work_id": "w-1"}, indent=2))


def test_choosing_a_level_asks_for_it_and_is_an_address(ui):
    ui.serve("**/api/system/logs*", two_lines())
    ui.open("#logs")
    expect(ui.page.locator("#view .log-levels a[aria-current='page']")).to_have_text("Everything")

    ui.page.locator("#view .log-levels a", has_text="Warnings and errors").click()

    ui.page.wait_for_function("() => window.location.hash === '#logs?level=WARNING'")
    expect(ui.page.locator("#view .log-levels a[aria-current='page']")).to_have_text("Warnings and errors")
    assert any("/api/system/logs?level=WARNING" in url for url in ui.requests)


def test_nothing_logged_says_so(ui):
    ui.serve("**/api/system/logs*", a_logs_reading())
    ui.open("#logs?level=ERROR")

    expect(ui.page.locator("#view .empty-lead")).to_have_text("Nothing at errors has been logged since this server started.")


def test_logs_from_the_real_server_are_listed(ui, seeded_service):
    """Unstubbed: the real route over the process's ring, which holds what the suite's server logged."""
    ui.open("#logs")

    expect(ui.page.locator("#view h1")).to_have_text("Logs")
    expect(ui.page.locator("#view .page-facts")).to_contain_text("since this server started")
