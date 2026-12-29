"""Stub payloads for the browser suite, built from the API's own response models.

**Never hand-written dicts.** A dict invents a shape, and stops describing the
server the moment a field is added or renamed — leaving these tests green while
the page they drive breaks. Every builder here constructs the real `*Out` model
and dumps it, so a change to a response either reaches the client through these
tests or fails loudly at construction.

**Every builder can be called with no arguments**, each argument defaulting to
the plainest value it could take. That is what lets the default suite build every
one of them (`tests/unit/test_browser_payloads.py`) without the browser group, so a
response model that gains a required field fails there and not only here. A
builder is a public function named `a_…` or `an_…`; helpers are named otherwise.

A sibling module rather than fixtures on the conftest: these are values, and
threading half a dozen builder fixtures through every signature would say
nothing the import does not.
"""

from datetime import UTC, datetime
from decimal import Decimal

from arrt.http.models import (
    AffinityListOut,
    AffinityOut,
    ArtistOut,
    BeyondOut,
    CandidateCardOut,
    CandidatePageOut,
    CandidateWorkOut,
    EstimateOut,
    FacetGroupOut,
    FacetOptionOut,
    FitOut,
    ImageOut,
    InstanceListingOut,
    InstanceOut,
    LookOut,
    LookPictureOut,
    LookSourceOut,
    OfferedWorkOut,
    ReasonOut,
    RunOut,
    RunTallyOut,
    RunViewOut,
    SearchUsageOut,
    SpendByCategoryOut,
    SpendHistoryOut,
    SpendMonthOut,
    SpendOnGetOut,
    SpendOut,
    TasksOut,
    ThemeDetailOut,
    ThemeOut,
    TodayFindsOut,
    TodayOut,
    UnknownCostCallOut,
    VerdictOut,
    WorkOut,
    WorkPageOut,
)
from arrt.http.routes.shapes import source_plugin_out
from arrt.http.routes.system import about_out, logs_out, task_out
from arrt.library.services.quality import Fit
from arrt.library.services.spend import SpendTotal
from arrt.library.services.spending import cost_tier
from arrt.library.sources.loading import PluginIdentity, PluginPart, PluginReading, PluginState
from arrt.periodic import Outcome
from arrt.persistence.discovery_records import (
    AffinityDerivation,
    AffinitySentiment,
    Confirmation,
    InitiatedBy,
    ResolutionStatus,
    RunKind,
    RunStatus,
    SearchTally,
    Verdict,
    WorkProvenance,
)
from arrt.persistence.records import ArtworkStatus, VocabularyKind
from arrt.services.health import SourceHealth
from arrt.services.system import About, LogLine, LogsReading
from arrt.services.tasks import TaskReading


def a_catalogue_work(**overrides) -> WorkOut:
    """A work as the grid receives it, defaulting to one holding no image."""
    fields = {
        "artwork_id": "artwork-1",
        "title": "Nighthawks",
        "artist": None,
        "date_created": "1942",
        "medium": None,
        "dimensions": None,
        "description": None,
        "commentary": None,
        "wikidata_qid": None,
        "wikidata_qid_set_by": None,
        "rights": None,
        "status": ArtworkStatus.ACCEPTED.value,
        "fit": None,
        "fit_note": None,
        "image": ImageOut(available=False, note="No image held."),
        "year": 1942,
        "height_cm": None,
        "width_cm": None,
        "palette": [],
        "mat": None,
        "picture": None,
    }
    return WorkOut(**(fields | overrides))


def a_day(**parts) -> dict:
    """What Today is on one day, with nothing on it but the parts asked for."""
    nothing = {"lead": None, "detail": None, "thread": None, "unseen": [], "anniversary": None, "waiting": 0}
    return TodayOut(**({"date": "2026-12-24"} | nothing | parts)).model_dump(mode="json")


