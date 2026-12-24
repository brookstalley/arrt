"""Walls' read of what a wall showed last and what comes next, over both surfaces.

`GET /api/walls` and `art_display(action='walls')` describe the same wall, so each
case reads both through a booted server and asks that they agree, value for
value, as well as that the value is right. The showings are kept the way a
Player's heartbeat keeps them (`DisplayService.record_heartbeat`), and the
schedule is the one hanging a theme publishes.
"""

import json
from datetime import datetime, timedelta

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from unit.test_surface_parity import WALL_RENAMES, check_renamed, in_http_names

from arrt.programming.manifest.v2 import read_published


def _services_clock() -> datetime:
    raise AssertionError("the services' clock is read only inside a test (`_now_is_the_services`)")


@pytest.fixture(autouse=True)
def _now_is_the_services(shared_clock, monkeypatch):
    """`_now` reads the services' clock (`shared_clock`), so what a test writes beside them is on their time."""
    monkeypatch.setitem(globals(), "_services_clock", shared_clock)


def _now() -> datetime:
    return _services_clock()


#: Not a multiple of the schedule's slot, so no step lands on a boundary.
MINUTE = timedelta(seconds=61)
#: Each work's slot on the wall, long enough that no test crosses one while it runs.
SLOT = 600


async def _mcp_walls(server_url):
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("art_display", {"action": "walls"})
    assert not result.isError
    return {wall["wall_id"]: wall for wall in json.loads(result.content[0].text)["walls"]}


def _http_walls(server_url):
    walls = httpx.get(server_url + "/api/walls", timeout=30.0).json()["walls"]
    return {wall["wall_id"]: wall for wall in walls}


#: Which of `test_surface_parity.WALL_RENAMES`' records each field is: MCP's wall
#: answers say `artwork_id` where `/api/walls` says `work_id` (ruling 3 of 2026-11-19).
_RECORDS = {"last_shown": "LastShown", "scheduled": "Slot", "upcoming": "Slot"}


async def _both(server_url, wall_id, field):
    """The field as each surface states it, after asking that they state it alike, the one rename aside."""
    over_http = _http_walls(server_url)[wall_id][field]
    over_mcp = (await _mcp_walls(server_url))[wall_id][field]
    renames = WALL_RENAMES[_RECORDS[field]]
    for mcp_entry, http_entry in zip(
        over_mcp if isinstance(over_mcp, list) else [over_mcp],
        over_http if isinstance(over_http, list) else [over_http],
        strict=True,
    ):
        if mcp_entry is not None:
            check_renamed(_RECORDS[field], set(mcp_entry), set(http_entry), renames)
    over_mcp = in_http_names(over_mcp, renames)
    assert over_http == over_mcp, f"{field}: GET /api/walls says {over_http!r}, art_display says {over_mcp!r}"
    return over_http


@pytest.fixture
def hung(services, ready_work, wall_id):
    """Three works hung on the wall in order, `SLOT` seconds each."""
    works = [ready_work(title) for title in ("Dalí", "Magritte", "Ernst")]
    theme = services.display.add_theme(name="Surrealism")
    for position, work in enumerate(works):
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    services.display.set_playback(wall_id, rotation_interval_seconds=SLOT, shuffle=False)
    services.display.activate_theme(theme.id, wall_id=wall_id)
    return works


def _report(at, state, work_id=None, since=None):
    return {
        "schema": {"major": 1, "minor": 3},
        "reported_at": at.isoformat(),
        "display_state": {"state": state, "work_id": work_id, "since": (since or at).isoformat()},
    }


async def test_a_dark_wall_says_what_it_showed_last_and_until_when(
    server_url, services, hung, wall_id, shared_clock, a_player_shows_the_wall
):
    """Reports a minute apart from a Player whose clock is right; a showing is seen when each report arrives."""
    first, second, _ = hung
    start = _now()
    services.display.record_heartbeat(wall_id, _report(start, "showing_art", first.id))
    shared_clock.advance(MINUTE)
    services.display.record_heartbeat(wall_id, _report(start + MINUTE, "showing_art", second.id))
    shared_clock.advance(MINUTE)
    services.display.record_heartbeat(wall_id, _report(start + 2 * MINUTE, "showing_art", second.id, since=start + MINUTE))
    shared_clock.advance(MINUTE)
    services.display.record_heartbeat(wall_id, _report(start + 3 * MINUTE, "dark"))

    assert await _both(server_url, wall_id, "last_shown") == {
        "work_id": second.id,
        "started_at": (start + MINUTE).isoformat(),
        "until": (start + 3 * MINUTE).isoformat(),
        "ended": True,
    }


async def test_a_wall_showing_a_work_now_says_it_until_its_last_report(
    server_url, services, hung, wall_id, shared_clock, a_player_shows_the_wall
):
    """Until the last report arrived: the server's receipt, which the wall's reading is aged from."""
    first, _, _ = hung
    start = _now()
    services.display.record_heartbeat(wall_id, _report(start, "showing_art", first.id))
    shared_clock.advance(MINUTE)
    services.display.record_heartbeat(wall_id, _report(start + MINUTE, "showing_art", first.id, since=start))
    [seen] = [entry for entry in services.display.survey_wall_status() if entry.wall.id == wall_id]

    shown = await _both(server_url, wall_id, "last_shown")

    assert (shown["work_id"], shown["until"], shown["ended"]) == (first.id, seen.heartbeat.reported_at.isoformat(), False)
    assert seen.heartbeat.reported_at > start + MINUTE


