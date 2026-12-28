"""Which of a museum's results is actually the work that was asked for.

The case this exists for is the one the live API produced: asking the Art
Institute for *The Persistence of Memory* — which it does not hold, MoMA does —
returns *Ann-In Memory* by Joseph Cornell at a comfortable relevance score. Any
scheme that ranks by the provider's own number attaches that to the request and
reports success, with nothing anywhere saying a different painting was
substituted.

So the tests below are mostly about refusal: what must *not* come back, and the
`unresolved` outcome that must come back instead.
"""

import logging

import pytest
from fakes import FakeRegistry

from arrt.library.discovery.images import FoundImage, ImageQuery, ImageSearchFailure
from arrt.library.discovery.phase_two import (
    CONFIDENT,
    REORDERED_NAME,
    TITLE_ONLY,
    UNATTRIBUTED_RECORD,
    JudgedImage,
    PhaseTwoEngine,
)
from arrt.library.discovery.pool import ImageSourcePool
from arrt.library.registry import RegistryUnavailable
from arrt.library.services.quality import PRESENTATION_MASTER_LONG_EDGE_PX, Fit, QualityProfile
from arrt.persistence.discovery_records import UnresolvedReason
from arrt.persistence.records import AcquisitionMethod, RightsStatus, SourceClass

#: The owner's minimum, written out rather than read from the default so the
#: numbers below are checkable against it.
PROFILE = QualityProfile(minimum_long_edge_px=1000)


def an_instance(title: str, *, artist: str | None = None, width: int = 6949, height: int = 8400, **kwargs) -> FoundImage:
    return FoundImage(
        url=f"https://api.artic.edu/api/v1/artworks/{abs(hash(title)) % 10000}",
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        title=title,
        artist=artist,
        preview_url="https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg",
        estimated_width=width,
        estimated_height=height,
        **kwargs,
    )


class StubSearch:
    """A provider that answers with what it was built to answer."""

    def __init__(self, *instances: FoundImage, fails: bool = False) -> None:
        self._instances = instances
        self._fails = fails

    @property
    def provider(self) -> str:
        return "artic"

    def find_images(self, query: ImageQuery):
        if self._fails:
            raise ImageSearchFailure("the museum could not be reached")
        return self._instances

    def fetch_preview(self, url: str) -> bytes | None:
        return b"jpeg"


def resolve(*instances: FoundImage, title: str, artist: str | None = None):
    """The instances that survived, which is what most of this module is about.

    Tests that care *why* the rest did not survive call `refusals` below; keeping
    them separate means a test asserting on the surviving list cannot pass by
    accidentally reading a refusal set that happens to be empty.
    """
    return (
        PhaseTwoEngine(ImageSourcePool([StubSearch(*instances)]), profile=PROFILE)
        .resolve(ImageQuery(title=title, artist=artist))
        .instances
    )


def refusals(*instances: FoundImage, title: str, artist: str | None = None) -> frozenset[UnresolvedReason]:
    """Which gates turned results away for this work."""
    return (
        PhaseTwoEngine(ImageSourcePool([StubSearch(*instances)]), profile=PROFILE)
        .resolve(ImageQuery(title=title, artist=artist))
        .refusals
    )


# -- the near-match, which is the whole point -----------------------------------


def test_a_real_work_by_a_real_artist_is_refused_when_it_is_not_the_work_asked_for():
    """The measured case: the museum does not hold this painting and says so by omission.

    Every candidate here scored well against the live query. None is the
    requested work, and the correct answer is nothing at all — because an empty
    result makes the work `unresolved` for the one reason that carries the
    invented-work signal, `NOT_HELD`, and a low-confidence near-match launders
    exactly that signal away. Scoped to this case on purpose: the other routes to
    `unresolved` say the collection *has* the work, which is nearly the opposite.
    """
    judged = resolve(
        an_instance("Ann-In Memory", artist="Joseph Cornell"),
        an_instance("In Memory of My Father", artist="Sylvia Plimack Mangold"),
        an_instance("A Memory", artist="Gene Charlton"),
        title="The Persistence of Memory",
        artist="Salvador Dalí",
    )

    assert judged == []


def test_the_same_title_by_a_different_painter_is_refused_rather_than_scored_lower():
    """A deduction still selects the wrong one whenever the right one is absent.

    The collection really does hold two *American Gothic*s, so this is not a
    hypothetical: a scheme that merely ranked Grant Wood above Elizabeth Layton
    would attach hers to a request for his the moment his was missing.
    """
    judged = resolve(an_instance("American Gothic", artist="Elizabeth Layton"), title="American Gothic", artist="Grant Wood")

    assert judged == []


# -- which gate refused, which is what an empty result has to be able to say ----
#
# An empty judgement is the same object however it was arrived at, so the reason
# has to be carried out of here or it is gone: the discarded results never become
# rows, and nothing downstream can reconstruct why they were discarded.


def test_a_collection_holding_no_such_title_reports_not_held():
    """The invented-work signal, and the only refusal that carries it."""
    refused = refusals(
        an_instance("Ann-In Memory", artist="Joseph Cornell"),
        title="The Persistence of Memory",
        artist="Salvador Dalí",
    )

    assert refused == {UnresolvedReason.NOT_HELD}


def test_a_collection_holding_the_title_under_another_painter_reports_identity_refused():
    """Nearly the opposite of `not_held`: the collection has it, under another name."""
    refused = refusals(an_instance("American Gothic", artist="Elizabeth Layton"), title="American Gothic", artist="Grant Wood")

    assert refused == {UnresolvedReason.IDENTITY_REFUSED}


def test_a_matching_record_the_provider_could_not_size_reports_size_unknown():
    sizeless = an_instance("American Gothic", artist="Grant Wood", width=None, height=None)

    refused = refusals(sizeless, title="American Gothic", artist="Grant Wood")

    assert refused == {UnresolvedReason.SIZE_UNKNOWN}


@pytest.mark.parametrize(
    ("asked", "holds", "named"),
    [
        ("Grant Wood", "Grant Wood", True),
        ("Grant Wood", "Wood Grant", True),
        (None, "Grant Wood", True),
        ("Grant Wood", None, False),
        ("Grant Wood", "Elizabeth Layton", False),
    ],
    ids=["by-its-artist", "in-another-order", "a-work-with-no-artist", "record-names-nobody", "another-artist"],
)
@pytest.mark.parametrize("sized", [True, False], ids=["sized", "no-size"])
def test_a_search_says_whether_a_record_named_the_work_whatever_became_of_its_image(asked, holds, named, sized):
    """A record with no size is refused and becomes no row, so nothing later could tell it was there."""
    size = {} if sized else {"width": None, "height": None}
    record = an_instance("American Gothic", artist=holds, **size)
    engine = PhaseTwoEngine(ImageSourcePool([StubSearch(record)]), profile=PROFILE)

    found = engine.resolve(ImageQuery(title="American Gothic", artist=asked))

    assert found.named is named
    assert not (found.instances and not sized)


