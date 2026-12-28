"""The route for the manifest a Player reads, and the shaping of one."""

from typing import Annotated

from fastapi import APIRouter, Query, Request

from arrt.http.models import ManifestOut
from arrt.http.routes.common import API_PREFIX, services_of
from arrt.http.routes.shapes import manifest_out

router = APIRouter(prefix=API_PREFIX)


@router.get("/manifest")
def get_manifest(
    request: Request,
    wall_id: Annotated[str, Query()],
    theme_id: Annotated[str | None, Query()] = None,
) -> ManifestOut:
    """What a theme would put on one wall, and every work it would leave off.

    Evaluates without writing, so a curator can ask what would happen before
    changing what is on the wall. The wall is required and the theme is not:
    exclusions belong to a wall once two walls can hang different themes, and the
    theme defaults to whatever is already hanging there.
    """
    return manifest_out(services_of(request).display.build_manifest(wall_id, theme_id))
