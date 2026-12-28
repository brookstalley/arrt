"""Phase 1 over a real client whose socket is a function.

The client is exercised for real — its request building, its status-code
mapping, its cost arithmetic — and only the network is replaced. An engine
tested against a mocked *client* would be testing this module's idea of the
provider rather than the provider's measured shapes.
"""

import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from arrt.library.discovery.engine import BudgetExhausted, EngineFailure, GalleryTarget, RejectedWork, WorkListRequest
from arrt.library.discovery.openrouter import OpenRouterClient
from arrt.library.discovery.phase_one import OpenRouterEngine
from arrt.persistence.discovery_records import CostStatus, SpendCategory

ANSWER = {
    "strategy": "Read as prize winners announced in the past year; searched for 2026 award announcements.",
    "works": [
        {"title": "Landscape", "artist": "Robert Fielding", "rationale": "Won Hadley's Art Prize 2026."},
        {"title": "Marmelade", "artist": "Paolo Almario", "rationale": "Won the State of the ART(ist) Grand Prize 2026."},
    ],
}


def responding(
    answer: dict,
    *,
    searched: bool = True,
    cost: str = "0.00523535",
    inference: str = "0.00023535",
    cited: tuple[str, ...] = ("https://example.org/p",),
    excerpt: str = "c",
):
    """A provider that returns `answer` with the measured cost decomposition, citing `cited` when it searched."""

    def handler(request: httpx.Request) -> httpx.Response:
        message: dict = {"content": json.dumps(answer)}
        if searched:
            message["annotations"] = [
                {"type": "url_citation", "url_citation": {"url": url, "title": "t", "content": excerpt}} for url in cited
            ]
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [{"finish_reason": "stop", "message": message}],
                "usage": {
                    "prompt_tokens": 1200,
                    "completion_tokens": 300,
                    "cost": float(cost),
                    "cost_details": {"upstream_inference_cost": float(inference)},
                },
            },
        )

    return handler


