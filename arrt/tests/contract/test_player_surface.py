"""The Player's surface over real HTTP: the feed, media by hash, the heartbeat, and client tokens.

Against a real booted server, as every surface test here is, because the thing a
Player depends on is the wire: the status, the headers and the bytes.
`player-contract.md` § Transport is the specification and `contract/routes.json`
holds the spelling of the routes. The two client routes, `GET /client` and
`POST /client/heartbeat`, are `test_client_surface.py`'s.

**Every request carries a client's token** (`clients.md`), admitted for the walls
assigned to that client. Wall tokens are retired; `test_retired_wall_tokens.py`
holds that a token issued under the old scheme opens nothing.
"""

import hashlib
import json
import logging
import sqlite3

import httpx
import pytest
from arrt_contract import released, root, routes
from feed_guard import problems
from scenarios import connect

from arrt import clock as ambient
from arrt.http import player
from arrt.library.readiness import MEDIA_PATH_TEMPLATE
from arrt.mcp.tools import TOOLS
from arrt.persistence.records import RenditionKind
from arrt.programming.access import REFUSAL_LOG_INTERVAL_SECONDS
from arrt.programming.client_heartbeat import client_heartbeat_path_in
from arrt.programming.manifest.heartbeat import RECEIVED_AT_KEY

CONTRACT = root()
ROUTES = routes()


def _path(name: str, **values: str) -> str:
    return ROUTES[name]["path"].format(**values)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _feed(wall_id: str) -> str:
    """The wall's feed: manifest major 2, the only major this server publishes."""
    return _path("manifest_major", wall_id=wall_id, major="2")


def _master_of(services, work):
    return next(
        view.rendition
        for view in services.catalogue.list_renditions(work.id)
        if view.rendition.kind is RenditionKind.PRESENTATION_MASTER
    )


@pytest.fixture
def playing(services, ready_work, wall_id):
    """A wall with a published feed whose one work has a real master file."""
    work = ready_work()
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=wall_id)
    return work


@pytest.fixture
def master_bytes(services, playing, wall_settings) -> bytes:
    """The bytes of the master the feed names for the one work playing."""
    return (wall_settings.art_root / _master_of(services, playing).relative_path).read_bytes()


@pytest.fixture
def hall_pi(services, wall_id):
    """The client the wall is assigned to."""
    client = services.clients.add_client(name="The Pi in the hall")
    services.clients.assign_wall(wall_id, client_id=client.id, output="hdmi-a-1")
    return client


@pytest.fixture
def token(services, hall_pi) -> str:
    """The token of the client the wall is assigned to."""
    return services.access.issue(hall_pi.id).token


@pytest.fixture
def study(services) -> str:
    return services.display.add_wall(name="Study").id


@pytest.fixture
def study_token(services, study) -> str:
    """A valid client token whose client drives another wall, not this one."""
    client = services.clients.add_client(name="The Pi in the study")
    services.clients.assign_wall(study, client_id=client.id, output="hdmi-a-1")
    return services.access.issue(client.id).token


# -- the routes are the contract's ----------------------------------------------------


def test_the_player_router_holds_exactly_the_routes_the_contract_names():
    declared = {(method, route.path) for route in player.router.routes for method in route.methods}

    assert declared == {(route["method"], route["path"]) for route in ROUTES.values()}


@pytest.mark.parametrize("name", sorted(ROUTES))
def test_each_contract_route_is_mounted_and_guarded(server_url, name):
    """Asked over the wire, so a route declared and never mounted fails here as a 404."""
    route = ROUTES[name]
    path = route["path"].format(wall_id="some-wall", sha256="0" * 64, label_id="some-label", major="2")

    response = httpx.request(route["method"], server_url + path, json={} if route["method"] == "POST" else None)

    assert response.status_code == 401, response.text


def test_the_media_url_a_manifest_names_is_the_route_that_serves_it():
    assert ROUTES["media"]["path"] == MEDIA_PATH_TEMPLATE


# -- the feed -----------------------------------------------------------------------


def test_a_served_feed_conforms_to_the_contract(server_url, playing, token, wall_id, wall_settings):
    response = httpx.get(server_url + _feed(wall_id), headers=_bearer(token))

    assert response.status_code == 200
    assert response.content == wall_settings.manifest_v2_path(wall_id).read_bytes()
    assert response.json()["schema"]["major"] == 2
    assert problems(response.json()) == []
    assert response.json()["works"][playing.id]["media"]["sha256"]


