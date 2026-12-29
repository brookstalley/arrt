"""The shaping two or more route modules share, each under a public name.

A shape only one resource uses lives in that resource's module. This one holds the rest, so that
no resource module imports a sibling for a formatter that is not the sibling's, and no module
imports another's private name (`tests/unit/test_route_table.py` refuses one)."""

from collections.abc import Callable, Sequence
from datetime import datetime

from arrt.http.models import (
    AcquisitionStateOut,
    ArrangementGroupOut,
    ArrangementOut,
    ArtistCandidateOut,
    ArtistOut,
    ArtistRegistryOut,
    AskedForOut,
    BeyondOut,
    CandidateCardOut,
    CandidateWorkOut,
    ClientNameOut,
    DisplayFaultOut,
    DisplayOut,
    DisplayStateOut,
    ExclusionOut,
    FitOut,
    ImageOut,
    InReviewOut,
    InstanceOut,
    ManifestEntryOut,
    ManifestOut,
    OfferedWorkOut,
    OutputStateOut,
    PictureOut,
    PlayerStateOut,
    ReasonOut,
    RegistryHoldingOut,
    RegistryWorkOut,
    ReportedStateOut,
    SourcePluginOut,
    ThemeOut,
    ThemePlacementOut,
    UnlinkedArtistOut,
    WallRefOut,
    WallWaitOut,
    WorkOut,
)
from arrt.library.acquisition.queue import AcquisitionState
from arrt.library.reasons import Reason
from arrt.library.services.artists import RegistryView
from arrt.library.services.beyond import BeyondView
from arrt.library.services.discovery import AskedFor
from arrt.library.services.offers import Offer
from arrt.library.services.quality import Fit
from arrt.library.services.review import CandidateView, InstanceView
from arrt.library.services.survey import WorkSurvey
from arrt.library.services.twins import InReview
from arrt.persistence.discovery_records import CandidateWork
from arrt.persistence.records import Artist, Display, IdentitySetBy, Theme
from arrt.programming.arranging import Arrangement
from arrt.programming.clients import DisplayFault, PlacementSurvey
from arrt.programming.display import ThemePlacement
from arrt.programming.display_state import DisplayState
from arrt.programming.manifest.builder import ManifestBuild
from arrt.programming.player_state import PlayerReading
from arrt.services.health import SourceHealth, WallWait


def work_out(survey: WorkSurvey) -> WorkOut:
    artwork = survey.detail.artwork
    return WorkOut(
        artwork_id=artwork.id,
        title=artwork.title,
        artist=None if survey.detail.artist is None else artist_out(survey.detail.artist),
        date_created=artwork.date_created,
        medium=artwork.medium,
        dimensions=artwork.dimensions,
        description=artwork.description,
        commentary=artwork.commentary,
        rights=artwork.rights,
        status=str(artwork.status),
        wikidata_qid=artwork.wikidata_qid,
        wikidata_qid_set_by=_set_by(artwork.wikidata_qid_set_by),
        fit=None if survey.fit is None else fit_out(survey.fit),
        fit_note=survey.fit_note,
        image=ImageOut(
            available=survey.image.available,
            note=survey.image.note,
        ),
        year=survey.year,
        height_cm=None if survey.size is None else survey.size.height_cm,
        width_cm=None if survey.size is None else survey.size.width_cm,
        palette=list(survey.palette),
        mat=survey.mat_hex,
        picture=None if survey.pixels is None else PictureOut(width=survey.pixels[0], height=survey.pixels[1]),
    )


def artist_out(artist: Artist) -> ArtistOut:
    return ArtistOut(
        artist_id=artist.id,
        name=artist.name,
        nationality=artist.nationality,
        born=artist.born,
        died=artist.died,
        lifespan_text=artist.lifespan_text,
        biography=artist.biography,
        family_name=artist.family_name,
        given_name=artist.given_name,
        display_nationality=artist.display_nationality,
        wikidata_qid=artist.wikidata_qid,
        wikidata_qid_set_by=_set_by(artist.wikidata_qid_set_by),
    )