def an_offered_work(qid="Q45585", **overrides) -> OfferedWorkOut:
    """A work the library does not hold, offered because it holds one by the same artist."""
    fields = {
        "qid": qid,
        "title": f"Offered {qid}",
        "artist": "Vincent van Gogh",
        "artist_qid": "Q5582",
        "year": 1889,
        "image": f"https://commons.wikimedia.org/wiki/Special:FilePath/{qid}.jpg",
        "state": "image_found",
        "in_review": None,
        "reasons": [ReasonOut(kind="artist", value="Vincent van Gogh")],
    }
    return OfferedWorkOut(**(fields | overrides))


def a_finds_answer(*finds, state="ready", reason=None) -> dict:
    return TodayFindsOut(finds=list(finds), state=state, reason=reason).model_dump(mode="json")


def a_beyond_answer(*beyond, state="ready", reason=None, complete=True) -> dict:
    return BeyondOut(beyond=list(beyond), state=state, reason=reason, complete=complete).model_dump(mode="json")


def a_listing(works=(), *, total=None, truncated=False, offset=0, facets=()) -> dict:
    """One page of the catalogue, as `/api/works` answers it.

    `facets` defaults to none rather than to all six kinds. The server always
    returns all six, and a builder that invented them would put a vocabulary in
    the test that no catalogue produced — a facet rail asserted against values
    nobody holds. A test about the rail passes the groups it means.
    """
    works = list(works)
    return WorkPageOut(
        works=works,
        total=len(works) if total is None else total,
        limit=100,
        offset=offset,
        truncated=truncated,
        facets=list(facets),
    ).model_dump(mode="json")


def a_facet_option(value="Baroque", count=1, *, selected=False, disabled=None) -> FacetOptionOut:
    """One value a facet control offers.

    `disabled` follows the count unless a test names it, because that is the
    service's own rule — an option that would select nothing is returned disabled
    rather than omitted — and a fixture free to disagree with it could assert a
    rail state no server could produce.
    """
    return FacetOptionOut(
        value=value,
        count=count,
        selected=selected,
        disabled=(count == 0) if disabled is None else disabled,
    )


def a_facet_group(kind="movement", options=(), *, total_values=None, truncated=False) -> FacetGroupOut:
    """One facet kind as the rail renders it."""
    options = list(options)
    return FacetGroupOut(
        kind=kind,
        options=options,
        total_values=len(options) if total_values is None else total_values,
        truncated=truncated,
    )


def a_run(*, unknown_cost_calls: int = 0, **overrides) -> RunOut:
    """A run, defaulting to one stopped at the approval gate.

    Its `summary` is derived as `SpendService.run_summary` derives it, from
    `actual_cost_usd` and the count of its own calls whose cost is unknown
    (`unknown_cost_calls`, none by default), so a fixture cannot word a figure
    the server would not.
    """
    fields = {
        "run_id": "run-under-test",
        "kind": RunKind.DISCOVERY.value,
        "status": RunStatus.AWAITING_APPROVAL.value,
        "is_terminal": False,
        "initiated_by": InitiatedBy.WEB_UI.value,
        "intent": "Something by Dalí",
        "strategy": None,
        "approval_required": True,
        "estimated_cost_usd": None,
        "actual_cost_usd": None,
        "unresolved_work_count": None,
        "parent_run_id": None,
        "started_at": "2026-08-05T10:00:00+00:00",
        "completed_at": None,
        "destination_theme_id": None,
        "end_reason": None,
        "watch_id": None,
    }
    fields |= overrides
    actual = fields["actual_cost_usd"]
    fields.setdefault(
        "summary", None if actual is None else SpendTotal(cost_usd=Decimal(actual), unknown_calls=unknown_cost_calls).words
    )
    return RunOut(**fields)


def fields_offered(overrides) -> bool:
    return overrides.get("provenance") == WorkProvenance.OFFERED.value