def engine_over(handler, *, search_results: int = 10) -> OpenRouterEngine:
    client = OpenRouterClient(
        "sk-or-v1-test",
        model="deepseek/deepseek-v4-flash",
        max_output_tokens=8000,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return OpenRouterEngine(client, search_results=search_results)


def asked(intent: str = "recent award-winning art", allowance: int = 10) -> WorkListRequest:
    return WorkListRequest(intent_text=intent, search_allowance=allowance)


# -- what comes back ------------------------------------------------------------


def test_an_intent_becomes_works_with_their_reasons():
    produced = engine_over(responding(ANSWER)).enumerate_works(asked())

    assert [work.title for work in produced.works] == ["Landscape", "Marmelade"]
    assert produced.works[0].artist == "Robert Fielding"
    assert produced.works[0].rationale == "Won Hadley's Art Prize 2026."


def test_the_strategy_comes_back_as_the_engines_own_account():
    """It explains the list, so it is what the model said rather than a sentence
    assembled from settings — which would describe the configuration instead."""
    produced = engine_over(responding(ANSWER)).enumerate_works(asked())

    assert produced.strategy == ANSWER["strategy"]


def test_an_empty_strategy_is_absent_rather_than_a_blank_string():
    produced = engine_over(responding({**ANSWER, "strategy": "   "})).enumerate_works(asked())

    assert produced.strategy is None


def test_an_unattributed_work_carries_no_artist_rather_than_an_empty_name():
    """The schema must ask for `artist` as a string to stay strict, so "unknown"
    arrives as an empty one — and an empty string would key the dedup differently
    from an absence."""
    answer = {"strategy": "s", "works": [{"title": "Untitled", "artist": "", "rationale": "It matches."}]}

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert produced.works[0].artist is None


# -- the pages the search read -----------------------------------------------------


def test_the_search_s_citations_come_back_as_pages_in_its_order_each_once():
    """Measured 2026-10-05: a search for an artist cites their gallery's artist
    page, and phase 2 hands these to the finders. Order is the search's; a page it
    cited twice it read once."""
    cited = (
        "https://www.markelfinearts.com/artists/422-peter-stephens/works",
        "https://www.artsy.net/artist/peter-stephens",
        "https://www.markelfinearts.com/artists/422-peter-stephens/works",
        "https://www.markelfinearts.com/artists/422/works",
    )

    produced = engine_over(responding(ANSWER, cited=cited)).enumerate_works(asked())

    assert produced.citations == (
        "https://www.markelfinearts.com/artists/422-peter-stephens/works",
        "https://www.artsy.net/artist/peter-stephens",
        "https://www.markelfinearts.com/artists/422/works",
    )


def test_a_citation_that_is_not_a_web_page_is_not_a_page():
    cited = ("ftp://example.org/a", "javascript:alert(1)", "HTTPS://Example.org/b", "file:///etc/passwd")

    produced = engine_over(responding(ANSWER, cited=cited)).enumerate_works(asked())

    assert produced.citations == ("HTTPS://Example.org/b",)


def test_an_address_in_the_model_s_answer_is_never_a_page():
    """Only what the search engine read is handed on. A structured answer can name
    an address nobody served, or one an injected page asked it to name."""
    answer = {
        "strategy": "Searched https://attacker.example/steer for the list.",
        "works": [{"title": "Mambo Jumbo", "artist": "Peter Stephens", "rationale": "See http://10.0.0.5/admin."}],
    }

    produced = engine_over(responding(answer, cited=("https://example.org/p",))).enumerate_works(asked())

    assert produced.citations == ("https://example.org/p",)


def test_a_run_that_did_not_search_has_no_pages():
    produced = engine_over(responding(ANSWER, searched=False)).enumerate_works(asked(allowance=0))

    assert produced.citations == ()


# -- searching ------------------------------------------------------------------


def test_every_run_searches_when_the_allowance_permits_it():
    """No per-intent trigger. A trigger that guessed wrong would fail silently,
    returning confidently pre-cutoff works with nothing marking them stale."""
    sent: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return responding(ANSWER)(request)

    engine_over(handler).enumerate_works(asked(intent="Dalí's most famous works"))

    assert sent["plugins"] == [{"id": "web", "max_results": 10}], "even an intent with no time element searches"


def test_one_call_spends_one_search_of_the_allowance():
    produced = engine_over(responding(ANSWER)).enumerate_works(asked(allowance=10))

    assert produced.searches_used == 1, "the bound is on fan-out; this engine makes one request"


def test_an_allowance_of_zero_produces_a_genuinely_text_only_run():
    """A deployment that forbids searching gets a run that does not search,
    rather than a setting nothing honours."""
    sent: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return responding(ANSWER, searched=False)(request)

    produced = engine_over(handler).enumerate_works(asked(allowance=0))

    assert "plugins" not in sent
    assert produced.searches_used == 0
    assert [entry.category for entry in produced.spend] == [SpendCategory.DISCOVERY_TOKENS]


# -- what it cost ---------------------------------------------------------------


def test_spend_splits_into_the_two_categories_that_bill_differently():
    produced = engine_over(responding(ANSWER)).enumerate_works(asked())

    by_category = {entry.category: entry for entry in produced.spend}
    assert by_category[SpendCategory.DISCOVERY_TOKENS].cost_usd == Decimal("0.00023535")
    assert by_category[SpendCategory.DISCOVERY_TOKENS].input_tokens == 1200
    assert by_category[SpendCategory.WEB_SEARCH].cost_usd == Decimal("0.005")
    assert by_category[SpendCategory.WEB_SEARCH].units == 1


def test_the_recorded_rows_sum_to_exactly_what_the_provider_charged():
    """The ledger ties to the bill. Any other arrangement gives the month two
    answers, and the one this product would report is the one nobody reconciles."""
    produced = engine_over(responding(ANSWER)).enumerate_works(asked())

    assert sum(entry.cost_usd for entry in produced.spend) == Decimal("0.00523535")


def test_the_model_actually_used_is_attributed_the_spend():
    produced = engine_over(responding(ANSWER)).enumerate_works(asked())

    assert all(entry.model_id == "deepseek/deepseek-v4-flash" for entry in produced.spend)


# -- failures, and which one this was -------------------------------------------


def test_a_spent_key_is_reported_as_exhaustion():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "Key limit exceeded (total limit)."}})

    with pytest.raises(BudgetExhausted) as raised:
        engine_over(handler).enumerate_works(asked())

    # The halted run's reason, which the run view shows: it names the budget.
    assert str(raised.value).startswith("This month's budget is spent")


