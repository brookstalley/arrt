"""The browser surface, driven the way a browser drives it.

Against a real uvicorn server rather than an in-process transport, per the
suite's standing rule: Starlette does not run a mounted sub-app's lifespan, and
an in-process test would pass against an application that fails every MCP
request in production.

**The acceptance criterion this file exists to hold** is that a curator, touching
no filesystem, no JSON file and no SSH, can see the works with their images,
build a theme, put it on the wall, and read exactly why any work is absent from
the manifest that results. `test_the_whole_curatorial_loop_runs_over_http` is
that criterion end to end; the rest pin the pieces it would be easy to break
without failing it.
"""

import io
import json
import pathlib
import re
from datetime import datetime, timedelta
from typing import ClassVar
from urllib.parse import urljoin

import httpx
import pytest
from PIL import Image
from stylesheets import served_at, stylesheets

from arrt.http.pages import STATIC_DIR, UI_PATHS
from arrt.persistence.backup import BACKUP_RECEIPT_FILENAME
from arrt.persistence.records import (
    AcquisitionMethod,
    FetchStatus,
    MatMethod,
    QueuedAcquisition,
    RenditionKind,
    RightsStatus,
    SourceClass,
)
from arrt.programming.client_heartbeat import client_heartbeat_path_in


def _services_clock() -> datetime:
    raise AssertionError("the services' clock is read only inside a test (`_now_is_the_services`)")


@pytest.fixture(autouse=True)
def _now_is_the_services(shared_clock, monkeypatch):
    """`_now` reads the services' clock (`shared_clock`), so what a test writes beside them is on their time."""
    monkeypatch.setitem(globals(), "_services_clock", shared_clock)


def _now() -> datetime:
    return _services_clock()


def _contextual_and_destination_screens() -> set[str]:
    """The screens whose address is a bare path, read off `app.js`'s route table.

    Parsed rather than imported, because the table is JavaScript and nothing in
    this suite executes it. The shape relied on is one screen per line —
    `name: { … }` — with `detail: true` on exactly the screens keyed by an id,
    which is the same key `core/route.js` branches on when it resolves a deep
    link. A screen added to that table without a path fails here.
    """
    table = (STATIC_DIR / "app.js").read_text()
    body = table.split("const ROUTES = {", 1)[1].split("\n};", 1)[0]
    entries = re.findall(r"^  (\w+): \{(.*)\},$", body, flags=re.MULTILINE)
    return {name for name, fields in entries if "detail: true" not in fields}


@pytest.fixture
def http(server_url):
    """A client pointed at the booted server, with the timeout a Pi deserves."""
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


@pytest.fixture
def wall(http):
    """The wall this deployment has, read off the surface rather than the store.

    Every act that changes a wall names one, so a browser test that reached
    around the API for the id would be exercising a flow no browser can take —
    the client has to be able to get here from `GET /api/walls` alone.
    """
    walls = http.get("/api/walls").json()["walls"]
    assert len(walls) == 1, f"a fresh deployment should serve exactly one wall, got {walls}"
    return walls[0]


@pytest.fixture
def shown_by_a_player(http):
    """Put walls on a Player's screens over the surface, one screen each: what Walls › Edit… does.

    A wall with no Player is `unassigned`, a step of setting up, so a test about
    a wall that has not reported puts it on a Player first.
    """

    def _shown(*wall_ids: str) -> str:
        player = http.post("/api/clients", json={"name": "The Pi in the hall"}).json()["client_id"]
        for index, wall_id in enumerate(wall_ids, start=1):
            placed = http.post(f"/api/walls/{wall_id}/client", json={"client_id": player, "output": f"hdmi-a-{index}"})
            assert placed.status_code == 200, placed.text
        return player

    return _shown


@pytest.fixture
def shown_by_a_reporting_player(shown_by_a_player, services, settings):
    """`shown_by_a_player`, past its setup: the Player holds a token and has just reported each screen.

    A wall whose Player is still being set up (no token, or no report yet) is a
    step of that Player's setup and never a trouble, so a test about
    a wall that has not reported puts it on a Player that is reporting.
    """

    def _shown(*wall_ids: str) -> str:
        player = shown_by_a_player(*wall_ids)
        services.access.issue(player)
        outputs = [
            {"name": f"hdmi-a-{index}", "kind": "framebuffer", "connected": True, "screen": [1920, 1080]}
            for index in range(1, len(wall_ids) + 1)
        ]
        report = {"reported_at": _now().isoformat(), "outputs": outputs}
        client_heartbeat_path_in(settings.art_root, player).write_text(json.dumps(report), encoding="utf-8")
        return player

    return _shown


@pytest.fixture
def accepted(service):
    """An accepted work with one source and no picture, which the queue owes a fetch."""

    def _accepted(title: str):
        work = service.add_artwork(title=title)
        service.add_source(
            artwork_id=work.id,
            url=f"https://museum.example/{work.id}.jpg",
            provider="gallery_site",
            source_class=SourceClass.CONTEMPORARY_WEB,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            rights_status=RightsStatus.UNKNOWN,
            is_primary=True,
        )
        return work

    return _accepted


def card_for(listing: dict, artwork_id: str) -> dict:
    """Pick a work out of a listing by identity, never by title.

    The catalogue orders by title and tie-breaks on a UUID, and the seeded
    fixture holds a `Nighthawks` of its own — so a test that looked its work up
    by name would pass or fail on which uuid happened to sort first.
    """
    return next(work for work in listing["works"] if work["artwork_id"] == artwork_id)


@pytest.fixture
def hold(service, settings, decodable_jpeg):
    """Give a work a master on disk, and optionally the rest of what the wall needs.

    Writes real files, because every question this surface answers about a work —
    can it be shown, how large would it appear, is its render current — is a
    question about the tree as well as the catalogue.
    """

    def _hold(title, *, width=6000, height=4000, mastered=False, mat=False, content_hash=None):
        artwork = service.add_artwork(title=title, date_created="1942", medium="Oil on canvas")
        source = service.add_source(
            artwork_id=artwork.id,
            url=f"https://museum.example/{artwork.id}",
            provider="artic",
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DEZOOMIFY,
            rights_status=RightsStatus.PUBLIC_DOMAIN,
            is_primary=True,
        )
        relative = f"raw/{artwork.id}.jpg"
        decodable_jpeg(settings.art_root / relative, width=width, height=height)
        service.record_original(
            artwork_id=artwork.id,
            source_id=source.id,
            path=relative,
            width=width,
            height=height,
            byte_size=(settings.art_root / relative).stat().st_size,
            content_hash=content_hash or f"hash-{artwork.id}",
            fetch_status=FetchStatus.OK,
        )
        if mat:
            service.record_mat_color(artwork_id=artwork.id, hex_rgb="#27285b", method=MatMethod.VISION_MODEL)
        if mastered:
            master_path = f"presentation/{artwork.id}.jpg"
            decodable_jpeg(settings.art_root / master_path, width=4000, height=3000)
            service.record_rendition(
                artwork_id=artwork.id,
                kind=RenditionKind.PRESENTATION_MASTER,
                target_width=7680,
                target_height=7680,
                path=master_path,
            )
        return artwork

    return _hold


