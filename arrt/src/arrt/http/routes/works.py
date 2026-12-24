"""The routes for works: the listing, a work's detail, identity, archive and restore, commentary, mat, placements and pictures."""

from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from arrt.http.models import (
    ArchivedWorksOut,
    BeyondOut,
    ChooseScan,
    FacetGroupOut,
    FacetOptionOut,
    FoundWorkOut,
    HeldSearchOut,
    MatCandidateOut,
    MatCandidatesEstimateOut,
    MatCandidatesOut,
    MatchOut,
    MatColorOut,
    MatPresetOut,
    NoteChangedOut,
    OriginalOut,
    RelatedOut,
    RelatedWorkOut,
    RenditionOut,
    ScanQuestionOut,
    SetCommentary,
    SetIdentity,
    SetNote,
    SetWorkMat,
    SourceOut,
    TextCreditOut,
    ThemeOptionOut,
    WallTimesOut,
    WorkDetailOut,
    WorkFacetOut,
    WorkGetOut,
    WorkLifeOut,
    WorkMatOut,
    WorkPageOut,
    WorkPlacementsOut,
    WorkSelection,
)
from arrt.http.routes.common import API_PREFIX, THUMBNAIL_CACHE_CONTROL, selected_ids, services_of
from arrt.http.routes.shapes import acquisition_out, beyond_out, instant_out, placement_out, reason_out, work_out
from arrt.library.acquisition.preparation import MatCandidatesEstimate, MatRequest, OfferedMats
from arrt.library.services.catalogue import FacetGroup, NoteAsRead, NoteChanged, RenditionView
from arrt.library.services.survey import WorkDossier
from arrt.persistence.records import HistoryEvent, MatColor, Original, Source, TextCredit, WorkFacet
from arrt.programming.display import ThemeCount
from arrt.services import works_filter
from arrt.services.container import Services
from arrt.services.works_filter import FilterOption

router = APIRouter(prefix=API_PREFIX)


@router.get("/works")
def list_works(
    request: Request,
    status: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    artist: Annotated[list[str] | None, Query()] = None,
    movement: Annotated[list[str] | None, Query()] = None,
    era: Annotated[list[str] | None, Query()] = None,
    subject: Annotated[list[str] | None, Query()] = None,
    medium: Annotated[list[str] | None, Query()] = None,
    palette: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
    offset: Annotated[int, Query()] = 0,
    sort: Annotated[str | None, Query()] = None,
    artist_id: Annotated[str | None, Query()] = None,
    theme: Annotated[str | None, Query()] = None,
    fit: Annotated[list[str] | None, Query()] = None,
    not_on_wall: Annotated[bool, Query()] = False,  # noqa: FBT002 -- a query parameter FastAPI passes by name
    shown: Annotated[str | None, Query()] = None,
) -> WorkPageOut:
    """A page of works with the facet controls for exactly this filter.

    `q` is free text; every word must appear somewhere in the work's own text or
    its artist's name. **One repeatable parameter per facet kind** — `?movement=
    Baroque&movement=Rococo` means either, and adding `&era=17th+c.` means both.
    Repeated rather than comma-joined because a facet value may itself contain a
    comma, and a separator a value can hold is a parser that goes wrong on the
    data rather than on the request.

    The six are spelled out rather than gathered from the raw query string:
    FastAPI generates this route's schema from the signature, so a named
    parameter is what makes the filter set discoverable and an unknown one a
    stated refusal instead of a silent no-op.

    `theme` narrows to one theme's works, and every other filter and every facet
    count narrows within it. Two calls composed, as `_theme_detail` composes
    them: Programming names the theme's works, and the Library lists them. An
    unknown theme is refused by name rather than ignored, because ignoring it
    would answer with the whole catalogue labelled as the theme's.

    `fit` narrows to works whose size is in one of the bands named
    (`meets_minimum`, `below_minimum`, or `unknown` for a work with no
    master), `not_on_wall` to works no wall plays now, and `shown` to works
    no wall has shown in a period (`never`, `month`, `quarter`, `year`,
    `works_filter.SHOWN_PERIODS`). Each is counted like a facet, ignoring its
    own selection, and every other count narrows by them
    (`services/works_filter.py`).
    """
    services = services_of(request)
    chosen = {"artist": artist, "movement": movement, "era": era, "subject": subject, "medium": medium, "palette": palette}
    facets = {kind: values for kind, values in chosen.items() if values}
    narrowing = works_filter.narrowing(
        services,
        status=status,
        q=q,
        facets=facets,
        artist_id=artist_id,
        theme=theme,
        fit=fit or [],
        not_on_wall=not_on_wall,
        shown=shown,
    )
    page = services.survey.list_works(
        status=status,
        q=q,
        facets=facets,
        limit=limit,
        offset=offset,
        sort=sort,
        artist_id=artist_id,
        within=narrowing.within(),
        last_shown=narrowing.last_shown,
    )
    # The theme options, counted as the facets are, with the theme's own
    # selection ignored: the Library names what the other filters select, and
    # Programming counts each theme's members among them.
    return WorkPageOut(
        works=[work_out(entry) for entry in page.entries],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
        truncated=page.truncated,
        facets=[_facet_group(group) for group in page.facets],
        themes=[_theme_option(option) for option in services.display.theme_counts(narrowing.among(but="theme"), selected=theme)],
        fits=[_option(option) for option in narrowing.fit_options()],
        not_on_wall=_option(narrowing.off_wall_option()),
        shown=[_option(option) for option in narrowing.shown_options()],
    )


