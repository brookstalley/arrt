"""Running a discovery run: the gate, the estimate, the cap, and what is skipped.

Driven through the runner rather than the record layer, because the record layer
already has tests that pass with every one of these decisions deleted. What is
under test here is which numbers reach those methods and what happens to an
engine's answer on the way in.

Phase 1 runs on the calling thread in these tests — see the `runner` fixture. The
threaded path is exercised where its behaviour actually matters, against a real
server over real HTTP.
"""

import sqlite3
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from fakes import a_work, a_work_list, spent, stored_awaiting_approval, works

from arrt.library.discovery.dedup import work_dedup_key
from arrt.library.discovery.engine import BudgetExhausted, EngineFailure, ProposedWork, WorkList, unavailable_engine
from arrt.library.discovery.openrouter import OpenRouterClient
from arrt.library.discovery.phase_one import OpenRouterEngine
from arrt.library.services.runner import RUN_THREAD_NAME, DiscoveryRunner
from arrt.persistence.discovery_records import CostStatus, InitiatedBy, RunStatus, SpendCategory, Verdict
from arrt.services.errors import ServiceError


def _services_clock() -> datetime:
    raise AssertionError("the services' clock is read only inside a test (`_now_is_the_services`)")


@pytest.fixture(autouse=True)
def _now_is_the_services(shared_clock, monkeypatch):
    """`_now` reads the services' clock (`shared_clock`), so what a test writes beside them is on their time."""
    monkeypatch.setitem(globals(), "_services_clock", shared_clock)


def _now() -> datetime:
    return _services_clock()


def start(runner: DiscoveryRunner, intent: str = "Surrealist paintings with strong blues"):
    return runner.start(intent_text=intent, initiated_by=InitiatedBy.MCP_CLIENT)


# -- asking is the approval ------------------------------------------------------


@pytest.mark.parametrize("found", [3, 25, 26, 200])
def test_a_run_goes_straight_on_however_many_works_it_proposed(services, runner, engine, found):
    """No run stops for approval (the owner's ruling 3 of 2026-10-07).

    200 is the run "you asked for Dalí and I found 200 works" was written for,
    and 26 the one the retired gate stopped at 25.
    """
    engine.result = a_work_list(found)

    run = services.discovery.get_run(start(runner).id)

    assert run.status is not RunStatus.AWAITING_APPROVAL
    assert run.approval_required is False


def test_a_run_stored_awaiting_approval_still_takes_the_curators_decision(services, runner, discovery_store):
    """A run that stopped at the gate before it was removed is not stranded: approve and decline still answer it."""
    approved_id = stored_awaiting_approval(discovery_store, start(runner).id)
    declined_id = stored_awaiting_approval(discovery_store, start(runner).id)

    assert runner.approve(approved_id).run.status is RunStatus.RESOLVING_IMAGES
    assert runner.decline(declined_id).run.status is RunStatus.DECLINED
    assert services.discovery.get_run(approved_id).approval_required is True, "its history is kept"


def test_a_run_that_never_stopped_cannot_be_approved(runner, services):
    """The refusal names where the run actually is, so a caller can act on it."""
    run_id = start(runner).id
    assert services.discovery.get_run(run_id).status is RunStatus.RESOLVING_IMAGES

    with pytest.raises(ServiceError) as refusal:
        runner.approve(run_id)

    assert "resolving_images" in str(refusal.value)


# -- the estimate, at both arities ----------------------------------------------


def test_estimate_with_no_run_id_prices_asking_the_question(runner, settings):
    """Computable before anything exists, which is what makes it the number
    shown at the point of decision."""
    estimate = runner.estimate()

    assert estimate.phase == "phase_1"
    assert estimate.run_id is None
    assert estimate.cost_usd == settings.discovery_settings.phase1_estimate_usd


def test_the_phase_one_estimate_prices_the_whole_allowance_not_a_typical_run(services, engine, settings):
    """Bounded, not typical: a figure a run may freely exceed is not an estimate."""
    generous = replace(settings.discovery_settings, phase1_search_allowance=100)
    runner = DiscoveryRunner(services.discovery, services.spend, engine, generous, spawn=lambda work: work())

    priced = runner.estimate().cost_usd

    # The allowance is ten times the default, and only the search half of the
    # figure moves — which is the decomposition the two-part cap rests on.
    assert priced > settings.discovery_settings.phase1_estimate_usd
    assert priced == generous.phase1_estimate_usd


