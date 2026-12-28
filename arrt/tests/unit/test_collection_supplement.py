"""How a run is supplemented from a collection, tested on the collaborator alone.

`CollectionSupplement` holds the policy: which artists are asked about, how many
works survive the bound, how they are spread across artists, which are declined,
and that an offered work is never merged with or presented as a work phase 1
named. Each case builds a run as phase 2 leaves it, straight through the
discovery service, and calls `offer`: no runner, no worker, no wake protocol.
When the runner calls it, and what a failed browse costs a run, is
`test_offered_works.py`'s.
"""

import pytest
from fakes import FakeCollectionBrowse, FakeFinder, a_collection_holding, an_image

from arrt.library.discovery.browse import BrowseQuery, OfferedGroup
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.discovery.supplement import CollectionSupplement, _round_robin
from arrt.library.services.pictures import PictureStore
from arrt.library.services.previews import PreviewCache
from arrt.persistence.discovery_records import InitiatedBy, ResolutionStatus, Verdict, WorkProvenance
from arrt.persistence.records import AcquisitionMethod, RightsStatus, SourceClass


@pytest.fixture
def museum() -> FakeFinder:
    """The source an offered work's preview is fetched from."""
    return FakeFinder()


@pytest.fixture
def collection() -> FakeCollectionBrowse:
    return FakeCollectionBrowse()


@pytest.fixture
def previews(settings, museum) -> PreviewCache:
    return PreviewCache(PictureStore(settings.pictures_path, art_root=settings.art_root, sources=ImageSourcePool([museum])))


@pytest.fixture
def supplement(services, collection, settings) -> CollectionSupplement:
    """The supplement the container's runner builds: this deployment's bound, over the same discovery service."""
    return CollectionSupplement(services.discovery, collection, bound=settings.discovery_settings.offered_works_per_run)


def a_searched_run(services, *works: tuple[str, str | None], resolved: tuple[str, ...] = ()) -> str:
    """A discovery run as phase 2 leaves it: each named work searched, and unresolved unless named in `resolved`."""
    discovery = services.discovery
    run = discovery.start_discovery_run(intent_text="Hard-edge abstraction for a white room", initiated_by=InitiatedBy.MCP_CLIENT)
    for title, artist in works:
        discovery.propose_work(run_id=run.id, proposed_title=title, rationale="Named by phase 1.", proposed_artist=artist)
    discovery.finish_work_list(run.id)
    for work in discovery.list_candidate_works(run.id):
        if work.proposed_title in resolved:
            discovery.record_image(
                candidate_work_id=work.id,
                url=f"https://museum.example/{work.id}",
                provider="artic",
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DEZOOMIFY,
                confidence=0.95,
                estimated_width=6000,
                estimated_height=4500,
                rights_status=RightsStatus.PUBLIC_DOMAIN,
            )
        discovery.record_resolution(work.id)
    return run.id


def works_of(services, run_id):
    return services.discovery.list_candidate_works(run_id)


def offered(services, run_id):
    return [work for work in works_of(services, run_id) if work.provenance is WorkProvenance.OFFERED]


def proposed(services, run_id):
    return [work for work in works_of(services, run_id) if work.provenance is WorkProvenance.PROPOSED]


# -- what an offer is -----------------------------------------------------------