def test_an_unchanged_feed_answers_304_and_a_changed_one_does_not(server_url, services, playing, token, wall_id):
    url = server_url + _feed(wall_id)
    first = httpx.get(url, headers=_bearer(token))
    etag = first.headers["etag"]
    assert etag == f'"{hashlib.sha256(first.content).hexdigest()}"'

    unchanged = httpx.get(url, headers={**_bearer(token), "If-None-Match": etag})
    assert unchanged.status_code == 304
    assert unchanged.content == b""

    services.display.step_display(wall_id)
    changed = httpx.get(url, headers={**_bearer(token), "If-None-Match": etag})
    assert changed.status_code == 200
    assert changed.headers["etag"] != etag


def test_a_wall_with_nothing_published_answers_404(server_url, token, wall_id):
    response = httpx.get(server_url + _feed(wall_id), headers=_bearer(token))

    assert response.status_code == 404


# -- the feed at each major -------------------------------------------------------------


@pytest.mark.parametrize("major", ["1", "3", "0", "01", "02", "one"])
def test_a_major_the_server_does_not_build_answers_404_in_the_error_shape(server_url, playing, token, wall_id, major):
    """A wall that has a feed still answers 404 for a major nobody builds, so a Player steps down a major.

    `1` is here because major 1 is no longer published: a Player that reads only
    major 1 is told so, and its wall's heartbeat says it cannot read the feed.
    `01` and `02` are here because a lenient integer parse would serve the built
    major under a second spelling, and the contract names one URL per major.
    `3` is the next major up, which is the one a newer Player asks for first.
    """
    response = httpx.get(server_url + _path("manifest_major", wall_id=wall_id, major=major), headers=_bearer(token))

    assert response.status_code == 404
    assert set(response.json()) == {"error"}


def test_the_unversioned_manifest_route_is_gone(server_url, playing, token, wall_id):
    """Major 1's original spelling retired with major 1, and no route answers it."""
    response = httpx.get(server_url + f"/walls/{wall_id}/manifest", headers=_bearer(token))

    assert response.status_code == 404


def test_the_master_a_feed_names_is_served_by_its_hash(server_url, playing, token, wall_id):
    feed = httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).json()
    media = feed["works"][playing.id]["media"]

    response = httpx.get(server_url + media["url"], headers=_bearer(token))

    assert response.status_code == 200
    assert hashlib.sha256(response.content).hexdigest() == media["sha256"]
    assert len(response.content) == media["bytes"]


def test_the_feed_answers_only_the_walls_own_client(server_url, playing, study_token, wall_id):
    response = httpx.get(server_url + _feed(wall_id), headers=_bearer(study_token))

    assert response.status_code == 403


# -- media ------------------------------------------------------------------------------


def test_media_bytes_hash_to_their_name(server_url, services, playing, token, wall_id, master_bytes):
    entry = httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).json()["works"][playing.id]

    response = httpx.get(server_url + entry["media"]["url"], headers=_bearer(token))

    assert response.status_code == 200
    assert hashlib.sha256(response.content).hexdigest() == entry["media"]["sha256"]
    assert response.content == master_bytes
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_media_whose_file_changed_under_its_hash_is_not_served(
    server_url, services, playing, token, wall_id, wall_settings, master_bytes
):
    """A hash never serves different bytes, including while a new master is being recorded."""
    entry = httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).json()["works"][playing.id]
    (wall_settings.art_root / _master_of(services, playing).relative_path).write_bytes(master_bytes + b"rewritten")

    response = httpx.get(server_url + entry["media"]["url"], headers=_bearer(token))

    assert response.status_code == 404


def test_media_answers_to_any_clients_token_even_one_with_no_walls(server_url, services, playing, token, wall_id):
    """A master is shared by every wall that shows it, so media asks only that the client is one."""
    idle = services.clients.add_client(name="A Pi with nothing assigned")
    idle_token = services.access.issue(idle.id).token
    entry = httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).json()["works"][playing.id]

    assert httpx.get(server_url + entry["media"]["url"], headers=_bearer(idle_token)).status_code == 200