def test_estimate_with_a_run_id_returns_that_runs_stored_phase_two_figure(services, engine, settings):
    engine.result = a_work_list(4)
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())
    run_id = start(runner).id
    stored = services.discovery.get_run(run_id).estimated_cost_usd

    estimate = runner.estimate(run_id)

    assert estimate.phase == "phase_2"
    assert estimate.run_id == run_id
    assert estimate.cost_usd == stored
    # Four works, not the three a default fake would give, so an estimate built
    # from anything but this run's own count would show.
    assert stored == settings.discovery_settings.phase2_estimate_usd(4)


def test_the_stored_estimate_is_not_recomputed_under_later_prices(services, engine, settings):
    """A run reviewed later reports what it was actually authorised against."""
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())
    run_id = start(runner).id
    authorised = runner.estimate(run_id).cost_usd

    dearer = DiscoveryRunner(
        services.discovery,
        services.spend,
        engine,
        replace(settings.discovery_settings, search_cost_usd=Decimal("5.00")),
        spawn=lambda work: work(),
    )

    assert dearer.estimate(run_id).cost_usd == authorised


def test_estimate_refuses_a_run_that_has_no_phase_two_figure_yet_and_says_what_to_do(services, engine, settings):
    """A run still in phase 1 has no work count, so there is nothing to price."""
    # Phase 1 is never run at all, which is what leaves the run in the state a
    # caller would find it in while the work is still going on.
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: None)
    run_id = start(runner).id

    with pytest.raises(ServiceError) as refusal:
        runner.estimate(run_id)

    assert "resolving_works" in str(refusal.value)
    assert "estimate with no run_id" in str(refusal.value)


def test_estimating_never_spends(runner, services):
    runner.estimate()
    run_id = start(runner).id
    before = services.spend.run_cost(run_id).total

    runner.estimate()
    runner.estimate(run_id)

    assert services.spend.run_cost(run_id).total == before


# -- the search cap -------------------------------------------------------------


def test_the_allowance_is_handed_to_the_engine(runner, engine, settings):
    """The engine cannot respect a bound it was never told."""
    start(runner)

    assert engine.searched == [settings.discovery_settings.phase1_search_allowance]


def test_a_run_that_used_its_whole_allowance_says_so_rather_than_looking_complete(services, engine, settings):
    tight = replace(settings.discovery_settings, phase1_search_allowance=3, phase2_searches_per_work=0)
    engine.result = WorkList(works=works(2), spend=spent(searches=3))
    runner = DiscoveryRunner(services.discovery, services.spend, engine, tight, spawn=lambda work: work())

    view = runner.run_status(start(runner).id, wait=False)

    assert view.searches_used == 3
    assert view.search_allowance == 3
    assert view.searches_exhausted is True


def test_a_run_well_inside_its_allowance_is_not_reported_as_exhausted(runner):
    view = runner.run_status(start(runner).id, wait=False)

    assert view.searches_used == 1
    assert view.searches_exhausted is False


def test_an_engine_that_overruns_the_allowance_fails_the_run_rather_than_keeping_its_results(services, engine, settings):
    """Results bought outside the bound are not accepted quietly.

    The cap is what makes the pre-run estimate a bound rather than a guess, so an
    overrun reported as a successful run with a footnote would be the estimate
    silently ceasing to mean anything.
    """
    tight = replace(settings.discovery_settings, phase1_search_allowance=2)
    engine.result = WorkList(works=works(3), spend=spent(searches=5))
    runner = DiscoveryRunner(services.discovery, services.spend, engine, tight, spawn=lambda work: work())

    run_id = start(runner).id

    run = services.discovery.get_run(run_id)
    assert run.status is RunStatus.FAILED
    assert "5 web searches against an allowance of 2" in run.end_reason
    assert services.discovery.list_candidate_works(run_id) == []
    # The spend still lands: the searches were made and billed whether or not
    # their results were kept.
    assert services.spend.searches_in_run(run_id) == 5


def test_the_search_count_comes_from_the_records_that_price_it(services, engine, settings):
    """One number, not two. A separate tally could disagree with the bill."""
    engine.result = WorkList(works=works(2), spend=spent(searches=4))
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run_id = start(runner).id

    priced = [
        record
        for record in services.discovery._store.list_spend_records(run_id=run_id)
        if record.category is SpendCategory.WEB_SEARCH
    ]
    assert [record.units for record in priced] == [4]
    assert services.spend.searches_in_run(run_id) == 4


