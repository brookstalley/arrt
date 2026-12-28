"""`python -m arrt heresay`: what the queue holds, and with `--show N`, the next N payloads as they will be sent.

This is how the owner reads what would leave the machine before sending is
turned on. A thin binding over the queue's own reads (`Outbox.summary`,
`Outbox.next_waiting`), so what it prints is what the health line and the
sender read.

`python -m arrt heresay replay` marks every sent item waiting again, for after
the owner says Heresay's production store was reset (`Outbox.replay`). The
sender then sends each again in its original order under its original key,
and a fetch goes with its search's new event id. Against a Heresay that was not
reset, every item is answered as a replay and nothing is stored twice.

`python -m arrt heresay backfill [--dry-run] [--limit N] [--pace SECONDS]` reads each
museum record the Library holds once more, so the queue holds what Arrt already
holds (`arrt.library.heresay.backfill`); it is bound in `__main__`, which loads
the plugins, and this module only reads its arguments.
"""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TextIO

from arrt.counting import in_bytes
from arrt.library.heresay.backfill import DEFAULT_PACE_SECONDS
from arrt.persistence.heresay_outbox import Item, Outbox, Summary, Unusable


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(
        prog="python -m arrt heresay",
        description="Show what is queued for Heresay, and exactly what a send would make.",
    )
    command.add_argument(
        "action",
        nargs="?",
        choices=["replay"],
        help="replay: mark every item already sent waiting again, after Heresay's store was reset.",
    )
    command.add_argument(
        "--show",
        type=int,
        default=0,
        metavar="N",
        help="Also print the next N waiting items, in the order they will be sent, exactly as they will be sent.",
    )
    return command


@dataclass(frozen=True, slots=True)
class BackfillOptions:
    dry_run: bool
    limit: int | None
    pace_seconds: float


def backfill_options(arguments: Sequence[str]) -> BackfillOptions:
    """The arguments after `backfill`. Exits with usage on a negative limit or pace."""
    command = argparse.ArgumentParser(
        prog="python -m arrt heresay backfill",
        description=(
            "Read each museum record the Library holds once more through its plugin, so the queue holds it for Heresay. "
            "Whether the queue is sent is HERESAY_SEND's. Start with --dry-run."
        ),
    )
    command.add_argument(
        "--dry-run", action="store_true", help="Count the pages a run would read; ask no museum and mark nothing."
    )
    command.add_argument(
        "--limit", type=int, default=None, metavar="N", help="Read at most N pages, then stop; a later run goes on."
    )
    command.add_argument(
        "--pace",
        type=float,
        default=DEFAULT_PACE_SECONDS,
        metavar="SECONDS",
        help=f"Seconds between two reads of one plugin's museum (default {DEFAULT_PACE_SECONDS:g}).",
    )
    asked = command.parse_args(arguments)
    if asked.limit is not None and asked.limit < 0:
        command.error("--limit takes a number of pages, zero or more")
    if asked.pace < 0:
        command.error("--pace takes a number of seconds, zero or more")
    return BackfillOptions(dry_run=asked.dry_run, limit=asked.limit, pace_seconds=asked.pace)


def run(arguments: Sequence[str], *, outbox: Outbox, out: TextIO) -> int:
    """Print the queue's summary, and the next payloads when asked. 0, or 1 when the queue cannot be read."""
    asked = parser().parse_args(arguments)
    if asked.show < 0:
        parser().error("--show takes a number of items, zero or more")
    if not outbox.path.exists():
        print(f"Heresay's queue at {outbox.path} does not exist yet: nothing has been queued.", file=out)
        return 0
    if asked.action == "replay":
        try:
            replayed = outbox.replay()
        except Unusable as exc:
            print(f"Heresay's queue cannot be written, so no item was marked to go again: {exc}", file=out)
            return 1
        print(f"Marked {replayed} sent item(s) waiting again, to be sent in their original order.", file=out)
    try:
        summary = outbox.summary()
        items = outbox.next_waiting(asked.show) if asked.show else ()
    except Unusable as exc:
        print(f"Heresay's queue cannot be read: {exc}", file=out)
        return 1
    print(describe(summary, path=str(outbox.path)), file=out)
    for number, item in enumerate(items, start=1):
        print(file=out)
        print(shown(item, number=number, of=len(items)), file=out)
    return 0


def describe(summary: Summary, *, path: str) -> str:
    waiting = sum(group.count for group in summary.waiting)
    lines = [f"Heresay's queue at {path}"]
    if waiting:
        size = sum(group.size for group in summary.waiting)
        lines.append(f"Waiting: {waiting} ({in_bytes(size)}), the oldest queued {_when(summary.oldest_waiting)}")
        lines.extend(
            f"  {group.source:<12} {group.kind.value:<7} {group.count:>7}  {in_bytes(group.size):>10}  "
            f"oldest {_when(group.oldest)}"
            for group in summary.waiting
        )
    else:
        lines.append("Waiting: nothing")
    lines.append(f"Refused by Heresay: {summary.refused}")
    lines.extend(f"  {code or '(no code)':<24} {count:>7}" for code, count in summary.refused_by_code)
    lines.append(
        f"Sent: {summary.sent} ({in_bytes(summary.sent_size)} kept for a replay), "
        f"the last {_when(summary.last_sent) if summary.last_sent else 'never'}"
    )
    return "\n".join(lines)


def shown(item: Item, *, number: int, of: int) -> str:
    """One item: what it is, then its payload exactly as it will be sent."""
    head = f"# {number} of {of}: {item.kind.value} from {item.source}, queued {_when(item.queued_at)}, key {item.key}"
    head += f"\n# `reader` is sent as the id Heresay gives {item.payload.get('reader')} at release {item.release}"
    if item.search_key is not None:
        head += f"\n# `search` is filled in when it is sent, from the answer to item {item.search_key}"
    return head + "\n" + json.dumps(item.payload, indent=2, ensure_ascii=False)


def _when(moment: datetime | None) -> str:
    return "never" if moment is None else moment.strftime("%Y-%m-%d %H:%M:%S %Z")