def test_a_presentation_master_is_served_by_its_hash(server_url, services, ready_work, wall_settings, decodable_jpeg, token):
    """A Player composes from the master, fetched by hash on the media route,
    and the bytes are checked against the name. Made here by preparation itself
    rather than by the fixture, so the master is the one a real work gets."""
    work = ready_work(master=False)
    original = services.catalogue.get_original(work.id)
    decodable_jpeg(wall_settings.art_root / original.relative_path, width=2400, height=1800)
    services.preparation.prepare(work.id)
    master = next(
        view.rendition
        for view in services.catalogue.list_renditions(work.id)
        if view.rendition.kind is RenditionKind.PRESENTATION_MASTER
    )

    response = httpx.get(server_url + _path("media", sha256=master.content_sha256), headers=_bearer(token))

    assert response.status_code == 200
    assert response.content == (wall_settings.art_root / master.relative_path).read_bytes()
    assert hashlib.sha256(response.content).hexdigest() == master.content_sha256
    assert response.headers["content-type"] == "image/jpeg"


def test_an_unknown_or_malformed_hash_answers_404(server_url, token):
    for name in ("0" * 64, "not-a-hash"):
        response = httpx.get(server_url + _path("media", sha256=name), headers=_bearer(token))
        assert response.status_code == 404, name


# -- the heartbeat ----------------------------------------------------------------------


def test_a_posted_heartbeat_is_read_back_by_the_health_surface(server_url, services, token, wall_id):
    document = json.loads((CONTRACT / "fixtures" / "heartbeat.v1" / "valid" / "minor-1-with-schema.json").read_text())

    response = httpx.post(server_url + _path("heartbeat", wall_id=wall_id), json=document, headers=_bearer(token))

    assert response.status_code == 204
    reading = next(entry for entry in services.display.survey_wall_status() if entry.wall.id == wall_id).heartbeat
    assert reading.problem is None
    # As the Player sent it, with the instant the server received it, which the reading is aged from.
    assert reading.contents == {**document, RECEIVED_AT_KEY: reading.reported_at.isoformat()}
    health = httpx.get(server_url + "/api/health").json()
    assert any(wall["wall_id"] == wall_id and wall["heartbeat"]["problem"] is None for wall in health["walls"])


@pytest.mark.parametrize(
    "fixture", sorted((CONTRACT / "fixtures" / "heartbeat.v1" / "valid").glob("*.json")), ids=lambda path: path.name
)
def test_every_valid_heartbeat_in_the_contract_is_accepted(server_url, token, wall_id, fixture):
    document = json.loads(fixture.read_text())

    response = httpx.post(server_url + _path("heartbeat", wall_id=wall_id), json=document, headers=_bearer(token))

    assert response.status_code == 204


_RELEASED_HEARTBEATS = [
    path for release in released().values() for path in sorted((release / "fixtures" / "heartbeat.v1" / "valid").glob("*.json"))
]


@pytest.mark.parametrize("fixture", _RELEASED_HEARTBEATS, ids=lambda path: f"{path.parents[3].name}:{path.name}")
def test_every_valid_heartbeat_of_a_released_contract_is_accepted(server_url, token, wall_id, fixture):
    """What a Player pinned to an older tag writes, this server still takes."""
    document = json.loads(fixture.read_text(encoding="utf-8"))

    response = httpx.post(server_url + _path("heartbeat", wall_id=wall_id), json=document, headers=_bearer(token))

    assert response.status_code == 204, response.text


def test_a_heartbeat_the_panel_could_not_read_is_refused_and_not_written(server_url, services, token, wall_id):
    fixture = CONTRACT / "fixtures" / "heartbeat.v1" / "invalid" / "timestamp-instead-of-reported-at.json"

    response = httpx.post(
        server_url + _path("heartbeat", wall_id=wall_id), json=json.loads(fixture.read_text()), headers=_bearer(token)
    )

    assert response.status_code == 400
    assert "reported_at" in response.json()["error"]
    reading = next(entry for entry in services.display.survey_wall_status() if entry.wall.id == wall_id).heartbeat
    assert reading.absent