def a_candidate(**overrides) -> CandidateWorkOut:
    """A candidate work, defaulting to one the run asked for and resolved."""
    fields = {
        "work_id": "work-1",
        "title": "The Persistence of Memory",
        "artist": "Salvador Dalí",
        "rationale": "Named in the intent.",
        "provenance": WorkProvenance.PROPOSED.value,
        # Null by default because the default is a work the run *asked for*, which
        # no browse query produced. A test wanting an offer sets both, as the
        # server does — leaving them null on an `offered` work is a state the
        # service will not write.
        "offered_for_artist": None,
        "offered_artist_matched": None,
        # Null for the same reason: only a work chosen for a Get names an item.
        "wikidata_qid": None,
        "verdict": Verdict.PENDING.value,
        "resolution_status": ResolutionStatus.RESOLVED.value,
        "unresolved_reason": None,
        # A proposal phase 1 said a source confirms; a test about the badge sets
        # `unconfirmed` or `unknown`, as the server reports them.
        "confirmation": Confirmation.CONFIRMED.value,
    }
    # The museum an offered work came from, as the server records it at the
    # offer: Art Institute of Chicago, the museum `an_instance` defaults to, so
    # an offered work's card and its offer agree unless a test says otherwise.
    fields["offered_by"] = "artic" if fields_offered(overrides) else None
    fields |= overrides
    # Derived, never passed: a fixture free to say a pending work is decided
    # could assert a card no server could produce.
    fields["decided"] = Verdict(fields["verdict"]).is_terminal
    return CandidateWorkOut(**fields)


def a_run_view(run: RunOut | None = None, works: list[CandidateWorkOut] | None = None, **overrides) -> dict:
    """The whole `/api/runs/{id}` payload, as JSON the client will receive.

    The tally is computed from the works rather than passed in. The client's run
    sentence reads both, so a fixture free to disagree with itself could assert a
    sentence no server could ever have produced.
    """
    run = run or a_run()
    works = [] if works is None else list(works)
    proposed = [w for w in works if w.provenance == WorkProvenance.PROPOSED.value]
    resolved = [w for w in works if w.resolution_status == ResolutionStatus.RESOLVED.value]
    tally = RunTallyOut(
        total=len(works),
        proposed=len(proposed),
        offered=len([w for w in works if w.provenance == WorkProvenance.OFFERED.value]),
        chosen=len([w for w in works if w.provenance == WorkProvenance.CHOSEN.value]),
        resolved=len(resolved),
        resolved_proposals=len([w for w in proposed if w.resolution_status == ResolutionStatus.RESOLVED.value]),
        unresolved=len([w for w in works if w.resolution_status == ResolutionStatus.UNRESOLVED.value]),
        pending=len([w for w in works if w.resolution_status == ResolutionStatus.PENDING.value]),
    )
    # The two settable defaults go through `|` rather than being passed as
    # keywords beside `**overrides`, which raises "multiple values for keyword
    # argument" the moment a caller names one — and `image_resolution_available`
    # is the one branch of `runSentence` that cannot be reached any other way.
    fields = {
        "searches": SearchUsageOut(used=1, allowance=10, exhausted=False),
        "image_resolution_available": True,
    }
    view = RunViewOut(run=run, tally=tally, works=works, **(fields | overrides))
    return view.model_dump(mode="json")


def an_instance(**overrides) -> InstanceOut:
    """One scan, defaulting to the one on offer with a picture that travels."""
    fields = {
        "image_id": "image-1",
        "work_id": "work-1",
        "url": "https://artic.edu/persistence",
        "provider": "artic",
        "confidence": 0.92,
        "is_selected": True,
        "rejected": False,
        "rights_status": "public_domain",
        "selection_rationale": None,
        # The scan's own pixels, which the card states as its resolution.
        "width": 3840,
        "height": 2604,
        "fit": FitOut(verdict=Fit.MEETS_MINIMUM.value),
        "fit_note": None,
        "preview_available": True,
        "preview_note": None,
    }
    return InstanceOut(**(fields | overrides))


