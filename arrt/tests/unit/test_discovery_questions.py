"""The questions this half of the model exists to answer.

A persisted format's requirements are its consumers' queries, so these are
written as the questions rather than as the mechanisms: each one is asked the way
a surface will ask it, and answered from stored data alone. A mechanism that
works while the question it exists for stays unanswerable is the failure this
file is here to catch.

Deliberately independent of any surface. These are service-layer calls, because
that is where the answer has to exist for an agent and a click to agree on it.
"""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

from arrt.library.discovery.dedup import work_dedup_key
from arrt.persistence.discovery_records import InitiatedBy, SpendCategory, Verdict
from arrt.persistence.records import RightsStatus

# -- Q3: has this work already been suggested and rejected? -------------------
#
# The one most easily missed. Without persisted rejections every run re-proposes
# the works the curator has already declined, and the product feels broken in a
# way no single component is responsible for.


def test_a_declined_work_is_known_to_be_declined_in_a_later_run(discovery, resolved_work):
    work = resolved_work("Nighthawks", proposed_artist="Edward Hopper")
    discovery.set_verdict(work.id, Verdict.REJECTED)

    later = discovery.start_discovery_run(intent_text="American realists", initiated_by=InitiatedBy.MCP_CLIENT)

    assert later.id != work.discovery_run_id
    assert discovery.is_work_suppressed(work_dedup_key(title="Nighthawks", artist="Edward Hopper")) is True


def test_a_work_nobody_has_seen_is_not_suppressed(discovery):
    assert discovery.is_work_suppressed("hopper::automat") is False


# -- is a proposed work already in the library? ----------------------------------
#
# A run refuses only works the curator rejected, so it can propose one they
# accepted in an earlier run. The review card must say so rather than offer to
# acquire the same painting twice.


def test_a_later_proposal_of_an_accepted_work_is_known_to_be_held(discovery, resolved_work):
    first = resolved_work("Nighthawks")
    discovery.set_verdict(first.id, Verdict.ACCEPTED)
    artwork_id = discovery.get_candidate_work(first.id).artwork_id
    assert artwork_id is not None, "accepting did not mint an artwork, so this test cannot say anything"

    # Proposed again, in a later run: nothing refuses it.
    again = resolved_work("Nighthawks")

    assert again.id != first.id
    assert discovery.held_artwork_id(again) == artwork_id


def test_a_work_is_not_held_because_it_was_proposed_before_and_rejected(discovery, resolved_work):
    """Rejected is suppressed, not held: the key alone must not be the answer."""
    first = resolved_work("Nighthawks")
    discovery.set_verdict(first.id, Verdict.REJECTED)
    again = resolved_work("Nighthawks", reconsider=True)

    assert discovery.held_artwork_id(again) is None


def test_an_accepted_work_is_not_marked_held_by_itself(discovery, resolved_work):
    """The card that did the acquiring is the acquisition, not a duplicate of it."""
    work = resolved_work("Nighthawks")
    discovery.set_verdict(work.id, Verdict.ACCEPTED)

    assert discovery.held_artwork_id(discovery.get_candidate_work(work.id)) is None


def test_an_accepted_work_is_not_marked_held_by_a_later_acceptance_of_the_same_key(discovery, resolved_work):
    """ "Accept anyway" mints a second artwork; the first card is the original
    acquisition, not a duplicate of the second."""
    first = resolved_work("Untitled")
    discovery.set_verdict(first.id, Verdict.ACCEPTED)
    second = resolved_work("Untitled")
    discovery.set_verdict(second.id, Verdict.ACCEPTED)

    assert discovery.held_artwork_id(discovery.get_candidate_work(first.id)) is None
    assert discovery.held_artwork_id(discovery.get_candidate_work(second.id)) is None


def test_a_different_work_is_not_held(discovery, resolved_work):
    first = resolved_work("Nighthawks")
    discovery.set_verdict(first.id, Verdict.ACCEPTED)
    other = resolved_work("Automat")

    assert discovery.held_artwork_id(other) is None