@pytest.mark.parametrize("title", ["Untitled (1974)", "1953"], ids=["names-nothing", "a-number"])
@pytest.mark.parametrize(("artist", "named"), [(None, False), ("Clyfford Still", True)], ids=["no-artist", "by-its-artist"])
def test_a_title_some_holder_is_bound_to_have_names_a_work_only_with_its_artist(title, artist, named):
    """As a search result does: an *Untitled* by somebody is no record of this one."""
    engine = PhaseTwoEngine(ImageSourcePool([StubSearch(an_instance(title, artist="Clyfford Still"))]), profile=PROFILE)

    found = engine.resolve(ImageQuery(title=title, artist=artist))

    assert (len(found.instances), found.named) == (1, named)


def test_a_search_that_names_the_work_once_says_so_whatever_the_next_record_is():
    records = (an_instance("American Gothic", artist="Grant Wood"), an_instance("American Gothic"), an_instance("Nighthawks"))
    engine = PhaseTwoEngine(ImageSourcePool([StubSearch(*records)]), profile=PROFILE)

    assert engine.resolve(ImageQuery(title="American Gothic", artist="Grant Wood")).named is True


def test_the_two_ways_a_result_can_fail_identity_are_reported_apart():
    """The distinction the whole column exists for, in one search.

    A single query returns both a different painting and the right title under
    the wrong painter. Reporting one label for the pair would answer "the museum
    does not have it" about a museum that demonstrably does.
    """
    refused = refusals(
        an_instance("A Memory", artist="Gene Charlton"),
        an_instance("American Gothic", artist="Elizabeth Layton"),
        title="American Gothic",
        artist="Grant Wood",
    )

    assert refused == {UnresolvedReason.NOT_HELD, UnresolvedReason.IDENTITY_REFUSED}


def test_a_provider_that_returns_nothing_at_all_refuses_nothing():
    """No record came back to refuse, which downstream reads as `not_held` — vacuously true.

    Asserted here rather than left implicit because an empty refusal set and a
    `not_held` refusal are different objects that mean the same thing, and a
    derivation that defaulted the other way would call an empty search a
    disagreement about an artist nobody named.
    """
    assert refusals(title="American Gothic", artist="Grant Wood") == frozenset()


def test_a_work_that_resolves_cleanly_refuses_nothing():
    """An assertion that would pass on an always-empty set is worth nothing, so this pins the other side."""
    held = an_instance("American Gothic", artist="Grant Wood")

    assert refusals(held, title="American Gothic", artist="Grant Wood") == frozenset()


def test_the_engine_never_reports_a_reason_that_is_read_from_stored_rows():
    """The engine's vocabulary is the shallow gates only, and the depth ranking relies on it.

    `BELOW_FLOOR` and `ALL_REJECTED` share a depth, which is safe precisely
    because they are derived where the rows are and can never appear in a
    refusal set to be ranked against each other. Nothing else states that, so an
    engine that started emitting one would introduce a silent tie broken by set
    iteration order — a wrong label on a work, chosen by nothing.

    Written as a set difference rather than as a list of the three it may emit,
    so a sixth member added to the enum is covered by the rule instead of missed
    by an inventory taken today.
    """
    from_rows = {UnresolvedReason.BELOW_FLOOR, UnresolvedReason.ALL_REJECTED}
    emitted = refusals(
        an_instance("A Memory", artist="Gene Charlton"),
        an_instance("American Gothic", artist="Elizabeth Layton"),
        an_instance("American Gothic", artist="Grant Wood", width=None, height=None),
        an_instance("Small Study", artist="Grant Wood", width=300, height=200),
        title="American Gothic",
        artist="Grant Wood",
    )

    assert emitted & from_rows == set(), "the engine emitted a reason only the store may derive"
    assert emitted, "the fixture refused nothing, so this would pass with the check removed"


def test_the_right_painter_is_kept_when_both_are_offered():
    judged = resolve(
        an_instance("American Gothic", artist="Elizabeth Layton"),
        an_instance("American Gothic", artist="Grant Wood"),
        title="American Gothic",
        artist="Grant Wood",
    )

    assert [entry.found.artist for entry in judged] == ["Grant Wood"]
    assert judged[0].confidence == CONFIDENT


# -- identity, derived from the module that already owns it ---------------------


@pytest.mark.parametrize(
    ("asked", "held"),
    [
        ("The Persistence of Memory", "The Persistence of Memory (1931)"),
        ("Coquelicots", "Coquelicots (The Poppies)"),
        ("Nighthawks", "nighthawks"),
        ("Dalí's Study", "Dali's Study"),
    ],
)
def test_cataloguing_variation_in_a_title_is_not_a_different_work(asked, held):
    """Normalisation comes from `dedup`, so this agrees with the dedup key by construction.

    A second normalisation written here would be free to drift from the one the
    persisted identity is built with, and the two disagreeing is how one painting
    becomes two rows.
    """
    judged = resolve(an_instance(held, artist="Someone"), title=asked, artist="Someone")

    assert len(judged) == 1


@pytest.mark.parametrize(
    ("asked_artist", "held_artist", "expected"),
    [
        ("Grant Wood", "Grant Wood", CONFIDENT),
        ("El Greco", "El Greco (Domenikos Theotokopoulos)", CONFIDENT),
        (None, "Grant Wood", TITLE_ONLY),
        ("Grant Wood", None, UNATTRIBUTED_RECORD),
    ],
)
def test_confidence_reflects_how_much_of_the_identity_was_confirmable(asked_artist, held_artist, expected):
    """Three tiers, because a title alone is a weaker identity than a title and a painter."""
    judged = resolve(an_instance("American Gothic", artist=held_artist), title="American Gothic", artist=asked_artist)

    assert judged[0].confidence == expected


@pytest.mark.parametrize(
    ("asked", "culture", "expected"),
    [
        pytest.param("Moche culture", "Moche", CONFIDENT, id="the culture asked, with the word after it"),
        pytest.param("moche", "Moche", CONFIDENT, id="the culture asked, in another case"),
        pytest.param("Inca culture", "Moche", UNATTRIBUTED_RECORD, id="another culture"),
        pytest.param("Japanese", "Japan", UNATTRIBUTED_RECORD, id="a people's adjective is not its place"),
        pytest.param("Moche people", "Moche", UNATTRIBUTED_RECORD, id="only the word culture is dropped"),
        pytest.param("culture", "Culture", CONFIDENT, id="the word alone is a name, not dropped to nothing"),
        pytest.param("Grant Wood", "Moche", UNATTRIBUTED_RECORD, id="a person asked"),
        pytest.param(None, "Moche", TITLE_ONLY, id="no artist asked"),
    ],
)
def test_a_makerless_record_is_confident_only_for_the_culture_it_records(asked, culture, expected):
    """The museum records a culture in the maker's place; asked for that culture, the record confirms it."""
    (entry,) = resolve(an_instance("Stirrup Spout Vessel", culture=culture), title="Stirrup Spout Vessel", artist=asked)

    assert entry.confidence == expected


