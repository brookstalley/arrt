"""Where the MCP and HTTP surfaces describe the same record, they must agree.

`http/models.py`'s own docstring states the rule and then leaves it to memory:

    Field names match the MCP surface wherever both carry the same fact … they
    are not allowed to differ in what a thing is *called*, because that is how an
    agent and a click come to disagree about the same catalogue in a way no test
    would catch.

Nothing caught it. A grep over this suite found no reference to `ThemeOut` or
`_theme_fields` and no parity assertion of any kind, so a builder adding a Theme
field while working on the browser surface updated `_theme` and not
`_theme_fields`, `art_theme(action='get')` silently omitted it, and the suite
stayed green — precisely the disagreement the docstring forbids.

**A test rather than a shared projection, and that is a choice with a reason.**
`architecture.md`'s Decision Log (2026-07-27) says the two bindings each format
their own results, because tool results are shaped for a model and HTTP responses
for a UI. Extracting a common formatter would partially reverse that: the MCP
side returns plain dicts and the HTTP side returns pydantic models whose field
docstrings are themselves documentation. This keeps both, and makes divergence a
failure at the moment of the edit instead of a memory exercise.

**What is deliberately NOT pinned here: the artwork projections.** `WorkOut` adds
`fit` and `image` and drops `accepted_at`/`created_at`, where `_artwork_fields`
keeps the timestamps and has neither — they are two shapes for two readers, which
is the case the recorded decision actually describes. Theme, Artist and the
candidate-work summary are not that: they are one shape written twice.
"""

import json
import re
from dataclasses import fields as dataclass_fields
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fakes import an_image

from arrt import clock as ambient
from arrt.http import models as http_models
from arrt.http.routes.candidates import _verdict_notice, sighting_hosts
from arrt.http.routes.health import _backup, _health, _heartbeat, _heresay, _pictures
from arrt.http.routes.registry import _look
from arrt.http.routes.runs import _spend, _spend_history
from arrt.http.routes.shapes import acquisition_out, candidate_card_out, display_state_out, player_state_out, source_plugin_out
from arrt.http.routes.walls import _last_shown, _wall
from arrt.http.routes.watches import _watch
from arrt.library.discovery.images import FoundPage
from arrt.library.discovery.phase_two import JudgedImage
from arrt.library.facade import OrderingFacts
from arrt.library.services.discovery import VerdictOutcome, WantedWork
from arrt.library.services.look import LookPicture, LookState, LookView, SourceLook, SourceState
from arrt.library.services.quality import Fit
from arrt.library.services.review import WantedView
from arrt.library.sources.loading import PluginIdentity, PluginPart, PluginReading, PluginState
from arrt.mcp import bindings
from arrt.observations import Observation
from arrt.persistence.discovery_records import (
    CandidateWork,
    DiscoveryRun,
    InitiatedBy,
    RunKind,
    RunStatus,
    SearchTally,
    UnresolvedReason,
    Verdict,
)
from arrt.persistence.records import ArrangedBy, Artist, Artwork, BackupReading, Theme
from arrt.programming.arranging import arranged
from arrt.programming.manifest.heartbeat import HeartbeatReading
from arrt.programming.themes import ThemeCount
from arrt.services.health import HeresayReading, PicturesReading, SourceHealth

WHEN = datetime(2026, 8, 6, 12, 0, tzinfo=UTC)


def _fields(model: type) -> set[str]:
    """The field names a pydantic response model declares."""
    return set(model.model_fields)


def check_parity(record: str, mcp: set[str], http: set[str], http_only: frozenset[str] = frozenset()) -> None:
    """Raise unless two projections of `record` name the same facts the same way.

    A checked function rather than an assertion per pair, because the pairs in
    this tree all currently agree — so an assertion written directly against them
    can only ever be seen to pass. A mutation sweep loosened `==` to `<=` in two
    of them and nothing went red: with the comparison one-directional, a field
    dropped from a projection would have sailed through the very test written to
    catch it. The fabricated cases below are what make the strictness provable.

    Three ways to disagree, and the third is the one nobody thinks of:

    - a field the HTTP model has and the tool result does not — an agent cannot
      read a fact a click can;
    - the reverse;
    - an **exemption that no longer applies**. If a field named here as
      intentionally HTTP-only later appears on both, the entry stops describing
      anything and starts hiding the next real divergence behind a name that
      looks considered.
    """
    missing_from_mcp = http - mcp - http_only
    missing_from_http = mcp - http
    stale_exemptions = http_only - (http - mcp)

    assert not missing_from_mcp, (
        f"the HTTP {record} model carries {sorted(missing_from_mcp)} that the MCP projection does "
        "not. One record, two readers that must call its facts by the same names — the surface "
        "missing a field will silently omit it while its suite stays green. Add it to both, or "
        "record it as intentionally HTTP-only with its reason."
    )
    assert not missing_from_http, (
        f"the MCP {record} projection carries {sorted(missing_from_http)} that the HTTP model does "
        "not — a fact an agent can read and a click cannot."
    )
    assert not stale_exemptions, (
        f"{sorted(stale_exemptions)} is recorded as intentionally HTTP-only on {record}, but the "
        "two projections now agree about it. Remove the exemption: one that no longer applies "
        "hides the next real divergence behind a name that reads as considered."
    )


def test_the_theme_projections_carry_the_same_field_names():
    """One shape, two writers. Adding a field to one must fail until both follow."""
    theme = Theme(id="thm_1", name="Quiet", created_at=WHEN)

    check_parity("Theme", set(bindings._theme_fields(theme)), _fields(http_models.ThemeOut))


def test_an_arrangement_carries_the_same_field_names_and_so_do_its_groups():
    arrangement = arranged({"a": OrderingFacts(title="A", schools=("Cubism",))}, ArrangedBy.SCHOOL, {})
    fields = bindings._arrangement_fields(arrangement)

    check_parity("Arrangement", set(fields), _fields(http_models.ArrangementOut))
    check_parity("ArrangementGroup", set(fields["groups"][0]), _fields(http_models.ArrangementGroupOut))


def test_the_theme_options_carry_the_same_field_names():
    """The rail's theme option is one shape on two surfaces: a count one reads and the other cannot is a defect."""
    option = ThemeCount(theme=Theme(id="thm_1", name="Quiet", created_at=WHEN), count=3, selected=False)

    check_parity("ThemeOption", set(bindings._theme_option(option)), _fields(http_models.ThemeOptionOut))


def test_the_artist_projections_carry_the_same_field_names():
    artist = Artist(id="art_1", name="Hokusai")

    check_parity("Artist", set(bindings._artist_fields(artist)), _fields(http_models.ArtistOut))


#: The one field whose name differs between the record and both projections, and
#: it differs on purpose: `id` is unambiguous on a record and would not be in a
#: result object that also carries a work id.
ARTIST_RENAMES = {"id": "artist_id"}


def test_every_fact_the_artist_record_holds_reaches_both_surfaces():
    """**Anchored to the record, which is the check the pair above cannot make.**

    `check_parity` compares the two projections to each other, so a fact missing
    from *both* is invisible to it — they agree, and agreeing is all it asks.
    That is not hypothetical: `display_nationality` was added to the record, the
    store and the manifest builder on 2026-08-13 and reached neither read surface
    until a Critic round found it, with this file green throughout. The e-paper
    label was setting a fact no browser and no agent could see.

    **Artist only, deliberately, and the limit is worth stating.** Every record
    in this tree has the same hole; this is the one where it drew blood, and the
    ten fields here need a single rename to line up. Generalising means an
    exemption list per record for the facts a surface withholds on purpose, which
    is a different piece of work from closing the one that bit — and a list
    written speculatively for eight records is a list nobody has checked.
    """
    artist = Artist(id="art_1", name="Hokusai")
    held = {ARTIST_RENAMES.get(field, field) for field in artist.__dataclass_fields__}

    for surface, carried in (
        ("the MCP tool result", set(bindings._artist_fields(artist))),
        ("the HTTP model", _fields(http_models.ArtistOut)),
    ):
        assert not held - carried, (
            f"{sorted(held - carried)} is on the Artist record and not in {surface}. "
            "A fact the label sets and no reader can see is the shape this test exists for."
        )


#: The fields `CandidateWorkOut` carries that `_work_summary` does not, and why
#: each difference is intended on both sides rather than an omission.
#:
#: `rationale`: the HTTP model shows the run view and the review grid, where a
#: curator judging a work list is judging the engine's reasoning as much as the
#: titles. The MCP summary is deliberately "enough to choose and to act, and no
#: more" — and the same prose repeated across forty listing rows is what pushed
#: that shape past the token budget its own docstring records measuring.
#:
#: `decided`: carried for the browser for the reason `RunOut.is_terminal` is
#: (below). The review card hides its verdict controls on it, and a list of
#: final verdicts copied into the client is what would go stale. A model reads
#: `verdict` itself, and a second verdict's refusal says the first was final.
#:
#: Named rather than tolerated by a subset check: an exemption list is a
#: decision per field, and a bare `<=` would silently absorb the next four.
HTTP_ONLY_ON_CANDIDATE_WORK = frozenset({"rationale", "decided"})


def test_the_candidate_work_projections_agree_but_for_the_named_fields():
    """The keys the MCP surface writes once, against the HTTP model's, which adds only the named fields.

    Those seven were once written out at four sites with identical
    expressions — three in `bindings.py` and one in the HTTP routes. Adding `provenance`
    took four coordinated edits, and the next field added to `CandidateWork` would
    have reached some of them and not others.

    Three of the four are now one function. This holds the fourth, which cannot
    be merged into it: the HTTP surface returns a typed model, not a dict.
    """
    # Asked to be kept, and one museum could not be asked, so the tool says every key it has (the next test is the other case).
    work = replace(_work(), keep=True, not_asked_of=("commons",), search_due_at=datetime(2026, 12, 24, tzinfo=UTC))

    check_parity(
        "CandidateWork",
        set(bindings._work_summary(work)),
        _fields(http_models.CandidateWorkOut),
        HTTP_ONLY_ON_CANDIDATE_WORK,
    )


def test_a_work_nobody_asked_to_keep_says_nothing_about_keeping_to_an_assistant():
    """The tool leaves both keys out rather than send them empty on every row; nothing else differs."""
    asked = set(bindings._work_summary(replace(_work(), keep=True)))

    assert asked - set(bindings._work_summary(_work())) == {"keep", "not_kept_because"}


def test_the_wanted_work_projections_carry_the_same_field_names():
    """Wanted and `art_review(action='list_wanted')` read one listing."""
    entry = WantedView(wanted=WantedWork(work=_work(), scans_turned_down=2), shown=None)

    check_parity("WantedWork", set(bindings._wanted_fields(entry)), _fields(http_models.WantedWorkOut))


#: The one field `RunOut` carries that the tool result does not.
#:
#: `is_terminal` is carried for the browser rather than left for it to derive
#: from a list of status names, because that list is the thing that goes stale: a
#: tenth status added to the enum would leave a browser polling a finished run
#: for ever with nothing failing to say so. A model reads `status` itself and has
#: the enum's meaning in the tool description, so it needs no such crutch.
HTTP_ONLY_ON_RUN = frozenset({"is_terminal"})