def test_a_work_that_came_without_being_proposed_is_held_too(discovery, services, resolved_work):
    """A library is mostly works nobody proposed here: brought in with it, or by hand."""
    dali = services.catalogue.add_artist(name="Salvador Dalí")
    held = services.catalogue.add_artwork(title="Untitled (Desert Landscape)", artist_id=dali.id, wikidata_qid="Q20267855")

    assert discovery.held_artwork_id(resolved_work("Untitled (Desert Landscape)", proposed_artist="Salvador Dali")) == held.id
    # Another picture of his, one by somebody else, and one whose maker nobody says.
    assert discovery.held_artwork_id(resolved_work("City of Drawers", proposed_artist="Salvador Dalí")) is None
    assert discovery.held_artwork_id(resolved_work("Untitled (Desert Landscape)", proposed_artist="Max Ernst")) is None
    assert discovery.held_artwork_id(resolved_work("Untitled (Desert Landscape)")) is None


def test_a_title_that_names_nothing_is_not_said_to_be_held(discovery, services, resolved_work):
    kandinsky = services.catalogue.add_artist(name="Wassily Kandinsky")
    services.catalogue.add_artwork(title="Composition", artist_id=kandinsky.id)

    assert discovery.held_artwork_id(resolved_work("Composition", proposed_artist="Wassily Kandinsky")) is None


def test_two_items_are_two_works_whatever_they_are_called(discovery, services, resolved_work):
    monet = services.catalogue.add_artist(name="Claude Monet")
    archived = services.catalogue.add_artwork(title="Water Lilies", artist_id=monet.id, wikidata_qid="Q1")
    services.catalogue.archive_artwork(archived.id)
    held = services.catalogue.add_artwork(title="Water Lilies", artist_id=monet.id, wikidata_qid="Q2")

    def said(title: str, qid: str | None) -> str | None:
        return discovery.held_artwork_id(replace(resolved_work(title, proposed_artist="Claude Monet"), wikidata_qid=qid))

    assert said("Water Lilies", "Q3") is None
    assert said("Nymphéas", "Q2") == held.id
    assert said("Water Lilies", "Q1") == archived.id
    # With no item to tell them apart, the one that can be hung.
    assert said("Water Lilies", None) == held.id


def test_a_work_kept_before_is_not_another_item_of_the_same_name(discovery, services, resolved_work):
    first = resolved_work("Water Lilies", proposed_artist="Claude Monet")
    discovery.set_verdict(first.id, Verdict.ACCEPTED)
    kept = discovery.get_candidate_work(first.id).artwork_id
    services.identity.set_work_identity(kept, "Q1")
    again = resolved_work("Water Lilies", proposed_artist="Claude Monet")

    assert discovery.held_artwork_id(again) == kept
    assert discovery.held_artwork_id(replace(again, wikidata_qid="Q1")) == kept
    assert discovery.held_artwork_id(replace(again, wikidata_qid="Q2")) is None


def test_a_work_added_since_the_last_question_is_held(discovery, services, resolved_work):
    waiting = resolved_work("Lobster Telephone", proposed_artist="Salvador Dalí")
    assert discovery.held_artwork_id(waiting) is None

    dali = services.catalogue.add_artist(name="Salvador Dalí")
    held = services.catalogue.add_artwork(title="Lobster Telephone", artist_id=dali.id)

    assert discovery.held_artwork_id(waiting) == held.id


# -- Q4: what has been spent this month, and what did this run cost? ----------


def test_what_this_run_cost_is_the_sum_of_what_it_was_billed(spend, run):
    spend.record_spend(category=SpendCategory.DISCOVERY_TOKENS, cost_usd=Decimal("0.13"), discovery_run_id=run.id)
    spend.record_spend(category=SpendCategory.WEB_SEARCH, cost_usd=Decimal("0.06"), discovery_run_id=run.id, units=2)

    assert spend.run_cost(run.id).direct == Decimal("0.19")


