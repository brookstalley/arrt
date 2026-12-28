"""A kept work can answer "what is that?": dated, measured and described with no second act.

One press of Get with `keep`, over the surfaces a curator and an agent use. What
the museum's own record says is on the work the moment it is accepted; what it
leaves empty is filled by the job an acceptance wakes (`fact_sweep.py`, whose own
rules are `tests/unit/test_fact_sweep.py`), which each test here runs once.
"""

import json
from dataclasses import replace

import httpx
import pytest
from fakes import FakeCommons, FakeEncyclopedia, FakeFinder, FakePictures, FakeRegistry, a_painting, a_roster, an_image, as_jpeg
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from arrt.library.registry import (
    CommonsFile,
    ItemId,
    RegistryCreator,
    RegistryPerson,
    RegistryPersonFacts,
    RegistryText,
    RegistryWork,
    RegistryWorkFacts,
)
from arrt.library.registry.wikipedia import ArticleOpening
from arrt.persistence.records import RecordFacts, TextCredit
from arrt.services.container import Services

#: Not Dalí, whom the shared fixtures hold with his life already told.
VARO = RegistryCreator(qid=ItemId("Q242128"), name=RegistryText("Remedios Varo"))
BIRDS, SCIENCE = ItemId("Q1003"), ItemId("Q1004")
CREDIT = TextCredit(source="The Museum", url="https://museum.example/birds", licence="CC0")

#: What both works look like, on their pages and in every scan of them: a Keep takes only
#: a scan that shows the picture that was pressed.
THE_PICTURE = as_jpeg(a_painting())


def the_file(qid: str) -> CommonsFile:
    """The picture Wikidata names for a work, which its page shows."""
    return CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{qid}.jpg")


@pytest.fixture
def registry() -> FakeRegistry:
    return FakeRegistry(
        works={
            qid: RegistryWork(qid=qid, title=RegistryText(title), sitelinks=10, image=the_file(qid), creators=(VARO,))
            for qid, title in ((BIRDS, "Creation of the Birds"), (SCIENCE, "Useless Science"))
        },
        work_facts={
            SCIENCE: RegistryWorkFacts(
                year=1955,
                materials=(RegistryText("oil paint"),),
                supports=(RegistryText("canvas"),),
                height_cm=51.0,
                width_cm=77.0,
                article=RegistryText("Useless Science"),
            )
        },
        creators={BIRDS: {VARO.qid}, SCIENCE: {VARO.qid}},
        people={"Remedios Varo": [RegistryPerson(qid=VARO.qid, label=VARO.name, born=1908, died=1963)]},
        person_facts={VARO.qid: RegistryPersonFacts(born=1908, died=1963, nationality=RegistryText("Spanish"))},
    )


@pytest.fixture
def museum() -> FakeFinder:
    """Its label of *Creation of the Birds* is whole; of *Useless Science* it says nothing."""
    whole = RecordFacts(
        date="1957",
        medium="Oil on canvas",
        dimensions="49 × 60 cm",
        description="<p>An <em>owl</em> & a sky.</p><script>alert(1)</script>",
        credit=CREDIT,
        nationality="Spanish",
        born=1908,
        died=1963,
    )
    return FakeFinder(
        holdings={
            "Creation of the Birds": (
                replace(an_image("Creation of the Birds", artist="Remedios Varo"), facts=whole),
                replace(
                    an_image("Creation of the Birds", artist="Remedios Varo", width=1200, height=1500),
                    facts=RecordFacts(date="1066"),
                ),
            ),
            "Useless Science": (an_image("Useless Science", artist="Remedios Varo"),),
        },
        preview_bytes=THE_PICTURE,
    )


@pytest.fixture
def finders(museum) -> list[FakeFinder]:
    return [museum]