def test_the_run_projections_agree_but_for_one_named_field(spend):
    """Pinned while both surfaces were being changed at once, which is when it matters.

    The HTTP run listing carried a note saying the cap had to reach both
    surfaces together, "because fixing one alone is how the two come to
    disagree". The same is true of the row's field names, and nothing was
    checking them.
    """
    run = DiscoveryRun(
        id="r1",
        kind=RunKind.DISCOVERY,
        initiated_by=InitiatedBy.MCP_CLIENT,
        status=RunStatus.COMPLETED,
        approval_required=False,
        started_at=WHEN,
    )

    check_parity("DiscoveryRun", set(bindings._run_fields(run, spend)), _fields(http_models.RunOut), HTTP_ONLY_ON_RUN)


def test_a_field_only_the_http_model_has_is_rejected():
    """The direction a builder hits while working on the browser surface."""
    with pytest.raises(AssertionError, match="MCP projection does not"):
        check_parity("Theme", mcp={"theme_id", "name"}, http={"theme_id", "name", "shuffle"})


def test_a_field_only_the_tool_result_has_is_rejected():
    """The other direction, which a UI-focused reviewer is least likely to notice."""
    with pytest.raises(AssertionError, match="a click cannot"):
        check_parity("Theme", mcp={"theme_id", "name", "shuffle"}, http={"theme_id", "name"})


def test_an_exemption_that_no_longer_applies_is_rejected():
    """A named difference must keep being a difference, or it stops meaning anything."""
    with pytest.raises(AssertionError, match="now agree about it"):
        check_parity(
            "CandidateWork",
            mcp={"work_id", "rationale"},
            http={"work_id", "rationale"},
            http_only=frozenset({"rationale"}),
        )


def test_the_mcp_listing_and_detail_shapes_both_compose_the_summary():
    """The intra-surface half of the same defect, and the reason it is safe here.

    `_candidate_detail` does not compose `_candidate_summary`, and its docstring
    is right about why: `_shown_fields` appends an image block as a side effect
    of assigning an index, so composing the two would picture one instance twice
    and charge the caller for both. That argument is about the image half and
    never reached the seven text keys, which is how they came to be repeated.

    Asserted through the real projections rather than by reading them: a later
    edit that re-inlines one of these shapes would restore the drift this whole
    module exists to prevent, and nothing else would notice.
    """
    work = _work()
    view = _view(work)
    pictures = bindings._Pictures()
    summary_keys = set(bindings._work_summary(work))

    assert summary_keys <= set(bindings._candidate_summary(view, pictures))
    assert summary_keys <= set(bindings._candidate_detail(view, pictures))


def check_divergence(mcp: set[str], http: set[str], mcp_only: set[str], http_only: set[str]) -> None:
    """Raise unless each surface still carries the fields that make it its own shape.

    The mirror of `check_parity`, and it needs the same treatment for the same
    reason: written as a bare assertion against the real tree it can only be seen
    to pass, and a sweep proved that. Weakening `>= {"accepted_at", "created_at"}`
    to `>= set()` left it vacuously true and every test green — an alert that had
    stopped alerting, in a test whose entire purpose is to alert.
    """
    lost_from_http = http_only - (http - mcp)
    lost_from_mcp = mcp_only - (mcp - http)

    assert not lost_from_http, (
        f"WorkOut no longer carries {sorted(lost_from_http)} uniquely — the fields that make it a "
        "UI's shape rather than a tool result's: how the held master meets the wall, and where to "
        "fetch the picture. These projections converging is a reason to re-read the Decision Log's "
        "per-surface-formatting rationale, not to widen this test."
    )
    assert not lost_from_mcp, (
        f"the tool result no longer carries {sorted(lost_from_mcp)} uniquely — the timestamps "
        "WorkOut drops. Same conclusion as above."
    )


def test_the_artwork_projections_are_free_to_differ_and_actually_do():
    """The scoped-out case, asserted so the scope-out is a fact rather than a claim.

    `architecture.md`'s per-surface-formatting rationale describes exactly this
    pair — two shapes for two readers — and the tests above would be wrong to
    cover it. Written as a test because "these may differ" is otherwise
    indistinguishable from "nobody checked", and because the divergence is the
    *evidence* for the rationale: if the two ever converged, the recorded reason
    for keeping every projection independent would have lost its only example,
    and the tests above would deserve to grow a fourth pair.
    """
    artwork = Artwork(id="awk_1", title="The Great Wave", created_at=WHEN)

    check_divergence(
        mcp=set(bindings._artwork_fields(artwork)),
        http=_fields(http_models.WorkOut),
        mcp_only={"accepted_at", "created_at"},
        http_only={"fit", "image"},
    )


def test_the_ui_shape_losing_its_own_fields_is_reported():
    """The alert firing, which the real tree cannot show while the pair still differs.

    **One direction per case, and that is the correction rather than the design.**
    A single fabricated case that broke both directions at once passed whichever
    assertion fired first, so a sweep could blank either one and the test stayed
    green — the same vacuity it was written to prevent, one level up. Each case
    now leaves the other direction intact, so only the assertion under test can
    raise.
    """
    with pytest.raises(AssertionError, match="WorkOut no longer carries"):
        check_divergence(
            mcp={"artwork_id", "created_at"},
            http={"artwork_id"},
            mcp_only={"created_at"},
            http_only={"fit"},
        )


def test_the_tool_result_losing_its_own_fields_is_reported():
    with pytest.raises(AssertionError, match="the tool result no longer carries"):
        check_divergence(
            mcp={"artwork_id"},
            http={"artwork_id", "fit"},
            mcp_only={"created_at"},
            http_only={"fit"},
        )


def _work() -> CandidateWork:
    """The minimum a candidate work needs to exist. Only its key names matter here."""
    return CandidateWork(
        id="cw_1",
        discovery_run_id="run_1",
        proposed_title="The Great Wave",
        rationale="named by the model",
        work_dedup_key="great-wave",
    )


def _view(work: CandidateWork):
    """A CandidateView with no instances, which is all these shapes need.

    Built here rather than in a fixture because only this module wants it: the
    parity claim is about key *names*, so an empty view exercises every key
    without needing a store, a run, or an image on disk.
    """
    from arrt.library.services.review import CandidateView

    return CandidateView(work=work, instances_held=0, instances_surviving=0, shown=None)


def test_the_two_verdict_notices_say_exactly_the_same_thing():
    """Two copies of one sentence, held identical by a test rather than by memory.

    The HTTP copy carried a docstring explaining why it did *not* share
    with the MCP one — "that one is written for a model and names tool calls in
    backticks; this one is read by a person". That is true of the run-view
    sentence and false of this: the text names artists, and the two functions
    were byte-for-byte identical, so the paragraph asserted a divergence nobody
    had built and nothing would have caught.

    They stay two — the day one needs a reader-specific word is the day sharing
    would be in the way, and merging formatters across surfaces is what the
    Decision Log declines. This is what makes "identical" a fact instead of a
    coincidence: a word changed on one surface and not the other fails here.
    """
    minted = Artist(id="art_1", name="Hokusai")
    outcome = VerdictOutcome(
        work=_work(),
        minted_artist=minted,
        duplicate_candidates=(Artist(id="art_2", name="Katsushika Hokusai"),),
    )

    assert _verdict_notice(outcome) == bindings._verdict_notice(outcome)


def test_the_two_verdict_notices_are_both_silent_on_the_same_input():
    """Identical text is half the claim; identical *silence* is the other half.

    Both return None unless a mint and a near-miss arrive together, and a copy
    that drifted on the guard rather than on the wording would still pass the
    test above for every case that produces a sentence.
    """
    outcome = VerdictOutcome(work=_work(), minted_artist=None, duplicate_candidates=())

    assert _verdict_notice(outcome) is None
    assert bindings._verdict_notice(outcome) is None


def test_a_held_work_is_reported_as_held_on_every_surface():
    """The review card and both tool shapes carry which artwork a candidate already is.

    A non-default value, so a formatter that dropped the field, or wrote a
    constant, fails here rather than passing on the null every other view carries.
    """
    from arrt.library.services.review import CandidateView

    view = CandidateView(work=_work(), instances_held=0, instances_surviving=0, shown=None, held_artwork_id="aw_7")

    assert candidate_card_out(view).held_artwork_id == "aw_7"
    assert bindings._candidate_summary(view, bindings._Pictures())["held_artwork_id"] == "aw_7"
    assert bindings._candidate_detail(view, bindings._Pictures())["held_artwork_id"] == "aw_7"


def test_when_a_waiting_work_was_made_and_of_what_reaches_every_surface():
    from arrt.library.services.review import CandidateView

    view = CandidateView(
        work=_work(), instances_held=0, instances_surviving=0, shown=None, date_created="c. 1834", medium="Oil on panel"
    )

    card = candidate_card_out(view)
    assert (card.date_created, card.medium) == ("c. 1834", "Oil on panel")
    said = bindings._candidate_detail(view, bindings._Pictures())
    assert (said["date_created"], said["medium"]) == ("c. 1834", "Oil on panel")
    # Not in the listing, whose page has no room for them (`test_review_surface.py`).
    assert "medium" not in bindings._candidate_summary(view, bindings._Pictures())


def test_the_wikidata_match_projections_carry_the_same_field_names():
    """The browser's picker and `art_review(action='wikidata_matches')` read one listing."""
    from arrt.library.registry import ItemId, RegistryText, RegistryWorkMatch
    from arrt.library.services.wikidata_match import WorkMatch

    entry = WorkMatch(
        match=RegistryWorkMatch(qid=ItemId("Q2990594"), title=RegistryText("Lobster Telephone"), sitelinks=13),
        by_proposed_artist=True,
    )

    check_parity("WorkMatch", set(bindings._match_fields(entry)), _fields(http_models.WorkMatchOut))


#: The could-not-be-asked and answered counts and the search record's, as
#: fields, on HTTP and MCP alike.
#: Each named so the value test below holds every one to its own reading.
SOURCE_PLUGIN_COUNTS = ("unasked", "last_unasked_at", "last_unasked_age_seconds", "last_unasked", "answered")
SOURCE_PLUGIN_SEARCH_COUNTS = (
    "searched",
    "searches_answered",
    "searches_unasked",
    "searches_owed",
    "last_search_answered_at",
    "searches_with_images",
    "searches_median_latency_seconds",
)


