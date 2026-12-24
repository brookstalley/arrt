"""What to look at and where to go from it, over the real HTTP surface and by `art_wander`, answering alike."""

import json
from datetime import timedelta

import httpx
import pytest
from fakes import FakeRegistry
from galleries import a_picture
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image, ImageDraw
from registry_scenes import a_proposal, a_topic, an_artist, entries

from arrt.library.registry import RegistryUnavailable, TopicKind
from arrt.persistence.discovery_records import ResolutionStatus, Verdict
from arrt.persistence.records import FacetDerivation, Showing, VocabularyKind

MONET = "Q296"


@pytest.fixture
def registry():
    return FakeRegistry(
        artists={MONET: an_artist(MONET, "Claude Monet", entries("1", 12))},
        topics={"Q40415": a_topic("Q40415", "Impressionism", TopicKind.MOVEMENT)},
    )


def a_boat() -> Image.Image:
    picture = Image.new("RGB", (600, 400), "#9fb0bd")
    draw = ImageDraw.Draw(picture)
    draw.polygon([(180, 230), (300, 230), (270, 265), (205, 265)], fill="#201810")
    draw.polygon([(235, 90), (235, 220), (300, 220)], fill="#f6efe0")
    draw.line((230, 80, 230, 230), fill="#201810", width=6)
    return picture


@pytest.fixture
def harbour(services, store, wall_id, shared_clock, a_player_shows_the_wall):
    """Twenty-four works; one hangs now, some hung long ago, one was made a hundred years ago, and Monet is matched."""
    now = shared_clock()
    works = []
    for number in range(24):
        works.append(
            a_picture(
                services,
                f"Boat {number}",
                artist="Claude Monet" if number < 3 else f"Painter {number}",
                date="1926" if number == 5 else str(1700 + 9 * number),
                medium=("Oil on canvas", "Etching", "Pastel")[number % 3],
                dimensions=f"{40 + number} x {50 + number} cm",
                palette=(("Blue", "Grey", "Red", "Green", "White")[number % 5],),
                facets={VocabularyKind.SUBJECT: [("Boat", "Harbour", "Storm", "Fisherman")[number % 4]]},
                mat="#c8c2b4",
                draw=a_boat,
            )
        )
        if number > 8:
            then = now - timedelta(days=10 * number)
            store.save_showing(Showing(wall_id=wall_id, work_id=works[-1].id, started_at=then, last_seen_at=then))
    services.identity.set_artist_identity(works[0].artist_id, MONET)
    reported = shared_clock().isoformat()
    services.display.record_heartbeat(
        wall_id,
        {
            "schema": {"major": 1, "minor": 3},
            "display_state": {"state": "showing_art", "work_id": works[23].id, "since": reported},
            "reported_at": reported,
        },
    )
    services.finds.gather()
    return works


ASKED = {
    "today": lambda works: ("/api/today", {"action": "today"}),
    "finds": lambda works: ("/api/today/finds", {"action": "finds"}),
    "search": lambda _works: (
        "/api/search?q=blue%2018th%20century&limit=2",
        {"action": "search", "q": "blue 18th century", "limit": 2},
    ),
    "related": lambda works: (f"/api/works/{works[0].id}/related", {"action": "related", "artwork_id": works[0].id}),
    "beyond a held work": lambda works: (
        f"/api/works/{works[0].id}/beyond",
        {"action": "beyond", "artwork_id": works[0].id},
    ),
    "beyond any work": lambda works: ("/api/registry/works/Q10/beyond", {"action": "beyond", "qid": "Q10"}),
    "life": lambda works: (f"/api/works/{works[12].id}/life", {"action": "life", "artwork_id": works[12].id}),
}

#: What an agent's card of a work and the browser's both say, by one name.
SHARED = ("artwork_id", "title", "date_created", "medium", "status", "year", "height_cm", "width_cm", "palette", "mat")


