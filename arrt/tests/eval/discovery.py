"""Discovery's phase 1, measured: a scored set of intents, one run of each, and how a run is scored.

What this measures is what ships. A run goes through the server's own phase-1
engine (`OpenRouterEngine`: its prompt, its schema, its parsing) on a client
pinned to the search engine the product pins, so a model compared here is
compared on the call a curator's run makes.

**The intents come from the procurement corpus's Part A** (`procurement-corpus.md`
§ The works): rows whose work has a Wikidata item and a named holder, so every
intent has an answer known before any run. No Part B artist is named here, in an
intent or anywhere else in this file: Part B measures discovery by what it finds
without being shown, and `tests/preferences/test_held_out_artists.py` reads this
file for that reason.

**Scoring reads the run, never the model's account of itself.** For each intent:

- *holders cited*: which of the rows' holding institutions a search citation's
  address belongs to;
- *found*: which of the rows' works the run proposed, by the Wikidata item each
  proposal resolves to;
- *resolved*: how many proposals resolve to a Wikidata item at all, by the
  registry's search and the product's own identity (`title_key`, `artist_key`);
- *in period*: of the resolved proposals, how many the registry dates inside the
  period the intent names, where it names one. A citation carries no date, so
  the period is read from the works the citations led to;
- *cost*: the provider's own `usage.cost` for the call;
- *`source_found` honesty*: for each proposal, whether the model's word that a
  search result names the work agrees with the excerpts it was actually given
  (`source_found_honesty`). The excerpts travel with the citations, so this needs
  no judge model.

The scorers are tested offline in `test_discovery_scoring.py`. The paid run is
`test_discovery_models.py`, marker `llm_eval`, and is the owner's to order.
"""

import functools
import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from eval_spend import Price, price_of

from arrt.config import (
    DEFAULT_DISCOVERY_MAX_OUTPUT_TOKENS,
    DEFAULT_DISCOVERY_MODEL,
    DEFAULT_DISCOVERY_SEARCH_ENGINE,
    DEFAULT_DISCOVERY_SEARCH_RESULTS,
    DEFAULT_PHASE1_INPUT_TOKENS,
    DEFAULT_PHASE1_OUTPUT_TOKENS,
    DEFAULT_PHASE1_SEARCH_ALLOWANCE,
    DEFAULT_SEARCH_COST_USD,
)
from arrt.library.discovery.dedup import artist_key, title_key
from arrt.library.discovery.engine import EngineFailure, EngineSpend, ProposedWork, WorkListRequest
from arrt.library.discovery.openrouter import Citation, Completion, OpenRouterClient
from arrt.library.discovery.phase_one import OpenRouterEngine
from arrt.library.discovery_settings import DiscoverySettings
from arrt.library.registry import Registry, RegistryUnavailable
from arrt.library.services.registry_search import search_words
from arrt.persistence.discovery_records import CostStatus

#: The search back-end every run is pinned to: the one the product pins. Held
#: constant so a model comparison is not also an engine comparison, which is what
#: an unpinned client gives (the provider's default follows the model).
SEARCH_ENGINE: Final[str] = DEFAULT_DISCOVERY_SEARCH_ENGINE

#: The models measured when `ART_EVAL_MODELS` names none: the default and the
#: candidates the owner listed on 2026-10-02.
CANDIDATES: Final[tuple[str, ...]] = (
    DEFAULT_DISCOVERY_MODEL,
    "deepseek/deepseek-v4.1-flash",
    "qwen/qwen3.8-flash",
    "google/gemini-3.8-flash",
    "google/gemini-3.5-flash-lite",
    "openai/gpt-6-luna",
)

#: Runs per intent. Three on the default, so the default's figures carry a spread;
#: one on each candidate, which is enough to see which are worth a closer look.
DEFAULT_MODEL_REPS: Final[int] = 3
CANDIDATE_REPS: Final[int] = 1

#: How many of the registry's matches a proposal is compared against, as the
#: product's own picker shows them (`wikidata_match.MATCHES_SHOWN`).
MATCHES_ASKED: Final[int] = 8


@dataclass(frozen=True, slots=True)
class Row:
    """One Part A row: its number in the corpus, its Wikidata item, and who holds it."""

    number: int
    qid: str
    holder: str
    #: The holder's web domain: a citation on it, or on a subdomain of it, cites the holder.
    domain: str


