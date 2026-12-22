"""What a run offers when the gate refuses, driven through the runner.

The supplement's policy (which artists get asked, how many works survive the
bound, how they are spread, which are declined, and that an offered work is never
merged with or presented as a work phase 1 named) is `test_collection_supplement.py`'s,
on the collaborator alone. What is here needs the runner: that the supplement
runs after phase 2, that it is off without a collection or with a bound of zero,
that a re-search offers nothing, that a collection that cannot be browsed does
not fail the run, and how the run's views count what it offered.

Phase 2 runs on the calling thread via the `spawn` seam, as its sibling does.
"""

import logging
from dataclasses import replace

import pytest
from fakes import FakeCollectionBrowse, FakeFinder, a_collection_holding, a_work, an_image

from arrt.library.discovery.engine import WorkList
from arrt.library.discovery.phase_two import PhaseTwoEngine
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.services.pictures import PictureStore
from arrt.library.services.previews import PreviewCache
from arrt.library.services.runner import DiscoveryRunner
from arrt.persistence.discovery_records import (
    InitiatedBy,
    ResolutionStatus,
    RunStatus,
    Verdict,
    WorkProvenance,
)


def a_list(*works: tuple[str, str]) -> WorkList:
    """A phase-1 list of (title, artist) pairs, so a run can name several artists."""
    return WorkList(works=tuple(a_work(title, artist=artist) for title, artist in works))


@pytest.fixture
def museum() -> FakeFinder:
    """A museum that holds nothing anyone asks for: every work comes back unresolved."""
    return FakeFinder()


@pytest.fixture
def collection() -> FakeCollectionBrowse:
    return FakeCollectionBrowse()


@pytest.fixture
def previews(settings, museum) -> PreviewCache:
    return PreviewCache(PictureStore(settings.pictures_path, art_root=settings.art_root, sources=ImageSourcePool([museum])))


@pytest.fixture
def runner(services, engine, settings, museum, previews, collection) -> DiscoveryRunner:
    return DiscoveryRunner(
        services.discovery,
        services.spend,
        engine,
        settings.discovery_settings,
        images=PhaseTwoEngine(ImageSourcePool([museum]), profile=settings.quality_profile),
        previews=previews,
        collection=collection,
        spawn=lambda work: work(),
    )


def start(runner: DiscoveryRunner):
    return runner.start(intent_text="Hard-edge abstraction for a white room", initiated_by=InitiatedBy.MCP_CLIENT)


def works_of(services, run_id):
    return services.discovery.list_candidate_works(run_id)


def offered(services, run_id):
    return [work for work in works_of(services, run_id) if work.provenance is WorkProvenance.OFFERED]


def proposed(services, run_id):
    return [work for work in works_of(services, run_id) if work.provenance is WorkProvenance.PROPOSED]


# -- the case the requirement exists for ----------------------------------------


def test_a_run_that_resolves_nothing_still_offers_the_collections_own_answer(services, engine, runner, collection):
    """The two real runs that started all this: eight works proposed, none resolved.

    A run ending with nothing to review told the curator nothing about a
    collection that may hold a great deal for their intent. It now offers what
    the collection actually has.
    """
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape", "Tableau Vert"]}).holdings

    run_id = start(runner).id

    assert [work.resolution_status for work in proposed(services, run_id)] == [ResolutionStatus.UNRESOLVED]
    assert sorted(work.proposed_title for work in offered(services, run_id)) == ["Tableau Vert", "Train Landscape"]


def test_a_proposed_work_claims_no_query_and_no_holdings_count(services, engine, runner, collection):
    """The paired negative: the two fields are what an *offer* carries.

    A proposed work no query produced would, with a default of anything but null,
    join a group on the review surface and be counted against a collection's
    holdings it has nothing to do with.
    """
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    run_id = start(runner).id

    named = [work for work in services.discovery.list_candidate_works(run_id) if work.provenance is WorkProvenance.PROPOSED]
    assert named, "the run must have proposed something for this to be about anything"
    for work in named:
        assert work.offered_for_artist is None
        assert work.offered_artist_matched is None
        assert work.offered_by is None