@router.get("/search")
def search_held(request: Request, q: Annotated[str, Query()], limit: Annotated[int | None, Query()] = None) -> HeldSearchOut:
    """What is held that a few half-remembered words fit, each work with what answered.

    `q` here is wider than the listing's: a work also answers by where its artist
    is from, its movements, subjects and colours, and the decade or century it was
    made in. The catalogue alone answers it: no network, and no model.
    """
    services = services_of(request)
    found = services.held_search.find(q, limit=limit)
    cards = services.survey.survey_works([work.work_id for work in found.works])
    return HeldSearchOut(
        works=[
            FoundWorkOut(
                work=work_out(card),
                matched=[MatchOut(kind=str(each.kind), value=each.value) for each in work.matched],
                named=work.named,
            )
            for card, work in zip(cards, found.works, strict=True)
        ],
        total=found.total,
        by_words=found.by_words,
    )


def _option(option: FilterOption) -> FacetOptionOut:
    return FacetOptionOut(value=option.value, count=option.count, selected=option.selected, disabled=option.disabled)


@router.post("/works/archive")
def archive_works(request: Request, body: WorkSelection) -> ArchivedWorksOut:
    """Archive a selection: by id, or every work a filter matches.

    *Select all* on Artworks means every work the filter matches, loaded or
    not, so the filter travels rather than the ids the screen happens to hold.
    One transaction: an id the catalogue does not hold refuses the whole act.
    A work already archived is passed over and counted.
    """
    services = services_of(request)
    ids = selected_ids(services, body)
    archived = services.catalogue.archive_artworks(ids)
    return ArchivedWorksOut(archived=list(archived), already=len(ids) - len(archived))


@router.get("/works/{artwork_id}")
def get_work(request: Request, artwork_id: str) -> WorkDetailOut:
    """One work in full — metadata, artist, sources, renditions and mats, and the Get it came from."""
    services = services_of(request)
    return _work_detail(services, artwork_id)


@router.post("/works/{artwork_id}/wikidata")
def set_work_identity(request: Request, artwork_id: str, body: SetIdentity) -> WorkDetailOut:
    """Say which Wikidata item this work is, or that there is none.

    Answers with the dossier, the shape every act on the Work screen repaints
    from. The matcher never overwrites what is set here (`identity.py`).
    """
    services = services_of(request)
    services.identity.set_work_identity(artwork_id, body.qid)
    return _work_detail(services, artwork_id)