@pytest.mark.parametrize(
    "fixture",
    sorted(
        path
        for path in (CONTRACT / "fixtures" / "heartbeat.v1" / "invalid").glob("display-state-*.json")
        if path.name != "display-state-unknown.json"
    ),
    ids=lambda path: path.name,
)
def test_a_malformed_display_state_is_refused_and_not_written(server_url, services, token, wall_id, fixture):
    """Walls and every label read this record, so the server stores no malformed state.

    The unknown-state fixture is the one schema-invalid display state the server
    reads instead (the test below): the schema is the writer's contract, and a
    reader that refused a state a later minor added would silence every upgraded
    Player's wall.
    """
    response = httpx.post(
        server_url + _path("heartbeat", wall_id=wall_id), json=json.loads(fixture.read_text()), headers=_bearer(token)
    )

    assert response.status_code == 400
    assert "display_state" in response.json()["error"]
    reading = next(entry for entry in services.display.survey_wall_status() if entry.wall.id == wall_id).heartbeat
    assert reading.absent


def test_a_display_state_a_later_minor_added_is_read_as_unreachable(server_url, services, token, wall_id):
    document = json.loads((CONTRACT / "fixtures" / "heartbeat.v1" / "invalid" / "display-state-unknown.json").read_text())
    # Stamped now, so the wall is current rather than silent and the state is what is read.
    document["reported_at"] = ambient.now().isoformat(timespec="seconds")

    response = httpx.post(server_url + _path("heartbeat", wall_id=wall_id), json=document, headers=_bearer(token))

    assert response.status_code == 204, response.text
    walls = httpx.get(server_url + "/api/walls").json()["walls"]
    state = next(wall for wall in walls if wall["wall_id"] == wall_id)["display_state"]
    assert (state["state"], state["work_id"]) == ("unreachable", None)


def _showing_art(work_id: str) -> dict:
    now = ambient.now().isoformat()
    return {
        "schema": {"major": 1, "minor": 3},
        "reported_at": now,
        "display_state": {"state": "showing_art", "work_id": work_id, "since": now},
    }


def test_a_posted_heartbeat_showing_art_is_kept_as_what_the_wall_showed(server_url, services, playing, token, wall_id):
    response = httpx.post(server_url + _path("heartbeat", wall_id=wall_id), json=_showing_art(playing.id), headers=_bearer(token))

    assert response.status_code == 204
    assert services.display.last_showing(wall_id).work_id == playing.id
    assert set(services.display.last_shown_by_work()) == {playing.id}


def test_a_showing_the_store_cannot_write_still_answers_the_heartbeat(
    server_url, services, store, playing, token, wall_id, wall_settings, monkeypatch, caplog
):
    """A full disk reaches the service as the driver's own error, not the store's refusal, and the Player is still answered."""

    def full(showing):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(store, "save_showing", full)
    with caplog.at_level(logging.ERROR, logger="arrt.programming.display"):
        response = httpx.post(
            server_url + _path("heartbeat", wall_id=wall_id), json=_showing_art(playing.id), headers=_bearer(token)
        )

    assert response.status_code == 204
    assert wall_settings.heartbeat_path(wall_id).exists()
    assert [record for record in caplog.records if getattr(record, "event", None) == "showings.not_recorded"]


def test_a_heartbeat_from_a_client_not_showing_the_wall_is_refused_and_kept_as_nothing(
    server_url, services, playing, study_token, wall_id
):
    response = httpx.post(
        server_url + _path("heartbeat", wall_id=wall_id), json=_showing_art(playing.id), headers=_bearer(study_token)
    )

    assert response.status_code == 403
    assert services.display.last_showing(wall_id) is None
    assert services.display.last_shown_by_work() == {}


# -- admission --------------------------------------------------------------------------


def test_a_deleted_wall_is_dropped_from_its_players_document_and_its_routes_answer_403(
    server_url, services, playing, token, hall_pi, wall_id, study
):
    """What a Player meets when its wall is deleted: what an unassigned wall gives it, so no contract change."""
    services.clients.assign_wall(study, client_id=hall_pi.id, output="hdmi-a-2")
    client_url = server_url + ROUTES["client"]["path"]
    before = httpx.get(client_url, headers=_bearer(token))
    assert {wall["wall_id"] for wall in before.json()["walls"]} == {wall_id, study}

    services.display.delete_wall(wall_id)

    after = httpx.get(client_url, headers={**_bearer(token), "If-None-Match": before.headers["ETag"]})
    assert after.status_code == 200, "the document changed, so its ETag did"
    assert [wall["wall_id"] for wall in after.json()["walls"]] == [study]
    feed = httpx.get(server_url + _feed(wall_id), headers=_bearer(token))
    assert feed.status_code == 403
    beat = httpx.post(
        server_url + _path("heartbeat", wall_id=wall_id),
        json={"reported_at": "2026-10-30T12:00:00+00:00"},
        headers=_bearer(token),
    )
    assert beat.status_code == 403


