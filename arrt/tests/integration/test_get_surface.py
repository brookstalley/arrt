"""Get, driven over real HTTP and a real MCP client, on the threaded path.

A Get is a selection of Wikidata items becoming one run over the image sources.
What only a booted server can show is that the run advances behind the handle a
client holds, that each surface reports what it skipped, and that accepting a
work it found records the item on the new artwork, so the library holds it
wherever the registry shows it.
"""

import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
from async_http import request
from fakes import FakeFinder, FakeRegistry, a_collection_holding, a_roster, an_image

from arrt.library.discovery.images import FoundImage, ImageQuery
from arrt.library.registry import CommonsFile, ItemId, RegistryCreator, RegistryText, RegistryWork
from arrt.library.services.discovery import ChosenWork
from arrt.library.services.get import MAX_ITEMS_PER_GET
from arrt.persistence.discovery_records import InitiatedBy, ResolutionStatus, RunKind, RunStatus, Verdict
from arrt.persistence.records import IdentitySetBy
from arrt.services.container import Services
from arrt.services.errors import ServiceError

DALI = RegistryCreator(qid=ItemId("Q5577"), name=RegistryText("Salvador Dalí"))

#: Items as the fake registry knows them. The QIDs are labels for this module's
#: fixtures; only the first two have anything any source can find.
ELEPHANTS = ItemId("Q1003")
SWANS = ItemId("Q1004")
NOWHERE = ItemId("Q1005")
UNKNOWN = ItemId("Q1999")


def a_registry_work(qid: str, title: str) -> RegistryWork:
    return RegistryWork(
        qid=ItemId(qid),
        title=RegistryText(title),
        sitelinks=10,
        image=CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{qid}.jpg"),
        creators=(DALI,),
    )


class ItemSource:
    """An image source that answers only by Wikidata item, as Commons does."""

    def __init__(self, holdings: dict[str, FoundImage]) -> None:
        self.holdings = holdings
        self.asked: list[str | None] = []

    @property
    def provider(self) -> str:
        return "commons"

    def find_images(self, query: ImageQuery):
        self.asked.append(query.qid)
        found = self.holdings.get(query.qid or "")
        return () if found is None else (found,)

    def fetch_preview(self, url: str) -> bytes | None:
        return b"\xff\xd8\xff\xe0 jpeg"


def commons_image(title: str, *, width: int = 3840, height: int = 4640) -> FoundImage:
    return an_image(title, width=width, height=height, provider="commons", url=f"https://commons.example/{title}/{width}")


@pytest.fixture
def registry() -> FakeRegistry:
    return FakeRegistry(
        works={
            ELEPHANTS: a_registry_work(ELEPHANTS, "The Elephants"),
            SWANS: a_registry_work(SWANS, "Swans Reflecting Elephants"),
            NOWHERE: a_registry_work(NOWHERE, "A Painting Nobody Has"),
        }
    )


@pytest.fixture
def commons() -> ItemSource:
    return ItemSource({ELEPHANTS: commons_image("The Elephants"), SWANS: commons_image("Swans Reflecting Elephants")})


@pytest.fixture
def museum() -> FakeFinder:
    return FakeFinder()


@pytest.fixture
def services(
    store,
    discovery_store,
    wall_settings,
    thumbnail_settings,
    settings,
    engine,
    registry,
    commons,
    museum,
    shared_clock,
    shared_ids,
):
    """The server with Commons and the Art Institute wired, and a registry."""
    return Services.bind(
        catalogue=store,
        discovery=discovery_store,
        display_settings=wall_settings,
        thumbnails=thumbnail_settings,
        quality_profile=settings.quality_profile,
        engine=engine,
        discovery_settings=settings.discovery_settings,
        sources=a_roster(commons, museum, collection=a_collection_holding(**{"Salvador Dalí": ["Sleep"]})),
        registry=registry,
        now=shared_clock,
        mint_id=shared_ids,
        # A collection holding the chosen works' artist, so a Get that left a work
        # unresolved would reach the supplement if nothing stopped it there.
    )


async def call(server_url: str, tool: str, **arguments) -> tuple[dict, bool]:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool(tool, arguments)
    return json.loads(result.content[0].text), bool(result.isError)


async def finished(server_url: str, run_id: str) -> dict:
    """Poll the surface's own long-poll until the run stops moving."""
    for _ in range(8):
        payload, _errored = await call(server_url, "art_discovery", action="status", run_id=run_id)
        if RunStatus(payload["status"]).is_terminal:
            return payload
    raise AssertionError(f"run {run_id} never finished: {payload}")


async def candidates(server_url: str, run_id: str) -> list[dict]:
    page = (await request("GET", f"{server_url}/api/runs/{run_id}/candidates")).json()
    return [card["work"] for card in page["works"]]