@router.post("/works/{artwork_id}/scan")
def choose_scan(request: Request, artwork_id: str, body: ChooseScan) -> WorkDetailOut:
    """Answer whether a scan in question is the right one, or name the one to fetch in its place.

    Fetches nothing in the request, as a retry does not. Refused for a work nothing is asked about.
    """
    services = services_of(request)
    services.kept_scans.choose(artwork_id, body.image_id)
    return _work_detail(services, artwork_id)


@router.post("/works/{artwork_id}/archive")
def archive_work(request: Request, artwork_id: str) -> WorkDetailOut:
    """Take a work out of circulation, keeping its record and its mat history.

    **Archive rather than delete, and the noun in the path is the whole point.**
    `Artwork.status` has two values and restoration is permitted, so there is no
    route here that destroys a work; `information-architecture.md` argues the
    label follows the route, and the control this binds to reads *Archive*.

    The work stays in every theme that holds it — membership is curatorial and
    readiness is technical — and every wall's feed loses it as the archive
    lands. A standing pin naming this work is withdrawn in the same
    transaction, without advancing the sequence; both rules belong to the
    catalogue service and are not restated here.

    Returns the dossier, which is the same shape `GET /api/works/{id}` answers
    with: the interesting change is the work's whole state, the screen that
    archives is the screen that shows it, and a slimmer body would send that
    screen straight back for the rest. The read-back-after-mutate departure the
    theme routes take, for the same reason.
    """
    services = services_of(request)
    services.catalogue.archive_artwork(artwork_id)
    return _work_detail(services, artwork_id)


@router.post("/works/{artwork_id}/restore")
def restore_work(request: Request, artwork_id: str) -> WorkDetailOut:
    """Return an archived work to circulation.

    The undo of `archive_work`, and its existence is what makes archiving an
    ordinary act rather than a destructive one. Every wall hanging a theme that
    holds the work takes it back as the restore lands, if it can be shown.
    """
    services = services_of(request)
    services.catalogue.restore_artwork(artwork_id)
    return _work_detail(services, artwork_id)


@router.post("/works/{artwork_id}/commentary")
def set_work_commentary(request: Request, artwork_id: str, body: SetCommentary) -> WorkDetailOut:
    """Write a work's commentary, its label's own line, or clear it with null.

    Answers with the dossier, as every act on the Work page does. Every wall
    carrying the work is sent the new label once the write lands; the trim, the
    cap and the announcement are the service's (`CatalogueService.set_commentary`).
    """
    services = services_of(request)
    services.catalogue.set_commentary(artwork_id, body.commentary)
    return _work_detail(services, artwork_id)


@router.get("/works/{artwork_id}/mat")
def get_work_mat(request: Request, artwork_id: str) -> WorkMatOut:
    """The Work page's mat control: the current mat, the presets, and what re-deriving would give."""
    return _work_mat(services_of(request), artwork_id)


@router.post("/works/{artwork_id}/mat")
def set_work_mat(request: Request, artwork_id: str, body: SetWorkMat) -> WorkMatOut:
    """Choose a work's mat: a preset, recorded as the curator's, or the derivation,
    recorded as `derived`. Free either way, and the previous colour is kept.

    Read-back-after-mutate, so the control repaints from what was recorded.
    """
    services = services_of(request)
    services.preparation.set_work_mat(
        artwork_id,
        MatRequest.named(preset=body.preset, derived=body.derive, offer_id=body.offer_id, index=body.index),
    )
    return _work_mat(services, artwork_id)


@router.get("/works/{artwork_id}/mat/candidates/estimate")
def estimate_mat_candidates(request: Request, artwork_id: str) -> MatCandidatesEstimateOut:
    """What *Ask for three…* would cost for this work, and whether it can be asked. Free: asks nothing."""
    return _candidates_estimate(services_of(request).preparation.mat_candidates_estimate(artwork_id))


@router.post("/works/{artwork_id}/mat/candidates")
def offer_mat_candidates(request: Request, artwork_id: str) -> MatCandidatesOut:
    """Ask the vision model for three mat colours to preview and pick from. Spends, and records only the spend."""
    return _offered(services_of(request).preparation.offer_mat_candidates(artwork_id))