def a_card(work: CandidateWorkOut | None = None, shown: InstanceOut | None = ..., **overrides) -> CandidateCardOut:
    """One review card, defaulting to a work standing on the scan it was offered.

    `shown` defaults through a sentinel rather than through `None`, because
    "no scan at all" is a state this surface has to be able to express and a
    plain `None` default would make it unreachable.
    """
    work = work or a_candidate()
    shown = an_instance(work_id=work.work_id) if shown is ... else shown
    fields = {
        "work": work,
        "shown": shown,
        "shown_is_on_offer": shown is not None and shown.is_selected,
        "instances_held": 0 if shown is None else 1,
        "instances_surviving": 0 if shown is None else 1,
    }
    return CandidateCardOut(**(fields | overrides))


def a_candidate_page(cards=(), *, run: RunOut | None = None, total=None, truncated=False, offset=0) -> dict:
    """One page of a run's works, as `/api/runs/{id}/candidates` answers it."""
    cards = list(cards)
    return CandidatePageOut(
        run=run or a_run(status=RunStatus.COMPLETED.value, is_terminal=True),
        works=cards,
        total=len(cards) if total is None else total,
        limit=30,
        offset=offset,
        truncated=truncated,
    ).model_dump(mode="json")


def an_instance_listing(instances=None, *, work: CandidateWorkOut | None = None, held=None, **overrides) -> dict:
    """A work's alternates, as `/api/candidates/{id}/images` answers it.

    `held`, the truncation flag and the choosable flag are computed from the
    instances unless a test names them, so a fixture cannot claim a complete card
    while showing a truncated one — which is the exact confusion the two counts
    exist to prevent.

    The choosable flag joined that rule late, and its absence is what kept one
    branch of the review card's truncation note untested for as long as it stood:
    hard-coded True, no fixture could reach the sentence a withheld *choosable*
    scan produces. It now mirrors `ReviewService.shows_every_choosable_instance`
    — the shown survivors against `surviving_held` — so naming the second count
    is what reaches that branch, and no fixture states the flag twice.
    """
    work = work or a_candidate()
    instances = [an_instance(work_id=work.work_id)] if instances is None else list(instances)
    held = len(instances) if held is None else held
    fields = {
        "work": work,
        "instances": instances,
        "held": held,
        "surviving_held": len([i for i in instances if not i.rejected]),
        "truncated": len(instances) < held,
    } | overrides
    shown_surviving = len([i for i in fields["instances"] if not i.rejected])
    fields.setdefault("shows_every_choosable_instance", shown_surviving == fields["surviving_held"])
    return InstanceListingOut(**fields).model_dump(mode="json")


def a_verdict(work: CandidateWorkOut | None = None, **overrides) -> dict:
    """The answer to recording a verdict, defaulting to a plain acceptance."""
    work = work or a_candidate(verdict=Verdict.ACCEPTED.value)
    fields = {
        "work": work,
        "artwork_id": "artwork-minted",
        "decided_at": "2026-08-05T10:06:00+00:00",
        "minted_artist": None,
        "possible_duplicate_artists": [],
        "notice": None,
    }
    return VerdictOut(**(fields | overrides)).model_dump(mode="json")


def an_artist(**overrides) -> ArtistOut:
    fields = {
        "artist_id": "artist-1",
        "name": "Salvador Dalí",
        "nationality": None,
        "born": None,
        "died": None,
        "lifespan_text": None,
        "biography": None,
        "family_name": None,
        "given_name": None,
        # Required-but-nullable, like the two name parts above it: `ArtistOut`
        # gives none of these a default, so the model refuses a payload that
        # omits one rather than inventing a null. That is what caught this
        # fixture when the field landed.
        "display_nationality": None,
        "wikidata_qid": None,
        "wikidata_qid_set_by": None,
    }
    return ArtistOut(**(fields | overrides))


def a_theme(**overrides) -> ThemeOut:
    fields = {
        "theme_id": "theme-1",
        "name": "Winter",
        "description": None,
        "created_at": "2026-08-12T09:00:00+00:00",
        "is_default": False,
        "hidden": False,
        "cover_work_id": None,
        "arranged_by": None,
        "holds_all": False,
    }
    return ThemeOut(**(fields | overrides))