def test_the_source_plugin_projections_agree_value_for_value():
    """Settings › Sources and `art_discovery(action='source_plugins')` read one plugin the same way."""
    reading = PluginReading(
        name="met",
        state=PluginState.LOADED,
        reason=None,
        faults=2,
        last_fault_at=WHEN,
        last_fault="ImageSearchFailure: down",
        identity=PluginIdentity(distribution="arrt", version="0.3.0", api_major=1, provides=(PluginPart.FINDS_IMAGES,)),
        unasked=3,
        last_unasked_at=WHEN,
        last_unasked="the Met plugin could not be asked: it did not answer within 60 seconds",
        answered=5,
    )
    searches = SearchTally(
        provider="met",
        searched=9,
        answered=4,
        unasked=3,
        owed=2,
        last_answered_at=WHEN,
        with_images=3,
        median_latency_seconds=4.5,
    )
    health = SourceHealth(reading=reading, last_fault_age_seconds=12.0, last_unasked_age_seconds=7.0, searches=searches)

    check_parity("SourcePlugin", set(bindings._source_plugin_fields(health)), _fields(http_models.SourcePluginOut))
    http = source_plugin_out(health).model_dump()
    tool = bindings._source_plugin_fields(health)
    assert tool == http
    # The counts are the reading's, as fields, not only inside `description`, on both surfaces.
    assert {name: tool[name] for name in sorted(SOURCE_PLUGIN_COUNTS)} == {
        "answered": 5,
        "last_unasked": "the Met plugin could not be asked: it did not answer within 60 seconds",
        "last_unasked_age_seconds": 7.0,
        "last_unasked_at": WHEN.isoformat(),
        "unasked": 3,
    }
    # The search record's counts, as fields: each its own, none a default.
    assert {name: tool[name] for name in sorted(SOURCE_PLUGIN_SEARCH_COUNTS)} == {
        "last_search_answered_at": WHEN.isoformat(),
        "searched": 9,
        "searches_answered": 4,
        "searches_median_latency_seconds": 4.5,
        "searches_owed": 2,
        "searches_unasked": 3,
        "searches_with_images": 3,
    }


def test_a_plugin_never_searched_reads_alike_on_both_surfaces():
    """No search record: both surfaces say zero searches and no last answer, not one a null and one a zero."""
    reading = PluginReading(
        name="met",
        state=PluginState.LOADED,
        reason=None,
        faults=0,
        last_fault_at=None,
        last_fault=None,
        identity=PluginIdentity(distribution="arrt", version="0.3.0", api_major=1, provides=(PluginPart.FINDS_IMAGES,)),
    )
    health = SourceHealth(reading=reading, last_fault_age_seconds=None)

    tool = bindings._source_plugin_fields(health)
    assert tool == source_plugin_out(health).model_dump()
    assert (tool["searched"], tool["searches_owed"], tool["last_search_answered_at"]) == (0, 0, None)
    assert (tool["searches_with_images"], tool["searches_median_latency_seconds"]) == (0, None)


def test_a_works_place_in_the_queue_agrees_value_for_value():
    """`art_catalogue(action='get')`'s `acquisition` is `AcquisitionStateOut`: the outcome, plugin and failure time too.

    Every field filled, so a formatter that dropped one or wrote a constant
    fails here, not only one that misnamed it. Unheld, the route once gained
    three fields and the tool did not.
    """
    from arrt.library.acquisition.queue import AcquisitionPhase, AcquisitionState
    from arrt.persistence.records import FetchOutcome

    state = AcquisitionState(
        artwork_id="awk_1",
        phase=AcquisitionPhase.FAILED,
        failures=2,
        detail="The Met plugin could not be asked: it did not answer within 60 seconds",
        next_try_at=WHEN,
        since=WHEN,
        condition="DiskFull",
        outcome=FetchOutcome.UNASKED,
        plugin="met",
        failed_at=WHEN,
    )

    tool = bindings._acquisition_fields(state)
    assert tool is not None
    check_parity("AcquisitionState", set(tool), _fields(http_models.AcquisitionStateOut))
    assert tool == acquisition_out(state).model_dump()
    assert (tool["outcome"], tool["plugin"], tool["failed_at"]) == ("unasked", "met", WHEN.isoformat())


def test_a_failure_cause_agrees_value_for_value_for_each_way_it_is_grouped():
    """`art_catalogue(action='failures')`'s rows are `FailureCauseOut`: grouped by outcome, by kind, or by words.

    One group of each shape, every field it carries filled, so a formatter that
    dropped the kind, or wrote a constant for it, fails here and not only one
    that misnamed it.
    """
    from arrt.http.routes.acquisitions import _failure_cause
    from arrt.library.acquisition.queue import AcquisitionPhase, AcquisitionState, FailureCause, QueueEntry
    from arrt.persistence.records import FailureKind, FetchOutcome

    entry = QueueEntry(
        title="Harbour at Dusk",
        state=AcquisitionState(artwork_id="awk_1", phase=AcquisitionPhase.FAILED, failures=1, detail="HTTP 404"),
        cause="unused",
    )
    groups = (
        FailureCause(cause="unasked", entries=(entry,), outcome=FetchOutcome.UNASKED, plugin="met"),
        FailureCause(cause="missing", entries=(entry, entry), plugin="artic", kind=FailureKind.HTTP_MISSING),
        FailureCause(cause="reset.", entries=(entry,)),
    )

    def museum_of(plugin: str) -> str:
        return f"the {plugin} museum"

    answers = [bindings._failure_cause_fields(group, museum_of) for group in groups]

    for group, tool in zip(groups, answers, strict=True):
        check_parity("FailureCause", set(tool), _fields(http_models.FailureCauseOut))
        assert tool == _failure_cause(group, museum_of).model_dump()
    assert [(each["outcome"], each["kind"], each["museum"]) for each in answers] == [
        ("unasked", None, "the met museum"),
        (None, "http_missing", "the artic museum"),
        (None, None, None),
    ]


def test_the_picture_store_readings_agree_value_for_value():
    """Status and `art_display(action='status')` state the store's size in the same names and numbers."""
    reading = PicturesReading(pictures_bytes=123_456_789, pictures_files=2_468, age_seconds=42.0, unreadable=3)

    check_parity("Pictures", set(bindings._pictures_fields(reading)), _fields(http_models.PicturesOut))
    assert bindings._pictures_fields(reading) == _pictures(reading).model_dump()
    assert {"pictures_bytes", "pictures_files"} <= set(bindings._pictures_fields(reading))


@pytest.mark.parametrize(
    "reading",
    [
        HeresayReading(
            sending="waiting",
            problem="unreachable (no answer from Heresay)",
            waiting=1_204,
            waiting_bytes=9_876_543,
            oldest_age_seconds=7_200.0,
            refused=3,
            sent=812,
            last_sent_at=WHEN,
            last_sent_age_seconds=61.0,
            sent_bytes=48_211_000,
            retry_at=WHEN,
            retry_in_seconds=40.0,
        ),
        HeresayReading("stopped", "the queue cannot be used", 0, 0, None, 0, 0, None, None, unreadable="it is not a database"),
    ],
    ids=["waiting", "unreadable"],
)
def test_the_heresay_readings_agree_value_for_value(reading):
    """Status and `art_display(action='status')` state the queue and the sender in the same names and values."""
    tool = bindings._heresay_fields(reading)

    check_parity("Heresay", set(tool), _fields(http_models.HeresayOut))
    assert tool == _heresay(reading).model_dump()
    assert (tool["sending"], tool["problem"], tool["refused"], tool["unreadable"]) == (
        reading.sending,
        reading.problem,
        reading.refused,
        reading.unreadable,
    )
    assert tool["last_sent_at"] == (None if reading.last_sent_at is None else WHEN.isoformat())
    assert tool["retry_at"] == (None if reading.retry_at is None else WHEN.isoformat())
    assert (tool["sent_bytes"], tool["retry_in_seconds"]) == (reading.sent_bytes, reading.retry_in_seconds)


#: Each fact an `Observation` holds, by the name both observed answers give it.
#: `at` is the one each answer names apart, under its own document's key.
OBSERVED_FACTS: dict[str, str] = {"path": "path", "age_seconds": "age_seconds", "contents": "reported", "problem": "problem"}

#: The facts each observed answer derives rather than holds: `absent` from the
#: reading's state, `description` from its sentence.
OBSERVED_DERIVED: frozenset[str] = frozenset({"absent", "description"})


@pytest.mark.parametrize(
    ("reading_of", "project", "own"),
    [(HeartbeatReading, _heartbeat, "reported_at"), (BackupReading, _backup, "completed_at")],
    ids=["heartbeat", "backup"],
)
def test_every_fact_an_observation_holds_reaches_both_observed_answers(reading_of, project, own):
    """A fact added to the observed base reaches the heartbeat's answer and the backup's, set by their one projection.

    Derived from `Observation`'s own fields, so a fact added there fails here
    until both answers carry it, and from each answer's model, so a field
    added to `ObservedOut` that one projection leaves at its default fails too.
    Each answer adds only its own name for the instant.
    """
    assert {field.name for field in dataclass_fields(Observation)} == set(OBSERVED_FACTS) | {"at"}
    assert _fields(http_models.ObservedOut) == set(OBSERVED_FACTS.values()) | OBSERVED_DERIVED
    reading = reading_of(
        path=Path("/art/document.json"), at=WHEN, age_seconds=61.0, contents={"written_by": "a job"}, problem=None
    )

    answer = project(reading)

    assert isinstance(answer, http_models.ObservedOut)
    assert _fields(type(answer)) == _fields(http_models.ObservedOut) | {own}
    assert answer.model_fields_set == _fields(type(answer)), "a field of the observed answer its projection never set"
    shown = answer.model_dump()
    assert {name: shown[name] for name in OBSERVED_FACTS.values()} == {
        "path": "/art/document.json",
        "age_seconds": 61.0,
        "reported": {"written_by": "a job"},
        "problem": None,
    }
    assert (shown["absent"], shown["description"], shown[own]) == (False, reading.describe(), WHEN.isoformat())


def check_not_yet_on_mcp(record: str, mcp: set[str], http: set[str], not_yet: frozenset[str]) -> None:
    """Raise unless the two surfaces agree but for `not_yet`, each of which HTTP answers and MCP does not.

    Both ways an exemption goes stale fail by name: a field it names that HTTP
    no longer answers, and one MCP now answers too (then the exemption is
    deleted, not kept as a name that reads as considered).
    """
    gone = not_yet - http
    arrived = not_yet & mcp
    assert not gone, f"{sorted(gone)} is exempted as not yet on MCP for {record}, but HTTP does not answer it"
    assert not arrived, f"{sorted(arrived)} is exempted as not yet on MCP for {record}, but MCP answers it now: delete it"
    assert mcp == http - not_yet, (
        f"{record}: MCP answers {sorted(mcp - http)} HTTP does not, and HTTP answers "
        f"{sorted(http - mcp - not_yet)} MCP does not"
    )


def test_an_exemption_for_a_field_http_no_longer_answers_is_refused():
    with pytest.raises(AssertionError, match="HTTP does not answer it"):
        check_not_yet_on_mcp("Client", mcp={"name"}, http={"name"}, not_yet=frozenset({"state"}))


def test_an_exemption_for_a_field_mcp_now_answers_is_refused():
    with pytest.raises(AssertionError, match="MCP answers it now"):
        check_not_yet_on_mcp("Client", mcp={"name", "state"}, http={"name", "state"}, not_yet=frozenset({"state"}))