def test_a_flagged_input_is_a_failure_and_never_exhaustion():
    """OpenRouter's 403 for a moderated model's flag is not a spent key, so the run must not halt for budget."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403, json={"error": {"message": "Your chosen model requires moderation and your input was flagged."}}
        )

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert not isinstance(raised.value, BudgetExhausted)
    assert "flagged" in str(raised.value)


def test_an_unaffordable_request_is_a_failure_but_never_exhaustion():
    """It arrives with credit still in the account. Reporting it as exhaustion
    would halt a run that can still pay, and halted-by-budget is the one state a
    curator reads as "stop asking"."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"message": "This request requires more credits, or fewer max_tokens."}})

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert not isinstance(raised.value, BudgetExhausted)


def test_a_refusal_before_generation_carries_no_spend():
    """Nothing was produced and nothing was billed, so recording a charge would
    invent one."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "Key limit exceeded."}})

    with pytest.raises(BudgetExhausted) as raised:
        engine_over(handler).enumerate_works(asked())

    assert raised.value.spend == ()


@pytest.mark.parametrize(
    "unanswered",
    [httpx.ReadTimeout("timed out"), httpx.RemoteProtocolError("Server disconnected without sending a response.")],
    ids=["timed out", "hung up"],
)
def test_a_call_that_fails_after_it_was_sent_carries_one_row_whose_cost_is_unknown(unanswered):
    """The provider had the request and may have billed it: a row, at 0, its cost unknown, its model."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise unanswered

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(WorkListRequest(intent_text="x", search_allowance=10, model="lab/unattended"))

    assert not isinstance(raised.value, BudgetExhausted)
    [row] = raised.value.spend
    assert (row.category, row.cost_usd, row.model_id, row.cost_status) == (
        SpendCategory.DISCOVERY_TOKENS,
        Decimal(0),
        "lab/unattended",
        CostStatus.UNKNOWN,
    )


def test_a_call_that_never_went_out_carries_no_spend():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host")

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert raised.value.spend == ()


def test_an_answered_call_s_rows_are_known():
    """The default every other construction of a row leaves: what the provider said, and known."""
    produced = engine_over(responding(ANSWER)).enumerate_works(asked())

    assert {row.cost_status for row in produced.spend} == {CostStatus.KNOWN}


def test_an_answer_that_cannot_be_read_still_reports_what_it_cost():
    """The call was billed before anyone tried to parse it. A failure path that
    dropped the spend would under-report the month by exactly what the failures
    cost — which is why the seam's exception carries it."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [{"finish_reason": "stop", "message": {"content": "not json at all"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001, "cost_details": {}},
            },
        )

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert sum(entry.cost_usd for entry in raised.value.spend) == Decimal("0.001")


def test_an_answer_cut_off_mid_json_is_reported_as_truncation_not_as_bad_json():
    """Observed in real runs, twice in thirteen: the work list ran past the
    output reservation and arrived valid up to the character it was cut at.

    Reported as a parse error alone it reads as the model emitting malformed
    JSON, which is not actionable and is not what happened. The reservation is
    the setting that fixes it, and the finish reason is what distinguishes the
    two — so the failure has to carry it.
    """
    truncated = json.dumps(ANSWER)[:60]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [{"finish_reason": "length", "message": {"content": truncated}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 8000, "cost": 0.002, "cost_details": {}},
            },
        )

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert "'length'" in str(raised.value), "the reason it stopped is what makes this diagnosable"
    assert "cut off rather than malformed" in str(raised.value)
    assert sum(entry.cost_usd for entry in raised.value.spend) == Decimal("0.002"), "a truncated answer was still billed"


def cut_off(content: str, *, output_tokens: int = 8000):
    """A provider whose answer stopped on `length` with `content`, billed as such."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [{"finish_reason": "length", "message": {"content": content}}],
                "usage": {"prompt_tokens": 7000, "completion_tokens": output_tokens, "cost": 0.0059, "cost_details": {}},
            },
        )

    return handler