# -- what must not happen -------------------------------------------------------


def test_a_collection_that_cannot_be_reached_does_not_fail_the_run(services, engine, runner, collection, museum):
    """A supplement is an extra. Losing it must not lose what the run resolved.

    The opposite of phase 2, where an unreachable provider is the whole answer
    for that work — and the difference is that nobody asked for the supplement.
    """
    engine.result = a_list(("The Elephants", "Salvador Dalí"), ("Spectrum IV", "Ellsworth Kelly"))
    museum.holdings = {"The Elephants": (an_image("The Elephants", artist="Salvador Dalí"),)}
    collection.unreachable = True

    run_id = start(runner).id

    assert services.discovery.get_run(run_id).status is RunStatus.COMPLETED
    assert offered(services, run_id) == []
    assert next(w for w in proposed(services, run_id) if w.proposed_title == "The Elephants").resolution_status is (
        ResolutionStatus.RESOLVED
    )


def test_a_deployment_with_no_collection_wired_simply_offers_nothing(services, engine, settings, museum, previews):
    """Phase 2 without a supplement is a coherent deployment, not a broken one."""
    runner = DiscoveryRunner(
        services.discovery,
        services.spend,
        engine,
        settings.discovery_settings,
        images=PhaseTwoEngine(ImageSourcePool([museum]), profile=settings.quality_profile),
        previews=previews,
        spawn=lambda work: work(),
    )
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))

    run_id = start(runner).id

    assert offered(services, run_id) == []


def test_a_bound_of_zero_switches_the_supplement_off_without_unwiring_it(
    services, engine, settings, museum, previews, collection, caplog
):
    """A cautious deployment can take only what the model named.

    Also asserts the run *says* the supplement was off. Three different causes
    produce `works_offered: 0` — an empty collection, every candidate declined,
    and this one — so without a line naming the third, the operator asking "why
    did nothing get offered" reads the same journal for all of them.
    """
    caplog.set_level(logging.INFO)

    runner = DiscoveryRunner(
        services.discovery,
        services.spend,
        engine,
        replace(settings.discovery_settings, offered_works_per_run=0),
        images=PhaseTwoEngine(ImageSourcePool([museum]), profile=settings.quality_profile),
        previews=previews,
        collection=collection,
        spawn=lambda work: work(),
    )
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    run_id = start(runner).id

    assert offered(services, run_id) == []
    assert collection.asked == [], "a bound of zero should not even ask"
    events = [r for r in caplog.records if getattr(r, "event", None) == "browse.supplement_off"]
    assert len(events) == 1, "a run that offers nothing by configuration must say so"
    # Which of the two conditions stopped it, because the remedies differ: this one
    # is a setting to raise, the other is a collection to wire up.
    assert events[0].reason == "offered_works_per_run_zero"


def test_an_offered_work_can_be_accepted_like_any_other(services, engine, runner, collection):
    """The supplement is a real candidate, not a display-only row.

    A work a curator cannot act on would be a worse answer than no work at all.
    """
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    run_id = start(runner).id
    (gift,) = offered(services, run_id)

    outcome = services.discovery.set_verdict(gift.id, Verdict.ACCEPTED)

    assert outcome.work.verdict is Verdict.ACCEPTED
    assert outcome.work.artwork_id, "accepting an offered work must mint an artwork like any other"


# -- what the surfaces report ---------------------------------------------------


def test_the_two_kinds_are_counted_apart_wherever_a_number_is_shown(services, engine, runner, collection):
    """The curator approved a list of a stated size; the supplement adds to it.

    A single total would report the run as having found more of what was asked
    for than it did, which is the one thing the offered/proposed split exists to
    prevent.
    """
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape", "Tableau Vert"]}).holdings

    run_id = start(runner).id
    view = runner.run_status(run_id)

    assert view.proposed_count == 1
    assert view.offered_count == 2
    assert view.work_count == 3, "the total is still available; it is simply not the only number"


def test_an_offered_work_does_not_inflate_the_runs_unresolved_tally(services, engine, runner, collection):
    """The run's own report of what it could not do stays about what it was asked."""
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    run_id = start(runner).id

    assert services.discovery.get_run(run_id).unresolved_work_count == 1