def test_an_offered_work_is_never_presented_as_the_work_the_model_named(services, supplement, collection, previews):
    """The near-match this whole flow forbids, asserted rather than asserted-about.

    The proposed work stays unresolved and holds no image; the offered works are
    separate rows under the collection's own titles. If an offered image were
    ever attached to the named work, that work would be `resolved` — so the
    assertion is on the thing that would actually go wrong.
    """
    run_id = a_searched_run(services, ("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    supplement.offer(run_id, previews)

    (named,) = proposed(services, run_id)
    assert named.resolution_status is ResolutionStatus.UNRESOLVED
    assert services.discovery.list_candidate_images(named.id) == []
    (gift,) = offered(services, run_id)
    assert gift.proposed_title == "Train Landscape"
    assert gift.id != named.id


def test_an_offered_work_carries_which_query_produced_it_and_how_many_it_matched(services, supplement, collection, previews):
    """Being offered one work out of four hundred reads differently from one out of one.

    **The requirement is unchanged; where it is answered is.** `product-brief.md`
    used to ask the *rationale* to say this, and the surface duly printed one
    thirty-word sentence on every offered card. The brief was amended to ask
    the review surface to say it once for the query's group, so the
    work now carries the two facts and no view has to parse a sentence to group
    or reconcile them.

    Asserted as exact values rather than as substrings of prose, which is the
    point of moving them: `"400" in rationale` also passes on a sentence that
    says four thousand, and passes on a cap of 400 that happens to match.
    """
    run_id = a_searched_run(services, ("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings
    collection.matched = {"Ellsworth Kelly": 400}

    supplement.offer(run_id, previews)

    (gift,) = offered(services, run_id)
    assert gift.offered_for_artist == "Ellsworth Kelly"
    assert gift.offered_artist_matched == 400
    # And which museum offered it, kept on the work: the scan it arrived with
    # can be turned down and replaced by another museum's, which would then
    # be credited with an offer it never made.
    assert gift.offered_by == "artic"
    # Still marked as the collection's doing on the work itself, because a card
    # read out of its group must not read as something the model proposed.
    assert "collection" in gift.rationale.lower()


def test_an_offered_work_arrives_reviewable_rather_than_as_a_bare_title(services, supplement, collection, previews):
    """It carries its instance, so the review grid has a picture to show.

    An offered work with no image would be a title a curator cannot judge — worse
    than offering nothing, because it looks like the supplement worked.
    """
    run_id = a_searched_run(services, ("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    supplement.offer(run_id, previews)

    (gift,) = offered(services, run_id)
    assert gift.resolution_status is ResolutionStatus.RESOLVED
    (image,) = services.discovery.list_candidate_images(gift.id)
    assert image.is_selected
    assert image.preview_path, "an offered work's preview must be cached like any other"


# -- what bounds it -------------------------------------------------------------


def test_the_offer_is_bounded_and_spread_across_the_artists_the_run_named(services, supplement, collection, previews, settings):
    """One prolific artist must not fill the allowance.

    The measured case: a run's artists held 51, 12, 5 and 1 offerable works. Take
    them in the collection's order and the whole bound goes to the first — the
    supplement stops being about the intent and becomes about one painter.
    """
    run_id = a_searched_run(services, ("A", "Ellsworth Kelly"), ("B", "Morris Louis"), ("C", "Frank Stella"))
    collection.holdings = a_collection_holding(
        **{
            "Ellsworth Kelly": [f"Kelly {n}" for n in range(20)],
            "Morris Louis": ["Louis 0", "Louis 1"],
            "Frank Stella": ["Stella 0"],
        }
    ).holdings

    supplement.offer(run_id, previews)

    titles = [work.proposed_title for work in offered(services, run_id)]
    assert len(titles) == settings.discovery_settings.offered_works_per_run
    assert "Louis 0" in titles, "a sparse artist was crowded out by a prolific one"
    assert "Stella 0" in titles, "a sparse artist was crowded out by a prolific one"
    assert sum(1 for title in titles if title.startswith("Kelly")) < len(titles)


def test_only_the_artists_whose_works_went_unconfirmed_are_asked_about(services, supplement, collection, previews):
    """A work that resolved needs no supplement, and its artist is not a facet.

    Offering more of a successful artist would pad a run that worked rather than
    answer one that did not.
    """
    run_id = a_searched_run(
        services, ("The Elephants", "Salvador Dalí"), ("Spectrum IV", "Ellsworth Kelly"), resolved=("The Elephants",)
    )
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    supplement.offer(run_id, previews)

    assert collection.asked == [["Ellsworth Kelly"]]


def test_a_run_that_resolved_everything_asks_the_collection_nothing(services, supplement, collection, previews):
    """No unconfirmed work is no supplement, and no request."""
    run_id = a_searched_run(services, ("The Elephants", "Salvador Dalí"), resolved=("The Elephants",))

    supplement.offer(run_id, previews)

    assert collection.asked == []


def test_an_artist_is_asked_about_once_however_many_of_their_works_failed(services, supplement, collection, previews):
    """Two unresolved works by one painter are one question to the collection."""
    run_id = a_searched_run(services, ("A", "Ellsworth Kelly"), ("B", "Ellsworth Kelly"), ("C", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape"]}).holdings

    supplement.offer(run_id, previews)

    assert collection.asked == [["Ellsworth Kelly"]]


def test_a_work_with_no_named_artist_produces_no_facet(services, supplement, collection, previews):
    """Artist adjacency is the only facet built, so an unattributed work has none.

    It is not an error and the run is not held up — there is simply nothing to
    ask the collection about.
    """
    run_id = a_searched_run(services, ("An Untitled Work", None))

    supplement.offer(run_id, previews)

    assert collection.asked == []
    assert offered(services, run_id) == []


# -- what must not happen -------------------------------------------------------


def test_a_work_the_curator_already_rejected_is_never_offered_back(services, supplement, collection, previews):
    """Constraint 7 does not care which route a work came back by.

    A supplement that re-offered declined works would ask a curator to turn down
    the same painting forever, and would do it under a new label.
    """
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape", "Tableau Vert"]}).holdings

    first = a_searched_run(services, ("Spectrum IV", "Ellsworth Kelly"))
    supplement.offer(first, previews)
    turned_down = next(work for work in offered(services, first) if work.proposed_title == "Train Landscape")
    services.discovery.set_verdict(turned_down.id, Verdict.REJECTED, reason="Not for this room.")

    second = a_searched_run(services, ("Spectrum IV", "Ellsworth Kelly"))
    supplement.offer(second, previews)

    assert [work.proposed_title for work in offered(services, second)] == ["Tableau Vert"]


def test_a_work_the_run_already_proposed_is_not_offered_a_second_time(services, supplement, collection, previews):
    """One painting, one card — whichever route found it.

    The collection holding a work the model also named is the ordinary case, not
    an edge one: that is what makes the model's list confirmable at all.
    """
    run_id = a_searched_run(services, ("Train Landscape", "Ellsworth Kelly"))
    collection.holdings = a_collection_holding(**{"Ellsworth Kelly": ["Train Landscape", "Tableau Vert"]}).holdings

    supplement.offer(run_id, previews)

    assert [work.proposed_title for work in offered(services, run_id)] == ["Tableau Vert"]
    assert len(works_of(services, run_id)) == 2


def test_a_work_too_small_for_the_wall_is_not_offered(services, supplement, collection, previews):
    """A named work below the minimum is still shown; a volunteered one is not.

    The difference is that there are hundreds more behind the volunteered one, so
    a work that cannot go on the wall is padding rather than the answer to what
    was asked.
    """
    run_id = a_searched_run(services, ("Spectrum IV", "Ellsworth Kelly"))
    collection.holdings = {
        "Ellsworth Kelly": (
            an_image("A Postage Stamp", artist="Ellsworth Kelly", width=90, height=60),
            an_image("Train Landscape", artist="Ellsworth Kelly", width=6000, height=4500),
        )
    }

    supplement.offer(run_id, previews)

    assert [work.proposed_title for work in offered(services, run_id)] == ["Train Landscape"]


def test_the_same_work_reached_by_two_facets_is_offered_once(services, supplement, collection, previews):
    """A run naming both "Rembrandt" and "Rembrandt van Rijn" gets overlapping buckets."""
    shared = an_image("Old Man with a Gold Chain", artist="Rembrandt van Rijn", width=6000, height=4500)
    run_id = a_searched_run(services, ("A", "Rembrandt"), ("B", "Rembrandt van Rijn"))
    collection.holdings = {"Rembrandt": (shared,), "Rembrandt van Rijn": (shared,)}

    supplement.offer(run_id, previews)

    assert len(offered(services, run_id)) == 1


def test_the_spread_yields_each_work_once_and_takes_the_facets_in_turn():
    """The round robin's own contract, apart from what the store later refuses.

    Tested directly because the service layer independently declines a work the
    run already carries, which hides this from every end-to-end assertion: the
    records come out right whether or not the spread repeats itself. What only
    shows here is the order, and the order is the whole reason it exists.
    """
    shared = an_image("Shared", artist="A", url="https://artic.edu/shared")
    groups = [
        OfferedGroup(
            query=BrowseQuery(artist="A"),
            matched=3,
            works=(an_image("A1", artist="A", url="https://artic.edu/a1"), shared),
        ),
        OfferedGroup(
            query=BrowseQuery(artist="B"),
            matched=2,
            works=(an_image("B1", artist="B", url="https://artic.edu/b1"), shared),
        ),
    ]

    taken = [(found.title, group.query.artist) for found, group in _round_robin(groups)]

    assert taken == [("A1", "A"), ("B1", "B"), ("Shared", "A")], "expected one per facet per pass, each work once"