class TestTheClientIsServed:
    def test_the_root_returns_the_shell(self, http):
        response = http.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "<title>Arrt</title>" in response.text
        # The product's name, as the link home. Its address is the router's to
        # set, so the shell names no page.
        assert '<p class="brand"><a class="brand-link" href="#" id="brand">Arrt</a></p>' in response.text
        # Each screen's heading is its h1, so the shell itself carries none.
        assert "<h1" not in response.text

    def test_a_deep_link_survives_a_reload(self, http):
        """In-page navigation writes a fragment, but a bookmark is a real path.

        **Read off the client's route table rather than listed here**, because a
        list restated in two files is a list that agrees until somebody adds a
        screen — and `/taste` shipped without a path for exactly that reason,
        with this test enumerating the same five names `pages.py` did and
        therefore agreeing with the bug. The screens with a `detail` are excluded
        on purpose: their address carries an id, which is not a path the server
        answers to.
        """
        served = {f"/{name}" for name in _contextual_and_destination_screens()}
        assert served, "no screens were parsed out of the route table — this guard would pass vacuously"

        for path in sorted(served):
            assert http.get(path).status_code == 200, path

    def test_the_addresses_the_surface_used_to_answer_to_still_answer(self, http):
        """The three destinations renamed four paths, and the old ones were bookmarkable.

        They have been real, reloadable URLs since the client was built, and the
        client maps each onto the screen that took over its job. A 404 here is a
        curator told their bookmark is gone when in fact the screen moved.
        """
        for path in ("/works", "/discovery", "/themes", "/manifest"):
            assert http.get(path).status_code == 200, path

    def test_the_stylesheet_and_every_client_module_are_served(self, http):
        """The client is a tree of ES modules, and the browser fetches each by URL.

        `app.js` alone passing means nothing now: it is an import list, and a
        `core/` or `screens/` module the static mount does not serve is a page
        that loads and renders nothing — the silent failure this suite exists to
        catch, one directory lower than it used to live.
        """
        css = http.get("/static/app.css")
        assert css.status_code == 200
        assert "--surface-0" in css.text
        for path in stylesheets():
            assert http.get(served_at(path)).status_code == 200, path.name

        static = pathlib.Path(STATIC_DIR)
        modules = sorted(path.relative_to(static).as_posix() for path in static.rglob("*.js"))
        assert len(modules) > 1, "the client was read as one file; this check would prove nothing"
        for module in modules:
            assert http.get(f"/static/{module}").status_code == 200, module

    def test_every_font_the_stylesheet_names_is_served_as_a_font(self, http):
        """A font file the static mount does not serve is a page in the fallback face.

        `font-display: swap` draws that page as if nothing were wrong, so a
        renamed file or a typo in a `url()` is invisible in a browser. The list
        is read from the stylesheets, not from the directory, because a
        stylesheet is what the browser asks for, and each `url()` is resolved
        against the file that holds it, as the browser resolves it.
        """
        faces = [
            (served_at(path), face)
            for path in stylesheets()
            for face in re.findall(r"@font-face\s*\{[^}]*\}", path.read_text(encoding="utf-8"))
        ]
        named = sorted({urljoin(sheet, url) for sheet, face in faces for url in re.findall(r'url\("([^"]+)"\)', face)})
        assert len(faces) == len(named) >= 4, "each face names one file, and both families are declared"
        for url in named:
            response = http.get(url)
            assert response.status_code == 200, url
            assert response.headers["content-type"] == "font/woff2", url
            assert response.content[:4] == b"wOF2", url

    def test_the_client_revalidates_every_file_so_a_deploy_never_mixes_versions(self, http):
        """Why, and what a phone did without it: `pages.CLIENT_CACHE_CONTROL`."""
        static = pathlib.Path(STATIC_DIR)
        assets = [served_at(path) for path in [*stylesheets(), *sorted(static.rglob("*.js"))]]
        for asset in assets:
            assert "no-cache" in http.get(asset).headers.get("cache-control", ""), asset
        for path in UI_PATHS:
            assert "no-cache" in http.get(path).headers.get("cache-control", ""), path

        first = http.get("/static/app.js")
        again = http.get("/static/app.js", headers={"If-None-Match": first.headers["etag"]})
        assert again.status_code == 304
        assert "no-cache" in again.headers.get("cache-control", "")

    def test_an_unknown_api_path_is_not_answered_with_the_shell(self, http):
        """A catch-all that returned HTML here would reach a client as unparseable JSON."""
        response = http.get("/api/nothing-here")
        assert response.status_code == 404
        assert "<title>" not in response.text


class TestTheWorkGrid:
    def test_every_held_work_is_listed_with_its_verdict_against_the_quality_minimum(self, http, hold):
        artwork = hold("Chop Suey")
        card = card_for(http.get("/api/works").json(), artwork.id)
        # A thumbnail cannot convey resolution, so the verdict may never be
        # absent from a card that has a master to judge — and it names no screen.
        assert card["fit"] == {"verdict": "meets_minimum"}

    def test_a_small_work_is_shown_and_labelled_rather_than_hidden(self, http, hold):
        """Below the minimum is a warning, never a filter. The curator may still take it."""
        artwork = hold("A postage stamp", width=300, height=200)
        card = card_for(http.get("/api/works").json(), artwork.id)
        assert card["fit"]["verdict"] == "below_minimum"
        assert card["image"]["available"] is True

    def test_a_work_with_no_master_carries_a_reason_rather_than_an_empty_field(self, http, seeded_service):
        """A card with no size must not read like a card whose work is small."""
        held = seeded_service.list_artworks().entries[0].artwork
        card = card_for(http.get("/api/works").json(), held.id)
        assert card["fit"] is None
        assert "no picture yet" in card["fit_note"]
        assert card["image"]["available"] is False
        assert "no picture yet" in card["image"]["note"]

    def test_a_page_describes_its_own_place_in_the_set(self, http, hold):
        for index in range(4):
            hold(f"Work {index}")
        page = http.get("/api/works", params={"limit": 2, "offset": 1}).json()
        assert len(page["works"]) == 2
        assert page["offset"] == 1
        assert page["limit"] == 2
        assert page["truncated"] is True
        assert page["total"] >= 7


class TestThumbnails:
    def test_a_thumbnail_is_served_as_a_jpeg(self, http, hold):
        artwork = hold("Automat")
        response = http.get(f"/api/works/{artwork.id}/thumbnail")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.content.startswith(b"\xff\xd8")

    def test_a_thumbnail_is_far_smaller_than_the_master_it_came_from(self, http, hold, settings):
        """The whole reason this route exists: a grid of the real files is not a page."""
        artwork = hold("Automat", width=4000, height=3000)
        master = (settings.art_root / f"raw/{artwork.id}.jpg").stat().st_size
        assert len(http.get(f"/api/works/{artwork.id}/thumbnail").content) < master / 4

    def test_a_thumbnail_revalidates_rather_than_being_held_for_a_fixed_window(self, http, hold):
        """A cached copy of a replaced master is a superseded acquisition on screen."""
        artwork = hold("Automat")
        response = http.get(f"/api/works/{artwork.id}/thumbnail")
        assert "no-cache" in response.headers["cache-control"]

    def test_a_work_with_no_image_refuses_with_the_reason_shown_on_its_card(self, http, seeded_service):
        empty = next(work for work in seeded_service.list_artworks().entries)
        response = http.get(f"/api/works/{empty.artwork.id}/thumbnail")
        assert response.status_code == 400
        assert "no picture yet" in response.json()["error"]

    def test_a_large_thumbnail_is_the_work_itself_and_bigger_than_the_tile(self, http, hold):
        """Walls' lead: the bare work, at its own aspect, sharper than a tile, never the canvas."""
        artwork = hold("Automat", width=3000, height=4000, mastered=True, mat=True)
        tile = http.get(f"/api/works/{artwork.id}/thumbnail")
        large = http.get(f"/api/works/{artwork.id}/thumbnail", params={"size": "large"})
        assert large.status_code == 200
        assert large.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(tile.content)) as picture:
            tile_edge = max(picture.size)
        with Image.open(io.BytesIO(large.content)) as picture:
            assert picture.size[1] / picture.size[0] == pytest.approx(4000 / 3000, abs=0.01)
            assert max(picture.size) > tile_edge

    def test_a_misspelt_thumbnail_size_is_refused_rather_than_answered_small(self, http, hold):
        artwork = hold("Automat")
        assert http.get(f"/api/works/{artwork.id}/thumbnail", params={"size": "huge"}).status_code == 422

    def test_a_thumbnail_and_the_wall_preview_are_both_the_work_itself(self, http, hold):
        """Both keep the work's own aspect, with no mat: each wall's Player draws the
        mat. A portrait work, so an answer in a screen's shape would show; the
        preview is the larger, because the Work page draws it across a column.
        """
        artwork = hold("Automat", width=3000, height=4000, mastered=True, mat=True)
        tile = http.get(f"/api/works/{artwork.id}/thumbnail")
        preview = http.get(f"/api/works/{artwork.id}/wall-preview")
        assert tile.status_code == preview.status_code == 200
        assert preview.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(tile.content)) as picture:
            assert picture.size[1] / picture.size[0] == pytest.approx(4000 / 3000, abs=0.01)
            tile_edge = max(picture.size)
        with Image.open(io.BytesIO(preview.content)) as picture:
            assert picture.size[1] / picture.size[0] == pytest.approx(4000 / 3000, abs=0.01)
            assert max(picture.size) > tile_edge

    def test_a_wall_preview_revalidates_and_answers_a_held_copy_with_a_304(self, http, hold):
        """A new master image rewrites the preview under the same name, as it does a thumbnail."""
        artwork = hold("Automat", mastered=True)
        first = http.get(f"/api/works/{artwork.id}/wall-preview")
        assert "no-cache" in first.headers["cache-control"]
        again = http.get(f"/api/works/{artwork.id}/wall-preview", headers={"If-None-Match": first.headers["etag"]})
        assert again.status_code == 304

    def test_a_work_with_no_image_has_no_wall_preview_either(self, http, seeded_service):
        empty = next(work for work in seeded_service.list_artworks().entries)
        response = http.get(f"/api/works/{empty.artwork.id}/wall-preview")
        assert response.status_code == 400
        assert "no picture yet" in response.json()["error"]