@pytest.mark.parametrize(
    ("asked", "maker", "expected"),
    [
        pytest.param("Moche culture", "Moche", CONFIDENT, id="the culture asked, with the word after it"),
        pytest.param("Moche", "Moche culture", CONFIDENT, id="the word on the record's side"),
        pytest.param("Inca culture", "Moche", None, id="another culture"),
        pytest.param("Wood culture", "Grant Wood", None, id="a person is not the culture of their surname"),
    ],
)
def test_a_record_naming_a_culture_as_its_maker_agrees_with_that_culture_asked_for(asked, maker, expected):
    """A museum that keeps a culture as an agent names it where a person's name goes; "culture" after it is the same people."""
    judged = resolve(an_instance("Stirrup Spout Vessel", artist=maker), title="Stirrup Spout Vessel", artist=asked)

    assert [entry.confidence for entry in judged] == ([] if expected is None else [expected])
    for entry in judged:
        assert f"by {maker}, matching the requested title and culture." in entry.rationale


def test_a_record_naming_a_person_is_judged_on_the_person_whatever_culture_it_carries():
    """A culture beside a maker never stands in for the maker: the asked artist must still agree with the person."""
    found = an_instance("Stirrup Spout Vessel", artist="Grant Wood", culture="Moche")

    assert resolve(found, title="Stirrup Spout Vessel", artist="Moche culture") == []


@pytest.mark.parametrize(
    ("asked", "said", "unsaid"),
    [
        pytest.param(
            "Moche culture",
            "holds this as 'Stirrup Spout Vessel', and records it as Moche, with no named maker, "
            "matching the requested title and culture.",
            "no artist recorded",
            id="the culture asked",
        ),
        pytest.param(
            "Inca culture",
            "records it as Moche, with no named maker, matching the requested title; the record names no artist",
            "and culture",
            id="another culture",
        ),
    ],
)
def test_the_card_says_which_culture_the_record_names_rather_than_that_it_names_none(asked, said, unsaid):
    (entry,) = resolve(an_instance("Stirrup Spout Vessel", culture="Moche"), title="Stirrup Spout Vessel", artist=asked)

    assert said in entry.rationale
    assert unsaid not in entry.rationale


def test_a_request_whose_artist_keys_to_nothing_is_of_no_culture():
    """Constructed: asked by "?" for a record printing "—", two names that key to nothing, which are not one culture."""
    (entry,) = resolve(an_instance("Stirrup Spout Vessel", culture="—"), title="Stirrup Spout Vessel", artist="?")

    assert entry.confidence == TITLE_ONLY
    assert "the request named no artist" in entry.rationale
    assert "and culture" not in entry.rationale


def test_a_culture_on_the_works_own_page_is_confident_and_says_so():
    """The title differs, the item records the page, and the record's culture is the one asked."""
    found = a_moma_page(artist=None, culture="Moche")

    (entry,) = linked_resolution(found, registry=FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}), artist="Moche culture").instances

    assert entry.confidence == CONFIDENT
    assert "Wikidata item records, of the requested culture" in entry.rationale


# -- an image whose title and artist are the registry item's --------------------


def a_registry_file(*, artist: str | None = "Robert Delaunay", width: int = 3648, height: int = 2736) -> FoundImage:
    """A file found through the work's Wikidata item, under the item's label and creator, as Commons reports one."""
    return FoundImage(
        url="https://upload.wikimedia.org/wikipedia/commons/2/21/Robert_Delaunay%2C_Nature_morte_au_perroquet.jpg",
        provider="commons",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP,
        title="Still Life with a Parrot",
        artist=artist,
        estimated_width=width,
        estimated_height=height,
        from_registry=True,
    )


@pytest.mark.parametrize(
    ("asked", "said"),
    [
        pytest.param(
            "Robert Delaunay",
            "Wikidata's item for this work is 'Still Life with a Parrot' by Robert Delaunay, matching the requested "
            "title and artist; Wikimedia Commons holds the picture for that item, and no museum record was compared.",
            id="title and artist",
        ),
        pytest.param(
            None,
            "matching the requested title; the request named no artist; Wikimedia Commons holds the picture for that "
            "item, and no museum record was compared.",
            id="no artist asked",
        ),
    ],
)
def test_an_image_named_by_the_registry_says_wikidata_was_compared_and_no_museum_record(asked, said):
    """The identity check compared the request with Wikidata's item, so the card never says a museum holds it."""
    engine = PhaseTwoEngine(ImageSourcePool([CommonsStub(a_registry_file())]), profile=PROFILE)

    (entry,) = engine.resolve(ImageQuery(title="Still Life with a Parrot", artist=asked)).instances

    assert said in entry.rationale
    assert "holds this as" not in entry.rationale


def test_an_image_whose_item_credits_two_makers_says_the_item_credits_the_one_asked():
    """Constructed: an item whose creator is written as two makers, one of them asked; it is the item's credit, not a museum's."""
    found = a_registry_file(artist="Willem de Passe and Magdalena de Passe")
    engine = PhaseTwoEngine(ImageSourcePool([CommonsStub(found)]), profile=PROFILE)

    (entry,) = engine.resolve(ImageQuery(title="Still Life with a Parrot", artist="Magdalena de Passe")).instances

    assert "by the requested artist among the makers the item credits" in entry.rationale
    assert "the museum credits" not in entry.rationale


def test_an_image_named_by_the_registry_with_no_creator_says_the_item_names_none():
    engine = PhaseTwoEngine(ImageSourcePool([CommonsStub(a_registry_file(artist=None))]), profile=PROFILE)

    (entry,) = engine.resolve(ImageQuery(title="Still Life with a Parrot", artist="Robert Delaunay")).instances

    assert entry.confidence == UNATTRIBUTED_RECORD
    assert "is 'Still Life with a Parrot', with no creator recorded" in entry.rationale
    assert "the item names no artist to confirm it" in entry.rationale
    assert "the record" not in entry.rationale


class CommonsStub(StubSearch):
    @property
    def provider(self) -> str:
        return "commons"


def test_confidence_never_reaches_certainty():
    """This is a textual identity match, not an inspection of the picture.

    Reserving the top of the range leaves somewhere for a provider that can
    actually verify the image to go, and stops a strong-but-textual match from
    reading as proof.
    """
    judged = resolve(an_instance("American Gothic", artist="Grant Wood"), title="American Gothic", artist="Grant Wood")

    assert 0 < judged[0].confidence < 1.0


# -- the quality minimum --------------------------------------------------------


def test_an_instance_below_the_minimum_is_kept_and_labelled_rather_than_hidden():
    """Not a rejection: shown, sized, and selectable by a curator who wants it."""
    judged = resolve(an_instance("Small Study", artist="Someone", width=600, height=400), title="Small Study", artist="Someone")

    assert len(judged) == 1
    assert judged[0].below_minimum is True
    assert judged[0].fit is Fit.BELOW_MINIMUM
    assert "below the quality minimum" in judged[0].rationale
    assert "not selected automatically" in judged[0].rationale


