"""The spend ledger: what every paid call cost, who it was for, and the sums read from it.

**One class writes the ledger and every read of its rows goes through it.**
Discovery runs, Ask replies and mat colours all write here; a run's cost, a
month's figure, the unattended allowance, a Watch's cap and the Spend page all
read here. The rows are `SpendRecord`s in the same file as the runs, and a run's
row names its run, so this reads runs as well, but only to check a reference and
to add a re-search's cost back to the run it came from.

**Attribution and history, never a ceiling.** Nothing here decides whether a call
may be made: the ceiling is the provider's credit limit on the key, and a run is
halted for its budget because the provider refused, not because a sum crossed a
number. This service reaches no engine, so it cannot spend; it records what the
engines report.

**Every figure is a `SpendTotal`, and every sentence about one is its `words`.**
A call that was sent and never said what it cost (`CostStatus.UNKNOWN`) adds
nothing to a sum and is counted beside it, so a figure with any is a floor and
says "at least".

**The month is the UTC calendar month**, the boundary the provider's own limit
resets on (`arrt.library.months`).

Methods are synchronous, as the other Library services' are: the store is a local
file answering point lookups well under a millisecond.
"""

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import MAXYEAR, MINYEAR, datetime
from decimal import ROUND_DOWN, Decimal
from typing import Final

from arrt.counting import counted
from arrt.library.months import utc_month, utc_month_of
from arrt.library.services.catalogue import CatalogueService, machine_now, new_id
from arrt.persistence.discovery import DiscoveryStore
from arrt.persistence.discovery_records import CostStatus, DiscoveryRun, RunKind, SpendCategory, SpendRecord
from arrt.services.errors import NotFound, ServiceError
from arrt.services.fields import require_member
from arrt.services.store import store_write

log = logging.getLogger(__name__)

#: The last month of a calendar year.
_DECEMBER: Final[int] = 12

#: The finest figure a cost is said to: a hundredth of a cent.
_FINEST: Final[Decimal] = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class RunCost:
    """What a run spent on its own, and what asking for it cost altogether.

    The two differ because a re-search is its own run: `direct` is what this run
    was billed, and `total` adds every resolve run descended from it. "What did
    asking for Dalí cost" is the second number.

    Each figure sums the rows whose cost is known; the calls whose cost is
    unknown (`CostStatus.UNKNOWN`) are counted beside it, so a run with any
    reads as "at least" its figure.
    """

    direct: Decimal
    total: Decimal
    direct_unknown: int = 0
    total_unknown: int = 0


@dataclass(frozen=True, slots=True)
class SpendTotal:
    """What a set of spend rows says was spent, and how sure it is.

    `cost_usd` sums the rows whose cost is known. `unknown_calls` counts the
    rows of calls that were sent and never said what they cost: each may have
    been billed, so with any of them the figure is a floor, never the bill.
    """

    cost_usd: Decimal
    unknown_calls: int = 0

    @classmethod
    def of(cls, records: Iterable[SpendRecord]) -> SpendTotal:
        known = Decimal(0)
        unknown = 0
        for record in records:
            if record.cost_status is CostStatus.UNKNOWN:
                unknown += 1
            else:
                known += record.cost_usd
        return cls(cost_usd=known, unknown_calls=unknown)

    @property
    def words(self) -> str:
        """The figure in words: "$0.42", or "at least $0.42, and 2 calls whose cost is unknown".

        The figure is rounded down, so "at least" stays true of it: to the cent
        from a dollar up, grouped by thousands as the client writes a count
        ("$1,234.56"), and to a hundredth of a cent below, where a month of mat
        calls lives.

        **Something spent below the finest figure is never said as nothing**:
        rounded down it would read "$0.00", the words of a
        month with no spend, and rounded up it would name a sum nobody was
        billed. It is "under $0.0001"; with calls whose cost is unknown, the
        floor is "more than $0.00".
        """
        if 0 < self.cost_usd < _FINEST:
            if not self.unknown_calls:
                return f"under ${_FINEST}"
            figure = "more than $0.00"
        else:
            figure = _dollars(self.cost_usd)
            if not self.unknown_calls:
                return figure
            figure = f"at least {figure}"
        return f"{figure}, and {counted(self.unknown_calls, 'call')} whose cost is unknown"