async def test_a_wall_that_has_shown_nothing_says_so(server_url, hung, wall_id):
    assert await _both(server_url, wall_id, "last_shown") is None


async def test_a_wall_nobody_shows_says_the_work_its_schedule_has_up_now(server_url, hung, wall_settings, wall_id, shared_clock):
    """What the wall holds this minute, with no Player to put it up; the second work once the first's slot is over."""
    slots = read_published(wall_settings.manifest_v2_path(wall_id)).slots
    for at in (0, 1):
        [slot] = [slot for slot in slots if slot.covers(_now())]
        assert slot == slots[at]
        assert await _both(server_url, wall_id, "scheduled") == {"work_id": slot.work_id, "starts_at": slot.start.isoformat()}
        shared_clock.advance(timedelta(seconds=SLOT))


async def test_a_wall_with_no_feed_published_has_nothing_up(server_url, wall_id):
    assert await _both(server_url, wall_id, "scheduled") is None


async def test_the_next_three_are_the_schedules_slots_after_the_one_on_the_wall(server_url, hung, wall_settings, wall_id):
    published = read_published(wall_settings.manifest_v2_path(wall_id))
    now = _now()
    after = [slot for slot in published.slots if slot.start > now][:3]

    upcoming = await _both(server_url, wall_id, "upcoming")

    assert [entry["work_id"] for entry in upcoming] == [slot.work_id for slot in after]
    assert [datetime.fromisoformat(entry["starts_at"]) for entry in upcoming] == [slot.start for slot in after]
    assert len(upcoming) == 3
    # The one on the wall now is not "next".
    assert all(datetime.fromisoformat(entry["starts_at"]) > now for entry in upcoming)


async def test_a_schedule_with_fewer_than_three_slots_left_says_only_those(server_url, services, hung, wall_settings, wall_id):
    path = wall_settings.manifest_v2_path(wall_id)
    document = json.loads(path.read_text(encoding="utf-8"))
    now = _now()
    kept = [
        slot for slot in document["schedule"]["slots"] if datetime.fromisoformat(slot["from"]) <= now + timedelta(seconds=SLOT)
    ]
    document["schedule"]["slots"] = kept
    path.write_text(json.dumps(document), encoding="utf-8")

    upcoming = await _both(server_url, wall_id, "upcoming")

    assert len(upcoming) == len([slot for slot in kept if datetime.fromisoformat(slot["from"]) > now]) == 1


async def test_a_wall_with_no_feed_published_has_nothing_coming(server_url, wall_id):
    assert await _both(server_url, wall_id, "upcoming") == []


def test_a_change_to_the_wall_reads_back_the_same_last_shown_and_next_three(
    server_url, services, hung, wall_id, a_player_shows_the_wall
):
    """A write answers with the wall read alone (`get_wall_view`), which the listing does not go through."""
    first, _, _ = hung
    now = _now()
    services.display.record_heartbeat(wall_id, _report(now, "showing_art", first.id))

    answered = httpx.put(f"{server_url}/api/walls/{wall_id}/playback", json={"shuffle": False}, timeout=30.0).json()
    listed = _http_walls(server_url)[wall_id]

    assert answered["last_shown"]["work_id"] == first.id
    assert answered["last_shown"] == listed["last_shown"]
    assert len(answered["upcoming"]) == 3
    assert answered["upcoming"] == listed["upcoming"]


def _dark_hours_put(server_url, wall_id, body):
    return httpx.put(f"{server_url}/api/walls/{wall_id}/dark-hours", json=body, timeout=30.0)


def _time_zone_set(server_url, zone):
    httpx.post(f"{server_url}/api/settings/time_zone", json={"value": zone}, timeout=30.0).raise_for_status()


async def test_a_wall_dark_by_schedule_says_until_when_on_both_surfaces_once_its_hours_are_put(
    server_url, services, hung, wall_id
):
    """Dark hours put through `PUT /api/walls/{id}/dark-hours` around now: both walls answers say when it is lit again."""
    hours = {"dark_from": "11:00", "dark_until": "13:00"}
    refused = _dark_hours_put(server_url, wall_id, hours)
    _time_zone_set(server_url, "Europe/London")
    # The suite's clock is noon on 1 January 2026, so London's 13:00 is 13:00 UTC.
    lit = datetime.fromisoformat("2026-01-01T13:00:00+00:00")

    answered = _dark_hours_put(server_url, wall_id, hours)

    assert refused.status_code == 400
    assert "TIME_ZONE" in refused.json()["error"]
    assert answered.status_code == 200
    assert answered.json()["dark_hours"] == {**hours, "time_zone": "Europe/London", "not_applied": None}
    over_http = _http_walls(server_url)[wall_id]["dark_by_schedule_until"]
    over_mcp = (await _mcp_walls(server_url))[wall_id]["dark_by_schedule_until"]
    assert datetime.fromisoformat(over_http) == datetime.fromisoformat(over_mcp) == lit
    assert answered.json()["dark_by_schedule_until"] == over_http
