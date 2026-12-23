"""What a hand-run paid measurement may spend: the models' prices, the bound, and the switch that authorises it.

Two measurements read this: the discovery evaluation (`tests/eval/discovery.py`,
marker `llm_eval`) and the mat-model tool (`tools/mat_models.py`). Each prices
its whole run as a bound before the first call, says that bound, and **refuses to
start unless `ART_EVAL_SPEND_USD` names the most the person running it will
spend.** Collecting the tests, importing the module or running the tool with no
switch sends nothing. While a run goes, a call is sent only if the spend so far
plus that call's bound stays within the amount authorised, so an amount below the
whole bound ends the run early rather than overspending.

**Prices are a dated snapshot, not the bill.** The candidates' rows were read
from OpenRouter's `/api/v1/models` on `PRICES_READ`. Prices move: re-read the
list (a free, unauthenticated GET) before a run and correct a row that moved.
What a run actually spent is the provider's own `usage.cost`, which every record
carries; these figures only bound it. The discovery default is priced from the
product's own configuration, the figure a curator's estimate is built from, so
this file holds no second opinion about the model that ships.
"""

import sys
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from arrt.config import (
    DEFAULT_DISCOVERY_MODEL,
    DEFAULT_INPUT_COST_USD_PER_MTOK,
    DEFAULT_OUTPUT_COST_USD_PER_MTOK,
)

#: The switch. Its value is a number of US dollars: the most the run may spend.
SPEND_SWITCH: Final[str] = "ART_EVAL_SPEND_USD"

#: When the candidates' rows were read from the provider's model list.
PRICES_READ: Final[str] = "2026-12-22"


@dataclass(frozen=True, slots=True)
class Price:
    """A model's price per million tokens, in USD, each way."""

    input_usd_per_mtok: Decimal
    output_usd_per_mtok: Decimal

    def call_usd(self, *, input_tokens: int, output_tokens: int) -> Decimal:
        """What one call consuming these many tokens costs at this price."""
        return (input_tokens * self.input_usd_per_mtok + output_tokens * self.output_usd_per_mtok) / 1_000_000


PRICES: Final[Mapping[str, Price]] = {
    DEFAULT_DISCOVERY_MODEL: Price(Decimal(DEFAULT_INPUT_COST_USD_PER_MTOK), Decimal(DEFAULT_OUTPUT_COST_USD_PER_MTOK)),
    # The mat default, chosen 2026-08-03 (`openrouter-api-findings.md` § The vision call).
    "qwen/qwen3.7-flash": Price(Decimal("0.030"), Decimal("0.130")),
    # The candidates the owner listed on 2026-10-02.
    "deepseek/deepseek-v4.1-flash": Price(Decimal("0.130"), Decimal("0.590")),
    "qwen/qwen3.8-flash": Price(Decimal("0.150"), Decimal("0.470")),
    "google/gemini-3.8-flash": Price(Decimal("0.825"), Decimal("4.125")),
    "google/gemini-3.5-flash-lite": Price(Decimal("0.300"), Decimal("2.500")),
    "openai/gpt-6-luna": Price(Decimal("0.100"), Decimal("0.500")),
}


class NotAuthorised(Exception):
    """The run was not started: no model can be priced, or nobody authorised what it may spend."""


def price_of(model: str) -> Price:
    """The model's price, or a refusal naming this file, which is where a price is added."""
    try:
        return PRICES[model]
    except KeyError:
        raise NotAuthorised(
            f"No price is recorded for {model!r}, so the run cannot say what it may spend, and nothing was sent. "
            f"Add its row to tools/eval_spend.py from OpenRouter's /api/v1/models (the rows there were read "
            f"{PRICES_READ})."
        ) from None


@dataclass(slots=True)
class Ledger:
    """What a run has spent against what was authorised, asked before each call."""

    authorised_usd: Decimal
    spent_usd: Decimal = Decimal(0)

    def refusal(self, bound_usd: Decimal) -> str | None:
        """Why the next call, which may cost up to `bound_usd`, is not sent; None when it may be."""
        if self.spent_usd + bound_usd > self.authorised_usd:
            return (
                f"the next call may cost up to ${bound_usd:.4f}, and ${self.spent_usd:.4f} of the "
                f"${self.authorised_usd} authorised by {SPEND_SWITCH} is spent"
            )
        return None

    def add(self, cost_usd: Decimal) -> None:
        self.spent_usd += cost_usd


def authorise(bound_usd: Decimal, environ: Mapping[str, str]) -> Ledger:
    """A ledger for a run whose whole bound is `bound_usd`, or a refusal saying the bound and the switch.

    The refusal is the message a person reads before anything is sent, so it
    carries the figure they are deciding on.
    """
    said = environ.get(SPEND_SWITCH, "").strip()
    stated = f"This run may spend up to ${bound_usd:.4f} (a bound: real runs spend less)."
    if not said:
        raise NotAuthorised(f"{stated} Nothing was sent. Set {SPEND_SWITCH} to the most you will spend, in USD, to start it.")
    try:
        amount = Decimal(said)
    except InvalidOperation:
        raise NotAuthorised(f"{stated} {SPEND_SWITCH}={said!r} is not a number of dollars; nothing was sent.") from None
    if not amount.is_finite() or amount <= 0:
        raise NotAuthorised(f"{stated} {SPEND_SWITCH}={said!r} authorises nothing; nothing was sent.")
    return Ledger(authorised_usd=amount)