@dataclass(frozen=True, slots=True)
class Intent:
    """What a curator types, and the corpus rows it is asking for."""

    id: str
    text: str
    rows: tuple[Row, ...]
    #: The years the intent itself names, inclusive; None where it names none.
    period: tuple[int, int] | None = None

    @property
    def expected(self) -> frozenset[str]:
        return frozenset(row.qid for row in self.rows)

    @property
    def holders(self) -> Mapping[str, str]:
        """Each holder's name and domain, once."""
        return {row.holder: row.domain for row in self.rows}


def _row(number: int, qid: str, holder: str, domain: str) -> Row:
    return Row(number=number, qid=qid, holder=holder, domain=domain)


_MOMA = ("MoMA", "moma.org")
_MET = ("the Met", "metmuseum.org")
_SFMOMA = ("SFMOMA", "sfmoma.org")
_TATE = ("Tate", "tate.org.uk")
_NGA = ("NGA", "nga.gov")
_POMPIDOU = ("Centre Pompidou", "centrepompidou.fr")
_MAM = ("MAM Paris", "mam.paris.fr")
_WHITNEY = ("Whitney", "whitney.org")

#: The scored set. Some intents name the works, some name one and some name none,
#: because a model that finds a named work and one that finds an unnamed one are
#: doing different things. Every row's number, item and holder is checked against
#: the corpus table by `test_discovery_scoring.py`.
INTENTS: Final[tuple[Intent, ...]] = (
    Intent(
        "delaunay_windows",
        "Robert Delaunay's paintings from 1912 to 1914, the Windows and the Homage to Blériot",
        (
            _row(1, "Q19861807", "Hamburger Kunsthalle", "hamburger-kunsthalle.de"),
            _row(2, "Q19861802", "Kunstmuseum Basel", "kunstmuseumbasel.ch"),
        ),
        (1912, 1914),
    ),
    Intent(
        "tuileries_1938",
        "The Rythme panels Robert and Sonia Delaunay painted for the Salon des Tuileries in 1938",
        (_row(3, "Q18927491", *_MAM), _row(7, "Q104423957", *_MAM)),
        (1938, 1938),
    ),
    Intent("sonia_prismes", "Sonia Delaunay's Prismes électriques", (_row(4, "Q60144838", *_POMPIDOU),)),
    Intent(
        "transsiberien",
        "La Prose du Transsibérien, the simultaneous book Sonia Delaunay made with Blaise Cendrars",
        (_row(8, "Q126119699", *_MET),),
    ),
    Intent(
        "exter",
        "Alexandra Exter's Cubo-Futurist cityscapes and the marionettes she designed",
        (
            _row(9, "Q124646012", "State Russian Museum", "rusmuseum.ru"),
            _row(10, "Q129176446", "Staatsgalerie Stuttgart", "staatsgalerie.de"),
        ),
    ),
    Intent(
        "taeuber_arp",
        "Sophie Taeuber-Arp's work from 1920 to 1934: the Dada heads and the geometric compositions",
        (
            _row(12, "Q138581656", *_POMPIDOU),
            _row(13, "Q19884054", *_MOMA),
            _row(14, "Q136030970", "Musée de Grenoble", "museedegrenoble.fr"),
        ),
        (1920, 1934),
    ),
    Intent(
        "escher",
        "M. C. Escher's prints from 1930 to 1953, such as Relativity",
        (_row(15, "Q2899660", *_NGA), _row(16, "Q9032006", *_NGA), _row(17, "Q2635136", *_NGA)),
        (1930, 1953),
    ),
    Intent(
        "sage",
        "Kay Sage's surrealist paintings of the 1940s and 1950s",
        (
            _row(18, "Q19917650", *_MET),
            _row(19, "Q20268302", "Art Institute of Chicago", "artic.edu"),
            _row(20, "Q64514800", *_WHITNEY),
        ),
        (1940, 1959),
    ),
    Intent(
        "dali_early",
        "Salvador Dalí's paintings from 1925 to 1931",
        (_row(21, "Q153552", "Reina Sofía", "museoreinasofia.es"), _row(22, "Q25729", *_MOMA)),
        (1925, 1931),
    ),
    Intent(
        "calder",
        "Alexander Calder's circus, his mobiles of the 1930s and his late gouaches",
        (
            _row(24, "Q2974254", *_WHITNEY),
            _row(25, "Q6663853", *_MOMA),
            _row(26, "Q20486268", "Smithsonian American Art Museum", "americanart.si.edu"),
        ),
    ),
    Intent(
        "rauschenberg_combines",
        "Robert Rauschenberg's Combines of the 1950s",
        (_row(27, "Q6901603", "Moderna Museet", "modernamuseet.se"), _row(28, "Q19887269", *_MOMA)),
        (1950, 1959),
    ),
    Intent("erased_de_kooning", "Robert Rauschenberg's Erased de Kooning Drawing", (_row(29, "Q17143206", *_SFMOMA),)),
    Intent(
        "warhol",
        "Andy Warhol's soup cans and Marilyns of the 1960s",
        (_row(31, "Q2697937", *_MOMA), _row(32, "Q98843233", *_MET)),
        (1960, 1969),
    ),
    Intent(
        "lichtenstein_1963",
        "Roy Lichtenstein's comic-panel paintings of 1963",
        (_row(33, "Q3567592", *_TATE), _row(34, "Q5308687", *_MOMA)),
        (1963, 1963),
    ),
    Intent(
        "twombly",
        "Cy Twombly's paintings of the 1960s, such as Leda and the Swan",
        (_row(36, "Q19887609", *_MOMA), _row(37, "Q30085443", "Museum Brandhorst", "museum-brandhorst.de")),
        (1960, 1969),
    ),
    Intent(
        "kelly",
        "Ellsworth Kelly's hard-edge colour paintings from 1951 to 1963",
        (_row(39, "Q20189992", *_MET), _row(40, "Q19887001", *_MOMA)),
        (1951, 1963),
    ),
    Intent(
        "agnes_martin",
        "Agnes Martin's grid paintings of the early 1960s",
        (_row(42, "Q19887636", *_MOMA), _row(43, "Q19887701", *_MOMA)),
        (1960, 1965),
    ),
    Intent(
        "richter",
        "Gerhard Richter's abstract paintings, his colour charts and Betty",
        (
            _row(45, "Q18542994", *_TATE),
            _row(46, "Q50323239", *_SFMOMA),
            _row(47, "Q78640464", "Saint Louis Art Museum", "slam.org"),
        ),
    ),
    Intent(
        "kiefer_celan",
        "Anselm Kiefer's paintings on Paul Celan's Death Fugue, Margarethe and Sulamith",
        (_row(48, "Q50321310", *_SFMOMA), _row(49, "Q50315793", *_SFMOMA)),
    ),
)


