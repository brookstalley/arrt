"""The server backs up as often as it is told and keeps as many generations as it is told.

`BACKUP_INTERVAL_SECONDS` and `BACKUP_KEEP` are read by `config`, handed by the
entry point to the writer and to the application, and by the application to the
schedule. Each unit test holds one step of that route; only a server started as
the operator starts it, with the values in its environment, holds the whole of
it. Both values here are far from their defaults (a day, and fourteen), so a
step that dropped either leaves this server taking one generation in the time
it was given for several, or keeping every generation it took.
"""

import time

import pytest

from arrt.art_root import MARKER_NAME
from arrt.persistence import backup

KEEP = 2
INTERVAL_SECONDS = 1
#: Passes waited for: more than `KEEP`, so retention has had generations to remove.
PASSES = KEEP + 2
#: Ample for `PASSES` passes a second apart on a busy runner; under the default
#: interval the server takes one pass in this time, not `PASSES`.
WAIT_SECONDS = 60.0


def _completed(arrt_process) -> list[dict]:
    return [event for event in arrt_process.events() if event.get("event") == "backup.completed"]


@pytest.mark.uncacheable("starts the server as a process")
def test_the_server_backs_up_every_interval_it_is_given_and_keeps_the_generations_it_is_told_to(tmp_path_factory, arrt_process):
    # A new art root, marked as `python -m arrt --init` marks one: the catalogue is the server's to create.
    (arrt_process.art_root / MARKER_NAME).write_text("a new art root, for the test", encoding="utf-8")
    backups = tmp_path_factory.mktemp("backups")
    arrt_process.environment = {
        "BACKUP_DIR": str(backups),
        "BACKUP_KEEP": str(KEEP),
        "BACKUP_INTERVAL_SECONDS": str(INTERVAL_SECONDS),
    }

    arrt_process.start()
    deadline = time.monotonic() + WAIT_SECONDS
    while len(_completed(arrt_process)) < PASSES:
        if time.monotonic() > deadline:
            pytest.fail(
                f"{len(_completed(arrt_process))} backup passes completed in {WAIT_SECONDS:.0f} s, every "
                f"{INTERVAL_SECONDS} s was asked for:\n{arrt_process.tail()}"
            )
        time.sleep(0.2)
    # The schedule's halt waits out a pass under way, so what is on disk after the stop is settled.
    arrt_process.stop()

    completed = _completed(arrt_process)
    generations = sorted(path.name for path in backups.glob(backup._GENERATION_GLOB))
    assert len(generations) == KEEP, f"BACKUP_KEEP={KEEP}, and after {len(completed)} passes {generations} are kept"
    assert completed[-1]["kept"] == KEEP
    # Each pass named its own generation, and retention removed all but the newest `KEEP` of them.
    assert sum(event["removed"] for event in completed) == len(completed) - KEEP
    assert completed[-1]["path"].endswith(generations[-1])