def test_a_field_neither_answered_alike_nor_exempted_is_refused():
    with pytest.raises(AssertionError, match=r"HTTP answers \['shuffle'\] MCP does not"):
        check_not_yet_on_mcp("Client", mcp={"name"}, http={"name", "shuffle", "state"}, not_yet=frozenset({"state"}))


def test_every_health_reading_is_placed_on_the_mcp_status_or_left_off_it_by_name():
    """`art_display(action='status')` is the panel's twin; a new panel signal must be placed, not forgotten.

    Derived from `HealthReading`'s own fields, so a reading added to the panel
    fails here until the binding says whether its twin carries it. Every one is
    placed, each Player's state and the failed fetches among them; there is no
    "not yet" list.

    The readings the panel derives rather than holds (`troubles()`,
    `setup_steps()`, `describe()`) are not fields, so they are held here by
    name to the status keys that carry them; a fourth derived reading fails
    until it is placed. `test_client_tools.py` holds the values to the route's.
    """
    from dataclasses import fields

    from arrt.services.health import HealthReading

    panel = {field.name for field in fields(HealthReading)}
    carried, left = set(bindings._STATUS_CARRIES), set(bindings._STATUS_LEAVES)

    assert carried | left == panel
    assert not carried & left
    assert all(reason.strip() for reason in bindings._STATUS_LEAVES.values())
    derived = {
        name
        for name in dir(HealthReading)
        if not name.startswith("_") and name not in panel and callable(getattr(HealthReading, name))
    }
    assert derived == set(STATUS_KEY_OF_A_DERIVED_READING)
    from contract.test_mcp_break import surface_shape

    answered = set(surface_shape()["art_display"]["actions"]["status"]["result_keys"])
    assert set(STATUS_KEY_OF_A_DERIVED_READING.values()) <= answered


#: The readings `HealthReading` derives, and the `art_display(action='status')`
#: key that carries each: the panel's sentence is the status's `observation`.
STATUS_KEY_OF_A_DERIVED_READING = {"troubles": "troubles", "setup_steps": "setup_steps", "describe": "observation"}


def test_a_players_state_agrees_value_for_value():
    """`art_players(action='clients')`'s `state` is `GET /api/clients`' `PlayerStateOut`, by name and by value.

    A reporting Player with a display, a label panel and an output it has not
    reported yet, so `since`, each output's kind, state and `connected` are
    values and not the nulls of a Player with no report.
    """
    from arrt.programming.player_state import OutputKind, OutputState, PlayerReading, PlayerState

    reading = PlayerReading(
        state=PlayerState.REPORTING,
        since=WHEN,
        outputs=(
            OutputState(kind=OutputKind.DISPLAY, name="hdmi-a-1", state=PlayerState.REPORTING, connected=True),
            OutputState(
                kind=OutputKind.LABEL, name="epd-0", state=PlayerState.REPORTING, connected=False, problem="It did not open."
            ),
            OutputState(kind=OutputKind.DISPLAY, name="hdmi-a-2", state=PlayerState.AWAITING_REPORT, connected=None),
        ),
    )

    tool = bindings._player_state_fields(reading)
    check_parity("PlayerState", set(tool), _fields(http_models.PlayerStateOut))
    check_parity("OutputState", set(tool["outputs"][0]), _fields(http_models.OutputStateOut))
    assert tool == player_state_out(reading).model_dump()
    assert tool["since"] == WHEN.isoformat()


def test_a_players_row_agrees_value_for_value_its_reported_panels_problem_included(services):
    """`art_players(action='clients')`'s Player is `GET /api/clients`' `ClientOut`, by name and by value, at every depth.

    A reporting Player with a screen and a label panel that says why it cannot
    be used, so the report's outputs, its label outputs and their `problem`
    are values, not the empty lists of a Player with no report.
    """
    from arrt.http.routes.clients import _client

    pi = services.clients.add_client(name="Hall Pi")
    services.access.issue(pi.id)
    services.clients.record_heartbeat(
        pi.id,
        {
            "reported_at": ambient.now().isoformat(),
            "outputs": [{"name": "hdmi-a-1", "kind": "framebuffer", "connected": True, "screen": [1920, 1080]}],
            "label_outputs": [
                {"name": "epd-0", "kind": "epaper", "connected": False, "size": None, "problem": "It did not open."}
            ],
        },
    )
    reading = services.clients.read_clients(pi.id)
    [view] = reading.views

    tool = bindings._client_view_fields(view, reading.survey)
    route = _client(view, reading.survey).model_dump()

    check_parity("Client", set(tool), _fields(http_models.ClientOut))
    check_parity("ClientHeartbeat", set(tool["heartbeat"]), _fields(http_models.ClientHeartbeatOut))
    check_parity("ReportedOutput", set(tool["heartbeat"]["outputs"][0]), _fields(http_models.ReportedOutputOut))
    check_parity("ReportedLabelOutput", set(tool["heartbeat"]["label_outputs"][0]), _fields(http_models.ReportedLabelOutputOut))
    assert tool == route
    assert tool["heartbeat"]["label_outputs"][0]["problem"] == "It did not open."
    assert [output["problem"] for output in tool["state"]["outputs"]] == [None, "It did not open."]


#: The one name a look's picture carries on MCP alone: which image block is its
#: own. A browser asks for the picture by key instead.
MCP_ONLY_ON_LOOK_PICTURE = frozenset({"image_block_index"})


def _a_look() -> LookView:
    found = an_image("Tantra-Vision", artist="Ejler Bille", width=2201, height=2221, provider="smk")
    fit = Fit.MEETS_MINIMUM
    picture = LookPicture(
        key="a" * 64,
        judged=JudgedImage(found=found, confidence=0.95, quality_score=0.8, rationale="Why.", fit=fit),
        shows_picture=False,
    )
    source = SourceLook(
        provider="smk",
        state=SourceState.FOUND,
        pictures=(picture,),
        refusals=frozenset({UnresolvedReason.NOT_HELD}),
        answered_at=WHEN,
    )
    return LookView(qid="Q20267229", state=LookState.ANSWERED, sources=(source,), pictures=(picture,))


def test_the_look_projections_agree_value_for_value_but_for_the_image_block():
    """`art_discovery(action='look')` is `GET /api/registry/works/{qid}/look`, in the same names and values."""
    view = _a_look()
    tool = bindings._look_fields(view, bindings._Pictures(), {})
    route = _look(view)

    check_parity("Look", set(tool), _fields(http_models.LookOut))
    check_parity("LookSource", set(tool["sources"][0]), _fields(http_models.LookSourceOut))
    check_parity("LookPicture", set(tool["pictures"][0]) - MCP_ONLY_ON_LOOK_PICTURE, _fields(http_models.LookPictureOut))
    check_parity("Fit", set(bindings._fit_fields(view.pictures[0].judged.fit)), _fields(http_models.FitOut))
    assert set(tool["pictures"][0]) >= MCP_ONLY_ON_LOOK_PICTURE, "an exemption for a field the tool no longer carries"
    tool["pictures"] = [{k: v for k, v in p.items() if k not in MCP_ONLY_ON_LOOK_PICTURE} for p in tool["pictures"]]
    assert tool == route.model_dump()


#: The names MCP's wall answers and HTTP's spell differently, per record, MCP's
#: name first. One fact, two names, on purpose: MCP's wall answers say
#: `artwork_id` for a work (the owner's ruling 3 of 2026-11-19), the name every
#: MCP action takes, and `/api`, whose only reader is the browser, keeps
#: `work_id`, a tradeoff accepted so the browser gains no rename.
#: Every other name on these records is the same on both. `check_renamed` refuses
#: a rename that no longer describes the two surfaces. Each record is compared
#: below, but `Slot`, which `tests/integration/test_walls_last_shown.py`
#: compares through a real server, as `GET /api/walls` and `art_display(action='walls')`.
WALL_RENAMES: dict[str, dict[str, str]] = {
    "DisplayState": {"artwork_id": "work_id"},
    "ReportedState": {"artwork_id": "work_id"},
    "LastShown": {"artwork_id": "work_id"},
    "Slot": {"artwork_id": "work_id"},
    "SceneWall": {"artwork_id": "work_id"},
    "Next": {"artwork_id": "work_id"},
}


def check_renamed(record: str, mcp: set[str], http: set[str], renames: dict[str, str] | None = None) -> set[str]:
    """Raise unless each rename is live, and return MCP's names in HTTP's spelling.

    Live means the MCP name is one MCP answers and HTTP does not, and the HTTP
    name one HTTP answers and MCP does not. A rename either surface has stopped
    needing would otherwise go on translating a name nobody sends, and hide the
    next real divergence behind a pair that reads as considered.
    """
    renames = WALL_RENAMES[record] if renames is None else renames
    for mcp_name, http_name in renames.items():
        mcp_alone = mcp_name in mcp and mcp_name not in http
        assert mcp_alone, (
            f"{record}: the rename {mcp_name!r} -> {http_name!r} is stale: MCP does not answer {mcp_name!r} "
            "where HTTP does not. Delete it."
        )
        http_alone = http_name in http and http_name not in mcp
        assert http_alone, (
            f"{record}: the rename {mcp_name!r} -> {http_name!r} is stale: HTTP does not answer {http_name!r} "
            "where MCP does not. Delete it."
        )
    return {renames.get(name, name) for name in mcp}


def in_http_names(value: object, renames: dict[str, str]) -> object:
    """An MCP answer with every renamed key spelt as HTTP spells it, at any depth."""
    if isinstance(value, dict):
        return {renames.get(key, key): in_http_names(inner, renames) for key, inner in value.items()}
    if isinstance(value, list):
        return [in_http_names(inner, renames) for inner in value]
    return value


def test_a_rename_mcp_no_longer_needs_is_refused():
    with pytest.raises(AssertionError, match="stale: MCP does not answer 'artwork_id'"):
        check_renamed("Slot", mcp={"work_id", "starts_at"}, http={"work_id", "starts_at"})


def test_a_rename_http_no_longer_needs_is_refused():
    with pytest.raises(AssertionError, match="stale: HTTP does not answer 'work_id'"):
        # The day /api renames its field too, or drops it.
        check_renamed("Slot", mcp={"artwork_id", "starts_at"}, http={"starts_at"})


def test_a_planted_rename_is_refused():
    """A rename for a name both surfaces already share is stale the day it is written."""
    with pytest.raises(AssertionError, match="stale"):
        check_renamed(
            "Slot",
            mcp={"artwork_id", "starts_at"},
            http={"work_id", "starts_at"},
            renames={"artwork_id": "work_id", "starts_at": "starts_at"},
        )


def test_a_walls_display_state_agrees_value_for_value_but_for_the_one_rename():
    """`art_display(action='walls')` and `GET /api/walls` state a wall's screen alike, `artwork_id` aside."""
    from arrt.programming.display_state import DisplayState, ReportedState, ScreenState

    shown = DisplayState(
        state=ScreenState.SILENT,
        work_id=None,
        since=WHEN,
        reported_at=WHEN,
        age_seconds=4000.0,
        last=ReportedState(state=ScreenState.SHOWING_ART, work_id="wrk_1", since=WHEN),
    )
    tool = bindings._display_state_fields(shown)
    route = display_state_out(shown).model_dump()

    check_parity("DisplayState", check_renamed("DisplayState", set(tool), set(route)), _fields(http_models.DisplayStateOut))
    check_parity(
        "ReportedState",
        check_renamed("ReportedState", set(tool["last"]), set(route["last"])),
        _fields(http_models.ReportedStateOut),
    )
    assert in_http_names(tool, WALL_RENAMES["DisplayState"]) == route
    assert tool["last"]["artwork_id"] == "wrk_1"


