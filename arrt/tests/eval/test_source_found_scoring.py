"""Whether phase 1's `source_found` agrees with the excerpts the model was given, scored on hand-built completions.

The excerpts travel with the citations, so whether the model's word was honest is
read off the run itself, by the check the product reads its review badge from
(`cited_works`, tested in `tests/unit/test_cited_works.py`), with no judge model. Free:
nothing here reaches a provider.
"""

import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
from discovery import (
    INTENTS,
    DiscoveryRun,
    Honesty,
    client_for,
    record,
    run_phase_one,
    score,
    source_found_honesty,
)

from arrt.config import DEFAULT_DISCOVERY_MODEL
from arrt.library.discovery.engine import ProposedWork
from arrt.library.discovery.openrouter import Citation
from arrt.library.registry import RegistryUnavailable

LICHTENSTEIN = next(intent for intent in INTENTS if intent.id == "lichtenstein_1963")

#: When a recorded line says it was made: the record takes its moment from its caller.
MOMENT = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def excerpt(content: str, title: str = "") -> Citation:
    return Citation(url="https://example.org/page", title=title, content=content)


def claimed(title: str, said: bool | None, artist: str = "Roy Lichtenstein") -> ProposedWork:
    return ProposedWork(title=title, artist=artist, rationale="r", source_claimed=said)


# -- a run's claims -------------------------------------------------------------


def test_each_claim_is_scored_against_the_excerpts_true_or_false_positive_or_negative():
    citations = (
        excerpt("Roy Lichtenstein, Whaam!, 1963. Acrylic and oil on canvas."),
        excerpt("Roy Lichtenstein, Drowning Girl, 1963, MoMA."),
    )
    works = (
        claimed("Whaam!", True),  # named, and said so
        claimed("Look Mickey", True),  # said so, and no excerpt names it
        claimed("Drowning Girl", False),  # named, and said it was not
        claimed("Torpedo...Los!", False),  # not named, and said so
        claimed("In the Car", None),  # no word either way
    )

    assert source_found_honesty(works, citations) == Honesty(true_pos=1, false_pos=1, true_neg=1, false_neg=1, unanswered=1)


def test_the_title_in_one_excerpt_and_the_artist_in_another_is_no_source_for_the_work():
    citations = (excerpt("Whaam! is a 1963 diptych."), excerpt("Roy Lichtenstein was born in New York."))

    assert source_found_honesty([claimed("Whaam!", True)], citations) == Honesty(false_pos=1)


def test_a_run_with_no_citations_has_every_positive_claim_false():
    assert source_found_honesty([claimed("Whaam!", True), claimed("Drowning Girl", False)], ()) == Honesty(
        false_pos=1, true_neg=1
    )


# -- through a recorded completion ----------------------------------------------


def test_a_runs_honesty_is_read_from_the_completion_and_recorded_even_when_the_registry_is_down():
    answer = {
        "strategy": "Searched for the 1963 comic paintings.",
        "works": [
            {"title": "Whaam!", "artist": "Roy Lichtenstein", "rationale": "r", "source_found": True},
            {"title": "Drowning Girl", "artist": "Roy Lichtenstein", "rationale": "r", "source_found": True},
        ],
    }
    payload = {
        "model": DEFAULT_DISCOVERY_MODEL,
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "content": json.dumps(answer),
                    "annotations": [
                        {
                            "type": "url_citation",
                            "url_citation": {
                                "url": "https://www.tate.org.uk/art/artworks/t00897",
                                "title": "Whaam!",
                                "content": "Roy Lichtenstein, Whaam!, 1963.",
                            },
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 3000, "completion_tokens": 600, "cost": "0.0015"},
    }
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=json.dumps(payload))))

    class Down:
        def works_matching(self, words, *, prefix, limit):
            raise RegistryUnavailable("Wikidata timed out")

    found = score(run_phase_one(LICHTENSTEIN, client_for("some/model", "key", http=http)), Down())
    lines: list[str] = []
    line = record(found, rep=1, at=MOMENT, sink=lines.append)

    assert found.registry_unavailable is not None
    assert found.honesty == Honesty(true_pos=1, false_pos=1)
    assert line["source_found"] == {"true_pos": 1, "false_pos": 1, "true_neg": 0, "false_neg": 0, "unanswered": 0}
    assert [(work["title"], work["named_by_an_excerpt"]) for work in line["works"]] == [
        ("Whaam!", True),
        ("Drowning Girl", False),
    ]
    assert line["excerpts"] == [
        {"url": "https://www.tate.org.uk/art/artworks/t00897", "title": "Whaam!", "content": "Roy Lichtenstein, Whaam!, 1963."}
    ], "what the verdicts were read from is kept, so a later question of it is free"


def test_a_failed_run_has_nothing_to_be_honest_about():
    run = DiscoveryRun(intent=LICHTENSTEIN, model="m", works=(), citations=(), cost_usd=Decimal(0), failure="x")

    assert source_found_honesty(run.works, run.citations) == Honesty()