class TestWorkDetail:
    def test_the_detail_view_carries_what_the_grid_does_not(self, http, hold):
        artwork = hold("Automat", mastered=True, mat=True)
        detail = http.get(f"/api/works/{artwork.id}").json()
        assert detail["work"]["title"] == "Automat"
        assert detail["original"]["width"] == 6000
        assert [source["provider"] for source in detail["sources"]] == ["artic"]
        assert {rendition["kind"] for rendition in detail["renditions"]} == {"presentation_master"}
        assert detail["mat_colors"][0]["hex_rgb"] == "#27285b"

    def test_a_rendition_says_whether_it_still_matches_the_master(self, http, hold, service, settings, decodable_jpeg):
        artwork = hold("Automat", mastered=True)
        source = service.list_sources(artwork.id)[0]
        replacement = f"raw/{artwork.id}-2.jpg"
        decodable_jpeg(settings.art_root / replacement)
        service.record_original(
            artwork_id=artwork.id,
            source_id=source.id,
            path=replacement,
            width=1600,
            height=1200,
            byte_size=10,
            content_hash="a-new-acquisition",
            fetch_status=FetchStatus.OK,
        )
        detail = http.get(f"/api/works/{artwork.id}").json()
        assert [rendition["stale"] for rendition in detail["renditions"]] == [True]

    def test_an_unknown_work_is_refused_with_a_message_written_to_be_shown(self, http):
        response = http.get("/api/works/not-a-work")
        assert response.status_code == 404
        assert "not-a-work" in response.json()["error"]


def _every_key(payload) -> set[str]:
    """Every field name anywhere in a response, however deeply nested.

    Scanning the raw text instead is what the first version of the budget check
    did, and it matched the temporary directory pytest names after the test
    itself — so a check about the payload was reading the filesystem.
    """
    if isinstance(payload, dict):
        return set(payload) | {key for value in payload.values() for key in _every_key(value)}
    if isinstance(payload, list):
        return {key for item in payload for key in _every_key(item)}
    return set()