def _set_by(value: IdentitySetBy | None) -> str | None:
    return None if value is None else str(value)


def theme_out(theme: Theme) -> ThemeOut:
    return ThemeOut(
        theme_id=theme.id,
        name=theme.name,
        description=theme.description,
        created_at=theme.created_at.isoformat(),
        is_default=theme.is_default,
        hidden=theme.hidden,
        cover_work_id=theme.cover_work_id,
        arranged_by=None if theme.arranged_by is None else theme.arranged_by.value,
        holds_all=theme.holds_all,
    )


def arrangement_out(arrangement: Arrangement) -> ArrangementOut:
    return ArrangementOut(
        arranged_by=arrangement.arranged_by.value,
        groups=[
            ArrangementGroupOut(
                name=group.name,
                work_ids=list(group.work_ids),
                placed=[work_id for work_id in group.work_ids if work_id in group.placed],
                first_year=group.first_year,
                last_year=group.last_year,
            )
            for group in arrangement.groups
        ],
        undated=list(arrangement.undated),
    )


def instant_out(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


def placement_out(placement: ThemePlacement) -> ThemePlacementOut:
    return ThemePlacementOut(
        theme=theme_out(placement.theme),
        hanging_on=[WallRefOut(wall_id=wall.id, name=wall.name) for wall in placement.walls],
    )


def asked_out(asked: AskedFor | None) -> AskedForOut | None:
    """The proposed work somebody asked for, and the search it is followed by."""
    if asked is None:
        return None
    return AskedForOut(run_id=asked.run_id, work_id=asked.candidate_work_id, artwork_id=asked.artwork_id)


def fit_out(fit: Fit) -> FitOut:
    """A quality verdict as every surface that shows one carries it: the work, a scan, a registry picture."""
    return FitOut(verdict=str(fit))


def display_out(display: Display, survey: PlacementSurvey) -> DisplayOut:
    fault = survey.faults.get(display.identity)
    wall = next((wall for wall in survey.walls if wall.display_id == display.id), None)
    return DisplayOut(
        display_id=display.id,
        identity=display.identity,
        kind=display.kind,
        client_id=display.client_id,
        output=display.output,
        first_seen=display.first_seen.isoformat(),
        wall_id=None if wall is None else wall.id,
        fault=None if fault is None else fault_out(fault),
    )


def fault_out(fault: DisplayFault) -> DisplayFaultOut:
    return DisplayFaultOut(
        identity=fault.identity,
        clients=[ClientNameOut(client_id=client.id, name=client.name) for client in fault.clients],
        display_id=None if fault.display is None else fault.display.id,
        wall_id=None if fault.wall is None else fault.wall.id,
        description=fault.describe(),
    )


def display_state_out(shown: DisplayState) -> DisplayStateOut:
    last = shown.last
    return DisplayStateOut(
        state=str(shown.state),
        work_id=shown.work_id,
        since=instant_out(shown.since),
        reported_at=instant_out(shown.reported_at),
        age_seconds=shown.age_seconds,
        last=(
            None if last is None else ReportedStateOut(state=str(last.state), work_id=last.work_id, since=instant_out(last.since))
        ),
    )


def wall_wait_out(wait: WallWait | None) -> WallWaitOut | None:
    return (
        None if wait is None else WallWaitOut(client_id=wait.client_id, name=wait.name, state=str(wait.state), words=wait.words)
    )


def player_state_out(reading: PlayerReading) -> PlayerStateOut:
    return PlayerStateOut(
        state=str(reading.state),
        since=instant_out(reading.since),
        outputs=[
            OutputStateOut(
                kind=str(output.kind),
                name=output.name,
                state=str(output.state),
                connected=output.connected,
                problem=output.problem,
            )
            for output in reading.outputs
        ],
    )


def source_plugin_out(health: SourceHealth) -> SourcePluginOut:
    reading = health.reading
    searches = health.searches
    return SourcePluginOut(
        name=reading.name,
        museum=health.museum,
        state=reading.state.value,
        reason=reading.reason,
        faults=reading.faults,
        last_fault_at=None if reading.last_fault_at is None else reading.last_fault_at.isoformat(),
        last_fault_age_seconds=health.last_fault_age_seconds,
        last_fault=reading.last_fault,
        unasked=reading.unasked,
        last_unasked_at=None if reading.last_unasked_at is None else reading.last_unasked_at.isoformat(),
        last_unasked_age_seconds=health.last_unasked_age_seconds,
        last_unasked=reading.last_unasked,
        answered=reading.answered,
        searched=0 if searches is None else searches.searched,
        searches_answered=0 if searches is None else searches.answered,
        searches_unasked=0 if searches is None else searches.unasked,
        searches_owed=0 if searches is None else searches.owed,
        last_search_answered_at=(
            None if searches is None or searches.last_answered_at is None else searches.last_answered_at.isoformat()
        ),
        searches_with_images=0 if searches is None else searches.with_images,
        searches_median_latency_seconds=None if searches is None else searches.median_latency_seconds,
        description=health.describe(),
        distribution=reading.identity.distribution,
        version=reading.identity.version,
        api_major=reading.identity.api_major,
        provides=[part.value for part in reading.identity.provides],
    )


def in_review_out(waiting: InReview | None) -> InReviewOut | None:
    return None if waiting is None else InReviewOut(run_id=waiting.run_id, candidate_work_id=waiting.candidate_work_id)


def artist_registry_out(
    view: RegistryView, *, pictured: Callable[[Sequence[str]], str | None], artist_id: str | None = None
) -> ArtistRegistryOut:
    known = view.known
    return ArtistRegistryOut(
        state=str(view.state),
        note=view.note,
        qid=None if known is None else known.qid,
        name=None if known is None else known.name,
        born=None if known is None else known.born,
        died=None if known is None else known.died,
        artist_id=artist_id,
        description=None if known is None else known.description,
        movements=[] if known is None else list(known.movements),
        works=(
            []
            if known is None
            else [
                RegistryWorkOut(
                    qid=entry.qid,
                    title=entry.title,
                    year=entry.year,
                    sitelinks=entry.sitelinks,
                    image=entry.image,
                    image_doubted=entry.image_doubted,
                    held_artwork_ids=list(view.held.get(entry.qid, ())),
                    pictured_artwork_id=pictured(view.held.get(entry.qid, ())),
                    wanted=entry.qid in view.wanted,
                    in_review=in_review_out(view.waiting.get(entry.qid)),
                )
                for entry in known.works
            ]
        ),
        works_total=0 if known is None else known.works_total,
        holdings=([] if known is None else [RegistryHoldingOut(qid=h.qid, name=h.name, works=h.works) for h in known.holdings]),
        candidates=[
            ArtistCandidateOut(
                qid=candidate.person.qid,
                name=candidate.person.label,
                born=candidate.person.born,
                died=candidate.person.died,
                years_agree=candidate.years_agree,
            )
            for candidate in view.candidates
        ],
        unlinked=[
            UnlinkedArtistOut(artist_id=artist.id, name=artist.name, born=artist.born, died=artist.died)
            for artist in view.unlinked
        ],
    )


def candidate_work_out(work: CandidateWork) -> CandidateWorkOut:
    return CandidateWorkOut(
        work_id=work.id,
        artwork_id=work.artwork_id,
        title=work.proposed_title,
        artist=work.proposed_artist,
        rationale=work.rationale,
        provenance=str(work.provenance),
        offered_for_artist=work.offered_for_artist,
        offered_artist_matched=work.offered_artist_matched,
        offered_by=work.offered_by,
        wikidata_qid=work.wikidata_qid,
        verdict=str(work.verdict),
        decided=work.verdict.is_terminal,
        resolution_status=str(work.resolution_status),
        unresolved_reason=None if work.unresolved_reason is None else str(work.unresolved_reason),
        confirmation=str(work.confirmation),
        keep=work.keep,
        not_kept_because=None if work.not_kept_because is None else str(work.not_kept_because),
        not_asked_of=list(work.told_not_asked_of),
        asked_again_at=work.asked_again_at,
    )


def candidate_card_out(view: CandidateView) -> CandidateCardOut:
    return CandidateCardOut(
        work=candidate_work_out(view.work),
        shown=None if view.shown is None else instance_out(view.shown),
        shown_is_on_offer=view.shown_is_on_offer,
        another_on_offer=view.another_on_offer,
        instances_held=view.instances_held,
        instances_surviving=view.instances_surviving,
        held_artwork_id=view.held_artwork_id,
        date_created=view.date_created,
        medium=view.medium,
        registry_image=view.registry_image,
        registry_image_doubted=view.registry_image_doubted,
    )


def instance_out(view: InstanceView) -> InstanceOut:
    image = view.image
    return InstanceOut(
        image_id=image.id,
        work_id=image.candidate_work_id,
        url=image.url,
        provider=image.provider,
        confidence=image.confidence,
        is_selected=image.is_selected,
        rejected=view.rejected,
        rights_status=None if image.rights_status is None else str(image.rights_status),
        selection_rationale=image.selection_rationale,
        shows_picture=image.shows_picture,
        width=image.estimated_width,
        height=image.estimated_height,
        fit=None if view.fit is None else fit_out(view.fit),
        fit_note=view.fit_note,
        # The view's own property. It is not `preview is not None` here, because
        # this surface asks for its pictures by URL and takes none inline — see
        # `InstanceView.preview_available`, which is why that property exists.
        preview_available=view.preview_available,
        preview_note=view.preview_note,
    )


def manifest_out(build: ManifestBuild) -> ManifestOut:
    return ManifestOut(
        wall_id=build.wall.id,
        wall_name=build.wall.name,
        theme=theme_out(build.theme),
        entries=[
            ManifestEntryOut(
                artwork_id=entry.work_id,
                title=entry.label.get("title") or "",
                artist=entry.label.get("artist"),
            )
            for entry in build.entries
        ],
        exclusions=[
            ExclusionOut(
                artwork_id=exclusion.work_id,
                title=exclusion.title,
                reason=str(exclusion.reason),
                detail=exclusion.detail,
            )
            for exclusion in build.exclusions
        ],
        considered=build.considered,
        rotation_interval_seconds=build.rotation_interval_seconds,
        shuffle=build.shuffle,
        arranged=build.arranged,
        # The build's own sentence, not a second one written here: the tool
        # surface states the same fact, and two hand-written versions drift.
        summary=build.summarise(),
    )


def acquisition_out(state: AcquisitionState) -> AcquisitionStateOut:
    return AcquisitionStateOut(
        artwork_id=state.artwork_id,
        phase=str(state.phase),
        failures=state.failures,
        detail=state.detail,
        next_try_at=None if state.next_try_at is None else state.next_try_at.isoformat(),
        since=None if state.since is None else state.since.isoformat(),
        condition=state.condition,
        remedy=state.remedy,
        outcome=None if state.outcome is None else str(state.outcome),
        plugin=state.plugin,
        failed_at=None if state.failed_at is None else state.failed_at.isoformat(),
    )


def reason_out(reason: Reason) -> ReasonOut:
    """Why a work is offered, as every page that offers one carries it."""
    return ReasonOut(kind=str(reason.kind), value=reason.value)


def offered_work_out(offer: Offer) -> OfferedWorkOut:
    """A work not held, as *Beyond* a work and Today's finds both offer one."""
    work = offer.work
    return OfferedWorkOut(
        qid=work.qid,
        title=work.title,
        artist=work.artist,
        artist_qid=work.artist_qid,
        year=work.year,
        image=work.image,
        state=str(offer.state),
        in_review=in_review_out(offer.in_review),
        reasons=[reason_out(reason) for reason in work.reasons],
        picture=None if offer.pixels is None else PictureOut(width=offer.pixels[0], height=offer.pixels[1]),
    )


def beyond_out(view: BeyondView) -> BeyondOut:
    """*Beyond* a work, held or not."""
    return BeyondOut(
        beyond=[offered_work_out(offer) for offer in view.offers],
        state=str(view.state),
        reason=None if view.reason is None else str(view.reason),
        complete=view.complete,
    )