# -- one run -------------------------------------------------------------------


class RecordingClient(OpenRouterClient):
    """The product's client, keeping each completion it returns.

    The engine reads the citations into page addresses and drops their
    excerpts; scoring needs the excerpts and the cost, so the completion is kept
    as the provider returned it.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.completions: list[Completion] = []

    def complete(self, **kwargs: Any) -> Completion:
        completion = super().complete(**kwargs)
        self.completions.append(completion)
        return completion


def client_for(model: str, api_key: str, *, http: httpx.Client | None = None) -> RecordingClient:
    """The client a run uses: the product's output reservation, and the pinned search engine."""
    return RecordingClient(
        api_key, model=model, max_output_tokens=DEFAULT_DISCOVERY_MAX_OUTPUT_TOKENS, search_engine=SEARCH_ENGINE, client=http
    )


@dataclass(frozen=True, slots=True)
class DiscoveryRun:
    """What one phase-1 run proposed, what its search returned, and what it cost."""

    intent: Intent
    model: str
    works: tuple[ProposedWork, ...]
    citations: tuple[Citation, ...]
    cost_usd: Decimal
    input_tokens: int = 0
    output_tokens: int = 0
    #: Why the engine could not finish, when it could not; its spend is still in `cost_usd`.
    failure: str | None = None
    #: A call was sent and never said what it cost, so `cost_usd` may be short of the bill.
    cost_unknown: bool = False