@pytest.mark.parametrize("route", ["manifest_major", "heartbeat"])
def test_every_wall_route_admits_only_the_client_the_wall_is_assigned_to(server_url, playing, token, study_token, wall_id, route):
    """Own wall admitted; another client's token is 403; no valid client token is 401."""
    url = server_url + _path(route, wall_id=wall_id, major="2")
    send = (
        (lambda headers: httpx.get(url, headers=headers))
        if route.startswith("manifest")
        else (lambda headers: httpx.post(url, json={"reported_at": "2026-09-30T12:00:00+00:00"}, headers=headers))
    )

    assert send({}).status_code == 401
    assert send(_bearer("not-a-token")).status_code == 401
    assert send({"Authorization": f"Basic {token}"}).status_code == 401
    assert send(_bearer(study_token)).status_code == 403
    assert send(_bearer(token)).status_code in (200, 204)


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_a_refusal_says_why_in_the_error_shape_and_never_echoes_the_token(server_url, playing, wall_id, route):
    """Every Player route refuses the same way: `{"error": …}`, and a `401` names its scheme.

    The refusal is raised by each route's admission dependency and answered once by
    the application, so this asks it of every route, through the server, rather
    than of the function that builds it.
    """
    presented = "not-a-token-0123456789"
    method = ROUTES[route]["method"]
    url = server_url + _path(route, wall_id=wall_id, sha256="0" * 64, label_id="some-label", major="2")

    response = httpx.request(method, url, json={} if method == "POST" else None, headers=_bearer(presented))

    assert response.status_code == 401
    assert response.headers.get("WWW-Authenticate") == "Bearer"
    assert set(response.json()) == {"error"}
    assert presented not in response.text


def test_a_wall_refused_to_a_known_client_is_a_403_in_the_same_shape(server_url, playing, study_token, wall_id):
    response = httpx.get(server_url + _feed(wall_id), headers=_bearer(study_token))

    assert response.status_code == 403
    assert set(response.json()) == {"error"}
    assert "WWW-Authenticate" not in response.headers
    assert study_token not in response.text


def test_the_study_clients_own_wall_admits_it(server_url, services, wall_id, token, study, study_token):
    """The 403 above is about assignment, not about the study client being refused everywhere."""
    url = server_url + _path("heartbeat", wall_id=study)
    document = {"reported_at": "2026-09-30T12:00:00+00:00"}

    assert httpx.post(url, json=document, headers=_bearer(study_token)).status_code == 204
    assert httpx.post(url, json=document, headers=_bearer(token)).status_code == 403


def test_reassigning_a_wall_moves_its_admission_with_it(server_url, services, playing, token, wall_id, hall_pi):
    url = server_url + _feed(wall_id)
    other = services.clients.add_client(name="The Pi in the kitchen")
    other_token = services.access.issue(other.id).token
    assert httpx.get(url, headers=_bearer(other_token)).status_code == 403

    services.clients.assign_wall(wall_id, client_id=other.id, output="hdmi-a-2")

    assert httpx.get(url, headers=_bearer(other_token)).status_code == 200
    assert httpx.get(url, headers=_bearer(token)).status_code == 403
    services.clients.unassign_wall(wall_id)
    assert httpx.get(url, headers=_bearer(other_token)).status_code == 403


def test_a_wall_assigned_to_no_client_admits_no_client(server_url, services, playing, wall_id, token):
    services.clients.unassign_wall(wall_id)

    assert httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).status_code == 403


def test_media_refuses_without_a_valid_client_token(server_url, playing, token, wall_id):
    entry = httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).json()["works"][playing.id]

    assert httpx.get(server_url + entry["media"]["url"]).status_code == 401
    assert httpx.get(server_url + entry["media"]["url"], headers=_bearer("not-a-token")).status_code == 401


def test_a_rotated_out_client_token_is_refused(server_url, services, playing, token, wall_id, hall_pi):
    url = server_url + _feed(wall_id)
    rotated = services.access.issue(hall_pi.id).token

    assert httpx.get(url, headers=_bearer(token)).status_code == 401
    assert httpx.get(url, headers=_bearer(rotated)).status_code == 200