def test_asking_for_dali_costs_what_the_re_searches_cost_too(spend, discovery, run, propose):
    """A re-search is its own run so it has a handle, a status and a cancel.

    The price of that is that "what did this intent cost" has to add the chain
    back up, which is what makes the second number the answer to the question a
    curator actually asks.
    """
    work = propose()
    spend.record_spend(category=SpendCategory.DISCOVERY_TOKENS, cost_usd=Decimal("0.20"), discovery_run_id=run.id)
    resolve = discovery.start_resolve_run(candidate_work_ids=[work.id], initiated_by=InitiatedBy.WEB_UI)
    spend.record_spend(category=SpendCategory.IMAGE_RESEARCH, cost_usd=Decimal("0.07"), discovery_run_id=resolve.id)

    cost = spend.run_cost(run.id)

    assert cost.direct == Decimal("0.20")
    assert cost.total == Decimal("0.27")


def test_the_originating_run_never_reopens_to_absorb_a_re_search(spend, discovery, run, propose):
    """The re-search's spend attributes to the re-search; only the total rolls up."""
    work = propose()
    discovery.finish_work_list(run.id)
    discovery.complete_run(run.id, actual_cost_usd=Decimal("0.20"))
    resolve = discovery.start_resolve_run(candidate_work_ids=[work.id], initiated_by=InitiatedBy.WEB_UI)
    spend.record_spend(category=SpendCategory.IMAGE_RESEARCH, cost_usd=Decimal("0.07"), discovery_run_id=resolve.id)

    assert discovery.get_run(run.id).actual_cost_usd == Decimal("0.20")
    assert spend.run_cost(resolve.id).direct == Decimal("0.07")


def test_the_month_is_the_one_the_providers_own_cap_resets_on(spend, run):
    """UTC, because the ceiling that can actually stop spending resets at midnight UTC.

    A report on the operator's local boundary would disagree with the only
    figure that is authoritative, and the disagreement would show up as a month
    that looks under budget while the key is already exhausted.
    """
    spend.record_spend(
        category=SpendCategory.DISCOVERY_TOKENS,
        cost_usd=Decimal("1.00"),
        discovery_run_id=run.id,
        at=datetime(2026, 6, 30, 23, 59, 59, tzinfo=UTC),
    )
    spend.record_spend(
        category=SpendCategory.DISCOVERY_TOKENS,
        cost_usd=Decimal("2.00"),
        discovery_run_id=run.id,
        at=datetime(2026, 7, 1, 0, 0, 0, tzinfo=UTC),
    )
    spend.record_spend(
        category=SpendCategory.DISCOVERY_TOKENS,
        cost_usd=Decimal("4.00"),
        discovery_run_id=run.id,
        at=datetime(2026, 7, 31, 23, 59, 59, tzinfo=UTC),
    )
    spend.record_spend(
        category=SpendCategory.MAT_COLOR_VISION,
        cost_usd=Decimal("8.00"),
        at=datetime(2026, 8, 1, 0, 0, 0, tzinfo=UTC),
    )

    assert spend.month_spend(year=2026, month=7).cost_usd == Decimal("6.00")


def test_december_rolls_into_the_next_year(spend, run):
    spend.record_spend(
        category=SpendCategory.DISCOVERY_TOKENS,
        cost_usd=Decimal("3.00"),
        discovery_run_id=run.id,
        at=datetime(2026, 12, 31, 23, 0, tzinfo=UTC),
    )
    spend.record_spend(
        category=SpendCategory.DISCOVERY_TOKENS,
        cost_usd=Decimal("5.00"),
        discovery_run_id=run.id,
        at=datetime(2027, 1, 1, 1, 0, tzinfo=UTC),
    )

    assert spend.month_spend(year=2026, month=12).cost_usd == Decimal("3.00")


def test_spend_outside_any_run_is_still_this_months_spend(spend, service):
    """Mat-colour vision has no run to attribute to and is still money."""
    artwork = service.add_artwork(title="Nighthawks")
    spend.record_spend(
        category=SpendCategory.MAT_COLOR_VISION,
        cost_usd=Decimal("0.02"),
        artwork_id=artwork.id,
        at=datetime(2026, 7, 15, tzinfo=UTC),
    )

    assert spend.month_spend(year=2026, month=7).cost_usd == Decimal("0.02")