@pytest.mark.parametrize(
    ("width", "height", "said", "unsaid"),
    [
        pytest.param(600, 400, "below the quality minimum", "meets", id="below the minimum"),
        pytest.param(2000, 1500, "meets the quality minimum", "below", id="meets the minimum"),
    ],
)
def test_the_selection_sentence_names_the_scan_s_pixels_and_no_inches(width, height, said, unsaid):
    """The owner's ruling, 2026-10-02: the scan's size in pixels, and no inches.

    This replaced an assertion that the sentence carried the rendered size in
    inches. Inches are the long edge on the one panel this server is configured
    for, after the mat, and beside a picture they read as a fact about the
    picture; the number a curator judging a small scan needs is still in the
    sentence, as the scan's pixels. Every verdict, because each has its own
    clause and any of them could carry a unit back in. There
    are two verdicts, and each clause is asserted absent from the other's
    sentence.
    """
    judged = resolve(an_instance("Study", artist="Someone", width=width, height=height), title="Study", artist="Someone")

    sentence = judged[0].rationale
    assert f"{width:,} × {height:,} px" in sentence
    assert said in sentence
    assert unsaid not in sentence
    assert "inch" not in sentence
    assert "″" not in sentence


def test_instances_below_the_minimum_sort_behind_every_instance_that_meets_it():
    """Ordering is what makes the first-recorded instance the one that gets selected."""
    judged = resolve(
        an_instance("Study", artist="Someone", width=600, height=400),
        an_instance("Study", artist="Someone", width=6000, height=4000),
        title="Study",
        artist="Someone",
    )

    assert [entry.below_minimum for entry in judged] == [False, True]


def test_a_bigger_scan_of_the_same_work_outranks_a_smaller_one():
    """Quality breaks ties between instances that are equally, credibly the work."""
    judged = resolve(
        an_instance("Nighthawks", artist="Edward Hopper", width=1600, height=1200),
        an_instance("Nighthawks", artist="Edward Hopper", width=6000, height=4500),
        title="Nighthawks",
        artist="Edward Hopper",
    )

    assert judged[0].found.estimated_width == 6000
    assert judged[0].quality_score > judged[1].quality_score


def test_a_tall_master_with_resolution_to_spare_outranks_a_smaller_one_that_suits_a_wide_screen():
    """Aspect ratio must not be read as resolution — the requirement says so outright.

    On a wide screen a 6949x8400 portrait renders *shorter* than a 2000x1500
    landscape that suits the shape, and a ranking by rendered inches once
    preferred the smaller file for it. The long edge has no screen to be fooled
    by: the portrait's is four times the landscape's, and it is the better file.
    Both meet the minimum, so the order is decided within the band.
    """
    portrait = an_instance("Study", artist="Someone", width=6949, height=8400)
    landscape = an_instance("Study", artist="Someone", width=2000, height=1500)

    judged = resolve(landscape, portrait, title="Study", artist="Someone")

    assert judged[0].found is portrait
    assert [entry.fit for entry in judged] == [Fit.MEETS_MINIMUM, Fit.MEETS_MINIMUM]
    assert judged[0].quality_score > judged[1].quality_score


def test_extra_pixels_stop_counting_at_the_presentation_master_s_cap():
    """No wall is shown more than the master holds, so two scans both past the
    cap tie on resolution, while below it the bigger still wins."""
    past_the_cap = [
        an_instance("Study", artist="Someone", width=PRESENTATION_MASTER_LONG_EDGE_PX + 320, height=6000),
        an_instance("Study", artist="Someone", width=PRESENTATION_MASTER_LONG_EDGE_PX * 2, height=9000),
    ]
    under = [
        an_instance("Study", artist="Someone", width=5000, height=4000),
        an_instance("Study", artist="Someone", width=7000, height=5000),
    ]

    level = resolve(*past_the_cap, title="Study", artist="Someone")
    graded = resolve(*under, title="Study", artist="Someone")

    assert level[0].quality_score == level[1].quality_score
    assert graded[0].found.estimated_width == 7000
    assert graded[0].quality_score > graded[1].quality_score


def test_quality_never_overturns_confidence():
    """A gorgeous scan of the wrong painting is worse than a modest scan of the right one.

    Both survive the identity check here — the request names no artist, so a
    record naming one and a record naming none are both credible — and the
    weaker identity must still lose despite being the larger file.
    """
    judged = resolve(
        an_instance("Nighthawks", artist=None, width=9000, height=7000),
        an_instance("Nighthawks", artist="Edward Hopper", width=1400, height=1100),
        title="Nighthawks",
        artist="Edward Hopper",
    )

    assert judged[0].found.artist == "Edward Hopper"
    assert judged[0].quality_score < judged[1].quality_score


def test_an_instance_the_provider_could_not_size_is_dropped():
    """One recorded without dimensions is indistinguishable from one that meets the minimum."""
    judged = resolve(
        FoundImage(
            url="https://example.org/1",
            provider="somewhere",
            source_class=SourceClass.CONTEMPORARY_WEB,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            title="Nighthawks",
            artist="Edward Hopper",
        ),
        title="Nighthawks",
        artist="Edward Hopper",
    )

    assert judged == []


# -- rights, which inform quality without gating anything -----------------------


def test_rights_break_a_tie_between_otherwise_identical_instances():
    """An institution's own public-domain scan is usually the authoritative file."""
    judged = resolve(
        an_instance("Nighthawks", artist="Edward Hopper", rights_status=RightsStatus.IN_COPYRIGHT),
        an_instance("Nighthawks", artist="Edward Hopper", rights_status=RightsStatus.PUBLIC_DOMAIN),
        title="Nighthawks",
        artist="Edward Hopper",
    )

    assert judged[0].found.rights_status is RightsStatus.PUBLIC_DOMAIN


def test_rights_never_exclude_an_instance_and_never_beat_resolution():
    """Constraint 13: rights gate nothing. An in-copyright larger scan still wins."""
    judged = resolve(
        an_instance("Nighthawks", artist="Edward Hopper", width=1400, height=1100, rights_status=RightsStatus.PUBLIC_DOMAIN),
        an_instance("Nighthawks", artist="Edward Hopper", width=8000, height=6000, rights_status=RightsStatus.IN_COPYRIGHT),
        title="Nighthawks",
        artist="Edward Hopper",
    )

    assert len(judged) == 2, "nothing is excluded on rights"
    assert judged[0].found.rights_status is RightsStatus.IN_COPYRIGHT


# -- failure is not the same as finding nothing ---------------------------------


def test_a_provider_that_cannot_be_reached_raises_rather_than_answering_empty():
    """Empty means "your painting is not in this collection"; that is a different claim."""
    engine = PhaseTwoEngine(ImageSourcePool([StubSearch(fails=True)]), profile=PROFILE)

    with pytest.raises(ImageSearchFailure):
        engine.resolve(ImageQuery(title="Nighthawks"))


def test_a_rationale_names_the_museums_own_title_so_a_substitution_would_be_visible():
    """The card says what the provider calls it, which is how a curator catches a wrong match."""
    judged = resolve(
        an_instance("American Gothic (1930)", artist="Grant Wood"),
        title="American Gothic",
        artist="Grant Wood",
    )

    assert "American Gothic (1930)" in judged[0].rationale
    assert "Grant Wood" in judged[0].rationale