def test_a_client_with_no_token_yet_admits_nobody(server_url, playing, wall_id, hall_pi):
    assert httpx.get(server_url + _feed(wall_id), headers=_bearer("anything")).status_code == 401


def test_a_removed_clients_token_opens_nothing(server_url, services, playing, token, wall_id, hall_pi):
    services.clients.remove_client(hall_pi.id)

    assert httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).status_code == 401
    assert httpx.get(server_url + _path("client"), headers=_bearer(token)).status_code == 401


def test_the_token_is_stored_only_as_a_verifier(services, hall_pi, store):
    issued = services.access.issue(hall_pi.id)
    client = store.get_client(hall_pi.id)

    assert client.token_verifier == hashlib.sha256(issued.token.encode()).hexdigest()
    assert issued.token not in json.dumps({"verifier": client.token_verifier})
    assert client.token_issued_at == issued.issued_at


# -- the refusal log --------------------------------------------------------------------


def test_a_refused_token_never_reaches_the_journal_and_is_logged_once(server_url, services, playing, token, wall_id, caplog):
    stale = "a-stale-token-that-must-not-be-logged"
    url = server_url + _feed(wall_id)

    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            assert httpx.get(url, headers=_bearer(stale)).status_code == 401
        assert httpx.get(url, headers=_bearer(token)).status_code == 200

    journal = "\n".join(record.getMessage() for record in caplog.records)
    assert stale not in journal
    assert token not in journal
    refusals = [record for record in caplog.records if record.getMessage().startswith("Refused a Player request")]
    assert len(refusals) == 1, f"a Player retrying every second must be logged once per {REFUSAL_LOG_INTERVAL_SECONDS}s"
    assert "an unknown client" in refusals[0].getMessage()


def test_a_client_asking_for_another_wall_is_logged_once_by_name_and_never_by_token(
    server_url, services, playing, wall_id, study_token, caplog
):
    url = server_url + _feed(wall_id)

    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            assert httpx.get(url, headers=_bearer(study_token)).status_code == 403

    journal = "\n".join(record.getMessage() for record in caplog.records)
    assert study_token not in journal
    refusals = [record for record in caplog.records if record.getMessage().startswith("Refused a Player request")]
    assert len(refusals) == 1
    assert "'The Pi in the study'" in refusals[0].getMessage()
    assert services.display.get_wall(wall_id).name in refusals[0].getMessage()


def test_invented_wall_ids_share_one_refusal_line_and_never_reach_the_journal(server_url, study_token, caplog):
    """The id in the URL is the caller's choice, so it keys nothing and is never written down."""
    invented = [f"invented-{n}%0Aforged-line" for n in range(3)]

    with caplog.at_level(logging.DEBUG):
        for wall_id in invented:
            assert httpx.get(server_url + _feed(wall_id), headers=_bearer("x")).status_code == 401
            assert httpx.get(server_url + _feed(wall_id), headers=_bearer(study_token)).status_code == 403

    # The server's journal, not the test client's own request log beside it.
    journal = "\n".join(record.getMessage() for record in caplog.records if record.name.startswith("arrt"))
    assert "invented-" not in journal
    assert "forged-line" not in journal
    refusals = [record.getMessage() for record in caplog.records if record.getMessage().startswith("Refused a Player request")]
    assert len(refusals) == 2, refusals
    assert any("an unknown client" in refusal for refusal in refusals)
    assert any("a wall this server does not hold" in refusal for refusal in refusals)


# -- issuing ----------------------------------------------------------------------------


def test_a_client_token_issued_over_http_opens_its_wall_and_is_never_read_back(server_url, playing, wall_id, hall_pi):
    issued = httpx.post(server_url + f"/api/clients/{hall_pi.id}/token")
    assert issued.status_code == 200
    token = issued.json()["token"]

    assert httpx.get(server_url + _feed(wall_id), headers=_bearer(token)).status_code == 200
    clients = httpx.get(server_url + "/api/clients")
    client = next(entry for entry in clients.json()["clients"] if entry["client_id"] == hall_pi.id)
    assert client["token_issued_at"] == issued.json()["token_issued_at"]
    assert token not in clients.text
    assert token not in httpx.get(server_url + "/api/walls").text


def test_no_wall_token_can_be_issued_any_more(server_url, wall_id):
    """The route that issued them is gone, not merely unused."""
    assert httpx.post(server_url + f"/api/walls/{wall_id}/token").status_code in (404, 405)


