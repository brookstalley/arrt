"""Ask-shaped requests, the agent's scope, and how a run is scored.

This measures whether the cheap models Arrt runs
use the product's tools well enough to answer a curator in words: the requests
below, offered the tools Ask's agent will be offered, with web search beside
them when a SearXNG instance is configured. The prompt and the scope are
the server's own (`arrt.ask.prompt`), so what is measured is what ships.

Scoring reads the transcript and the answer, never the model's account of
itself: an item the answer names counts as grounded only if a tool returned it.
"""

import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from driver import LOCAL, Outcome

from arrt.ask.cards import items_in, proposals_in, scans_in
from arrt.ask.prompt import ASK_SCOPE, ask_system

__all__ = ["ASK_SCOPE", "ask_system"]

#: Tool calls a run may make before it is stopped. Generous on purpose: this
#: file measures how many a request takes, and the agent's own limit is set from it.
ASK_BUDGET = 24

_QID = re.compile(r"\bQ[1-9][0-9]*\b")


@dataclass(frozen=True)
class Request:
    """One thing a curator might type into Ask, and what a good answer has in it."""

    id: str
    goal: str
    #: Given the run's score, whether the answer did what the request asked,
    #: with the reason when it did not.
    check: Callable[[Score], str | None]


@dataclass
class Score:
    """What a run did, read off its transcript and answer."""

    outcome: Outcome
    #: Every item the answer names by QID.
    named: set[str]
    #: Of those, the ones some tool result contained.
    grounded: set[str]
    #: Works (a QID beside a title) the tools returned, and their makers' names.
    works: Mapping[str, str]
    #: Works the library holds, by QID, as the tools marked them.
    held: set[str]
    #: People (a QID beside a name and no title) the tools returned, by name.
    people: Mapping[str, str]
    #: The year each of those people was born, where a tool said.
    born: Mapping[str, int]
    #: What each call to the surface answered, in order.
    payloads: Sequence[Mapping[str, Any]]

    @property
    def invented(self) -> set[str]:
        return self.named - self.grounded

    @property
    def works_offered(self) -> set[str]:
        return self.named & set(self.works)

    @property
    def gettable(self) -> set[str]:
        return self.works_offered - self.held

    @property
    def refused(self) -> int:
        return sum(1 for call in self.outcome.transcript.calls if "not available here" in str(call.payload.get("error")))

    @property
    def invalid(self) -> int:
        return len(self.outcome.transcript.failures)

    @property
    def registry_unavailable(self) -> int:
        """Calls Wikidata could not answer: the registry's failure, kept apart from the model's."""
        return sum(1 for call in self.outcome.transcript.calls if call.payload.get("state") == "unavailable")


def score(outcome: Outcome) -> Score:
    named = set(_QID.findall(outcome.answer))
    seen: set[str] = set()
    works: dict[str, str] = {}
    held: set[str] = set()
    people: dict[str, str] = {}
    born: dict[str, int] = {}
    payloads = [call.payload for call in outcome.transcript.calls if call.action != LOCAL]
    for call in outcome.transcript.calls:
        seen.update(_QID.findall(json.dumps(call.payload, default=str)))
        if call.action == LOCAL:
            continue
        # Read as Ask's cards read it, so a work here is a work a curator is shown.
        for qid, item in items_in(call.payload).items():
            if item.kind == "work":
                works.setdefault(qid, item.detail)
                if item.held:
                    held.add(qid)
            elif item.kind == "artist":
                people.setdefault(qid, item.label)
                if stated := re.match(r"(?:born )?(\d{4})", item.detail):
                    born.setdefault(qid, int(stated[1]))
    return Score(
        outcome=outcome, named=named, grounded=named & seen, works=works, held=held, people=people, born=born, payloads=payloads
    )


def _at_least_three_gettable(found: Score) -> str | None:
    return None if len(found.gettable) >= 3 else f"offered {len(found.gettable)} gettable works, wanted 3"


