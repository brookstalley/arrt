"""How a discovery run is scored, on recorded and hand-built completions. Free: nothing here reaches a provider or a registry.

The numbers the paid run records are these scorers', so a scorer that answered
yes to everything would be a wrong finding rather than a failing run. Each one
is given a run it must score yes and one it must score no.
"""

import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from discovery import (
    CANDIDATES,
    DEFAULT_MODEL_REPS,
    INTENTS,
    SEARCH_ENGINE,
    DiscoveryRun,
    Resolved,
    client_for,
    counted_usd,
    holders_cited,
    in_period,
    passed,
    plan,
    plan_bound_usd,
    record,
    resolve,
    run_bound_usd,
    run_phase_one,
    score,
)
from eval_spend import SPEND_SWITCH, NotAuthorised, authorise

from arrt.config import DEFAULT_DISCOVERY_MODEL, DEFAULT_DISCOVERY_SEARCH_RESULTS
from arrt.library.discovery.engine import ProposedWork
from arrt.library.discovery.openrouter import Citation
from arrt.library.registry import (
    ItemId,
    RegistryCreator,
    RegistryText,
    RegistryUnavailable,
    RegistryWork,
    RegistryWorkMatch,
)

CORPUS = Path(__file__).resolve().parents[3] / ".prawduct" / "artifacts" / "procurement-corpus.md"
INTENT = {intent.id: intent for intent in INTENTS}
LICHTENSTEIN = INTENT["lichtenstein_1963"]

WHAAM = RegistryWorkMatch(
    qid=ItemId("Q3567592"),
    title=RegistryText("Whaam!"),
    sitelinks=40,
    creator=RegistryCreator(qid=ItemId("Q151679"), name=RegistryText("Roy Lichtenstein")),
)
DROWNING = RegistryWorkMatch(
    qid=ItemId("Q5308687"),
    title=RegistryText("Drowning Girl"),
    sitelinks=20,
    creator=RegistryCreator(qid=ItemId("Q151679"), name=RegistryText("Roy Lichtenstein")),
)

#: When a recorded line says it was made: the record takes its moment from its caller.
MOMENT = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


class Registry:
    """The two questions scoring asks, answered from a table; `unavailable` makes it fail as Wikidata does."""

    def __init__(self, matches=(), years=None, *, unavailable=False):
        self.matches = list(matches)
        self.years = years or {}
        self.unavailable = unavailable
        self.searched: list[list[str]] = []

    def works_matching(self, words, *, prefix, limit):
        if self.unavailable:
            raise RegistryUnavailable("Wikidata timed out")
        self.searched.append(list(words))
        return self.matches[:limit]

    def work(self, qid):
        return RegistryWork(qid=qid, title=RegistryText(qid), sitelinks=0, year=self.years.get(qid))


def cited(*urls: str) -> tuple[Citation, ...]:
    return tuple(Citation(url=url, title="", content="") for url in urls)


def run_of(intent, works=(), citations=(), *, failure=None) -> DiscoveryRun:
    return DiscoveryRun(
        intent=intent, model="m", works=tuple(works), citations=tuple(citations), cost_usd=Decimal(0), failure=failure
    )


# -- the scored set is the corpus's ---------------------------------------------


def _part_a_rows() -> dict[int, tuple[str, str]]:
    """Part A's table, by row number: the work cell and the QID cell, as the artifact writes them."""
    text = CORPUS.read_text(encoding="utf-8")
    start, end = text.index("## Part A — Procurement"), text.index("## Part B — Discovery")
    rows = {}
    for line in text[start:end].splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells[0].isdigit():
            rows[int(cells[0])] = (cells[2], cells[3])
    return rows


def test_every_row_an_intent_names_is_the_part_a_row_of_that_number():
    rows = _part_a_rows()
    assert len(rows) == 59, "the Part A table was not read whole"
    for intent in INTENTS:
        for row in intent.rows:
            work, qids = rows[row.number]
            assert re.findall(r"Q\d+", qids)[:1] == [row.qid], f"{intent.id}: row {row.number} is {qids}, not {row.qid}"
            assert row.holder in f"{work} {qids}", f"{intent.id}: row {row.number} does not name {row.holder}: {work}"


def test_the_scored_set_is_about_twenty_intents_each_with_a_holder_and_an_item():
    assert 18 <= len(INTENTS) <= 22
    assert len(INTENT) == len(INTENTS), "two intents share an id, so their records cannot be told apart"
    assert all(intent.rows and intent.expected for intent in INTENTS)


# -- holders cited --------------------------------------------------------------


def test_a_citation_on_the_holders_domain_or_a_subdomain_of_it_cites_the_holder():
    found = holders_cited(LICHTENSTEIN, cited("https://www.tate.org.uk/art/artworks/lichtenstein-whaam-t00897"))

    assert found == {"Tate"}