# -- over HTTP ---------------------------------------------------------------------


async def test_a_get_starts_one_run_with_a_work_per_item_and_spends_nothing(server_url, commons):
    response = await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS, SWANS]})

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["run"]["kind"], body["skipped"]) == ("get", [])
    payload = await finished(server_url, body["run"]["run_id"])
    assert payload["status"] == "completed"

    works = await candidates(server_url, body["run"]["run_id"])
    assert sorted((work["title"], work["provenance"], work["wikidata_qid"]) for work in works) == [
        ("Swans Reflecting Elephants", "chosen", SWANS),
        ("The Elephants", "chosen", ELEPHANTS),
    ]
    assert sorted(commons.asked) == sorted([ELEPHANTS, SWANS]), "each source is asked by the item"
    spend = (await request("GET", f"{server_url}/api/runs/{body['run']['run_id']}/spend")).json()
    assert Decimal(spend["cost_usd"]) == 0, spend


async def test_items_that_cannot_be_got_are_skipped_and_named(server_url, services, seeded_service):
    held = seeded_service.list_artworks().entries[0].artwork
    services.identity.set_work_identity(held.id, ELEPHANTS)
    under_way = services.discovery.start_get_run(
        works=[ChosenWork(qid=SWANS, title="Swans Reflecting Elephants")], initiated_by=InitiatedBy.MCP_CLIENT
    )
    (swans,) = services.discovery.list_candidate_works(under_way.id)

    response = await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS, SWANS, UNKNOWN, NOWHERE]})

    body = response.json()
    assert body["skipped"] == [
        {"qid": ELEPHANTS, "reason": "held", "asked": None},
        {"qid": SWANS, "reason": "being_got", "asked": {"run_id": under_way.id, "work_id": swans.id, "artwork_id": None}},
        {"qid": UNKNOWN, "reason": "not_found", "asked": None},
    ]
    assert [work["wikidata_qid"] for work in await candidates(server_url, body["run"]["run_id"])] == [NOWHERE]


async def test_a_work_waiting_in_review_is_skipped_by_its_item_or_by_its_title(server_url, services, discovery_store, propose):
    """A work a run found and nobody has judged is not paid for twice.

    The Elephants waits by the item a Get chose it by; Swans by its title and
    artist, proposed by name as an Ask proposes. A work given a verdict waits no
    longer, so Nowhere, rejected, is asked for again. Only the first is said to be the
    work asked for: a title and an artist do not say which work was chosen.
    """
    first = (await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS]})).json()
    await finished(server_url, first["run"]["run_id"])
    (elephants,) = await candidates(server_url, first["run"]["run_id"])
    swans = propose("Swans Reflecting Elephants", proposed_artist="Salvador Dalí")
    discovery_store.update_candidate_work(replace(swans, resolution_status=ResolutionStatus.RESOLVED))
    judged = propose("A Painting Nobody Has", proposed_artist="Salvador Dalí")
    discovery_store.update_candidate_work(replace(judged, resolution_status=ResolutionStatus.RESOLVED))
    services.discovery.set_verdict(judged.id, Verdict.REJECTED)

    body = (await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS, SWANS, NOWHERE]})).json()

    assert body["skipped"] == [
        {
            "qid": ELEPHANTS,
            "reason": "in_review",
            "asked": {"run_id": first["run"]["run_id"], "work_id": elephants["work_id"], "artwork_id": None},
        },
        {"qid": SWANS, "reason": "in_review", "asked": None},
    ]
    assert [work["wikidata_qid"] for work in await candidates(server_url, body["run"]["run_id"])] == [NOWHERE]


async def test_a_work_held_without_its_item_is_skipped_by_title_and_artist(server_url, seeded_service):
    """Held, as search and the Artist page say it is, though no Wikidata item is recorded on it.

    The library's Swans carries no item, so only its title and artist can say it
    is the registry's; a Get asked through the API must not pay for it again.
    Nowhere, held by nobody, is still got.
    """
    dali = next(artist for artist in seeded_service.list_artists() if artist.name == "Salvador Dalí")
    seeded_service.add_artwork(title="Swans Reflecting Elephants", artist_id=dali.id, date_created="1937")

    body = (await request("POST", f"{server_url}/api/gets", json={"qids": [SWANS, NOWHERE]})).json()

    assert body["skipped"] == [{"qid": SWANS, "reason": "held", "asked": None}]
    assert [work["wikidata_qid"] for work in await candidates(server_url, body["run"]["run_id"])] == [NOWHERE]