# -- what an engine's answer becomes ---------------------------------------------


def test_a_work_the_curator_already_rejected_is_not_proposed_again(services, engine, settings, propose):
    """Suppression is the dedup key's whole purpose, and it is silent to the run.

    Refusing the whole run would be wrong — the other works are fine — and
    proposing it again would ask the curator to decline the same painting
    forever.
    """
    # The key a run derives, rather than a spelling of it: written out, it is a
    # copy of the derivation that goes stale when the derivation changes.
    already = propose(
        "The Elephants",
        dedup_key=work_dedup_key(title="The Elephants", artist="Salvador Dalí"),
        proposed_artist="Salvador Dalí",
    )
    services.discovery.set_verdict(already.id, Verdict.REJECTED)

    engine.result = WorkList(works=(a_work("The Elephants"), a_work("Galatea of the Spheres")), spend=spent())
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run_id = start(runner).id

    proposed = [work.proposed_title for work in services.discovery.list_candidate_works(run_id)]
    assert proposed == ["Galatea of the Spheres"]


def test_phase_one_is_told_the_taste_and_the_works_already_rejected(services, engine, settings, propose):
    """Told rather than left to propose them and pay: the request carries both, and only rejections."""
    rejected = propose("The Elephants", dedup_key="dali::elephants", proposed_artist="Salvador Dalí")
    services.discovery.set_verdict(rejected.id, Verdict.REJECTED)
    unattributed = propose("Untitled", dedup_key="::untitled")
    services.discovery.set_verdict(unattributed.id, Verdict.REJECTED)
    propose("Galatea of the Spheres", dedup_key="dali::galatea", proposed_artist="Salvador Dalí")
    services.taste.set_affinity(kind="movement", value="Surrealism", sentiment="declines", open_to_more=False)
    runner = DiscoveryRunner(
        services.discovery,
        services.spend,
        engine,
        settings.discovery_settings,
        spawn=lambda work: work(),
        taste=services.taste.brief,
    )

    start(runner)

    [request] = engine.requests
    assert request.taste == "- declines movement “Surrealism”: offer no more"
    assert {(work.title, work.artist) for work in request.rejected} == {
        ("The Elephants", "Salvador Dalí"),
        ("Untitled", None),
    }


def test_the_runner_the_container_builds_tells_phase_one_the_taste(services, engine):
    """Through the shipped wiring: a runner built without the taste reader would tell phase 1 nothing."""
    services.taste.set_affinity(kind="artist", value="Klimt", sentiment="loves", open_to_more=True)

    start(services.runner)
    deadline = time.monotonic() + 5
    while not engine.requests and time.monotonic() < deadline:
        time.sleep(0.01)

    [request] = engine.requests
    assert request.taste == services.taste.brief() == "- loves artist “Klimt”: keep offering more"


def test_phase_one_with_no_taste_and_nothing_rejected_is_told_neither(runner, engine):
    start(runner)

    [request] = engine.requests
    assert (request.taste, tuple(request.rejected)) == ("", ())


def test_a_catalogue_that_cannot_be_read_for_phase_one_ends_the_run_rather_than_holding_it(services, engine, settings):
    """Reading the taste is a catalogue read before the engine is called; one that raises must still end the run."""

    def unreadable():
        raise sqlite3.OperationalError("disk I/O error")

    runner = DiscoveryRunner(
        services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work(), taste=unreadable
    )

    run = services.discovery.get_run(start(runner).id)

    assert run.status is RunStatus.FAILED
    assert engine.requests == []


def test_a_work_the_engine_names_twice_is_recorded_once(services, engine, settings):
    """A run proposes each work exactly once, whatever the engine returned."""
    engine.result = WorkList(
        works=(a_work("The Elephants"), a_work("the  elephants."), a_work("Galatea of the Spheres")),
        spend=spent(),
    )
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run_id = start(runner).id

    assert len(services.discovery.list_candidate_works(run_id)) == 2


def test_the_stored_estimate_counts_the_works_actually_proposed(services, engine, settings, propose):
    """Not what the engine said. A skipped work costs nothing to resolve."""
    already = propose(
        "The Elephants",
        dedup_key=work_dedup_key(title="The Elephants", artist="Salvador Dalí"),
        proposed_artist="Salvador Dalí",
    )
    services.discovery.set_verdict(already.id, Verdict.REJECTED)
    engine.result = WorkList(works=(a_work("The Elephants"), a_work("Galatea of the Spheres")), spend=spent())
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run_id = start(runner).id

    assert services.discovery.get_run(run_id).estimated_cost_usd == settings.discovery_settings.phase2_estimate_usd(1)