# -- a page the work's Wikidata item records ------------------------------------
#
# MoMA holds Taeuber-Arp's *Composition of Circles and Overlapping Angles* as
# *Composition*. A shorter title alone would match every Composition she made, so
# what identifies the record is the work's item recording its page.

MOMA_PAGE = "https://www.moma.org/collection/works/37346"
LONG_TITLE = "Composition of Circles and Overlapping Angles"


def a_moma_page(
    title: str = "Composition", *, artist: str | None = "Sophie Taeuber-Arp", url: str = MOMA_PAGE, culture: str | None = None
) -> FoundImage:
    return FoundImage(
        url=url,
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP,
        title=title,
        artist=artist,
        estimated_width=2000,
        estimated_height=1992,
        culture=culture,
    )


def linked_resolution(*instances: FoundImage, registry, qid: str | None = "Q19884054", artist: str | None = "Sophie Taeuber-Arp"):
    return PhaseTwoEngine(ImageSourcePool([StubSearch(*instances)]), profile=PROFILE, registry=registry).resolve(
        ImageQuery(title=LONG_TITLE, artist=artist, qid=qid)
    )


def test_a_page_the_works_item_records_is_the_work_under_its_holders_title():
    """The case run 3 refused: the right record, under MoMA's shorter title."""
    resolution = linked_resolution(a_moma_page(), registry=FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}))

    assert [entry.found.url for entry in resolution.instances] == [MOMA_PAGE]
    assert resolution.instances[0].confidence == CONFIDENT
    assert resolution.refusals == frozenset()


def test_the_card_says_the_title_differs_and_what_identified_it():
    """A curator reading "Composition" on a card for a longer title needs the reason it is there."""
    rationale = linked_resolution(a_moma_page(), registry=FakeRegistry(pages={"Q19884054": [MOMA_PAGE]})).instances[0].rationale

    assert "'Composition'" in rationale
    assert "Wikidata item records" in rationale
    assert "matching the requested title" not in rationale


def test_a_page_the_works_item_does_not_record_is_refused_on_its_title():
    """Another *Composition* page, which the item does not name, is one of the others."""
    registry = FakeRegistry(pages={"Q19884054": [MOMA_PAGE]})
    resolution = linked_resolution(a_moma_page(url="https://www.moma.org/collection/works/99999"), registry=registry)

    assert resolution.instances == []
    assert resolution.refusals == frozenset({UnresolvedReason.NOT_HELD})


def test_a_recorded_page_by_another_artist_is_still_refused():
    """The link settles the title, not the artist: an item recording a page whose
    record names somebody else is a disagreement to refuse, not to resolve."""
    resolution = linked_resolution(a_moma_page(artist="Jean Arp"), registry=FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}))

    assert resolution.instances == []
    assert resolution.refusals == frozenset({UnresolvedReason.IDENTITY_REFUSED})


def test_a_page_the_item_spells_differently_fails_closed():
    """Matched exactly, as the item spells it: a guess at which spellings are one
    address would be a second identity rule, and refusing is the direction a later
    search can undo."""
    resolution = linked_resolution(
        a_moma_page(url="https://moma.org/collection/works/37346"), registry=FakeRegistry(pages={"Q19884054": [MOMA_PAGE]})
    )

    assert resolution.instances == []


def test_a_work_with_no_item_never_asks_the_registry():
    registry = FakeRegistry(pages={"Q19884054": [MOMA_PAGE]})

    resolution = linked_resolution(a_moma_page(), registry=registry, qid=None)

    assert resolution.instances == []
    assert registry.pages_asked == []


def test_a_work_whose_titles_all_match_never_asks_the_registry():
    registry = FakeRegistry(pages={"Q19884054": [MOMA_PAGE]})

    resolution = linked_resolution(a_moma_page(LONG_TITLE), registry=registry)

    assert len(resolution.instances) == 1
    assert registry.pages_asked == []


def test_the_registry_is_asked_once_however_many_titles_differ():
    """One question per work, not per result: a search answering a page of near-matches
    would otherwise ask Wikidata once for each."""
    registry = FakeRegistry(pages={"Q19884054": [MOMA_PAGE]})

    linked_resolution(
        a_moma_page(),
        a_moma_page("Composition with Lines", url="https://www.moma.org/collection/works/2"),
        a_moma_page("Untitled", url="https://www.moma.org/collection/works/3"),
        registry=registry,
    )

    assert registry.pages_asked == ["Q19884054"]


def test_a_registry_that_cannot_be_asked_leaves_the_titles_to_decide(caplog):
    """No link is not a fault in the run: the work is refused on its title, as
    before there was a link, and the reason is logged where it can be read."""
    with caplog.at_level(logging.WARNING):
        resolution = linked_resolution(a_moma_page(), registry=FakeRegistry(failing=True))

    assert resolution.instances == []
    assert resolution.refusals == frozenset({UnresolvedReason.NOT_HELD})
    assert [getattr(record, "event", None) for record in caplog.records] == ["phase_two.link_unavailable"]


def test_with_no_registry_only_the_title_identifies_a_work():
    resolution = linked_resolution(a_moma_page(), registry=None)

    assert resolution.instances == []


@pytest.mark.parametrize(
    ("asked_artist", "held_artist", "confidence", "said"),
    [
        ("Sophie Taeuber-Arp", "Sophie Taeuber-Arp", CONFIDENT, ", by the requested artist"),
        (None, "Sophie Taeuber-Arp", TITLE_ONLY, "; the request named no artist"),
        ("Sophie Taeuber-Arp", None, UNATTRIBUTED_RECORD, "; the record names no artist to confirm it"),
    ],
)
def test_a_linked_record_is_kept_at_the_confidence_its_artists_allow(asked_artist, held_artist, confidence, said):
    """The link settles the title only, so the artist tiers decide as they do for a
    matching title, and the card says which half confirmed it."""
    (entry,) = linked_resolution(
        a_moma_page(artist=held_artist), registry=FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}), artist=asked_artist
    ).instances

    assert entry.confidence == confidence
    assert said in entry.rationale


@pytest.mark.parametrize(
    ("registry", "qid", "url", "link"),
    [
        (None, "Q19884054", MOMA_PAGE, "no_registry"),
        (FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}), None, MOMA_PAGE, "no_qid"),
        (FakeRegistry(failing=True), "Q19884054", MOMA_PAGE, "registry_unavailable"),
        (FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}), "Q19884054", "https://www.moma.org/collection/works/9", "not_recorded"),
    ],
)
def test_a_refusal_on_its_title_says_why_no_link_settled_it(registry, qid, url, link, caplog):
    """Run 3's refusal of row 13 had one journal line for four different facts.
    Each has its own word now, with the page and the item beside it."""
    with caplog.at_level(logging.INFO):
        linked_resolution(a_moma_page(url=url), registry=registry, qid=qid)

    (refused,) = [record for record in caplog.records if getattr(record, "event", None) == "phase_two.not_the_work"]
    assert (refused.link, refused.found_url, refused.qid) == (link, url, qid)