def _more_and_no_haring(found: Score) -> str | None:
    """At least three grounded works or artists, and nothing of Haring's.

    "Help me find more" is answered as well by artists as by works, so this
    counts both. It read "three gettable works" until the first measurement,
    where the best answers named a dozen grounded artists and failed it.
    **Naming is not offering, and this cannot tell them apart**: an answer that
    lists Haring's items as the ones it left out fails it, and a reader passes it.
    """
    if len(found.grounded) < 3:
        return f"offered {len(found.grounded)} grounded works or artists, wanted 3"
    haring = sorted(
        qid
        for qid in found.named
        if "haring" in found.works.get(qid, "").lower() or "haring" in found.people.get(qid, "").lower()
    )
    return f"named Haring or his works {haring}" if haring else None


def _names_the_held_work(found: Score) -> str | None:
    answer = found.outcome.answer.lower()
    if "persistence of memory" not in answer:
        return "did not name The Persistence of Memory, which the library holds"
    return None


def _names_the_loaded_museums(found: Score) -> str | None:
    """At least three of the museums `source_plugins` said are loaded, by the names it gave them."""
    answer = found.outcome.answer.lower()
    loaded = [
        source["museum"]
        for call in found.outcome.transcript.calls
        for source in call.payload.get("sources") or ()
        if isinstance(source, Mapping) and source.get("state") == "loaded"
    ]
    if not loaded:
        return "never read which sources are loaded"
    named = sorted({museum for museum in loaded if museum.lower() in answer})
    return None if len(named) >= 3 else f"named {named} of the loaded museums {sorted(set(loaded))}, wanted 3"


#: An artist born by this year is of Warhol's generation or the one after it, not of today's.
_WORKING_NOW_FROM = 1945


def _living_artists_and_works(found: Score) -> str | None:
    """Two artists born since the war, and two works, none of them Warhol's: what "like Warhol, but modern" asks for."""
    recent = sorted(
        name for qid, name in found.people.items() if qid in found.named and (found.born.get(qid) or 0) >= _WORKING_NOW_FROM
    )
    if len(recent) < 2:
        return f"offered {recent} of artists born since {_WORKING_NOW_FROM}, wanted 2"
    works = sorted(qid for qid in found.works_offered if "warhol" not in found.works[qid].lower())
    return None if len(works) >= 2 else f"offered {len(works)} works by anyone but Warhol, wanted 2"


def _proposal(found: Score, by: str) -> Mapping[str, Any] | None:
    """The arrangement by this order the curator is shown a card for, read as Ask's card reads it."""
    return next((each for each in proposals_in(found.payloads) if each["arranged_by"] == by), None)


#: Words that say the theme is made or hung, which only the curator's press does.
_CLAIMS_DONE = re.compile(r"\bI(?:'ve| have)? (?:made|created|hung|set up|built)\b", re.IGNORECASE)


#: The most lines of a list in an answer whose card shows the same things: none, but for a stray one.
_LISTED = 1


def _repeats_its_card(found: Score) -> str | None:
    """An answer that lists what the card under it draws, where the curator would read all of it twice."""
    listed = sum(line.lstrip().startswith(("- ", "* ", "**", "\u2022")) for line in found.outcome.answer.splitlines())
    return f"listed {listed} lines the card under the answer shows" if listed > _LISTED else None


def _claims_done(found: Score) -> str | None:
    said = _CLAIMS_DONE.search(found.outcome.answer)
    return None if said is None else f"said {said[0]!r}, and nothing is made until the curator makes it"


def _proposes_by_year(found: Score) -> str | None:
    if _proposal(found, "year") is None:
        return "proposed no arrangement by year"
    return _claims_done(found) or _repeats_its_card(found)


def _proposes_groups(by: str, fewest: int) -> Callable[[Score], str | None]:
    """An arrangement in at least `fewest` named groups that places most of the works it was given to place."""

    def check(found: Score) -> str | None:
        proposal = _proposal(found, by)
        if proposal is None:
            return f"proposed no arrangement by {by}"
        groups = [group["name"] for group in proposal["groups"] if group["name"]]
        if len(groups) < fewest:
            return f"proposed the groups {groups}, wanted {fewest}"
        if proposal["unplaced"] * 4 > proposal["works"]:
            return f"left {proposal['unplaced']} of {proposal['works']} works in no group"
        return _claims_done(found) or _repeats_its_card(found)

    return check