def a_theme_detail(works=(), *, theme: ThemeOut | None = None) -> dict:
    """A theme and its works in curated order, as every membership write answers.

    The order in this body is the whole point of the shape: `POST`/`DELETE` on a
    theme's works and the position route all answer with it, so the screen
    repaints from what the write returned rather than reading the order back.
    Which means a test can hand the client an order no catalogue would produce
    and see whether the table shows it.
    """
    return ThemeDetailOut(theme=theme or a_theme(), works=list(works)).model_dump(mode="json")


def an_estimate(**overrides) -> dict:
    fields = {
        "phase": "phase_2",
        "estimated_cost_usd": "0.00",
        "basis": "Phase 2 asks museum APIs, which charge nothing.",
        "run_id": "run-under-test",
    }
    fields |= overrides
    # Derived, never passed, as the server derives it: a fixture free to say a
    # charge is free could assert a control no server could produce.
    fields["tier"] = str(cost_tier(Decimal(fields["estimated_cost_usd"])))
    return EstimateOut(**fields).model_dump(mode="json")


def a_spend(**overrides) -> dict:
    fields = {
        "scope": "run_family",
        "cost_usd": "0.0134",
        "run_id": "run-under-test",
        "year": None,
        "month": None,
        "unknown_cost_calls": 0,
    }
    fields |= overrides
    # Derived, never passed, as the server derives it: a fixture free to word the
    # figure could show a sentence no server would say.
    fields["summary"] = SpendTotal(cost_usd=Decimal(fields["cost_usd"]), unknown_calls=fields["unknown_cost_calls"]).words
    return SpendOut(**fields).model_dump(mode="json")


def an_affinity(value="Agnes Martin", **overrides) -> AffinityOut:
    """One judgment, defaulting to one the curator stated themselves.

    `stated` is the default because it is what every reaction and every
    correction writes, and because it is the one derivation that legitimately
    carries no rationale — a builder defaulting to `inferred` would make every
    test that did not care about provenance assert against a row the write path
    would refuse.
    """
    fields = {
        "affinity_id": f"affinity-{abs(hash(value)) % 100000}",
        "kind": VocabularyKind.ARTIST.value,
        "value": value,
        "sentiment": AffinitySentiment.LOVES.value,
        "open_to_more": True,
        "derivation": AffinityDerivation.STATED.value,
        "rationale": None,
        "artist_id": None,
        "created_at": "2026-08-12T10:00:00+00:00",
        "updated_at": "2026-08-12T10:00:00+00:00",
    }
    return AffinityOut(**(fields | overrides))


def a_taste(affinities=None) -> dict:
    """The whole taste as `/api/affinities` answers it.

    `count` is derived rather than passed, exactly as the server derives it: a
    fixture free to disagree with itself could assert an empty state over a list
    that holds rows, or a populated screen over none.
    """
    affinities = [] if affinities is None else list(affinities)
    return AffinityListOut(affinities=affinities, count=len(affinities)).model_dump(mode="json")


def a_look_picture(key="a" * 64, **overrides) -> LookPictureOut:
    """One find a look holds, as `LookPictureOut` carries it: SMK's, meeting the minimum, by default."""
    fields = {
        "key": key,
        "provider": "smk",
        "url": f"https://open.smk.dk/artwork/image/{key[:8]}",
        "title": "Tantra-Vision",
        "artist": "Ejler Bille",
        "width": 2201,
        "height": 2221,
        "fit": FitOut(verdict=str(Fit.MEETS_MINIMUM)),
        "below_minimum": False,
        "confidence": 0.95,
        "rights_status": "public_domain",
        "selection_rationale": "smk holds this as 'Tantra-Vision' by Ejler Bille, matching the requested title and artist.",
    }
    return LookPictureOut(**(fields | overrides))