def test_a_wall_assigned_to_no_client_says_so(server_url, wall_id):
    wall = next(entry for entry in httpx.get(server_url + "/api/walls").json()["walls"] if entry["wall_id"] == wall_id)

    assert (wall["client_id"], wall["output"]) == (None, None)
    assert "token_issued_at" not in wall


@pytest.mark.parametrize("record", TOOLS, ids=lambda record: record.name)
def test_no_tool_still_issues_or_teaches_wall_tokens(record):
    """Retiring the wall token is a sweep of the sentences that taught it, not only the action."""
    prose = " ".join(
        [record.summary]
        + [part for action in record.actions for part in (action.name, action.description, action.example, *action.tips)]
    )

    assert "issue_token" not in prose
    assert "WALL_TOKEN" not in prose
    assert "Player token" not in prose


async def test_the_tool_surface_refuses_the_retired_action(server_url, wall_id):
    async with connect(server_url) as caller:
        refused = await caller.call("art_display", "issue_token", wall_id=wall_id)
        walls = await caller.ok("art_display", "walls")

    assert refused["success"] is False
    wall = next(entry for entry in walls["walls"] if entry["wall_id"] == wall_id)
    assert (wall["client_id"], wall["output"]) == (None, None)
    assert "token_issued_at" not in wall


# -- the body cap ----------------------------------------------------------------------

_HEARTBEAT_FIXTURES = {
    "heartbeat": "heartbeat.v1/valid/minor-1-with-schema.json",
    "client_heartbeat": "client-heartbeat.v1/valid/frame-and-hdmi.json",
}


def _padded_to(route: str, size: int) -> bytes:
    """A valid heartbeat for `route` with one extra key, padded so the body is exactly `size` bytes."""
    document = json.loads((CONTRACT / "fixtures" / _HEARTBEAT_FIXTURES[route]).read_text())
    unpadded = len(json.dumps({**document, "padding": ""}).encode())
    return json.dumps({**document, "padding": "x" * (size - unpadded)}).encode()


def _was_recorded(route: str, services, wall_id, hall_pi, wall_settings) -> bool:
    if route == "heartbeat":
        return (
            next(entry for entry in services.display.survey_wall_status() if entry.wall.id == wall_id).heartbeat.contents
            is not None
        )
    return client_heartbeat_path_in(wall_settings.art_root, hall_pi.id).exists()


@pytest.mark.parametrize("route", sorted(_HEARTBEAT_FIXTURES))
def test_a_heartbeat_over_the_body_cap_is_refused_413_and_nothing_is_recorded(
    server_url, services, token, wall_id, hall_pi, wall_settings, route
):
    response = httpx.post(
        server_url + _path(route, wall_id=wall_id),
        content=_padded_to(route, 300 * 1024),
        headers={**_bearer(token), "Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json()["error"].startswith("A request to this server may carry at most 256 KiB")
    assert not _was_recorded(route, services, wall_id, hall_pi, wall_settings)


@pytest.mark.parametrize("route", sorted(_HEARTBEAT_FIXTURES))
def test_a_body_with_no_declared_length_is_refused_once_it_passes_the_cap(server_url, token, wall_id, route):
    """Chunked, so there is no `Content-Length` to refuse on and the body is counted as it arrives."""
    body = _padded_to(route, 300 * 1024)

    def chunks():
        for start in range(0, len(body), 16 * 1024):
            yield body[start : start + 16 * 1024]

    response = httpx.post(
        server_url + _path(route, wall_id=wall_id),
        content=chunks(),
        headers={**_bearer(token), "Content-Type": "application/json"},
    )

    assert response.status_code == 413


@pytest.mark.parametrize("route", sorted(_HEARTBEAT_FIXTURES))
def test_a_heartbeat_exactly_at_the_cap_is_accepted_and_recorded(
    server_url, services, token, wall_id, hall_pi, wall_settings, route
):
    """The cap is a ceiling, and a body read to be counted still reaches the handler whole."""
    body = _padded_to(route, player.BODY_LIMIT_BYTES)
    assert len(body) == player.BODY_LIMIT_BYTES

    response = httpx.post(
        server_url + _path(route, wall_id=wall_id),
        content=body,
        headers={**_bearer(token), "Content-Type": "application/json"},
    )

    assert response.status_code == 204, response.text
    assert _was_recorded(route, services, wall_id, hall_pi, wall_settings)