async def test_a_selection_of_only_held_items_starts_nothing(server_url, services, seeded_service):
    held = seeded_service.list_artworks().entries[0].artwork
    services.identity.set_work_identity(held.id, ELEPHANTS)
    before = len(services.discovery.list_runs())

    body = (await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS]})).json()

    assert body == {"run": None, "skipped": [{"qid": ELEPHANTS, "reason": "held", "asked": None}]}
    assert len(services.discovery.list_runs()) == before


async def test_accepting_a_work_a_get_found_records_its_item_on_the_new_artwork(server_url, services):
    body = (await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS]})).json()
    await finished(server_url, body["run"]["run_id"])
    (work,) = await candidates(server_url, body["run"]["run_id"])

    verdict = await request("POST", f"{server_url}/api/candidates/{work['work_id']}/verdict", json={"verdict": "accepted"})

    assert verdict.status_code == 200, verdict.text
    artwork = services.catalogue.get_artwork(services.discovery.get_candidate_work(work["work_id"]).artwork_id).artwork
    assert (artwork.wikidata_qid, artwork.wikidata_qid_set_by) == (ELEPHANTS, IdentitySetBy.CURATOR)
    again = (await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS]})).json()
    assert [(one["qid"], one["reason"]) for one in again["skipped"]] == [(ELEPHANTS, "held")], "the library now holds it"


async def test_a_get_that_finds_nothing_completes_rather_than_failing(server_url):
    """A Get is never supplemented, so an unresolved work in it must not reach the offer path."""
    body = (await request("POST", f"{server_url}/api/gets", json={"qids": [NOWHERE]})).json()

    payload = await finished(server_url, body["run"]["run_id"])

    assert payload["status"] == "completed", payload
    (work,) = await candidates(server_url, body["run"]["run_id"])
    assert work["resolution_status"] == "unresolved"


# -- over MCP ----------------------------------------------------------------------


async def test_an_agent_can_get_works_and_follow_the_run(server_url, commons):
    started, errored = await call(server_url, "art_discovery", action="get", qids=[ELEPHANTS, UNKNOWN])

    assert errored is False, started
    assert started["skipped"] == [{"qid": UNKNOWN, "reason": "not_found"}]
    payload = await finished(server_url, started["run_id"])
    assert payload["status"] == "completed"
    assert commons.asked == [ELEPHANTS]


async def test_a_finished_get_reports_its_works_as_the_ones_chosen(server_url):
    """Neither proposed nor offered: a Get's status counts and words the works the curator chose."""
    started, _ = await call(server_url, "art_discovery", action="get", qids=[ELEPHANTS, SWANS, NOWHERE])

    payload = await finished(server_url, started["run_id"])

    numbers = payload["works"]
    assert (numbers["chosen"], numbers["proposed"], numbers["offered"], numbers["resolved"]) == (3, 0, 0, 2)
    assert payload["notice"].startswith("This Get finished: 2 of the 3 works you chose have an image."), payload["notice"]
    view = (await request("GET", f"{server_url}/api/runs/{started['run_id']}")).json()
    assert (view["tally"]["chosen"], view["tally"]["proposed"]) == (3, 0)


async def test_an_agent_is_told_which_get_is_already_looking_for_a_work(server_url, services):
    under_way = services.discovery.start_get_run(
        works=[ChosenWork(qid=SWANS, title="Swans Reflecting Elephants")], initiated_by=InitiatedBy.WEB_UI
    )
    (swans,) = services.discovery.list_candidate_works(under_way.id)

    started, _ = await call(server_url, "art_discovery", action="get", qids=[SWANS])

    assert started["skipped"] == [{"qid": SWANS, "reason": "being_got", "run_id": under_way.id, "work_id": swans.id}]


async def test_an_agent_told_every_item_was_skipped_gets_no_run(server_url, services, seeded_service):
    held = seeded_service.list_artworks().entries[0].artwork
    services.identity.set_work_identity(held.id, ELEPHANTS)

    started, errored = await call(server_url, "art_discovery", action="get", qids=[ELEPHANTS])

    assert errored is False, started
    assert (started["run_id"], started["skipped"]) == (None, [{"qid": ELEPHANTS, "reason": "held"}])


# -- which image wins --------------------------------------------------------------


@pytest.mark.parametrize(
    ("museum_size", "winner"),
    [
        pytest.param((2000, 2417), "commons", id="a smaller museum scan loses to the Commons image"),
        pytest.param((6949, 8400), "artic", id="a larger museum scan beats the Commons image"),
    ],
)
def test_a_get_selects_the_better_image_whichever_source_found_it(services, museum, museum_size, winner):
    """Through the runner, with the item carried to the sources: resolution decides."""
    museum.holdings = {"The Elephants": (an_image("The Elephants", width=museum_size[0], height=museum_size[1]),)}
    services.runner._spawn = lambda work: work()

    outcome = services.get.start([ELEPHANTS], initiated_by=InitiatedBy.MCP_CLIENT)

    (work,) = services.discovery.list_candidate_works(outcome.run.id)
    assert work.resolution_status is ResolutionStatus.RESOLVED
    selected = [image for image in services.discovery.list_candidate_images(work.id) if image.is_selected]
    assert [image.provider for image in selected] == [winner]