def test_each_proposed_work_carries_the_engines_reason_for_it(runner, services):
    run_id = start(runner).id

    for work in services.discovery.list_candidate_works(run_id):
        assert work.rationale
        assert work.proposed_artist == "Salvador Dalí"


def test_each_proposed_work_carries_the_engines_word_on_its_source(runner, services, engine):
    """Through the runner, so a word the engine said and nobody stored fails here."""
    engine.result = WorkList(
        works=(
            ProposedWork(title="The Elephants", rationale="Named in the search.", artist="Salvador Dalí", source_confirmed=True),
            ProposedWork(
                title="Swans Reflecting Elephants", rationale="Recalled.", artist="Salvador Dalí", source_confirmed=False
            ),
            ProposedWork(title="The Burning Giraffe", rationale="Recalled.", artist="Salvador Dalí"),
        ),
        spend=spent(searches=1),
    )
    run_id = start(runner).id

    said = {work.proposed_title: work.source_confirmed for work in services.discovery.list_candidate_works(run_id)}
    assert said == {"The Elephants": True, "Swans Reflecting Elephants": False, "The Burning Giraffe": None}


# -- how a run can end -----------------------------------------------------------


def test_a_provider_refusing_to_spend_halts_the_run_rather_than_failing_it(services, engine, settings):
    """Out of money and broken are different, and the right response differs."""
    engine.error = BudgetExhausted("Key limit exceeded (total limit).", spend=spent(tokens_usd="0.04"))
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run_id = start(runner).id

    assert services.discovery.get_run(run_id).status is RunStatus.HALTED_BY_BUDGET
    assert services.discovery.get_run(run_id).end_reason == "Key limit exceeded (total limit)."


def test_an_engine_error_fails_the_run(services, engine, settings):
    engine.error = EngineFailure("The model returned something unparseable.")
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run = services.discovery.get_run(start(runner).id)

    assert run.status is RunStatus.FAILED
    assert run.end_reason == "The model returned something unparseable."


def test_an_unexpected_error_ends_the_run_instead_of_leaving_it_looking_alive(services, engine, settings):
    """A worker that died with an exception would leave a phantom hang.

    The run would sit in a process-held state looking as though something were
    still working on it, until the next restart reconciled it — turning every
    engine bug into a run that never answers.
    """
    engine.error = ZeroDivisionError("something no engine was supposed to raise")
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run = services.discovery.get_run(start(runner).id)

    assert run.status is RunStatus.FAILED
    # The exception's own text stays in the log, which is where the run points.
    assert "something no engine" not in run.end_reason
    assert run.end_reason.startswith("Phase 1 failed unexpectedly")
    assert "server log" in run.end_reason


@pytest.mark.parametrize(
    ("error", "status"),
    [(EngineFailure(""), RunStatus.FAILED), (BudgetExhausted("   "), RunStatus.HALTED_BY_BUDGET)],
)
def test_an_ending_raised_with_no_message_still_ends_the_run_and_says_so(services, engine, settings, error, status):
    """A blank message must not become a blank reason, nor a refusal that escapes the worker.

    The service refuses a blank reason, and the runner ends a run from inside its
    own exception handlers, where that refusal would escape and leave the run in a
    process-held state with nothing working on it until a restart.
    """
    engine.error = error
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run = services.discovery.get_run(start(runner).id)

    assert run.status is status
    assert run.end_reason.strip(), "the run kept a blank reason"
    assert "without saying why" in run.end_reason


def test_spend_incurred_before_a_failure_is_still_recorded(services, engine, settings):
    """A run that broke halfway still incurred what it incurred.

    Dropping it on the failure path would under-report the month by exactly what
    the failures cost, which is the spend nobody is watching.
    """
    engine.error = BudgetExhausted("Out of credit.", spend=spent(tokens_usd="0.04", searches=2))
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run_id = start(runner).id

    assert services.spend.run_cost(run_id).direct == Decimal("0.05")
    assert services.spend.searches_in_run(run_id) == 2