class TestHealth:
    #: Every observation the panel makes carries these five and nothing that
    #: resembles a judgement — no status, no ok/degraded, no colour. Asserted as a
    #: whole set rather than by naming the fields that must be absent, because the
    #: failure to catch is a *new* field nobody thought to forbid.
    OBSERVATION_FIELDS: ClassVar[set[str]] = {"path", "age_seconds", "absent", "problem", "description", "reported"}

    def test_the_panel_states_an_observation_and_never_a_verdict(self, http):
        health = http.get("/api/health").json()
        [reading] = health["walls"]
        assert reading["heartbeat"]["absent"] is True
        assert "no Player has reported for this wall yet" in reading["heartbeat"]["description"]
        # The fresh deployment's wall has no Player, so none is "this wall's".
        assert reading["display_state"]["state"] == "unassigned"
        assert "this wall's Player" not in reading["heartbeat"]["description"]
        assert set(reading["heartbeat"]) == self.OBSERVATION_FIELDS | {"reported_at"}

    #: What follows the names of walls not reporting (`reports.describe_wall_status`).
    SILENCE_TOLD = (
        "Each wall's own reading says whether nothing was ever written, what could not be read, or when it last reported."
    )

    def test_the_panel_names_the_wall_that_has_not_reported(self, http, wall, shown_by_a_reporting_player):
        """The reason the heartbeat became one file per wall.

        A one-room installation could be told "the Player has not
        reported" and act on it; a two-room one cannot, and one shared heartbeat
        had no way to say which room was dark — the second display would have
        overwritten the first's report every minute. Both walls are on a Player:
        a wall with none is never named as silent (below).
        """
        second = http.post("/api/walls", json={"name": "The study"}).json()
        shown_by_a_reporting_player(wall["wall_id"], second["wall_id"])

        health = http.get("/api/health").json()

        assert {reading["wall_id"] for reading in health["walls"]} == {wall["wall_id"], second["wall_id"]}
        # Named in the order walls are listed in, which is the order every other
        # surface shows them in — so a reader is not asked to hold two orderings.
        assert health["description"] == f"2 of 2 walls have not reported: 'The study', 'The wall'. {self.SILENCE_TOLD}"
        assert [(t["about"], t["subject"], t["state"]) for t in health["troubles"] if t["about"] == "wall"] == [
            ("wall", second["wall_id"], "silent"),
            ("wall", wall["wall_id"], "silent"),
        ]

    def test_a_wall_that_has_reported_is_named_apart_from_one_that_has_not(
        self, http, settings, wall, shown_by_a_reporting_player
    ):
        """The sentence a two-room installation is actually read for.

        On a Player that reports: a wall whose Player has no token
        yet waits for it, and is said to, never named as not having reported.
        """
        second = http.post("/api/walls", json={"name": "The study"}).json()
        shown_by_a_reporting_player(wall["wall_id"], second["wall_id"])
        settings.heartbeat_path(wall["wall_id"]).write_text(
            json.dumps({"reported_at": _now().isoformat()}),
            encoding="utf-8",
        )

        assert http.get("/api/health").json()["description"] == f"'The study' has not reported. {self.SILENCE_TOLD}"

    def test_the_one_wall_installation_gets_a_sentence_about_its_wall(self, http, settings, wall, shown_by_a_player):
        """The sentence every deployment that exists today actually reads.

        Four of this function's five branches were pinned to an exact string and
        this one was not — the single-wall case, which is every installation in
        the world right now. It must not borrow the plural branch's phrasing
        either: "the least recent is" is a comparison, and there is nothing to
        compare one wall against. Two minutes, inside the contract's staleness
        threshold (three), so the wall is reporting.
        """
        shown_by_a_player(wall["wall_id"])
        settings.heartbeat_path(wall["wall_id"]).write_text(
            json.dumps({"reported_at": (_now() - timedelta(minutes=2)).isoformat()}), encoding="utf-8"
        )

        assert http.get("/api/health").json()["description"] == "'The wall' last reported 2 minutes ago."

    def test_a_summary_over_walls_that_have_all_reported_still_states_an_age(self, http, settings, wall, shown_by_a_player):
        """Never "well": the age is the whole answer.

        The *least* recent, deliberately. A summary quoting the freshest would
        read as an all-clear bought from whichever wall happened to report last.
        """
        second = http.post("/api/walls", json={"name": "The study"}).json()
        shown_by_a_player(wall["wall_id"], second["wall_id"])
        settings.heartbeat_path(wall["wall_id"]).write_text(json.dumps({"reported_at": _now().isoformat()}), encoding="utf-8")
        settings.heartbeat_path(second["wall_id"]).write_text(
            json.dumps({"reported_at": (_now() - timedelta(minutes=2)).isoformat()}), encoding="utf-8"
        )

        assert http.get("/api/health").json()["description"] == (
            "Every wall has reported; the least recent is 'The study', 2 minutes ago."
        )

    def test_a_wall_whose_report_is_past_the_threshold_is_named_with_how_long(
        self, http, settings, wall, shown_by_a_reporting_player
    ):
        """The sentence agrees with Walls, which says "Not reporting" past the contract's threshold.

        It once read "every wall has reported; the least recent is 4 days ago"
        while Walls called the same wall silent: two stories about one wall.
        """
        second = http.post("/api/walls", json={"name": "The study"}).json()
        shown_by_a_reporting_player(wall["wall_id"], second["wall_id"])
        settings.heartbeat_path(wall["wall_id"]).write_text(json.dumps({"reported_at": _now().isoformat()}), encoding="utf-8")
        settings.heartbeat_path(second["wall_id"]).write_text(
            json.dumps({"reported_at": (_now() - timedelta(days=4)).isoformat()}), encoding="utf-8"
        )

        health = http.get("/api/health").json()

        assert health["description"] == f"'The study' has not reported for 4 days. {self.SILENCE_TOLD}"
        studied = next(reading for reading in health["walls"] if reading["wall_id"] == second["wall_id"])
        walls = {entry["wall_id"]: entry for entry in http.get("/api/walls").json()["walls"]}
        assert studied["display_state"]["state"] == walls[second["wall_id"]]["display_state"]["state"] == "silent"
        assert [t["words"] for t in health["troubles"] if t["about"] == "wall"] == ["The study has not reported for 4 days"]

    def test_a_wall_with_no_player_is_a_step_not_yet_taken_and_never_a_trouble(self, http, wall):
        """Acceptance 1 of the one health model: `unassigned`, not named, not counted.

        The fresh deployment's own wall, which no Player shows: the masthead once
        said "The wall has not reported" and Status called it the correct reading
        on the same page.
        """
        health = http.get("/api/health").json()

        [reading] = health["walls"]
        assert reading["display_state"]["state"] == "unassigned"
        assert not [trouble for trouble in health["troubles"] if trouble["about"] in {"wall", "player"}]
        assert wall["name"] not in health["description"]
        assert health["description"] == "No Player shows a wall yet, so there is no report to read."

    def test_a_wall_with_no_player_is_left_out_of_the_count_of_walls_a_player_shows(
        self, http, settings, wall, shown_by_a_reporting_player
    ):
        # On a Player that reports: one with no token yet makes its walls wait.
        second = http.post("/api/walls", json={"name": "The study"}).json()
        third = http.post("/api/walls", json={"name": "The landing"}).json()
        shown_by_a_reporting_player(wall["wall_id"], second["wall_id"])
        settings.heartbeat_path(wall["wall_id"]).write_text(json.dumps({"reported_at": _now().isoformat()}), encoding="utf-8")

        silent = http.get("/api/health").json()["description"]
        settings.heartbeat_path(second["wall_id"]).write_text(
            json.dumps({"reported_at": (_now() - timedelta(minutes=2)).isoformat()}), encoding="utf-8"
        )
        reported = http.get("/api/health").json()["description"]

        assert silent == f"'The study' has not reported. {self.SILENCE_TOLD}"
        assert reported == "Every wall a Player shows has reported; the least recent is 'The study', 2 minutes ago."
        assert third["name"] not in silent + reported

    def test_the_screens_state_is_read_over_the_superseded_field_on_the_panel(self, http, settings, wall, shown_by_a_player):
        """Acceptance 2: a report saying the television shows art, with `display_state` dark, reads dark here as on Walls."""
        shown_by_a_player(wall["wall_id"])
        settings.heartbeat_path(wall["wall_id"]).write_text(
            json.dumps(
                {
                    "schema": {"major": 1, "minor": 3},
                    "reported_at": _now().isoformat(),
                    "television_reachable": True,
                    "television_showing_art": True,
                    "current_work_id": "w-dali",
                    "display_state": {"state": "dark", "work_id": None, "since": _now().isoformat()},
                }
            ),
            encoding="utf-8",
        )

        [reading] = http.get("/api/health").json()["walls"]
        [listed] = http.get("/api/walls").json()["walls"]

        assert reading["display_state"]["state"] == listed["display_state"]["state"] == "dark"
        # The same reading, but for its age, which grows between the two requests.
        assert {**reading["display_state"], "age_seconds": None} == {**listed["display_state"], "age_seconds": None}

    def test_a_player_being_set_up_is_never_a_trouble_and_one_not_heard_from_is(self, http, settings):
        """Each Player's state on the panel; the setup states (no token, no report yet) are counted nowhere."""
        added = http.post("/api/clients", json={"name": "The spare Pi"}).json()["client_id"]
        waiting = http.post("/api/clients", json={"name": "The Pi in the hall"}).json()["client_id"]
        quiet = http.post("/api/clients", json={"name": "The Pi in the study"}).json()["client_id"]
        for client_id in (waiting, quiet):
            assert http.post(f"/api/clients/{client_id}/token").status_code == 200
        client_heartbeat_path_in(settings.art_root, quiet).write_text(
            json.dumps({"reported_at": (_now() - timedelta(hours=3)).isoformat(), "outputs": []}),
            encoding="utf-8",
        )

        health = http.get("/api/health").json()

        states = {player["client_id"]: player["state"]["state"] for player in health["players"]}
        assert states == {added: "no_token", waiting: "awaiting_report", quiet: "not_heard_from"}
        assert [(t["about"], t["subject"], t["state"], t["words"]) for t in health["troubles"] if t["about"] == "player"] == [
            ("player", quiet, "not_heard_from", "The Pi in the study has not been heard from for 3 hours")
        ]

    def test_a_player_not_heard_from_and_the_walls_it_shows_are_one_trouble_on_the_player(self, http, settings, wall):
        """One cause, one trouble, naming its walls; a wall silent for another reason is still its own.

        The hall Pi has not reported for three hours and shows two walls whose
        reports are as old. The study Pi reports now and shows the landing,
        which has never reported: that silence is the landing's own.
        """
        stale = (_now() - timedelta(hours=3)).isoformat()
        hall = http.post("/api/clients", json={"name": "The hall Pi"}).json()["client_id"]
        study = http.post("/api/clients", json={"name": "The study Pi"}).json()["client_id"]
        second = http.post("/api/walls", json={"name": "The study"}).json()
        landing = http.post("/api/walls", json={"name": "The landing"}).json()
        for client_id, reported_at, outputs in ((hall, stale, ("hdmi-a-1", "hdmi-a-2")), (study, None, ("hdmi-a-1",))):
            assert http.post(f"/api/clients/{client_id}/token").status_code == 200
            report = {
                "reported_at": reported_at or _now().isoformat(),
                "outputs": [{"name": name, "kind": "framebuffer", "connected": True, "screen": [1920, 1080]} for name in outputs],
            }
            client_heartbeat_path_in(settings.art_root, client_id).write_text(json.dumps(report), encoding="utf-8")
        for wall_id, client_id, output in (
            (wall["wall_id"], hall, "hdmi-a-1"),
            (second["wall_id"], hall, "hdmi-a-2"),
            (landing["wall_id"], study, "hdmi-a-1"),
        ):
            placed = http.post(f"/api/walls/{wall_id}/client", json={"client_id": client_id, "output": output})
            assert placed.status_code == 200, placed.text
        for wall_id in (wall["wall_id"], second["wall_id"]):
            settings.heartbeat_path(wall_id).write_text(json.dumps({"reported_at": stale}), encoding="utf-8")

        health = http.get("/api/health").json()

        silent = {reading["wall_id"] for reading in health["walls"] if reading["display_state"]["state"] == "silent"}
        assert silent == {wall["wall_id"], second["wall_id"], landing["wall_id"]}, "the case itself changed"
        assert [
            (t["about"], t["subject"], t["state"], t["words"]) for t in health["troubles"] if t["about"] in {"wall", "player"}
        ] == [
            ("wall", landing["wall_id"], "silent", "The landing has not reported"),
            (
                "player",
                hall,
                "not_heard_from",
                "The hall Pi has not been heard from for 3 hours, nor have The study and The wall",
            ),
        ]

    def test_what_remains_to_be_set_up_is_stated_by_the_server(self, http, wall):
        """A wall no Player shows, a Player with no token and one with no report yet: steps, never troubles."""
        spare = http.post("/api/clients", json={"name": "The spare Pi"}).json()["client_id"]
        waiting = http.post("/api/clients", json={"name": "The hall Pi"}).json()["client_id"]
        assert http.post(f"/api/clients/{waiting}/token").status_code == 200

        health = http.get("/api/health").json()

        assert [(s["about"], s["subject"], s["state"], s["words"]) for s in health["setup_steps"]] == [
            ("wall", wall["wall_id"], "unassigned", "The wall has no Player yet"),
            # In the order Players lists them, by name.
            ("player", waiting, "awaiting_report", "The hall Pi is waiting for its first report"),
            ("player", spare, "no_token", "The spare Pi has no token yet"),
        ]
        assert not [t for t in health["troubles"] if t["about"] in {"wall", "player"}]

    def test_a_household_with_no_wall_is_told_so_and_never_read_as_all_well(self, http, wall):
        assert http.delete(f"/api/walls/{wall['wall_id']}").status_code == 200

        health = http.get("/api/health").json()

        assert health["walls"] == []
        assert health["setup_steps"] == [{"about": "no_wall", "subject": None, "state": None, "words": "No wall is recorded yet"}]

    def test_a_wall_being_shown_by_a_player_leaves_the_setup_steps(self, http, wall, shown_by_a_player):
        """The step is gone once taken: the wall is on a Player, whose own step (no token yet) takes its place.

        The wall, which has not reported because its Player cannot yet, waits
        for that Player, and is named by the Player's one step,
        never a step of its own: no longer "has no Player yet".
        """
        player = shown_by_a_player(wall["wall_id"])

        steps = http.get("/api/health").json()["setup_steps"]

        assert [(s["about"], s["subject"], s["state"], s["words"]) for s in steps] == [
            ("player", player, "no_token", "The Pi in the hall has no token yet, so The wall waits for it"),
        ]

    @pytest.mark.parametrize(
        ("token", "step", "waits"),
        [
            (
                False,
                ("no_token", "The Pi in the hall has no token yet, so The study and The wall wait for it"),
                ("no_token", "{wall} waits for The Pi in the hall, which has no token yet"),
            ),
            (
                True,
                ("awaiting_report", "The Pi in the hall is waiting for its first report, and so are The study and The wall"),
                ("awaiting_report", "{wall} waits for The Pi in the hall's first report"),
            ),
        ],
        ids=["no_token", "awaiting_report"],
    )
    def test_a_player_being_set_up_that_shows_two_walls_is_one_step_naming_both(
        self, http, wall, shown_by_a_player, token, step, waits
    ):
        """One cause, one step, linked to the Player; each wall says it waits, and nothing is a trouble.

        Before, this household read three steps (each wall's, then the
        Player's), and each wall's panel read "Not reporting" beside "Nothing
        needs attention".
        """
        second = http.post("/api/walls", json={"name": "The study"}).json()
        player = shown_by_a_player(wall["wall_id"], second["wall_id"])
        if token:
            assert http.post(f"/api/clients/{player}/token").status_code == 200

        health = http.get("/api/health").json()

        assert [(s["about"], s["subject"], s["state"], s["words"]) for s in health["setup_steps"]] == [("player", player, *step)]
        assert not [t for t in health["troubles"] if t["about"] in {"wall", "player"}], health["troubles"]
        # Each wall is still `silent` (no readable report, the contract's word),
        # and says why: the Player it waits for, in that Player's setup state.
        assert {entry["wall_name"]: (entry["display_state"]["state"], entry["waiting_for"]) for entry in health["walls"]} == {
            name: (
                "silent",
                {"client_id": player, "name": "The Pi in the hall", "state": waits[0], "words": waits[1].format(wall=name)},
            )
            for name in ("The study", "The wall")
        }
        # The panel's sentence says they wait, and never that they have not reported.
        assert health["description"] == f"The study and The wall wait for {waits[1].split(' for ', 1)[1]}."

    @pytest.mark.parametrize(
        ("walls", "said"),
        [
            (0, "The Pi in the hall has no token yet"),
            (1, "The Pi in the hall has no token yet, so The wall waits for it"),
            (2, "The Pi in the hall has no token yet, so A study and The wall wait for it"),
            (
                5,
                "The Pi in the hall has no token yet, so A study, B study, C study, D study and The wall wait for it",
            ),
        ],
    )
    def test_the_one_step_names_every_wall_that_waits_in_the_servers_list(self, http, wall, shown_by_a_player, walls, said):
        """None, one, two and five walls: the walls in the order they are listed, joined as the server joins names."""
        others = [
            http.post("/api/walls", json={"name": f"{letter} study"}).json()["wall_id"] for letter in "ABCD"[: max(walls - 1, 0)]
        ]
        if walls:
            shown_by_a_player(*others, wall["wall_id"])
        else:
            http.post("/api/clients", json={"name": "The Pi in the hall"})

        steps = http.get("/api/health").json()["setup_steps"]

        assert [s["words"] for s in steps if s["about"] == "player"] == [said]

    def test_a_wall_waits_then_reports_then_its_players_silence_is_a_trouble(self, http, settings, wall, shown_by_a_player):
        """One wall through its Player's setup and after, through the route: no token, a token, a report, then quiet.

        The clock is the reports' instants, which the test writes (the server
        reads the machine's clock): a report now, then the same report three
        hours old, past the contract's staleness.
        """

        def read():
            health = http.get("/api/health").json()
            [entry] = health["walls"]
            return (
                entry["display_state"]["state"],
                entry["waiting_for"] and entry["waiting_for"]["state"],
                [(s["about"], s["state"]) for s in health["setup_steps"]],
                [(t["about"], t["state"], t["words"]) for t in health["troubles"] if t["about"] in {"wall", "player"}],
            )

        def report(at):
            client_heartbeat_path_in(settings.art_root, player).write_text(
                json.dumps(
                    {
                        "reported_at": at.isoformat(),
                        "outputs": [{"name": "hdmi-a-1", "kind": "framebuffer", "connected": True, "screen": [1920, 1080]}],
                    }
                ),
                encoding="utf-8",
            )
            settings.heartbeat_path(wall["wall_id"]).write_text(json.dumps({"reported_at": at.isoformat()}), encoding="utf-8")

        player = shown_by_a_player(wall["wall_id"])
        no_token = read()
        assert http.post(f"/api/clients/{player}/token").status_code == 200
        awaiting = read()
        report(_now())
        reporting = read()
        report(_now() - timedelta(hours=3))
        quiet = read()

        assert no_token == ("silent", "no_token", [("player", "no_token")], [])
        assert awaiting == ("silent", "awaiting_report", [("player", "awaiting_report")], [])
        # A report with no display state of its own reads "Not known", which is no fault and no step.
        assert reporting == ("unreachable", None, [], [])
        assert quiet == (
            "silent",
            None,
            [],
            [("player", "not_heard_from", "The Pi in the hall has not been heard from for 3 hours, nor has The wall")],
        )

    def test_a_wall_whose_reports_stopped_while_its_player_sent_none_of_its_own_is_a_trouble_not_a_wait(
        self, http, settings, wall, shown_by_a_player
    ):
        """The edge of `walls_waiting`: a Player with a token and no report of its own explains a wall never written.

        A wall whose own reports came and stopped has gone quiet, which is the trouble it always was.
        """
        player = shown_by_a_player(wall["wall_id"])
        assert http.post(f"/api/clients/{player}/token").status_code == 200
        stale = (_now() - timedelta(hours=3)).isoformat()
        settings.heartbeat_path(wall["wall_id"]).write_text(json.dumps({"reported_at": stale}), encoding="utf-8")

        health = http.get("/api/health").json()

        [entry] = health["walls"]
        assert (entry["display_state"]["state"], entry["waiting_for"]) == ("silent", None)
        assert [(t["about"], t["words"]) for t in health["troubles"] if t["about"] in {"wall", "player"}] == [
            ("wall", "The wall has not reported for 3 hours")
        ]
        assert [(s["about"], s["words"]) for s in health["setup_steps"]] == [
            ("player", "The Pi in the hall is waiting for its first report")
        ]

    def test_a_wall_waiting_for_its_player_can_still_be_hung(self, http, wall, shown_by_a_player):
        """A waiting wall is said as waiting, and allows what any wall does: a theme hangs on it, and it still waits."""
        player = shown_by_a_player(wall["wall_id"])
        theme = http.post("/api/themes", json={"name": "Late night"}).json()

        hung = http.post(f"/api/themes/{theme['theme_id']}/activate", json={"wall_id": wall["wall_id"]})

        assert hung.status_code == 200, hung.text
        health = http.get("/api/health").json()
        assert [entry["waiting_for"]["client_id"] for entry in health["walls"]] == [player]
        assert [(s["about"], s["subject"]) for s in health["setup_steps"]] == [("player", player)]

    def test_failed_fetches_are_counted_with_the_newest_failures_age(self, http, accepted, store):
        """Acceptance 5: three failed rows, the newest two hours old, read 3 and its age; none, no observation.

        Rows written as the queue's worker would have left them (the suite runs no
        worker): two that will be tried again, a day after a second failure, and
        one given up on, whose failure instant the queue does not record.
        """
        assert http.get("/api/health").json()["failed_fetches"] is None
        assert not [t for t in http.get("/api/health").json()["troubles"] if t["about"] == "failed_fetches"]

        now = _now()
        for title, failed_ago in (("Nighthawks", timedelta(hours=2)), ("Automat", timedelta(hours=5))):
            store.set_queued_acquisition(
                QueuedAcquisition(
                    artwork_id=accepted(title).id, failures=2, next_try_at=now - failed_ago + timedelta(days=1), detail="a 404."
                )
            )
        store.set_queued_acquisition(QueuedAcquisition(artwork_id=accepted("Chop Suey").id, failures=4, detail="a 404."))

        health = http.get("/api/health").json()
        found = health["failed_fetches"]

        assert (found["count"], found["will_retry"], found["given_up"], found["age_unknown"]) == (3, 2, 1, 1)
        assert found["newest_age_seconds"] == pytest.approx(2 * 3600, abs=30)
        assert found["description"].startswith("The queue holds 3 works whose picture could not be fetched; the newest")
        # The figure Activity › Queue counts, so the badge and the page cannot disagree.
        assert found["count"] == http.get("/api/acquisitions").json()["failing"]
        assert [t["words"] for t in health["troubles"] if t["about"] == "failed_fetches"] == ["3 works could not fetch a picture"]

    def test_a_wall_whose_next_feed_is_too_large_is_a_trouble_on_both_surfaces_until_one_fits(
        self, http, services, settings, wall, ready_work, shown_by_a_reporting_player, monkeypatch
    ):
        """A theme grown past the bound a Player reads stops the wall rolling forward: Status says so, and stops when it fits.

        The bound is lowered past the wall's feed (as the publisher's tests
        do), the feed aged to under the horizon a roll leaves, and the wall's
        Player reports: the roll is refused and the wall keeps its feed. Before,
        only the journal said so, once. The trouble is the health answer's and
        `art_display(action='status')`'s alike, and a feed of the wall published
        again ends it.
        """
        from arrt.mcp import bindings
        from arrt.programming import feeds as feeds_module

        wall_id = wall["wall_id"]
        shown_by_a_reporting_player(wall_id)
        theme = services.display.add_theme(name="Late night")
        for title in ("Nighthawks", "Automat"):
            services.display.add_to_theme(theme_id=theme.id, artwork_id=ready_work(title).id)
        services.display.activate_theme(theme.id, wall_id=wall_id)
        path = settings.manifest_v2_path(wall_id)
        document = json.loads(path.read_text(encoding="utf-8"))
        for span in [document["schedule"]["horizon"], *document["schedule"]["slots"]]:
            for key in ("from", "until"):
                span[key] = (datetime.fromisoformat(span[key]) - timedelta(days=1, hours=1)).isoformat()
        path.write_text(json.dumps(document), encoding="utf-8")
        aged = path.read_bytes()
        assert not [t for t in http.get("/api/health").json()["troubles"] if t["about"] == "feed"]
        bound = feeds_module.FEED_MAX_BYTES
        monkeypatch.setattr(feeds_module, "FEED_MAX_BYTES", 1024, raising=False)

        beat = {"schema": {"major": 1, "minor": 1}, "reported_at": _now().isoformat(), "current_work_id": None}
        services.display.record_heartbeat(wall_id, beat)

        assert path.read_bytes() == aged, "the roll was not refused, so nothing is held back"
        said = [t for t in http.get("/api/health").json()["troubles"] if t["about"] == "feed"]
        told = [t for t in bindings._wall_status(services, {})["troubles"] if t["about"] == "feed"]
        assert [(t["subject"], t["state"]) for t in said] == [(wall_id, None)]
        assert said[0]["words"].startswith(f"{wall['name']}'s new feed is too large for its Player")
        assert told == said

        monkeypatch.setattr(feeds_module, "FEED_MAX_BYTES", bound, raising=False)
        services.display.activate_theme(theme.id, wall_id=wall_id)

        assert not [t for t in http.get("/api/health").json()["troubles"] if t["about"] == "feed"]
        assert not [t for t in bindings._wall_status(services, {})["troubles"] if t["about"] == "feed"]

    def test_every_kind_of_trouble_is_listed_on_the_model_and_linked_from_status_but_those_mended_on_it(self):
        """`TroubleKind` is the kinds' owner; `TroubleOut`'s field says each, and Status links each to its page but the
        backup and Heresay, whose panels are on Status itself.

        Read from the two files a reader of the answer reads: the model's field
        comment and `screens/health.js`'s `troubleTarget`. A kind added to the
        server and to neither is a trouble Status cannot send anyone to mend.
        """
        import inspect

        from arrt.http import models
        from arrt.services.health import TroubleKind

        documented = inspect.getsource(models.TroubleOut)
        linking = (STATIC_DIR / "screens" / "health.js").read_text(encoding="utf-8")
        begins = linking.index("function troubleTarget(")
        target = linking[begins : linking.index("\n}\n", begins)]

        assert [kind for kind in TroubleKind if f"`{kind}`" not in documented] == []
        on_status = [TroubleKind.BACKUP, TroubleKind.HERESAY]
        assert [kind for kind in TroubleKind if f'trouble.about === "{kind}"' not in target] == on_status

    def test_the_panel_reports_what_the_display_plane_said_about_itself(self, http, settings, wall):
        """The failure table maps TV, panel and last-error state onto this document.

        Until it reached the payload those rows named a signal nothing displayed —
        a monitoring plan whose evidence lived only in a file no surface opened.
        Handed through untouched rather than unpacked into named fields, because
        `reported_at` is the only key the strategy makes contract and inventing
        more here would be a second contract the writer never agreed to.
        """
        settings.heartbeat_path(wall["wall_id"]).write_text(
            json.dumps(
                {
                    # The keys a Player's writer actually emits. They were
                    # invented here — `tv_connected` — while no writer existed, and
                    # a fixture naming a field nothing produces is how a surface
                    # gets built against a document that never arrives. The server
                    # and the Player cannot import each other, so what holds them together
                    # is each holding its key to the contract's `instant_key`.
                    "reported_at": _now().isoformat(),
                    "television_reachable": False,
                    "last_error": "the television refused the pairing token",
                    # And one key no writer emits, because pass-through of the
                    # unrecognised is the actual property under test: the reader
                    # hands the whole object over rather than unpacking fields it
                    # knows, so a writer may add one without a curation release.
                    "some_future_field": 17,
                }
            ),
            encoding="utf-8",
        )
        [reading] = http.get("/api/health").json()["walls"]
        assert reading["wall_name"] == wall["name"]
        heartbeat = reading["heartbeat"]
        assert heartbeat["absent"] is False
        assert heartbeat["reported"]["television_reachable"] is False
        assert heartbeat["reported"]["last_error"] == "the television refused the pairing token"
        assert heartbeat["reported"]["some_future_field"] == 17

    def test_an_age_is_stated_in_the_unit_a_person_reads_it_in(self, http, settings, wall):
        """ "345600 seconds ago" is a conversion the reader has to do themselves.

        On the one surface built so they would not have to, and for the failure it
        exists to catch — a Player that has been down since Tuesday.
        """
        settings.heartbeat_path(wall["wall_id"]).write_text(
            json.dumps({"reported_at": (_now() - timedelta(days=4)).isoformat()}),
            encoding="utf-8",
        )
        assert "4 days ago" in http.get("/api/health").json()["walls"][0]["heartbeat"]["description"]

    def test_the_panel_says_plainly_that_no_backup_has_ever_been_recorded(self, http):
        """A true observation before the backup job exists, which is why it ships first.

        The alternative — building this alongside the job — is what left the two
        entries waiting on each other, and an absent reading is exactly what this
        panel's contract is for: it states what was found, and nothing is a
        finding.
        """
        backup = http.get("/api/health").json()["backup"]
        assert backup["absent"] is True
        assert backup["age_seconds"] is None
        assert "nothing has written one yet" in backup["description"]
        assert set(backup) == self.OBSERVATION_FIELDS | {"completed_at"}

    def test_a_recorded_backup_is_reported_with_its_age(self, http, settings, shared_clock):
        """The moment a writer lands, this reports real ages with nothing to wire.

        Written against the contract the backup job meets — the receipt's
        filename and its `completed_at` key — so a job that spelled either
        differently fails here rather than reporting a fresh backup for ever.
        """
        receipt = settings.art_root / BACKUP_RECEIPT_FILENAME
        receipt.write_text(
            json.dumps(
                {
                    # On the services' clock, which the reading counts the age to.
                    "completed_at": (shared_clock() - timedelta(days=6)).isoformat(),
                    "destination": "nas.lan:/volume1/backups/catalogue-2026-08-05.sqlite",
                }
            ),
            encoding="utf-8",
        )
        backup = http.get("/api/health").json()["backup"]
        assert backup["absent"] is False
        assert "6 days ago" in backup["description"]
        assert backup["reported"]["destination"].endswith("catalogue-2026-08-05.sqlite")

    def test_no_budget_balance_appears_anywhere_on_the_panel(self, http):
        """The month's budget is the sidebar's, from `/api/budget`, and never this panel's.

        Shown since the owner's ruling of 2026-10-07, which reversed the
        2026-08-04 decision to show it nowhere. It stays off this panel: the
        panel states observations with their ages, and `limit_remaining` fails
        by inversion rather than by staleness (it reads non-zero while calls are
        already refused), so an age beside it would not warn about the case that
        bites. The sidebar says what is left; the provider's refusal at the cap
        says the month's budget is spent.
        """
        named = _every_key(http.get("/api/health").json())
        assert not [key for key in named if any(word in key for word in ("limit", "credit", "balance", "budget"))]
        # And the panel is these observations and no others. The check above would
        # pass for a balance carried under a name that dodges those four words.
        # `description` is the walls' own summary rather than another signal —
        # it states nothing the readings beside it do not. `sources` is the
        # installed source plugins, added with them; its own keys are covered by
        # the word check above. `pictures` is the picture store's files and bytes,
        # added 2026-10-06 by the owner's ruling that the store has no ceiling and
        # is watched here instead. There is no `artwork_box`: the geometry was one
        # television's, and the owner removed it on 2026-10-08. `watches` is
        # the overdue Watches and whether a spent allowance holds one, added
        # 2026-11-09 because a Watch runs with nobody watching.
        # `players`, `failed_fetches` and `troubles` are the one health model:
        # each Player's state, the queue's failed works, and
        # the faults among every reading here, which the masthead counts.
        # `setup_steps` is what remains to be set up, which it states and never
        # counts: a step, never a verdict. `heresay` is what waits to be told to
        # Heresay and whether sending is on, added 2026-11-29: a queue that
        # fills whether or not anything is sent is watched here.
        assert set(http.get("/api/health").json()) == {
            "walls",
            "description",
            "backup",
            "sources",
            "pictures",
            "watches",
            "players",
            "failed_fetches",
            "troubles",
            "setup_steps",
            "heresay",
        }

    def test_each_installed_sources_yield_is_counted_from_the_library(self, http, hold):
        """`GET /api/sources/yields`, one row per plugin the health reading lists, in its order.

        Read twice around holding a work, so the figures are shown to come from
        the records behind this server rather than from a constant that happens
        to match a fresh library.
        """
        before = http.get("/api/sources/yields").json()["sources"]
        names = [source["name"] for source in http.get("/api/health").json()["sources"]]
        assert [row["name"] for row in before] == names == ["artic"]
        assert set(before[0]) == {"name", "offered", "chosen", "only_here", "median_long_edge"}

        hold("A work held from the Art Institute")
        after = http.get("/api/sources/yields").json()["sources"][0]

        assert after["offered"] == before[0]["offered"] + 1
        assert after["chosen"] == before[0]["chosen"] + 1
        assert after["only_here"] == before[0]["only_here"] + 1