# -- Q5: where did this candidate come from, and why was it suggested? --------


def test_a_candidate_carries_the_run_that_proposed_it_and_the_reason(discovery, run, propose):
    work = propose("Nighthawks")

    stored = discovery.get_candidate_work(work.id)
    origin = discovery.get_run(stored.discovery_run_id)

    assert origin.id == run.id
    assert origin.intent_text == "Surrealist paintings"
    assert origin.initiated_by is InitiatedBy.MCP_CLIENT
    assert stored.rationale.startswith("The intent asked for Surrealism")


def test_provenance_is_not_overwritten_by_a_re_search(discovery, run, propose):
    """Which run *proposed* a work and which run is *re-searching* it are two facts.

    Overloading the first to mean the second would destroy the provenance, and
    the parent link cannot serve either, because a resolve run covers a subset.
    """
    work = propose()
    resolve = discovery.start_resolve_run(candidate_work_ids=[work.id], initiated_by=InitiatedBy.WEB_UI)

    assert discovery.get_candidate_work(work.id).discovery_run_id == run.id
    assert [covered.id for covered in discovery.covered_works(resolve.id)] == [work.id]
    assert resolve.parent_run_id == run.id


# -- Q10: which instances were found, which was selected, and on what basis? --


def test_a_work_reports_its_instances_the_chosen_one_first_with_its_reasoning(discovery, propose, add_image):
    work = propose()
    add_image(work, url="https://museum.example/plate", confidence=0.55, quality_score=0.9)
    gigapixel = add_image(work, url="https://gigapixel.example/scan", confidence=0.95, quality_score=0.4)
    discovery.select_image(gigapixel.id, rationale="The museum's own page, so canonicity is not in question.")

    images = discovery.list_candidate_images(work.id)

    assert images[0].id == gigapixel.id
    assert images[0].is_selected is True
    assert images[0].selection_rationale == "The museum's own page, so canonicity is not in question."
    assert len(images) == 2


def test_the_two_axes_are_kept_apart_because_they_conflict(discovery, propose, add_image):
    """A museum's own page is maximum confidence and may be lower resolution.

    Collapsing them into one number would make the trade invisible and the
    choice unexplainable — which is exactly what the review card has to explain.
    """
    work = propose()
    canonical = add_image(work, url="https://museum.example/1", confidence=0.99, quality_score=0.3)

    stored = discovery.list_candidate_images(work.id)[0]

    assert (stored.confidence, stored.quality_score) == (0.99, 0.3)
    assert stored.id == canonical.id


def test_an_instance_records_where_it_came_from_and_what_is_known_about_its_rights(discovery, propose, add_image):
    work = propose()
    add_image(
        work,
        url="https://artic.edu/artworks/111628",
        rights_status=RightsStatus.PUBLIC_DOMAIN,
        estimated_width=6000,
        estimated_height=4000,
    )

    stored = discovery.list_candidate_images(work.id)[0]

    assert stored.provider == "artic"
    assert stored.rights_status is RightsStatus.PUBLIC_DOMAIN
    assert (stored.estimated_width, stored.estimated_height) == (6000, 4000)


# -- Q11: has this image been rejected for a work the curator still wants? ----


def test_a_rejected_instance_stays_rejected_while_its_work_stays_wanted(discovery, resolved_work, add_image):
    """Q3's trap. One suppression key for both scopes is the bug, and it is
    invisible until a curator wonders why a work they asked to keep never came back."""
    work = resolved_work("Nighthawks")
    turned_down = discovery.list_candidate_images(work.id)[0]
    add_image(work, url="https://better.example/1", confidence=0.4)

    discovery.reject_image(turned_down.id)

    images = {image.id: image for image in discovery.list_candidate_images(work.id)}
    assert images[turned_down.id].rejected_at is not None
    assert images[turned_down.id].is_selected is False
    assert discovery.is_work_suppressed(work.work_dedup_key) is False
    assert discovery.get_candidate_work(work.id).verdict is Verdict.WANTED