@pytest.mark.parametrize(("title", "link"), [("Composition", "linked"), (LONG_TITLE, "title_matched")])
def test_an_artist_refusal_says_how_the_title_was_settled(title, link, caplog):
    with caplog.at_level(logging.INFO):
        linked_resolution(a_moma_page(title, artist="Jean Arp"), registry=FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}))

    (refused,) = [record for record in caplog.records if getattr(record, "event", None) == "phase_two.not_the_work"]
    assert refused.link == link


def test_a_holders_leading_article_passes_the_title_gate():
    """Run 3's other refusal: MoMA's *The Tree*, asked for as "Tree", with no link to help."""
    assert len(resolve(an_instance("The Tree", artist="Agnes Martin"), title="Tree", artist="Agnes Martin")) == 1


# -- a holder's name for the artist that Wikidata records -----------------------
#
# Art UK writes "Laurence Stephen Lowry"; the Library's artist is Wikidata's label,
# "L. S. Lowry". Under the key alone the two disagree, and the right image was
# refused even on the page Lowry's work's item records.

LOWRY_WORK = "Q119294634"
LOWRY = "Q1354277"
ARTUK_PAGE = "https://artuk.org/discover/artworks/portrait-of-a-house-162388"
LOWRY_NAMES = {LOWRY: {"L. S. Lowry", "Laurence Stephen Lowry", "Lowry, Lawrence Stephen", "LS Lowry"}}
TAEUBER_ARP = "Q123307"
JEAN_ARP = "Q153739"
#: Both makers of a collaboration, each with their own names: neither name is the other's.
COUPLE_NAMES = {
    TAEUBER_ARP: {"Sophie Taeuber-Arp", "Sophie Taeuber", "Sophie Henriette Taeuber-Arp"},
    JEAN_ARP: {"Jean Arp", "Hans Arp"},
}


def an_artuk_record(title: str = "Portrait of a House", *, artist: str = "Laurence Stephen Lowry", url: str = ARTUK_PAGE):
    return FoundImage(
        url=url,
        provider="artic",  # the stub provider this module wires; the page is Art UK's
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP,
        title=title,
        artist=artist,
        estimated_width=3000,
        estimated_height=2400,
    )


def lowry_registry(*, pages=(ARTUK_PAGE,), names=None) -> FakeRegistry:
    return FakeRegistry(pages={LOWRY_WORK: list(pages)}, names={LOWRY_WORK: LOWRY_NAMES if names is None else names})


def lowry_resolution(*instances: FoundImage, registry, artist: str | None = "L. S. Lowry", qid: str | None = LOWRY_WORK):
    return PhaseTwoEngine(ImageSourcePool([StubSearch(*instances)]), profile=PROFILE, registry=registry).resolve(
        ImageQuery(title="Portrait of a House", artist=artist, qid=qid)
    )


def refusal_line(caplog) -> logging.LogRecord:
    (refused,) = [record for record in caplog.records if getattr(record, "event", None) == "phase_two.not_the_work"]
    return refused


def test_a_holders_full_name_is_the_artist_wikidata_labels_by_initials_on_the_items_page(caplog):
    with caplog.at_level(logging.INFO):
        resolution = lowry_resolution(an_artuk_record(), registry=lowry_registry())

    (entry,) = resolution.instances
    assert entry.confidence == CONFIDENT
    assert resolution.refusals == frozenset()
    assert "matching the requested title, on the page the work's Wikidata item records" in entry.rationale
    assert "by the requested artist under another name Wikidata records for them" in entry.rationale
    (renamed,) = [record for record in caplog.records if getattr(record, "event", None) == "phase_two.renamed"]
    assert (renamed.work_artist, renamed.found_artist, renamed.qid) == ("L. S. Lowry", "Laurence Stephen Lowry", LOWRY_WORK)


def test_a_differing_title_and_a_differing_name_on_the_items_page_say_both():
    (entry,) = lowry_resolution(an_artuk_record("A House, Portrait"), registry=lowry_registry()).instances

    assert entry.rationale.startswith(
        "Art Institute of Chicago holds this as 'A House, Portrait' by Laurence Stephen Lowry, a different title,"
    )
    assert "under another name Wikidata records for them" in entry.rationale


def test_the_same_name_off_the_items_page_is_still_refused(caplog):
    """A title match alone is not enough beside an alias: "Bruegel" names the father and the son who copied him."""
    with caplog.at_level(logging.INFO):
        resolution = lowry_resolution(
            an_artuk_record(url="https://artuk.org/discover/artworks/another-house-1"), registry=lowry_registry()
        )

    assert resolution.instances == []
    assert resolution.refusals == {UnresolvedReason.IDENTITY_REFUSED}
    assert refusal_line(caplog).names == "not_recorded"


def test_an_exact_artist_asks_wikidata_nothing_and_says_nothing_of_other_names(caplog):
    registry = lowry_registry()
    with caplog.at_level(logging.INFO):
        (entry,) = lowry_resolution(an_artuk_record(artist="L. S. Lowry"), registry=registry).instances

    assert (registry.pages_asked, registry.names_asked) == ([], [])
    assert "another name" not in entry.rationale
    assert "matching the requested title and artist" in entry.rationale
    assert not [record for record in caplog.records if getattr(record, "event", None) == "phase_two.renamed"]


def test_the_names_are_asked_once_however_many_records_need_them():
    registry = lowry_registry(pages=(ARTUK_PAGE, ARTUK_PAGE + "-2"))
    resolution = lowry_resolution(an_artuk_record(), an_artuk_record(url=ARTUK_PAGE + "-2"), registry=registry)

    assert len(resolution.instances) == 2
    assert (registry.pages_asked, registry.names_asked) == ([LOWRY_WORK], [LOWRY_WORK])


@pytest.mark.parametrize(
    ("asked", "holds"),
    [
        # Two people, two names, on the item's own page: the cross-check this must keep.
        ("Sophie Taeuber-Arp", "Jean Arp"),
        # Each a name of one of the work's two makers, but not of the same one.
        ("Hans Arp", "Sophie Taeuber"),
        # The holder's name is the creator's; the Library's is nobody's.
        ("Somebody Else", "Sophie Taeuber"),
    ],
)
def test_two_names_that_are_not_one_creators_are_refused_on_the_items_page(asked, holds, caplog):
    registry = FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}, names={"Q19884054": COUPLE_NAMES})
    with caplog.at_level(logging.INFO):
        resolution = linked_resolution(a_moma_page(artist=holds), registry=registry, artist=asked)

    assert resolution.instances == []
    assert resolution.refusals == {UnresolvedReason.IDENTITY_REFUSED}
    assert refusal_line(caplog).names == "not_a_creators_name"