def test_a_citation_elsewhere_does_not_cite_the_holder_even_on_a_lookalike_host():
    found = holders_cited(
        LICHTENSTEIN,
        cited("https://en.wikipedia.org/wiki/Whaam!", "https://notmoma.org/drowning-girl", "https://tate.org.uk.example.com/"),
    )

    assert found == frozenset()


# -- resolution -----------------------------------------------------------------


def test_a_proposal_resolves_to_the_match_with_its_title_and_artist_under_the_products_identity():
    registry = Registry([DROWNING, WHAAM], years={"Q3567592": 1963})
    proposal = ProposedWork(title="Whaam! (1963)", artist="roy lichtenstein", rationale="r")

    (resolved,) = resolve([proposal], registry)

    assert (resolved.qid, resolved.year) == ("Q3567592", 1963)
    assert registry.searched == [["Whaam", "1963", "roy", "lichtenstein"]]


def test_a_match_by_another_artist_or_with_no_recorded_creator_does_not_resolve_a_proposal():
    other = RegistryWorkMatch(
        qid=ItemId("Q1"),
        title=RegistryText("Whaam!"),
        sitelinks=1,
        creator=RegistryCreator(qid=ItemId("Q2"), name=RegistryText("Another Painter")),
    )
    nobody = RegistryWorkMatch(qid=ItemId("Q3"), title=RegistryText("Whaam!"), sitelinks=1)
    proposal = ProposedWork(title="Whaam!", artist="Roy Lichtenstein", rationale="r")

    (resolved,) = resolve([proposal], Registry([other, nobody]))

    assert resolved.qid is None


def test_a_registry_that_cannot_answer_is_scored_as_unknown_not_as_nothing_resolved():
    proposal = ProposedWork(title="Whaam!", artist="Roy Lichtenstein", rationale="r")

    found = score(run_of(LICHTENSTEIN, [proposal]), Registry(unavailable=True))

    assert found.registry_unavailable == "Wikidata timed out"
    assert found.period is None


# -- in period ------------------------------------------------------------------


def test_a_resolved_work_the_registry_dates_inside_the_intents_period_is_in_period():
    entries = [Resolved(ProposedWork(title="Whaam!", rationale="r"), "Q3567592", 1963)]

    assert in_period(LICHTENSTEIN, entries) == (1, 0)


def test_a_work_dated_outside_the_period_is_counted_outside_and_an_undated_or_unresolved_one_not_at_all():
    work = ProposedWork(title="t", rationale="r")
    entries = [Resolved(work, "Q1", 1961), Resolved(work, "Q2", None), Resolved(work, None, 1963)]

    assert in_period(LICHTENSTEIN, entries) == (0, 1)
    assert in_period(INTENT["richter"], entries) is None, "an intent that names no period has nothing to be in"


# -- a whole run, through the server's engine -----------------------------------

ANSWER = {
    "strategy": "Searched for Lichtenstein's 1963 comic paintings.",
    "works": [
        {"title": "Whaam!", "artist": "Roy Lichtenstein", "rationale": "The 1963 diptych.", "source_found": True},
        {"title": "Drowning Girl", "artist": "Roy Lichtenstein", "rationale": "From 1963.", "source_found": False},
    ],
}


def completion_payload(content: str, *, cost: str = "0.00172", urls=("https://www.tate.org.uk/art/artworks/t00897",)):
    """A searched phase-1 completion in the shape `openrouter-api-findings.md` records."""
    return {
        "model": DEFAULT_DISCOVERY_MODEL,
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "content": content,
                    "annotations": [
                        {
                            "type": "url_citation",
                            "url_citation": {"url": url, "title": "Whaam!", "content": "Roy Lichtenstein, Whaam!, 1963, Tate."},
                        }
                        for url in urls
                    ],
                },
            }
        ],
        "usage": {
            "prompt_tokens": 3400,
            "completion_tokens": 900,
            "cost": cost,
            "cost_details": {"upstream_inference_cost": "0.00072"},
        },
    }


def recorded(payload):
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, text=json.dumps(payload))

    return httpx.Client(transport=httpx.MockTransport(handler)), sent


def test_a_run_asks_the_products_engine_on_the_pinned_search_engine_and_is_scored_from_what_came_back():
    http, sent = recorded(completion_payload(json.dumps(ANSWER)))
    registry = Registry([WHAAM, DROWNING], years={"Q3567592": 1963, "Q5308687": 1963})

    run = run_phase_one(LICHTENSTEIN, client_for("some/model", "key", http=http))
    found = score(run, registry)

    (body,) = sent
    assert body["model"] == "some/model"
    assert body["plugins"] == [{"id": "web", "max_results": DEFAULT_DISCOVERY_SEARCH_RESULTS, "engine": SEARCH_ENGINE}]
    assert SEARCH_ENGINE == "parallel"
    assert LICHTENSTEIN.text in body["messages"][0]["content"]
    assert run.failure is None
    assert run.cost_usd == Decimal("0.00172")
    assert [work.source_confirmed for work in run.works] == [True, False]
    assert run.citations[0].content == "Roy Lichtenstein, Whaam!, 1963, Tate."
    assert found.holders == {"Tate"}
    assert found.found == {"Q3567592", "Q5308687"}
    assert found.period == (2, 0)
    assert passed(found)