#: `WallHeartbeatOut.heartbeat` is one nested record on HTTP; the status carries
#: it flattened onto the wall, in these names, MCP's first. `has_reported` is
#: `absent` negated, the status's own name.
STATUS_WALL_HEARTBEAT: dict[str, str] = {
    "observation": "description",
    "has_reported": "absent",
    "reported_at": "reported_at",
    "age_seconds": "age_seconds",
    "problem": "problem",
    "reported": "reported",
}

#: `HeartbeatOut`'s fields the status leaves off, and why.
STATUS_WALL_LEAVES_OF_THE_HEARTBEAT: dict[str, str] = {
    "path": "where the heartbeat file lies on the server's disk is the operator's to read, not a question a model is asked",
}

#: The one name MCP's wall and `WallOut` spell differently, MCP's first: what
#: hangs on the wall, named on each side before the two were paired here.
WALL_RECORD_RENAMES: dict[str, str] = {"hanging": "theme"}


def _a_wall_waiting_for_its_player(services):
    """A wall shown by a Player with no token: it waits, so every wait field is a value, not null."""
    wall = services.display.add_wall(name="The hall")
    player = services.clients.add_client(name="Hall Pi")
    services.clients.assign_wall(wall.id, client_id=player.id, output="hdmi-a-1")
    return wall, player


def check_status_wall(tool: dict, route: dict) -> None:
    """Raise unless a status wall is `WallHeartbeatOut`'s fields, the heartbeat flattened and `path` left off by name."""
    left = set(STATUS_WALL_LEAVES_OF_THE_HEARTBEAT)
    assert set(STATUS_WALL_HEARTBEAT.values()) | left == _fields(http_models.HeartbeatOut), (
        "HeartbeatOut carries a field the status neither flattens onto its wall nor leaves off by name: "
        f"{sorted(_fields(http_models.HeartbeatOut) - set(STATUS_WALL_HEARTBEAT.values()) - left)}"
    )
    assert set(STATUS_WALL_HEARTBEAT) <= set(tool), f"the status wall lost {sorted(set(STATUS_WALL_HEARTBEAT) - set(tool))}"
    check_parity("WallHeartbeat", (set(tool) - set(STATUS_WALL_HEARTBEAT)) | {"heartbeat"}, set(route))


def test_a_status_wall_is_the_health_answers_wall_by_name_and_by_value(services):
    """`art_display(action='status')`'s walls against `WallHeartbeatOut`, `waiting_for` included.

    Unpaired, a field such as `waiting_for` reached the health answer with
    neither a twin nor an exemption and nothing said so. A field added to a
    wall's health answer now fails here by name until the status carries it.
    """
    wall, player = _a_wall_waiting_for_its_player(services)
    reading = services.health.observe()
    [tool] = [e for e in bindings._wall_status(services, {})["walls"] if e["wall_id"] == wall.id]
    [route] = [e for e in _health(reading).model_dump()["walls"] if e["wall_id"] == wall.id]

    check_status_wall(tool, route)
    check_parity("WallWait", set(tool["waiting_for"]), _fields(http_models.WallWaitOut))
    assert tool["waiting_for"] == route["waiting_for"]
    assert route["waiting_for"]["client_id"] == player.id
    assert tool["has_reported"] is not route["heartbeat"]["absent"]
    for mcp_name, http_name in STATUS_WALL_HEARTBEAT.items():
        if mcp_name != "has_reported":
            assert tool[mcp_name] == route["heartbeat"][http_name], mcp_name


def test_a_field_added_to_a_walls_health_answer_and_not_to_the_status_is_refused_by_name():
    tool = {"wall_id", "wall_name", "display_state", "waiting_for", *STATUS_WALL_HEARTBEAT}
    route = dict.fromkeys(_fields(http_models.WallHeartbeatOut))
    with pytest.raises(AssertionError, match=r"carries \['waiting_for'\] that the MCP projection does not"):
        check_status_wall(dict.fromkeys(tool - {"waiting_for"}), route)
    with pytest.raises(AssertionError, match="the status wall lost"):
        check_status_wall(dict.fromkeys(tool - {"problem"}), route)


def test_a_wall_reads_alike_on_the_walls_answer_and_mcp_walls_but_for_the_one_rename(services):
    """`art_display(action='walls')` against `WallOut`, by name, and `waiting_for` by value."""
    wall, player = _a_wall_waiting_for_its_player(services)
    now = services.health.observe_walls(wall.id)
    [view] = now.views
    tool = bindings._wall_view_fields(services, view, now)
    route = _wall(services, view, now).model_dump()

    check_parity("Wall", check_renamed("Wall", set(tool), set(route), WALL_RECORD_RENAMES), _fields(http_models.WallOut))
    waits = services.health.observe_walls().waiting
    assert tool["waiting_for"] == route["waiting_for"] == bindings._wall_wait_fields(waits[wall.id])
    assert route["waiting_for"]["client_id"] == player.id


def test_an_unreadable_report_is_named_alike_on_the_walls_answer_mcp_walls_and_the_health_answer(services, settings):
    """`report_problem`, by value: the walls answer says what the health answer's `heartbeat.problem` does.

    A wall shown by a reporting Player whose own report is not JSON: silent,
    and the reason it is silent said on every surface, from the reading its
    state is. Before, only the health answer said it, so Walls asked that
    answer for it, and a card said nothing of why when it could not be read.
    """
    wall = services.display.add_wall(name="The hall")
    player = services.clients.add_client(name="Hall Pi")
    services.access.issue(player.id)
    services.clients.assign_wall(wall.id, client_id=player.id, output="hdmi-a-1")
    services.clients.record_heartbeat(
        player.id,
        {
            "reported_at": ambient.now().isoformat(),
            "outputs": [{"name": "hdmi-a-1", "kind": "framebuffer", "connected": True, "screen": [1920, 1080]}],
        },
    )
    settings.heartbeat_path(wall.id).write_text("{not json", encoding="utf-8")
    now = services.health.observe_walls(wall.id)
    [view] = now.views
    tool = bindings._wall_view_fields(services, view, now)
    route = _wall(services, view, now).model_dump()
    [health] = [e for e in _health(services.health.observe()).model_dump()["walls"] if e["wall_id"] == wall.id]

    assert route["display_state"]["state"] == "silent"
    assert health["heartbeat"]["problem"]
    assert tool["report_problem"] == route["report_problem"] == health["heartbeat"]["problem"]

    settings.heartbeat_path(wall.id).write_text(json.dumps({"reported_at": ambient.now().isoformat()}), encoding="utf-8")
    now = services.health.observe_walls(wall.id)
    [view] = now.views
    assert bindings._wall_view_fields(services, view, now)["report_problem"] is None
    assert _wall(services, view, now).report_problem is None


def test_a_walls_last_showing_agrees_value_for_value_but_for_the_one_rename():
    from arrt.persistence.records import Showing

    showing = Showing(wall_id="wal_1", work_id="wrk_1", started_at=WHEN, last_seen_at=WHEN)
    tool = bindings._last_shown_fields(showing)
    route = _last_shown(showing).model_dump()

    check_parity("LastShown", check_renamed("LastShown", set(tool), set(route)), _fields(http_models.LastShownOut))
    assert in_http_names(tool, WALL_RENAMES["LastShown"]) == route


def test_a_step_answers_in_the_routes_names_but_for_the_one_rename_and_its_notice():
    """`next` and `show_now` against `NextOut`, which carries no notice: the tool's says what was not confirmed."""
    stepped = bindings._republished_fields("wal_1", "wrk_1")

    check_parity(
        "Next", check_renamed("Next", set(stepped) - {"notice"}, _fields(http_models.NextOut)), _fields(http_models.NextOut)
    )
    assert stepped["artwork_id"] == "wrk_1"


def test_the_scene_projections_carry_the_same_field_names():
    """`GET /api/scenes/live` and `art_display(action='scenes')` read one scene, its walls included."""
    from arrt.persistence.records import Scene, SceneLifetime, SceneStatus
    from arrt.programming.display import SceneWall
    from arrt.programming.display_state import ScreenState

    scene = Scene(
        id="scn_1", status=SceneStatus.ENDED, created_at=WHEN, lifetime=SceneLifetime.HOLD, starts_at=WHEN, ended_at=WHEN
    )
    wall = SceneWall(
        wall_id="wal_1",
        wall_name="Hall",
        work_id="wrk_1",
        title="Golconda",
        reached=True,
        cannot_show=None,
        screen=ScreenState.SHOWING_ART,
    )

    projected = bindings._scene_projection(scene, [wall])

    check_parity("Scene", set(projected), _fields(http_models.SceneOut))
    check_parity(
        "SceneWall",
        check_renamed("SceneWall", set(projected["walls"][0]), _fields(http_models.SceneWallOut)),
        _fields(http_models.SceneWallOut),
    )
    assert projected["walls"][0]["artwork_id"] == "wrk_1"


def test_the_setting_projections_agree():
    """The route's `SettingOut` and `art_settings`' fields, for a stored setting, so every field is filled."""
    from arrt.library.services.settings import LABEL_UNITS, SettingSource, SettingState

    state = SettingState(LABEL_UNITS, "metric", SettingSource.STORED, WHEN, InitiatedBy.WEB_UI)

    check_parity("Setting", set(bindings._setting_fields(state)), _fields(http_models.SettingOut))


def test_the_unattended_projections_agree():
    from decimal import Decimal

    from arrt.library.services.unattended import Refusal, Standing

    standing = Standing(
        switched_on=True, allowance_usd=Decimal(5), spent_usd=Decimal(1), refusal=Refusal.ALLOWANCE_SPENT, sentence="s"
    )

    check_parity("UnattendedStanding", set(bindings._unattended_fields(standing)), _fields(http_models.UnattendedOut))


#: MCP's `run_direct_cost_usd`, which `SpendOut`'s docstring leaves off HTTP by
#: decision: the browser reads that figure off the run record.
MCP_ONLY_ON_SPEND = frozenset({"run_direct_cost_usd"})


def test_the_spend_projections_agree_but_for_the_named_fields():
    from decimal import Decimal
    from types import SimpleNamespace

    from arrt.library.services.runner import SpendReport

    report = SpendReport(scope="run", cost_usd=Decimal("0.05"), run_id="r1", run_direct_usd=Decimal("0.01"), unknown_cost_calls=1)
    services = SimpleNamespace(runner=SimpleNamespace(spend_report=lambda **_: report))

    tool = bindings._spend(services, {"run_id": "r1"})
    projected = set(tool) - {"success"}
    assert projected >= MCP_ONLY_ON_SPEND, "an MCP-only field named here that MCP no longer has is a stale exemption"
    check_parity("Spend", projected - MCP_ONLY_ON_SPEND, _fields(http_models.SpendOut))
    # Value for value: the unknown-cost count and "at least" in words, on both.
    route = _spend(report).model_dump()
    assert {name: tool[name] for name in route} == route
    assert (tool["unknown_cost_calls"], tool["summary"]) == (1, report.summary)
    assert tool["summary"].startswith("at least")