class TestTheWholeLoop:
    def test_the_whole_curatorial_loop_runs_over_http(self, http, hold, wall):
        """The whole curatorial loop, start to finish.

        See the works, build a theme, put it on the wall, and read exactly why a
        work that is in the theme is not on the wall.
        """
        ready = hold("Chop Suey", mastered=True, mat=True)
        no_mat = hold("Chosen but unmatted", mastered=True)
        no_render = hold("Acquired but unrendered", mat=True)

        works = http.get("/api/works").json()["works"]
        assert {ready.id, no_mat.id, no_render.id} <= {work["artwork_id"] for work in works}

        theme = http.post("/api/themes", json={"name": "Late night"}).json()
        for artwork in (ready, no_mat, no_render):
            added = http.post(f"/api/themes/{theme['theme_id']}/works", json={"artwork_id": artwork.id})
            assert added.status_code == 200
        assert [work["artwork_id"] for work in added.json()["works"]] == [ready.id, no_mat.id, no_render.id]

        activated = http.post(f"/api/themes/{theme['theme_id']}/activate", json={"wall_id": wall["wall_id"]})
        assert activated.status_code == 200
        published = activated.json()

        assert [entry["artwork_id"] for entry in published["entries"]] == [ready.id]
        # The half a list-only view drops silently, and the reason this criterion
        # says "exactly why" rather than "which".
        excluded = {exclusion["artwork_id"]: exclusion for exclusion in published["exclusions"]}
        assert excluded[no_mat.id]["reason"] == "no_mat_color"
        assert "No mat colour has been chosen" in excluded[no_mat.id]["detail"]
        assert excluded[no_render.id]["reason"] == "no_rendition"
        assert "its copy for the walls has not been made" in excluded[no_render.id]["detail"]
        assert published["summary"] == "1 of 3 works in this theme is on the wall; 2 are not currently displayable."

        # And the standing view of the wall agrees with what activation returned.
        standing = http.get("/api/manifest", params={"wall_id": wall["wall_id"]}).json()
        assert standing["theme"]["theme_id"] == theme["theme_id"]
        # Named, so a confirmation built from this response says which room —
        # even while there is one wall and the answer looks obvious.
        assert (standing["wall_id"], standing["wall_name"]) == (wall["wall_id"], wall["name"])
        assert [entry["artwork_id"] for entry in standing["entries"]] == [ready.id]
        assert len(standing["exclusions"]) == 2

    def test_activating_a_theme_publishes_the_manifest_the_display_plane_reads(self, http, hold, settings, wall):
        """Activation changes the wall, so it must write the file, not only the row."""
        artwork = hold("Automat", mastered=True, mat=True)
        theme = http.post("/api/themes", json={"name": "Late night"}).json()
        http.post(f"/api/themes/{theme['theme_id']}/works", json={"artwork_id": artwork.id})
        http.post(f"/api/themes/{theme['theme_id']}/activate", json={"wall_id": wall["wall_id"]})
        assert settings.manifest_v2_path(wall["wall_id"]).is_file()