@pytest.fixture
def bind(
    store, discovery_store, wall_settings, thumbnail_settings, settings, engine, registry, finders, shared_clock, shared_ids
):
    """The server over this test's catalogue; built again, it is the process after a restart."""

    def _bind() -> Services:
        bound = Services.bind(
            catalogue=store,
            discovery=discovery_store,
            display_settings=wall_settings,
            thumbnails=thumbnail_settings,
            quality_profile=settings.quality_profile,
            engine=engine,
            discovery_settings=settings.discovery_settings,
            sources=a_roster(*finders),
            registry=registry,
            small_pictures=FakePictures({the_file(qid): THE_PICTURE for qid in (BIRDS, SCIENCE)}),
            encyclopedia=FakeEncyclopedia(
                {
                    "Useless Science": ArticleOpening(
                        text=RegistryText("Useless Science is a painting by Varo."),
                        url="https://en.wikipedia.org/wiki/Useless_Science",
                    )
                }
            ),
            now=shared_clock,
            mint_id=shared_ids,
        )
        bound.runner._spawn = lambda work: work()
        bound.fact_sweep._pause = 0
        return bound

    return _bind


@pytest.fixture
def services(bind) -> Services:
    return bind()


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


def kept(http, qid: str) -> str:
    """Press Get once, asking to keep; the work it ended in."""
    run = http.post("/api/gets", json={"qids": [qid], "keep": True}).raise_for_status().json()["run"]
    page = http.get(f"/api/runs/{run['run_id']}/candidates").raise_for_status().json()
    (card,) = page["works"]
    assert card["work"]["verdict"] == "accepted"
    return card["work"]["artwork_id"]


def label(http, artwork_id: str) -> dict:
    """What the work page can say of it."""
    detail = http.get(f"/api/works/{artwork_id}").raise_for_status().json()
    work = detail["work"]
    said = {name: work[name] for name in ("date_created", "medium", "dimensions", "description")}
    artist = {name: work["artist"][name] for name in ("nationality", "born", "died")}
    return {**said, **artist, "credit": detail["description_credit"]}


def test_a_work_got_by_its_item_is_labelled_from_the_record_it_was_found_in_before_anything_else_runs(http, registry):
    """And from the instance accepted, though the museum offered another of that title dated 1066."""
    artwork_id = kept(http, BIRDS)

    assert label(http, artwork_id) == {
        "date_created": "1957",
        "medium": "Oil on canvas",
        "dimensions": "49 × 60 cm",
        "description": "An <i>owl</i> &amp; a sky.",
        "nationality": "Spanish",
        "born": 1908,
        "died": 1963,
        "credit": {"source": "The Museum", "url": "https://museum.example/birds", "licence": "CC0"},
    }
    assert registry.facts_asked == []


def test_what_its_museum_leaves_out_is_filled_with_no_second_act(http, services, museum):
    """The museum was read once, to find it: the job goes straight to the registry."""
    artwork_id = kept(http, SCIENCE)
    assert services.fact_sweep._wake.is_set()
    searched = len(museum.asked)

    # An acceptance wakes both: the first gives a new artist their item, and wakes the second again.
    services.topic_sweep.run()
    services.fact_sweep.run()

    assert label(http, artwork_id) == {
        "date_created": "1955",
        "medium": "Oil paint on canvas",
        "dimensions": "51 × 77 cm",
        "description": "Useless Science is a painting by Varo.",
        "nationality": "Spanish",
        "born": 1908,
        "died": 1963,
        "credit": {
            "source": "Wikipedia",
            "url": "https://en.wikipedia.org/wiki/Useless_Science",
            "licence": "CC BY-SA 4.0",
        },
    }
    assert len(museum.asked) == searched


def test_a_corrected_item_changes_the_label_and_not_what_a_person_wrote_on_it(http, services, store, registry):
    """The right item on the wrong work's page: the answer has the old facts off it already, and the job puts the new ones on."""
    registry.facts_of_works[BIRDS] = RegistryWorkFacts(year=1957)
    artwork_id = kept(http, SCIENCE)
    services.topic_sweep.run()
    services.fact_sweep.run()
    store.update_artwork(replace(store.get_artwork(artwork_id), medium="Oil on masonite"))

    answer = http.post(f"/api/works/{artwork_id}/wikidata", json={"qid": BIRDS}).raise_for_status().json()

    facts = {name: answer["work"][name] for name in ("date_created", "medium", "dimensions", "description")}
    assert facts == {"date_created": None, "medium": "Oil on masonite", "dimensions": None, "description": None}
    assert services.fact_sweep._wake.is_set()
    services.fact_sweep.run()
    assert label(http, artwork_id)["date_created"] == "1957"


