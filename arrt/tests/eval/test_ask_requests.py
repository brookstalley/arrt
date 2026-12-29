"""Whether a cheap model answers what a curator types into Ask, with Ask's tools.

The measurement the agent's limits are set from: each request in `ask.py`, against the real surface, with the real
registry (Wikidata, asked live) and, when `SEARXNG_URL` is set, web search
through 3tears beside it. Deselected by default for the reasons the surface
evaluation next door gives, and because it spends: `-m llm_eval -n0`.

**It records more than it asserts.** Set `ART_EVAL_RECORD` to a file and each run
appends its steps, cost, invalid calls and grounding there, which is what the
artifact's numbers are built from; the assertion is only whether this run did
what its request asked. `ART_EVAL_MODEL` picks the model.
"""

import json
import os
from pathlib import Path

import pytest
from ask import ASK_BUDGET, ASK_SCOPE, REQUESTS, ask_system, passed, record, score
from driver import drive
from fakes import FakeReader, a_painting, as_jpeg

from arrt.library.registry.wikidata import WikidataRegistry
from arrt.library.sources.loading import SourceRoster
from arrt.persistence.records import AcquisitionMethod, FetchStatus, RightsStatus, SourceClass

pytestmark = pytest.mark.llm_eval

#: The model `ask-agent-findings.md` chose for Ask, so a plain run measures what ships.
MODEL_ID = os.environ.get("ART_EVAL_MODEL", "anthropic/claude-haiku-5.5")

#: Who Wikidata is told is asking, as the live suites tell it.
USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt) bot"


@pytest.fixture
def registry():
    """Wikidata itself: the agent's answers are only as real as the registry it reads."""
    client = WikidataRegistry(user_agent=USER_AGENT)
    yield client
    client.close()


#: The collection the requests are asked of: title, maker, date, movement and subject, None where nothing is recorded,
#: then the size of its picture and its Wikidata item. Made to have what a real one has: works with no date, no school
#: and no subject among those that have them, and four too small for a 4K wall, one of them matched to no item.
COLLECTION = (
    ("Under the Wave off Kanagawa", "Katsushika Hokusai", "1831", "ukiyo-e", "sea", (7200, 4900), None),
    ("Wounded Lioness", None, "c. 645 BCE", None, None, (3000, 1791), "Q20267021"),
    ("Impression, Sunrise", "Claude Monet", "1872", "Impressionism", "harbour", (5600, 4300), None),
    ("The Cradle", "Berthe Morisot", "1872", "Impressionism", None, (4100, 5000), None),
    ("The Dream", "Henri Rousseau", "1910", None, None, (6000, 4100), None),
    ("Blue Horse I", "Franz Marc", "1911", "Expressionism", "horse", (3000, 4000), None),
    ("Composition VII", "Wassily Kandinsky", "1913", "Expressionism", None, (3840, 2551), "Q2990634"),
    ("Composition with Red, Blue and Yellow", "Piet Mondrian", "1930", "De Stijl", None, (3900, 3900), None),
    ("Metamorphosis of Narcissus", "Salvador Dalí", "1937", "surrealism", "mythology", (1536, 1009), "Q2464824"),
    ("Moonlit Harbour", None, None, None, None, (800, 600), None),
)

#: The size of a picture nothing says the size of: one that fills any wall here.
BIG = (6000, 4500)


def collection() -> list[tuple]:
    """`COLLECTION`, or the works in `ART_EVAL_COLLECTION`: a JSON list of title, maker, date, movements and subjects,
    then the size of its picture and its Wikidata item, where known.

    A real library is five times the size of the one above, and how many ids a
    model must copy is what an arrangement by school or by theme turns on.
    """
    if path := os.environ.get("ART_EVAL_COLLECTION"):
        return [tuple(entry) for entry in json.loads(Path(path).read_text())]
    return [(title, maker, date, [m] if m else [], [s] if s else [], *held) for title, maker, date, m, s, *held in COLLECTION]


@pytest.fixture
def sources(shared_clock):
    """Several museums loaded, as a household has, so naming where art comes from is more than naming one. None is asked."""
    names = ("artic", "met", "rijksmuseum", "smk", "commons")
    return SourceRoster.of(readers={name: (lambda url: False, FakeReader()) for name in names}, now=shared_clock)


@pytest.fixture
def seeded_service(seeded_service, settings):
    """The suite's three works, and the collection above beside them."""
    artists = {artist.name: artist.id for artist in seeded_service.list_artists()}
    for title, maker, date, movements, subjects, *held in collection():
        size, item = held or (BIG, None)
        if maker is not None and maker not in artists:
            artists[maker] = seeded_service.add_artist(name=maker).id
        work = seeded_service.add_artwork(title=title, artist_id=artists.get(maker), date_created=date, wikidata_qid=item)
        source = seeded_service.add_source(
            artwork_id=work.id,
            url=f"https://museum.example/{work.id}.jpg",
            provider="museum",
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            rights_status=RightsStatus.PUBLIC_DOMAIN,
            is_primary=True,
        )
        # There, since a work with no file cannot be looked for, and a stand-in, since only its record says its size.
        path = settings.art_root / "raw" / f"{work.id}.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(as_jpeg(a_painting(title, width=400, height=300)))
        seeded_service.record_original(
            artwork_id=work.id,
            source_id=source.id,
            path=str(path.relative_to(settings.art_root)),
            width=size[0],
            height=size[1],
            byte_size=1,
            content_hash=work.id,
            fetch_status=FetchStatus.OK,
        )
        for kind, values in (("movement", movements), ("subject", subjects)):
            for value in values:
                seeded_service.record_facet(artwork_id=work.id, kind=kind, value=value, derivation="sourced")
    return seeded_service


@pytest.fixture
def model():
    from threetears.models import create_chat_model

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        pytest.skip("OPENROUTER_API_KEY is unset, so no model can be reached")
    return create_chat_model(MODEL_ID, api_key=api_key, provider="openrouter")


@pytest.fixture
def web_search():
    """3tears' web search over SearXNG, or none when no instance is configured."""
    base_url = os.environ.get("SEARXNG_URL")
    if not base_url:
        return []
    from threetears.agent.tools.builtin.web_search import create_web_search_tool

    return [create_web_search_tool({"base_url": base_url}, "Search the web. Returns titles, addresses and snippets.")]


@pytest.mark.parametrize("request_", REQUESTS, ids=[request.id for request in REQUESTS])
async def test_a_model_answers_an_ask(server_url, seeded_titles, model, web_search, request_):
    outcome = await drive(
        server_url,
        model,
        goal=request_.goal,
        budget=ASK_BUDGET,
        # Composed as Ask composes it. The eval's library holds no taste, so this
        # is the prompt of a household with none recorded: the eval measures
        # finding art, and a taste written mid-run is not fed back into it.
        system=ask_system(""),
        scope=ASK_SCOPE,
        local_tools=web_search,
    )
    found = score(outcome)
    failure = request_.check(found) if outcome.answered else "no answer"
    record(MODEL_ID, request_, found, searched=bool(web_search), failure=failure)

    assert not outcome.provider_failed, f"the provider failed the run. {outcome}"
    assert outcome.answered, f"the model never answered. {outcome}"
    assert not found.invented, f"the answer named items no tool returned: {sorted(found.invented)}. {outcome}"
    assert failure is None, f"{failure}. {outcome}"
    assert passed(found, failure)  # the record and the test must not disagree