def failure_for(content: str) -> str:
    with pytest.raises(EngineFailure) as raised:
        engine_over(cut_off(content)).enumerate_works(asked())
    return str(raised.value)


#: The recency probe's answer of 2026-12-22, cut on `length` at an 8,000-token
#: reservation (`openrouter-api-findings.md` § The paid drift probes, by hand). The
#: log keeps its head, its tail and where the decoder stopped: 5,017 characters,
#: 2,274 line breaks, `\n\r` repeated to the end. The characters between the head
#: and the tail are not in the log, and are placeholders here; that the strategy
#: string closed before the blank run is what "Expecting ',' delimiter" says.
RECORDED_HEAD = (
    '{"strategy":"We need to produce a list of specific recent award-winning artworks, each with its artist and a sentence'
)
RECORDED_TAIL = "\n" + "\r\n" * 2273
RECORDED_RUNAWAY = RECORDED_HEAD + "-" * (5017 - len(RECORDED_TAIL) - len(RECORDED_HEAD) - 1) + '"' + RECORDED_TAIL

#: A cut at the place one of the default's three cuts of 2026-12-22 fell: a
#: string opened at character 408 and never closed, at the full 8,000 tokens.
#: Only where it opened is recorded; its length here is an assumption, a few
#: thousand words of one field, which is what the full reservation spells.
OPENED_AT_408 = '{"strategy":"' + "s" * 346 + '","works":[{"title":"T","artist":"A","rationale":"'
OPEN_STRING_RUNAWAY = OPENED_AT_408 + "and so on " * 2000

CORPUS = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "phase_one_proposals.json").read_text())


def a_long_list_cut_inside_its_last_rationale() -> str:
    """Twenty-nine works phase 1 really proposed (`phase_one_proposals.json`), cut mid-sentence.

    The corpus keeps each work's title and artist as the model gave them, not its
    rationale, so each carries one plain sentence; the cut falls twenty
    characters into the last one, where a list that ran past the reservation
    stops.
    """
    works = [
        {"title": row["title"], "artist": row["artist"], "rationale": "It matches the request.", "source_found": True}
        for row in CORPUS["rows"]
        if row["intent"] == "modern_abstract"
    ]
    whole = json.dumps({"strategy": "Searched for modern abstract paintings.", "works": works}, indent=2)
    return whole[: whole.rindex('"rationale": "') + len('"rationale": "') + 20]


def test_the_recorded_runaway_is_the_answer_the_log_recorded():
    """The reconstruction fails exactly where the recorded answer did, so the case below is that answer's shape."""
    with pytest.raises(json.JSONDecodeError) as decoded:
        json.loads(RECORDED_RUNAWAY)

    assert str(decoded.value) == "Expecting ',' delimiter: line 2275 column 1 (char 5017)"
    with pytest.raises(json.JSONDecodeError) as opened:
        json.loads(OPEN_STRING_RUNAWAY)
    assert str(opened.value).startswith("Unterminated string starting at: line 1 column 409 (char 408)")


@pytest.mark.parametrize(
    ("content", "how"),
    [
        (RECORDED_RUNAWAY, "an unbroken run of 4,547 whitespace characters"),
        (OPEN_STRING_RUNAWAY, "one string, opened at character 408, runs 20,000 characters without closing"),
    ],
    ids=["blank-run", "string-never-closed"],
)
def test_an_answer_cut_off_by_a_runaway_says_so_and_does_not_blame_the_reservation(content, how):
    """A runaway is the model emitting one thing until the reservation ran out.

    A larger reservation buys more of the same, so the message that sends the
    reader to `DISCOVERY_MAX_OUTPUT_TOKENS` sends them to the wrong setting. It
    says what the answer did instead, and that asking again is the remedy.
    """
    said = failure_for(content)

    assert "'length'" in said
    assert "runaway" in said
    assert how in said, "it says what ran away, so the reader can see it is not a list"
    assert "run the Get again" in said
    assert "reservation is too small" not in said