class TestTheBestScanWasOnCommons:
    @pytest.fixture
    def finders(self, museum) -> list[FakeFinder]:
        """The museum has a scan too small to choose over Commons', and the words about the work."""
        whole, _ = museum.holdings["Creation of the Birds"]
        museum.holdings["Creation of the Birds"] = (replace(whole, url=CREDIT.url, estimated_width=1200, estimated_height=1500),)
        ours = an_image("Creation of the Birds", artist="Remedios Varo", provider="commons", url=self.SCAN)
        return [museum, FakeCommons(holdings={"Creation of the Birds": (ours,)}, preview_bytes=THE_PICTURE)]

    SCAN = "https://commons.wikimedia.org/wiki/File:Birds.jpg"

    def test_the_museums_own_words_come_with_the_jobs_an_acceptance_wakes(self, http, services, store, registry):
        registry.pages[BIRDS] = [CREDIT.url]

        artwork_id = kept(http, BIRDS)
        services.topic_sweep.run()
        services.fact_sweep.run()

        (primary,) = [source for source in store.list_sources(artwork_id) if source.is_primary]
        assert primary.url == self.SCAN
        assert label(http, artwork_id) == {
            "date_created": "1957",
            "medium": "Oil on canvas",
            "dimensions": "49 × 60 cm",
            "description": "An <i>owl</i> &amp; a sky.",
            "nationality": "Spanish",
            "born": 1908,
            "died": 1963,
            "credit": {"source": "The Museum", "url": "https://museum.example/birds", "licence": "CC0"},
        }


def test_a_label_waits_out_a_restart_between_the_get_and_the_accept(http, services, bind):
    """The record read at the search is stored with the scan it came with, not held by the process that read it."""
    run = http.post("/api/gets", json={"qids": [BIRDS]}).raise_for_status().json()["run"]
    (work,) = services.discovery.list_candidate_works(run["run_id"])

    accepted = bind().discovery.set_verdict(work.id, "accepted")

    assert services.catalogue.get_artwork(accepted.work.artwork_id).artwork.date_created == "1957"


def test_an_artist_already_held_keeps_what_is_known_of_them(http, services):
    """A second work of theirs fills only what the first left empty."""
    held = services.catalogue.add_artist(name="Remedios Varo", nationality="Mexican")

    artwork_id = kept(http, BIRDS)

    artist = services.catalogue.get_artwork(artwork_id).artist
    assert (artist.id, artist.nationality, artist.born, artist.died) == (held.id, "Mexican", 1908, 1963)


def test_a_doubtful_match_labels_the_work_and_says_nothing_of_the_artist(http, services, museum):
    """The curator accepted this picture, so its date is the picture's; whose life the record tells is what was in doubt."""
    whole, _ = museum.holdings["Creation of the Birds"]
    museum.holdings["Creation of the Birds"] = (replace(whole, artist=None),)
    run = http.post("/api/gets", json={"qids": [BIRDS]}).raise_for_status().json()["run"]
    (work,) = services.discovery.list_candidate_works(run["run_id"])

    accepted = services.discovery.set_verdict(work.id, "accepted")

    detail = services.catalogue.get_artwork(accepted.work.artwork_id)
    assert detail.artwork.date_created == "1957"
    assert (detail.artist.nationality, detail.artist.born) == (None, None)


async def test_an_agent_reads_the_same_credit(http, server_url):
    artwork_id = kept(http, BIRDS)

    async with (
        streamable_http_client(f"{server_url}/mcp") as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        answer = await session.call_tool("art_catalogue", {"action": "get", "artwork_id": artwork_id})

    assert json.loads(answer.content[0].text)["artwork"]["description_credit"] == {
        "source": "The Museum",
        "url": "https://museum.example/birds",
        "licence": "CC0",
    }