def as_an_agent_reads_it(answer):
    """A route's answer with each work cut to what an agent's card carries: the artist by name, and `SHARED`."""
    if isinstance(answer, list):
        return [as_an_agent_reads_it(each) for each in answer]
    if not isinstance(answer, dict):
        return answer
    if "artwork_id" in answer:
        artist = answer["artist"]
        return {**{name: answer[name] for name in SHARED}, "artist": None if artist is None else artist["name"]}
    return {name: as_an_agent_reads_it(value) for name, value in answer.items()}


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


async def wander(server_url: str, **arguments) -> tuple[dict, bool]:
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("art_wander", arguments)
    return json.loads(result.content[0].text), bool(result.isError)


@pytest.mark.parametrize("question", ASKED)
async def test_an_agent_and_a_page_are_told_the_same(server_url, http, harbour, question):
    path, arguments = ASKED[question](harbour)

    route = http.get(path).raise_for_status().json()
    tool, failed = await wander(server_url, **arguments)

    assert not failed
    assert tool.pop("success") is True
    assert tool == as_an_agent_reads_it(route)


async def test_the_first_finds_say_how_large_each_picture_is_to_both(server_url, http, services):
    """An empty library's, which the server carries the sizes of, so the first page anybody sees is laid out at once."""
    services.finds.gather()
    route = http.get("/api/today/finds").raise_for_status().json()
    tool, _ = await wander(server_url, action="finds")

    sizes = [find["picture"] for find in route["finds"]]
    assert len(sizes) == 8
    assert all(size["width"] > 0 and size["height"] > 0 for size in sizes)
    assert [find["picture"] for find in tool["finds"]] == sizes


def test_today_has_the_shape_the_page_is_built_on(http, harbour, wall_id):
    today = http.get("/api/today").raise_for_status().json()

    assert set(today) == {"date", "lead", "detail", "thread", "unseen", "anniversary", "waiting", "scans_to_check"}
    assert today["date"] == "2026-01-01"
    assert today["lead"]["work"]["artwork_id"] == harbour[23].id
    assert today["lead"]["why"]["kind"] == "on_wall"
    assert today["lead"]["wall"]["wall_id"] == wall_id
    assert set(today["detail"]["region"]) == {"x", "y", "width", "height"}
    assert today["thread"]["kind"] in {"decade", "palette", "subject", "movement", "medium"}
    assert 3 <= len(today["thread"]["works"]) <= 6
    assert today["unseen"][0]["last_hung_at"] is None
    assert today["unseen"][-1]["last_hung_at"].startswith("2025-")
    # A card in full, so a page can lay the picture out before it loads.
    assert today["lead"]["work"]["picture"] == {"width": 600, "height": 400}
    assert (today["lead"]["work"]["mat"], today["lead"]["work"]["year"]) == ("#c8c2b4", 1907)


def test_an_anniversary_reaches_the_page_within_the_week(http, harbour, shared_clock):
    told = []
    for _ in range(7):
        told.append(http.get("/api/today").raise_for_status().json()["anniversary"])
        shared_clock.advance(timedelta(days=1))

    said = {each["years"]: [work["artwork_id"] for work in each["works"]] for each in told if each is not None}
    assert said == {100: [harbour[5].id], 200: [harbour[14].id]}


def test_a_search_of_what_is_held_says_what_matched(http, harbour):
    answer = http.get("/api/search", params={"q": "blue 18th century", "limit": 2}).raise_for_status().json()

    assert set(answer) == {"works", "total", "by_words"}
    # Of the blue ones, those made by 1800; the listing's own words find none of them.
    assert (len(answer["works"]), answer["total"], answer["by_words"]) == (2, 2, 0)
    assert [found["work"]["artwork_id"] for found in answer["works"]] == [harbour[0].id, harbour[10].id]
    assert answer["works"][0]["matched"] == [{"kind": "palette", "value": "Blue"}, {"kind": "era", "value": "18th century"}]


@pytest.mark.parametrize("limit", [0, 201])
def test_a_search_for_more_than_may_be_given_is_a_400(http, limit):
    assert http.get("/api/search", params={"q": "blue", "limit": limit}).status_code == 400