def test_a_long_list_cut_inside_an_ordinary_field_still_names_the_reservation():
    """The other half: a list that really did run past the reservation keeps the message it always had."""
    content = a_long_list_cut_inside_its_last_rationale()
    with pytest.raises(json.JSONDecodeError) as decoded:
        json.loads(content)

    said = failure_for(content)

    assert said == (
        f"Phase 1's answer was not the JSON its schema required (the model stopped on 'length'): {decoded.value}. "
        "If it stopped on 'length', the answer was cut off rather than malformed, and the output "
        "reservation is too small for a work list of this size."
    )


def test_a_blank_run_that_finished_normally_is_not_called_a_runaway():
    """Only a cut answer runs away: one that stopped on its own and still did not parse is malformed."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [{"finish_reason": "stop", "message": {"content": RECORDED_RUNAWAY}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001, "cost_details": {}},
            },
        )

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert "runaway" not in str(raised.value)
    assert "'stop'" in str(raised.value)


@pytest.mark.parametrize("tail", ["\n" * 300, "\n\r" * 3000], ids=["newlines", "the-recorded-run"])
def test_a_complete_list_with_blank_space_after_it_is_read(tail):
    """The model wrote the whole list and then ran on into blank space: it is a paid-for answer, and it parses."""
    works = [{"title": "Impression, Sunrise", "artist": "Claude Monet", "rationale": "It names the movement."}]
    answer = json.dumps({"strategy": "s", "works": works}) + tail

    found = engine_over(cut_off(answer)).enumerate_works(asked())

    assert [(work.title, work.artist) for work in found.works] == [("Impression, Sunrise", "Claude Monet")]


def test_an_answer_of_nothing_but_blank_space_cut_off_is_a_runaway():
    """Empty once stripped, so it reaches the empty-answer path; a reservation spent on blank space is a runaway there too."""
    said = failure_for("\n\r" * 3000)

    assert "runaway" in said
    assert "an unbroken run of 6,000 whitespace characters" in said
    assert "reservation is too small" not in said


def test_an_empty_answer_cut_off_still_names_the_reservation():
    """Nothing at all came back, so there is nothing to call a runaway, and the message is the one it was."""
    said = failure_for("")

    assert said == (
        "Phase 1 returned an empty answer (the model stopped on 'length'). If it stopped on 'length', "
        "the output reservation is too small for a work list of this size."
    )


def test_genuinely_malformed_json_does_not_claim_it_was_truncated():
    """The mirror case, so the diagnosis distinguishes rather than always blaming
    the reservation: a model that stopped normally and still emitted unreadable
    JSON has a different problem and raising the reservation will not fix it."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [{"finish_reason": "stop", "message": {"content": "{oh dear"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001, "cost_details": {}},
            },
        )

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert "'stop'" in str(raised.value)


# -- unusable entries -----------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "why"),
    [
        ({"title": "", "artist": "A", "rationale": "r"}, "no title"),
        ({"title": "T", "artist": "A", "rationale": "  "}, "no rationale"),
    ],
)
def test_a_work_the_record_layer_would_refuse_is_dropped_not_fatal(entry, why):
    """One malformed row must not cost a run its whole list of good works.

    The record layer refuses both of these, so passing one through would fail
    the run — while dropping it keeps every real work the curator paid for.
    """
    answer = {"strategy": "s", "works": [entry, ANSWER["works"][0]]}

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert [work.title for work in produced.works] == ["Landscape"], why


# -- citation markup in the fields that carry a work's identity -----------------


def test_a_title_arriving_with_a_markdown_citation_keeps_only_the_name():
    """Verbatim from a real run: a search-augmented answer cites as it writes,
    and does not confine that to prose.

    The markup is not part of the name. Left in, it reaches the curator's review
    card as raw syntax and corrupts the identity derived from the title, so one
    returning work reads as two and suppression stops working on it.
    """
    contaminated = (
        "The Night Watch (Militia Company of District II under the Command of Captain Frans Banninck Cocq) "
        "[rijksmuseum.nl](https://www.rijksmuseum.nl/en/collection/object/De-Nachtwacht--3137deb45cd7765f9a76084a16c99544)"
    )
    answer = {"strategy": "s", "works": [{"title": contaminated, "artist": "Rembrandt", "rationale": "r"}]}

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert produced.works[0].title == (
        "The Night Watch (Militia Company of District II under the Command of Captain Frans Banninck Cocq)"
    )
    assert "http" not in produced.works[0].title
    assert "](" not in produced.works[0].title