def test_a_record_whose_size_is_unknown_does_not_meet_the_minimum(services):
    """ "We do not know how big it is" is not "it is big enough".

    Reached directly because the browse client refuses an unsized record before
    this is ever asked — so nothing end to end can distinguish the two answers,
    and a caller added later would inherit whichever this happens to give.
    """
    assert services.discovery.meets_quality_minimum(width=None, height=4500) is False
    assert services.discovery.meets_quality_minimum(width=6000, height=None) is False
    assert services.discovery.meets_quality_minimum(width=6000, height=4500) is True


def test_a_re_search_offers_nothing_and_does_not_fail_trying(services, engine, runner, collection):
    """A resolve run re-searches works a curator named; it does not supplement them.

    The supplement runs at the end of phase 2, and a re-search is phase 2 — so
    this path is reached by both kinds of run. Offering is refused for a resolve
    run at the record layer, and a refusal that travelled as an exception would
    surface as the whole re-search *failing*: the curator asks for a better image
    and is told the run broke.
    """
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    run_id = start(runner).id
    named = next(work for work in proposed(services, run_id) if work.resolution_status is ResolutionStatus.UNRESOLVED)
    collection.asked.clear()

    resolve = runner.resolve_images(candidate_work_ids=[named.id], initiated_by=InitiatedBy.MCP_CLIENT)

    assert services.discovery.get_run(resolve.id).status is RunStatus.COMPLETED, "the re-search failed instead of finishing"
    assert offered(services, resolve.id) == []
    assert collection.asked == [], "a re-search should not browse the collection at all"


def test_the_run_notice_counts_one_offered_work_in_the_singular(services, engine, runner, collection):
    """The count-of-one branch of the sentence the browser test pins on its side.

    Both producers of this sentence took the plural at a count of one, and the
    fix landed on both — but only the client's singular case was pinned, so the
    MCP arm could revert to "1 more works" with a green suite. That is the one
    surface an agent reads, in the module whose own comment says a surface
    telling an agent something the other two do not is the failure it exists to
    prevent.

    The three-work case above passes word for word against the unfixed string,
    which is why it could not stand in for this.
    """
    from arrt.mcp.bindings import _run_notice

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    run_id = start(runner).id
    notice = _run_notice(runner.run_status(run_id, wait=False))

    assert "offered 1 more work by artists this Get found no image for" in notice
    assert "1 more works" not in notice


def test_the_run_notice_rates_resolution_over_proposed_works_only(services, engine, runner, collection):
    """The sentence a curator reads must not claim a rate the run did not achieve.

    Offered works arrive carrying their images, so folding them into the
    numerator turns "one of one proposed work found nothing" into "twelve of
    thirteen have an image" — the resolution figure this product made
    load-bearing, reported as its own opposite.
    """
    from arrt.mcp.bindings import _run_notice

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1", "Kelly 2", "Kelly 3"]}).holdings

    run_id = start(runner).id
    notice = _run_notice(runner.run_status(run_id, wait=False))

    assert "0 of 1 proposed work has an image" in notice
    assert "offered 3 more works" in notice
    # The verb in the unresolved clause, which the noun-only reading of this
    # defect leaves saying "1 ... are reported". A mutation sweep found nothing
    # asserting it: every other test here reaches this clause at a count above
    # one, where the plural is correct.
    assert "1 could not be matched to any image and is reported as unresolved" in notice
    assert "12 of 13" not in notice
    assert "3 of 4" not in notice

    # The wording, not only the counts. This clause used to say the collection
    # offered works "by artists this run named but could not confirm" — which the
    # rows beside it contradict, since the run did name works for that artist and
    # each carries an `unresolved_reason`. The review
    # grid says it the right way; the same sentence lived here and on the run view, and this is the only
    # one of the three an agent reads. Asserted because the count assertion above
    # passes word-for-word on the old sentence too, so nothing here would have
    # noticed the surface drifting back.
    assert "found no image for" in notice
    assert "could not confirm" not in notice, "the MCP run notice denies work it reports beside"