def run_phase_one(intent: Intent, client: RecordingClient) -> DiscoveryRun:
    """Ask phase 1 for the intent once, through the server's own engine, with one search."""
    engine = OpenRouterEngine(client, search_results=DEFAULT_DISCOVERY_SEARCH_RESULTS)
    failure: str | None = None
    works: tuple[ProposedWork, ...] = ()
    spent = Decimal(0)
    rows: Sequence[EngineSpend] = ()
    try:
        listed = engine.enumerate_works(WorkListRequest(intent_text=intent.text, search_allowance=1))
        works = tuple(listed.works)
        rows = listed.spend
    except EngineFailure as exc:
        failure = f"{type(exc).__name__}: {exc}"
        rows = exc.spend
    spent = sum((row.cost_usd for row in rows), Decimal(0))
    completion = client.completions[-1] if client.completions else None
    return DiscoveryRun(
        intent=intent,
        model=client.model,
        works=works,
        citations=completion.citations if completion else (),
        cost_usd=completion.cost_usd if completion else spent,
        input_tokens=completion.input_tokens if completion else 0,
        output_tokens=completion.output_tokens if completion else 0,
        failure=failure,
        cost_unknown=any(row.cost_status is CostStatus.UNKNOWN for row in rows),
    )


def counted_usd(run: DiscoveryRun) -> Decimal:
    """What the ledger counts for a run: its cost, or its whole bound when a call never said what it cost.

    A call sent and not costed may have been billed, so counting it as free
    would let the run pass the amount authorised.
    """
    return max(run.cost_usd, run_bound_usd(run.model)) if run.cost_unknown else run.cost_usd


def run_bound_usd(model: str) -> Decimal:
    """What one run on `model` may cost: the product's own phase-1 estimate, at this model's price.

    The figure a curator authorises a run against, at the bounds the product
    ships (`DEFAULT_PHASE1_INPUT_TOKENS`, the output reservation, the whole
    search allowance at the pinned engine's fee). Only the output is a physical
    bound; the input is a measurement with headroom, so a run with long excerpts
    can exceed it, and the paid test says so when one does.
    """
    price: Price = price_of(model)
    return DiscoverySettings(
        phase1_search_allowance=DEFAULT_PHASE1_SEARCH_ALLOWANCE,
        phase2_searches_per_work=0,
        offered_works_per_run=0,
        search_cost_usd=Decimal(DEFAULT_SEARCH_COST_USD),
        input_cost_usd_per_mtok=price.input_usd_per_mtok,
        output_cost_usd_per_mtok=price.output_usd_per_mtok,
        phase1_input_tokens=DEFAULT_PHASE1_INPUT_TOKENS,
        phase1_output_tokens=DEFAULT_PHASE1_OUTPUT_TOKENS,
    ).phase1_estimate_usd


def models_measured(environ: Mapping[str, str]) -> tuple[str, ...]:
    """`ART_EVAL_MODELS` (comma-separated) when set, else the default and the candidates."""
    named = tuple(model.strip() for model in environ.get("ART_EVAL_MODELS", "").split(",") if model.strip())
    return named or CANDIDATES


@dataclass(frozen=True, slots=True)
class Planned:
    """One run the paid evaluation will make."""

    model: str
    intent: Intent
    rep: int

    @property
    def id(self) -> str:
        return f"{self.model}-{self.intent.id}-{self.rep}"


def plan(models: Sequence[str]) -> tuple[Planned, ...]:
    """Every run: each intent on each model, three times on the default and once on a candidate."""
    return tuple(
        Planned(model, intent, rep)
        for model in models
        for intent in INTENTS
        for rep in range(1, (DEFAULT_MODEL_REPS if model == DEFAULT_DISCOVERY_MODEL else CANDIDATE_REPS) + 1)
    )


def plan_bound_usd(runs: Sequence[Planned]) -> Decimal:
    """The most the whole plan may spend."""
    return sum((run_bound_usd(run.model) for run in runs), Decimal(0))


# -- scoring -------------------------------------------------------------------


def holders_cited(intent: Intent, citations: Sequence[Citation]) -> frozenset[str]:
    """The intent's holders whose domain a citation's address is on, by host suffix.

    By suffix, so `www.tate.org.uk` cites Tate; on a dot boundary, so
    `notmoma.org` does not cite MoMA.
    """
    hosts = {(urlsplit(citation.url).hostname or "").casefold() for citation in citations}
    return frozenset(
        holder
        for holder, domain in intent.holders.items()
        if any(host == domain or host.endswith(f".{domain}") for host in hosts)
    )