class TestThemeOrder:
    @pytest.fixture
    def theme_with_three(self, http, hold):
        works = [hold(f"Work {index}") for index in range(3)]
        theme = http.post("/api/themes", json={"name": "Evening"}).json()
        for artwork in works:
            http.post(f"/api/themes/{theme['theme_id']}/works", json={"artwork_id": artwork.id})
        return theme["theme_id"], [artwork.id for artwork in works]

    def test_a_work_can_be_moved_and_the_new_order_comes_back(self, http, theme_with_three):
        theme_id, ids = theme_with_three
        response = http.post(f"/api/themes/{theme_id}/works/{ids[2]}/position", json={"position": 0})
        assert [work["artwork_id"] for work in response.json()["works"]] == [ids[2], ids[0], ids[1]]

    def test_a_work_can_be_removed_and_the_rest_keep_their_order(self, http, theme_with_three):
        theme_id, ids = theme_with_three
        response = http.request("DELETE", f"/api/themes/{theme_id}/works/{ids[1]}")
        assert [work["artwork_id"] for work in response.json()["works"]] == [ids[0], ids[2]]

    def test_the_theme_listing_names_the_walls_each_theme_hangs_on(self, http, theme_with_three, wall):
        """A boolean could say "on the wall"; only a list can say which, and how many."""
        theme_id, _ = theme_with_three
        http.post(f"/api/themes/{theme_id}/activate", json={"wall_id": wall["wall_id"]})

        themes = http.get("/api/themes").json()["themes"]

        hung = {entry["theme"]["theme_id"]: entry["hanging_on"] for entry in themes}
        assert [where["wall_id"] for where in hung[theme_id]] == [wall["wall_id"]]
        assert [where["name"] for where in hung[theme_id]] == [wall["name"]]
        # And every other theme says plainly that it hangs nowhere, which is an
        # ordinary state rather than an absent field.
        assert all(hung[other] == [] for other in hung if other != theme_id)