def test_the_run_payload_reports_the_two_kinds_apart(services, engine, runner, collection):
    """The counts have to reach the wire, not just exist on the view.

    **Including the numerator**, which is the one a caller cannot reconstruct.
    `resolved` counts every provenance, so a payload carrying only that and
    `proposed` lets a model compute nothing but the mixed rate `api-contract.md`
    and `data-model.md` both forbid — two offered works resolved behind one
    unresolved proposal reads as 2 of 1, contradicting the notice in the same
    response. There is no output schema on this tool and no contract test over
    the payload's keys, so this assertion is the only thing standing between that
    key and the next edit to the dict.
    """
    from arrt.mcp.bindings import _run_view

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1", "Kelly 2"]}).holdings

    run_id = start(runner).id
    payload = _run_view(runner.run_status(run_id, wait=False), services.spend)

    assert payload["works"]["proposed"] == 1
    assert payload["works"]["offered"] == 2
    assert payload["works"]["total"] == 3
    assert payload["works"]["resolved_proposals"] == 0


def test_the_search_allowance_is_sized_on_the_works_phase_two_searched(services, engine, runner, collection, settings):
    """An offered work reached the run through the collection, not through a search.

    Counting it in the allowance reports a bound larger than anything the run
    could have spent, on the figure that exists to make the estimate meaningful.
    """
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1", "Kelly 2", "Kelly 3"]}).holdings

    run_id = start(runner).id
    view = runner.run_status(run_id, wait=False)

    expected = settings.discovery_settings.phase1_search_allowance + 1 * settings.discovery_settings.phase2_searches_per_work
    assert view.search_allowance == expected


def test_an_offered_work_re_searched_to_nothing_does_not_make_the_count_negative(services, engine, runner, collection):
    """The state a subtraction cannot survive, and it is reachable by the documented route.

    An offered work arrives resolved. A curator who turns down its instance is
    told to re-search; a re-search that finds nothing derives `unresolved` on it.
    The run stays completed, so `resolved` falls while `offered` does not — and a
    numerator computed as `resolved - offered` goes negative, printing
    "-1 of 1 proposed work has an image".
    """
    from arrt.mcp.bindings import _run_notice

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1", "Kelly 2"]}).holdings

    run_id = start(runner).id
    for gift in offered(services, run_id):
        (image,) = services.discovery.list_candidate_images(gift.id)
        services.discovery.reject_image(image.id)
        services.discovery.record_resolution(gift.id)

    view = runner.run_status(run_id, wait=False)

    assert view.resolved_proposals == 0
    assert "0 of 1 proposed work has an image" in _run_notice(view)
    assert "-1" not in _run_notice(view)


def test_a_re_search_of_an_offered_work_is_allowed_its_searches(services, engine, runner, collection, settings):
    """A re-search covers works owned by its parent, carrying the parent's provenance.

    Sizing its allowance by `proposed` therefore counts zero for a re-search of
    offered works, and the surface publishes `exhausted: true` for a run that has
    not spent a search yet — on the operation a curator may repeat freely.
    """
    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1"]}).holdings

    run_id = start(runner).id
    (gift,) = offered(services, run_id)

    resolve = runner.resolve_images(candidate_work_ids=[gift.id], initiated_by=InitiatedBy.MCP_CLIENT)
    view = runner.run_status(resolve.id, wait=False)

    assert view.search_allowance == settings.discovery_settings.phase2_searches_per_work
    assert view.searches_exhausted is False


