"""The routes that read the registry (Wikidata) about an artist, a work or a look at one."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse

from arrt.http.models import (
    ArtistRegistryOut,
    AskedForOut,
    BeyondOut,
    LookOut,
    LookPictureOut,
    LookSourceOut,
    RegistryCreatorOut,
    RegistryHolderOut,
    RegistryPersonFoundOut,
    RegistrySearchOut,
    RegistryWorkFoundOut,
    RegistryWorkMatOut,
    RegistryWorkPageOut,
    SimilarArtistOut,
    SimilarArtistsOut,
)
from arrt.http.routes.common import API_PREFIX, PREVIEW_CACHE_CONTROL, services_of
from arrt.http.routes.shapes import artist_registry_out, beyond_out, fit_out, in_review_out
from arrt.library.services.look import LookPicture, LookView, SourceLook

router = APIRouter(prefix=API_PREFIX)


@router.get("/registry/artists/{qid}")
def get_registry_artist(request: Request, qid: str) -> ArtistRegistryOut:
    """What Wikidata knows about an artist reached by QID, whether or not the library holds them.

    The same shape and states as an artist's `/registry`, but `no_identity` cannot
    occur. When the library holds an artist with this QID, `state` is `held`,
    `artist_id` names them, the page goes there instead, and the registry is not
    asked. A malformed QID is a 400.
    """
    held, view = services_of(request).artists.registry_view_by_qid(qid)
    return artist_registry_out(view, artist_id=held, pictured=services_of(request).catalogue.pictured)


@router.get("/registry/search")
def search_registry(
    request: Request,
    q: Annotated[str, Query()] = "",
    prefix: Annotated[bool, Query()] = False,  # noqa: FBT002 -- a query parameter FastAPI passes by name
    wide: Annotated[bool, Query()] = False,  # noqa: FBT002 -- a query parameter FastAPI passes by name
) -> RegistrySearchOut:
    """Wikidata's artists and works for a few typed words, the other half of the top-bar search.

    `prefix=true` reads the last word as the start of one, as the typeahead does
    mid-word; `wide=true` returns the results page's longer lists. Always a 200:
    `state` says whether anything was asked and what the registry did.
    Kept per query for a week, across restarts; a failure is not.
    """
    found = services_of(request).registry_search.search(q, prefix=prefix, wide=wide)
    held_artists, held_works = found.held_artists, found.held_works
    return RegistrySearchOut(
        state=str(found.state),
        note=found.note,
        artists=[
            RegistryPersonFoundOut(
                qid=p.qid,
                name=p.label,
                born=p.born,
                died=p.died,
                artist_id=held_artists.get(p.qid),
                in_review=in_review_out(found.waiting_artists.get(p.qid)),
            )
            for p in found.artists
        ],
        works=[
            RegistryWorkFoundOut(
                qid=w.qid,
                title=w.title,
                year=w.year,
                named=w.named,
                sitelinks=w.sitelinks,
                image=w.image,
                image_doubted=w.image_doubted,
                creator=(
                    None
                    if w.creator is None
                    else RegistryCreatorOut(qid=w.creator.qid, name=w.creator.name, artist_id=held_artists.get(w.creator.qid))
                ),
                held_artwork_ids=list(held_works.get(w.qid, ())),
                pictured_artwork_id=found.pictured_works.get(w.qid),
                wanted=w.qid in found.wanted_works,
                in_review=in_review_out(found.waiting_works.get(w.qid)),
            )
            for w in found.works
        ],
    )


@router.get("/registry/artists/{qid}/similar")
def get_similar_artists(request: Request, qid: str) -> SimilarArtistsOut:
    """*Similar artists* for the Artist page, by the artist's QID, held or not.

    Asked after the page is drawn: the query takes one to seven seconds. Always a
    200 for a well-formed QID; a malformed one is a 400.
    """
    view = services_of(request).artists.similar(qid)
    return SimilarArtistsOut(
        state=str(view.state),
        note=view.note,
        artists=[
            SimilarArtistOut(qid=p.qid, name=p.name, born=p.born, died=p.died, images=p.images, artist_id=view.held.get(p.qid))
            for p in view.people
        ],
    )


@router.get("/registry/works/{qid}")
def get_registry_work(request: Request, qid: str) -> RegistryWorkPageOut:
    """One work as Wikidata knows it, and the library's works that are it, for the Work page by QID.

    Always a 200 for a well-formed QID: `state` says what the registry did, and
    `held_artwork_ids` is filled whatever it did. A malformed QID is a 400.
    """
    view = services_of(request).registry_works.view(qid)
    known = view.known
    return RegistryWorkPageOut(
        state=str(view.state),
        note=view.note,
        qid=qid,
        title=None if known is None else known.title,
        year=None if known is None else known.year,
        sitelinks=None if known is None else known.sitelinks,
        image=None if known is None else known.image,
        image_doubted=known is not None and known.image_doubted,
        creators=(
            []
            if known is None
            else [RegistryCreatorOut(qid=c.qid, name=c.name, artist_id=view.artists.get(c.qid)) for c in known.creators]
        ),
        media=[] if known is None else list(known.media),
        holders=(
            [] if known is None else [RegistryHolderOut(qid=h.qid, name=h.name, inventory=h.inventory) for h in known.holders]
        ),
        held_artwork_ids=list(view.held),
        wanted=view.wanted,
        asked=None if view.asked is None else AskedForOut(run_id=view.asked.run_id, work_id=view.asked.candidate_work_id),
        height_cm=view.height_cm,
        width_cm=view.width_cm,
        image_width=None if view.image_size is None else view.image_size.width,
        image_height=None if view.image_size is None else view.image_size.height,
        fit=None if view.fit is None else fit_out(view.fit),
    )


@router.get("/registry/works/{qid}/mat")
def get_registry_work_mat(request: Request, qid: str) -> RegistryWorkMatOut:
    """The mat of the picture Wikidata names for the work, by the rule that gives a held work its mat "from the picture".

    Asked after the picture is on the page: a small copy is read from Commons the
    first time, and the answer kept. Null where there is no picture, it cannot be
    read, or it did not come within six seconds. A malformed QID is a 400.
    """
    return RegistryWorkMatOut(mat=services_of(request).picture_mats.mat(qid))


#: What a browser is told when a picture key is not one a work's current look
#: names: another work's, a refused find's, or one from a look no longer kept.
LOOK_AGAIN: str = "This picture is not part of a current look at this work. Look again."


@router.get("/registry/works/{qid}/look")
def get_registry_work_look(request: Request, qid: str) -> LookOut:
    """What every image source holds of the work, asked before any Get.

    Starts the asking, or joins it, and answers at once with each source's
    state: the page polls while `state` is `asking`. Nothing is written to the
    catalogue. A malformed QID is a 400.
    """
    return _look(services_of(request).look.look(qid))


@router.get("/registry/works/{qid}/look/pictures/{key}", response_class=Response)
def get_registry_work_look_picture(
    request: Request,
    qid: str,
    key: str,
    size: Annotated[Literal["card", "large"], Query()] = "card",
) -> Response:
    """A picture the work's current look found, from the picture store.

    `key` is one the look's answer names, never a URL: any other key, or one
    from a look no longer kept, is a 404 saying to look again. A key the look
    names whose picture could not be kept is a 400, as a review card's is.
    `size` is the review card's: `card`, or `large` for the enlarged view.
    """
    rendered = services_of(request).look.picture(qid, key, enlarged=size == "large")
    if rendered is None:
        return JSONResponse(status_code=404, content={"error": LOOK_AGAIN})
    return Response(content=rendered.data, media_type=rendered.media_type, headers={"Cache-Control": PREVIEW_CACHE_CONTROL})


def _look(view: LookView) -> LookOut:
    return LookOut(
        qid=view.qid,
        state=str(view.state),
        note=view.note,
        held_artwork_ids=list(view.held),
        sources=[_look_source(source) for source in view.sources],
        pictures=[_look_picture(picture) for picture in view.pictures],
    )


def _look_source(source: SourceLook) -> LookSourceOut:
    return LookSourceOut(
        provider=source.provider,
        state=str(source.state),
        found=len(source.pictures),
        refusals=sorted(str(reason) for reason in source.refusals),
        answered_at=None if source.answered_at is None else source.answered_at.isoformat(),
        retry_at=None if source.retry_at is None else source.retry_at.isoformat(),
    )


def _look_picture(picture: LookPicture) -> LookPictureOut:
    judged = picture.judged
    found = judged.found
    return LookPictureOut(
        key=picture.key,
        provider=found.provider,
        url=found.url,
        title=found.title,
        artist=found.artist,
        width=found.estimated_width,
        height=found.estimated_height,
        fit=fit_out(judged.fit),
        below_minimum=judged.below_minimum,
        confidence=judged.confidence,
        rights_status=None if found.rights_status is None else str(found.rights_status),
        selection_rationale=judged.rationale,
        shows_picture=picture.shows_picture,
    )


@router.get("/registry/works/{qid}/beyond")
def get_beyond_registry_work(request: Request, qid: str) -> BeyondOut:
    """The works not held that a work Wikidata knows leads to, as a held work's `/beyond`. A malformed QID is a 400."""
    return beyond_out(services_of(request).beyond.from_registry(qid))