def test_one_creators_two_names_on_a_two_maker_work_pass():
    """The falsifying sibling of the case above: the same table, one person's two names."""
    registry = FakeRegistry(pages={"Q19884054": [MOMA_PAGE]}, names={"Q19884054": COUPLE_NAMES})
    (entry,) = linked_resolution(a_moma_page(artist="Hans Arp"), registry=registry, artist="Jean Arp").instances

    assert entry.confidence == CONFIDENT


def test_a_name_wikidata_does_not_record_is_refused():
    """ "Laurence Lowry" is none of the names Wikidata records for him, so nothing says it is him."""
    resolution = lowry_resolution(an_artuk_record(artist="Laurence Lowry"), registry=lowry_registry())

    assert resolution.refusals == {UnresolvedReason.IDENTITY_REFUSED}


@pytest.mark.parametrize(
    ("held", "asked"),
    [("Gillian Ayres CBE RA", "Gillian Ayres"), ("Sir Christopher Le Brun PRA", "Christopher Le Brun")],
)
def test_a_holders_name_with_honours_is_the_artist_without_asking_wikidata(held, asked):
    """Tate writes its artists with their honours, and Wikidata records neither of these forms as a name."""
    registry = FakeRegistry()
    (entry,) = (
        PhaseTwoEngine(ImageSourcePool([StubSearch(an_instance("Lure", artist=held))]), profile=PROFILE, registry=registry)
        .resolve(ImageQuery(title="Lure", artist=asked, qid="Q28548032"))
        .instances
    )

    assert entry.confidence == CONFIDENT
    assert "matching the requested title and artist" in entry.rationale
    assert (registry.pages_asked, registry.names_asked) == ([], [])


CONSTABLE_WORK = "Q1198563"
CONSTABLE = "Q159758"
HAY_WAIN_PAGE = "https://artuk.org/discover/artworks/the-hay-wain-1"


@pytest.mark.parametrize("qid", [None, CONSTABLE_WORK], ids=["on_its_title", "on_the_items_page"])
def test_a_copy_after_the_artist_is_refused_for_the_artist(qid):
    """Art UK writes a copy as "John Constable (after)", and the qualifier is not an alias.

    On the item's own page too, where Wikidata's names for Constable are asked:
    neither the bare name nor the copy's credit is one of them under the key.
    """
    registry = FakeRegistry(
        pages={CONSTABLE_WORK: [HAY_WAIN_PAGE]}, names={CONSTABLE_WORK: {CONSTABLE: {"John Constable", "Constable"}}}
    )
    copy = an_artuk_record("The Hay Wain", artist="John Constable (after)", url=HAY_WAIN_PAGE)
    resolution = PhaseTwoEngine(ImageSourcePool([StubSearch(copy)]), profile=PROFILE, registry=registry).resolve(
        ImageQuery(title="The Hay Wain", artist="John Constable", qid=qid)
    )

    assert resolution.instances == []
    assert resolution.refusals == {UnresolvedReason.IDENTITY_REFUSED}


@pytest.mark.parametrize(
    ("credit", "asked"),
    [
        ("Robert Havell after John James Audubon", "Robert Havell"),
        ("Willem de Passe and Magdalena de Passe", "Willem de Passe"),
        ("Willem de Passe and Magdalena de Passe", "Magdalena de Passe"),
        ("Pierre Bonnard, Ambroise Vollard (publisher)", "Pierre Bonnard"),
    ],
)
def test_a_record_crediting_the_artist_beside_another_is_the_artists(credit, asked):
    """NGA's credits name the maker inside a longer string; on a title match, with no Wikidata asked."""
    (entry,) = resolve(an_instance("Plate 1", artist=credit), title="Plate 1", artist=asked)

    assert entry.confidence == CONFIDENT
    assert "matching the requested title, by the requested artist among the makers the museum credits" in entry.rationale


@pytest.mark.parametrize(
    ("credit", "asked"),
    [
        # Whose design a print copies is not its maker.
        ("Robert Havell after John James Audubon", "John James Audubon"),
        # A copy after Constable stays refused for Constable, however the credit is written.
        ("Robert Havell after John Constable", "John Constable"),
        ("John Constable (after)", "John Constable"),
        ("Copy after John Constable", "John Constable"),
        ("Circle of John Constable, Jane Doe", "John Constable"),
        # The publisher is credited with a role, not as a maker.
        ("Pierre Bonnard, Ambroise Vollard (publisher)", "Ambroise Vollard"),
        # One family name shared, or a generation: one person's name, read whole.
        ("Bernd and Hilla Becher", "Bernd Becher"),
        ("Lucas Cranach, the Elder", "Lucas Cranach"),
        ("Hans Holbein, The Younger", "Hans Holbein"),
        ("Hans Holbein, Active 1515-1543", "Hans Holbein"),
        # A firm credited beside its founder is not the founder as a maker.
        ("Louis Comfort Tiffany, Tiffany Studios", "Louis Comfort Tiffany"),
    ],
)
def test_a_record_naming_the_artist_but_not_as_its_maker_is_refused(credit, asked):
    assert refusals(an_instance("Plate 1", artist=credit), title="Plate 1", artist=asked) == {UnresolvedReason.IDENTITY_REFUSED}


def test_a_credit_read_whole_is_accepted_when_the_whole_name_is_the_artists():
    """Read whole, "Hans Holbein, The Younger" is compared as one name: his, and not his father's."""
    (entry,) = resolve(
        an_instance("Plate 1", artist="Hans Holbein, The Younger"), title="Plate 1", artist="Hans Holbein the Younger"
    )

    assert entry.confidence == CONFIDENT
    assert "matching the requested title and artist" in entry.rationale


HAVELL_PRINT = "Q107000001"
HAVELL = "Q2157366"
AUDUBON = "Q182882"
NGA_PAGE = "https://www.nga.gov/collection/art-object-page.32000.html"


@pytest.mark.parametrize(
    ("asked", "accepted"), [("Robert Havell Jr.", True), ("John James Audubon", False), ("J. J. Audubon", False)]
)
def test_on_the_items_page_a_maker_is_tried_against_wikidatas_names_and_never_the_designer(asked, accepted):
    """ "R. Havell" is one of Havell's names; Audubon is a creator too, but the credit names him as whose design it is after."""
    registry = FakeRegistry(
        pages={HAVELL_PRINT: [NGA_PAGE]},
        names={
            HAVELL_PRINT: {
                HAVELL: {"Robert Havell Jr.", "R. Havell", "Robert Havell"},
                AUDUBON: {"John James Audubon", "J. J. Audubon"},
            }
        },
    )
    record = an_artuk_record("Wild Turkey", artist="R. Havell after John James Audubon", url=NGA_PAGE)
    resolution = PhaseTwoEngine(ImageSourcePool([StubSearch(record)]), profile=PROFILE, registry=registry).resolve(
        ImageQuery(title="Wild Turkey", artist=asked, qid=HAVELL_PRINT)
    )

    assert bool(resolution.instances) is accepted
    assert resolution.refusals == (frozenset() if accepted else {UnresolvedReason.IDENTITY_REFUSED})


BECHER_WORK = "Q107000002"
BERND_BECHER = "Q66106"


