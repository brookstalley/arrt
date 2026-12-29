"""Phase 1: a curator's intent, one paid call, an enumerable list of works.

This is what sits behind the seam. It asks the model for *works* — titles and
artists — and never for images, which is phase 2's job and a different search
entirely.

**Every run searches the web.** A text-only call can only enumerate works the
model already knows, and asking for "recent award-winning art" without searching
returns a confident list of works from before the cutoff with nothing to mark it
as stale — measured, not supposed. Deciding per-intent whether to search was
considered and rejected: a trigger that guesses wrong fails silently, in the one
direction the product cannot detect, while searching always costs a flat fee per
run that is a rounding error against the monthly ceiling. Grounding a
non-recency intent is not waste either — it is what stops the model inventing a
plausible title.

**Breadth is free, so it is taken.** The fee is charged per search *request*, not
per result: one, three, five and ten results all bill identically. A deployment
that lowers the result count therefore saves nothing and sees less.

**One call is one search.** The search allowance is a bound on a run's fan-out,
and this engine spends one of it. The allowance travels in rather than being read
from configuration here, so the bound the run was authorised against is the bound
it runs under — and a deployment that sets it to zero gets a genuine text-only
run rather than a setting nothing honours.
"""

import json
import logging
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any, Final

from arrt.library.discovery.cited_works import SearchResults
from arrt.library.discovery.dedup import clean_name
from arrt.library.discovery.engine import (
    BudgetExhausted,
    EngineFailure,
    EngineSpend,
    GalleryTarget,
    ProposedWork,
    RejectedWork,
    WorkList,
    WorkListRequest,
)
from arrt.library.discovery.openrouter import (
    Citation,
    Completion,
    CostUnknown,
    KeyExhausted,
    OpenRouterClient,
    OpenRouterError,
)
from arrt.logs import scrub
from arrt.persistence.discovery_records import CostStatus, SpendCategory

log = logging.getLogger(__name__)