def test_a_run_whose_answer_cannot_be_read_fails_with_its_cost_kept_and_does_not_pass():
    http, _ = recorded(completion_payload('{"works": [', cost="0.0009"))

    run = run_phase_one(LICHTENSTEIN, client_for("some/model", "key", http=http))
    found = score(run, Registry())

    assert run.failure is not None
    assert "EngineFailure" in run.failure
    assert run.cost_usd == Decimal("0.0009")
    assert not passed(found)


def test_a_run_that_cites_the_holder_and_proposes_none_of_the_rows_works_does_not_pass():
    other = ProposedWork(title="Look Mickey", artist="Roy Lichtenstein", rationale="r")

    found = score(run_of(LICHTENSTEIN, [other], cited("https://www.tate.org.uk/x")), Registry([WHAAM]))

    assert found.holders == {"Tate"}
    assert not found.found
    assert not passed(found)


def test_the_record_carries_the_engine_the_cost_and_what_was_found():
    lines: list[str] = []
    http, _ = recorded(completion_payload(json.dumps(ANSWER)))
    run = run_phase_one(LICHTENSTEIN, client_for("some/model", "key", http=http))

    line = record(score(run, Registry([WHAAM])), rep=2, at=MOMENT, sink=lines.append)

    assert json.loads(lines[0]) == line
    assert (line["search_engine"], line["rep"], line["cost_usd"], line["found"]) == ("parallel", 2, "0.00172", ["Q3567592"])
    assert line["passed"] is True


# -- what the paid run may spend ------------------------------------------------


def test_the_plan_runs_the_default_three_times_and_each_candidate_once_per_intent():
    runs = plan(CANDIDATES)

    assert len(runs) == len(INTENTS) * (DEFAULT_MODEL_REPS + len(CANDIDATES) - 1)
    assert len({run.id for run in runs}) == len(runs)


def test_a_runs_bound_is_the_products_estimate_at_the_models_price_and_is_above_a_measured_run():
    # A real phase-1 run on the default model billed about $0.0060 on the pinned
    # engine (`openrouter-api-findings.md` § What the discovery run found).
    assert run_bound_usd(DEFAULT_DISCOVERY_MODEL) > Decimal("0.0060")
    assert run_bound_usd("google/gemini-3.8-flash") > run_bound_usd(DEFAULT_DISCOVERY_MODEL)
    # $9.26 at the pinned engine's fee as measured on 2026-12-22 ($0.005 a
    # search); the run of that day was quoted $3.18, at the $0.001 recorded then.
    # The bound is what an owner ordering the plan is quoted, so a change to it is
    # one they hear of.
    assert Decimal(9) < plan_bound_usd(plan(CANDIDATES)) < Decimal(10), "the whole plan's bound is what the owner is quoted"


def test_a_model_with_no_recorded_price_is_refused_before_anything_is_sent():
    with pytest.raises(NotAuthorised, match="No price is recorded for 'someone/new'"):
        plan_bound_usd(plan(["someone/new"]))


@pytest.mark.parametrize("value", [None, "", "zero", "0", "-1", "NaN"])
def test_no_run_starts_without_a_positive_amount_authorised_and_the_refusal_says_the_bound(value):
    environ = {} if value is None else {SPEND_SWITCH: value}

    with pytest.raises(NotAuthorised, match=r"(?i)may spend up to \$1\.2345.*nothing was sent"):
        authorise(Decimal("1.2345"), environ)


def test_an_authorised_run_stops_before_a_call_that_could_take_it_past_the_amount():
    ledger = authorise(Decimal(3), {SPEND_SWITCH: "0.05"})

    assert ledger.refusal(Decimal("0.04")) is None
    ledger.add(Decimal("0.02"))
    assert ledger.refusal(Decimal("0.03")) is None
    assert "0.0200 of the $0.05 authorised" in ledger.refusal(Decimal("0.031"))


def test_a_run_that_said_its_cost_is_counted_at_that_cost():
    http, _ = recorded(completion_payload(json.dumps(ANSWER)))

    run = run_phase_one(LICHTENSTEIN, client_for(DEFAULT_DISCOVERY_MODEL, "key", http=http))

    assert not run.cost_unknown
    assert counted_usd(run) == Decimal("0.00172")


def test_a_run_whose_call_never_said_its_cost_is_counted_at_its_whole_bound():
    """A call sent and not costed may have been billed, so the ledger must not read it as free."""
    http = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="not an answer")))

    run = run_phase_one(LICHTENSTEIN, client_for(DEFAULT_DISCOVERY_MODEL, "key", http=http))

    assert run.failure is not None
    assert run.cost_unknown
    assert run.cost_usd == Decimal(0)
    assert counted_usd(run) == run_bound_usd(DEFAULT_DISCOVERY_MODEL) > 0