def _timing_out_engine(model: str = "deepseek/deepseek-v4-flash"):
    """Phase one's real engine and client, whose socket takes the request and times out reading the answer."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client = OpenRouterClient(
        "sk-or-v1-test", model=model, max_output_tokens=8000, client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    return OpenRouterEngine(client, search_results=10)


def test_a_phase_one_call_that_times_out_after_it_was_sent_records_a_row_whose_cost_is_unknown(services, settings):
    """A timeout after the call was sent, through the runner: the run fails and the ledger holds the call at $0."""
    runner = DiscoveryRunner(
        services.discovery,
        services.spend,
        _timing_out_engine("lab/the-model-asked"),
        settings.discovery_settings,
        spawn=lambda work: work(),
    )

    run_id = start(runner).id

    assert services.discovery.get_run(run_id).status is RunStatus.FAILED
    [row] = services.discovery._store.list_spend_records(run_id=run_id)
    assert (row.cost_status, row.cost_usd, row.model_id, row.discovery_run_id, row.category) == (
        CostStatus.UNKNOWN,
        Decimal(0),
        "lab/the-model-asked",
        run_id,
        SpendCategory.DISCOVERY_TOKENS,
    )
    cost = services.spend.run_cost(run_id)
    assert (cost.direct, cost.direct_unknown, cost.total_unknown) == (Decimal(0), 1, 1)


def test_a_run_s_report_reads_at_least_its_figure_with_the_calls_whose_cost_is_unknown(services, settings):
    runner = DiscoveryRunner(
        services.discovery, services.spend, _timing_out_engine(), settings.discovery_settings, spawn=lambda work: work()
    )
    run_id = start(runner).id
    services.spend.record_spend(category=SpendCategory.DISCOVERY_TOKENS, cost_usd=Decimal("0.0213"), discovery_run_id=run_id)

    report = runner.spend_report(run_id=run_id)

    assert (report.cost_usd, report.unknown_cost_calls) == (Decimal("0.0213"), 1)
    assert report.summary == "at least $0.0213, and 1 call whose cost is unknown"


def test_the_month_reads_at_least_its_figure_and_the_calls_whose_cost_is_unknown(services, runner):
    """ "At least $X, and N calls whose cost is unknown"."""
    july = datetime(2026, 7, 9, tzinfo=UTC)
    services.spend.record_spend(category=SpendCategory.DISCOVERY_TOKENS, cost_usd=Decimal("1.20"), at=july)
    services.spend.record_spend(category=SpendCategory.ASK_TOKENS, cost_usd=Decimal("2.00"), at=july)
    for category in (SpendCategory.ASK_TOKENS, SpendCategory.MAT_COLOR_VISION):
        services.spend.record_spend(category=category, cost_usd=Decimal(0), at=july, cost_status=CostStatus.UNKNOWN)

    report = runner.spend_report(year=2026, month=7)

    assert (report.cost_usd, report.unknown_cost_calls) == (Decimal("3.20"), 2)
    assert report.summary == "at least $3.20, and 2 calls whose cost is unknown"
    assert services.spend.month_spend(year=2026, month=7).cost_usd == Decimal("3.20")


def test_a_month_with_every_cost_known_reads_as_its_figure_alone(services, runner):
    services.spend.record_spend(
        category=SpendCategory.DISCOVERY_TOKENS, cost_usd=Decimal("1.20"), at=datetime(2026, 7, 9, tzinfo=UTC)
    )

    report = runner.spend_report(year=2026, month=7)

    assert (report.unknown_cost_calls, report.summary) == (0, "$1.20")


def test_a_call_whose_cost_is_unknown_is_refused_a_figure(services):
    """An unknown row holds 0, so no sum can read a guess as the provider's figure."""
    with pytest.raises(ServiceError, match="recorded at \\$0"):
        services.spend.record_spend(category=SpendCategory.ASK_TOKENS, cost_usd=Decimal("0.01"), cost_status=CostStatus.UNKNOWN)


def test_a_cost_status_that_is_not_one_is_refused_by_name(services):
    with pytest.raises(ServiceError, match="cost_status"):
        services.spend.record_spend(category=SpendCategory.ASK_TOKENS, cost_usd=Decimal(0), cost_status="maybe")