def _work_mat(services: Services, artwork_id: str) -> WorkMatOut:
    offer = services.preparation.mat_offer(artwork_id)
    return WorkMatOut(
        current=None if offer.current is None else _mat_color(offer.current),
        presets=[MatPresetOut(key=preset.key, label=preset.label, hex_rgb=preset.hex_rgb) for preset in offer.presets],
        derived_hex_rgb=offer.derived_hex_rgb,
        candidates_estimate=_candidates_estimate(offer.candidates_estimate),
    )


def _candidates_estimate(estimate: MatCandidatesEstimate) -> MatCandidatesEstimateOut:
    return MatCandidatesEstimateOut(
        estimated_cost_usd=str(estimate.cost_usd),
        tier=estimate.tier.value,
        basis=estimate.basis,
        available=estimate.available,
        note=estimate.note,
    )


def _offered(offer: OfferedMats) -> MatCandidatesOut:
    return MatCandidatesOut(
        offer_id=offer.offer_id,
        artwork_id=offer.artwork_id,
        candidates=[
            MatCandidateOut(index=index, hex_rgb=c.hex_rgb, reason=c.reason, lifted_from=c.lifted_from)
            for index, c in enumerate(offer.candidates)
        ],
        model_id=offer.model_id,
        cost_usd=str(offer.cost_usd),
        expires_at=offer.expires_at.isoformat(),
    )


@router.get("/works/{artwork_id}/placements")
def work_placements(request: Request, artwork_id: str) -> WorkPlacementsOut:
    """Where a held work is: every theme holding it with the walls hanging each, and whether it is kept off every wall.

    Selections (hidden themes) are included, because a selection is how a work
    hangs on a wall by itself. The Work page's state strip reads this, and an
    agent reaches the same facts through `art_theme`'s `list`, `get` and
    `kept_off`. Refused for a work the catalogue does not hold.
    """
    services = services_of(request)
    services.catalogue.get_artwork(artwork_id)
    placements = services.display.placements_of(artwork_id)
    return WorkPlacementsOut(
        artwork_id=artwork_id,
        themes=[placement_out(placement) for placement in placements.themes],
        excluded_at=None if placements.exclusion is None else placements.exclusion.excluded_at.isoformat(),
    )


@router.get("/works/{artwork_id}/thumbnail", response_class=FileResponse)
def get_thumbnail(
    request: Request,
    artwork_id: str,
    size: Annotated[Literal["tile", "large"], Query()] = "tile",
) -> Response:
    """A small copy of the work itself, drawn from its master, generated on first ask.

    What a library tile shows: the work at its own aspect, never the wall
    render's mat and bars, which are the wall's and appear only on the Work
    page (`get_wall_preview`). `size=large` is the same bare work in a box sharp
    across Walls' lead picture on a 2x screen (`LARGE_THUMBNAIL_MAX_EDGE_PX`).
    Any other value is refused rather than read as the default, so a misspelt
    request is not quietly answered small.
    """
    return _revalidated_file(request, services_of(request).thumbnails.thumbnail(artwork_id, large=size == "large"))


@router.get("/works/{artwork_id}/wall-preview", response_class=FileResponse)
def get_wall_preview(request: Request, artwork_id: str) -> Response:
    """The work at a size the Work page's column draws sharply, drawn from its master."""
    return _revalidated_file(request, services_of(request).thumbnails.wall_preview(artwork_id))


def _revalidated_file(request: Request, path: Path) -> Response:
    """A cached image, answered with a 304 when the client already holds it.

    **The conditional check is done here because nothing else does it.**
    `FileResponse` *sets* an `ETag` and never *reads* one — only Starlette's
    `StaticFiles` compares them, and these files are generated rather than
    served from a directory. Without this, `no-cache` means every repaint of a
    forty-card grid re-downloads every thumbnail; with it, it costs forty empty
    304s. Passing `stat_result` makes the header available before the response
    is sent and, more importantly, means the value compared against is the one
    Starlette itself would have produced rather than a second implementation of
    its formula.
    """
    headers = {"Cache-Control": THUMBNAIL_CACHE_CONTROL}
    response = FileResponse(path, media_type="image/jpeg", headers=headers, stat_result=path.stat())
    etag = response.headers.get("etag")
    if etag is not None and _matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers={**headers, "ETag": etag})
    return response