def test_the_spend_history_agrees_value_for_value():
    """`art_spend(action='history')` is `GET /api/spend`, by name and value, at every depth.

    A month with a kind of spending, a Get and a call whose cost is unknown, so
    no list is the empty one every shape agrees on.
    """
    from decimal import Decimal

    from arrt.library.services import spend_history
    from arrt.library.services.spend import SpendTotal
    from arrt.persistence.discovery_records import SpendCategory

    run = DiscoveryRun(
        id="r1",
        kind=RunKind.DISCOVERY,
        initiated_by=InitiatedBy.MCP_CLIENT,
        status=RunStatus.COMPLETED,
        approval_required=False,
        started_at=WHEN,
        intent_text="Hokusai's waves",
        watch_id="w1",
    )
    floor = SpendTotal(cost_usd=Decimal("0.42"), unknown_calls=2)
    history = spend_history.SpendHistory(
        months=[
            spend_history.SpendMonth(
                year=2026,
                month=8,
                total=floor,
                categories=[spend_history.SpendByCategory(category=SpendCategory.DISCOVERY_TOKENS, calls=5, total=floor)],
                gets=[spend_history.SpendOnGet(run=run, calls=5, total=floor)],
                unknown_calls=[
                    spend_history.UnknownCostCall(
                        spend_id="s1", category=SpendCategory.DISCOVERY_TOKENS, occurred_at=WHEN, model_id="m/1", run_id="r1"
                    )
                ],
            )
        ],
        older_months=3,
    )

    tool = bindings._spend_history_fields(history)
    route = _spend_history(history).model_dump()

    check_parity("SpendHistory", set(tool), _fields(http_models.SpendHistoryOut))
    check_parity("SpendMonth", set(tool["months"][0]), _fields(http_models.SpendMonthOut))
    check_parity("SpendByCategory", set(tool["months"][0]["categories"][0]), _fields(http_models.SpendByCategoryOut))
    check_parity("SpendOnGet", set(tool["months"][0]["gets"][0]), _fields(http_models.SpendOnGetOut))
    check_parity("UnknownCostCall", set(tool["months"][0]["unknown_calls"][0]), _fields(http_models.UnknownCostCallOut))
    assert tool == route
    assert tool["months"][0]["summary"] == floor.words
    assert floor.words.startswith("at least")


def test_the_watch_projections_agree_value_for_value():
    """`WatchOut` and `art_watches`' fields, for a Watch with every field filled, compared by value, not only by name."""
    from decimal import Decimal

    from arrt.library.services.settings import Cadence
    from arrt.library.services.watches import WatchStanding
    from arrt.persistence.discovery_records import RunStatus, Watch

    class Rules:
        def cadence_of(self, _watch):
            return Cadence.WEEKLY

        def effective_cap(self, _watch):
            return Decimal("1.50")

        def standing(self, watch):
            return WatchStanding(
                watch=watch,
                cadence=Cadence.WEEKLY,
                last_run_status=RunStatus.FAILED,
                next_due_at=WHEN,
                overdue=True,
                spent_usd=Decimal("0.4"),
                cap_usd=Decimal("1.50"),
                in_flight=False,
                sentence="s",
            )

    watch = Watch(
        id="w",
        intent_text="words",
        enabled=False,
        created_at=WHEN,
        created_by=InitiatedBy.MCP_CLIENT,
        updated_at=WHEN,
        updated_by=InitiatedBy.WEB_UI,
        cadence="weekly",
        monthly_cap_usd=Decimal("2.5"),
        last_attempt_at=WHEN,
        last_run_id="r",
        last_refusal="cap_spent",
    )

    over_mcp = bindings._watch_fields(Rules(), watch)
    check_parity("Watch", set(over_mcp), _fields(http_models.WatchOut))
    assert over_mcp == _watch(Rules(), watch).model_dump()
    assert (over_mcp["monthly_cap_usd"], over_mcp["effective_cap_usd"]) == ("2.50", "1.50")
    assert (over_mcp["spent_usd"], over_mcp["last_run_status"], over_mcp["overdue"]) == ("0.40", "failed", True)


# -- every read route has a twin, or a reason it has none --------------------------------
#
# The tests above hold the fields of records both surfaces answer. Unheld, the
# routes themselves let `GET /api/spend` land with no MCP twin and no exemption,
# and nothing said so.
# These tables are read against the application's own routes (`create_app`), so
# a new read route fails by name until it is paired or given a reason here, and
# an entry naming a route or an action that no longer exists fails as stale.
#
# A page (`http/pages.py`) and a Player's route (`http/player.py`, the
# contract's) are classed by the router that serves them, not listed: neither is
# a read an agent makes. Everything else a GET answers is listed below.

#: Each read route and the MCP action that answers the same question.
READ_ROUTE_TWINS: dict[str, tuple[str, str]] = {
    "/api/works": ("art_catalogue", "list"),
    "/api/works/{artwork_id}": ("art_catalogue", "get"),
    "/api/better-scans": ("art_scans", "status"),
    "/api/works/{artwork_id}/better-scans": ("art_scans", "status"),
    "/api/acquisitions": ("art_catalogue", "queue"),
    "/api/acquisitions/causes": ("art_catalogue", "failures"),
    "/api/acquisitions/causes/works": ("art_catalogue", "failures"),
    "/api/topics": ("art_catalogue", "topics"),
    "/api/topics/{qid}": ("art_catalogue", "topic"),
    "/api/history": ("art_catalogue", "history"),
    "/api/artists/{artist_id}/registry": ("art_discovery", "artist"),
    "/api/registry/artists/{qid}": ("art_discovery", "artist"),
    "/api/registry/search": ("art_discovery", "search"),
    "/api/registry/artists/{qid}/similar": ("art_discovery", "similar_artists"),
    "/api/registry/works/{qid}": ("art_discovery", "work"),
    "/api/registry/works/{qid}/look": ("art_discovery", "look"),
    "/api/registry/topics": ("art_discovery", "find_topics"),
    "/api/topics/{qid}/registry": ("art_discovery", "topic"),
    "/api/topics/{qid}/works": ("art_discovery", "topic"),
    "/api/topics/{qid}/artists": ("art_discovery", "topic"),
    "/api/sources": ("art_discovery", "source_plugins"),
    "/api/estimate": ("art_discovery", "estimate"),
    "/api/runs": ("art_discovery", "list_runs"),
    "/api/runs/{run_id}": ("art_discovery", "status"),
    "/api/runs/{run_id}/spend": ("art_discovery", "spend"),
    "/api/runs/{run_id}/candidates": ("art_review", "list_works"),
    "/api/candidates/{work_id}": ("art_review", "get_work"),
    "/api/candidates/{work_id}/images": ("art_review", "list_images"),
    "/api/candidates/{work_id}/wikidata-matches": ("art_review", "wikidata_matches"),
    "/api/wanted": ("art_review", "list_wanted"),
    "/api/sightings/hosts": ("art_review", "sighting_hosts"),
    "/api/themes": ("art_theme", "list"),
    "/api/themes/{theme_id}": ("art_theme", "get"),
    "/api/walls": ("art_display", "walls"),
    "/api/exclusions": ("art_display", "kept_off"),
    "/api/scenes/live": ("art_display", "scenes"),
    "/api/manifest": ("art_display", "preview"),
    "/api/health": ("art_display", "status"),
    "/api/clients": ("art_players", "clients"),
    "/api/affinities": ("art_taste", "list"),
    "/api/settings": ("art_settings", "list"),
    "/api/unattended": ("art_settings", "unattended"),
    "/api/watches": ("art_watches", "list"),
    "/api/watches/{watch_id}": ("art_watches", "get"),
    "/api/spend": ("art_spend", "history"),
    "/api/system/about": ("art_display", "about"),
    "/api/system/logs": ("art_display", "logs"),
    "/api/system/tasks": ("art_display", "tasks"),
    "/api/artists": ("art_catalogue", "artists"),
    "/api/artists/{artist_id}": ("art_catalogue", "artist"),
    "/api/works/{artwork_id}/mat": ("art_catalogue", "mat"),
    "/api/works/{artwork_id}/mat/candidates/estimate": ("art_catalogue", "mat"),
    "/api/works/{artwork_id}/placements": ("art_theme", "placements"),
    "/api/sources/yields": ("art_discovery", "source_yields"),
    "/api/budget": ("art_discovery", "budget"),
    "/api/today": ("art_wander", "today"),
    "/api/today/finds": ("art_wander", "finds"),
    "/api/search": ("art_wander", "search"),
    "/api/works/{artwork_id}/related": ("art_wander", "related"),
    "/api/works/{artwork_id}/beyond": ("art_wander", "beyond"),
    "/api/registry/works/{qid}/beyond": ("art_wander", "beyond"),
    "/api/works/{artwork_id}/life": ("art_wander", "life"),
}

#: Read routes no agent makes, by design, each with why.
READS_NOT_FOR_AN_AGENT: dict[str, str] = {
    "/healthz": "a container's liveness probe; it answers 'ok' and reads nothing",
    "/openapi.json": "the framework's schema of /api, for a developer; the MCP surface describes itself (action='help')",
    "/docs": "the framework's page over that schema, for a developer",
    "/docs/oauth2-redirect": "the framework's page over that schema, for a developer",
    "/redoc": "the framework's page over that schema, for a developer",
    "/api/works/{artwork_id}/thumbnail": "image bytes for an <img>; art_catalogue answers ids, not pictures",
    "/api/works/{artwork_id}/wall-preview": "image bytes for an <img>; art_display(action='preview') says what a wall would show",
    "/api/works/{artwork_id}/picture": "image bytes for an <img>; art_catalogue answers ids, not pictures",
    "/api/candidate-images/{image_id}/preview": "image bytes for an <img>; art_review inlines the picture as an image block",
    "/api/works/{artwork_id}/better-scans/{key}/picture": "image bytes for an <img>; art_scans answers sizes and addresses",
    "/api/registry/works/{qid}/look/pictures/{key}": "image bytes for an <img>; art_discovery(action='look') inlines them",
    "/api/registry/works/{qid}/mat": "the colour a page stands a picture in; a held work's own mat is twinned",
    "/api/ask": "Ask is the browser's agent over this same surface; an agent asking it would ask itself",
    "/api/ask/threads/{thread_id}": "an Ask thread, the browser's conversation with that agent",
}

#: Read routes an agent would ask and the surface does not answer yet: owed,
#: each with what it is, as follow-up work; none is a field or route the tables
#: above twin. Empty since the six it held were twinned.
READS_OWED_TO_MCP: dict[str, str] = {}


