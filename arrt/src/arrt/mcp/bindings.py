"""What each action calls, and how its answer is shaped for a model.

A binding unpacks the validated arguments, composes service calls, and formats
the result, and it never branches on a service call's answer to decide what
happens next — that belongs to the service, which the HTTP handlers call too
(`architecture.md` § Direction, as amended 2026-10-05). Two implementations of
"list the catalogue" diverge within weeks, and the divergence shows up as an agent
and a click disagreeing about the same catalogue, which is why a composition both
surfaces need lives in a service or is pinned by a test both run.

Formatting is not logic and belongs here: tool results are shaped for a model
to read, HTTP responses for a UI to render, and forcing one shape on both is
what the shared service layer exists to avoid.
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any, Final

from arrt.counting import agree, agree_partitive, counted
from arrt.library.acquisition.preparation import (
    ASK_THE_MODEL,
    MatCandidatesEstimate,
    MatRequest,
    MatWay,
    PreparationOutcome,
    PreparationResult,
)
from arrt.library.acquisition.queue import AcquisitionPhase, AcquisitionState, FailureCause, QueueEntry
from arrt.library.reasons import Reason
from arrt.library.registry import RegistryCreator
from arrt.library.services import spend_history
from arrt.library.services.artists import HeldArtist
from arrt.library.services.better_scans import MAX_WORKS_ASKED, BetterScan, BetterScans, SearchState
from arrt.library.services.catalogue import DEFAULT_LIST_LIMIT, MAX_LIST_LIMIT, ArtworkDetail, ArtworkListing, FacetGroup
from arrt.library.services.discovery import VerdictOutcome
from arrt.library.services.get import Skipped
from arrt.library.services.look import INLINED, Inlined, LookPicture, LookView, SourceLook
from arrt.library.services.offers import Offer
from arrt.library.services.previews import InlinePreview
from arrt.library.services.quality import Fit
from arrt.library.services.review import (
    MAX_REVIEW_LIMIT,
    CandidatePage,
    CandidateView,
    InstanceListing,
    InstanceView,
    WantedView,
)
from arrt.library.services.runner import RunListing, RunView
from arrt.library.services.settings import SettingState
from arrt.library.services.spend import SpendService, SpendTotal
from arrt.library.services.spending import CENTS_BELOW, DIMES_BELOW
from arrt.library.services.survey import WorkSurvey
from arrt.library.services.twins import InReview
from arrt.library.services.unattended import Standing
from arrt.library.services.watches import WatchService
from arrt.library.services.wikidata_match import WorkMatch
from arrt.library.sources.plugin import API_VERSION
from arrt.mcp.envelope import ImageBlock, ok, with_images
from arrt.mcp.registry import HELP_ACTION, RegistryError
from arrt.mcp.tools import TOOLS
from arrt.persistence.discovery_records import (
    Affinity,
    AffinityDerivation,
    CandidateImage,
    CandidateWork,
    DiscoveryRun,
    InitiatedBy,
    RunKind,
    RunStatus,
    Verdict,
    Watch,
)
from arrt.persistence.records import (
    ArrangedBy,
    Artist,
    Artwork,
    ArtworkStatus,
    Client,
    Display,
    MatColor,
    Scene,
    Showing,
    Source,
    Theme,
    VocabularyKind,
    Wall,
)
from arrt.programming import shape
from arrt.programming.arranging import Arrangement, parse_placings
from arrt.programming.clients import ClientView, DisplayFault, PlacementSurvey
from arrt.programming.display import (
    PLAYERS_OWN_MAT,
    SHUFFLE_CHOICES,
    UNSET,
    NotAgainScope,
    SceneView,
    SceneWall,
    SizeJudgement,
    ThemeCount,
    ThemePlacement,
    ThemesSeen,
    WallView,
    feed_notice,
)
from arrt.programming.display_state import DisplayState
from arrt.programming.manifest.builder import ManifestBuild
from arrt.programming.player_state import PlayerReading
from arrt.programming.schedule import Slot
from arrt.services import works_filter
from arrt.services.container import Services
from arrt.services.errors import ServiceError
from arrt.services.health import (
    FailedFetches,
    HeresayReading,
    PicturesReading,
    SetupStep,
    SourceHealth,
    Trouble,
    WallsNow,
    WallWait,
    walls_waiting,
)
from arrt.services.works_filter import FilterOption

#: A bound action: validated arguments in, a result payload out. Every binding
#: takes the whole container rather than the one service it happens to need, so
#: an action moving between concerns is not also a change to the dispatcher.
Binding = Callable[[Services, Mapping[str, Any]], dict[str, Any]]

#: The facet filters `art_catalogue(action='list')` takes, one array parameter per
#: kind. Read off the vocabulary rather than listed, so a seventh kind reaches this
#: surface with the enum that declares it — `tools.py` declares the parameters and
#: this is what unpacks them, and the two going out of step would be a filter a
#: model could see in the schema and never have applied.
_FACET_KINDS: Final[tuple[str, ...]] = tuple(str(kind) for kind in VocabularyKind)

#: What restoring a work does at the wall.
#:
#: **A module constant because the browser says the identical sentence.**
#: `screens/work.js` holds this text verbatim, and two surfaces stating one fact
#: in different words is how a reader learns to trust neither. Nothing can make
#: Python and JavaScript share a literal, so the next best thing holds them
#: together: `tests/unit/test_client_vocabulary.py` asserts this string appears in
#: the client, and a drift on either side fails there rather than in front of a
#: curator. Naming it here rather than inline is what gives that test something
#: to import.
#:
#: **It says the wall catches up by itself, and offers no remedy.** A hung
#: theme's feed takes back a work that can be shown again as the restore lands
#: (the owner, 2026-10-10). Until then this sentence named re-hanging as the way
#: to make the wall catch up, which the 2026-08-12 ruling required while nothing
#: republished an addition; a remedy for a delay that no longer exists would
#: send the curator to do something pointless.
RESTORE_NOTICE: Final[str] = "It goes back into the rotation of every wall hanging a theme that holds it."

#: What `art_display(action='allow_again')` and the Work page's *Allow on walls
#: again* both say. Restoring an archived work and letting a kept-off work back
#: reach the wall the same way, so they are said in the same words; the client
#: holds this verbatim (`tests/unit/test_client_vocabulary.py`).
ALLOW_AGAIN_NOTICE: Final[str] = RESTORE_NOTICE

log = logging.getLogger(__name__)


def _list_artworks(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # The theme, the fit bands, *Not on any wall* and *Last shown* are
    # Programming's and the Library's composed, by the composer the browser's
    # listing uses too, so one filter selects the same works on both surfaces.
    theme = arguments.get("theme")
    facets = {kind: arguments[kind] for kind in _FACET_KINDS if arguments.get(kind)}
    narrowing = works_filter.narrowing(
        services,
        status=arguments.get("status"),
        q=arguments.get("q"),
        facets=facets,
        artist_id=arguments.get("artist_id"),
        theme=theme,
        fit=arguments.get("fit") or [],
        not_on_wall=bool(arguments.get("not_on_wall")),
        shown=arguments.get("shown"),
    )
    listing = services.catalogue.list_artworks(
        status=arguments.get("status"),
        q=arguments.get("q"),
        facets=facets,
        limit=arguments.get("limit"),
        offset=arguments.get("offset", 0),
        sort=arguments.get("sort"),
        artist_id=arguments.get("artist_id"),
        within=narrowing.within(),
        last_shown=narrowing.last_shown,
    )
    return ok(
        artworks=[_summary(entry) for entry in listing.entries],
        count=len(listing.entries),
        total=listing.total,
        # Echoed so a page describes its own place in the set: a caller told to
        # page with `offset` needs to know which one produced this.
        limit=listing.limit,
        offset=listing.offset,
        truncated=listing.truncated,
        # The same groups the browser gets, in the same response as the works, for
        # the reason the HTTP surface carries them: they answer the question the
        # listing answers, and a model that had to ask separately could be told
        # about a different set. Zero-count options travel too — a model choosing
        # a filter needs to see that a combination is empty rather than infer it
        # from an absence.
        facets=[_facet_group(group) for group in listing.facets],
        # Every theme as a filter option, counted with the theme's own selection
        # ignored, as the facets are and as the browser's rail gets them.
        themes=[_theme_option(option) for option in services.display.theme_counts(narrowing.among(but="theme"), selected=theme)],
        # The clean-up filters, counted the same way, in `GET /api/works`' shape.
        fits=[_filter_option(option) for option in narrowing.fit_options()],
        not_on_wall=_filter_option(narrowing.off_wall_option()),
        shown=[_filter_option(option) for option in narrowing.shown_options()],
        notice=_truncation_notice(listing),
    )


def _theme_option(option: ThemeCount) -> dict[str, Any]:
    return {
        "theme_id": option.theme.id,
        "name": option.theme.name,
        "count": option.count,
        "selected": option.selected,
        "disabled": option.disabled,
    }


def _filter_option(option: FilterOption) -> dict[str, Any]:
    return {"value": option.value, "count": option.count, "selected": option.selected, "disabled": option.disabled}


def _facet_group(group: FacetGroup) -> dict[str, Any]:
    return {
        "kind": str(group.kind),
        "values": [
            {"value": option.value, "count": option.count, "selected": option.selected, "disabled": option.disabled}
            for option in group.options
        ],
        "total_values": group.total_values,
        "truncated": group.truncated,
    }


def _get_artwork(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    artwork_id = arguments["artwork_id"]
    artwork = _full(services.catalogue.get_artwork(artwork_id))
    brought = services.catalogue.get_that_brought(artwork_id)
    return ok(
        artwork=artwork,
        acquisition=_acquisition_fields(services.acquisition_queue.state_of([artwork_id]).get(artwork_id)),
        # The Get the work was accepted from, as `WorkDetailOut.get` says it; null
        # for a work that came another way, or before the history.
        get=(
            None
            if brought is None or brought.run_id is None
            else {"run_id": brought.run_id, "accepted_at": _moment(brought.occurred_at)}
        ),
    )


def _list_sources(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    artwork_id = arguments["artwork_id"]
    sources = services.catalogue.list_sources(artwork_id)
    return ok(
        artwork_id=artwork_id,
        sources=[_source_fields(source) for source in sources],
        count=len(sources),
        notice=_sources_notice(sources),
    )


def _set_work_qid(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    artwork = services.identity.set_work_identity(arguments["artwork_id"], _stated_qid(arguments["qid"]))
    return ok(artwork=_artwork_fields(artwork))


def _set_artist_qid(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    artist = services.identity.set_artist_identity(arguments["artist_id"], _stated_qid(arguments["qid"]))
    return ok(artist=_artist_fields(artist))


def _list_topics(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    index = services.topics.index()
    return ok(
        state=str(index.state),
        note=index.note,
        kinds=[
            {
                "kind": group.kind.value,
                "topics": [{"qid": topic.qid, "label": topic.label, "works": topic.works} for topic in group.topics],
                "offered": [{"qid": offer.qid, "label": offer.label} for offer in group.offered],
            }
            for group in index.groups
        ],
    )


def _get_topic(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    page = services.topics.page(arguments["qid"])
    return ok(
        state=str(page.state),
        note=page.note,
        qid=page.qid,
        label=page.label,
        kinds=[kind.value for kind in page.kinds],
        # Two calls composed, as a theme's works are: the topic says which works,
        # and the catalogue says what each is.
        works=[_summary(entry) for entry in services.catalogue.resolve_details(page.work_ids)],
    )


def _stated_qid(value: str) -> str | None:
    """`none`, in any case, is the curator saying there is no item; anything else is checked as a QID."""
    return None if value.strip().lower() == "none" else value


def _archive_artwork(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    artwork = services.catalogue.archive_artwork(arguments["artwork_id"])
    return ok(
        artwork=_artwork_fields(artwork),
        notice="It is out of every theme's rotation until action='restore' brings it back. Nothing is deleted.",
    )


def _restore_artwork(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    artwork = services.catalogue.restore_artwork(arguments["artwork_id"])
    return ok(
        artwork=_artwork_fields(artwork),
        notice=RESTORE_NOTICE,
    )


def _retry_acquisition(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # Through the queue, never a fetch in the call: a tiled fetch can run for
    # half an hour, and a second fetch beside the queue's own would break the one
    # fetch at a time the Pi's memory allows. Renamed in behaviour, not in name,
    # 2026-10-02 (`api-contract.md` § Versioning: a description change is
    # breaking, announced and annotated here and in the tool's text). The fetch's
    # outcome, and a deployment fault's remedy, now arrive on `get`'s
    # `acquisition` and on the work's sources.
    state = services.acquisition_queue.retry(arguments["artwork_id"], source_id=arguments.get("source_id"))
    return ok(acquisition=_acquisition_fields(state), notice=_retry_notice(state))


def _hanging_small(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """The Library's sizes judged by Programming's screens: neither side knows the other's half."""
    held = services.catalogue.matching_ids(status=ArtworkStatus.ACCEPTED.value)
    sizes = services.catalogue.original_sizes(held)
    judged = services.display.hanging_small(sizes)
    listed = list(judged.works)[:MAX_WORKS_ASKED]
    details = {entry.artwork.id: entry for entry in services.catalogue.resolve_details(listed)}
    against = (
        "No wall has reported its screen lately, so works were judged against a 4K television."
        if judged.assumed
        else f"Judged against the screens of {', '.join(sorted(judged.screens))}."
    )
    notes = [against]
    if judged.unjudged and not judged.assumed:
        notes.append(f"Not judged, having reported no screen lately: {', '.join(judged.unjudged)}.")
    notes.append(
        "action='look' asks the museums for bigger scans of these."
        if listed
        else "Every work with a picture fills every wall judged."
    )
    return ok(
        works=[
            {
                "artwork_id": work_id,
                "title": details[work_id].artwork.title,
                "artist": None if (artist := details[work_id].artist) is None else artist.name,
                "width": sizes[work_id][0],
                "height": sizes[work_id][1],
                "walls": [
                    # Rounded down, or a work just short of a wall would be listed as filling it.
                    {"wall": name or None, "fills_percent": int(share * 100)}
                    for name, share in judged.works[work_id].items()
                ],
            }
            for work_id in listed
        ],
        total=len(judged.works),
        held=len(sizes),
        notice=" ".join(notes),
    )