def _matches(header: str | None, etag: str) -> bool:
    """Whether an `If-None-Match` header already covers this thumbnail.

    Three cases, all of them real rather than defensive:

    * **A list of tags.** A client that has seen two versions of a URL may offer
      both, so comparing the raw header against one tag would miss a match it was
      handed.
    * **`*`.** RFC 9110 makes it match any current representation. By the time
      this is asked the file exists — `thumbnail()` returned its path — so there
      is one, and the answer is yes.
    * **The weak marker.** `W/"abc"` and `"abc"` are the same tag for a weak
      comparison, which is what a conditional GET performs.

    Stated as three cases because a docstring that describes the `*` one without
    implementing it is exactly the defect `_revalidated_file`'s conditional
    check exists to prevent.
    """
    if not header:
        return False
    offered = {tag.strip() for tag in header.split(",")}
    if "*" in offered:
        return True
    return etag in {tag.removeprefix("W/") for tag in offered}


def _theme_option(option: ThemeCount) -> ThemeOptionOut:
    return ThemeOptionOut(
        theme_id=option.theme.id,
        name=option.theme.name,
        count=option.count,
        selected=option.selected,
        disabled=option.disabled,
    )


def _work_detail(services: Services, artwork_id: str) -> WorkDetailOut:
    """The work in full, as every route answering with one answers: its dossier and the Get it came from."""
    dossier = services.survey.get_work(artwork_id)
    answer = _dossier(dossier, services.catalogue.get_that_brought(artwork_id))
    question = services.kept_scans.question_about(artwork_id)
    if question is not None:
        answer = answer.model_copy(update={"scan_question": ScanQuestionOut(work_id=question.work_id)})
    note = services.catalogue.work_note(artwork_id)
    if note is None:
        return answer
    return answer.model_copy(update={"note": note.text, "note_updated_at": note.updated_at.isoformat()})


def _dossier(dossier: WorkDossier, brought: HistoryEvent | None) -> WorkDetailOut:
    return WorkDetailOut(
        work=work_out(dossier.survey),
        original=None if dossier.original is None else _original(dossier.original),
        sources=[_source(source) for source in dossier.sources],
        renditions=[_rendition(view) for view in dossier.renditions],
        mat_colors=[_mat_color(mat) for mat in dossier.mat_colors],
        facets=[_facet(facet) for facet in dossier.facets],
        acquisition=None if dossier.acquisition is None else acquisition_out(dossier.acquisition),
        get=(
            None
            if brought is None or brought.run_id is None
            else WorkGetOut(run_id=brought.run_id, accepted_at=brought.occurred_at.isoformat())
        ),
        description_credit=_credit(dossier.survey.detail.artwork.description_credit),
    )


def _credit(credit: TextCredit | None) -> TextCreditOut | None:
    return None if credit is None else TextCreditOut(source=credit.source, url=credit.url, licence=credit.licence)


def _facet(facet: WorkFacet) -> WorkFacetOut:
    return WorkFacetOut(
        kind=str(facet.kind),
        value=facet.value,
        derivation=str(facet.derivation),
        source_note=facet.source_note,
        value_qid=facet.value_qid,
    )


def _facet_group(group: FacetGroup) -> FacetGroupOut:
    return FacetGroupOut(
        kind=str(group.kind),
        options=[
            FacetOptionOut(value=option.value, count=option.count, selected=option.selected, disabled=option.disabled)
            for option in group.options
        ],
        total_values=group.total_values,
        # The group's own property rather than `len(options) < total_values`
        # recomputed here, so a client and the service cannot disagree about
        # whether a rail is showing everything.
        truncated=group.truncated,
    )


def _original(original: Original) -> OriginalOut:
    return OriginalOut(
        relative_path=original.relative_path,
        width=original.width,
        height=original.height,
        byte_size=original.byte_size,
        content_hash=original.content_hash,
    )