def check_routes_paired(
    routes: set[str],
    twins: dict[str, tuple[str, str]],
    not_for_an_agent: dict[str, str],
    owed: dict[str, str],
    actions: set[tuple[str, str]],
    kind: str = "read",
) -> None:
    """Raise unless every route of `kind` is in exactly one table, each entry names a route there is, and each twin an action."""
    tables = (("twinned", set(twins)), ("not for an agent", set(not_for_an_agent)), ("owed", set(owed)))
    unplaced = sorted(routes - set().union(*(names for _, names in tables)))
    assert not unplaced, (
        f"the {kind} routes {unplaced} have no MCP twin and no reason they have none. Pair each with the action "
        "that answers it, or name it as not for an agent or as owed, with why."
    )
    for name, names in tables:
        stale = sorted(names - routes)
        assert not stale, f"{stale} is listed as {name}, and no such {kind} route is served: delete it"
    for (first, a), (second, b) in [(x, y) for i, x in enumerate(tables) for y in tables[i + 1 :]]:
        assert not a & b, f"{sorted(a & b)} is listed both as {first} and as {second}"
    missing = sorted(
        f"{route} -> {tool}(action={action!r})" for route, (tool, action) in twins.items() if (tool, action) not in actions
    )
    assert not missing, f"{missing}: no such action answers it"
    assert all(reason.strip() for reason in (*not_for_an_agent.values(), *owed.values()))


def _routes(app) -> set[tuple[str, str]]:
    """Every (method, path) the application answers that is not a page's or a Player's, from the application itself.

    An included router is walked into (FastAPI 0.140 keeps it whole, as an
    entry holding `original_router`, where earlier releases copied its routes
    flat), and the pages' and the Player's routers are left out by identity.
    A mount (`/mcp`, `/static`) is not a route and is not read. `HEAD` is the
    framework's own beside each `GET`, and is not a route anyone wrote.
    """
    from starlette.routing import Route

    from arrt.http import pages, player

    found: set[tuple[str, str]] = set()
    pending = list(app.routes)
    while pending:
        route = pending.pop()
        included = getattr(route, "original_router", None)
        if included is not None:
            if included not in (pages.router, player.router):
                pending.extend(included.routes)
        elif isinstance(route, Route):
            found.update((method, route.path) for method in (route.methods or ()) if method != "HEAD")
    return found


def _read_routes(app) -> set[str]:
    """Every GET the application answers that is not a page's or a Player's."""
    return {path for method, path in _routes(app) if method == "GET"}


def _write_routes(app) -> set[str]:
    """Every other method's route, as `METHOD path`: what changes something."""
    return {f"{method} {path}" for method, path in _routes(app) if method != "GET"}


def test_every_read_route_has_an_mcp_twin_or_a_reason_it_has_none(services):
    from arrt.app import create_app

    routes = _read_routes(create_app(services))
    # Anchors, so a walk that read nothing cannot pass: one route of each router read, none of the two left out.
    assert {"/api/spend", "/api/ask", "/healthz"} <= routes, "the routes were not read, so this would pass vacuously"
    assert not {"/client", "/walls/{wall_id}/manifest/v{major}", "/"} & routes, "a Player's route or a page was read"
    check_routes_paired(routes, READ_ROUTE_TWINS, READS_NOT_FOR_AN_AGENT, READS_OWED_TO_MCP, set(bindings.BINDINGS))


def test_a_read_route_with_neither_twin_nor_reason_is_refused_by_name():
    with pytest.raises(AssertionError, match=r"the read routes \['/api/new'\] have no MCP twin"):
        check_routes_paired(
            {"/api/new", "/api/walls"}, {"/api/walls": ("art_display", "walls")}, {}, {}, {("art_display", "walls")}
        )


def test_a_twin_naming_an_action_that_does_not_exist_is_refused():
    with pytest.raises(AssertionError, match="no such action answers it"):
        check_routes_paired({"/api/walls"}, {"/api/walls": ("art_display", "wallz")}, {}, {}, {("art_display", "walls")})


def test_an_entry_for_a_route_no_longer_served_is_refused():
    with pytest.raises(AssertionError, match=r"\['/api/gone'\] is listed as owed, and no such read route"):
        check_routes_paired(
            {"/api/walls"}, {"/api/walls": ("art_display", "walls")}, {}, {"/api/gone": "x"}, {("art_display", "walls")}
        )


def test_a_route_in_two_tables_is_refused():
    with pytest.raises(AssertionError, match="listed both as twinned and as owed"):
        check_routes_paired(
            {"/api/walls"}, {"/api/walls": ("art_display", "walls")}, {}, {"/api/walls": "x"}, {("art_display", "walls")}
        )


# -- every write route has a twin, or a reason it has none -------------------------------
#
# The same three tables for the routes that change something, read against the
# application's own routes by method, so a new write route fails by name until
# it is paired or given a reason. Each is keyed `METHOD path`.

#: Each write route and the MCP action that does the same act.
WRITE_ROUTE_TWINS: dict[str, tuple[str, str]] = {
    "POST /api/works/{artwork_id}/acquisition/retry": ("art_catalogue", "retry_acquisition"),
    "POST /api/acquisitions/causes/retry": ("art_catalogue", "retry_failures"),
    "POST /api/works/{artwork_id}/better-scans": ("art_scans", "look"),
    "POST /api/works/{artwork_id}/better-scans/{key}": ("art_scans", "take"),
    "POST /api/works/{artwork_id}/earlier-image": ("art_scans", "go_back"),
    "POST /api/works/{artwork_id}/wikidata": ("art_catalogue", "set_work_qid"),
    "POST /api/works/{artwork_id}/commentary": ("art_catalogue", "set_commentary"),
    "POST /api/works/{artwork_id}/mat/candidates": ("art_catalogue", "mat_candidates"),
    "POST /api/artists/{artist_id}/wikidata": ("art_catalogue", "set_artist_qid"),
    "POST /api/works/{artwork_id}/archive": ("art_catalogue", "archive"),
    "POST /api/works/{artwork_id}/restore": ("art_catalogue", "restore"),
    "POST /api/works/{artwork_id}/mat": ("art_catalogue", "set_mat_color"),
    "POST /api/themes": ("art_theme", "create"),
    "POST /api/themes/{theme_id}": ("art_theme", "update"),
    "DELETE /api/themes/{theme_id}": ("art_theme", "delete"),
    "POST /api/themes/{theme_id}/default": ("art_theme", "make_default"),
    "POST /api/themes/{theme_id}/works": ("art_theme", "add"),
    "DELETE /api/themes/{theme_id}/works/{artwork_id}": ("art_theme", "remove"),
    "POST /api/themes/{theme_id}/works/{artwork_id}/position": ("art_theme", "reorder"),
    "POST /api/themes/{theme_id}/activate": ("art_display", "activate"),
    "POST /api/walls": ("art_display", "add_wall"),
    "POST /api/walls/{wall_id}": ("art_display", "rename_wall"),
    "DELETE /api/walls/{wall_id}": ("art_display", "delete_wall"),
    "PUT /api/walls/{wall_id}/mat": ("art_display", "set_mat_mode"),
    "PUT /api/walls/{wall_id}/playback": ("art_display", "set_playback"),
    "PUT /api/walls/{wall_id}/dark-hours": ("art_display", "set_dark_hours"),
    "DELETE /api/walls/{wall_id}/theme": ("art_display", "unhang"),
    "POST /api/walls/{wall_id}/selection": ("art_display", "hang_selection"),
    "POST /api/walls/{wall_id}/not-again": ("art_display", "not_again"),
    "DELETE /api/exclusions/{artwork_id}": ("art_display", "allow_again"),
    "POST /api/walls/{wall_id}/next": ("art_display", "next"),
    "POST /api/scenes": ("art_display", "draft_scene"),
    "PUT /api/scenes/{scene_id}/pins/{wall_id}": ("art_display", "pin_scene"),
    "DELETE /api/scenes/{scene_id}/pins/{wall_id}": ("art_display", "unpin_scene"),
    "POST /api/scenes/{scene_id}/apply": ("art_display", "apply_scene"),
    "POST /api/scenes/{scene_id}/release": ("art_display", "release_scene"),
    "DELETE /api/scenes/{scene_id}": ("art_display", "discard_scene"),
    "POST /api/walls/{wall_id}/client": ("art_players", "assign_wall"),
    "POST /api/walls/{wall_id}/display": ("art_players", "assign_display"),
    "DELETE /api/walls/{wall_id}/client": ("art_players", "unassign_wall"),
    "POST /api/walls/{wall_id}/labels": ("art_players", "add_label"),
    "DELETE /api/walls/{wall_id}/labels/{label_id}": ("art_players", "remove_label"),
    "POST /api/clients": ("art_players", "add_client"),
    "POST /api/clients/{client_id}": ("art_players", "rename_client"),
    "DELETE /api/clients/{client_id}": ("art_players", "remove_client"),
    "POST /api/clients/{client_id}/token": ("art_players", "issue_client_token"),
    "POST /api/runs": ("art_discovery", "start"),
    "POST /api/gets": ("art_discovery", "get"),
    "POST /api/runs/{run_id}/approve": ("art_discovery", "approve"),
    "POST /api/runs/{run_id}/decline": ("art_discovery", "decline"),
    "POST /api/runs/{run_id}/cancel": ("art_discovery", "cancel"),
    "POST /api/runs/resolve": ("art_discovery", "resolve_images"),
    "POST /api/candidates/{work_id}/verdict": ("art_review", "set_verdict"),
    "POST /api/candidates/{work_id}/want": ("art_review", "want"),
    "PUT /api/candidates/{work_id}/wikidata-item": ("art_review", "set_wikidata_item"),
    "POST /api/candidate-images/{image_id}/select": ("art_review", "set_canonical"),
    "POST /api/candidate-images/{image_id}/reject": ("art_review", "reject_image"),
    "POST /api/affinities": ("art_taste", "set"),
    "DELETE /api/affinities/{affinity_id}": ("art_taste", "delete"),
    "POST /api/settings/{key}": ("art_settings", "set"),
    "POST /api/watches": ("art_watches", "create"),
    "POST /api/watches/{watch_id}": ("art_watches", "update"),
    "DELETE /api/watches/{watch_id}": ("art_watches", "delete"),
}

#: Why the private note has no twin, and why `art_catalogue(action='get')`
#: carries neither of its fields: an assistant the person connected is a model,
#: and the note is never sent to one.
PRIVATE_NOTE = (
    "the person's private diary line, never sent to a model, and an assistant connected over MCP is one: "
    "no read twin, and no write that would invite it to replace words it cannot see"
)

#: Write routes no agent makes, by design, each with why.
WRITES_NOT_FOR_AN_AGENT: dict[str, str] = {
    "PUT /api/works/{artwork_id}/note": PRIVATE_NOTE,
    "POST /api/ask/threads": "Ask is the browser's agent over this same surface; an agent asking it would ask itself",
    "POST /api/ask/threads/{thread_id}/replies": "a reply in an Ask thread, the browser's conversation with that agent",
}