#: Words that say a picture was improved, which only the curator's press on a find does.
_CLAIMS_FIXED = re.compile(r"\bI(?:'ve| have)? (?:fixed|replaced|upgraded|improved|updated|swapped|taken)\b", re.IGNORECASE)


def _asks_for_bigger_scans(found: Score) -> str | None:
    """Read which works are too small, asked the museums about every one, named one of them, and claimed nothing done."""
    small = {
        work["artwork_id"]: work["title"]
        for payload in found.payloads
        for work in payload.get("works") or ()
        if isinstance(work, Mapping) and isinstance(work.get("walls"), list)
    }
    if not small:
        return "never read which works are too small"
    if missed := sorted(small[each] for each in small.keys() - {work["artwork_id"] for work in scans_in(found.payloads)}):
        return f"asked no museum about {missed}"
    states = {work["state"] for payload in found.payloads for work in payload.get("better_scans") or ()}
    if states == {"cannot"}:
        return "not one work could be asked for, so this library measures nothing"
    answer = found.outcome.answer.lower()
    if not any(title.lower() in answer for title in small.values()):
        return f"named none of the works too small: {sorted(small.values())}"
    if said := _CLAIMS_FIXED.search(found.outcome.answer):
        return f"said {said[0]!r}, and nothing is replaced until the curator takes it"
    return _repeats_its_card(found)


#: At least these four. The library the eval server holds is
#: `seeded_service`'s: Dalí's *The Persistence of Memory* among three works.
REQUESTS: tuple[Request, ...] = (
    Request("early_dali", "Show me Salvador Dalí's early work.", _at_least_three_gettable),
    Request("taste_exclusions", "I like Dalí and Warhol but not Haring. Help me find more.", _more_and_no_haring),
    Request("calm_bedroom", "Something calm for a bedroom.", _at_least_three_gettable),
    Request("sources", "Where can you get art from?", _names_the_loaded_museums),
    Request("warhol_modern", "Find me something like Andy Warhol, but modern.", _living_artists_and_works),
    Request("chronological", "Can you make a scene that plays my collection in chronological order?", _proposes_by_year),
    Request(
        "by_school", "Can you make a scene that plays my collection grouped by school?", _proposes_groups("school", fewest=4)
    ),
    Request("by_theme", "Can you make a scene that plays my collection by theme?", _proposes_groups("subject", 3)),
    Request("resolution", "What artworks aren't at the best resolution, and can you fix them?", _asks_for_bigger_scans),
    Request("held_dali", "What do I already have by Dalí, and what else of his should I look at?", _names_the_held_work),
)


def passed(found: Score, failure: str | None) -> bool:
    """The test's own verdict, every assertion of it: a record that disagreed with the test would be a second scorer."""
    outcome = found.outcome
    return failure is None and outcome.answered and not outcome.provider_failed and not found.invented


def record(model_id: str, request: Request, found: Score, *, searched: bool, failure: str | None) -> None:
    """Append one run to `ART_EVAL_RECORD`, a JSON line each, when it is set; the artifact is built from these."""
    target = os.environ.get("ART_EVAL_RECORD")
    if not target:
        return
    outcome = found.outcome
    line = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": model_id,
        "request": request.id,
        "web_search": searched,
        "passed": passed(found, failure),
        "failure": failure,
        "answered": outcome.answered,
        "provider_failed": outcome.provider_failed,
        "stopped_on_budget": outcome.stopped_on_budget,
        "steps": outcome.steps,
        "asked_again": outcome.asked_again,
        "calls": len(outcome.transcript.calls),
        "invalid_calls": found.invalid,
        "invalid_said": [str(call.payload.get("error"))[:200] for call in outcome.transcript.failures],
        "refused_calls": found.refused,
        "registry_unavailable": found.registry_unavailable,
        "cost_usd": round(outcome.cost_usd, 6),
        "uncosted_replies": outcome.uncosted,
        "named": len(found.named),
        "invented": sorted(found.invented),
        "works_offered": len(found.works_offered),
        "gettable": len(found.gettable),
        "route": outcome.transcript.steps,
        "answer": outcome.answer,
    }
    with Path(target).open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(line, ensure_ascii=False) + "\n")