def _scans_status(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    named = arguments.get("artwork_ids")
    known = services.better_scans.searched()[:MAX_WORKS_ASKED] if named is None else services.better_scans.of_each(named)
    return ok(better_scans=[_better_scans_fields(each) for each in known], notice=_better_scans_notice(known) or None)


def _look_for_scans(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    known = services.better_scans.look_for(arguments["artwork_ids"])
    return ok(better_scans=[_better_scans_fields(each) for each in known], notice=_better_scans_notice(known) or None)


def _take_scan(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    known = services.better_scans.take(arguments["artwork_id"], arguments["key"], compared=arguments.get("compared") or False)
    return ok(
        work=_better_scans_fields(known),
        notice=(
            "It is first in line to be fetched, and replaces the picture held only if it comes back whole and bigger. "
            "action='status' says how it went."
        ),
    )


def _go_back_to_earlier(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    known = services.better_scans.go_back(arguments["artwork_id"])
    return ok(
        work=_better_scans_fields(known),
        notice="The earlier picture is held again, and the one it replaces is kept. The walls get it once it is prepared.",
    )


def _better_scans_notice(known: Sequence[BetterScans]) -> str:
    looking = sum(each.state is SearchState.LOOKING for each in known)
    if not looking:
        return "" if known else "No work has been searched for yet: action='look' starts."
    return f"Still asking the museums about {counted(looking, 'work')}; call action='status' again soon."


def _better_scans_fields(known: BetterScans) -> dict[str, Any]:
    """As `GET /api/works/{id}/better-scans` carries it."""
    held, before = known.held, known.before
    return {
        "artwork_id": known.artwork_id,
        "title": known.title,
        "state": str(known.state),
        "note": known.note,
        "width": None if held is None else held.width,
        "height": None if held is None else held.height,
        "scans": [_better_scan_fields(scan) for scan in known.scans],
        "left_out": known.left_out,
        "silent": list(known.silent),
        "looked_at": None if known.looked_at is None else known.looked_at.isoformat(),
        "earlier": (
            None
            if before is None
            else {"width": before.width, "height": before.height, "replaced_at": before.replaced_at.isoformat()}
        ),
    }


def _better_scan_fields(scan: BetterScan) -> dict[str, Any]:
    found = scan.judged.found
    return {
        "key": scan.key,
        "provider": found.provider,
        "url": found.url,
        "title": found.title,
        "artist": found.artist,
        "width": found.estimated_width,
        "height": found.estimated_height,
        "same_picture": scan.same_picture,
        "needs_comparing": scan.needs_comparing,
        "progress": str(scan.progress),
        "detail": scan.detail,
    }


def _acquisition_fields(state: AcquisitionState | None) -> dict[str, Any] | None:
    if state is None:
        return None
    return {
        "artwork_id": state.artwork_id,
        "phase": str(state.phase),
        "failures": state.failures,
        "detail": state.detail,
        "next_try_at": None if state.next_try_at is None else state.next_try_at.isoformat(),
        "since": None if state.since is None else state.since.isoformat(),
        "condition": state.condition,
        "remedy": state.remedy,
        # What the last failed fetch said, which decides when it is tried again;
        # the plugin that said it; when the failure was recorded.
        "outcome": None if state.outcome is None else str(state.outcome),
        "plugin": state.plugin,
        "failed_at": _moment(state.failed_at),
    }


def _queue(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/acquisitions`: the pause, then one page of the works still in line, in its names."""
    listing = services.acquisition_queue.listing()
    in_line = listing.in_line
    limit = arguments.get("limit", DEFAULT_LIST_LIMIT)
    offset = arguments.get("offset", 0)
    pause = listing.pause
    return ok(
        pause=(
            None
            if pause is None
            else {"condition": pause.condition, "detail": pause.detail, "since": _moment(pause.since), "remedy": pause.remedy}
        ),
        works=[_queued_work_fields(entry) for entry in in_line[offset : offset + limit]],
        total=len(in_line),
        limit=limit,
        offset=offset,
        failing=listing.failing,
        causes=listing.cause_count,
    )


def _failures(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/acquisitions/causes`, or with a cause `/causes/works`, in their names (`test_surface_parity.py`).

    Paged as those routes page: the service's default size, sliced from the
    listing the queue builds whole (`http/routes/acquisitions.py`'s `_queue_page`).
    """
    causes = services.acquisition_queue.listing().causes
    limit = arguments.get("limit", DEFAULT_LIST_LIMIT)
    offset = arguments.get("offset", 0)
    cause = arguments.get("cause")
    if cause is None:
        return ok(
            causes=[_failure_cause_fields(group, services.health.museum_of) for group in causes[offset : offset + limit]],
            total=len(causes),
            limit=limit,
            offset=offset,
        )
    # A cause no work holds any more lists no works rather than refusing, as
    # the route answers: the group emptied because the queue tried them again.
    group = next((each for each in causes if each.cause == cause), None)
    entries = () if group is None else group.entries
    return ok(
        cause=cause,
        works=[_queued_work_fields(entry) for entry in entries[offset : offset + limit]],
        total=len(entries),
        limit=limit,
        offset=offset,
    )


def _failure_cause_fields(group: FailureCause, museum_of: Callable[[str], str]) -> dict[str, Any]:
    return {
        "cause": group.cause,
        "works": len(group.entries),
        "failed": group.failed,
        "gave_up": group.gave_up,
        "outcome": None if group.outcome is None else str(group.outcome),
        "plugin": group.plugin,
        "museum": None if group.plugin is None else museum_of(group.plugin),
        "kind": None if group.kind is None else str(group.kind),
    }


def _queued_work_fields(entry: QueueEntry) -> dict[str, Any]:
    return {"title": entry.title, "acquisition": _acquisition_fields(entry.state)}


def _retry_failures(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`POST /api/acquisitions/causes/retry`: a cause's Retry, the queue's own; fetches nothing in the call."""
    result = services.acquisition_queue.retry_cause(arguments["cause"])
    return ok(
        cause=result.cause,
        retried=result.retried,
        refused=[{"reason": reason, "works": count} for reason, count in result.refused.items()],
        notice=(
            "Queued again; nothing was fetched in this call. art_catalogue(action='failures') shows what still "
            "fails, and action='get' one work's progress under `acquisition`."
        ),
    )


def _retry_notice(state: AcquisitionState) -> str:
    """What happens next, since the call itself fetched nothing."""
    if state.phase is AcquisitionPhase.PAUSED:
        remedy = state.remedy or "The journal has the error (event acquisition.queue_error)."
        return f"Queued, but the acquisition queue is paused: {state.detail} {remedy}"
    return (
        "Queued at the front of the acquisition queue; nothing was fetched in this call. "
        "art_catalogue(action='get') shows its progress under `acquisition`, which is null once the image "
        "is fetched and prepared."
    )


def _set_mat_color(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Set a mat colour, or ask the model for one when none is given.

    **One action rather than two, because the parameter is the whole difference.**
    "Use this colour" and "pick me a colour" are the same request about the same
    field, differing in who decides — and a surface with `set_mat_color` beside a
    `choose_mat_color` would make a caller pick between them before knowing that
    only one of them costs anything. The tip says which does.
    """
    # `preset='derived'` is how this surface spells the derived mat, beside
    # the presets the Work page offers; naming nothing asks the model.
    preset = arguments.get("preset")
    result = services.preparation.set_work_mat(
        arguments["artwork_id"],
        MatRequest.named(
            hex_rgb=arguments.get("hex_rgb"),
            preset=None if preset == MatWay.DERIVED else preset,
            derived=preset == MatWay.DERIVED,
            offer_id=arguments.get("offer_id"),
            index=arguments.get("index"),
            otherwise=ASK_THE_MODEL,
        ),
    )
    return ok(
        artwork_id=result.artwork_id,
        hex_rgb=result.mat_hex,
        method=result.mat_method,
        outcome=result.outcome.value,
        detail=result.detail,
        relative_path=result.relative_path,
        # A string rather than a float: the ledger keeps money exact, and a
        # `Decimal` serialised through JSON would become the binary float this
        # whole path exists to avoid.
        cost_usd=str(result.cost_usd),
        notice=_mat_notice(result),
    )


def _mat_notice(result: PreparationResult) -> str | None:
    """What the recorded method means, when it means more than the word does.

    `dominant_color_fallback` is the one that has to speak up: it is the state
    the 2024 pipeline entered silently, leaving a mechanical colour and a
    considered one indistinguishable forever after. The caller asked a model to
    choose and did not get one, and only this line says so.
    """
    if result.mat_fallback_detail is None:
        return None
    return (
        f"The vision model did not choose this colour — it was derived from the artwork's own dominant "
        f"colour, kept between the mat floor and ceiling, because {result.mat_fallback_detail}. Setting hex_rgb "
        "yourself overrides it, and asking again may succeed if the cause was temporary."
    )


def _regenerate(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    result = services.preparation.prepare(arguments["artwork_id"], force=bool(arguments.get("force")))
    # Present only when something was actually made. On `unchanged` there is
    # nothing fresh to report on, and repeating a verdict would be answering a
    # question this call did not ask.
    fit = services.survey.fit_of(result.artwork_id) if result.outcome is PreparationOutcome.PREPARED else None
    return ok(
        artwork_id=result.artwork_id,
        outcome=result.outcome.value,
        detail=result.detail,
        relative_path=result.relative_path,
        hex_rgb=result.mat_hex,
        method=result.mat_method,
        fit=None if fit is None else str(fit),
        # **Reported even though this action is usually free.** A work that has
        # never had a mat gets one chosen here, and that is a paid call — so a
        # field present only on the paying path would be indistinguishable from
        # one the caller forgot to look at. Always present, usually "0".
        cost_usd=str(result.cost_usd),
        notice=_regenerate_notice(result, fit),
    )


def _regenerate_notice(result: PreparationResult, fit: Fit | None) -> str | None:
    """Said out loud when the work is on the wall below the quality minimum, or
    when its mat was not the vision model's choice.

    Not a refusal and not an error: the curator may have chosen this instance
    knowing it was small, and `nonfunctional-requirements.md` is explicit that
    such a work is shown rather than hidden. But a work reported as ready with
    no mention of it would let it quietly appear as a postage stamp in an
    enormous mat, which is the gap the minimum exists to close.
    """
    notices = []
    if result.mat_fallback_detail is not None:
        # A first preparation chooses a mat, and that choice can fall back. Said
        # here as well as on `set_mat_color` because this is the action that
        # actually makes it happen for most works — `acquire` does not prepare,
        # so the mat a work ends up wearing is usually the one chosen on the
        # `regenerate` that follows.
        notices.append(
            f"This work had no mat it could keep (none, or one below the floor), so one was chosen for it — but not "
            f"by the vision model, because {result.mat_fallback_detail}. It was derived from the artwork's own "
            "dominant colour, kept between the mat floor and ceiling."
        )
    if fit is Fit.BELOW_MINIMUM:
        notices.append(
            "This work's image is below the quality minimum (QUALITY_MINIMUM_PX on its long edge), so it will "
            "appear small in its mat. It is on the wall regardless; art_review's re-search finds a larger scan "
            "if one exists."
        )
    return " ".join(notices) or None


def _sources_notice(sources: Sequence[Source]) -> str | None:
    if not sources:
        # A catalogued work with no source cannot be re-acquired at all, which is
        # worth saying rather than leaving an empty list to be read as "none yet".
        return "This work records no source, so there is nothing to re-acquire it from."
    if not any(source.is_primary for source in sources):
        return (
            "No source is marked primary, so nothing records which one produced the held image. "
            "With more than one source, action='retry_acquisition' needs source_id until one has succeeded; "
            "with a single source it uses that one."
        )
    return None


def _list_themes(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    # Where each theme hangs travels with it, because "which one is on the wall"
    # is what this listing is read to answer — and a caller that had to ask per
    # theme would ask once and guess after. The pairing is the service's, not
    # this binding's: the browser surface states the same fact.
    seen = services.display.read_themes()
    return ok(themes=[_placement_fields(services, placement, seen) for placement in seen.themes], count=len(seen.themes))


def _get_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    theme_id = arguments["theme_id"]
    return ok(
        theme=_theme_fields(services.display.get_theme(theme_id)),
        # Two calls composed: Programming says which works and in what order, and
        # the Library says what each work is.
        works=[_summary(entry) for entry in services.catalogue.resolve_details(services.display.theme_work_ids(theme_id))],
        arrangement=_arrangement_fields(services.display.arrangement_of(theme_id)),
        # Which works are too small for a wall hanging the theme, by wall name, as
        # `ThemeDetailOut.too_small_for` carries it.
        too_small_for={work_id: list(walls) for work_id, walls in services.display.too_small_for_walls(theme_id).items()},
        sizes_unjudged={
            name: judgement.unjudged.value
            for name, judgement in services.display.size_judgements(theme_id).items()
            if judgement.unjudged is not None
        },
    )


#: How many of a group's titles a proposal carries, and how many works it lists to
#: place. The first is a taste of the group, the second as many as one more call can
#: place; the counts beside each say what was left out.
PROPOSED_TITLES: Final[int] = 12
TO_PLACE_LISTED: Final[int] = 150


def _propose_arrangement(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    by = _arranged_by(arguments)
    if by is None:
        raise ServiceError("By hand is the order a curator gives, so there is none to propose. Choose year, school or subject.")
    placings = _placings(services, arguments)
    arrangement = services.display.propose_arrangement(by, placings=placings)
    works = {entry.artwork.id: entry for entry in services.catalogue.resolve_details(arrangement.order)}
    # The works still to be placed: for a school, those with none recorded. For a
    # subject every work not placed yet, with the group its record would put it
    # in, since the recorded ones are too particular to be the show's themes.
    placed = parse_placings(placings)
    group_of = {work_id: group.name for group in arrangement.groups for work_id in group.work_ids}
    to_place = (
        [work_id for work_id in arrangement.order if work_id not in placed]
        if arrangement.arranged_by is ArrangedBy.SUBJECT
        else list(arrangement.unplaced)
    )
    refs = _refs(arrangement.order)
    return ok(
        proposal={
            "name": arguments.get("name"),
            "arranged_by": arrangement.arranged_by.value,
            "placings": list(placings),
            "works": len(arrangement.order),
            "groups": [
                {
                    "name": group.name,
                    "works": len(group.work_ids),
                    "placed": len(group.placed),
                    "first_year": group.first_year,
                    "last_year": group.last_year,
                    "titles": [works[work_id].artwork.title for work_id in group.work_ids[:PROPOSED_TITLES]],
                }
                for group in arrangement.groups
            ],
            "undated": len(arrangement.undated),
            "unplaced": len(arrangement.unplaced),
        },
        to_place=[
            {
                "ref": refs[work_id],
                "title": works[work_id].artwork.title,
                "artist": None if (artist := works[work_id].artist) is None else artist.name,
                "date": works[work_id].artwork.date_created,
                "now_in": group_of[work_id],
            }
            for work_id in to_place[:TO_PLACE_LISTED]
        ],
        to_place_count=len(to_place),
    )


#: The fewest characters of an id that stand for it in placings. An id has 36, and a model
#: copies one for every work it places: a slip in a long call costs the whole of it. By
#: eight, placing 64 works is a call of some 540 tokens (measured 2026-12-29).
REF_CHARS: Final[int] = 8


def _refs(work_ids: Sequence[str]) -> dict[str, str]:
    """The opening characters of each id that tell it from the rest, as many for every one."""
    length = REF_CHARS
    while len({work_id[:length] for work_id in work_ids}) < len(set(work_ids)):
        length += 1
    return {work_id: work_id[:length] for work_id in work_ids}


def _placings(services: Services, arguments: Mapping[str, Any]) -> list[str]:
    """The placings a call gives, each work named by its whole id however the call named it."""
    lines = arguments.get("placings") or []
    if not lines:
        return []
    held = services.catalogue.matching_ids()

    def whole(name: str) -> str:
        if name in held or len(name) < REF_CHARS:
            return name
        meant = [work_id for work_id in held if work_id.startswith(name)]
        if len(meant) > 1:
            raise ServiceError(f"{name} is the start of {len(meant)} works' ids. Give more of the one you mean.")
        return meant[0] if meant else name

    written = []
    for line in lines:
        group, colon, names = line.rpartition(":")
        # One with no colon is refused by the reader of placings, who says how to write one.
        written.append(f"{group}: {', '.join(whole(each.strip()) for each in names.split(','))}" if colon else line)
    return written


def _arranged_by(arguments: Mapping[str, Any]) -> str | None:
    """The order a call names; None for *by hand*, which the surface spells since an argument cannot be null here."""
    named = arguments.get("arranged_by")
    return None if named == "hand" else named


def _arrangement_fields(arrangement: Arrangement | None) -> dict[str, Any] | None:
    """How a theme came to its order, in `ArrangementOut`'s names (`test_surface_parity.py`)."""
    if arrangement is None:
        return None
    return {
        "arranged_by": arrangement.arranged_by.value,
        "groups": [
            {
                "name": group.name,
                "work_ids": list(group.work_ids),
                "placed": [work_id for work_id in group.work_ids if work_id in group.placed],
                "first_year": group.first_year,
                "last_year": group.last_year,
            }
            for group in arrangement.groups
        ],
        "undated": list(arrangement.undated),
    }


def _create_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    theme = services.display.add_theme(
        name=arguments["name"],
        description=arguments.get("description"),
        arranged_by=_arranged_by(arguments),
        placings=_placings(services, arguments),
    )
    return ok(theme=_theme_fields(theme))


def _update_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # `UNSET` for a description the caller did not name, so renaming a theme
    # does not clear it — null is a meaningful value there.
    theme = services.display.update_theme(
        arguments["theme_id"],
        name=arguments.get("name"),
        description=arguments.get("description", UNSET),
        cover_work_id=arguments.get("cover_work_id", UNSET),
        arranged_by=_arranged_by(arguments) if "arranged_by" in arguments else UNSET,
    )
    return ok(theme=_theme_fields(theme))


def _make_default_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(theme=_theme_fields(services.display.make_default(arguments["theme_id"])))


def _delete_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    services.display.delete_theme(arguments["theme_id"])
    return ok(deleted=arguments["theme_id"])


def _add_to_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    membership = services.display.add_to_theme(
        theme_id=arguments["theme_id"],
        artwork_id=arguments["artwork_id"],
        position=arguments.get("position"),
    )
    return ok(theme_id=membership.theme_id, artwork_id=membership.artwork_id, position=membership.position)


def _remove_from_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    services.display.remove_from_theme(theme_id=arguments["theme_id"], artwork_id=arguments["artwork_id"])
    return ok(theme_id=arguments["theme_id"], removed=arguments["artwork_id"])


def _reorder_in_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    membership = services.display.move_in_theme(
        theme_id=arguments["theme_id"],
        artwork_id=arguments["artwork_id"],
        position=arguments.get("position"),
    )
    return ok(theme_id=membership.theme_id, artwork_id=membership.artwork_id, position=membership.position)


def _activate_theme(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # Hanging publishes, so this answers with the same shape as `sync` — the
    # caller needs to know how much of the theme actually reached the wall.
    return _built(services, services.display.activate_theme(arguments["theme_id"], wall_id=arguments["wall_id"]))


def _hang_selection(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # The answer `activate` gives, because it is the same question: what is on
    # the wall now, and what is not.
    return _built(services, services.display.hang_selection(arguments["artwork_ids"], wall_id=arguments["wall_id"]))


def _scene_fields(services: Services, view: SceneView) -> dict[str, Any]:
    return _scene_projection(view.scene, services.display.scene_walls(view))


def _scene_projection(scene: Scene, walls: Sequence[SceneWall]) -> dict[str, Any]:
    """A scene as `GET /api/scenes/live` spells it (`SceneOut`), so an agent and a click read the same facts."""
    return {
        "scene_id": scene.id,
        "status": str(scene.status),
        "lifetime": None if scene.lifetime is None else str(scene.lifetime),
        "starts_at": None if scene.starts_at is None else _moment(scene.starts_at),
        "until": None if scene.until is None else _moment(scene.until),
        "ended_at": None if scene.ended_at is None else _moment(scene.ended_at),
        "walls": [_scene_wall_fields(wall) for wall in walls],
    }


def _scene_wall_fields(wall: SceneWall) -> dict[str, Any]:
    """One wall in a scene, as `SceneWallOut` spells it."""
    return {
        "wall_id": wall.wall_id,
        "wall_name": wall.wall_name,
        "artwork_id": wall.work_id,
        "title": wall.title,
        "reached": wall.reached,
        "cannot_show": wall.cannot_show,
        "screen": str(wall.screen),
    }


def _scenes(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    live, draft = services.display.live_scene(), services.display.scene_draft()
    return ok(
        live=None if live is None else _scene_fields(services, live),
        draft=None if draft is None else _scene_fields(services, draft),
    )


def _draft_scene(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(**_scene_fields(services, services.display.draft_scene()))


def _pin_scene(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    view = services.display.pin_scene(arguments["scene_id"], arguments["wall_id"], arguments["artwork_id"])
    return ok(**_scene_fields(services, view))


def _unpin_scene(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(**_scene_fields(services, services.display.unpin_scene(arguments["scene_id"], arguments["wall_id"])))


def _discard_scene(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    services.display.discard_scene(arguments["scene_id"])
    return ok(discarded=arguments["scene_id"])


def _apply_scene(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    view = services.display.apply_scene(arguments["scene_id"], lifetime=arguments["lifetime"], minutes=arguments.get("minutes"))
    return ok(**_scene_fields(services, view))


def _release_scene(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(**_scene_fields(services, services.display.release_scene(arguments["scene_id"])))


def _not_again(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # Off every wall, and only that: taking a work out of a theme is
    # `art_theme(action='remove')`'s. The answer keeps `scope` and
    # `left_theme` (null), so no key an existing reader reads disappears with it.
    done = services.display.not_this_one_again(
        arguments["artwork_id"], wall_id=arguments["wall_id"], scope=NotAgainScope.EVERY_WALL
    )
    return ok(
        scope=str(done.scope),
        artwork_id=done.artwork_id,
        wall=_one_wall_fields(services, done.wall_id),
        left_theme=None if done.left_theme is None else _theme_fields(done.left_theme),
        excluded_at=None if done.exclusion is None else _moment(done.exclusion.excluded_at),
    )


def _kept_off(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    exclusions = services.display.excluded_works()
    return ok(
        exclusions=[
            {"artwork_id": exclusion.artwork_id, "excluded_at": _moment(exclusion.excluded_at)} for exclusion in exclusions
        ],
        count=len(exclusions),
    )


def _allow_again(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    services.display.allow_work(arguments["artwork_id"])
    return ok(
        allowed=arguments["artwork_id"],
        notice=ALLOW_AGAIN_NOTICE,
    )


def _history(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    page = services.catalogue.list_events(
        kinds=arguments.get("kinds") or (),
        wall_id=arguments.get("wall_id"),
        work_id=arguments.get("artwork_id"),
        limit=arguments.get("limit"),
        offset=arguments.get("offset", 0),
    )
    return ok(
        events=[
            {
                "event_id": event.id,
                "kind": str(event.kind),
                "occurred_at": _moment(event.occurred_at),
                "artwork_id": event.work_id,
                "run_id": event.run_id,
                "wall_id": event.wall_id,
                "theme_id": event.theme_id,
                "detail": dict(event.detail or {}),
            }
            for event in page.events
        ],
        total=page.total,
        count=len(page.events),
    )


def _unhang(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    services.display.clear_wall(arguments["wall_id"])
    return ok(
        wall_id=arguments["wall_id"],
        # The contract's own words: nothing is republished, so a result implying
        # the wall had gone blank would be wrong about the thing that matters.
        notice="Nothing is hanging there now. The wall goes on showing what it was showing until a theme is hung.",
    )


def _estimate(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    estimate = services.runner.estimate(arguments.get("run_id"))
    return ok(
        phase=estimate.phase,
        # A string rather than a float: a price rendered through binary floating
        # point is a price that can come back as 0.12699999999999999.
        estimated_cost_usd=str(estimate.cost_usd),
        tier=str(estimate.tier),
        basis=estimate.basis,
        run_id=estimate.run_id,
        notice="Estimating costs nothing. This is the only art_discovery action that does not spend.",
    )


def _start_discovery(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    run = services.runner.start(
        intent_text=arguments["intent"],
        # Provenance, never authorisation: every surface has identical authority,
        # and this records which one asked so that "who wanted forty Dalí
        # candidates" is answerable from the data.
        initiated_by=InitiatedBy.MCP_CLIENT,
    )
    return ok(
        **_run_fields(run, services.spend),
        notice=(
            "The Get is under way; this is a handle, not a result. Call "
            f"art_discovery(action='status', run_id='{run.id}'), which holds until something changes."
        ),
    )


def _run_status(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return _run_view(services.runner.run_status(arguments["run_id"]), services.spend)


def _approve_run(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return _run_view(services.runner.approve(arguments["run_id"]), services.spend)


def _decline_run(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return _run_view(services.runner.decline(arguments["run_id"]), services.spend)


def _cancel_run(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return _run_view(services.runner.cancel(arguments["run_id"]), services.spend)


def _resolve_images(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    run = services.runner.resolve_images(
        candidate_work_ids=arguments["work_ids"],
        initiated_by=InitiatedBy.MCP_CLIENT,
    )
    return ok(
        **_run_fields(run, services.spend),
        notice=(
            "The re-search is under way; this is a handle, not a result. Call "
            f"art_discovery(action='status', run_id='{run.id}'), which holds until something changes. "
            "It costs nothing today; whatever a re-search spends is added to the Get that first proposed these works."
        ),
    )


def _skip(entry: Skipped) -> dict[str, Any]:
    """One item a Get left out, with the work proposed already and what follows it, where there is one."""
    asked = entry.asked
    if asked is None:
        return {"qid": entry.qid, "reason": str(entry.reason)}
    became = {} if asked.artwork_id is None else {"artwork_id": asked.artwork_id}
    return {"qid": entry.qid, "reason": str(entry.reason), "run_id": asked.run_id, "work_id": asked.candidate_work_id, **became}


def _start_get(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # Two calls composed, with no branch on the first's answer: Programming says
    # the theme exists (refusing an unknown one, so nothing starts), and the
    # Library starts the Get.
    theme_id = arguments.get("theme_id")
    destination = None if theme_id is None else services.display.get_listed_theme(theme_id).id
    outcome = services.get.start(
        arguments["qids"],
        initiated_by=InitiatedBy.MCP_CLIENT,
        destination_theme_id=destination,
        keep=arguments.get("keep", False),
    )
    skipped = [_skip(entry) for entry in outcome.skipped]
    if outcome.run is None:
        return ok(
            run_id=None,
            skipped=skipped,
            notice="Every item was skipped, so no Get started; `skipped` says why for each.",
        )
    return ok(
        **_run_fields(outcome.run, services.spend),
        skipped=skipped,
        notice=(
            "The Get is under way; this is a handle, not a result. Call "
            f"art_discovery(action='status', run_id='{outcome.run.id}'), which holds until something changes."
        ),
    )


def _look(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """What every image source holds of a work, as `GET /api/registry/works/{qid}/look` carries it.

    Held until no source is still being asked, so one call usually carries every
    answer, and the best pictures travel as image blocks, the whole within the
    client's minute (`LookService.look_for_a_model`).
    """
    view, inlined = services.look.look_for_a_model(arguments["qid"])
    pictures = _Pictures()
    fields = _look_fields(view, pictures, inlined.previews)
    return with_images(ok(**fields, notice=_look_notice(view, inlined, pictures) or None), pictures.blocks)


def _look_notice(view: LookView, inlined: Inlined, pictures: _Pictures) -> str:
    """Say how the pictures line up with the rows, and why any picture did not come, in a look's own terms.

    Not `_Pictures.notice`, which speaks of a review card's cached copies and its
    `preview_note`; a look's row has neither, and says nothing of its own.
    """
    sentences = [view.note]
    if pictures.blocks:
        sentences.append(
            f"{counted(len(pictures.blocks), 'image')} follow the text, best first; each picture's image_block_index "
            "says which is its own, and a null one means its picture did not come with this answer."
        )
    if inlined.deferred:
        late = len(inlined.deferred)
        sentences.append(
            f"{counted(late, 'picture')} had not arrived from {agree(late, 'its source', 'their sources')} in time to "
            f"send; {agree(late, 'it is', 'they are')} being kept now, so calling action='look' again soon brings "
            f"{agree(late, 'it', 'them')}."
        )
    if inlined.failed:
        sentences.append(
            f"{counted(len(inlined.failed), 'picture')} could not be kept: the source gave nothing that is a picture."
        )
    if len(view.pictures) > INLINED:
        sentences.append(f"Only the best {INLINED} pictures are sent as images; the rest are listed without one.")
    return _joined(*sentences)


def _look_fields(view: LookView, pictures: _Pictures, inlined: Mapping[str, InlinePreview]) -> dict[str, Any]:
    return {
        "qid": view.qid,
        "state": str(view.state),
        "note": view.note,
        "held_artwork_ids": list(view.held),
        "sources": [_look_source_fields(source) for source in view.sources],
        "pictures": [
            _look_picture_fields(picture, pictures.index_of(None if picture.key is None else inlined.get(picture.key)))
            for picture in view.pictures
        ],
    }


def _look_source_fields(source: SourceLook) -> dict[str, Any]:
    return {
        "provider": source.provider,
        "state": str(source.state),
        "found": len(source.pictures),
        "refusals": sorted(str(reason) for reason in source.refusals),
        "answered_at": _moment(source.answered_at),
        "retry_at": _moment(source.retry_at),
    }


def _look_picture_fields(picture: LookPicture, image_block_index: int | None) -> dict[str, Any]:
    judged = picture.judged
    found = judged.found
    return {
        "key": picture.key,
        "provider": found.provider,
        "url": found.url,
        "title": found.title,
        "artist": found.artist,
        "width": found.estimated_width,
        "height": found.estimated_height,
        "fit": _fit_fields(judged.fit),
        "below_minimum": judged.below_minimum,
        "confidence": judged.confidence,
        "rights_status": None if found.rights_status is None else str(found.rights_status),
        "selection_rationale": judged.rationale,
        "shows_picture": picture.shows_picture,
        "image_block_index": image_block_index,
    }


def _fit_fields(fit: Fit) -> dict[str, Any]:
    """A quality verdict in `FitOut`'s names."""
    return {"verdict": str(fit)}


def _list_runs(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    listing = services.runner.list_runs(
        status=arguments.get("status"), kind=arguments.get("kind"), awaiting=bool(arguments.get("awaiting"))
    )
    return ok(
        runs=[_run_summary(run, services.spend) for run in listing.runs],
        # What is left to review: works with an image and no verdict, in all and
        # by listed run, as the HTTP listing carries them.
        awaiting_works=listing.awaiting_works,
        awaiting={run.id: listing.awaiting[run.id] for run in listing.runs if run.id in listing.awaiting},
        count=len(listing.runs),
        total=listing.total,
        truncated=listing.truncated,
        notice=_runs_truncation_notice(listing),
    )


# -- the registry's pages, for an agent ------------------------------------------
#
# The pages a curator browses beside the library: what a few words find, an
# artist, a work and a topic as Wikidata knows them, each row marked with what
# the library holds of it. They had no twins while the only agent was an MCP
# client with the library to read; Ask's agent finds art with them, so each
# carries its route's field names (`test_registry_tools.py` compares them whole).


def _in_review_fields(waiting: InReview | None) -> dict[str, str] | None:
    return None if waiting is None else {"run_id": waiting.run_id, "candidate_work_id": waiting.candidate_work_id}


def _creator_fields(creator: RegistryCreator, held: Mapping[str, str]) -> dict[str, Any]:
    return {"qid": creator.qid, "name": creator.name, "artist_id": held.get(creator.qid)}


def _registry_search(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/registry/search?wide=true`: the results page's lists, which is what an agent searching wants."""
    found = services.registry_search.search(arguments["q"], prefix=False, wide=True)
    return ok(
        state=str(found.state),
        note=found.note,
        artists=[
            {
                "qid": person.qid,
                "name": person.label,
                "born": person.born,
                "died": person.died,
                "artist_id": found.held_artists.get(person.qid),
                "in_review": _in_review_fields(found.waiting_artists.get(person.qid)),
            }
            for person in found.artists
        ],
        works=[
            {
                "qid": work.qid,
                "title": work.title,
                "year": work.year,
                "named": work.named,
                "sitelinks": work.sitelinks,
                "image": work.image,
                "image_doubted": work.image_doubted,
                "creator": None if work.creator is None else _creator_fields(work.creator, found.held_artists),
                "held_artwork_ids": list(found.held_works.get(work.qid, ())),
                "pictured_artwork_id": found.pictured_works.get(work.qid),
                "wanted": work.qid in found.wanted_works,
                "in_review": _in_review_fields(found.waiting_works.get(work.qid)),
            }
            for work in found.works
        ],
    )


def _registry_topics(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/registry/topics?q=`."""
    found = services.topics.named(arguments["q"])
    return ok(
        state=str(found.state),
        note=found.note,
        topics=[
            {
                "qid": topic.qid,
                "label": topic.label,
                "kinds": [kind.value for kind in topic.kinds],
                "description": topic.description,
                "start": topic.start,
                "end": topic.end,
            }
            for topic in found.topics
        ],
    )


def _registry_artist(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/registry/artists/{qid}`, or for a held artist their own `/api/artists/{id}/registry`."""
    held, view = services.artists.works_by_qid(arguments["qid"])
    known = view.known
    return ok(
        state=str(view.state),
        note=view.note,
        qid=None if known is None else known.qid,
        name=None if known is None else known.name,
        born=None if known is None else known.born,
        died=None if known is None else known.died,
        artist_id=held,
        description=None if known is None else known.description,
        movements=[] if known is None else list(known.movements),
        works=[
            {
                "qid": entry.qid,
                "title": entry.title,
                "year": entry.year,
                "sitelinks": entry.sitelinks,
                "image": entry.image,
                "image_doubted": entry.image_doubted,
                "held_artwork_ids": list(view.held.get(entry.qid, ())),
                # The held work the row pictures itself by, or null.
                "pictured_artwork_id": services.catalogue.pictured(view.held.get(entry.qid, ())),
                "wanted": entry.qid in view.wanted,
                "in_review": _in_review_fields(view.waiting.get(entry.qid)),
            }
            for entry in (() if known is None else known.works)
        ],
        works_total=0 if known is None else known.works_total,
        holdings=[] if known is None else [{"qid": h.qid, "name": h.name, "works": h.works} for h in known.holdings],
        candidates=[
            {
                "qid": candidate.person.qid,
                "name": candidate.person.label,
                "born": candidate.person.born,
                "died": candidate.person.died,
                "years_agree": candidate.years_agree,
            }
            for candidate in view.candidates
        ],
        unlinked=[
            {"artist_id": artist.id, "name": artist.name, "born": artist.born, "died": artist.died} for artist in view.unlinked
        ],
    )


def _people_fields(people: Sequence[Any], held: Mapping[str, str]) -> list[dict[str, Any]]:
    """*Similar artists* rows, which a topic's artists share."""
    return [
        {"qid": p.qid, "name": p.name, "born": p.born, "died": p.died, "images": p.images, "artist_id": held.get(p.qid)}
        for p in people
    ]


def _similar_artists(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/registry/artists/{qid}/similar`."""
    view = services.artists.similar(arguments["qid"])
    return ok(state=str(view.state), note=view.note, artists=_people_fields(view.people, view.held))


def _registry_work(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/registry/works/{qid}`."""
    qid = arguments["qid"]
    view = services.registry_works.view(qid)
    known = view.known
    return ok(
        state=str(view.state),
        note=view.note,
        qid=qid,
        title=None if known is None else known.title,
        year=None if known is None else known.year,
        sitelinks=None if known is None else known.sitelinks,
        image=None if known is None else known.image,
        image_doubted=False if known is None else known.image_doubted,
        creators=[] if known is None else [_creator_fields(c, view.artists) for c in known.creators],
        media=[] if known is None else list(known.media),
        holders=[] if known is None else [{"qid": h.qid, "name": h.name, "inventory": h.inventory} for h in known.holders],
        held_artwork_ids=list(view.held),
        wanted=view.wanted,
        asked=None if view.asked is None else {"run_id": view.asked.run_id, "work_id": view.asked.candidate_work_id},
        height_cm=view.height_cm,
        width_cm=view.width_cm,
        image_width=None if view.image_size is None else view.image_size.width,
        image_height=None if view.image_size is None else view.image_size.height,
        fit=None if view.fit is None else _fit_fields(view.fit),
    )


def _registry_topic(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """A Topic page's registry half in one call: `/api/topics/{qid}/registry`, with `/works` and `/artists` inside.

    Three calls composed, as the page makes them, each section keeping its own
    `state`: a head Wikidata answered and works it could not list is an answer
    worth having.
    """
    qid = arguments["qid"]
    head = services.topics.topic(qid)
    works = services.topics.works(qid)
    artists = services.topics.artists(qid)
    known = head.known
    return ok(
        state=str(head.state),
        note=head.note,
        qid=qid,
        label=None if known is None else known.label,
        kinds=[] if known is None else [kind.value for kind in known.kinds],
        description=None if known is None else known.description,
        start=None if known is None else known.start,
        end=None if known is None else known.end,
        works={
            "state": str(works.state),
            "note": works.note,
            "complete": works.complete,
            "works": [
                {
                    "qid": entry.work.qid,
                    "title": entry.work.title,
                    "sitelinks": entry.work.sitelinks,
                    "year": entry.work.year,
                    "image": entry.work.image,
                    "image_doubted": entry.work.image_doubted,
                    "creators": [_creator_fields(c, works.artists) for c in entry.work.creators],
                    "creator_unknown": entry.work.creator_unknown,
                    "state": str(entry.state),
                    "held_artwork_ids": list(entry.held),
                    "pictured_artwork_id": services.catalogue.pictured(entry.held),
                    "wanted": entry.wanted,
                }
                for entry in works.works
            ],
        },
        artists={"state": str(artists.state), "note": artists.note, "artists": _people_fields(artists.people, artists.held)},
    )


def _image_sources(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Every installed source plugin, in `GET /api/sources`' field names (`test_surface_parity.py`)."""
    major, minor = API_VERSION
    sources = services.health.observe_sources()
    return ok(
        interface_version=f"{major}.{minor}",
        sources=[_source_plugin_fields(each) for each in sources],
        count=len(sources),
    )


def _source_plugin_fields(health: SourceHealth) -> dict[str, Any]:
    reading = health.reading
    searches = health.searches
    return {
        "name": reading.name,
        "museum": health.museum,
        "state": reading.state.value,
        "reason": reading.reason,
        "faults": reading.faults,
        "last_fault_at": _moment(reading.last_fault_at),
        "last_fault_age_seconds": health.last_fault_age_seconds,
        "last_fault": reading.last_fault,
        # Since startup: how often it could not be asked, the last time and what
        # it said then, and how often it answered.
        "unasked": reading.unasked,
        "last_unasked_at": _moment(reading.last_unasked_at),
        "last_unasked_age_seconds": health.last_unasked_age_seconds,
        "last_unasked": reading.last_unasked,
        "answered": reading.answered,
        # The search record's counts, which a restart keeps; zero for a plugin
        # never searched, as `GET /api/sources` says it.
        "searched": 0 if searches is None else searches.searched,
        "searches_answered": 0 if searches is None else searches.answered,
        "searches_unasked": 0 if searches is None else searches.unasked,
        "searches_owed": 0 if searches is None else searches.owed,
        "last_search_answered_at": None if searches is None else _moment(searches.last_answered_at),
        # Status's Hit rate (over `searches_answered`) and Median latency.
        "searches_with_images": 0 if searches is None else searches.with_images,
        "searches_median_latency_seconds": None if searches is None else searches.median_latency_seconds,
        "description": health.describe(),
        "distribution": reading.identity.distribution,
        "version": reading.identity.version,
        "api_major": reading.identity.api_major,
        "provides": [part.value for part in reading.identity.provides],
    }


def _spend(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    report = services.runner.spend_report(
        run_id=arguments.get("run_id"),
        year=arguments.get("year"),
        month=arguments.get("month"),
    )
    return ok(
        scope=report.scope,
        cost_usd=str(report.cost_usd),
        run_id=report.run_id,
        # What this run alone was billed, beside what asking cost altogether. A
        # run billed little whose re-searches cost ten times more is a fact worth
        # being able to see rather than one totalled away.
        run_direct_cost_usd=None if report.run_direct_usd is None else str(report.run_direct_usd),
        year=report.year,
        month=report.month,
        # Calls sent that never said what they cost: with any, cost_usd is a
        # floor, and the summary says "at least".
        unknown_cost_calls=report.unknown_cost_calls,
        summary=report.summary,
    )


def _spend_history(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/spend`: the months of spending, in `SpendHistoryOut`'s names (`test_surface_parity.py`)."""
    return ok(**_spend_history_fields(spend_history.read(services.spend, services.discovery)))


def _spend_history_fields(history: spend_history.SpendHistory) -> dict[str, Any]:
    return {
        "months": [
            {
                "year": month.year,
                "month": month.month,
                **_spend_total_fields(month.total),
                "categories": [
                    {"category": str(each.category), "calls": each.calls, **_spend_total_fields(each.total)}
                    for each in month.categories
                ],
                "gets": [
                    {
                        "run_id": each.run.id,
                        "kind": str(each.run.kind),
                        "intent": each.run.intent_text,
                        "watch_id": each.run.watch_id,
                        "started_at": _moment(each.run.started_at),
                        "calls": each.calls,
                        **_spend_total_fields(each.total),
                    }
                    for each in month.gets
                ],
                "unknown_calls": [
                    {
                        "spend_id": call.spend_id,
                        "category": str(call.category),
                        "occurred_at": _moment(call.occurred_at),
                        "model_id": call.model_id,
                        "run_id": call.run_id,
                    }
                    for call in month.unknown_calls
                ],
            }
            for month in history.months
        ],
        "older_months": history.older_months,
    }


def _spend_total_fields(total: SpendTotal) -> dict[str, Any]:
    """A total as every spend row says it: the figure, the calls whose cost is unknown, and the server's words."""
    return {"cost_usd": str(total.cost_usd), "unknown_cost_calls": total.unknown_calls, "summary": total.words}


def _list_candidate_works(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    page = services.review.list_works(
        arguments["run_id"],
        limit=arguments.get("limit"),
        offset=arguments.get("offset", 0),
    )
    pictures = _Pictures()
    works = [_candidate_summary(entry, pictures) for entry in page.entries]
    return with_images(
        ok(
            run_id=page.run.id,
            run_status=str(page.run.status),
            works=works,
            count=len(works),
            total=page.total,
            # Echoed so a page describes its own place in the set, exactly as the
            # catalogue's listing does: a caller told to page needs to know which
            # offset produced this one.
            limit=page.limit,
            offset=page.offset,
            truncated=page.truncated,
            notice=_joined(pictures.notice(), _review_truncation_notice(page)),
        ),
        pictures.blocks,
    )


def _get_candidate_work(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    pictures = _Pictures()
    described = _candidate_detail(services.review.get_work(arguments["work_id"]), pictures)
    # No `run_id` beside the work: the work carries `discovery_run_id`, and one
    # fact under two names in one payload is a fact that can be read twice and
    # believed once.
    return with_images(ok(work=described, notice=pictures.notice()), pictures.blocks)


def _list_candidate_images(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    listing = services.review.list_images(arguments["work_id"])
    pictures = _Pictures()
    instances = [_instance_fields(instance, pictures) for instance in listing.instances]
    return with_images(
        ok(
            work_id=listing.work.id,
            title=listing.work.proposed_title,
            images=instances,
            count=len(instances),
            held=listing.held,
            truncated=listing.truncated,
            notice=_joined(
                pictures.notice(),
                _no_instances_notice(instances),
                _nothing_choosable_notice(listing),
                _instances_truncation_notice(listing),
            ),
        ),
        pictures.blocks,
    )


def _set_canonical(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    chosen = services.discovery.select_image(arguments["image_id"], rationale=arguments.get("rationale"))
    # **No `is_on_offer`.** It was here, and it could only ever be `true`:
    # `select_image` either makes this instance the one on offer or raises, and a
    # raise returns no payload at all. A field with one reachable value restates
    # the envelope's own `success`, and its only possible defence would be a test
    # written to defend it — which is the reason `InstanceListing` dropped its
    # `run_id` rather than pinning it. Which scan is on offer is a question
    # `list_images` answers per row, where it has two answers.
    return ok(
        image_id=chosen.id,
        work_id=chosen.candidate_work_id,
        url=chosen.url,
        selection_rationale=chosen.selection_rationale,
    )


def _set_verdict(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    outcome = services.review.set_verdict(
        arguments["work_id"],
        arguments["verdict"],
        reason=arguments.get("reason"),
    )
    work = outcome.work
    return ok(
        work_id=work.id,
        title=work.proposed_title,
        verdict=str(work.verdict),
        # None on a rejection, and the id of the minted work on an acceptance.
        # It is the handle every catalogue action takes, so an acceptance hands
        # back the thing a caller's next call needs rather than making them go
        # looking for the work they just created.
        artwork_id=work.artwork_id,
        decided_at=_moment(work.decided_at),
        # Both reported on every acceptance, empty included. A key present only
        # when an artist was minted would teach a caller to read its absence as
        # "nothing happened", which is the silence this pair exists to break —
        # the same rule `not_on_the_wall` follows on the display surface.
        #
        # **Uncapped, and what bounds it is worth naming rather than assuming.**
        # `possible_duplicate_artists` holds artists already in the catalogue that
        # plausibly name the painter just minted, which `attribution` derives by
        # shared name tokens — so it is bounded by how many *held* painters share
        # a name with one new one, in a catalogue sized by a single wall. Two is a
        # lot. A cap here would truncate the one thing this field exists to make
        # visible, and the bound is a property of the data rather than of a limit
        # anybody chose.
        minted_artist=None if outcome.minted_artist is None else _artist_fields(outcome.minted_artist),
        possible_duplicate_artists=[_artist_fields(artist) for artist in outcome.duplicate_candidates],
        notice=_verdict_notice(outcome),
    )


def _reject_image(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    work = services.discovery.reject_image(arguments["image_id"])
    # Which sentence follows depends on the work's verdict, which this call may or
    # may not have changed: only the scan on offer makes a work wanted. Read from
    # the work returned, so the notice cannot claim a wish the store does not hold.
    then = (
        _nothing_searching(work)
        if work.verdict is Verdict.WANTED
        else "It was an alternate, so the scan on offer stands and the work's verdict is unchanged."
    )
    return ok(
        image_id=arguments["image_id"],
        work_id=work.id,
        title=work.proposed_title,
        verdict=str(work.verdict),
        notice=f"The scan is turned down and cannot be offered for this work again. {then}",
    )


def _want(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    work = services.discovery.want(arguments["work_id"], turning_down=arguments.get("turning_down"))
    return ok(
        work_id=work.id,
        title=work.proposed_title,
        verdict=str(work.verdict),
        notice=_nothing_searching(work),
    )


def _nothing_searching(work: CandidateWork) -> str:
    """The next move for a wanted work, said at the moment it became one.

    In the payload rather than only in the tool's tips: a caller arrives having
    decided they want a scan they do not hold, and the one thing that finds one is a
    different tool. Naming it here is what keeps wanting from reading as a request
    that something will act on.
    """
    return (
        "The work is wanted. Nothing is searching for a scan: art_discovery(action='resolve_images', "
        f"work_ids=['{work.id}']) is what looks, and it costs nothing today. Gather every work you mean to "
        "re-search, then ask once."
    )


def _list_wanted(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    # No image blocks: the listing is uncapped, and a picture per row would leave
    # its size unbounded. `list_works` is capped and so may carry them.
    works = [_wanted_fields(view) for view in services.review.list_wanted(pictures=False)]
    notice = (
        "No image blocks come with this listing. art_review(action='get_work', work_id=...) returns a work's picture."
        if any(entry["shown"] is not None for entry in works)
        else None
    )
    return ok(works=works, count=len(works), notice=notice)


def _sighting_hosts(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    hosts = [{"host": entry.host, "works": entry.works} for entry in services.sightings.hosts()]
    claimed = [{"host": entry.host, "plugin": entry.plugin, "works": entry.works} for entry in services.sightings.claimed_short()]
    return ok(hosts=hosts, claimed=claimed, count=len(hosts))


def _wikidata_matches(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    found = services.wikidata_match.matches(arguments["work_id"])
    return ok(
        work_id=found.work.id,
        title=found.work.proposed_title,
        state=str(found.state),
        note=found.note,
        matches=[_match_fields(entry) for entry in found.matches],
    )


def _match_fields(entry: WorkMatch) -> dict[str, Any]:
    """One registry item for a wanted work, named as `WorkMatchOut` names it (`test_surface_parity.py`)."""
    match = entry.match
    return {
        "qid": str(match.qid),
        "title": str(match.title),
        "creator": None if match.creator is None else str(match.creator.name),
        "sitelinks": match.sitelinks,
        "has_image": match.image is not None,
        "by_proposed_artist": entry.by_proposed_artist,
    }


def _set_wikidata_item(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    work = services.wikidata_match.pick(arguments["work_id"], arguments["qid"])
    return ok(work=_work_summary(work), wikidata_qid=work.wikidata_qid)


def _wanted_fields(view: WantedView) -> dict[str, Any]:
    """One wanted work, named as `WantedWorkOut` names it (`test_surface_parity.py`)."""
    entry = view.wanted
    return {
        "work_id": entry.work.id,
        "title": entry.work.proposed_title,
        "artist": entry.work.proposed_artist,
        "run_id": entry.work.discovery_run_id,
        "wikidata_qid": entry.work.wikidata_qid,
        "scans_turned_down": entry.scans_turned_down,
        # Read with `pictures=False`, so no row has a block to index.
        "shown": None if view.shown is None else _shown_fields(view.shown, _Pictures()),
    }


def _verdict_notice(outcome: VerdictOutcome) -> str | None:
    """Say what acceptance did that the work's own fields do not show.

    Only the artist. Minting one is the single part of a promotion a curator can
    neither see in the accepted work nor undo from it — a duplicate row looks
    exactly like a painter newly encountered — so it is said in words at the
    moment it happens, where a field on a payload nobody re-reads would not
    reach them.
    """
    minted = outcome.minted_artist
    # Both conditions rather than the one that carries the message. Near-misses
    # are reported only alongside a mint, so `minted is None` here is currently
    # unreachable — but the sentence names the minted row, and deriving that it
    # exists from a *different* field being non-empty is how a payload comes to
    # say `None` where a name belongs the day the service reports near-misses
    # for anything else.
    if minted is None or not outcome.duplicate_candidates:
        return None
    names = ", ".join(repr(artist.name) for artist in outcome.duplicate_candidates)
    return (
        f"A new artist {minted.name!r} was recorded, and the Library already holds {names}. They may be "
        "the same painter under different spellings; matching is exact, because a wrong merge puts another "
        "painter's name on a label and leaves no trace. Both rows stand until someone decides."
    )


#: Which of the health panel's readings `art_display(action='status')` carries.
#: The action is built from the same single `HealthService.observe()` call
#: `GET /api/health` is, and `test_surface_parity.py` compares these two names
#: against every field of `HealthReading`, so a signal added to the panel has to
#: be placed here or in `_STATUS_LEAVES` with a reason.
_STATUS_CARRIES: Final[frozenset[str]] = frozenset({"walls", "pictures", "players", "failed_fetches", "heresay"})

#: The panel's readings this action leaves out, and why.
_STATUS_LEAVES: Final[Mapping[str, str]] = {
    "backup": "the Library's backup is the operator's to watch on Status, not a question a model is asked",
    "sources": "art_discovery(action='source_plugins') answers it, in GET /api/sources' names",
    "watches": "art_watches(action='list') carries each Watch's overdue flag and sentence, which is where a model reads them",
    "feeds_over_bound": "each such wall is a `feed` entry of `troubles`, as on GET /api/health, which has no field of it",
    "read_at": "the instant the reading was gathered at, which each trouble's age is counted to: not a signal of its own",
}


def _wall_status(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Every wall's heartbeat, and one sentence across them, and the picture store's size.

    **All the walls rather than one**, and without a `wall_id` to narrow it. The
    question this action is asked is "is anything wrong", and an action that
    answered it about one room would let a model report a healthy installation
    having looked at the room that was fine.

    **One reading, the health panel's own** (`HealthService.observe`), so the
    walls and the store are read at one instant and no signal can reach the
    panel's surface by a path this one does not share.
    """
    reading = services.health.observe()
    seen = reading.walls
    waiting = walls_waiting(seen, reading.players)
    return ok(
        # The reading's own sentence, the same one the browser panel states.
        observation=reading.describe(),
        walls=[
            {
                "wall_id": each.wall.id,
                "wall_name": each.wall.name,
                "observation": each.heartbeat.describe(),
                # Whether the wall's Player has reported for it.
                "has_reported": not each.heartbeat.absent,
                "reported_at": _moment(each.heartbeat.reported_at),
                "age_seconds": each.heartbeat.age_seconds,
                "problem": each.heartbeat.problem,
                "reported": each.heartbeat.contents,
                # The wall's display state, as `art_display(action='walls')` and
                # `GET /api/health` state it.
                "display_state": _display_state_fields(each.state),
                # Whom the wall waits for while its Player is set up, or None, in
                # `GET /api/health`'s names.
                "waiting_for": _wall_wait_fields(waiting.get(each.wall.id)),
            }
            for each in seen
        ],
        count=len(seen),
        # A store with no ceiling is watched, not bounded, and "is anything
        # wrong" includes a disk refusing it.
        pictures=_pictures_fields(reading.pictures),
        # What waits to be told to Heresay, and whether sending is on.
        heresay=None if reading.heresay is None else _heresay_fields(reading.heresay),
        # Each Player's state, the queue's failed
        # fetches (null when it holds none), and the two lists the masthead is
        # made of, each the reading's own: what needs attention, and the steps
        # of setting up not yet taken, which are never a fault.
        players=[_player_health_fields(view) for view in reading.players],
        failed_fetches=None if reading.failed_fetches is None else _failed_fetches_fields(reading.failed_fetches),
        troubles=[_trouble_fields(trouble) for trouble in reading.troubles()],
        setup_steps=[_setup_step_fields(step) for step in reading.setup_steps()],
    )


def _about(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """The server's version, build and uptime, in `GET /api/system/about`'s names (`test_system_reads.py`)."""
    about = services.system.about()
    return ok(
        version=about.version,
        commit=about.commit,
        started_at=_moment(about.started_at),
        uptime_seconds=about.uptime_seconds,
        python_version=about.python_version,
        manifest_schema=about.manifest_schema,
        plugin_interface=about.plugin_interface,
        art_root=about.art_root,
    )


def _logs(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """The newest log lines, in `GET /api/system/logs`' names; level and limit refuse by name as there."""
    reading = services.system.logs(level=arguments.get("level"), limit=arguments.get("limit"))
    return ok(
        lines=[
            {
                "time": line.time,
                "level": line.level,
                "logger": line.logger,
                "event": line.event,
                "message": line.message,
                "fields": dict(line.fields),
            }
            for line in reading.lines
        ],
        level=reading.level,
        limit=reading.limit,
        held=reading.held,
        capacity=reading.capacity,
        unformatted=reading.unformatted,
    )


def _tasks(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Each background job's last pass and its next, in `GET /api/system/tasks`' names."""
    return ok(
        tasks=[
            {
                "task": reading.task,
                "title": reading.title,
                "schedule": reading.schedule,
                "interval_seconds": reading.interval_seconds,
                "wakes_early": reading.wakes_early,
                "running_since": _moment(reading.running_since),
                "last_started_at": _moment(reading.last_started_at),
                "last_ended_at": _moment(reading.last_ended_at),
                "last_seconds": reading.last_seconds,
                "last_outcome": None if reading.last_outcome is None else str(reading.last_outcome),
                "last_detail": reading.last_detail,
                "next_due_at": _moment(reading.next_due_at),
            }
            for reading in services.system.tasks()
        ]
    )


def _wall_wait_fields(wait: WallWait | None) -> dict[str, Any] | None:
    """The Player a wall waits for, in `WallWaitOut`'s names (`test_surface_parity.py`), or None."""
    if wait is None:
        return None
    return {"client_id": wait.client_id, "name": wait.name, "state": str(wait.state), "words": wait.words}


def _player_health_fields(view: ClientView) -> dict[str, Any]:
    """One Player on the status, in `GET /api/health`'s `players` names (`test_surface_parity.py`)."""
    return {"client_id": view.client.id, "name": view.client.name, "state": _player_state_fields(view.player)}


def _failed_fetches_fields(found: FailedFetches) -> dict[str, Any]:
    """The queue's failed fetches, in `GET /api/health`'s `failed_fetches` names (`test_surface_parity.py`)."""
    return {
        "count": found.count,
        "will_retry": found.will_retry,
        "given_up": found.given_up,
        "newest_failed_at": _moment(found.newest_failed_at),
        "newest_age_seconds": found.newest_age_seconds,
        "age_unknown": found.age_unknown,
        "description": found.describe(),
    }


def _trouble_fields(trouble: Trouble) -> dict[str, Any]:
    return {"about": str(trouble.about), "subject": trouble.subject, "state": trouble.state, "words": trouble.words}


def _setup_step_fields(step: SetupStep) -> dict[str, Any]:
    return {"about": str(step.about), "subject": step.subject, "state": step.state, "words": step.words}


def _pictures_fields(reading: PicturesReading) -> dict[str, Any]:
    """The picture store's reading, in `GET /api/health`'s `pictures` names (`test_surface_parity.py`)."""
    return {
        "pictures_bytes": reading.pictures_bytes,
        "pictures_files": reading.pictures_files,
        "age_seconds": reading.age_seconds,
        "unreadable": reading.unreadable,
        "description": reading.describe(),
    }


def _heresay_fields(reading: HeresayReading) -> dict[str, Any]:
    """Heresay's queue and sender, in `GET /api/health`'s `heresay` names (`test_surface_parity.py`)."""
    return {
        "sending": reading.sending,
        "problem": reading.problem,
        "waiting": reading.waiting,
        "waiting_bytes": reading.waiting_bytes,
        "oldest_age_seconds": reading.oldest_age_seconds,
        "refused": reading.refused,
        "sent": reading.sent,
        "last_sent_at": _moment(reading.last_sent_at),
        "last_sent_age_seconds": reading.last_sent_age_seconds,
        "sent_bytes": reading.sent_bytes,
        "retry_at": _moment(reading.retry_at),
        "retry_in_seconds": reading.retry_in_seconds,
        "unreadable": reading.unreadable,
        "description": reading.describe(),
    }


def _sync(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # The wall alone: the registry refuses a `theme_id` before this runs, because
    # a sync that took one published a theme no wall was recorded as hanging.
    return _built(services, services.display.sync(arguments["wall_id"]))


def _preview(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """What a theme would put on a wall, evaluated and not written.

    `build_manifest` is the read half of `sync` and of `activate`, and the one
    `GET /api/manifest` answers from, so the report is the one a hang would
    return. The only difference is the sentence: a preview says what *would* be
    on the wall.
    """
    build = services.display.build_manifest(arguments["wall_id"], arguments.get("theme_id"))
    return _built(services, build, notice=_preview_notice(build))


def _list_walls(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    now = services.health.observe_walls()
    return ok(walls=[_wall_view_fields(services, view, now) for view in now.views], count=len(now.views))


def _add_wall(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(wall=_wall_fields(services, services.display.add_wall(name=arguments["name"])))


def _rename_wall(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    renamed = services.display.rename_wall(arguments["wall_id"], name=arguments["name"])
    return ok(wall=_wall_fields(services, renamed))


def _delete_wall(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    deleted = services.display.delete_wall(arguments["wall_id"])
    return ok(deleted={"wall_id": deleted.id, "name": deleted.name})


def _set_mat_mode(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    mode = arguments["mode"]
    wall = services.display.set_mat_mode(arguments["wall_id"], None if mode == PLAYERS_OWN_MAT else mode)
    return ok(wall=_wall_fields(services, wall))


def _set_playback(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # `UNSET` for a setting the caller did not name, so choosing one leaves the
    # others. The deployment default and "no limit" are words rather than null,
    # because this surface drops a null argument as though it had not been sent.
    if arguments.get("default_interval") and "rotation_interval_seconds" in arguments:
        raise ServiceError("Give rotation_interval_seconds or default_interval=true, not both.")
    shuffle = arguments.get("shuffle")
    wall = services.display.set_playback(
        arguments["wall_id"],
        rotation_interval_seconds=(
            None if arguments.get("default_interval") else arguments.get("rotation_interval_seconds", UNSET)
        ),
        shuffle=UNSET if shuffle is None else SHUFFLE_CHOICES[shuffle],
        tallest=arguments.get("tallest", UNSET),
        widest=arguments.get("widest", UNSET),
    )
    return ok(wall=_wall_fields(services, wall))


def _set_dark_hours(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    # A word rather than null for "light it all day", for the reason `_set_playback` gives.
    times = {name: arguments.get(name) for name in ("dark_from", "dark_until")}
    if arguments.get("clear"):
        if any(value is not None for value in times.values()):
            raise ServiceError("Give dark_from and dark_until, or clear=true, not both.")
    elif any(value is None for value in times.values()):
        raise ServiceError("Give both dark_from and dark_until as HH:MM, or clear=true to light the wall all day.")
    wall = services.display.set_dark_hours(arguments["wall_id"], dark_from=times["dark_from"], dark_until=times["dark_until"])
    return ok(wall=_wall_fields(services, wall))


def _list_clients(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Every Player, from one reading taken now (`ClientService.read_clients`), as `GET /api/clients` is."""
    reading = services.clients.read_clients()
    return ok(clients=[_client_view_fields(view, reading.survey) for view in reading.views], count=len(reading.views))


def _add_client(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    client = services.clients.add_client(name=arguments["name"])
    return ok(
        client=_client_fields(client),
        notice=(
            f"{client.name} is recorded with no token and no walls. Issue its token with "
            "action='issue_client_token', and assign it walls with action='assign_wall'."
        ),
    )


def _rename_client(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(client=_client_fields(services.clients.rename_client(arguments["client_id"], name=arguments["name"])))


def _remove_client(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    released = services.clients.remove_client(arguments["client_id"])
    survey = services.clients.placements.survey()
    names = ", ".join(repr(wall.name) for wall in released)
    affected = (
        f"{counted(len(released), 'wall')} it showed now {agree(len(released), 'has', 'have')} no client: {names}. "
        "They keep their themes."
        if released
        else "It showed no wall, so no wall is affected."
    )
    return ok(
        client_id=arguments["client_id"],
        # Never omitted when empty, so "no wall was affected" is stated rather
        # than left to be inferred from an absent key.
        released_walls=[_wall_fields(services, wall, survey) for wall in released],
        notice=f"That client is forgotten and its token no longer works. {affected}",
    )


def _issue_client_token(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    issued = services.access.issue(arguments["client_id"])
    return ok(
        client_id=issued.client_id,
        token=issued.token,
        token_issued_at=_moment(issued.issued_at),
        notice=(
            "This is the only time this token is shown; only a verifier of it is kept. It goes in the Player's "
            "settings as CLIENT_TOKEN, beside SERVER_URL, this server's address as that host reaches it. Any "
            "token this client had before no longer works."
        ),
    )


def _assign_wall(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    assignment = services.clients.assign_wall(arguments["wall_id"], client_id=arguments["client_id"], output=arguments["output"])
    return ok(
        wall=_wall_fields(services, assignment.wall),
        client=None if assignment.client is None else _client_fields(assignment.client),
        # The service's own sentence, or None when the client last reported an
        # output by that name and nothing about the assignment needs saying.
        notice=assignment.notice,
    )


def _assign_display(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    assignment = services.clients.assign_display(arguments["wall_id"], display_id=arguments["display_id"])
    return ok(
        wall=_wall_fields(services, assignment.wall),
        # Null when no client reports the display now; the notice then says so.
        client=None if assignment.client is None else _client_fields(assignment.client),
        notice=assignment.notice,
    )


def _unassign_wall(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(wall=_wall_fields(services, services.clients.unassign_wall(arguments["wall_id"])))


def _add_label(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    assignment = services.clients.add_label(arguments["wall_id"], client_id=arguments["client_id"], output=arguments["output"])
    return ok(
        wall=_wall_fields(services, assignment.wall),
        label_id=assignment.label.id,
        client=_client_fields(assignment.client),
        notice=assignment.notice,
    )


def _remove_label(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    services.clients.remove_label(arguments["wall_id"], label_id=arguments["label_id"])
    return ok(wall=_wall_fields(services, services.clients.placement_of(arguments["wall_id"]).wall))


def _client_fields(client: Client) -> dict[str, Any]:
    """One client as a caller sees it, and never its token, which exists only in the answer that issued it.

    Field names match `ClientOut` on the browser surface, for the reason
    `_affinity_fields` gives.
    """
    return {
        "client_id": client.id,
        "name": client.name,
        "created_at": _moment(client.created_at),
        # Null while it has none, and then it is admitted to nothing.
        "token_issued_at": _moment(client.token_issued_at),
    }


def _client_view_fields(view: ClientView, survey: PlacementSurvey) -> dict[str, Any]:
    """A client with what it shows, holds and last reported, as `GET /api/clients` carries it, all from `survey`'s reading."""
    reading = view.heartbeat
    return {
        **_client_fields(view.client),
        "walls": [{"wall_id": shown.wall.id, "name": shown.wall.name, "output": shown.display.output} for shown in view.walls],
        "displays": [_display_fields(display, survey) for display in view.displays],
        "label_outputs": [
            {"label_id": label.id, "output": label.output, "wall_id": label.wall_id} for label in view.label_outputs
        ],
        "faults": [_fault_fields(fault) for fault in view.faults],
        "heartbeat": {
            "reported_at": _moment(reading.reported_at),
            "age_seconds": reading.age_seconds,
            "absent": reading.absent,
            "problem": reading.problem,
            "description": reading.describe(),
            "outputs": [
                {
                    "name": output.name,
                    "kind": output.kind,
                    "connected": output.connected,
                    "screen": None if output.screen is None else list(output.screen),
                    "identity": output.identity,
                }
                for output in reading.outputs
            ],
            "label_outputs": [
                {
                    "name": label.name,
                    "kind": label.kind,
                    "connected": label.connected,
                    "size": None if label.size is None else list(label.size),
                    "problem": label.problem,
                }
                for label in reading.label_outputs
            ],
        },
        # The Player's state and each output's, the service's (`player_state.py`),
        # and its settings page's address when it reported one that passes the
        # contract's pattern; as `GET /api/clients` carries both.
        "state": _player_state_fields(view.player),
        "settings_url": reading.settings_url,
    }


def _player_state_fields(reading: PlayerReading) -> dict[str, Any]:
    """A Player's state, in `PlayerStateOut`'s names (`test_surface_parity.py`)."""
    return {
        "state": str(reading.state),
        "since": _moment(reading.since),
        "outputs": [
            {
                "kind": str(output.kind),
                "name": output.name,
                "state": str(output.state),
                "connected": output.connected,
                "problem": output.problem,
            }
            for output in reading.outputs
        ],
    }


def _list_taste(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    affinities = services.taste.list_affinities(
        kind=arguments.get("kind"),
        sentiment=arguments.get("sentiment"),
        derivation=arguments.get("derivation"),
    )
    return ok(affinities=[_affinity_fields(entry) for entry in affinities], count=len(affinities))


def _brief_taste(services: Services, _: Mapping[str, Any]) -> dict[str, Any]:
    return ok(brief=services.taste.brief())


def _set_taste(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    affinity = services.taste.set_affinity(
        kind=arguments["kind"],
        value=arguments["value"],
        sentiment=arguments["sentiment"],
        open_to_more=arguments["open_to_more"],
        # Defaulted here and not in the service signature's absence, because the
        # tool's own schema names `stated` as the default and a second spelling
        # of that default is a second thing to keep agreeing.
        derivation=arguments.get("derivation", str(AffinityDerivation.STATED)),
        rationale=arguments.get("rationale"),
    )
    return ok(affinity=_affinity_fields(affinity))


def _list_settings(services: Services, _: Mapping[str, Any]) -> dict[str, Any]:
    return ok(settings=[_setting_fields(state) for state in services.settings.describe()])


def _set_setting(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    state = services.settings.set(arguments["key"], arguments["value"], surface=InitiatedBy.MCP_CLIENT)
    return ok(setting=_setting_fields(state))


def _unattended_standing(services: Services, _: Mapping[str, Any]) -> dict[str, Any]:
    return ok(**_unattended_fields(services.unattended.standing()))


def _unattended_fields(standing: Standing) -> dict[str, Any]:
    """Where unattended work stands, in the route's field names (`UnattendedOut`)."""
    return {
        "switched_on": standing.switched_on,
        "allowance_usd": f"{standing.allowance_usd:.2f}",
        "spent_usd": f"{standing.spent_usd:.2f}",
        "remaining_usd": f"{standing.remaining_usd:.2f}",
        "may_start": standing.may_start,
        "refusal": None if standing.refusal is None else str(standing.refusal),
        "sentence": standing.sentence,
        "summary": standing.summary,
    }


def _setting_fields(state: SettingState) -> dict[str, Any]:
    """A setting in the route's field names (`SettingOut`), so the two surfaces read alike."""
    setting = state.setting
    return {
        "key": setting.key,
        "label": setting.label,
        "value": state.value,
        "default": setting.render(setting.default),
        "source": str(state.source),
        "locked": state.locked,
        "environment_variable": setting.environment_variable,
        "description": setting.description,
        "choices": list(setting.choices),
        "kind": str(setting.kind),
        "section": setting.section,
        "updated_at": None if state.updated_at is None else state.updated_at.isoformat(),
        "updated_by": None if state.updated_by is None else str(state.updated_by),
        "set_aside_reason": state.set_aside_reason,
    }


def _list_watches(services: Services, _: Mapping[str, Any]) -> dict[str, Any]:
    return ok(watches=[_watch_fields(services.watches, watch) for watch in services.watches.list()])


def _get_watch(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(watch=_watch_fields(services.watches, services.watches.get(arguments["watch_id"])))


def _create_watch(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    created = services.watches.create(
        intent_text=arguments["intent_text"],
        cadence=arguments.get("cadence", ""),
        monthly_cap_usd=arguments.get("monthly_cap_usd", ""),
        enabled=arguments.get("enabled", True),
        surface=InitiatedBy.MCP_CLIENT,
    )
    return ok(watch=_watch_fields(services.watches, created))


def _update_watch(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    updated = services.watches.update(
        arguments["watch_id"],
        intent_text=arguments.get("intent_text"),
        cadence=arguments.get("cadence"),
        monthly_cap_usd=arguments.get("monthly_cap_usd"),
        enabled=arguments.get("enabled"),
        surface=InitiatedBy.MCP_CLIENT,
    )
    return ok(watch=_watch_fields(services.watches, updated))


def _delete_watch(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    gone = services.watches.delete(arguments["watch_id"], surface=InitiatedBy.MCP_CLIENT)
    return ok(
        watch=_watch_fields(services.watches, gone),
        notice="That Watch is gone and nothing restores it. What it found stays in New arrivals.",
    )


def _watch_fields(service: WatchService, watch: Watch) -> dict[str, Any]:
    """A Watch and where it stands, in the route's field names (`WatchOut`), so the two surfaces read alike."""
    standing = service.standing(watch)
    return {
        "watch_id": watch.id,
        "intent_text": watch.intent_text,
        "enabled": watch.enabled,
        "cadence": watch.cadence,
        "effective_cadence": str(service.cadence_of(watch)),
        "monthly_cap_usd": None if watch.monthly_cap_usd is None else f"{watch.monthly_cap_usd:.2f}",
        "effective_cap_usd": f"{service.effective_cap(watch):.2f}",
        "created_at": watch.created_at.isoformat(),
        "created_by": str(watch.created_by),
        "updated_at": watch.updated_at.isoformat(),
        "updated_by": str(watch.updated_by),
        "last_attempt_at": None if watch.last_attempt_at is None else watch.last_attempt_at.isoformat(),
        "last_run_id": watch.last_run_id,
        "last_run_status": None if standing.last_run_status is None else str(standing.last_run_status),
        "last_refusal": watch.last_refusal,
        "next_due_at": None if standing.next_due_at is None else standing.next_due_at.isoformat(),
        "overdue": standing.overdue,
        "in_flight": standing.in_flight,
        "spent_usd": f"{standing.spent_usd:.2f}",
        "sentence": standing.sentence,
        "summary": standing.summary,
    }


def _delete_taste(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    forgotten = services.taste.delete_affinity(arguments["affinity_id"])
    return ok(
        affinity=_affinity_fields(forgotten),
        notice=(
            "That judgment is gone and nothing restores it. The product now knows nothing about "
            f"{forgotten.value!r} rather than knowing to leave it alone."
        ),
    )


def _affinity_fields(affinity: Affinity) -> dict[str, Any]:
    """One judgment as the tool surface reports it.

    Field names match `AffinityOut` on the browser surface exactly, because the
    two carry the same fact and an agent and a click that call it two things is
    how they come to disagree about the same taste.
    """
    return {
        "affinity_id": affinity.id,
        "kind": str(affinity.kind),
        "value": affinity.value,
        "sentiment": str(affinity.sentiment),
        "open_to_more": affinity.open_to_more,
        "derivation": str(affinity.derivation),
        "rationale": affinity.rationale,
        "artist_id": affinity.artist_id,
        "created_at": affinity.created_at.isoformat(),
        "updated_at": affinity.updated_at.isoformat(),
    }


def _built(services: Services, build: ManifestBuild, *, notice: str | None = None) -> dict[str, Any]:
    """What a manifest build looks like to a caller. Shared by `sync`, `activate` and `preview`.

    One shape for both, because they answer the same question — what is on the
    wall now, and what is not — and two shapes would let a caller learn the
    exclusions from one path and not the other.
    """
    return ok(
        # The wall by name, so a caller reporting back says "in the living room"
        # rather than "on the wall" — a sentence that reads correctly today only
        # because there is one wall is one that silently becomes wrong.
        wall=_wall_fields(services, build.wall),
        theme=_theme_fields(build.theme),
        on_the_wall=[{"artwork_id": entry.work_id, "title": entry.label["title"]} for entry in build.entries],
        # Never omitted when empty: a caller that saw this key only sometimes
        # would learn to read its absence as "everything is fine", which is
        # exactly the silence the exclusion report exists to break.
        # Named for what it holds: every work not on the wall, for any reason.
        # The curator's reasons leave displayable works off, so a name saying
        # "not displayable" would tell an agent those works need repair.
        not_on_the_wall=[
            {
                "artwork_id": exclusion.work_id,
                "title": exclusion.title,
                "reason": str(exclusion.reason),
                "detail": exclusion.detail,
            }
            for exclusion in build.exclusions
        ],
        considered=build.considered,
        rotation={"interval_seconds": build.rotation_interval_seconds, "shuffle": build.shuffle, "arranged": build.arranged},
        notice=_sync_notice(build) if notice is None else notice,
    )


def _show_now(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    shown = services.display.show_work_now(arguments["wall_id"], arguments["artwork_id"])
    return ok(**_republished_fields(arguments["wall_id"], shown))


def _next(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return ok(**_republished_fields(arguments["wall_id"], services.display.step_display(arguments["wall_id"])))


# -- the reads the browser makes, in its routes' field names ----------------------------------


def _list_artists(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/artists`: every artist with a work in circulation, by surname."""
    return ok(artists=[_held_artist_fields(entry) for entry in services.artists.index(arguments.get("q"))])


def _get_artist(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/artists/{artist_id}`: one artist, from the Library alone."""
    return ok(**_held_artist_fields(services.artists.get(arguments["artist_id"])))


def _held_artist_fields(entry: HeldArtist) -> dict[str, Any]:
    """One artist the Library holds, as `HeldArtistOut` carries it."""
    return {"artist": _artist_fields(entry.artist), "held": entry.held, "pictured_artwork_id": entry.pictured}


def _work_mat(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/works/{artwork_id}/mat`: the mat, the presets and what deriving would give, recording nothing."""
    offer = services.preparation.mat_offer(arguments["artwork_id"])
    return ok(
        current=None if offer.current is None else _mat_color_fields(offer.current),
        presets=[{"key": preset.key, "label": preset.label, "hex_rgb": preset.hex_rgb} for preset in offer.presets],
        derived_hex_rgb=offer.derived_hex_rgb,
        candidates_estimate=_candidates_estimate_fields(offer.candidates_estimate),
    )


def _candidates_estimate_fields(estimate: MatCandidatesEstimate) -> dict[str, Any]:
    """What asking for three mat colours would cost, as `MatCandidatesEstimateOut` carries it."""
    return {
        "estimated_cost_usd": str(estimate.cost_usd),
        "tier": estimate.tier.value,
        "basis": estimate.basis,
        "available": estimate.available,
        "note": estimate.note,
    }


def _offer_mat_candidates(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`POST /api/works/{artwork_id}/mat/candidates`: three colours the vision model offers, kept for a pick."""
    offer = services.preparation.offer_mat_candidates(arguments["artwork_id"])
    return ok(
        offer_id=offer.offer_id,
        artwork_id=offer.artwork_id,
        candidates=[
            {"index": index, "hex_rgb": c.hex_rgb, "reason": c.reason, "lifted_from": c.lifted_from}
            for index, c in enumerate(offer.candidates)
        ],
        model_id=offer.model_id,
        cost_usd=str(offer.cost_usd),
        expires_at=offer.expires_at.isoformat(),
    )


def _set_commentary(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`POST /api/works/{artwork_id}/commentary`: the work's own label line, written or cleared."""
    artwork_id = arguments["artwork_id"]
    services.catalogue.set_commentary(artwork_id, arguments.get("commentary"))
    return ok(
        artwork=_full(services.catalogue.get_artwork(artwork_id)),
        notice="Every wall carrying the work is sent its label as it now reads.",
    )


def _mat_color_fields(mat: MatColor) -> dict[str, Any]:
    """One mat colour, as `MatColorOut` carries it."""
    return {
        "hex_rgb": mat.hex_rgb,
        "method": str(mat.method),
        "is_current": mat.is_current,
        "reason": mat.reason,
        "chosen_at": mat.chosen_at.isoformat(),
    }


def _work_placements(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/works/{artwork_id}/placements`: the themes holding a held work, the walls hanging each, its exclusion.

    Two calls composed: the Library says whether the work is held, and
    Programming where it is.
    """
    artwork_id = arguments["artwork_id"]
    services.catalogue.get_artwork(artwork_id)
    placements = services.display.placements_of(artwork_id)
    return ok(
        artwork_id=artwork_id,
        themes=[
            {
                "theme": _theme_fields(placement.theme),
                "hanging_on": [{"wall_id": wall.id, "name": wall.name} for wall in placement.walls],
            }
            for placement in placements.themes
        ],
        excluded_at=None if placements.exclusion is None else placements.exclusion.excluded_at.isoformat(),
    )


def _source_yields(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/sources/yields`: what each installed source plugin has given the Library."""
    return ok(
        sources=[
            {
                "name": each.provider,
                "offered": each.offered,
                "chosen": each.chosen,
                "only_here": each.only_here,
                "median_long_edge": each.median_long_edge,
            }
            for each in services.health.observe_yields()
        ]
    )


def _budget(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/budget`: what is left of this month's budget, read from the provider's key."""
    view = services.budget.view()
    return ok(
        state=str(view.state),
        # Decimal strings, as every amount of money on this surface is.
        remaining_usd=None if view.remaining_usd is None else str(view.remaining_usd),
        budget_usd=None if view.budget_usd is None else str(view.budget_usd),
        spent_usd=None if view.spent_usd is None else str(view.spent_usd),
        note=view.note,
        tiers={"cents_below_usd": str(CENTS_BELOW), "dimes_below_usd": str(DIMES_BELOW)},
    )


def _card_fields(survey: WorkSurvey) -> dict[str, Any]:
    """A held work as its card tells it: enough to say what the picture is without asking for it."""
    return {
        **_summary(survey.detail),
        "medium": survey.detail.artwork.medium,
        "year": survey.year,
        "height_cm": None if survey.size is None else survey.size.height_cm,
        "width_cm": None if survey.size is None else survey.size.width_cm,
        "palette": list(survey.palette),
        "mat": survey.mat_hex,
    }


def _reason_fields(reason: Reason) -> dict[str, Any]:
    return {"kind": str(reason.kind), "value": reason.value}


def _today(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/today`."""
    today = services.today.today()

    def card(work_id: str) -> dict[str, Any]:
        return _card_fields(today.cards[work_id])

    lead, detail, thread, anniversary = today.lead, today.detail, today.thread, today.anniversary
    return ok(
        date=today.date.isoformat(),
        lead=(
            None
            if lead is None
            else {
                "work": card(lead.work_id),
                "why": _reason_fields(lead.why),
                "wall": None if lead.wall is None else {"wall_id": lead.wall.wall_id, "name": lead.wall.name},
            }
        ),
        detail=(
            None
            if detail is None
            else {
                "work": card(detail.work_id),
                "region": {
                    "x": detail.region.x,
                    "y": detail.region.y,
                    "width": detail.region.width,
                    "height": detail.region.height,
                },
            }
        ),
        thread=(
            None
            if thread is None
            else {
                "kind": str(thread.shared.kind),
                "value": thread.shared.value or "",
                "works": [card(work_id) for work_id in thread.work_ids],
            }
        ),
        unseen=[{"work": card(each.work_id), "last_hung_at": _moment(each.last_hung_at)} for each in today.unseen],
        anniversary=(
            None
            if anniversary is None
            else {"years": anniversary.years, "works": [card(work_id) for work_id in anniversary.work_ids]}
        ),
        waiting=today.waiting,
    )


def _offer_fields(offer: Offer) -> dict[str, Any]:
    work = offer.work
    return {
        "qid": work.qid,
        "title": work.title,
        "artist": work.artist,
        "artist_qid": work.artist_qid,
        "year": work.year,
        "image": work.image,
        "state": str(offer.state),
        "in_review": _in_review_fields(offer.in_review),
        "reasons": [_reason_fields(reason) for reason in work.reasons],
        "picture": None if offer.pixels is None else {"width": offer.pixels[0], "height": offer.pixels[1]},
    }


def _finds(services: Services, _arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/today/finds`."""
    view = services.finds.today()
    return ok(
        finds=[_offer_fields(offer) for offer in view.offers],
        state=str(view.state),
        reason=None if view.reason is None else str(view.reason),
    )


def _search_held(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/search`."""
    found = services.held_search.find(arguments["q"], limit=arguments.get("limit"))
    cards = services.survey.survey_works([work.work_id for work in found.works])
    return ok(
        works=[
            {
                "work": _card_fields(card),
                "matched": [{"kind": str(each.kind), "value": each.value} for each in work.matched],
                "named": work.named,
            }
            for card, work in zip(cards, found.works, strict=True)
        ],
        total=found.total,
        by_words=found.by_words,
    )


def _related(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/works/{id}/related`."""
    related = services.related.related(arguments["artwork_id"])
    cards = services.survey.survey_works([found.work_id for found in related])
    return ok(
        related=[
            {"work": _card_fields(card), "reasons": [_reason_fields(reason) for reason in found.reasons]}
            for card, found in zip(cards, related, strict=True)
        ]
    )


def _beyond(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/works/{id}/beyond`, or `GET /api/registry/works/{qid}/beyond` when given a qid."""
    artwork_id, qid = arguments.get("artwork_id"), arguments.get("qid")
    if (artwork_id is None) == (qid is None):
        raise ServiceError("Give artwork_id, for a work the Library holds, or qid, for any work Wikidata knows; not both.")
    view = services.beyond.from_registry(str(qid)) if artwork_id is None else services.beyond.from_held(artwork_id)
    return ok(
        beyond=[_offer_fields(offer) for offer in view.offers],
        state=str(view.state),
        reason=None if view.reason is None else str(view.reason),
        complete=view.complete,
    )


def _life(services: Services, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """`GET /api/works/{id}/life`."""
    life = services.life.life_of(arguments["artwork_id"])
    return ok(
        added_at=_moment(life.added_at),
        first_hung_at=_moment(life.first_hung_at),
        last_hung_at=_moment(life.last_hung_at),
        times_hung=life.times_hung,
        walls=[{"wall_id": wall.wall_id, "name": wall.name, "times": wall.times} for wall in life.walls],
        counted_since=_moment(life.counted_since),
    )


#: Every built action, keyed by tool and action name. A tool absent from here
#: answers `help` and nothing else, which is what its registry record says.
BINDINGS: Final[Mapping[tuple[str, str], Binding]] = {
    ("art_discovery", "estimate"): _estimate,
    ("art_discovery", "start"): _start_discovery,
    ("art_discovery", "status"): _run_status,
    ("art_discovery", "approve"): _approve_run,
    ("art_discovery", "decline"): _decline_run,
    ("art_discovery", "cancel"): _cancel_run,
    ("art_discovery", "resolve_images"): _resolve_images,
    ("art_discovery", "get"): _start_get,
    ("art_discovery", "look"): _look,
    ("art_discovery", "list_runs"): _list_runs,
    ("art_discovery", "spend"): _spend,
    ("art_discovery", "source_plugins"): _image_sources,
    ("art_discovery", "source_yields"): _source_yields,
    ("art_discovery", "budget"): _budget,
    ("art_discovery", "search"): _registry_search,
    ("art_discovery", "find_topics"): _registry_topics,
    ("art_discovery", "artist"): _registry_artist,
    ("art_discovery", "similar_artists"): _similar_artists,
    ("art_discovery", "work"): _registry_work,
    ("art_discovery", "topic"): _registry_topic,
    ("art_review", "list_works"): _list_candidate_works,
    ("art_review", "get_work"): _get_candidate_work,
    ("art_review", "list_images"): _list_candidate_images,
    ("art_review", "set_canonical"): _set_canonical,
    ("art_review", "set_verdict"): _set_verdict,
    ("art_review", "wikidata_matches"): _wikidata_matches,
    ("art_review", "set_wikidata_item"): _set_wikidata_item,
    ("art_review", "reject_image"): _reject_image,
    ("art_review", "want"): _want,
    ("art_review", "list_wanted"): _list_wanted,
    ("art_review", "sighting_hosts"): _sighting_hosts,
    ("art_catalogue", "list"): _list_artworks,
    ("art_catalogue", "get"): _get_artwork,
    ("art_catalogue", "sources"): _list_sources,
    ("art_catalogue", "archive"): _archive_artwork,
    ("art_catalogue", "restore"): _restore_artwork,
    ("art_catalogue", "retry_acquisition"): _retry_acquisition,
    ("art_scans", "small"): _hanging_small,
    ("art_scans", "status"): _scans_status,
    ("art_scans", "look"): _look_for_scans,
    ("art_scans", "take"): _take_scan,
    ("art_scans", "go_back"): _go_back_to_earlier,
    ("art_catalogue", "queue"): _queue,
    ("art_catalogue", "failures"): _failures,
    ("art_catalogue", "retry_failures"): _retry_failures,
    ("art_catalogue", "set_mat_color"): _set_mat_color,
    ("art_catalogue", "set_work_qid"): _set_work_qid,
    ("art_catalogue", "set_artist_qid"): _set_artist_qid,
    ("art_catalogue", "regenerate"): _regenerate,
    ("art_catalogue", "topics"): _list_topics,
    ("art_catalogue", "topic"): _get_topic,
    ("art_catalogue", "history"): _history,
    ("art_catalogue", "artists"): _list_artists,
    ("art_catalogue", "artist"): _get_artist,
    ("art_catalogue", "mat"): _work_mat,
    ("art_catalogue", "set_commentary"): _set_commentary,
    ("art_catalogue", "mat_candidates"): _offer_mat_candidates,
    ("art_theme", "list"): _list_themes,
    ("art_theme", "get"): _get_theme,
    ("art_theme", "propose"): _propose_arrangement,
    ("art_theme", "create"): _create_theme,
    ("art_theme", "update"): _update_theme,
    ("art_theme", "delete"): _delete_theme,
    ("art_theme", "make_default"): _make_default_theme,
    ("art_theme", "add"): _add_to_theme,
    ("art_theme", "remove"): _remove_from_theme,
    ("art_theme", "reorder"): _reorder_in_theme,
    ("art_theme", "placements"): _work_placements,
    ("art_display", "activate"): _activate_theme,
    ("art_display", "hang_selection"): _hang_selection,
    ("art_display", "not_again"): _not_again,
    ("art_display", "kept_off"): _kept_off,
    ("art_display", "allow_again"): _allow_again,
    ("art_display", "unhang"): _unhang,
    ("art_display", "scenes"): _scenes,
    ("art_display", "draft_scene"): _draft_scene,
    ("art_display", "pin_scene"): _pin_scene,
    ("art_display", "unpin_scene"): _unpin_scene,
    ("art_display", "discard_scene"): _discard_scene,
    ("art_display", "apply_scene"): _apply_scene,
    ("art_display", "release_scene"): _release_scene,
    ("art_display", "walls"): _list_walls,
    ("art_display", "add_wall"): _add_wall,
    ("art_display", "rename_wall"): _rename_wall,
    ("art_display", "delete_wall"): _delete_wall,
    ("art_display", "set_mat_mode"): _set_mat_mode,
    ("art_display", "set_playback"): _set_playback,
    ("art_display", "set_dark_hours"): _set_dark_hours,
    ("art_display", "status"): _wall_status,
    ("art_display", "about"): _about,
    ("art_display", "logs"): _logs,
    ("art_display", "tasks"): _tasks,
    ("art_display", "preview"): _preview,
    ("art_display", "sync"): _sync,
    ("art_display", "show_now"): _show_now,
    ("art_display", "next"): _next,
    ("art_players", "clients"): _list_clients,
    ("art_players", "add_client"): _add_client,
    ("art_players", "rename_client"): _rename_client,
    ("art_players", "remove_client"): _remove_client,
    ("art_players", "issue_client_token"): _issue_client_token,
    ("art_players", "assign_wall"): _assign_wall,
    ("art_players", "unassign_wall"): _unassign_wall,
    ("art_players", "assign_display"): _assign_display,
    ("art_players", "add_label"): _add_label,
    ("art_players", "remove_label"): _remove_label,
    ("art_taste", "list"): _list_taste,
    ("art_taste", "brief"): _brief_taste,
    ("art_taste", "set"): _set_taste,
    ("art_taste", "delete"): _delete_taste,
    ("art_settings", "list"): _list_settings,
    ("art_settings", "set"): _set_setting,
    ("art_settings", "unattended"): _unattended_standing,
    ("art_watches", "list"): _list_watches,
    ("art_watches", "get"): _get_watch,
    ("art_watches", "create"): _create_watch,
    ("art_watches", "update"): _update_watch,
    ("art_watches", "delete"): _delete_watch,
    ("art_spend", "history"): _spend_history,
    ("art_wander", "today"): _today,
    ("art_wander", "finds"): _finds,
    ("art_wander", "search"): _search_held,
    ("art_wander", "related"): _related,
    ("art_wander", "beyond"): _beyond,
    ("art_wander", "life"): _life,
}


def _check_bindings_match_registry() -> None:
    """Refuse a surface whose declarations and wiring disagree.

    Availability is otherwise reconstructed from three separate signals — the
    record's `unavailable_note`, the actions it declares, and the keys here —
    and nothing reconciles them. Both halves of a disagreement are silent in
    their own way: an action declared with no binding reaches a runtime branch
    that reports a defect to the caller, and a binding for an undeclared action
    is dead code that reads as a working feature. Checked at import, where the
    registry's other structural defects already fail, because the alternative
    is a client discovering it.
    """
    declared = {(tool.name, name) for tool in TOOLS for name in tool.action_names if name != HELP_ACTION}
    bound = set(BINDINGS)

    if unbound := sorted(declared - bound):
        raise RegistryError(f"Declared but not bound: {unbound}. Every non-help action needs a binding.")
    if unknown := sorted(bound - declared):
        raise RegistryError(f"Bound but not declared: {unknown}. Every binding needs a registry action.")


_check_bindings_match_registry()


def _truncation_notice(listing: ArtworkListing) -> str | None:
    """Say what was left out, or say nothing.

    A silently short list is indistinguishable from a complete one, which is
    how a caller concludes the catalogue holds twenty works when it holds
    eighty-four.
    """
    if not listing.truncated:
        return None
    # The limit is named rather than merely referred to: "raise limit" is advice a
    # caller cannot act on without knowing what it currently is, and a caller who
    # passed none is looking at a default it never chose. At the ceiling the advice
    # changes, because telling someone to raise a number that is already the
    # maximum sends them to a refusal — `offset` is the move there, and it is on
    # the same action.
    #
    # The position is reported rather than only the count, for the same reason: a
    # message that steers a caller to `offset` and then reads identically at every
    # offset gives them no way to see that paging moved.
    first = listing.offset + 1
    last = listing.offset + len(listing.entries)
    remedy = "page with offset" if listing.limit >= MAX_LIST_LIMIT else "raise limit or page with offset"
    ceiling = ", the maximum" if listing.limit >= MAX_LIST_LIMIT else ""
    return (
        f"showing {first}-{last} of {listing.total} at limit {listing.limit}{ceiling}; "
        f"{remedy}, or narrow with status to see the rest"
    )


def _summary(entry: ArtworkDetail) -> dict[str, Any]:
    """The fields needed to choose a work. `get` returns the rest."""
    return {
        "artwork_id": entry.artwork.id,
        "title": entry.artwork.title,
        "artist": None if entry.artist is None else entry.artist.name,
        "date_created": entry.artwork.date_created,
        "status": str(entry.artwork.status),
    }


def _full(entry: ArtworkDetail) -> dict[str, Any]:
    return {
        **_artwork_fields(entry.artwork),
        "artist": None if entry.artist is None else _artist_fields(entry.artist),
    }


def _source_fields(source: Source) -> dict[str, Any]:
    """A source as the surface reports it.

    The same fields `GET /api/works/{id}` returns, off the same service read, so
    the two surfaces cannot describe a work's provenance differently.
    """
    return {
        "source_id": source.id,
        "url": source.url,
        "provider": source.provider,
        "source_class": str(source.source_class),
        "acquisition_method": str(source.acquisition_method),
        "rights_status": str(source.rights_status),
        "is_primary": source.is_primary,
        "confidence": source.confidence,
        "selection_rationale": source.selection_rationale,
        "last_fetch_status": None if source.last_fetch_status is None else str(source.last_fetch_status),
        "last_fetched_at": _moment(source.last_fetched_at),
    }


def _artwork_fields(artwork: Artwork) -> dict[str, Any]:
    return {
        "artwork_id": artwork.id,
        "title": artwork.title,
        # Free text, exactly as the source gave it: "1931", "c. 1650",
        # "1888-89". Normalising it would erase the difference between a known
        # year and an estimated one.
        "date_created": artwork.date_created,
        "medium": artwork.medium,
        "dimensions": artwork.dimensions,
        "description": artwork.description,
        # The line written for a wall label. Distinct from `description`, which
        # is the holding institution's paragraph — an agent asked to write one
        # must not read the other back and think it is done.
        "commentary": artwork.commentary,
        # Provenance and source quality. It gates nothing.
        "rights": artwork.rights,
        "status": str(artwork.status),
        "accepted_at": _moment(artwork.accepted_at),
        "created_at": _moment(artwork.created_at),
        # The Wikidata item, as the bare QID, and who set it: `matched` (by the
        # holding museum's identifier, never a title) or `curator`.
        "wikidata_qid": artwork.wikidata_qid,
        "wikidata_qid_set_by": None if artwork.wikidata_qid_set_by is None else str(artwork.wikidata_qid_set_by),
        # Whose words the description is, to credit wherever it is repeated.
        "description_credit": None if artwork.description_credit is None else asdict(artwork.description_credit),
    }


def _artist_fields(artist: Artist) -> dict[str, Any]:
    return {
        "artist_id": artist.id,
        "name": artist.name,
        "nationality": artist.nationality,
        "born": artist.born,
        "died": artist.died,
        "lifespan_text": artist.lifespan_text,
        "biography": artist.biography,
        # Which part of the name is the family name — the part the e-paper label
        # leads with. Null where nobody has said, and on a record that is not a
        # person at all.
        "family_name": artist.family_name,
        "given_name": artist.given_name,
        # The short nationality the label sets where the recorded one is prose
        # rather than a demonym. Null means `nationality` is what reaches the
        # panel, which is the ordinary case.
        "display_nationality": artist.display_nationality,
        "wikidata_qid": artist.wikidata_qid,
        "wikidata_qid_set_by": None if artist.wikidata_qid_set_by is None else str(artist.wikidata_qid_set_by),
    }


def _moment(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _theme_fields(theme: Theme) -> dict[str, Any]:
    return {
        "theme_id": theme.id,
        "name": theme.name,
        "description": theme.description,
        "created_at": _moment(theme.created_at),
        "is_default": theme.is_default,
        "hidden": theme.hidden,
        "cover_work_id": theme.cover_work_id,
        "arranged_by": None if theme.arranged_by is None else theme.arranged_by.value,
        "holds_all": theme.holds_all,
    }


def _wall_fields(
    services: Services, wall: Wall, survey: PlacementSurvey | None = None, sizes: SizeJudgement | None = None
) -> dict[str, Any]:
    """One wall as a caller sees it: a place and a name, the display it is on and its labels.

    Field names match `WallOut` on the browser surface. `survey` is who shows
    what, read once for an answer naming several walls and taken here for one;
    `sizes` is the wall's size judgement from the same reading, judged here
    when none is given.
    """
    survey = services.clients.placements.survey() if survey is None else survey
    placement = survey.placement_of(wall)
    return {
        "wall_id": wall.id,
        "name": wall.name,
        "created_at": _moment(wall.created_at),
        # The display's client and the name of its output, or None for both while
        # it has none — an ordinary state, stated rather than omitted. Whether that
        # client shows the wall now is the display's fault being None.
        "client_id": None if placement.client is None else placement.client.id,
        "output": placement.output,
        "display_id": wall.display_id,
        "mat_mode": wall.mat_mode,
        # Null means "the deployment default" rather than "unset", so each is
        # reported as it is stored rather than resolved to a value that would
        # read as a choice the curator made.
        "rotation_interval_seconds": wall.rotation_interval_seconds,
        "shuffle": wall.shuffle,
        # Each bound spoken as `W:H`, None for no limit on that side.
        "tallest": None if wall.min_aspect_ratio is None else shape.spoken(wall.min_aspect_ratio),
        "widest": None if wall.max_aspect_ratio is None else shape.spoken(wall.max_aspect_ratio),
        "shapes": shape.described(wall.min_aspect_ratio, wall.max_aspect_ratio) or None,
        **_size_fields(services.display.judge_sizes_of(wall) if sizes is None else sizes),
        "dark_hours": _dark_hours_fields(services, wall),
        "display": None if placement.display is None else _display_fields(placement.display, survey),
        "labels": [
            {
                "label_id": label.id,
                "client_id": label.client_id,
                "client_name": survey.clients[label.client_id].name if label.client_id in survey.clients else "",
                "output": label.output,
            }
            for label in placement.labels
        ],
    }


def _size_fields(judgement: SizeJudgement) -> dict[str, Any]:
    """A wall's size judgement, as `WallOut` carries it."""
    return {
        "too_small": sorted(judgement.too_small),
        "sizes_judged_against": (
            None
            if judgement.screen is None
            else {
                "width_px": judgement.screen[0],
                "height_px": judgement.screen[1],
                "shape": shape.spoken(judgement.screen[0] / judgement.screen[1]),
            }
        ),
        "sizes_unjudged": None if judgement.unjudged is None else judgement.unjudged.value,
    }


def _display_fields(display: Display, survey: PlacementSurvey) -> dict[str, Any]:
    """One display, as `DisplayOut` carries it."""
    fault = survey.faults.get(display.identity)
    wall = next((wall for wall in survey.walls if wall.display_id == display.id), None)
    return {
        "display_id": display.id,
        "identity": display.identity,
        "kind": display.kind,
        "client_id": display.client_id,
        "output": display.output,
        "first_seen": _moment(display.first_seen),
        "wall_id": None if wall is None else wall.id,
        "fault": None if fault is None else _fault_fields(fault),
    }


def _fault_fields(fault: DisplayFault) -> dict[str, Any]:
    """Two or more clients reporting one display, as `DisplayFaultOut` carries it."""
    return {
        "identity": fault.identity,
        "clients": [{"client_id": client.id, "name": client.name} for client in fault.clients],
        "display_id": None if fault.display is None else fault.display.id,
        "wall_id": None if fault.wall is None else fault.wall.id,
        "description": fault.describe(),
    }


def _one_wall_fields(services: Services, wall_id: str) -> dict[str, Any]:
    """One wall's fields, from a reading of it taken now: after the act that answers with it has written."""
    now = services.health.observe_walls(wall_id)
    [view] = now.views
    return _wall_view_fields(services, view, now)


def _slot_fields(slot: Slot) -> dict[str, Any]:
    return {"artwork_id": slot.work_id, "starts_at": _moment(slot.start)}


def _wall_view_fields(services: Services, view: WallView, now: WallsNow) -> dict[str, Any]:
    """One wall, what hangs on it, and whether its Player reads the feed, every part from `now`.

    `now` is `HealthService.observe_walls()`, the one reading `view` was built from, as
    `GET /api/walls`' is (`http/routes/walls.py` `_wall` says why).
    """
    return {
        **_wall_fields(services, view.wall, now.survey),
        # Never omitted when nothing hangs: a key a caller saw only sometimes
        # would be read as "there is always something", and an empty wall is an
        # ordinary state this surface has to be able to state.
        "hanging": None if view.hanging is None else _theme_fields(view.hanging),
        "display_state": _display_state_fields(view.display_state),
        "reads_feed": view.reads_feed,
        "feed_notice": feed_notice(reads_feed=view.reads_feed),
        # The work it showed last, whatever its screen does now, then what its
        # schedule has up now and puts up next; in `GET /api/walls`' shape.
        "last_shown": None if view.last_shown is None else _last_shown_fields(view.last_shown),
        "scheduled": None if view.scheduled is None else _slot_fields(view.scheduled),
        "upcoming": [_slot_fields(slot) for slot in view.upcoming],
        # Whom the wall waits for while its Player is set up, as `GET /api/walls` says it.
        "waiting_for": _wall_wait_fields(now.waiting.get(view.wall.id)),
        # Why its last report cannot be read, from the read its state is; null when it can.
        "report_problem": now.report_problems.get(view.wall.id),
        # When it is lit again, while its feed has it dark by schedule now; null otherwise.
        "dark_by_schedule_until": None if view.dark_until is None else _moment(view.dark_until),
    }


def _dark_hours_fields(services: Services, wall: Wall) -> dict[str, Any] | None:
    """A wall's dark hours, in `DarkHoursOut`'s shape, or None for a wall lit all day."""
    reading = services.display.dark_hours_of(wall)
    if reading is None:
        return None
    return {
        "dark_from": reading.dark_from,
        "dark_until": reading.dark_until,
        "time_zone": reading.time_zone,
        "not_applied": reading.not_applied,
    }


def _last_shown_fields(showing: Showing) -> dict[str, Any]:
    """A wall's last showing, as `LastShownOut` carries it: `until` is the end, or the last sight while it has none."""
    return {
        "artwork_id": showing.work_id,
        "started_at": _moment(showing.started_at),
        "until": _moment(showing.ended_at if showing.ended_at is not None else showing.last_seen_at),
        "ended": showing.ended_at is not None,
    }


def _display_state_fields(shown: DisplayState) -> dict[str, Any]:
    """What the wall's screen is doing, in `GET /api/walls`' shape."""
    last = shown.last
    return {
        "state": str(shown.state),
        "artwork_id": shown.work_id,
        "since": _moment(shown.since),
        "reported_at": _moment(shown.reported_at),
        "age_seconds": shown.age_seconds,
        "last": None if last is None else {"state": str(last.state), "artwork_id": last.work_id, "since": _moment(last.since)},
    }


def _placement_fields(services: Services, placement: ThemePlacement, seen: ThemesSeen) -> dict[str, Any]:
    """One theme and every wall showing it, each wall said from the listing's one reading (`seen`)."""
    return {
        **_theme_fields(placement.theme),
        "hanging_on": [_wall_fields(services, wall, seen.survey, seen.sizes[wall.id]) for wall in placement.walls],
    }


def _republished_fields(wall_id: str, artwork_id: str) -> dict[str, Any]:
    return {
        "wall_id": wall_id,
        "artwork_id": artwork_id,
        # This action cannot observe the screen, so a result implying it had
        # changed would assert something the server has no way to know.
        "notice": "The wall's schedule is republished, starting with this work. "
        "Its Player shows it when it next reads the feed, within seconds; this is not a confirmation it has.",
    }


def _run_fields(run: DiscoveryRun, spend: SpendService) -> dict[str, Any]:
    """One run as a caller sees it.

    The terminal state is returned as itself and never collapsed into an
    ok/failed flag. An agent has to be able to tell "you are out of money" from
    "it broke" from "the process was restarted underneath it", because the
    correct response to each is different — stop, investigate, and simply run it
    again respectively.
    """
    return {
        "run_id": run.id,
        "kind": str(run.kind),
        "status": str(run.status),
        "initiated_by": str(run.initiated_by),
        "intent": run.intent_text,
        # How the intent was read, in the engine's own words. Carried beside the
        # verbatim intent because a work list is judged against the reading of the
        # request rather than against its wording — "you asked for recent, I took
        # that to mean 2026 prize winners" is what makes a surprising list
        # explicable instead of merely wrong. Null while a run is still working:
        # nothing has read the intent yet.
        "strategy": run.strategy,
        "approval_required": run.approval_required,
        "estimated_cost_usd": None if run.estimated_cost_usd is None else str(run.estimated_cost_usd),
        "actual_cost_usd": None if run.actual_cost_usd is None else str(run.actual_cost_usd),
        # The figure in words, the service's (`SpendService.run_summary`).
        "summary": spend.run_summary(run),
        "unresolved_work_count": run.unresolved_work_count,
        "parent_run_id": run.parent_run_id,
        "started_at": _moment(run.started_at),
        "completed_at": _moment(run.completed_at),
        # Where a Get's accepted works go instead of the default theme, or null
        # for the default. A theme id, which may name one deleted since.
        "destination_theme_id": run.destination_theme_id,
        # Why the run's worker ended it, beside the state rather than instead of
        # it: the state says which response is right, and this says what to
        # investigate. Null on every ending nobody had to explain.
        "end_reason": run.end_reason,
        # The Watch whose scheduled pass started it, null for a run a person or
        # an agent started: "who asked for this" when nobody did.
        "watch_id": run.watch_id,
    }


#: What a run's *listing* row drops, and why each one is detail rather than
#: summary. `api-contract.md § Summary then detail`: a listing carries the fields
#: needed to decide, and `get` returns the record.
#:
#: `strategy` is the engine's reading of the intent in its own words — unbounded
#: prose, on every row, and the second of the two fields that made this listing
#: grow with what people typed rather than with how many runs there were. It is
#: not lost: `action='status'` returns one run in full, which is where a caller
#: goes once the listing has told them which run they want.
#:
#: The verbatim `intent` stays, deliberately, though it is unbounded too. It is
#: the only human-readable way to tell one run from another in a list — two runs
#: sharing a prefix are indistinguishable once it is truncated — so trimming it
#: would save bytes by making the listing stop answering the question it exists
#: for.
_RUN_DETAIL_ONLY: Final[frozenset[str]] = frozenset({"strategy"})


def _run_summary(run: DiscoveryRun, spend: SpendService) -> dict[str, Any]:
    """One run as a *listing* row shows it.

    Derived from `_run_fields` by subtraction rather than written out, so a field
    added to a run reaches the listing automatically and only a deliberate entry
    in `_RUN_DETAIL_ONLY` keeps it out. Written the other way round — two literal
    shapes — a new field would land in one and not the other, which is the drift
    the candidate-work projections took four coordinated edits to maintain before
    they were collapsed into one.
    """
    return {key: value for key, value in _run_fields(run, spend).items() if key not in _RUN_DETAIL_ONLY}


def _runs_truncation_notice(listing: RunListing) -> str | None:
    """Say how much history was left out, or say nothing.

    **Names the filters rather than an offset, because there is no offset here.**
    `list_runs` takes `status` and `kind` and no paging parameter, so advice to
    page would send a caller to an argument the action does not accept — the
    failure the withheld action was withheld to avoid, one surface over. What a
    caller *can* do is narrow, and both filters are on this same action.

    Says the rows are the newest, because that is what makes the remainder
    ignorable: a caller who wanted a run from last March now knows the filter is
    the way to reach it, rather than assuming it has been forgotten.
    """
    if not listing.truncated:
        return None
    return (
        f"showing the {len(listing.runs)} most recent of {listing.total} Gets. "
        "There is no paging on this action; narrow with status= or kind= to reach older ones."
    )


#: How many of a run's works one result may carry. **The list this caps is not
#: bounded by anything else** but one model answer's output reservation: phase 1
#: is deliberately uncapped — "you asked for Dalí and I found 200 works" is the
#: case it is written for — so the broad run is the long one, and this payload
#: is how an agent sees how wide it read.
#:
#: 100 because a work here is five short fields, about sixty tokens, so a full
#: page is ~6,000 — under the 10,000 at which a client warns, with room for the
#: rest of the result. Deliberately not shared with the catalogue's list ceiling:
#: that one bounds a limit a caller chose, this one bounds a list nobody asked
#: for the length of, and one number serving both would move for two reasons.
MAX_WORKS_LISTED: Final[int] = 100


def _work_summary(work: CandidateWork) -> dict[str, Any]:
    """One proposed work, in the fields an action taking a work id needs.

    Enough to choose and to act, and no more. What an instance looks like — its
    preview, its size, why it was selected — belongs to the review
    surface, which returns images alongside it; duplicating a slice of that here
    would be a second review card that drifts from the real one. This exists so
    a caller can obtain a work id at all: every count-only listing left the
    actions that take one with no reachable source for it.

    **This is the one place the MCP surface writes this set of keys.** They were
    emitted with identical expressions at three sites in this module, so adding
    `provenance` took three coordinated edits and the next field added to
    `CandidateWork` would have reached some of them — one shape silently missing
    it, which is exactly the "an agent and a click disagree about the same
    catalogue" failure `http/models.py`'s docstring forbids. The richer shapes
    spread this and add their own keys. (Said as *the set* rather than as a
    count: this docstring claimed seven through two later fields, and a number
    kept in prose beside a dict is one that goes wrong on the edit that matters.)

    The HTTP surface's `CandidateWorkOut` is this set plus `rationale`, and that
    pairing is pinned by `tests/unit/test_surface_parity.py` rather than shared:
    the two surfaces format independently on purpose (`architecture.md`, Decision
    Log 2026-07-27), and a test makes divergence a failure at the moment of the
    edit without collapsing that independence.
    """
    return {
        "work_id": work.id,
        # The catalogue work an acceptance made, or null: what `art_catalogue`
        # takes, so an accepted work's image and its fetch can be followed.
        "artwork_id": work.artwork_id,
        "title": work.proposed_title,
        # As phase 1 wrote it, unparsed. Matching it to a catalogue artist is
        # acceptance's job and does not happen until a work is promoted. On an
        # offered work this is the collection's own attribution instead, which is
        # the point: it is recorded verbatim and never reconciled with whatever
        # the model named.
        "artist": work.proposed_artist,
        # Whether the model named this work or the collection volunteered it.
        # On every row rather than only where it differs, because a label that
        # appears only sometimes is one a reader learns to stop looking for.
        "provenance": str(work.provenance),
        # Which browse query produced an offered work, and how many works it
        # matched; null on both for a proposed work. Carried here and not left to
        # the review surface because it is exactly the signal an agent choosing
        # between offers needs — `product-brief.md` asks that one-of-four-hundred
        # read differently from one-of-one, and that is a judgement an MCP caller
        # makes as readily as a curator.
        #
        # These do not inherit `rationale`'s HTTP-only exemption, which exists
        # because forty rows of the same prose blew the token budget this shape
        # is measured against. Two short facts are the cheap form of what that
        # prose was carrying, which is most of why they are facts now.
        "offered_for_artist": work.offered_for_artist,
        "offered_artist_matched": work.offered_artist_matched,
        "offered_by": work.offered_by,
        # The item a chosen work was asked for by; null on proposed and offered works.
        "wikidata_qid": work.wikidata_qid,
        "verdict": str(work.verdict),
        "resolution_status": str(work.resolution_status),
        "unresolved_reason": _reason(work),
        # Whether a source confirms the work exists: `unconfirmed` or `unknown`
        # is a title the model may have invented, which an agent weighs before
        # accepting as a curator does before the card's Accept.
        "confirmation": str(work.confirmation),
        # Whether it was asked to be kept as it was chosen, and what stopped the
        # search accepting it: the two together are what an agent that asked for
        # it has to follow up. Both omitted for a work nobody asked to keep:
        # two empty keys on every row of a full review page are what took one
        # past the client's warning.
        **(
            {"keep": True, "not_kept_because": None if work.not_kept_because is None else str(work.not_kept_because)}
            if work.keep
            else {}
        ),
        # Of such a work, the sources that could not be asked and when Arrt asks
        # again by itself: absent where every one was, which is nearly always.
        **({"not_asked_of": list(work.told_not_asked_of)} if work.told_not_asked_of else {}),
        **({"asked_again_at": work.asked_again_at.isoformat()} if work.asked_again_at is not None else {}),
    }


class _Pictures:
    """The image blocks one result carries, and each row's index into them.

    **A row cannot name its picture, so it names its position.** The protocol
    gives an image content block no identity to key on, and the blocks a result
    carries are only the instances that actually had a local copy — so the index
    a row needs is not its own position in the listing and cannot be derived from
    it. Handing out the index at the moment a block is appended is what keeps the
    two in step; computing it afterwards from a filtered list is the same fact
    derived twice, and the second derivation is the one that goes wrong when an
    instance's preview fails to decode.
    """

    def __init__(self) -> None:
        self.blocks: list[ImageBlock] = []

    def index_of(self, preview: InlinePreview | None) -> int | None:
        """Add this instance's picture and return its block index, or None for no picture."""
        if preview is None:
            return None
        self.blocks.append(ImageBlock(data=preview.data, media_type=preview.media_type))
        return len(self.blocks) - 1

    def notice(self) -> str | None:
        """State how the pictures line up with the rows, or that none came.

        Never silent when blocks are present: a model that has to infer the
        pairing will infer it from position in the *listing* rather than position
        in the blocks, which is right until the first instance without a local
        copy and wrong from then on.
        """
        if not self.blocks:
            return (
                "No images accompany this result — none of these instances has a local copy cached. "
                "Each row says why beside its preview_note."
            )
        return (
            f"{len(self.blocks)} image(s) follow the text, in the order the rows list them; each row's "
            "image_block_index says which is its own."
        )


def _no_instances_notice(instances: list[dict[str, Any]]) -> str | None:
    """Say that a work has no instances at all, which is a different thing from no pictures."""
    if instances:
        return None
    return (
        "No image instances have been found for this work. It is reported unresolved rather than "
        "dropped; `unresolved_reason` says which kind of nothing, and only `not_held` suggests the "
        "work may not exist — the others mean the collection has it and cannot offer it usably, or "
        "that you have already turned down everything it offered. art_discovery("
        "action='resolve_images') looks again."
    )


def _instances_truncation_notice(listing: InstanceListing) -> str | None:
    """Say which instances the card left out, and why no offset is offered.

    The listing's notice names paging as the remedy; this one deliberately does
    not, because there is none and no need for one: nothing omitted is both
    choosable and better than what is shown. That is weaker than "what is omitted
    could not have been chosen" — a card can omit choosable scans, once those
    alone outrun the cap — and the weaker claim is the one that is true. Saying it
    is more useful than an affordance that does not exist, which is the failure
    the withheld action was withheld to avoid.

    **It names what was dropped, and never implies that position sorts it.**
    Selectable instances get first claim on the card's slots, but the rows keep
    the store's ranking — so a card can read [selectable, refused, …, selectable],
    and a sentence promising the selectable ones "first" would send a caller to
    the top of a list where the alternate they want sits last. Which rows are
    still open is a per-row fact and is reported as one, on
    `rejected_for_this_work`.
    """
    if not listing.truncated:
        return None
    shown_surviving = sum(1 for instance in listing.instances if not instance.rejected)
    if listing.surviving_held == 0:
        # Nothing is choosable, so every sentence this function knows how to say
        # about choosable scans is vacuous — **including the tail**, which is why
        # this branch returns rather than falling through to it. Both halves said
        # the same wrong thing in different words: "all 0 scans still open to you
        # are on this card" reads as reassurance directly after
        # `_nothing_choosable_notice` reported none are open, and "a scan you can
        # still choose may sit anywhere on the card" advises reading a per-row
        # field to tell apart rows that are all the same. Removing only the first
        # left the second, which is exactly what happened once.
        return (
            f"Showing {len(listing.instances)} of {listing.held} scans found for this work; the ones "
            "omitted are also scans you have already turned down. There is no paging here."
        )
    if listing.shows_every_choosable_instance:
        # Every scan the curator can act on is here, so what fell off is refused
        # scans only.
        # "all N scans … are" agrees with N, and one surviving scan behind a
        # cardful of refused ones is an ordinary state rather than an edge: it is
        # what turning alternates down one at a time arrives at.
        what_was_dropped = (
            f"all {counted(shown_surviving, 'scan')} still open to you "
            f"{agree(shown_surviving, 'is', 'are')} on this card — the ones omitted are scans "
            "you have already turned down"
        )
    else:
        # Reached only when the choosable scans alone fill the card, which means
        # no refused scan is on it and every one of them was omitted. Their rank
        # is *not* below what is shown — a refused scan is typically the
        # highest-confidence one there is, which is why it was offered and
        # refused — so the two kinds of omission are named separately rather than
        # under one claim about ranking. The refused clause is conditional because
        # this state does not require any to exist.
        also_refused = listing.held - listing.surviving_held
        what_was_dropped = (
            f"this work has {listing.surviving_held} scans you could still choose and the card holds the "
            f"{shown_surviving} best of them; what is omitted is the rest of those, which rank below every "
            "scan shown"
        ) + (f", together with the {also_refused} you have already turned down" if also_refused else "")
    return (
        f"Showing {len(listing.instances)} of {listing.held} scans found for this work; "
        f"{what_was_dropped}. Read rejected_for_this_work on each row rather than its position — "
        "the rows keep their ranking, so a scan you can still choose may sit anywhere on the card. "
        "There is no paging here."
    )


def _nothing_choosable_notice(listing: InstanceListing) -> str | None:
    """Say when a card holds pictures but no scan the curator can act on.

    Independent of truncation, which is the point: a work whose every scan was
    turned down is the ordinary result of rejecting alternates one at a time, and
    it far more often holds a handful than more than a cardful. Folding this into
    the truncation notice made it reach only the works with thirteen or more
    scans — the rare ones — and stay silent on exactly the common case.

    It names the paid action rather than leaving a curator to infer it, because
    this surface has no remedy of its own to offer: every row on the card is
    evidence of a decision already taken, and looking again costs money and lives
    on `art_discovery`.
    """
    if not listing.instances or listing.surviving_held:
        return None
    # A partitive whose numerator is the word "None", which is why the agreement
    # goes through the same helper: none-of-the-three takes the plural,
    # none-of-the-one takes the singular. A work holding a single scan the
    # curator turned down is the commonest way into this sentence — nineteen of
    # nineteen works in the corpus that surfaced the neighbouring defect held one
    # scan — and it read "None of the 1 scans … are still open to you".
    return (
        f"None of the {counted(listing.held, 'scan')} found for this work "
        f"{agree_partitive(0, listing.held, 'is', 'are')} still open to you — every one has been "
        "turned down. art_discovery(action='resolve_images') searches again for a better one, at no cost "
        "today, and it is the only thing that changes this."
    )


def _review_truncation_notice(page: CandidatePage) -> str | None:
    """Say what the page left out, and how to reach it.

    Unlike a run's status view — which caps its work list and can only report the
    omission — this listing takes an offset, so the notice names a remedy that
    exists. That is the paged listing the status notice points at.
    """
    if not page.truncated:
        return None
    first = page.offset + 1
    last = page.offset + len(page.entries)
    remedy = "page with offset" if page.limit >= MAX_REVIEW_LIMIT else "raise limit or page with offset"
    ceiling = ", the maximum" if page.limit >= MAX_REVIEW_LIMIT else ""
    return f"Showing {first}-{last} of {page.total} works at limit {page.limit}{ceiling}; {remedy} to see the rest."


def _reason(work: CandidateWork) -> str | None:
    """Which kind of nothing, beside the status that raises the question.

    Carried on every shape that carries `resolution_status`, because the two are
    one answer: a caller holding "unresolved" and nothing else cannot tell a
    title the collection does not have from a scan too small for the wall, and
    would have to fetch each work in turn to find out — which costs more than the
    field it was saving.
    """
    return str(work.unresolved_reason) if work.unresolved_reason else None


def _candidate_summary(view: CandidateView, pictures: _Pictures) -> dict[str, Any]:
    """One proposed work as a *listing* shows it: enough to choose, and one picture.

    **Deliberately narrower than the detail view, and the budget is why.** Every
    row here carries an image block, so a page's cost is dominated by pictures —
    but only until the rows get wide enough to compete. Measured at forty works:
    the full instance shape put the text at ~7,000 tokens against the images'
    6,400, which together sit past the 10,000 at which a client warns. The same
    split the catalogue already draws — listings carry what is needed to choose,
    `get` returns the record — is what keeps a full page inside the budget.
    """
    return {
        **_work_summary(view.work),
        "instances_held": view.instances_held,
        # A choosing fact, so the listing carries it: accepting a work already
        # held acquires a duplicate. Null on almost every row, so it costs little.
        "held_artwork_id": view.held_artwork_id,
        "shown_image": None if view.shown is None else _shown_fields(view.shown, pictures),
    }


def _candidate_detail(view: CandidateView, pictures: _Pictures) -> dict[str, Any]:
    """One proposed work in full: why it was proposed, and its picture in full detail.

    **Does not compose `_candidate_summary`**, because `_shown_fields` *appends a
    block* as a side effect of assigning an index. Calling the listing shape here
    would picture this work twice — one instance, two identical blocks, and a
    caller charged for both.

    It does compose `_work_summary`, and the difference is the whole point: that
    one is side-effect-free, and it is precisely the seven text keys this shape
    used to repeat. The argument above is about the *image* half and never
    reached them.
    """
    return {
        **_work_summary(view.work),
        "instances_held": view.instances_held,
        "instances_surviving": view.instances_surviving,
        # The same answer the review card gives: this work is already an artwork
        # in the catalogue, so accepting it again would acquire a duplicate.
        "held_artwork_id": view.held_artwork_id,
        # Here and not in the listing: on every row they put a page past the size
        # at which a client warns.
        "date_created": view.date_created,
        "medium": view.medium,
        "shown_image": None if view.shown is None else _instance_fields(view.shown, pictures),
        # The engine's account of why this work answers the intent. A curator
        # judges a work against the reading of their request rather than against
        # its wording, which is what makes a surprising proposal explicable
        # instead of merely wrong. Too long to repeat on every row of a listing,
        # which is the other half of why the two shapes differ.
        "rationale": view.work.rationale,
        "discovery_run_id": view.work.discovery_run_id,
        "artwork_id": view.work.artwork_id,
        "decided_at": _moment(view.work.decided_at),
    }


def _shown_fields(instance: InstanceView, pictures: _Pictures) -> dict[str, Any]:
    """The pictured instance, as a listing row carries it.

    Carries the pair `api-contract.md` requires of a review surface — the fit
    verdict and the scan's size in pixels — because those are exactly what a
    picture cannot say, and dropping them to save tokens would leave the rows looking
    complete while removing the reason the gate works.

    `is_on_offer` is here rather than inferred, because it is false in two very
    different situations a curator must not confuse with each other: a work whose
    only scans are below the quality minimum, and one whose scans were all turned down.

    **No `image_id`.** Nothing a caller does from a listing takes one — the row's
    `work_id` is what every action here accepts — and choosing among a work's
    scans means reading them first, where `list_images` returns the id beside
    each. A uuid on forty rows is about 600 tokens spent on an argument no action
    at this level would accept.
    """
    fit = instance.fit
    return {
        "is_on_offer": instance.image.is_selected,
        "display_fit": None if fit is None else str(fit),
        # One short string rather than two numbers: a listing page is priced in
        # tokens against the client's warning threshold, and this repeats on
        # every row. `list_images` carries the numbers apart.
        "size_px": _size_px(instance.image),
        "image_block_index": pictures.index_of(instance.preview),
        # Both omitted when there is nothing to say, which is the common case.
        # A null repeated on forty rows is pure cost.
        **({} if instance.fit_note is None else {"fit_note": instance.fit_note}),
        **({} if instance.preview_note is None else {"preview_note": instance.preview_note}),
    }


def _size_px(image: CandidateImage) -> str | None:
    """A scan's size as `WxH` pixels, or None when its provider did not report it."""
    if image.estimated_width is None or image.estimated_height is None:
        return None
    return f"{image.estimated_width}x{image.estimated_height}"


def _instance_fields(instance: InstanceView, pictures: _Pictures) -> dict[str, Any]:
    """One image instance in full — what `list_images` shows about an alternate.

    Everything a curator weighing one scan against another needs: where it came
    from, how sure the match is, how good the file is, and why it was chosen. A
    listing carries a subset of this; the split is `_candidate_summary`'s.
    """
    image = instance.image
    return {
        # The id lives here and not on a listing row, because this is the level
        # at which a caller picks one scan out of several and needs to name it.
        "image_id": image.id,
        **_shown_fields(instance, pictures),
        "url": image.url,
        "provider": image.provider,
        # Reported as a fact about this work only. A rejected scan is excluded
        # from re-selection here and from nothing else — the painting stays
        # wanted, which is the whole reason instance suppression and work
        # suppression are different keys.
        "rejected_for_this_work": instance.rejected,
        "estimated_width": image.estimated_width,
        "estimated_height": image.estimated_height,
        # Provenance and source quality, returned alongside. It gates nothing.
        "rights_status": None if image.rights_status is None else str(image.rights_status),
        "confidence": image.confidence,
        "quality_score": image.quality_score,
        "selection_rationale": image.selection_rationale,
        "shows_picture": image.shows_picture,
    }


def _run_view(view: RunView, spend: SpendService) -> dict[str, Any]:
    """One run in full, with its works and what it has used of its search cap."""
    listed = list(view.works[:MAX_WORKS_LISTED])
    return ok(
        **_run_fields(view.run, spend),
        works={
            "total": view.work_count,
            # The curator asked for a work list of a stated size, and a supplement
            # adds to it. Reported apart because a single total describes a run
            # as having found more of what was asked for than it did — with
            # twelve offered works behind one unresolved proposal, a merged
            # "12 of 13 have an image" is a resolution rate the run never
            # achieved (`product-brief.md` flow 2).
            "proposed": view.proposed_count,
            "offered": view.offered_count,
            # A Get's works: the curator chose each, so neither count above holds them.
            "chosen": view.chosen_count,
            "resolved": view.resolved,
            # The numerator any resolution rate is stated over, and it is here
            # because the notice beside it already quotes this figure. Without
            # it a caller can only compute `resolved / proposed` — `resolved`
            # counts every provenance — which is the mixed rate `api-contract.md`
            # and `data-model.md` both forbid: twelve offered works resolved
            # behind one unresolved proposal reads as 12 of 1, contradicting the
            # notice in the same response.
            "resolved_proposals": view.resolved_proposals,
            "unresolved": view.unresolved,
            "pending": view.pending,
            # The works themselves, because the counts alone cannot be acted on —
            # every action taking a work id has this as its only reachable source.
            "each": [_work_summary(work) for work in listed],
            "listed": len(listed),
            "truncated": len(listed) < view.work_count,
        },
        # Reported as two numbers rather than one verdict: the usage is this
        # run's own history and the allowance is the deployment's current
        # setting, so a run read after the setting changed shows both instead of
        # a boolean quietly recomputed against a rule it never ran under.
        searches={
            "used": view.searches_used,
            "allowance": view.search_allowance,
            "exhausted": view.searches_exhausted,
        },
        notice=_joined(_run_notice(view), _works_truncation_notice(view, len(listed))),
    )


def _joined(*sentences: str | None) -> str:
    return " ".join(sentence for sentence in sentences if sentence)


def _works_truncation_notice(view: RunView, listed: int) -> str | None:
    """Say what `each` left out, or say nothing.

    The contract's rule, applied where it bites hardest: a result that omits rows
    says so and says how many, never a silent cut. A short list read as a
    complete one is worse here than in a catalogue listing, because the count
    beside it is the *run's* count — so the two disagree in the same payload and
    a caller has no way to tell which is the whole truth.

    It names no way to fetch the rest, because there is none: `status` takes no
    offset, and a paged listing of a run's works arrives with the review surface.
    Promising an affordance that does not exist is the failure the withheld
    action was withheld to avoid.
    """
    if listed >= view.work_count:
        return None
    return (
        f"Only the first {listed} of this Get's {view.work_count} works are listed; the rest are omitted to "
        "keep the result inside a client's token budget, not because anything is wrong with them."
    )


def _run_notice(view: RunView) -> str:  # noqa: C901, PLR0911, PLR0912 -- one notice per run state, read top to bottom
    """What this run's state means, and what the caller can do about it.

    A state name tells a model what happened; this tells it what to do next,
    which is the part it otherwise has to guess. Every branch is reachable: the
    states enumerated here are the ones a run can be read in.
    """
    status = view.run.status
    if status is RunStatus.RESOLVING_WORKS:
        return "Phase 1 is working out which works match the intent. Call status again to keep watching."
    if status is RunStatus.AWAITING_APPROVAL:
        return (
            f"This Get proposed {counted(view.work_count, 'work')} and stopped to ask, as Gets did before "
            "asking became the approval. Approve it to let it look for images, or decline it — nothing more "
            "is spent until you do."
        )
    if status is RunStatus.RESOLVING_IMAGES:
        # Two different situations share this state, and which one it is comes
        # from the wiring rather than from a sentence written here — a hardcoded
        # answer was true until phase 2 was built and false the moment it was.
        if not view.image_resolution_available:
            # `proposed_count`, matching its sibling below rather than merely
            # equalling it: a deployment with no image provider never reaches the
            # supplement, so the two are the same number today — and two adjacent
            # lines counting differently read as a disagreement whichever one a
            # later change follows.
            # A discovery run's works to find are the ones it proposed; a re-search's
            # and a Get's are every work they hold.
            waiting = view.proposed_count if view.run.kind is RunKind.DISCOVERY else view.work_count
            return (
                f"There {agree(waiting, 'is', 'are')} {counted(waiting, 'work')} to find images for, "
                "but no image provider is configured "
                "in this deployment, so the Get will stay here; cancel it when you are done reading it."
            )
        # A re-search never had a work list of its own to settle — the curator
        # named its works — so the sentence a discovery run gets would describe
        # a phase this run did not perform.
        if view.run.kind is RunKind.RESOLVE:
            return (
                f"This re-search is looking again for images of the {counted(view.work_count, 'work')} it covers. "
                "Call status again to keep watching."
            )
        if view.run.kind is RunKind.GET:
            return (
                f"This Get is looking for images of the {counted(view.chosen_count, 'work')} you chose. "
                "Call status again to keep watching."
            )
        return (
            # The proposed count, not the total: the supplement writes its works
            # during this same window, so a total read mid-run climbs while the
            # sentence claims a settled work list.
            f"The work list of {counted(view.proposed_count, 'work')} is settled and the Get is looking for an image of each. "
            "Call status again to keep watching."
        )
    if status is RunStatus.COMPLETED:
        # Both kinds get their own sentence, for the same reason the
        # `resolving_images` branch above splits: a re-search's works are the
        # ones it *covers*, owned by the parent run and carrying the parent's
        # provenance — so "proposed" describes a phase this run never performed,
        # and counting a proposed rate over them answers about the wrong thing.
        # The clauses below are provenance-neutral and are shared.
        # Both sentences are partitives, so the verb agrees with the numerator
        # and not with the count printed immediately before it — "1 of the 2
        # works it covers **has** an image". Keying `agree` on the denominator
        # reads right and shipped the disagreement to every client relaying this
        # sentence; `agree_partitive` carries the rule and the zero case.
        if view.run.kind is RunKind.RESOLVE:
            settled = (
                f"This re-search finished: {view.resolved} of the {counted(view.work_count, 'work')} "
                f"it covers {agree_partitive(view.resolved, view.work_count, 'has', 'have')} an image."
            )
        elif view.run.kind is RunKind.GET:
            settled = (
                f"This Get finished: {view.resolved} of the {counted(view.chosen_count, 'work')} "
                f"you chose {agree_partitive(view.resolved, view.chosen_count, 'has', 'have')} an image."
            )
        else:
            # Rated against what the model proposed, never against the total: the
            # works the collection offered arrived carrying their images, so
            # counting them in the numerator reports a retrieval rate nothing
            # achieved. Both figures are direct counts — a numerator derived by
            # subtracting the offered works goes negative the moment one of them
            # is re-searched to nothing, which is a flow this same file
            # recommends.
            settled = (
                f"This Get finished: {view.resolved_proposals} of "
                f"{counted(view.proposed_count, 'proposed work', 'proposed works')} "
                f"{agree_partitive(view.resolved_proposals, view.proposed_count, 'has', 'have')} an image."
            )
            if view.offered_count:
                # "found no image for", matching the two browser surfaces word for
                # word. The run did name works for those artists — an agent
                # reading this result can list them, each carrying an
                # `unresolved_reason` — so "could not confirm" is contradicted by
                # the very rows beside it. The review
                # grid says it the same way; the same sentence lived here and on the run view, and one
                # surface telling an agent something the other two do not is the
                # failure `http/models.py` and this module exist to prevent.
                settled += (
                    f" Separately, the collection offered "
                    f"{counted(view.offered_count, 'more work', 'more works')} by artists this Get "
                    "found no image for. They are labelled `offered` and are not what was asked for."
                )
        if view.unresolved:
            settled += (
                f" {view.unresolved} could not be matched to any image and "
                f"{agree(view.unresolved, 'is', 'are')} reported as unresolved "
                "rather than dropped. Read `unresolved_reason` for which kind of nothing: only `not_held` "
                "suggests the work may not exist."
            )
        if view.pending:
            # Held apart from unresolved on purpose. "We looked and it is not
            # there" and "we could not look" lead to opposite actions, and
            # collapsing them would tell a curator their painting does not exist
            # because a museum was briefly unreachable.
            settled += (
                f" {view.pending} could not be looked up at all — the image provider was unreachable for "
                f"{agree(view.pending, 'it', 'them')}, which says nothing about whether "
                f"{agree(view.pending, 'it exists', 'they exist')}. A re-search tries those again."
            )
        return settled
    if status is RunStatus.HALTED_BY_BUDGET:
        return (
            "The provider refused further spend, so this Get stopped where it was. This is not a transient "
            "error: retrying will fail the same way until the credit limit resets or is raised."
        )
    if status is RunStatus.INTERRUPTED and view.run.kind is RunKind.GET:
        return (
            "The process working on this Get stopped underneath it — a restart or a crash, not a fault in the "
            "Get. Get the same items again; there is nothing to investigate."
        )
    if status is RunStatus.INTERRUPTED:
        return (
            "The process working on this Get stopped underneath it — a restart or a crash, not a fault in the "
            "Get. Start it again with the same intent; there is nothing to investigate."
        )
    if status is RunStatus.FAILED and view.run.end_reason is not None:
        return "This Get hit an error and stopped; `end_reason` says why. This is worth investigating."
    if status is RunStatus.FAILED:
        # A run that failed before reasons were kept: the log is the only record.
        return "This Get hit an error and stopped. The server log has the details; this is worth investigating."
    if status is RunStatus.DECLINED:
        return "The work list was declined, so no images were looked for and nothing further was spent."
    if status is RunStatus.CANCELLED:
        return "This Get was stopped on request. Anything it had already spent is still recorded against it."
    return f"This Get {status}."


def _sync_notice(build: ManifestBuild) -> str:
    """How much of the theme reached the wall, plus the pointer this surface can give.

    The counts come from the build itself, so this surface and the browser one
    cannot disagree about them. Only the field name is this surface's own — a
    model reading a tool result has `not_on_the_wall` in front of it, and naming
    it is worth a clause that would be meaningless anywhere else.
    """
    summary = build.summarise()
    if not build.exclusions:
        return summary
    return f"{summary} See not_on_the_wall for each one and why."


def _preview_notice(build: ManifestBuild) -> str:
    """What a preview says, in the conditional: nothing is on the wall because of it.

    Built from the build's own counts, not from `summarise`, which says "is on
    the wall": true of a build that was published, false of one only evaluated.
    """
    prefix = "Preview only, nothing was changed."
    if build.considered == 0:
        return f"{prefix} This theme holds no works yet, so nothing would be on the wall."
    placed = len(build.entries)
    sentence = f"{prefix} {placed} of {counted(build.considered, 'work')} in this theme would be on the wall"
    if not build.exclusions:
        return f"{sentence}."
    dark = ", so the wall would be dark" if placed == 0 else ""
    return f"{sentence}; {len(build.exclusions)} would not{dark}. See not_on_the_wall for each one and why."