#: The shape the provider is made to enforce. `strict` mode requires every
#: property to be listed as required, so `artist` is asked for as a string and an
#: empty one is read as "unattributed" — a schema that made it nullable would be
#: rejected before the call rather than after it. `galleries` is required for the
#: same reason, and "none" is an empty list.
WORK_LIST_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "properties": {
        "strategy": {
            "type": "string",
            "description": "One or two sentences on how the request was interpreted and what was searched for.",
        },
        "works": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "The work's title."},
                    "artist": {"type": "string", "description": "The artist's name, or an empty string if unknown."},
                    "rationale": {"type": "string", "description": "One sentence on why this work matches the request."},
                    "source_found": {
                        "type": "boolean",
                        "description": (
                            "True only if a search result you were given names this work by this artist. "
                            "False if you are naming it from memory or no source confirms it."
                        ),
                    },
                },
                "required": ["title", "artist", "rationale", "source_found"],
                "additionalProperties": False,
            },
        },
        "galleries": {
            "type": "array",
            "description": (
                "Each gallery page a search result gave you that lists an artist's works but whose excerpt "
                "names none of them. Empty when there is none."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "artist": {"type": "string", "description": "The artist whose works the page lists."},
                    "page_url": {"type": "string", "description": "The page's address, exactly as the search result gave it."},
                },
                "required": ["artist", "page_url"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["strategy", "works", "galleries"],
    "additionalProperties": False,
}

#: Deliberately not capped at a number of works. A prompt that quietly limited
#: the list to twenty would hide a run that read the intent far more broadly
#: than intended — "you asked for Dalí and I found 200 works, really?" — where
#: the review grid shows it whole. The output reservation bounds the length
#: physically; the curator bounds it editorially.
PROMPT: Final[str] = """\
A curator is choosing art to show on a wall in their home. They have asked for:

{intent}

List the specific artworks that genuinely match this request. Name each work and
its artist — individual works, never collections, exhibitions or artists on their
own. Give one sentence for each on why it matches what was asked for.

If the request concerns anything recent, time-bound, or tied to a prize or event,
rely on the search results rather than on recollection, and prefer works you can
point to a source for.

Include only works you are confident actually exist. Do not pad the list to a
length: a short list of real works is worth more than a long one containing
plausible titles, because every work here will be shown to the curator to judge.

If a search result is a gallery's page of an artist's works and its excerpt
names none of the works, do not guess titles for it. Put the artist and the
page's address, exactly as the result gave it, in galleries, and the gallery's
own list will be read. Leave galleries empty otherwise.
"""

#: The household's taste, below the request. What was asked for comes first: a
#: curator who declines Surrealism and asks for Dalí is asking for Dalí.
TASTE_SECTION: Final[str] = """
The curator's recorded taste. Where the request leaves room, prefer what they
like and leave out what they want no more of; where the request names something
outright, the request wins:

{taste}
"""

#: The works already turned down. Proposing one again is paid for and then
#: dropped, so the model is told rather than left to find out.
REJECTED_SECTION: Final[str] = """
The curator has already turned these works down. Do not list them again:

{rejected}
"""


def prompt_for(request: WorkListRequest) -> str:
    """Phase 1's prompt: the request, then the taste and the rejected works when there are any.

    A section with nothing in it is left out rather than sent empty, so a
    household with no taste recorded is asked exactly what it was asked before.
    """
    prompt = PROMPT.format(intent=request.intent_text.strip())
    if request.taste.strip():
        prompt += TASTE_SECTION.format(taste=request.taste.strip())
    if request.rejected:
        prompt += REJECTED_SECTION.format(rejected="\n".join(_rejected_line(work) for work in request.rejected))
    return prompt


def _rejected_line(work: RejectedWork) -> str:
    return f"- {work.title}, {work.artist}" if work.artist else f"- {work.title}"


class OpenRouterEngine:
    """Phase 1, over a real provider, for real money."""

    def __init__(self, client: OpenRouterClient, *, search_results: int) -> None:
        self._client = client
        self._search_results = search_results

    @property
    def unavailable_reason(self) -> str | None:
        """Always available: a client cannot be constructed without a key."""
        return None

    @property
    def model(self) -> str:
        """Which model this engine spends on, for saying so without calling it."""
        return self._client.model

    def enumerate_works(self, request: WorkListRequest) -> WorkList:
        """Ask once, pay once, and return what came back with its cost attached."""
        searching = request.search_allowance > 0
        try:
            completion = self._client.complete(
                prompt=prompt_for(request),
                schema=WORK_LIST_SCHEMA,
                search_results=self._search_results if searching else 0,
                model=request.model,
            )
        except KeyExhausted as exc:
            # No spend travels with this: the provider refuses before generating,
            # so there is nothing to record. Reported as exhaustion specifically,
            # which is the one failure whose answer is to stop rather than retry.
            raise BudgetExhausted(str(exc)) from exc
        except CostUnknown as exc:
            # Sent, and no answer said what it cost: the provider may have
            # billed it, so the run records the call as one whose cost is
            # unknown rather than as nothing.
            raise EngineFailure(str(exc), spend=(_unknown_spend(exc),)) from exc
        except OpenRouterError as exc:
            raise EngineFailure(str(exc)) from exc

        # From here the call has been billed, so every path out carries its
        # spend — including the parsing failures below. A run that paid for an
        # answer it could not read still paid.
        spend = _spend_of(completion)
        if not completion.content.strip():
            if (ran_away := _runaway(completion)) is not None:
                raise EngineFailure(_runaway_message(completion, ran_away), spend=spend)
            # Usually the output reservation being reached before anything was
            # emitted. Named rather than reported as a bare parse failure,
            # because `DISCOVERY_MAX_OUTPUT_TOKENS` is the setting that fixes it.
            raise EngineFailure(
                f"Phase 1 returned an empty answer ({_why_it_stopped(completion)}). If it stopped on 'length', "
                "the output reservation is too small for a work list of this size.",
                spend=spend,
            )
        # Parsed before it is judged: a whole list with blank space run on after it
        # is a readable answer that was paid for, so only one that does not parse
        # is asked whether it ran away.
        try:
            parsed = json.loads(completion.content)
        except json.JSONDecodeError as exc:
            if (ran_away := _runaway(completion, exc)) is not None:
                raise EngineFailure(_runaway_message(completion, ran_away), spend=spend) from exc
            # A truncated answer is well-formed right up to where it was cut, so
            # it arrives as a decode error at the final character — which reads as
            # the model emitting bad JSON when in fact it emitted good JSON and
            # was stopped. The two have different fixes and only one of them is
            # actionable, so the reason it stopped is named here for the same
            # reason it is named above. Truncation is the commoner case of the
            # two: reaching the reservation *after* writing is far likelier than
            # reaching it before.
            raise EngineFailure(
                f"Phase 1's answer was not the JSON its schema required ({_why_it_stopped(completion)}): {exc}. "
                "If it stopped on 'length', the answer was cut off rather than malformed, and the output "
                "reservation is too small for a work list of this size.",
                spend=spend,
            ) from exc
        if not isinstance(parsed, dict):
            raise EngineFailure(f"Phase 1 answered with {type(parsed).__name__}, not an object.", spend=spend)

        works = _read_works(parsed.get("works"), SearchResults(completion.citations))
        galleries = _read_galleries(parsed.get("galleries"))
        log.info(
            "phase 1 called the model",
            extra={
                "event": "engine.completed",
                "model_id": completion.model_id,
                "searched": completion.searched,
                "citations": len(completion.citations),
                "works_returned": len(works),
                "works_named_by_a_source": sum(work.source_confirmed is True for work in works),
                "works_claimed_sourced": sum(work.source_claimed is True for work in works),
                "galleries_returned": len(galleries),
                "taste_lines_told": len(request.taste.splitlines()),
                "rejected_told": len(request.rejected),
                "cost_usd": str(completion.cost_usd),
                "input_tokens": completion.input_tokens,
                "output_tokens": completion.output_tokens,
            },
        )
        return WorkList(
            works=works,
            spend=spend,
            strategy=_read_strategy(parsed.get("strategy")),
            citations=_cited_pages(completion.citations),
            galleries=galleries,
        )


def _cited_pages(citations: Sequence[Citation]) -> tuple[str, ...]:
    """The search's citations as pages: in its order, each once, and only http(s).

    A citation is an address the search engine read, which is why these and not
    URLs from the model's answer are what phase 2 hands the finders. The scheme
    is checked here because a finder is promised a web page; whether the host is
    one Arrt may reach is decided where the pages are handed over, at phase 2.
    """
    pages: dict[str, None] = {}
    for citation in citations:
        if citation.url.lower().startswith(("https://", "http://")):
            pages.setdefault(citation.url, None)
    return tuple(pages)


def _spend_of(completion: Completion) -> tuple[EngineSpend, ...]:
    """Split one charge into the categories that are billed differently.

    The two rows sum to exactly what the provider said the call cost, because
    the search share is derived by subtraction from that same total rather than
    priced locally. A search fee computed from a configured rate would be a
    second opinion about a number the account has already been debited for.

    The search row is written only when a search actually ran, and its `units` is
    one: the fee is per request, and this engine makes one request. That count is
    what the run's cap is read from, so it comes from the same record that prices
    it rather than from a separate tally free to disagree.
    """
    rows = [
        EngineSpend(
            category=SpendCategory.DISCOVERY_TOKENS,
            cost_usd=completion.inference_cost_usd,
            model_id=completion.model_id,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
        )
    ]
    if completion.searched:
        rows.append(
            EngineSpend(
                category=SpendCategory.WEB_SEARCH,
                cost_usd=completion.search_cost_usd,
                model_id=completion.model_id,
                units=1,
            )
        )
    return tuple(rows)


def _unknown_spend(failed: CostUnknown) -> EngineSpend:
    """The one row a call that failed after it was sent leaves: its model, its cost unknown, at 0.

    One row, the tokens' category: a call that searched may also owe the search
    fee, and the row stands for the whole call, whose split nobody was told.
    """
    return EngineSpend(
        category=SpendCategory.DISCOVERY_TOKENS,
        cost_usd=Decimal(0),
        model_id=failed.model_id,
        cost_status=CostStatus.UNKNOWN,
    )


#: Cleaning the identity fields is `dedup`'s, because the work identity derived
#: from a title is the thing most damaged by markup left in one — a citation in a
#: title splits one returning painting into two. It is applied here as well so
#: the value the curator reads and the value the key is built from are the same
#: string, rather than the display keeping markup the identity had to remove.
_clean_name = clean_name


def _read_works(raw: object, results: SearchResults) -> tuple[ProposedWork, ...]:
    """Turn the answer's work entries into proposals, dropping what is unusable.

    An entry with no title or no rationale is dropped rather than failing the
    run. The record layer refuses both, so passing one through would throw away
    a whole list of good works over one malformed row — but each drop is logged,
    because a run that proposed twelve works from an answer naming thirteen is a
    discrepancy somebody should be able to account for.

    **Whether a source confirms each is read off the search's results, never off
    the answer** (`cited_works`). The answer's `source_found` is carried beside it to
    be counted, and decides nothing.
    """
    if not isinstance(raw, list):
        return ()
    works = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        title = _clean_name(str(entry.get("title") or ""))
        rationale = str(entry.get("rationale") or "").strip()
        artist = _clean_name(str(entry.get("artist") or ""))
        if not title or not rationale:
            log.warning(
                "dropping a proposed work that cannot be recorded",
                extra={"event": "engine.work_dropped", "work_title": title, "has_rationale": bool(rationale)},
            )
            continue
        # Read only as a boolean: a missing or malformed answer is no word.
        claimed = entry.get("source_found")
        works.append(
            ProposedWork(
                title=title,
                rationale=rationale,
                artist=artist or None,
                source_confirmed=results.name(title=title, artist=artist or None),
                source_claimed=claimed if isinstance(claimed, bool) else None,
            )
        )
    return tuple(works)


#: Blank space this long at the end of an answer cut off is the model emitting
#: it until the reservation ran out: no work list, however it is laid out,
#: indents by this much. The recency probe's of 2026-12-22 was 4,547 characters.
RUNAWAY_BLANK_CHARS: Final[int] = 200

#: A string left open this long when the answer was cut off is no field of a
#: work list, whose strings are a title, a name and a sentence each.
RUNAWAY_STRING_CHARS: Final[int] = 1_000


def _runaway(completion: Completion, error: json.JSONDecodeError | None = None) -> str | None:
    """How an unreadable answer cut off on `length` ran away, in words; `None` when it did not, or was not cut off.

    Asked only of an answer that is empty or does not parse: one that parses is
    a list, whatever blank space follows it.

    Read off the answer's own shape, never off its token count: an answer that
    finished can use nearly the whole reservation, because the count includes
    the model's reasoning (`openrouter-api-findings.md` § The paid drift probes,
    by hand), so a count says nothing of which kind of cut this was. A list cut
    inside an ordinary field is a list the reservation was too small for, and
    says so where this returns `None`.
    """
    if completion.finish_reason != "length":
        return None
    content = completion.content
    blank = len(content) - len(content.rstrip())
    if blank >= RUNAWAY_BLANK_CHARS:
        return f"it ends in an unbroken run of {blank:,} whitespace characters"
    if error is not None and error.msg.startswith("Unterminated string"):
        # `pos` is the opening quote's, so the string's own characters start after it.
        open_for = len(content) - error.pos - 1
        if open_for >= RUNAWAY_STRING_CHARS:
            return f"one string, opened at character {error.pos:,}, runs {open_for:,} characters without closing"
    return None


def _runaway_message(completion: Completion, how: str) -> str:
    """The failure a runaway answer gives: what ran away, and that asking again, not a larger reservation, is the remedy."""
    return (
        f"Phase 1's answer was cut off ({_why_it_stopped(completion)}) by a runaway, not by a long work list: {how}. "
        "A larger output reservation buys more of the same; run the Get again."
    )


def _read_galleries(raw: object) -> tuple[GalleryTarget, ...]:
    """The answer's artists at galleries, each once, dropping an entry with no artist or no page.

    Whether a page is one the search cited is the runner's to check, against
    the citations this answer travels with, so the check holds whatever engine
    produced the list.
    """
    if not isinstance(raw, list):
        return ()
    targets: dict[tuple[str, str], GalleryTarget] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        artist = _clean_name(str(entry.get("artist") or ""))
        page = str(entry.get("page_url") or "").strip()
        if not artist or not page:
            log.warning(
                "dropping a gallery that names no artist or no page",
                extra={"event": "engine.gallery_dropped", "page_url": scrub(page), "has_artist": bool(artist)},
            )
            continue
        targets.setdefault((artist, page), GalleryTarget(artist=artist, page_url=page))
    return tuple(targets.values())


def _why_it_stopped(completion: Completion) -> str:
    """Why generation ended, in words, or that the provider did not say.

    Shared by both unreadable-answer paths so they cannot drift into describing
    the same event differently — the empty answer and the answer cut off mid-JSON
    are one cause reaching the reader at two different points.
    """
    if completion.finish_reason:
        return f"the model stopped on {completion.finish_reason!r}"
    return "the provider gave no reason"


def _read_strategy(raw: object) -> str | None:
    """The interpretation, or nothing — never an empty string standing in for one."""
    if not isinstance(raw, str):
        return None
    return raw.strip() or None


def build_engine(
    api_key: str,
    *,
    model: str,
    max_output_tokens: int,
    search_results: int,
    search_engine: str | None = None,
) -> OpenRouterEngine:
    """The engine a deployment holding an API key gets.

    A function rather than construction at the call site so the wiring reads as
    one decision — a key buys a working engine — and so the client stays an
    implementation detail of this module rather than something every entry point
    has to know how to assemble.
    """
    return OpenRouterEngine(
        OpenRouterClient(api_key, model=model, max_output_tokens=max_output_tokens, search_engine=search_engine),
        search_results=search_results,
    )