def test_a_run_cancelled_while_phase_one_worked_keeps_its_spend_and_discards_its_results(services, engine, settings):
    """Only the curator's decision is authoritative once they have made one.

    Writing the work list onto a run somebody stopped would resurrect the thing
    they stopped, and it must not raise out of the worker either — there is
    nobody to raise to.
    """
    held: list = []
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=held.append)
    run_id = start(runner).id
    runner.cancel(run_id)

    # Phase 1 comes back after the cancel, exactly as it would on the worker.
    held[0]()

    run = services.discovery.get_run(run_id)
    assert run.status is RunStatus.CANCELLED
    assert services.discovery.list_candidate_works(run_id) == []


# -- refusals --------------------------------------------------------------------


def test_an_unwired_engine_refuses_to_start_rather_than_recording_a_failed_run(services, settings):
    """Nothing was attempted, so nothing should be recorded as having been."""
    runner = DiscoveryRunner(services.discovery, services.spend, unavailable_engine(), settings.discovery_settings)

    with pytest.raises(ServiceError) as refusal:
        start(runner)

    assert "not wired up" in str(refusal.value)
    assert services.discovery.list_runs() == []


def test_spend_refuses_a_run_and_a_month_together_rather_than_silently_picking_one(runner):
    run_id = start(runner).id

    with pytest.raises(ServiceError) as refusal:
        runner.spend_report(run_id=run_id, year=2026, month=8)

    assert "one Get or about one month" in str(refusal.value)


def test_spend_refuses_half_a_month(runner):
    with pytest.raises(ServiceError) as refusal:
        runner.spend_report(year=2026)

    assert "both year and month" in str(refusal.value)


def test_spend_over_a_run_includes_what_its_re_searches_cost(runner, services):
    """ "What did asking for this cost" is the total, not the narrower figure."""
    run_id = start(runner).id
    work = services.discovery.list_candidate_works(run_id)[0]
    child = services.discovery.start_resolve_run(candidate_work_ids=[work.id], initiated_by=InitiatedBy.WEB_UI)
    services.spend.record_spend(category=SpendCategory.IMAGE_RESEARCH, cost_usd=Decimal("0.30"), discovery_run_id=child.id)

    report = runner.spend_report(run_id=run_id)

    assert report.scope == "run"
    assert report.run_direct_usd == Decimal("0.085")
    assert report.cost_usd == Decimal("0.385")


def test_a_re_search_s_unknown_call_counts_in_its_parent_s_total(runner, services):
    """The total is "what asking cost", so a re-search's unanswered call makes it a floor too, and not the parent's own."""
    run_id = start(runner).id
    work = services.discovery.list_candidate_works(run_id)[0]
    child = services.discovery.start_resolve_run(candidate_work_ids=[work.id], initiated_by=InitiatedBy.WEB_UI)
    services.spend.record_spend(
        category=SpendCategory.IMAGE_RESEARCH, cost_usd=Decimal(0), discovery_run_id=child.id, cost_status=CostStatus.UNKNOWN
    )

    cost = services.spend.run_cost(run_id)

    assert (cost.direct_unknown, cost.total_unknown) == (0, 1)
    assert runner.spend_report(run_id=run_id).summary == "at least $0.085, and 1 call whose cost is unknown"


def test_spend_with_nothing_named_reports_the_current_utc_month(runner):
    """UTC, matching the boundary the provider's own credit limit resets on."""
    now = _now()

    report = runner.spend_report()

    assert report.scope == "month"
    assert (report.year, report.month) == (now.year, now.month)


def test_a_work_the_engine_returns_with_no_rationale_fails_the_run_rather_than_hanging_it(services, engine, settings):
    """A refusal while settling is not automatically a cancellation.

    The record layer refuses a work with no rationale using the same exception a
    cancelled run raises, and reading both as "somebody stopped this" would leave
    the run sitting in a phase nothing is working on, with nothing recorded as
    wrong — a permanent silent hang, which is the failure the worker exists to
    make impossible.
    """
    engine.result = WorkList(works=(ProposedWork(title="The Elephants", rationale="  "),), spend=spent())
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run = services.discovery.get_run(start(runner).id)

    assert run.status is RunStatus.FAILED
    assert run.end_reason.startswith("Phase 1 produced a work list that could not be recorded: ")
    assert run.status.is_terminal, "a run nothing is working on must not be left in a process-held state"