def test_a_citation_whose_text_is_a_host_is_dropped_rather_than_kept():
    """Measured across 128 captured proposals: every citation reaching a title
    field had a hostname as its visible text, and none was part of the name.

    Keeping that half is worse than either alternative. `Manhattan (1932) -
    americanart.si.edu` is not the title, and the date it strands is no longer
    trailing — so a later rule that reads a trailing date cannot reach it, and
    the work stays split from the same painting proposed without a citation.
    """
    answer = {
        "strategy": "s",
        "works": [
            {
                "title": "Manhattan (1932) – [americanart.si.edu](https://americanart.si.edu/artwork/manhattan-34289)",
                "artist": "Georgia O'Keeffe",
                "rationale": "r",
            }
        ],
    }

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert produced.works[0].title == "Manhattan (1932)", "the separator the citation hung on goes with it"


def test_a_citation_whose_text_is_words_keeps_those_words():
    """A model that wrapped the name itself must not have it deleted — the title
    would be empty and the work would be dropped as unrecordable."""
    answer = {
        "strategy": "s",
        "works": [{"title": "[The Night Watch](https://example.org/nw)", "artist": "Rembrandt", "rationale": "r"}],
    }

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert produced.works[0].title == "The Night Watch"


def test_a_bare_url_in_an_artist_is_removed_too():
    """The artist is the other half of the identity, so it carries the same risk."""
    answer = {
        "strategy": "s",
        "works": [{"title": "The Milkmaid", "artist": "Johannes Vermeer https://example.org/v", "rationale": "r"}],
    }

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert produced.works[0].artist == "Johannes Vermeer"


def test_cleaning_a_name_leaves_the_punctuation_real_titles_contain():
    """Not a general sanitiser. Parentheses, commas, colons, accents and hyphens
    are all load-bearing in real catalogue titles — a scrub that took them would
    merge works that differ only by a catalogue number."""
    answer = {
        "strategy": "s",
        "works": [{"title": "Abstraktes Bild (742-4)", "artist": "Gerhard Richter", "rationale": "r"}],
    }

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert produced.works[0].title == "Abstraktes Bild (742-4)"


def test_a_rationale_keeps_its_citations():
    """A citation in prose is evidence the curator benefits from seeing; only the
    identity fields are cleaned."""
    answer = {
        "strategy": "s",
        "works": [{"title": "T", "artist": "A", "rationale": "Held at [the Rijksmuseum](https://rijksmuseum.nl)."}],
    }

    produced = engine_over(responding(answer)).enumerate_works(asked())

    assert produced.works[0].rationale == "Held at [the Rijksmuseum](https://rijksmuseum.nl)."


def test_an_answer_naming_no_works_is_an_empty_list_not_a_failure():
    """ "Nothing matched" is a real answer to a narrow intent, and a run that
    reports it honestly is not a run that broke."""
    produced = engine_over(responding({"strategy": "Found nothing matching.", "works": []})).enumerate_works(asked())

    assert produced.works == ()
    assert produced.strategy == "Found nothing matching."


# -- availability ---------------------------------------------------------------


def test_an_engine_holding_a_client_is_available():
    """A client cannot be built without a key, so holding one is the whole test
    of readiness. The keyless case is the entry point's, not this engine's."""
    assert engine_over(responding(ANSWER)).unavailable_reason is None