def test_related_and_beyond_have_their_shapes(http, harbour, discovery_store, run):
    waiting = a_proposal(discovery_store, run, "Work 1-3", "Claude Monet", qid="Q13", verdict=Verdict.WANTED)

    related = http.get(f"/api/works/{harbour[0].id}/related").raise_for_status().json()["related"]
    beyond = http.get(f"/api/works/{harbour[0].id}/beyond").raise_for_status().json()

    assert {"kind": "artist", "value": "Claude Monet"} in related[0]["reasons"] + related[1]["reasons"]
    assert related[-1]["reasons"] == [{"kind": "surprise", "value": None}]
    assert (beyond["state"], beyond["reason"], beyond["complete"]) == ("ready", None, True)
    offered = {work["qid"]: work for work in beyond["beyond"]}
    assert 1 <= len(offered) <= 4
    for qid, work in offered.items():
        assert work == {
            "qid": qid,
            "title": f"Work 1-{qid[2:]}",
            "artist": "Claude Monet",
            "artist_qid": MONET,
            "year": 1800 + int(qid[2:]),
            "image": f"https://commons.wikimedia.org/wiki/Special:FilePath/{qid}.jpg",
            "state": "wanted" if qid == waiting.wikidata_qid else "image_found",
            "in_review": None,
            "reasons": [{"kind": "artist", "value": "Claude Monet"}],
            # Wikidata does not say how large a picture is.
            "picture": None,
        }


def test_a_work_waiting_for_a_verdict_leads_to_its_card(http, harbour, discovery_store, run):
    waiting = a_proposal(
        discovery_store, run, "Work 1-3", "Claude Monet", qid="Q13", verdict=Verdict.PENDING, status=ResolutionStatus.RESOLVED
    )

    offered = [
        work
        for boat in harbour[:3]
        for work in http.get(f"/api/works/{boat.id}/beyond").raise_for_status().json()["beyond"]
        if work["qid"] == "Q13"
    ]

    assert offered
    for work in offered:
        assert work["state"] == "in_review"
        assert work["in_review"] == {"run_id": run.id, "candidate_work_id": waiting.id}


def test_a_part_the_registry_would_not_answer_is_said(http, harbour, registry, monkeypatch, services):
    def refused(topic, *, limit):
        raise RegistryUnavailable("Wikidata answered HTTP 504.")

    monkeypatch.setattr(registry, "topic_works", refused)
    services.catalogue.record_facet(
        artwork_id=harbour[0].id,
        kind=VocabularyKind.MOVEMENT,
        value="Impressionism",
        value_qid="Q40415",
        derivation=FacetDerivation.INFERRED,
    )

    beyond = http.get(f"/api/works/{harbour[0].id}/beyond").raise_for_status().json()

    assert (beyond["state"], beyond["complete"]) == ("ready", False)
    assert beyond["beyond"]


def test_finds_are_gathering_until_the_job_has_run(http, services):
    assert http.get("/api/today/finds").raise_for_status().json() == {"finds": [], "state": "gathering", "reason": None}


@pytest.mark.parametrize("path", ["related", "life", "beyond"])
def test_a_work_nobody_holds_is_a_404(http, path):
    answer = http.get(f"/api/works/no-such-work/{path}")

    assert answer.status_code == 404
    assert "no-such-work" in answer.json()["error"]


def test_a_malformed_item_is_a_400(http):
    assert http.get("/api/registry/works/Boat/beyond").status_code == 400


@pytest.mark.parametrize("given", [{}, {"artwork_id": "one", "qid": "Q1"}])
async def test_beyond_takes_one_work_and_says_which_two_it_may_be(server_url, given):
    answer, failed = await wander(server_url, action="beyond", **given)

    assert failed
    assert "artwork_id" in answer["error"]
    assert "qid" in answer["error"]


async def test_a_listing_sorted_by_the_new_orders_is_the_same_for_an_agent(server_url, http, harbour):
    for sort in ("year", "unseen", "size"):
        page = http.get(f"/api/works?sort={sort}&limit=100").raise_for_status().json()["works"]
        async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("art_catalogue", {"action": "list", "sort": sort, "limit": 100})
        listed = json.loads(result.content[0].text)["artworks"]
        assert [work["artwork_id"] for work in listed] == [work["artwork_id"] for work in page], sort
        assert len(page) >= 24