def _dollars(amount: Decimal) -> str:
    """`amount` in dollars, rounded down: "$3.20", "$0.0052", "$1,234.56"."""
    cents = amount.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    if cents == amount or amount >= 1:
        return f"${cents:,.2f}"
    finer = amount.quantize(_FINEST, rounding=ROUND_DOWN).normalize()
    return f"${cents:.2f}" if finer == cents else f"${finer:f}"


class SpendService:
    """Write the spend ledger, and answer what it says was spent."""

    def __init__(
        self,
        store: DiscoveryStore,
        catalogue: CatalogueService,
        *,
        now: Callable[[], datetime] = machine_now,
        mint_id: Callable[[], str] = new_id,
    ) -> None:
        self._store = store
        #: Held to check that a mat's row names a work that exists.
        self._catalogue = catalogue
        #: The clock a row is stamped by when its writer names no instant, and
        #: what "this month" is; the source of every row's id. The defaults read
        #: the machine, as the other Library services' do.
        self._now = now
        self._mint_id = mint_id

    def record_spend(
        self,
        *,
        category: SpendCategory,
        cost_usd: Decimal,
        discovery_run_id: str | None = None,
        artwork_id: str | None = None,
        model_id: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        units: int | None = None,
        at: datetime | None = None,
        cost_status: CostStatus = CostStatus.KNOWN,
    ) -> SpendRecord:
        """Record what something cost. Attribution and history — never a ceiling.

        Nothing here reads the running total, and no state changes as a result of
        writing one. The cap is a provider-side credit limit that refuses calls
        once exhausted, and a run reaching `halted_by_budget` does so because the
        provider said so, not because a local sum crossed a number.

        The two references are alternatives rather than a hierarchy: a run's
        spend carries `discovery_run_id`, and a work's mat carries `artwork_id`.

        `cost_status` `UNKNOWN` is a call sent that never said what it cost; its
        `cost_usd` is 0 and refused otherwise, so no sum can mistake a guess for
        the provider's figure.
        """
        if cost_usd < 0:
            raise ServiceError(f"A cost cannot be negative, got {cost_usd}.")
        status = require_member(cost_status, enum=CostStatus, field="cost_status")
        if status is CostStatus.UNKNOWN and cost_usd != 0:
            raise ServiceError(
                f"A call whose cost is unknown is recorded at $0, got {cost_usd}: its figure is what nobody was told."
            )
        # Every reference is checked here rather than left to the file's foreign
        # keys: a caller gets "no discovery run with id ..." instead of a refusal
        # phrased about a constraint they cannot see.
        if discovery_run_id is not None:
            self._require_run(discovery_run_id)
        if artwork_id is not None:
            self._catalogue.get_artwork(artwork_id)
        record = SpendRecord(
            id=self._mint_id(),
            category=require_member(category, enum=SpendCategory, field="category"),
            cost_usd=cost_usd,
            occurred_at=at if at is not None else self._now(),
            discovery_run_id=discovery_run_id,
            artwork_id=artwork_id,
            model_id=model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            units=units,
            cost_status=status,
        )
        store_write(self._store.add_spend_record, record)
        if status is CostStatus.UNKNOWN:
            # The ledger says how many; the journal says which and when, for an
            # operator reconciling against the provider's own activity page.
            log.warning(
                "a paid call was sent and never said what it cost",
                extra={
                    "event": "spend.cost_unknown",
                    "spend_id": record.id,
                    "category": str(record.category),
                    "model_id": model_id,
                    "run_id": discovery_run_id,
                    "artwork_id": artwork_id,
                },
            )
        return record

    def run_cost(self, run_id: str) -> RunCost:
        """What this run was billed, and what it cost including every re-search under it.

        A re-search is its own run so that it has a handle, a status and a cancel
        of its own; the price of that is that "what did this intent cost" has to
        add the chain back up, which is what `total` is.
        """
        self._require_run(run_id)
        direct = self._spend_total(run_id)
        below = [self._spend_total(child) for child in self._descendants(run_id)]
        return RunCost(
            direct=direct.cost_usd,
            total=direct.cost_usd + sum((each.cost_usd for each in below), Decimal(0)),
            direct_unknown=direct.unknown_calls,
            total_unknown=direct.unknown_calls + sum(each.unknown_calls for each in below),
        )

    def run_summary(self, run: DiscoveryRun) -> str | None:
        """What the run record says this run was billed, in words (`SpendTotal.words`); None while it has no figure.

        The figure is the run's own (`actual_cost_usd`, written when it ends),
        and "at least" when any of its own calls never said what it cost.
        """
        if run.actual_cost_usd is None:
            return None
        unknown = self._spend_total(run.id).unknown_calls
        return SpendTotal(cost_usd=run.actual_cost_usd, unknown_calls=unknown).words

    def searches_in_run(self, run_id: str) -> int:
        """How many web searches this run has made.

        Read from the records that *price* the searches rather than counted
        separately, because a per-run search cap and the bill for that run must
        not be able to disagree about how much searching happened. Web search
        bills per call rather than per token, which is why it is its own category
        carrying a unit count at all.
        """
        self._require_run(run_id)
        return sum(
            record.units or 0
            for record in self._store.list_spend_records(run_id=run_id)
            if record.category is SpendCategory.WEB_SEARCH
        )

    def month_spend(self, *, year: int, month: int) -> SpendTotal:
        """What one calendar month, UTC, is known to have cost, and its calls whose cost is unknown.

        The month is the **UTC** calendar month rather than the operator's local
        one, because the provider's own credit limit resets at midnight UTC — a
        report on a different boundary would disagree with the only figure that
        can actually stop spending.
        """
        if not 1 <= month <= _DECEMBER:
            raise ServiceError(f"A month is 1 to 12, got {month}.")
        # The year is bounded too, so that the only input this method cannot
        # phrase a refusal for stops being the one that reaches a caller as a bare
        # stdlib ValueError through a tool boundary's "failed unexpectedly".
        if not MINYEAR <= year < MAXYEAR:
            raise ServiceError(f"A year is {MINYEAR} to {MAXYEAR - 1}, got {year}.")
        since, until = utc_month(year, month)
        return SpendTotal.of(self._store.list_spend_records(since=since, until=until))

    def month_spend_of(self, moment: datetime, counts: Callable[[DiscoveryRun], bool]) -> SpendTotal:
        """What the runs `counts` picks were billed in the UTC month `moment` falls in, and their calls whose cost is unknown.

        Read through each spend row's run, so a figure is never stored twice. A
        row with no run, or whose run is gone, counts for nothing. A call whose
        cost is unknown adds nothing to the figure and is counted beside it: the
        unattended allowance and a Watch's cap are measured against what is
        known, and their sentences say "at least".
        """
        since, until = utc_month_of(moment)
        picked: dict[str, bool] = {}
        chosen = []
        for record in self._store.list_spend_records(since=since, until=until):
            run_id = record.discovery_run_id
            if run_id is None:
                continue
            if run_id not in picked:
                run = self._store.get_run(run_id)
                picked[run_id] = run is not None and counts(run)
            if picked[run_id]:
                chosen.append(record)
        return SpendTotal.of(chosen)

    def now(self) -> datetime:
        """The instant by the clock this service stamps the ledger with: what "this month" is for its spend."""
        return self._now()

    def spend_ledger(self) -> Sequence[SpendRecord]:
        """Every spend row, newest first: what `spend_history.read` groups by month.

        Not windowed, because the store's contract is equality filters and a
        household's ledger holds a few hundred rows a year (`list_spend_records`).
        """
        return self._store.list_spend_records()

    # -- internals ------------------------------------------------------------

    def _require_run(self, run_id: str) -> DiscoveryRun:
        """The run a row or a question names, or the refusal `DiscoveryService.get_run` gives for an unknown id."""
        run = self._store.get_run(run_id)
        if run is None:
            raise NotFound(f"No Get with id {run_id!r} exists.")
        return run

    def _descendants(self, run_id: str) -> list[str]:
        """Every resolve run below this one, however deep the chain goes."""
        found: list[str] = []
        frontier = [run_id]
        while frontier:
            parent = frontier.pop()
            children = [run.id for run in self._store.list_runs(kind=RunKind.RESOLVE) if run.parent_run_id == parent]
            found.extend(children)
            frontier.extend(children)
        return found

    def _spend_total(self, run_id: str) -> SpendTotal:
        return SpendTotal.of(self._store.list_spend_records(run_id=run_id))