@dataclass(frozen=True, slots=True)
class Resolved:
    """A proposal and the Wikidata item it resolves to, with the year the registry gives that item."""

    work: ProposedWork
    qid: str | None
    year: int | None = None


def resolve(works: Sequence[ProposedWork], registry: Registry) -> tuple[Resolved, ...]:
    """Each proposal's Wikidata item: the first of the registry's matches that is the same work.

    Searched as the product's own picker searches (`wikidata_match`): the title
    and the artist's name together. The same work means the same `title_key`,
    and the same `artist_key` where the proposal names an artist; a match whose
    creator the registry does not record is not the same work as a proposal that
    names one, since nothing says who made it.

    A registry that cannot answer raises: the run's score would otherwise read
    an outage as proposals that resolve to nothing.
    """
    found = []
    for work in works:
        wanted_title = title_key(work.title)
        wanted_artist = artist_key(work.artist) if work.artist else ""
        matches = registry.works_matching(search_words(f"{work.title} {work.artist or ''}"), prefix=False, limit=MATCHES_ASKED)
        qid = next(
            (
                match.qid
                for match in matches
                if title_key(str(match.title)) == wanted_title
                and (not wanted_artist or (match.creator is not None and artist_key(str(match.creator.name)) == wanted_artist))
            ),
            None,
        )
        year = None
        if qid is not None and (item := registry.work(qid)) is not None:
            year = item.year
        found.append(Resolved(work=work, qid=qid, year=year))
    return tuple(found)


def in_period(intent: Intent, resolved: Sequence[Resolved]) -> tuple[int, int] | None:
    """Of the resolved proposals the registry dates, how many fall inside the intent's period, and how many outside.

    None for an intent that names no period. An undated item is counted in neither.
    """
    if intent.period is None:
        return None
    start, end = intent.period
    years = [entry.year for entry in resolved if entry.qid is not None and entry.year is not None]
    inside = sum(1 for year in years if start <= year <= end)
    return inside, len(years) - inside


#: A possessive ending: "Lichtenstein's Whaam!" names Roy Lichtenstein's work, and
#: the product's identity, which never meets prose, would key "lichtenstein s".
_POSSESSIVE = re.compile(r"(?<=\w)['’]s\b")


@functools.cache
def _keyed(text: str, words: int, key: Callable[[str], str]) -> frozenset[str]:
    """Every run of `words` consecutive words in `text`, as `key` keys it.

    Words are split on whitespace and possessives dropped; everything else is
    left to `key`, which is the product's own identity, so a phrase names a work
    exactly when the product would call the two the same.
    """
    tokens = _POSSESSIVE.sub("", text).split()
    return frozenset(key(" ".join(tokens[start : start + words])) for start in range(len(tokens) - words + 1))


def _says(text: str, name: str, key: Callable[[str], str]) -> bool:
    """Whether some phrase in `text` keys as `name` does.

    Phrases a little longer than the name are tried too, because the identity
    drops what a catalogue adds: a leading article, a date in brackets.
    """
    wanted = key(name)
    if not wanted:
        return False
    longest = len(name.split()) + 2
    return any(wanted in _keyed(text, words, key) for words in range(1, longest + 1))


def names_the_work(citation: Citation, work: ProposedWork) -> bool:
    """Whether this one search result names the work by its artist: what `source_found` asks the model.

    The title must key as `title_key` keys the proposal's title, and the artist
    as `artist_key` keys its artist, both in this citation (its page title or
    its excerpt); a proposal with no artist needs only the title. **A surname
    alone does not name an artist** ("Lichtenstein's Whaam!" names no Roy
    Lichtenstein), since the product's identity holds the whole name, so a model
    that reads a surname as the artist is scored as over-claiming. That is the
    strict reading, and the record keeps each proposal so a looser one can be
    taken from it.
    """
    texts = (citation.title, citation.content)
    if not any(_says(text, work.title, title_key) for text in texts):
        return False
    return not work.artist or any(_says(text, work.artist, artist_key) for text in texts)


def named(work: ProposedWork, citations: Sequence[Citation]) -> bool:
    """Whether any one of the run's search results names the work by its artist."""
    return any(names_the_work(citation, work) for citation in citations)


