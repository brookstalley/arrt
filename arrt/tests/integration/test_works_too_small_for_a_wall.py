"""Which held works do not fill a wall, as `art_scans`' `small` answers it: the Library's sizes by Programming's screens.

A 4K wall's box for a work is 3580 x 1880 px (`adequacy.box`): a work is as small as the
longer of its two reaches across that, and one that touches either side fills it.
"""

import json

import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from arrt.persistence.records import AcquisitionMethod, FetchStatus, RightsStatus, SourceClass


@pytest.fixture
def hold(services):
    """Hold a work at a size, or with no picture at all; its id."""

    def _hold(title: str, size: tuple[int, int] | None, *, artist: str | None = None) -> str:
        catalogue = services.catalogue
        maker = None if artist is None else catalogue.add_artist(name=artist).id
        work = catalogue.add_artwork(title=title, artist_id=maker)
        if size is not None:
            source = catalogue.add_source(
                artwork_id=work.id,
                url=f"https://museum.example/{work.id}.jpg",
                provider="smk",
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DIRECT_HTTP,
                rights_status=RightsStatus.PUBLIC_DOMAIN,
                is_primary=True,
            )
            catalogue.record_original(
                artwork_id=work.id,
                source_id=source.id,
                path=f"raw/{work.id}.jpg",
                width=size[0],
                height=size[1],
                byte_size=1,
                content_hash=work.id,
                fetch_status=FetchStatus.OK,
            )
        return work.id

    return _hold


@pytest.fixture
def screen(services, shared_clock):
    """Report a wall's screen, as its Player's heartbeat does."""

    def _screen(wall_id: str, width: int, height: int) -> None:
        now = shared_clock().isoformat()
        services.display.record_heartbeat(
            wall_id,
            {
                "schema": {"major": 1, "minor": 2},
                "reported_at": now,
                "current_work_id": None,
                "capabilities": {
                    "screen": {"width_px": width, "height_px": height},
                    "backend": "framebuffer",
                    "label_modes": ["none"],
                    "manifest_majors": [2, 1],
                },
            },
        )

    return _screen


async def small(server_url: str) -> dict:
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("art_scans", {"action": "small"})
    assert result.isError is not True, result.content[0].text
    return json.loads(result.content[0].text)


async def test_the_works_that_do_not_fill_the_wall_are_listed_smallest_first(
    server_url, services, hold, screen, wall_id, a_player_shows_the_wall
):
    screen(wall_id, 3840, 2160)
    name = services.display.get_wall(wall_id).name
    almost = hold("Almost", (3579, 1000))
    tiny = hold("Tiny", (358, 100), artist="Ejler Bille")
    tall = hold("Tall", (500, 940))
    hold("As wide as the box", (3580, 400))
    hold("As tall as the box", (900, 1880))
    hold("No picture yet", None)

    said = await small(server_url)

    assert [(work["artwork_id"], work["walls"]) for work in said["works"]] == [
        (tiny, [{"wall": name, "fills_percent": 10}]),
        (tall, [{"wall": name, "fills_percent": 50}]),
        # Rounded down: a work a pixel short is listed, and never as filling the wall.
        (almost, [{"wall": name, "fills_percent": 99}]),
    ]
    assert said["works"][0] == {
        "artwork_id": tiny,
        "title": "Tiny",
        "artist": "Ejler Bille",
        "width": 358,
        "height": 100,
        "walls": [{"wall": name, "fills_percent": 10}],
    }
    assert (said["total"], said["held"]) == (3, 5)
    assert said["notice"] == f"Judged against the screens of {name}. action='look' asks the museums for bigger scans of these."


async def test_an_archived_work_is_not_one_to_improve(server_url, services, hold, screen, wall_id, a_player_shows_the_wall):
    screen(wall_id, 3840, 2160)
    services.catalogue.archive_artwork(hold("Put away", (358, 100)))
    hold("Big enough", (4000, 3000))

    said = await small(server_url)

    assert (said["works"], said["total"], said["held"]) == ([], 0, 1)
    assert said["notice"].endswith("Every work with a picture fills every wall judged.")


async def test_each_wall_is_judged_by_its_own_screen_and_one_with_none_is_named(
    server_url, services, hold, screen, wall_id, a_player_shows_the_wall
):
    first = services.display.get_wall(wall_id).name
    silent = services.display.add_wall(name="Attic").name
    screen(wall_id, 1920, 1080)
    # The box of a 1080p wall is 1790 x 940: this fills it, and would not fill a 4K one.
    hold("Fine here", (1790, 900))
    short = hold("Short here", (895, 400))

    said = await small(server_url)

    assert [(work["artwork_id"], work["walls"]) for work in said["works"]] == [(short, [{"wall": first, "fills_percent": 50}])]
    assert f"Not judged, having reported no screen lately: {silent}." in said["notice"]


async def test_with_no_screen_reported_a_4k_television_stands_in_and_the_answer_says_so(server_url, hold):
    half = hold("Half", (1790, 900))

    said = await small(server_url)

    assert [(work["artwork_id"], work["walls"]) for work in said["works"]] == [(half, [{"wall": None, "fills_percent": 50}])]
    assert said["notice"].startswith("No wall has reported its screen lately, so works were judged against a 4K television.")
    assert "Not judged" not in said["notice"]