def test_a_re_search_reports_what_it_covers_rather_than_a_proposed_rate(services, engine, runner, collection):
    """A re-search's works belong to its parent and carry the parent's provenance.

    So "N of M proposed works" answers about a phase this run never performed,
    and on a re-search covering offered works the denominator is not even theirs:
    one proposed and one offered, both unresolved, reads "0 of 1 proposed works
    have an image. 2 could not be matched" — two failures against a denominator
    of one, with nothing accounting for the second.

    **Asserted on the sentence produced, not the one omitted.** An earlier version
    of this test checked only that "collection offered" was absent, which passes
    in every branch including the broken one and pins nothing at all.
    """
    from arrt.mcp.bindings import _run_notice

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1"]}).holdings

    run_id = start(runner).id
    (gift,) = offered(services, run_id)
    (named,) = proposed(services, run_id)
    resolve = runner.resolve_images(candidate_work_ids=[gift.id, named.id], initiated_by=InitiatedBy.MCP_CLIENT)

    notice = _run_notice(runner.run_status(resolve.id, wait=False))

    assert "This re-search finished:" in notice
    # Numerator and denominator both pinned: the museum fake holds nothing, so
    # the proposed work stays unresolved while the offered one keeps the instance
    # it arrived with. A numerator that counted only proposals would read 0 here,
    # and one that counted the covered set reads 1 — the two are distinguishable
    # in this fixture, which is what makes the assertion worth making.
    assert "1 of the 2 works it covers has an image" in notice
    assert "proposed work" not in notice
    assert "collection offered" not in notice


def test_the_gate_sentence_agrees_at_a_single_proposed_work(services, engine, runner, collection):
    """`awaiting_approval` over one work — the branch no fixture reached.

    Built as a view rather than driven, for the same reason as the in-flight
    test below: nothing reaches this state now that asking is the approval,
    a run stored there before still reads it, and `_run_notice` is a pure
    function of the view.

    Its absence was found by mutation, not by reading. Every other test of this
    branch proposes several works, where the plural is right — which is exactly
    the shape that let "1 works" ship on four surfaces.
    """
    from arrt.library.services.runner import RunView
    from arrt.mcp.bindings import _run_notice

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    run_id = start(runner).id

    gated = RunView(
        run=replace(services.discovery.get_run(run_id), status=RunStatus.AWAITING_APPROVAL),
        works=[work for work in works_of(services, run_id) if work.provenance is WorkProvenance.PROPOSED],
        searches_used=1,
        search_allowance=10,
        image_resolution_available=True,
    )

    notice = _run_notice(gated)

    assert "This Get proposed 1 work and stopped to ask" in notice
    assert "1 works" not in notice


def test_the_re_search_summary_agrees_at_a_single_covered_work(services, engine, runner, collection):
    """The re-search's completed sentence at one, which its only other test cannot reach.

    The driven test above covers two works because it needs a proposed one and an
    offered one to tell the numerator from the denominator — and at two, every
    spelling of this sentence is right. One covered work is the count where the
    noun and both candidate verbs disagree, and it is the ordinary shape of the
    re-search a curator starts from a single review card.
    """
    from arrt.mcp.bindings import _run_notice

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1"]}).holdings
    run_id = start(runner).id
    (gift,) = offered(services, run_id)
    resolve = runner.resolve_images(candidate_work_ids=[gift.id], initiated_by=InitiatedBy.MCP_CLIENT)

    # Driven rather than hand-built, unlike the gate and in-flight tests above: a
    # re-search's works are owned by its parent, so a view assembled from
    # `works_of(resolve.id)` carries none of them and the sentence counts zero.
    notice = _run_notice(runner.run_status(resolve.id, wait=False))

    assert "1 of the 1 work it covers has an image" in notice
    assert "1 works" not in notice
    assert "it covers have" not in notice


def test_a_run_still_in_flight_describes_the_work_list_it_is_resolving(services, engine, runner, collection):
    """The supplement writes during this window, so a merged total climbs mid-run.

    Built as a view rather than driven, because the state is transient by
    construction: the supplement's writes and `_close_phase_two` are consecutive
    statements, so a run read from the outside is already finished. `_run_notice`
    is a pure function of the view, which is how the other notice tests reach it.
    """
    from arrt.library.services.runner import RunView
    from arrt.mcp.bindings import _run_notice

    engine.result = a_list(("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Kelly 1", "Kelly 2"]}).holdings
    run_id = start(runner).id

    in_flight = RunView(
        run=replace(services.discovery.get_run(run_id), status=RunStatus.RESOLVING_IMAGES),
        works=works_of(services, run_id),
        searches_used=1,
        search_allowance=10,
        image_resolution_available=True,
    )

    notice = _run_notice(in_flight)

    assert "work list of 1 work is settled" in notice, "the sentence counted works the collection had just added"