def test_a_re_search_never_hands_back_the_instance_that_was_turned_down(discovery, resolved_work, add_image):
    work = resolved_work("Nighthawks")
    turned_down = discovery.list_candidate_images(work.id)[0]
    discovery.reject_image(turned_down.id)
    fresh = add_image(work, url="https://better.example/1", confidence=0.99)

    outcome = discovery.record_resolution(work.id)

    assert outcome.selected.id == fresh.id


# -- Q36 and Q37: which works does the curator want, and why? ----------------
#
# Wanted's two questions. Why a work is wanted — its scan was turned
# down, or nothing was found — is read from its instances rather than stored, so
# the listing carries the count of scans turned down and the verdict carries
# nothing more than the wish.


def test_the_wanted_works_are_listed_across_runs_newest_run_first_with_what_was_turned_down(
    discovery, run, propose, add_image, resolved_work
):
    turned_down = propose("The Elephants")
    on_offer = add_image(turned_down, url="https://museum.example/elephants-1")
    poor = add_image(turned_down, url="https://museum.example/elephants-2", confidence=0.3)
    add_image(turned_down, url="https://museum.example/elephants-3", confidence=0.2)
    discovery.record_resolution(turned_down.id)
    discovery.reject_image(poor.id)
    discovery.reject_image(on_offer.id)
    still_pending = resolved_work("Swans Reflecting Elephants")
    declined = resolved_work("Sleep")
    discovery.set_verdict(declined.id, Verdict.REJECTED)

    later = discovery.start_discovery_run(intent_text="Hopper", initiated_by=InitiatedBy.MCP_CLIENT)
    never_found = propose("Nighthawks", run_id=later.id)
    discovery.record_resolution(never_found.id)
    discovery.want(never_found.id)

    wanted = discovery.list_wanted()

    assert [(entry.work.id, entry.work.discovery_run_id, entry.scans_turned_down) for entry in wanted] == [
        (never_found.id, later.id, 0),
        (turned_down.id, run.id, 2),
    ]
    assert still_pending.id not in {entry.work.id for entry in wanted}


def test_nothing_is_wanted_until_somebody_wants_it(discovery, resolved_work, propose):
    resolved_work()
    discovery.record_resolution(propose("A work no museum holds").id)

    assert discovery.list_wanted() == []


# -- Q12: which works could not be resolved, and which kind of nothing was it? --
#
# A model asked for an artist's famous works will occasionally invent a
# plausible title, so the run must be able to say "these N could not be
# resolved" rather than quietly returning a shorter list. Which of those N are
# evidence of an invented title is a narrower question than it looks: only the
# ones whose `unresolved_reason` is `not_held`. The rest are works the
# collection holds and cannot offer usably, or works whose every scan the
# curator has already turned down.


def test_a_run_reports_how_many_works_it_could_not_resolve(discovery, run, propose, add_image):
    for title in ("Nighthawks", "Automat"):
        found = propose(title)
        add_image(found)
        discovery.record_resolution(found.id)
    for title in ("An Invented Title", "Another Invented Title"):
        discovery.record_resolution(propose(title).id)
    discovery.finish_work_list(run.id)

    completed = discovery.complete_run(run.id)

    assert completed.unresolved_work_count == 2
    assert {work.proposed_title for work in discovery.run_results(run.id).unresolved} == {
        "An Invented Title",
        "Another Invented Title",
    }


def test_the_count_a_run_reported_is_not_rewritten_by_later_work(discovery, run, propose, add_image):
    """It is the run's own report of what it could not do, and must not drift."""
    lost = propose("An Invented Title")
    discovery.record_resolution(lost.id)
    discovery.finish_work_list(run.id)
    discovery.complete_run(run.id)

    resolve = discovery.start_resolve_run(candidate_work_ids=[lost.id], initiated_by=InitiatedBy.WEB_UI)
    add_image(lost, url="https://found-at-last.example/1")
    discovery.record_resolution(lost.id)
    discovery.complete_run(resolve.id)

    assert discovery.get_run(run.id).unresolved_work_count == 1
    assert discovery.get_run(resolve.id).unresolved_work_count == 0