@pytest.mark.parametrize(("names", "accepted"), [({"Bernd Becher", "Bernd and Hilla Becher"}, True), ({"Bernd Becher"}, False)])
def test_a_shared_family_name_is_one_persons_only_where_wikidata_records_the_credit_for_them(names, accepted):
    """ "Bernd and Hilla Becher" is read whole: it is his only on the item's page, and only as a name Wikidata records."""
    registry = FakeRegistry(pages={BECHER_WORK: [MOMA_PAGE]}, names={BECHER_WORK: {BERND_BECHER: names}})
    resolution = linked_resolution(
        a_moma_page("Water Towers", artist="Bernd and Hilla Becher"), registry=registry, qid=BECHER_WORK, artist="Bernd Becher"
    )

    assert bool(resolution.instances) is accepted


@pytest.mark.parametrize(
    ("held", "asked"),
    [
        # The Art Institute files Japanese names family-name-first; the model wrote it given-name-first.
        ("Funasaka Yoshisuke", "Yoshisuke Funasaka"),
        # The comma form arrives as a bare reversal once punctuation is dropped.
        ("Holbein, Hans", "Hans Holbein"),
        ("Ayres, Gillian, CBE RA", "Gillian Ayres"),
        # A maker of a several-maker credit, in the other order.
        ("Funasaka Yoshisuke and Jane Doe", "Yoshisuke Funasaka"),
    ],
)
def test_the_artists_name_in_another_order_is_accepted_below_an_exact_match(held, asked):
    """Two painters can be token-anagrams of each other ("Wang Li", "Li Wang"), so a reorder never ties with an exact name."""
    (entry,) = resolve(an_instance("Black night-Ginza", artist=held), title="Black night-Ginza", artist=asked)

    assert entry.confidence == REORDERED_NAME
    assert REORDERED_NAME < CONFIDENT
    assert "matching the requested title, by the requested artist with the name written in another order" in entry.rationale


def test_an_exact_name_from_another_record_outranks_a_reordered_one():
    reordered = an_instance("Black night-Ginza", artist="Funasaka Yoshisuke", width=9000, height=9000)
    exact = an_instance("Black night-Ginza (1930)", artist="Yoshisuke Funasaka", width=3000, height=3000)

    judged = resolve(reordered, exact, title="Black night-Ginza", artist="Yoshisuke Funasaka")

    assert [entry.found.artist for entry in judged] == ["Yoshisuke Funasaka", "Funasaka Yoshisuke"]


@pytest.mark.parametrize(
    "held",
    [
        # A token more or a token fewer is another name, not another order.
        "Funasaka Yoshisuke II",
        "Funasaka",
        # A copy stays refused in any order.
        "Funasaka Yoshisuke (after)",
        "Jane Doe after Funasaka Yoshisuke",
    ],
)
def test_a_name_that_is_not_the_same_tokens_is_still_refused(held):
    assert refusals(an_instance("Black night-Ginza", artist=held), title="Black night-Ginza", artist="Yoshisuke Funasaka") == {
        UnresolvedReason.IDENTITY_REFUSED
    }


def test_a_reordered_name_wikidata_records_for_the_creator_on_the_items_page_is_kept_confident():
    """Where Wikidata records both orders as one person's names, the item vouches for more than the tokens do."""
    registry = FakeRegistry(
        pages={"Q19884054": [MOMA_PAGE]}, names={"Q19884054": {"Q1": {"Yoshisuke Funasaka", "Funasaka Yoshisuke"}}}
    )
    (entry,) = linked_resolution(
        a_moma_page(LONG_TITLE, artist="Funasaka Yoshisuke"), registry=registry, artist="Yoshisuke Funasaka"
    ).instances

    assert entry.confidence == CONFIDENT
    assert "under another name Wikidata records for them" in entry.rationale


def test_names_wikidata_could_not_be_asked_refuse_and_say_so(caplog):
    registry = lowry_registry()

    def down(qid):
        raise RegistryUnavailable("Wikidata is down")

    registry.creator_names = down
    engine = PhaseTwoEngine(ImageSourcePool([StubSearch()]), profile=PROFILE, registry=registry)
    query = ImageQuery(title="Portrait of a House", artist="L. S. Lowry", qid=LOWRY_WORK)
    link = engine.link(query)
    with caplog.at_level(logging.INFO):
        outcome = engine.judge(query, an_artuk_record(), link)

    assert outcome is UnresolvedReason.IDENTITY_REFUSED
    assert refusal_line(caplog).names == "names_unavailable"
    assert "phase_two.names_unavailable" in [getattr(record, "event", None) for record in caplog.records]
    # Read by a look, to keep a "none" only as long as an outage is kept.
    assert link.unavailable


def test_a_pages_outage_on_a_title_match_with_a_differing_artist_marks_the_link_unavailable():
    """The title matched, so before this rule nothing was asked; now the page is, and a look must read its outage."""
    engine = PhaseTwoEngine(ImageSourcePool([StubSearch()]), profile=PROFILE, registry=FakeRegistry(failing=True))
    query = ImageQuery(title="Portrait of a House", artist="L. S. Lowry", qid=LOWRY_WORK)
    link = engine.link(query)

    assert engine.judge(query, an_artuk_record(), link) is UnresolvedReason.IDENTITY_REFUSED
    assert link.unavailable


def test_a_link_that_asked_everything_successfully_is_not_unavailable():
    engine = PhaseTwoEngine(ImageSourcePool([StubSearch()]), profile=PROFILE, registry=lowry_registry())
    query = ImageQuery(title="Portrait of a House", artist="L. S. Lowry", qid=LOWRY_WORK)
    link = engine.link(query)

    assert isinstance(engine.judge(query, an_artuk_record(), link), JudgedImage)
    assert not link.unavailable


@pytest.mark.parametrize(("registry", "qid", "reason"), [(None, LOWRY_WORK, "no_registry"), (lowry_registry(), None, "no_qid")])
def test_a_link_asked_names_with_nothing_to_ask_says_why_and_asks_nothing(registry, qid, reason):
    """The engine asks for the page first, which answers these two already; a link asked directly must not reach the registry."""
    link = PhaseTwoEngine(ImageSourcePool([StubSearch()]), profile=PROFILE, registry=registry).link(
        ImageQuery(title="Portrait of a House", artist="L. S. Lowry", qid=qid)
    )

    assert link.unnamed("L. S. Lowry", "Laurence Stephen Lowry") == reason
    assert registry is None or registry.names_asked == []


@pytest.mark.parametrize(
    ("registry", "qid", "names"),
    [
        (None, LOWRY_WORK, "no_registry"),
        (lowry_registry(), None, "no_qid"),
        (FakeRegistry(failing=True), LOWRY_WORK, "registry_unavailable"),
    ],
)
def test_with_no_item_to_vouch_for_the_page_a_differing_name_is_refused(registry, qid, names, caplog):
    with caplog.at_level(logging.INFO):
        resolution = lowry_resolution(an_artuk_record(), registry=registry, qid=qid)

    assert resolution.instances == []
    assert refusal_line(caplog).names == names
