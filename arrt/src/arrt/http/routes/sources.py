"""The routes for the image sources: their health and what each has yielded."""

from fastapi import APIRouter, Request

from arrt.http.models import SourcesOut, SourceYieldOut, SourceYieldsOut
from arrt.http.routes.common import API_PREFIX
from arrt.http.routes.common import services_of as _services
from arrt.http.routes.shapes import source_plugin_out as _source_plugin
from arrt.library.sources.plugin import API_VERSION

router = APIRouter(prefix=API_PREFIX)


@router.get("/sources")
def get_sources(request: Request) -> SourcesOut:
    """Every installed source plugin, where it came from, and what became of it at startup.

    Settings › Sources reads this: the inventory, where Status reads the same
    plugins for how they are doing. One reading, so the two pages cannot
    describe a plugin differently.
    """
    major, minor = API_VERSION
    return SourcesOut(
        interface_version=f"{major}.{minor}",
        sources=[_source_plugin(each) for each in _services(request).health.observe_sources()],
    )


@router.get("/sources/yields")
def get_source_yields(request: Request) -> SourceYieldsOut:
    """What each installed source plugin has given the library: offered, chosen, only here, median size.

    Status's sources table reads it beside `GET /api/health`'s `sources`. Its own
    route rather than a field of the health reading, because the top bar reads
    that on every page and these are counts across the whole library.
    """
    return SourceYieldsOut(
        sources=[
            SourceYieldOut(
                name=each.provider,
                offered=each.offered,
                chosen=each.chosen,
                only_here=each.only_here,
                median_long_edge=each.median_long_edge,
            )
            for each in _services(request).health.observe_yields()
        ]
    )