def test_a_re_search_is_not_granted_the_flat_phase_one_allowance(runner, services, settings):
    """Phase 1 already happened on its parent, so a re-search never runs one.

    Granting the flat allowance as well would report a bound larger than a
    resolve run could legitimately use — on the operation a curator can repeat
    as often as they like.
    """
    run_id = start(runner).id
    work = services.discovery.list_candidate_works(run_id)[0]
    child = services.discovery.start_resolve_run(candidate_work_ids=[work.id], initiated_by=InitiatedBy.WEB_UI)

    view = runner.run_status(child.id, wait=False)

    assert view.work_count == 1
    assert view.search_allowance == settings.discovery_settings.phase2_searches_per_work


def test_a_catalogue_fault_while_settling_ends_the_run_rather_than_hanging_it(services, engine, settings, monkeypatch):
    """The worker's guard has to cover where the record layer is actually touched.

    `_settle` expects only `ServiceError`, so a refusal of any other type at
    settling time escapes unless the guard covers it — leaving the run in
    `resolving_works` with nothing working on it, the same phantom hang the
    engine's own half is guarded against, one exception class over.

    **The fault here is transient, and that is the case this covers.** A single
    failed write is survivable because ending the run is a write that then
    succeeds. A *sustained* outage is not, and no in-process handler could make
    it so — ending a run is itself a record-layer call, so startup
    reconciliation is the answer there, not a wider catch.
    """
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(services.discovery, "finish_work_list", locked)

    run = services.discovery.get_run(start(runner).id)

    assert run.status is RunStatus.FAILED
    assert "database is locked" not in run.end_reason
    assert "server log" in run.end_reason
    assert run.status.is_terminal, "a run nothing is working on must not be left in a process-held state"


# -- the interpreted plan -------------------------------------------------------


def test_the_engines_strategy_is_stored_on_the_run(services, engine, settings):
    """`strategy` explains why a list looks the way it does, so it has to survive.

    Written when phase 1 finishes rather than when the run starts, because it is
    the engine's account of how the intent was *read* — and nothing knows that
    until the model has read it.
    """
    engine.result = replace(a_work_list(3), strategy="Read as prize winners from the past year.")
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    run = services.discovery.get_run(start(runner).id)

    assert run.strategy == "Read as prize winners from the past year."


def test_a_run_in_flight_has_no_strategy_yet(services, engine, settings):
    """Honestly absent rather than a placeholder: the intent has not been read.

    Phase 1 is never run, which is the state a caller finds a run in while the
    work is still going on.
    """
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: None)

    run_id = start(runner).id

    assert services.discovery.get_run(run_id).status is RunStatus.RESOLVING_WORKS
    assert services.discovery.get_run(run_id).strategy is None


def test_an_engine_that_offered_no_strategy_leaves_the_run_without_one(services, engine, settings):
    """Absent rather than an empty string standing in for an explanation."""
    engine.result = replace(a_work_list(3), strategy=None)
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings, spawn=lambda work: work())

    assert services.discovery.get_run(start(runner).id).strategy is None


# -- status ---------------------------------------------------------------------


def test_a_status_that_outlives_the_run_it_read_answers_with_how_the_run_ended(services, engine, settings, monkeypatch):
    """A held `status` never answers with a reading taken while the run was still working.

    `status` reads the run and asks whether it is still in flight. Asked in
    that order, a worker finishing between the two leaves the caller holding a
    reading from mid-run, now presented as final: no estimate, and the phase it
    was in. Under a loaded parallel suite that window is wide enough to hit, and
    the MCP scenarios that read the phase-2 figure off `status` failed on it
    with `'0' == None`. The worker is made to finish inside the window here, so
    the order is what is tested rather than the machine's speed.
    """
    engine.gate = threading.Event()
    runner = DiscoveryRunner(services.discovery, services.spend, engine, settings.discovery_settings)
    run_id = start(runner).id
    read = services.discovery.run_results

    def read_then_let_the_run_finish(asked: str):
        reading = read(asked)
        if threading.current_thread().name != RUN_THREAD_NAME and not engine.gate.is_set():
            engine.gate.set()
            for worker in [thread for thread in threading.enumerate() if thread.name == RUN_THREAD_NAME]:
                worker.join(timeout=10)
        return reading

    monkeypatch.setattr(services.discovery, "run_results", read_then_let_the_run_finish)

    view = runner.run_status(run_id)

    assert engine.gate.is_set(), "the window was never reached, so this proved nothing"
    assert view.run.status is RunStatus.RESOLVING_IMAGES
    assert view.run.estimated_cost_usd == runner.estimate(run_id).cost_usd