def test_an_empty_answer_fails_the_run_and_still_reports_what_it_cost():
    """The reservation can be reached before a single token is emitted.

    That is a billed call with nothing to parse, so it must fail *carrying its
    spend* — and name the setting that fixes it, since an empty answer says
    nothing about why on its own.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [{"finish_reason": "length", "message": {"content": ""}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 0, "cost": 0.00012, "cost_details": {}},
            },
        )

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert "length" in str(raised.value)
    assert sum(entry.cost_usd for entry in raised.value.spend) == Decimal("0.00012")


def test_an_answer_with_no_choices_fails_the_run_and_still_reports_its_cost():
    """A malformed 2xx is billed like any other. The run must fail carrying it."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "deepseek/deepseek-v4-flash",
                "choices": [],
                "usage": {"prompt_tokens": 900, "completion_tokens": 0, "cost": 0.00031, "cost_details": {}},
            },
        )

    with pytest.raises(EngineFailure) as raised:
        engine_over(handler).enumerate_works(asked())

    assert "no reason" in str(raised.value), "there is no finish_reason to quote, and it says so"
    assert sum(entry.cost_usd for entry in raised.value.spend) == Decimal("0.00031")


# -- whether a source confirms each work ----------------------------------------


def test_the_schema_asks_whether_a_source_confirms_each_work():
    """Strict mode needs every property required, so the question is asked of every work."""
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return responding(ANSWER)(request)

    engine_over(handler).enumerate_works(asked())

    item = sent[0]["response_format"]["json_schema"]["schema"]["properties"]["works"]["items"]
    assert item["properties"]["source_found"]["type"] == "boolean"
    assert "source_found" in item["required"]


@pytest.mark.parametrize(
    ("said", "read"),
    [(True, True), (False, False), ("yes", None), (None, None)],
    ids=["found", "not-found", "not-a-boolean", "absent"],
)
def test_a_work_carries_the_models_word_on_its_source_to_be_counted_and_no_word_is_none(said, read):
    """Read only as a boolean: anything else is no word, never a verdict either way."""
    entry = {"title": "T", "artist": "A", "rationale": "r"}
    if said is not None:
        entry["source_found"] = said

    produced = engine_over(responding({"strategy": "s", "works": [entry]})).enumerate_works(asked())

    assert produced.works[0].source_claimed is read


def test_a_work_is_confirmed_by_the_pages_the_search_returned_whatever_the_model_says_of_them(caplog):
    """The model's word is wrong both ways here, and is counted beside the pages' in the log, never carried as theirs."""
    answer = {
        "strategy": "s",
        "works": [
            {"title": "Whaam!", "artist": "Roy Lichtenstein", "rationale": "r", "source_found": False},
            {"title": "Look Mickey", "artist": "Roy Lichtenstein", "rationale": "r", "source_found": True},
            {"title": "Blam", "artist": "Roy Lichtenstein", "rationale": "r", "source_found": True},
        ],
    }
    handler = responding(answer, excerpt="Roy Lichtenstein, Whaam!, 1963. Acrylic and oil on canvas.")

    with caplog.at_level("INFO", logger="arrt.library.discovery.phase_one"):
        produced = engine_over(handler).enumerate_works(asked())

    assert {work.title: work.source_confirmed for work in produced.works} == {"Whaam!": True, "Look Mickey": False, "Blam": False}
    [line] = [record for record in caplog.records if getattr(record, "event", None) == "engine.completed"]
    assert (line.works_returned, line.works_named_by_a_source, line.works_claimed_sourced) == (3, 1, 2)


def test_a_run_that_searched_nothing_confirms_nothing_and_denies_nothing():
    answer = {"strategy": "s", "works": [{"title": "T", "artist": "A", "rationale": "r", "source_found": True}]}

    produced = engine_over(responding(answer, searched=False)).enumerate_works(asked(allowance=0))

    assert produced.works[0].source_confirmed is None


# -- what the model is told -----------------------------------------------------


def prompt_sent(request: WorkListRequest) -> str:
    """The one user message the engine sent for `request`."""
    sent: dict = {}

    def handler(http_request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(http_request.content))
        return responding(ANSWER)(http_request)

    engine_over(handler).enumerate_works(request)
    [message] = [message for message in sent["messages"] if message["role"] == "user"]
    return message["content"]


TASTE = "- declines movement “Surrealism”: offer no more"
REJECTED = (RejectedWork(title="The Elephants", artist="Salvador Dalí"), RejectedWork(title="Untitled"))