def _source(source: Source) -> SourceOut:
    return SourceOut(
        source_id=source.id,
        url=source.url,
        provider=source.provider,
        source_class=str(source.source_class),
        acquisition_method=str(source.acquisition_method),
        rights_status=str(source.rights_status),
        is_primary=source.is_primary,
        confidence=source.confidence,
        selection_rationale=source.selection_rationale,
        last_fetch_status=None if source.last_fetch_status is None else str(source.last_fetch_status),
        last_fetched_at=source.last_fetched_at,
    )


def _rendition(view: RenditionView) -> RenditionOut:
    return RenditionOut(
        rendition_id=view.rendition.id,
        kind=str(view.rendition.kind),
        target_width=view.rendition.target_width,
        target_height=view.rendition.target_height,
        relative_path=view.rendition.relative_path,
        stale=view.stale,
        generated_at=view.rendition.generated_at.isoformat(),
    )


def _mat_color(mat: MatColor) -> MatColorOut:
    return MatColorOut(
        hex_rgb=mat.hex_rgb,
        method=str(mat.method),
        is_current=mat.is_current,
        reason=mat.reason,
        chosen_at=mat.chosen_at.isoformat(),
    )


@router.put("/works/{artwork_id}/note", response_model=WorkDetailOut, responses={409: {"model": NoteChangedOut}})
def set_work_note(request: Request, artwork_id: str, body: SetNote) -> WorkDetailOut | JSONResponse:
    """Write or clear the person's private note on a work; a 409 with the note there now, where it is not the one replaced."""
    services = services_of(request)
    replacing = NoteAsRead(updated_at=body.replaces) if "replaces" in body.model_fields_set else None
    try:
        services.catalogue.set_note(artwork_id, body.note, replacing=replacing)
    except NoteChanged as changed:
        now = changed.current
        return JSONResponse(
            status_code=409,
            content=NoteChangedOut(
                error=str(changed),
                note=None if now is None else now.text,
                note_updated_at=None if now is None else now.updated_at.isoformat(),
            ).model_dump(),
        )
    return _work_detail(services, artwork_id)


@router.get("/works/{artwork_id}/picture", response_class=FileResponse)
def get_picture(request: Request, artwork_id: str) -> Response:
    """The largest copy the walls are given, the presentation master, streamed from disk."""
    return _revalidated_file(request, services_of(request).thumbnails.picture(artwork_id))


@router.get("/works/{artwork_id}/related")
def get_related_works(request: Request, artwork_id: str) -> RelatedOut:
    """The held works to go to from this one, each with what they share. The catalogue alone answers it."""
    services = services_of(request)
    related = services.related.related(artwork_id)
    cards = services.survey.survey_works([found.work_id for found in related])
    return RelatedOut(
        related=[
            RelatedWorkOut(work=work_out(card), reasons=[reason_out(reason) for reason in found.reasons])
            for card, found in zip(cards, related, strict=True)
        ]
    )


@router.get("/works/{artwork_id}/life")
def get_work_life(request: Request, artwork_id: str) -> WorkLifeOut:
    """When the work came, and when and where it has hung."""
    life = services_of(request).life.life_of(artwork_id)
    return WorkLifeOut(
        added_at=life.added_at.isoformat(),
        first_hung_at=instant_out(life.first_hung_at),
        last_hung_at=instant_out(life.last_hung_at),
        times_hung=life.times_hung,
        walls=[WallTimesOut(wall_id=wall.wall_id, name=wall.name, times=wall.times) for wall in life.walls],
        counted_since=instant_out(life.counted_since),
    )


@router.get("/works/{artwork_id}/beyond")
def get_beyond_work(request: Request, artwork_id: str) -> BeyondOut:
    """The works not held that this one leads to: by its artist, in its movement and of its subjects.

    Asks the registry, so it is asked after the page is drawn; it answers within
    `beyond.ANSWER_WITHIN_SECONDS` with what came back.
    """
    return beyond_out(services_of(request).beyond.from_held(artwork_id))
