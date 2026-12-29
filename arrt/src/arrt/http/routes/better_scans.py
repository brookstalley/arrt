"""The routes for a better scan of a work already held: look, compare, take one, and go back."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse

from arrt.http.models import BetterScanOut, BetterScansListOut, BetterScansOut, EarlierImageOut, TakeBetterScan
from arrt.http.routes.common import API_PREFIX, PREVIEW_CACHE_CONTROL, services_of
from arrt.library.services.better_scans import BetterScan, BetterScans

router = APIRouter(prefix=API_PREFIX)

#: What a browser is told when a picture's key is not one the work's last search found.
LOOK_AGAIN: str = "This picture is not part of the last search for a better scan of this work. Look again."


@router.get("/better-scans")
def list_better_scans(request: Request, artwork_id: Annotated[list[str], Query()]) -> BetterScansListOut:
    """The read below for several works at once, each named by its own `artwork_id`: what Ask's card polls."""
    known = services_of(request).better_scans.of_each(artwork_id)
    return BetterScansListOut(works=[better_scans_out(each) for each in known])


@router.get("/works/{artwork_id}/better-scans")
def get_better_scans(request: Request, artwork_id: str) -> BetterScansOut:
    """What is known of better scans of this work, and the earlier picture it can go back to. Asks nothing of anybody."""
    return better_scans_out(services_of(request).better_scans.of(artwork_id))


@router.post("/works/{artwork_id}/better-scans")
def look_for_better_scans(request: Request, artwork_id: str) -> BetterScansOut:
    """Start asking the museums for a bigger scan of this work. Free, and answers at once: the page polls the read above."""
    return better_scans_out(services_of(request).better_scans.look_for([artwork_id])[0])


@router.post("/works/{artwork_id}/better-scans/{key}")
def take_better_scan(request: Request, artwork_id: str, key: str, body: TakeBetterScan) -> BetterScansOut:
    """Fetch this scan in place of the picture held, if it comes back whole and bigger.

    Fetches nothing in the request: the work goes to the front of the acquisition
    queue. One that needs comparing is a 400 unless `compared` says the curator has.
    """
    return better_scans_out(services_of(request).better_scans.take(artwork_id, key, compared=body.compared))


@router.get("/works/{artwork_id}/better-scans/{key}/picture", response_class=Response)
def get_better_scan_picture(
    request: Request,
    artwork_id: str,
    key: str,
    size: Annotated[Literal["card", "large"], Query()] = "card",
) -> Response:
    """The preview of a scan the last search found, by the key it answered with; any other key is a 404."""
    rendered = services_of(request).better_scans.picture(artwork_id, key, enlarged=size == "large")
    if rendered is None:
        return JSONResponse(status_code=404, content={"error": LOOK_AGAIN})
    return Response(content=rendered.data, media_type=rendered.media_type, headers={"Cache-Control": PREVIEW_CACHE_CONTROL})


@router.post("/works/{artwork_id}/earlier-image")
def use_earlier_image(request: Request, artwork_id: str) -> BetterScansOut:
    """Hold the picture this work held before its last replacement, keeping the one it holds now to go back to."""
    return better_scans_out(services_of(request).better_scans.go_back(artwork_id))


def better_scans_out(known: BetterScans) -> BetterScansOut:
    held, before = known.held, known.before
    return BetterScansOut(
        artwork_id=known.artwork_id,
        title=known.title,
        state=str(known.state),
        note=known.note,
        width=None if held is None else held.width,
        height=None if held is None else held.height,
        content_hash=None if held is None else held.content_hash,
        scans=[_scan(scan) for scan in known.scans],
        left_out=known.left_out,
        silent=list(known.silent),
        looked_at=None if known.looked_at is None else known.looked_at.isoformat(),
        earlier=(
            None
            if before is None
            else EarlierImageOut(width=before.width, height=before.height, replaced_at=before.replaced_at.isoformat())
        ),
    )


def _scan(scan: BetterScan) -> BetterScanOut:
    found = scan.judged.found
    return BetterScanOut(
        key=scan.key,
        provider=found.provider,
        url=found.url,
        title=found.title,
        artist=found.artist,
        width=scan.width,
        height=scan.height,
        same_picture=scan.same_picture,
        needs_comparing=scan.needs_comparing,
        progress=str(scan.progress),
        detail=scan.detail,
    )