def a_look_source(provider="smk", state="asking", **overrides) -> LookSourceOut:
    fields = {
        "provider": provider,
        "state": state,
        "found": 0,
        "refusals": [],
        "answered_at": None if state == "asking" else "2026-10-06T12:00:00+00:00",
        "retry_at": "2026-10-06T12:10:00+00:00" if state == "unreachable" else None,
    }
    return LookSourceOut(**(fields | overrides))


def a_look(qid="Q1", sources=(), pictures=(), *, state=None, note=None, held=()) -> dict:
    """`GET /api/registry/works/{qid}/look`: `asking` while any source is, else `answered`, unless `state` says."""
    if state is None:
        state = "asking" if any(source.state == "asking" for source in sources) else "answered"
    return LookOut(
        qid=qid,
        state=state,
        note=note,
        held_artwork_ids=list(held),
        sources=list(sources),
        pictures=list(pictures),
    ).model_dump()


def _spent(cost_usd, unknown_cost_calls) -> str:
    """The server's sentence for a figure, from the service's own function and never typed here."""
    return SpendTotal(cost_usd=Decimal(cost_usd), unknown_calls=unknown_cost_calls).words


def a_category_spend(category="discovery_tokens", *, calls=1, cost_usd="0.0213", unknown_cost_calls=0) -> SpendByCategoryOut:
    """One row of `GET /api/spend`'s `categories`: what one kind of spending cost in a month."""
    return SpendByCategoryOut(
        category=category,
        calls=calls,
        cost_usd=cost_usd,
        unknown_cost_calls=unknown_cost_calls,
        summary=_spent(cost_usd, unknown_cost_calls),
    )


def a_get_spend(
    run_id="run-under-test",
    *,
    kind="discovery",
    intent="Something by Dalí",
    watch_id=None,
    started_at="2026-11-05T10:00:00+00:00",
    calls=1,
    cost_usd="0.0213",
    unknown_cost_calls=0,
) -> SpendOnGetOut:
    """One row of `GET /api/spend`'s `gets`: what one Get spent itself in a month."""
    return SpendOnGetOut(
        run_id=run_id,
        kind=kind,
        intent=intent,
        watch_id=watch_id,
        started_at=started_at,
        calls=calls,
        cost_usd=cost_usd,
        unknown_cost_calls=unknown_cost_calls,
        summary=_spent(cost_usd, unknown_cost_calls),
    )


def an_unknown_call(
    spend_id="spend-1", *, category="discovery_tokens", occurred_at="2026-11-05T10:01:00+00:00", model_id="the-model", run_id=None
) -> UnknownCostCallOut:
    """One row of `GET /api/spend`'s `unknown_calls`: a call sent that never said what it cost."""
    return UnknownCostCallOut(spend_id=spend_id, category=category, occurred_at=occurred_at, model_id=model_id, run_id=run_id)


def a_spend_month(year=2026, month=11, *, categories=(), gets=(), unknown_calls=()) -> SpendMonthOut:
    """One month of `GET /api/spend`: its total is its categories', in the server's sentence, as the server sums it.

    The unknown calls listed must be the ones the categories count, so a month
    that lists two and counts one cannot be built: no server says it.
    """
    cost = sum((Decimal(each.cost_usd) for each in categories), Decimal(0))
    unknown = sum(each.unknown_cost_calls for each in categories)
    assert len(unknown_calls) == unknown, f"the categories count {unknown} unknown calls and the month lists {len(unknown_calls)}"
    return SpendMonthOut(
        year=year,
        month=month,
        cost_usd=str(cost),
        unknown_cost_calls=unknown,
        summary=_spent(cost, unknown),
        categories=list(categories),
        gets=list(gets),
        unknown_calls=list(unknown_calls),
    )


def a_spend_history(*months, older_months=0) -> dict:
    """`GET /api/spend`: the months newest first; with none given, the current month with nothing spent in it."""
    return SpendHistoryOut(months=list(months) or [a_spend_month()], older_months=older_months).model_dump(mode="json")