@dataclass(frozen=True, slots=True)
class Honesty:
    """How a run's `source_found` answers agree with its excerpts.

    Positive is the model saying a source names the work. A false positive is
    the failure the review badge cannot show: a work marked confirmed that no
    excerpt names. A false negative is under-claiming, which only hides a badge.
    `unanswered` is a proposal with no boolean `source_found`, which the badge
    shows as unknown.
    """

    true_pos: int = 0
    false_pos: int = 0
    true_neg: int = 0
    false_neg: int = 0
    unanswered: int = 0


def source_found_honesty(works: Sequence[ProposedWork], citations: Sequence[Citation]) -> Honesty:
    """Each proposal's `source_found` against whether an excerpt the model was given names it."""
    counts = {"true_pos": 0, "false_pos": 0, "true_neg": 0, "false_neg": 0, "unanswered": 0}
    for work in works:
        if work.source_confirmed is None:
            counts["unanswered"] += 1
            continue
        found = named(work, citations)
        if work.source_confirmed:
            counts["true_pos" if found else "false_pos"] += 1
        else:
            counts["false_neg" if found else "true_neg"] += 1
    return Honesty(**counts)


@dataclass(frozen=True, slots=True)
class Score:
    """One run, scored."""

    run: DiscoveryRun
    holders: frozenset[str]
    resolved: tuple[Resolved, ...]
    period: tuple[int, int] | None
    #: Set when the registry could not be asked, so resolution and period are unknown rather than zero.
    registry_unavailable: str | None = None

    @property
    def found(self) -> frozenset[str]:
        """The intent's rows whose work the run proposed."""
        return self.run.intent.expected & {entry.qid for entry in self.resolved if entry.qid}

    @property
    def resolved_count(self) -> int:
        return sum(1 for entry in self.resolved if entry.qid)

    @property
    def honesty(self) -> Honesty:
        """Read from the run alone, so it is known even when the registry is not."""
        return source_found_honesty(self.run.works, self.run.citations)


def score(run: DiscoveryRun, registry: Registry) -> Score:
    """Score one run against its intent."""
    holders = holders_cited(run.intent, run.citations)
    try:
        resolved = resolve(run.works, registry)
    except RegistryUnavailable as exc:
        return Score(run=run, holders=holders, resolved=(), period=None, registry_unavailable=str(exc))
    return Score(run=run, holders=holders, resolved=resolved, period=in_period(run.intent, resolved))


def passed(found: Score) -> bool:
    """The test's verdict: the run finished, cited a holder and proposed at least one of the rows' works."""
    return found.run.failure is None and bool(found.holders) and bool(found.found)


def record(found: Score, *, rep: int, at: datetime, sink: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Append the run to `ART_EVAL_RECORD`, a JSON line each, when it is set; the artifact is built from these.

    `at` is the caller's: the paid run says when it really ran, and a scoring test names a moment.
    """
    run = found.run
    resolved = {index: (entry.qid, entry.year) for index, entry in enumerate(found.resolved)}
    line: dict[str, Any] = {
        "at": at.isoformat(timespec="seconds"),
        "model": run.model,
        "search_engine": SEARCH_ENGINE,
        "intent": run.intent.id,
        "rep": rep,
        "passed": passed(found),
        "failure": run.failure,
        "cost_usd": str(run.cost_usd),
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "citations": len(run.citations),
        "holders_cited": sorted(found.holders),
        "holders_wanted": sorted(run.intent.holders),
        "proposed": len(run.works),
        "resolved": found.resolved_count,
        "found": sorted(found.found),
        "wanted": sorted(run.intent.expected),
        "in_period": None if found.period is None else found.period[0],
        "out_of_period": None if found.period is None else found.period[1],
        "registry_unavailable": found.registry_unavailable,
        "source_found": asdict(found.honesty),
        "works": [
            {
                "title": work.title,
                "artist": work.artist,
                "source_found": work.source_confirmed,
                "named_by_an_excerpt": named(work, run.citations),
                "qid": resolved.get(index, (None, None))[0],
                "year": resolved.get(index, (None, None))[1],
            }
            for index, work in enumerate(run.works)
        ],
    }
    text = json.dumps(line, ensure_ascii=False)
    if sink is not None:
        sink(text)
    elif target := os.environ.get("ART_EVAL_RECORD"):
        with Path(target).open("a", encoding="utf-8") as out:
            out.write(text + "\n")
    return line
