"""Whether agent work may start with nobody watching, and what such work has spent.

**The allowance is budgeting under the ceiling, not a second ceiling**
(`build-plan-unattended-settings.md`, the owner's ruling of 2026-11-09). The
ceiling stays the provider's key limit (`nonfunctional-requirements.md`); the
allowance bounds unattended work's share of the month, as the per-run search cap
bounds one run's ambition. So a run already under way may finish past it, and
the next one is refused.

**What counts is the spend of runs started unattended**, read through each
spend row's run (`InitiatedBy.UNATTENDED`), in the UTC calendar month, the
boundary the provider's limit resets on. A spend row with no run (a mat colour)
is the curator's act and never counts.

`initiated_by` stays an attribution, never an authorisation input: nothing
branches on it but this sum. Whatever starts unattended work asks `may_start`
first; nothing else does.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from arrt import clock as ambient
from arrt.library.months import utc_month_of
from arrt.library.services.discovery import SpendTotal
from arrt.library.services.settings import UNATTENDED_ALLOWANCE, UNATTENDED_WORK, SettingsService, Switch
from arrt.persistence.discovery import DiscoveryStore
from arrt.persistence.discovery_records import DiscoveryRun, InitiatedBy


def spent_in_month(store: DiscoveryStore, moment: datetime, counts: Callable[[DiscoveryRun], bool]) -> Decimal:
    """What the runs `counts` picks are known to have been billed in the UTC month `moment` falls in."""
    return spend_in_month(store, moment, counts).cost_usd


def spend_in_month(store: DiscoveryStore, moment: datetime, counts: Callable[[DiscoveryRun], bool]) -> SpendTotal:
    """What the runs `counts` picks were billed in the UTC month `moment` falls in, and their calls whose cost is unknown.

    Read through each spend row's run, so a figure is never stored twice. A row
    with no run, or whose run is gone, counts for nothing. A call whose cost is
    unknown adds nothing to the figure and is counted beside it: the allowance
    is measured against what is known, and its sentence says "at least".
    """
    since, until = utc_month_of(moment)
    picked: dict[str, bool] = {}
    chosen = []
    for record in store.list_spend_records(since=since, until=until):
        run_id = record.discovery_run_id
        if run_id is None:
            continue
        if run_id not in picked:
            run = store.get_run(run_id)
            picked[run_id] = run is not None and counts(run)
        if picked[run_id]:
            chosen.append(record)
    return SpendTotal.of(chosen)


class Refusal(StrEnum):
    """Why unattended work may not start now."""

    OFF = "off"
    NO_KEY = "no_key"
    ALLOWANCE_SPENT = "allowance_spent"


@dataclass(frozen=True)
class Standing:
    """Where unattended work stands this month, and whether a piece of it may start."""

    switched_on: bool
    allowance_usd: Decimal
    spent_usd: Decimal
    #: Why it may not start, or None when it may.
    refusal: Refusal | None
    #: One sentence for the screen and the log.
    sentence: str
    #: Calls of this month's unattended runs that were sent and never said what
    #: they cost; `spent_usd` sums the rest, so with any it is a floor.
    unknown_cost_calls: int = 0

    @property
    def remaining_usd(self) -> Decimal:
        return max(self.allowance_usd - self.spent_usd, Decimal(0))

    @property
    def summary(self) -> str:
        """What this month's unattended work spent, in words (`SpendTotal.words`): "at least" when a call's cost is unknown."""
        return SpendTotal(cost_usd=self.spent_usd, unknown_calls=self.unknown_cost_calls).words

    @property
    def may_start(self) -> bool:
        return self.refusal is None


class UnattendedAllowance:
    """Answers whether unattended work may start, from the settings and the month's spend."""

    def __init__(
        self,
        settings: SettingsService,
        store: DiscoveryStore,
        *,
        has_key: bool,
        now: Callable[[], datetime] = ambient.now,
    ) -> None:
        self._settings = settings
        self._store = store
        self._has_key = has_key
        self._now = now

    def spent_this_month(self) -> Decimal:
        """What runs started unattended are known to have been billed in this UTC calendar month."""
        return self._spend_this_month().cost_usd

    def _spend_this_month(self) -> SpendTotal:
        return spend_in_month(self._store, self._now(), lambda run: run.initiated_by is InitiatedBy.UNATTENDED)

    def spent_by_watch_this_month(self, watch_id: str) -> Decimal:
        """What the runs one Watch's passes started are known to have been billed in this UTC calendar month."""
        return self.spend_by_watch_this_month(watch_id).cost_usd

    def spend_by_watch_this_month(self, watch_id: str) -> SpendTotal:
        """What the runs one Watch's passes started were billed this UTC month, and their calls whose cost is unknown."""
        return spend_in_month(self._store, self._now(), lambda run: run.watch_id == watch_id)

    def standing(self, estimate_usd: Decimal = Decimal(0)) -> Standing:
        """Where unattended work stands, and whether a piece expected to cost `estimate_usd` may start.

        Refused when the setting is off, when there is no model key to spend
        with, when the allowance is already spent (to the cent, so a piece with
        no estimate cannot start on an allowance with nothing left), or when what
        is spent plus the estimate would pass it. An allowance of nothing refuses
        everything.
        """
        switched_on = self._settings.value(UNATTENDED_WORK) is Switch.ON
        allowance = self._settings.value(UNATTENDED_ALLOWANCE)
        spend = self._spend_this_month()
        spent = spend.cost_usd
        # What was spent, in the one writer's words (`SpendTotal.words`): "at
        # least $1.20, and 1 call whose cost is unknown" where a call's cost is
        # unknown, the figure being a floor. The allowance is a setting, said to
        # the cent as Settings › General shows it, not a cost.
        figure = spend.words
        if not switched_on:
            refusal, sentence = Refusal.OFF, "Unattended work is off, so nothing runs with nobody watching."
        elif not self._has_key:
            refusal, sentence = Refusal.NO_KEY, "There is no model key, so unattended work has nothing to spend with."
        elif allowance == 0:
            refusal = Refusal.ALLOWANCE_SPENT
            sentence = "The monthly allowance for unattended work is $0.00, so nothing runs with nobody watching."
        elif spent >= allowance or spent + estimate_usd > allowance:
            refusal = Refusal.ALLOWANCE_SPENT
            sentence = f"This month's unattended allowance of ${allowance:.2f} is spent: unattended work has spent {figure}."
        else:
            refusal = None
            sentence = f"Unattended work may run: this month's allowance is ${allowance:.2f}, of which it has spent {figure}."
        return Standing(
            switched_on=switched_on,
            allowance_usd=allowance,
            spent_usd=spent,
            refusal=refusal,
            sentence=sentence,
            unknown_cost_calls=spend.unknown_calls,
        )