# -- refusals ------------------------------------------------------------------------


def test_a_get_with_no_registry_is_refused_and_starts_nothing(
    store, discovery_store, wall_settings, thumbnail_settings, settings, engine, commons, shared_clock, shared_ids
):
    bound = Services.bind(
        catalogue=store,
        discovery=discovery_store,
        display_settings=wall_settings,
        thumbnails=thumbnail_settings,
        quality_profile=settings.quality_profile,
        engine=engine,
        discovery_settings=settings.discovery_settings,
        sources=a_roster(commons),
        now=shared_clock,
        mint_id=shared_ids,
    )

    with pytest.raises(ServiceError, match="Wikidata is not configured on this server") as refused:
        bound.get.start([ELEPHANTS], initiated_by=InitiatedBy.MCP_CLIENT)
    # The Get dialog shows this sentence to the household, so it names no setting
    # (not WIKIDATA_USER_AGENT).
    assert "WIKIDATA_USER_AGENT" not in str(refused.value)
    assert bound.discovery.list_runs(kind=RunKind.GET) == []


def test_a_get_with_no_image_source_is_refused_and_starts_nothing(
    store, discovery_store, wall_settings, thumbnail_settings, settings, engine, registry, shared_clock, shared_ids
):
    bound = Services.bind(
        catalogue=store,
        discovery=discovery_store,
        display_settings=wall_settings,
        thumbnails=thumbnail_settings,
        quality_profile=settings.quality_profile,
        engine=engine,
        discovery_settings=settings.discovery_settings,
        registry=registry,
        now=shared_clock,
        mint_id=shared_ids,
    )

    with pytest.raises(ServiceError, match="no image source"):
        bound.get.start([ELEPHANTS], initiated_by=InitiatedBy.MCP_CLIENT)
    assert bound.discovery.list_runs(kind=RunKind.GET) == []


async def test_an_item_whose_get_has_ended_can_be_got_again(server_url):
    """Only a Get still under way holds its items; one that found nothing frees them."""
    first = (await request("POST", f"{server_url}/api/gets", json={"qids": [NOWHERE]})).json()
    await finished(server_url, first["run"]["run_id"])

    again = (await request("POST", f"{server_url}/api/gets", json={"qids": [NOWHERE]})).json()

    assert (again["skipped"], again["run"] is not None) == ([], True)


async def test_a_work_whose_item_the_library_came_to_hold_meanwhile_is_still_accepted(
    server_url, services, seeded_service, store
):
    """Works may share an item (shown as *Held ×2*), so acceptance refuses nothing."""
    body = (await request("POST", f"{server_url}/api/gets", json={"qids": [ELEPHANTS]})).json()
    await finished(server_url, body["run"]["run_id"])
    (work,) = await candidates(server_url, body["run"]["run_id"])
    held = seeded_service.list_artworks().entries[0].artwork
    services.identity.set_work_identity(held.id, ELEPHANTS)

    verdict = await request("POST", f"{server_url}/api/candidates/{work['work_id']}/verdict", json={"verdict": "accepted"})

    assert verdict.status_code == 200, verdict.text
    assert sorted(store.circulating_ids_by_qid()[ELEPHANTS]) == sorted(
        [held.id, services.discovery.get_candidate_work(work["work_id"]).artwork_id]
    )


@pytest.mark.parametrize(
    "qids",
    [
        pytest.param([], id="no items"),
        pytest.param(["not-an-item"], id="a malformed item"),
        pytest.param([f"Q{n}" for n in range(1, MAX_ITEMS_PER_GET + 2)], id="more items than one Get asks for"),
    ],
)
def test_a_get_that_cannot_be_asked_is_refused_and_starts_nothing(server_url, services, qids):
    before = len(services.discovery.list_runs())

    response = httpx.post(f"{server_url}/api/gets", json={"qids": qids})

    assert 400 <= response.status_code < 500, response.text
    assert len(services.discovery.list_runs()) == before


def test_a_get_whose_registry_cannot_be_asked_is_refused_and_starts_nothing(server_url, services, registry):
    registry.failing = True
    before = len(services.discovery.list_runs())

    response = httpx.post(f"{server_url}/api/gets", json={"qids": [ELEPHANTS]})

    assert 400 <= response.status_code < 500, response.text
    assert "Try again" in response.text, response.text
    assert len(services.discovery.list_runs()) == before
