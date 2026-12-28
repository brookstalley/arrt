"""Which model phase 1 should ask: each intent in `discovery.py`, on the default and the candidates, scored.

**It spends, so it refuses to start unless told how much it may.** Deselected by
default (`llm_eval`); selected, it prints the whole plan's bound before its first
call and sends nothing unless `ART_EVAL_SPEND_USD` names the most it may spend.
A call is sent only while the spend so far plus that call's bound stays within
that amount, so a smaller amount ends the run early instead of overspending
(`tools/eval_spend.py`). It also needs `OPENROUTER_API_KEY`, and reaches
Wikidata (free) to resolve what was proposed. The command and the bound are in
`docs/testing.md` § The live suites.

**It records more than it asserts.** Set `ART_EVAL_RECORD` to a file and each run
appends its holders cited, works found and resolved, period, cost and the
`source_found` it scored there; `openrouter-api-findings.md` is written from
those lines. `ART_EVAL_MODELS` (comma-separated) measures other models than the
default and the candidates.
"""

import os
import sys
from datetime import UTC, datetime

import httpx
import pytest
from discovery import (
    client_for,
    counted_usd,
    models_measured,
    passed,
    plan,
    plan_bound_usd,
    record,
    run_bound_usd,
    run_phase_one,
    score,
)
from eval_spend import NotAuthorised, authorise

from arrt.library.registry.wikidata import WikidataRegistry

pytestmark = pytest.mark.llm_eval

#: Read at collection, which sends nothing: the plan is a list of names.
PLAN = plan(models_measured(os.environ))

#: Who Wikidata is told is asking, as the live suites tell it.
USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt) bot"


@pytest.fixture(scope="module")
def ledger(request):
    """The plan's bound, said before anything is sent, and the amount authorised against it, or a refusal."""
    try:
        bound = plan_bound_usd(PLAN)
        said = f"discovery evaluation: {len(PLAN)} runs, which may spend up to ${bound:.4f} in all"
        reporter = request.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(said)
        else:
            sys.stderr.write(said + "\n")
        authorised = authorise(bound, os.environ)
    except NotAuthorised as exc:
        pytest.skip(str(exc))
    if not os.environ.get("OPENROUTER_API_KEY"):
        pytest.skip("OPENROUTER_API_KEY is unset, so no model can be reached; nothing was sent")
    return authorised


@pytest.fixture(scope="module")
def registry():
    """Wikidata itself: a proposal counts as resolved only if the registry holds it."""
    client = WikidataRegistry(user_agent=USER_AGENT)
    yield client
    client.close()


@pytest.mark.parametrize("planned", PLAN, ids=[planned.id for planned in PLAN])
def test_a_model_finds_the_intents_works_and_their_holders(ledger, registry, planned):
    bound = run_bound_usd(planned.model)
    if (refusal := ledger.refusal(bound)) is not None:
        pytest.skip(f"not sent: {refusal}")

    with httpx.Client() as http:
        run = run_phase_one(planned.intent, client_for(planned.model, os.environ["OPENROUTER_API_KEY"], http=http))
    ledger.add(counted_usd(run))
    found = score(run, registry)
    # The moment the paid run really made the call: this test is never cached and never runs unasked.
    line = record(found, rep=planned.rep, at=datetime.now(UTC))

    assert run.failure is None, f"phase 1 failed: {run.failure}"
    assert found.registry_unavailable is None, f"Wikidata could not be asked: {found.registry_unavailable}"
    assert found.holders, f"no citation was on a holder's site: {line}"
    assert found.found, f"none of the intent's works was proposed: {line}"
    assert passed(found)  # the record and the test must not disagree
    # A finding about the product, not the model: this bound is the estimate a
    # curator authorises a run against, and the ledger above rests on it.
    assert run.cost_usd <= bound, f"the run cost more than the product's estimate of ${bound}: {line}"