def a_searched_source(
    name="artic",
    *,
    searched=0,
    answered=0,
    with_images=0,
    median_latency_seconds=None,
    faults=0,
    unasked=0,
    owed=0,
) -> dict:
    """One loaded source as `GET /api/health`'s `sources` carries it, with what the search record says of it.

    Through the route's own projection (`_source_plugin`) over a `SearchTally`,
    so every search field, and the sentence they change, is the server's.
    """
    reading = PluginReading(
        name=name,
        state=PluginState.LOADED,
        reason=None,
        faults=faults,
        last_fault_at=datetime(2026, 10, 3, 12, 0, tzinfo=UTC) if faults else None,
        last_fault="KeyError: 'x'" if faults else None,
        identity=PluginIdentity(
            distribution="arrt", version="0.3.0", api_major=1, provides=(PluginPart.FINDS_IMAGES, PluginPart.READS)
        ),
    )
    tally = SearchTally(
        provider=name,
        searched=searched,
        answered=answered,
        unasked=unasked,
        owed=owed,
        last_answered_at=datetime(2026, 10, 3, 11, 0, tzinfo=UTC) if answered else None,
        with_images=with_images,
        median_latency_seconds=median_latency_seconds,
    )
    health = SourceHealth(reading=reading, last_fault_age_seconds=12.0 if faults else None, searches=tally)
    return source_plugin_out(health).model_dump()


def an_about(*, commit=None, uptime_seconds=3 * 3600 + 120, art_root="/art") -> dict:
    """`GET /api/system/about`, through the route's own projection (`about_out`) over the service's `About`."""
    about = About(
        version="0.11.0",
        commit=commit,
        started_at=datetime(2026, 12, 22, 6, 0, tzinfo=UTC),
        uptime_seconds=float(uptime_seconds),
        python_version="3.14.2",
        manifest_schema="2.0",
        plugin_interface="1.10",
        art_root=art_root,
    )
    return about_out(about).model_dump(mode="json")


def a_log_line(
    message="Backed up the catalogue", *, level="INFO", logger="arrt.persistence.backup", event=None, fields=None, at=None
):
    """One line as `GET /api/system/logs` carries it: the service's `LogLine`, for `a_logs_reading`."""
    when = at or datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    return LogLine(time=when.isoformat(), level=level, logger=logger, event=event, message=message, fields=fields or {})


def a_logs_reading(*lines, level=None, limit=200, held=None, capacity=2000, unformatted=0) -> dict:
    """`GET /api/system/logs`, newest first as given, through the route's own projection (`logs_out`)."""
    reading = LogsReading(
        lines=tuple(lines),
        level=level,
        limit=limit,
        held=len(lines) if held is None else held,
        capacity=capacity,
        unformatted=unformatted,
    )
    return logs_out(reading).model_dump(mode="json")


def a_task(
    task="backup",
    *,
    title="Catalogue backup",
    schedule="Every day, and at start unless a recent backup stands",
    interval_seconds=86_400.0,
    wakes_early=False,
    outcome=None,
    detail=None,
    seconds=2.0,
    running=False,
    next_due_at=None,
):
    """One job as the task board reads it (`TaskReading`), for `a_tasks_reading`.

    With no outcome it has not run a pass; `running` starts one that has not ended.
    """
    started = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
    ended = None if outcome is None else datetime.fromtimestamp(started.timestamp() + seconds, tz=UTC)
    return TaskReading(
        task=task,
        title=title,
        schedule=schedule,
        interval_seconds=interval_seconds,
        wakes_early=wakes_early,
        running_since=started if running else None,
        last_started_at=started if (outcome is not None or running) else None,
        last_ended_at=ended,
        last_outcome=None if outcome is None else Outcome(outcome),
        last_detail=detail,
        next_due_at=next_due_at,
    )


def a_tasks_reading(*tasks) -> dict:
    """`GET /api/system/tasks`, through the route's own projection (`task_out`)."""
    return TasksOut(tasks=[task_out(each) for each in tasks]).model_dump(mode="json")