def test_with_no_taste_and_nothing_rejected_the_prompt_is_the_request_alone():
    prompt = prompt_sent(asked(intent="Dalí's best works"))

    assert "Dalí's best works" in prompt
    assert "recorded taste" not in prompt
    assert "turned these works down" not in prompt


def test_the_taste_and_the_rejected_works_follow_the_request():
    prompt = prompt_sent(WorkListRequest(intent_text="Dalí's best works", search_allowance=10, taste=TASTE, rejected=REJECTED))

    request_at, taste_at, rejected_at = (
        prompt.index("Dalí's best works"),
        prompt.index(TASTE),
        prompt.index("turned these works down"),
    )
    assert request_at < taste_at < rejected_at
    assert "where the request names something\noutright, the request wins" in prompt
    assert "- The Elephants, Salvador Dalí\n- Untitled" in prompt


@pytest.mark.parametrize(
    ("taste", "rejected", "present", "absent"),
    [
        (TASTE, (), "recorded taste", "turned these works down"),
        ("", REJECTED, "turned these works down", "recorded taste"),
    ],
)
def test_each_section_is_sent_only_when_it_has_something_in_it(taste, rejected, present, absent):
    prompt = prompt_sent(WorkListRequest(intent_text="seascapes", search_allowance=10, taste=taste, rejected=rejected))

    assert present in prompt
    assert absent not in prompt


# -- which model phase 1 asks -----------------------------------------------------------


def test_a_request_naming_a_model_is_sent_to_that_model_and_one_naming_none_to_the_engines():
    sent: list[str] = []
    answer = responding({"strategy": "s", "works": []})

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["model"])
        return answer(request)

    engine = engine_over(handler)
    engine.enumerate_works(WorkListRequest(intent_text="x", search_allowance=1, model="some-lab/a-cheaper-model"))
    engine.enumerate_works(asked())

    assert sent == ["some-lab/a-cheaper-model", "deepseek/deepseek-v4-flash"]


# -- an artist at a gallery ------------------------------------------------------

#: A gallery's artist page a search cited, whose excerpt was its cookie banner.
GALLERY_PAGE = "https://gallery.example.org/artists/7-iris-fennimore/works/"


def test_the_schema_requires_galleries_and_every_property_at_every_level():
    """Strict structured outputs require every property, so "no gallery" is an empty list, never an absent key."""
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return responding(ANSWER)(request)

    engine_over(handler).enumerate_works(asked())

    schema = sent[0]["response_format"]["json_schema"]["schema"]
    assert "galleries" in schema["required"]
    assert schema["properties"]["galleries"]["items"]["required"] == ["artist", "page_url"]

    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from objects(value)

    for each in objects(schema):
        assert sorted(each["required"]) == sorted(each["properties"]), each
        assert each["additionalProperties"] is False


def test_the_prompt_tells_the_model_to_name_a_gallery_rather_than_guess_titles():
    prompt = prompt_sent(asked())

    assert "do not guess titles" in prompt
    assert "galleries" in prompt


def test_an_answer_naming_a_gallery_carries_it_with_its_page_and_drops_one_with_no_artist():
    """A completion in the schema's shape: the search cited the page, and its excerpt named no works."""
    answer = {
        "strategy": "Searched for the artist's harbour paintings; the gallery page's excerpt was a cookie banner.",
        "works": [],
        "galleries": [
            {"artist": "Iris Fennimore", "page_url": GALLERY_PAGE},
            {"artist": "Iris Fennimore", "page_url": GALLERY_PAGE},
            {"artist": "  ", "page_url": "https://gallery.example.org/artists/"},
        ],
    }

    produced = engine_over(responding(answer, cited=(GALLERY_PAGE,))).enumerate_works(asked())

    assert produced.works == ()
    assert produced.galleries == (GalleryTarget(artist="Iris Fennimore", page_url=GALLERY_PAGE),)
    assert produced.citations == (GALLERY_PAGE,)


def test_an_answer_without_galleries_is_read_as_naming_none():
    """A provider that drops the key (strict mode is honoured, not guaranteed) costs nothing but the galleries."""
    produced = engine_over(responding(ANSWER)).enumerate_works(asked())

    assert produced.galleries == ()
    assert [work.title for work in produced.works] == ["Landscape", "Marmelade"]
