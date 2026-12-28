"""A commentary written on the Work page reaches the wall's label, over HTTP, as a Player reads it.

`POST /api/works/{id}/commentary` writes the curator's line; the Library
announces `work.label_changed`, Programming replaces the work's entry in every
feed carrying it, and the Player's next poll of `GET /walls/{id}/manifest/v2`
gets the new words under a new ETag. Nothing else about the work changed, so a
wall that republished only on a new picture or mat would answer 304 here.

Against a real uvicorn server, per the suite's standing rule.
"""

import httpx
import pytest

from arrt.library.services.catalogue import MAX_COMMENTARY_CHARS
from arrt.mcp.server import dispatch

LINE = "Painted the winter he moved to the coast."


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


@pytest.fixture
def hung(services, wall_id, ready_work):
    """A work on the wall's feed, and the token of the Player that shows the wall."""
    work = ready_work()
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.activate_theme(theme.id, wall_id=wall_id)
    client = services.clients.add_client(name="The Pi in the hall")
    services.clients.assign_wall(wall_id, client_id=client.id, output="hdmi-a-1")
    return work, services.access.issue(client.id).token


def _poll(http, wall_id, token, etag=None):
    headers = {"Authorization": f"Bearer {token}", **({"If-None-Match": etag} if etag else {})}
    return http.get(f"/walls/{wall_id}/manifest/v2", headers=headers)


def _label_of(manifest, work_id):
    return manifest["works"][work_id]["label"]


def test_a_commentary_set_on_the_work_reaches_the_walls_manifest_under_a_new_etag(http, hung, wall_id):
    work, token = hung
    before = _poll(http, wall_id, token)
    assert before.status_code == 200
    assert _label_of(before.json(), work.id)["commentary"] is None

    written = http.post(f"/api/works/{work.id}/commentary", json={"commentary": f"  {LINE} "})
    after = _poll(http, wall_id, token, etag=before.headers["etag"])

    assert written.status_code == 200, written.text
    assert written.json()["work"]["commentary"] == LINE
    assert after.status_code == 200, "the wall's feed was not republished for a label-only change"
    assert after.headers["etag"] != before.headers["etag"]
    assert _label_of(after.json(), work.id)["commentary"] == LINE


def test_clearing_the_commentary_takes_it_off_the_label(http, hung, wall_id, services):
    work, token = hung
    services.catalogue.set_commentary(work.id, LINE)
    before = _poll(http, wall_id, token)

    cleared = http.post(f"/api/works/{work.id}/commentary", json={"commentary": None})
    after = _poll(http, wall_id, token, etag=before.headers["etag"])

    assert cleared.status_code == 200
    assert cleared.json()["work"]["commentary"] is None
    assert after.status_code == 200
    assert _label_of(after.json(), work.id)["commentary"] is None


def test_a_commentary_over_the_cap_is_refused_by_name_and_the_wall_keeps_its_label(http, hung, wall_id, services):
    work, token = hung
    services.catalogue.set_commentary(work.id, LINE)
    before = _poll(http, wall_id, token)

    refused = http.post(f"/api/works/{work.id}/commentary", json={"commentary": "a" * (MAX_COMMENTARY_CHARS + 1)})

    assert refused.status_code == 400
    assert f"longer than the {MAX_COMMENTARY_CHARS}" in refused.json()["error"]
    assert _poll(http, wall_id, token, etag=before.headers["etag"]).status_code == 304
    assert services.catalogue.get_artwork(work.id).artwork.commentary == LINE


def test_a_work_the_library_does_not_hold_is_a_404(http):
    assert http.post("/api/works/no-such-work/commentary", json={"commentary": LINE}).status_code == 404


def test_a_body_that_names_nothing_is_refused_rather_than_read_as_a_clearing(http, hung, services):
    work, _ = hung
    services.catalogue.set_commentary(work.id, LINE)

    assert http.post(f"/api/works/{work.id}/commentary", json={}).status_code == 422
    assert services.catalogue.get_artwork(work.id).artwork.commentary == LINE


def test_the_mcp_twin_writes_the_same_line_and_answers_it(services, hung):
    work, _ = hung

    payload = dispatch(services, "art_catalogue", {"action": "set_commentary", "artwork_id": work.id, "commentary": LINE})

    assert payload["success"] is True, payload
    assert payload["artwork"]["commentary"] == LINE
    assert services.catalogue.get_artwork(work.id).artwork.commentary == LINE


def test_the_mcp_twin_clears_it_when_given_none(services, hung):
    work, _ = hung
    services.catalogue.set_commentary(work.id, LINE)

    payload = dispatch(services, "art_catalogue", {"action": "set_commentary", "artwork_id": work.id})

    assert payload["success"] is True, payload
    assert payload["artwork"]["commentary"] is None