class TestRefusalsReachTheCurator:
    def test_a_refused_operation_returns_the_service_message(self, http):
        response = http.post("/api/themes/nope/works", json={"artwork_id": "also-nope"})
        assert response.status_code == 404
        assert "nope" in response.json()["error"]

    def test_asking_for_the_wall_with_no_active_theme_says_so(self, http, wall):
        response = http.get("/api/manifest", params={"wall_id": wall["wall_id"]})
        assert response.status_code == 400
        assert response.json()["error"]

    def test_a_duplicate_theme_name_is_refused_rather_than_silently_accepted(self, http):
        http.post("/api/themes", json={"name": "Evening"})
        response = http.post("/api/themes", json={"name": "Evening"})
        assert response.status_code == 400


class TestStateThatIsEasyToHide:
    def test_an_archived_work_still_lists_and_says_it_is_archived(self, http, hold, service):
        """The catalogue lists accepted and archived together — that is what "everything we hold" means.

        So the surface has to carry the difference. A card that shows an archived
        work exactly as it shows a live one is the same silence the exclusion
        report exists to break, one screen earlier.
        """
        artwork = hold("Withdrawn")
        service.archive_artwork(artwork.id)
        card = card_for(http.get("/api/works").json(), artwork.id)
        assert card["status"] == "archived"

    def test_a_status_filter_reaches_the_catalogue(self, http, hold, service):
        """Asserted through a value no default produces: the filter is optional and omitting it lists both."""
        live = hold("Still here")
        gone = hold("Withdrawn")
        service.archive_artwork(gone.id)

        archived = http.get("/api/works", params={"status": "archived"}).json()
        ids = {work["artwork_id"] for work in archived["works"]}
        assert gone.id in ids
        assert live.id not in ids

    def test_an_archived_work_leaves_the_wall_with_its_reason_stated(self, http, hold, service, wall):
        artwork = hold("Withdrawn", mastered=True, mat=True)
        theme = http.post("/api/themes", json={"name": "Late night"}).json()
        http.post(f"/api/themes/{theme['theme_id']}/works", json={"artwork_id": artwork.id})
        service.archive_artwork(artwork.id)

        published = http.post(f"/api/themes/{theme['theme_id']}/activate", json={"wall_id": wall["wall_id"]}).json()
        assert published["entries"] == []
        assert published["exclusions"][0]["reason"] == "archived"
        # Membership is curatorial and survives archiving: the work stays in the
        # theme and simply stops being shown.
        assert published["considered"] == 1