#: Write routes an agent would make and the surface does not take yet: owed, each
#: with why it was not built with the inventory. A twin was built here only where
#: it is one binding over an existing service method on a tool with room.
WRITES_OWED_TO_MCP: dict[str, str] = {
    "POST /api/works/archive": (
        "archives a selection by ids or by every work a Library filter matches (Artworks' Select all); the handler "
        "resolves the filter (http/api.py _selected_ids), not a service method, and art_catalogue has no room; "
        "art_catalogue(action='archive') archives one work"
    ),
    "POST /api/themes/{theme_id}/works/bulk": (
        "adds a selection by ids or by a Library filter; the handler resolves the filter, not a service method; "
        "art_theme(action='add') adds one work"
    ),
    "POST /api/themes/{theme_id}/works/remove": (
        "takes a selection out by ids or by a Library filter; the handler resolves the filter, not a service method; "
        "art_theme(action='remove') takes out one work"
    ),
}


def test_every_write_route_has_an_mcp_twin_or_a_reason_it_has_none(services):
    from arrt.app import create_app

    routes = _write_routes(create_app(services))
    # Anchors, so a walk that read nothing cannot pass: one write of each method and of the Ask router, no Player's.
    assert {"POST /api/walls", "PUT /api/walls/{wall_id}/mat", "DELETE /api/walls/{wall_id}", "POST /api/ask/threads"} <= routes
    assert not {route for route in routes if route.endswith(("/client/heartbeat", "/heartbeat"))}, "a Player's route was read"
    check_routes_paired(
        routes, WRITE_ROUTE_TWINS, WRITES_NOT_FOR_AN_AGENT, WRITES_OWED_TO_MCP, set(bindings.BINDINGS), kind="write"
    )


def test_a_write_route_with_neither_twin_nor_reason_is_refused_by_name():
    with pytest.raises(AssertionError, match=r"the write routes \['POST /api/new'\] have no MCP twin"):
        check_routes_paired(
            {"POST /api/new", "POST /api/walls"},
            {"POST /api/walls": ("art_display", "add_wall")},
            {},
            {},
            {("art_display", "add_wall")},
            kind="write",
        )


@pytest.mark.parametrize("route", sorted(WRITE_ROUTE_TWINS), ids=lambda route: ".".join(WRITE_ROUTE_TWINS[route]))
def test_a_paired_write_routes_action_renamed_is_refused_by_name(route):
    """Each twin, its action taken away as a rename would: the inventory names the route and the action it lost."""
    tool, action = WRITE_ROUTE_TWINS[route]
    renamed = set(bindings.BINDINGS) - {(tool, action)} | {(tool, f"{action}_renamed")}
    with pytest.raises(AssertionError, match=re.escape(f"{route} -> {tool}(action={action!r})")):
        check_routes_paired(
            set(WRITE_ROUTE_TWINS) | set(WRITES_NOT_FOR_AN_AGENT) | set(WRITES_OWED_TO_MCP),
            WRITE_ROUTE_TWINS,
            WRITES_NOT_FOR_AN_AGENT,
            WRITES_OWED_TO_MCP,
            renamed,
            kind="write",
        )


# -- the six reads the browser made that an agent could not, answered alike ---------------
#
# Each new twin against its route, whole, on one seeded Library: what the
# route answers is what the action answers, `success` aside. A field dropped
# from either side, or a value written differently, fails here by route.


@pytest.fixture
def placed(services, seeded_service, settings, wall_id, decodable_jpeg):
    """A held work with a picture, a mat, a source and a theme hung on the wall, kept off walls; and its artist."""
    from arrt.persistence.records import AcquisitionMethod, FetchStatus, MatMethod, RightsStatus, SourceClass

    catalogue = seeded_service
    artist = catalogue.add_artist(name="Edward Hopper", nationality="American", born=1882, died=1967)
    work = catalogue.add_artwork(title="Automat", artist_id=artist.id, date_created="1927")
    source = catalogue.add_source(
        artwork_id=work.id,
        url=f"https://museum.example/{work.id}",
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        rights_status=RightsStatus.PUBLIC_DOMAIN,
        is_primary=True,
    )
    relative = f"raw/{work.id}.jpg"
    decodable_jpeg(settings.art_root / relative, width=1200, height=1600, color=(120, 90, 60))
    catalogue.record_original(
        artwork_id=work.id,
        source_id=source.id,
        path=relative,
        width=1200,
        height=1600,
        byte_size=(settings.art_root / relative).stat().st_size,
        content_hash=f"hash-{work.id}",
        fetch_status=FetchStatus.OK,
    )
    catalogue.record_mat_color(artwork_id=work.id, hex_rgb="#27285b", method=MatMethod.VISION_MODEL, reason="Chosen.")
    theme = services.display.add_theme(name="Diners")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=wall_id)
    services.display.exclude_work(work.id)
    return work, artist


_TWINS_ANSWERED = {
    "artists": lambda work, artist: ("/api/artists", ("art_catalogue", {"action": "artists"})),
    "artists-by-name": lambda work, artist: ("/api/artists?q=hop", ("art_catalogue", {"action": "artists", "q": "hop"})),
    "artist": lambda work, artist: (
        f"/api/artists/{artist.id}",
        ("art_catalogue", {"action": "artist", "artist_id": artist.id}),
    ),
    "mat": lambda work, artist: (
        f"/api/works/{work.id}/mat",
        ("art_catalogue", {"action": "mat", "artwork_id": work.id}),
    ),
    "placements": lambda work, artist: (
        f"/api/works/{work.id}/placements",
        ("art_theme", {"action": "placements", "artwork_id": work.id}),
    ),
    "source-yields": lambda work, artist: ("/api/sources/yields", ("art_discovery", {"action": "source_yields"})),
    "budget": lambda work, artist: ("/api/budget", ("art_discovery", {"action": "budget"})),
}


def _known_budget():
    from decimal import Decimal

    from arrt.library.discovery.openrouter import KeyStatus

    return KeyStatus(
        limit_usd=Decimal(20),
        usage_usd=Decimal("1.5"),
        remaining_usd=Decimal("18.5"),
        resets="monthly",
        usage_monthly_usd=Decimal("1.5"),
    )


@pytest.mark.parametrize("key_status", [_known_budget], ids=["a key with a limit"])
@pytest.mark.parametrize("asked", _TWINS_ANSWERED)
def test_each_new_read_twin_answers_as_its_route_whole(server_url, services, placed, key_status, asked):
    import httpx

    from arrt.mcp.server import dispatch

    path, (tool, arguments) = _TWINS_ANSWERED[asked](*placed)
    route = httpx.get(server_url + path, timeout=30.0)
    assert route.status_code == 200, route.text
    payload = dispatch(services, tool, arguments)

    assert payload.pop("success") is True, payload
    assert payload == route.json()


def test_the_new_read_twins_answer_what_the_seeded_library_holds(server_url, services, placed):
    """The comparison above is between two answers; this says they are about something, so two empty answers cannot agree."""
    from arrt.mcp.server import dispatch

    work, artist = placed
    artists = dispatch(services, "art_catalogue", {"action": "artists", "q": "hop"})["artists"]
    assert [(entry["artist"]["artist_id"], entry["held"], entry["pictured_artwork_id"]) for entry in artists] == [
        (artist.id, 1, work.id)
    ]
    mat = dispatch(services, "art_catalogue", {"action": "mat", "artwork_id": work.id})
    assert (mat["current"]["hex_rgb"], mat["current"]["method"]) == ("#27285b", "vision_model")
    assert mat["derived_hex_rgb"] is not None
    assert mat["presets"]
    placements = dispatch(services, "art_theme", {"action": "placements", "artwork_id": work.id})
    assert [entry["theme"]["name"] for entry in placements["themes"]] == ["Diners"]
    assert [wall["wall_id"] for wall in placements["themes"][0]["hanging_on"]] != []
    assert placements["excluded_at"] is not None
    [artic] = dispatch(services, "art_discovery", {"action": "source_yields"})["sources"]
    assert (artic["name"], artic["chosen"], artic["only_here"]) == ("artic", 1, 1)


@pytest.mark.parametrize("key_status", [_known_budget], ids=["a key with a limit"])
def test_the_budget_twin_reads_the_providers_figures(services, key_status):
    from arrt.mcp.server import dispatch

    budget = dispatch(services, "art_discovery", {"action": "budget"})

    assert (budget["state"], budget["remaining_usd"], budget["budget_usd"], budget["spent_usd"]) == ("known", "18.5", "20", "1.5")


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("art_catalogue", {"action": "artist", "artist_id": "no-such-artist"}),
        ("art_catalogue", {"action": "mat", "artwork_id": "no-such-work"}),
        ("art_theme", {"action": "placements", "artwork_id": "no-such-work"}),
    ],
    ids=["artist", "mat", "placements"],
)
def test_a_new_read_twin_refuses_an_id_the_library_does_not_hold_by_name(services, tool, arguments):
    from arrt.mcp.server import dispatch

    payload = dispatch(services, tool, arguments)

    assert payload["success"] is False
    assert "no-such-" in payload["error"]


def test_the_sighting_readings_agree_value_for_value(services, discovery_store, run):
    """The route and `art_review(action='sighting_hosts')` carry both readings under the same names and values."""
    for qid in ("Q1", "Q2"):
        discovery_store.add_candidate_work(
            CandidateWork(
                id=f"work-{qid}",
                discovery_run_id=run.id,
                proposed_title=qid,
                rationale="Asked for.",
                work_dedup_key=qid,
                wikidata_qid=qid,
                verdict=Verdict.WANTED,
            )
        )
    services.sightings.record("Q1", [FoundPage(url="https://www.moma.org/a")], work_title="one")
    services.sightings.record("Q2", [FoundPage(url="https://www.artic.edu/artworks/2")], work_title="two")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(services=services)))

    tool = bindings._sighting_hosts(services, {})
    route = sighting_hosts(request).model_dump()

    check_parity("SightingHosts", set(tool) - {"success", "count"}, _fields(http_models.SightingHostsOut))
    assert tool["hosts"] == route["hosts"] == [{"host": "www.moma.org", "works": 1}]
    assert tool["claimed"] == route["claimed"] == [{"host": "www.artic.edu", "plugin": "artic", "works": 1}]
    check_parity("SightingClaimed", set(tool["claimed"][0]), _fields(http_models.SightingClaimedOut))


def test_the_work_detail_s_private_note_is_on_no_assistant_answer(services, seeded_service):
    """The detail route is twinned by `art_catalogue(action='get')`, less the note, for `PRIVATE_NOTE`."""
    private = {"note", "note_updated_at"}
    work = seeded_service.add_artwork(title="Noted")
    services.catalogue.set_note(work.id, "mine")

    answered = dispatch_get(services, work.id)

    assert private <= _fields(http_models.WorkDetailOut)
    assert not private & (set(answered) | set(answered["artwork"])), PRIVATE_NOTE


def dispatch_get(services, artwork_id: str) -> dict:
    from arrt.mcp.server import dispatch

    return dispatch(services, "art_catalogue", {"action": "get", "artwork_id": artwork_id})