class TestThumbnailRevalidation:
    def test_a_conditional_request_is_answered_with_an_empty_304(self, http, hold):
        """`no-cache` is only affordable if revalidation is cheap.

        `FileResponse` sets an ETag and never reads one — only `StaticFiles`
        compares them, and these files are generated rather than served from a
        directory. Without the check in the handler this returns 200 and the
        whole image, so every repaint of the grid re-downloads every thumbnail.
        """
        artwork = hold("Automat")
        first = http.get(f"/api/works/{artwork.id}/thumbnail")
        etag = first.headers["etag"]

        again = http.get(f"/api/works/{artwork.id}/thumbnail", headers={"If-None-Match": etag})
        assert again.status_code == 304
        assert again.content == b""
        assert again.headers["cache-control"] == first.headers["cache-control"]

    def test_a_stale_validator_gets_the_new_image_rather_than_a_304(self, http, hold, service, settings, decodable_jpeg):
        """The half that matters: revalidating must not confirm a superseded picture."""
        artwork = hold("Automat", width=1600, height=1200)
        stale_etag = http.get(f"/api/works/{artwork.id}/thumbnail").headers["etag"]

        source = service.list_sources(artwork.id)[0]
        replacement = f"raw/{artwork.id}-2.jpg"
        decodable_jpeg(settings.art_root / replacement, width=600, height=1500)
        service.record_original(
            artwork_id=artwork.id,
            source_id=source.id,
            path=replacement,
            width=600,
            height=1500,
            byte_size=(settings.art_root / replacement).stat().st_size,
            content_hash="a-new-acquisition",
            fetch_status=FetchStatus.OK,
        )

        response = http.get(f"/api/works/{artwork.id}/thumbnail", headers={"If-None-Match": stale_etag})
        assert response.status_code == 200
        assert response.content != b""

    def test_a_new_mat_leaves_the_wall_preview_as_it_was(self, http, hold, services):
        """The mat is drawn by each wall's Player, so the Work page's picture is the
        work itself and a browser's held copy stays current through a mat change."""
        artwork = hold("Automat", mastered=True, mat=True)
        etag = http.get(f"/api/works/{artwork.id}/wall-preview").headers["etag"]

        services.preparation.set_mat(artwork.id, "#6e4848")

        response = http.get(f"/api/works/{artwork.id}/wall-preview", headers={"If-None-Match": etag})
        assert response.status_code == 304

    def test_a_wildcard_validator_matches_whatever_is_held(self, http, hold):
        """`*` matches any current representation, per RFC 9110.

        By the time the route answers, the file exists — so there is a current
        representation and the answer is 304. Tested because the first version of
        this helper documented the case and did not implement it.
        """
        artwork = hold("Automat")
        http.get(f"/api/works/{artwork.id}/thumbnail")

        response = http.get(f"/api/works/{artwork.id}/thumbnail", headers={"If-None-Match": "*"})
        assert response.status_code == 304
        assert response.content == b""

    def test_a_weak_validator_matches_the_strong_tag_it_was_derived_from(self, http, hold):
        """A conditional GET performs a weak comparison, so `W/"x"` and `"x"` are one tag."""
        artwork = hold("Automat")
        etag = http.get(f"/api/works/{artwork.id}/thumbnail").headers["etag"]

        response = http.get(f"/api/works/{artwork.id}/thumbnail", headers={"If-None-Match": f"W/{etag}"})
        assert response.status_code == 304

    def test_an_unrelated_validator_gets_the_image(self, http, hold):
        """The negative case, so the three above are not passing for the wrong reason."""
        artwork = hold("Automat")
        response = http.get(f"/api/works/{artwork.id}/thumbnail", headers={"If-None-Match": '"not-this-one"'})
        assert response.status_code == 200
        assert response.content.startswith(b"\xff\xd8")

    def test_a_browser_offering_several_validators_still_matches(self, http, hold):
        """A client that has seen two versions of a URL sends both tags."""
        artwork = hold("Automat")
        etag = http.get(f"/api/works/{artwork.id}/thumbnail").headers["etag"]

        offered = f'"something-older", {etag}'
        assert http.get(f"/api/works/{artwork.id}/thumbnail", headers={"If-None-Match": offered}).status_code == 304


class TestWhatTheWallSummaryClaims:
    """All three branches of the one sentence both surfaces state.

    It is shared code, so a change here changes what an agent is told as well as
    what a curator reads — and prose that ships to a caller is behaviour.
    """

    def test_an_empty_theme_says_it_is_empty_rather_than_reporting_zero_of_zero(self, http, wall):
        theme = http.post("/api/themes", json={"name": "Nothing yet"}).json()
        published = http.post(f"/api/themes/{theme['theme_id']}/activate", json={"wall_id": wall["wall_id"]}).json()

        assert published["summary"] == "This theme holds no works yet, so nothing is on the wall."
        assert published["considered"] == 0

    def test_a_theme_with_nothing_missing_states_the_full_count(self, http, hold, wall):
        """ "2 of 2" is what makes "1 of 2" legible, so the clean case is stated too."""
        theme = http.post("/api/themes", json={"name": "All good"}).json()
        for title in ("Automat", "Chop Suey"):
            artwork = hold(title, mastered=True, mat=True)
            http.post(f"/api/themes/{theme['theme_id']}/works", json={"artwork_id": artwork.id})

        published = http.post(f"/api/themes/{theme['theme_id']}/activate", json={"wall_id": wall["wall_id"]}).json()

        assert published["summary"] == "All 2 works in this theme are on the wall."
        assert published["exclusions"] == []

    def test_the_browser_summary_carries_no_pointer_at_a_tool_result_field(self, http, hold, wall):
        """The shared sentence stops at the counts; `not_on_the_wall` is the MCP surface's word.

        A browser has no field by that name, so a summary naming one would be
        telling a curator to look at something that is not on their screen.
        """
        theme = http.post("/api/themes", json={"name": "Mixed"}).json()
        artwork = hold("Unrendered", mat=True)
        http.post(f"/api/themes/{theme['theme_id']}/works", json={"artwork_id": artwork.id})

        published = http.post(f"/api/themes/{theme['theme_id']}/activate", json={"wall_id": wall["wall_id"]}).json()

        assert "not_on_the_wall" not in published["summary"]
        assert published["summary"] == (
            "0 of 1 work in this theme is on the wall; 1 is not currently displayable, so the wall is dark."
        )


class TestPagingPastTheCatalogueCap:
    """The API caps a page at 100 and the catalogue target is thousands of works.

    The client pages to the end. These pin the server half of that contract —
    that `offset` is honoured and `truncated` is truthful — because the client's
    loop is only correct if those two are.

    The target moved from hundreds to thousands on 2026-08-10, which makes both
    assertions matter more rather than less: whatever replaces the client's
    fetch-everything loop with real paging rests on the same two guarantees, and
    a `truncated` that lies is worse the further the catalogue outruns one page.
    """

    def test_offset_returns_the_next_works_rather_than_the_same_ones(self, http, hold):
        held = sorted(hold(f"Work {index:02d}").id for index in range(6))
        first = http.get("/api/works", params={"limit": 3, "offset": 0}).json()
        second = http.get("/api/works", params={"limit": 3, "offset": 3}).json()

        assert len(first["works"]) == 3
        assert not ({w["artwork_id"] for w in first["works"]} & {w["artwork_id"] for w in second["works"]})
        assert len(held) == 6

    def test_paging_to_the_end_reaches_every_work_exactly_once(self, http, hold):
        """The client's loop, run against the real surface.

        With a page size of 2 over nine works this makes five requests, the last
        of which must report `truncated` false — the condition the loop stops on.
        A `truncated` that stayed true would spin forever.
        """
        for index in range(6):
            hold(f"Work {index:02d}")

        seen, total, pages = [], None, 0
        while pages < 50:
            body = http.get("/api/works", params={"limit": 2, "offset": len(seen)}).json()
            total = body["total"]
            seen.extend(work["artwork_id"] for work in body["works"])
            pages += 1
            if not body["truncated"] or not body["works"]:
                break

        assert len(seen) == total, "paging stopped before the end"
        assert len(set(seen)) == len(seen), "a work was returned on two pages"
        assert total >= 9

    def test_the_last_page_reports_itself_as_complete(self, http, hold):
        """`truncated` is what the client stops on, so a wrong one is an infinite loop."""
        hold("Only one more")
        total = http.get("/api/works", params={"limit": 1}).json()["total"]
        last = http.get("/api/works", params={"limit": 1, "offset": total - 1}).json()

        assert last["truncated"] is False
        assert len(last["works"]) == 1
