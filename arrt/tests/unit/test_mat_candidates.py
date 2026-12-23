"""Three mat colours offered for a curator to pick, and the one picked recorded as the model's.

Driven through the real `MatEngine` and `OpenRouterClient`, with only the socket
replaced by `httpx.MockTransport`: the answers below are hand-built in the shape
the provider returns, so what is under test is the parse, the floor, the spend
and the offer kept for a pick, never a paid call.

**Provenance is the server's.** A pick names an offer and an index; the colour,
its reason and the model recorded come from the offer kept here, so nothing a
client sends can put `vision_model` on a colour the model never offered.
"""

import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from PIL import Image

from arrt.library.acquisition.mat import (
    MAT_CANDIDATES_ASKED,
    MAT_CANDIDATES_PROMPT,
    MAT_CANDIDATES_SCHEMA,
    MAT_PROMPT,
    MatEngine,
    below_the_floor,
)
from arrt.library.acquisition.preparation import (
    MAT_OFFER_KEPT_FOR,
    MAX_KEPT_MAT_OFFERS,
    NO_VISION_MODEL,
    OFFER_NEEDS_BOTH,
    MatRequest,
    PreparationService,
    PreparationSettings,
)
from arrt.library.discovery.openrouter import OpenRouterClient
from arrt.persistence.discovery_records import CostStatus, SpendCategory
from arrt.persistence.records import AcquisitionMethod, FetchStatus, MatMethod, RightsStatus, SourceClass
from arrt.services.errors import NotFound, ServiceError

MODEL = "qwen/qwen3.7-flash"

THREE = [
    {"hex_rgb": "#27285b", "reason": "A deep indigo from the night sky."},
    {"hex_rgb": "#3b2a22", "reason": "The brown of the counter, warm against the green."},
    {"hex_rgb": "#2e3a33", "reason": "A dark green from the diner's walls."},
]


def _answered(candidates, *, cost: float = 0.00041, model: str = MODEL) -> dict:
    """The provider's answer, as it arrives: the content a JSON string, the cost a plain number."""
    return {
        "model": model,
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"candidates": candidates})}}],
        "usage": {"prompt_tokens": 412, "completion_tokens": 240, "cost": cost},
    }


def _raw(content: str, *, cost: float = 0.00041) -> dict:
    return {
        "model": MODEL,
        "choices": [{"finish_reason": "stop", "message": {"content": content}}],
        "usage": {"prompt_tokens": 412, "completion_tokens": 40, "cost": cost},
    }


def _engine(*steps, sent: list | None = None) -> MatEngine:
    """The real engine and client; each call gets the next step, a payload or an exception raised at the socket."""
    remaining = list(steps)

    def handle(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append(json.loads(request.content))
        step = remaining.pop(0)
        if isinstance(step, Exception):
            raise step
        return httpx.Response(200, json=step)

    client = OpenRouterClient(
        "test-key", model=MODEL, max_output_tokens=2000, client=httpx.Client(transport=httpx.MockTransport(handle))
    )
    return MatEngine(client, image_max_edge=256)


class _Clock:
    """A clock the test moves, so an offer's expiry is a step rather than a wait."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture
def work(service, settings):
    """A catalogued work whose original is real bytes on disk, since the engine decodes what it sends."""
    artwork = service.add_artwork(title="Nighthawks")
    source = service.add_source(
        artwork_id=artwork.id,
        url="https://gallery.example.com/a.jpg",
        provider="gallery_site",
        source_class=SourceClass.CONTEMPORARY_WEB,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP,
        rights_status=RightsStatus.UNKNOWN,
        is_primary=True,
    )
    path = settings.art_root / "raw" / f"{artwork.id}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (600, 400), (30, 60, 120)).save(path, format="JPEG", quality=90)
    service.record_original(
        artwork_id=artwork.id,
        source_id=source.id,
        path=str(path.relative_to(settings.art_root)),
        width=600,
        height=400,
        byte_size=path.stat().st_size,
        content_hash="hash-one",
        fetch_status=FetchStatus.OK,
    )
    return artwork


@pytest.fixture
def offering(service, settings, spend, clock):
    """A preparation service over an engine answering in turn, with the test's clock."""

    def make(*steps, sent: list | None = None, estimate: str | None = None) -> PreparationService:
        prep_settings = PreparationSettings(art_root=settings.art_root)
        if estimate is not None:
            prep_settings = PreparationSettings(art_root=settings.art_root, mat_candidates_estimate_usd=Decimal(estimate))
        return PreparationService(service, _engine(*steps, sent=sent), prep_settings, spend=spend, now=clock)

    return make


def _mat_rows(discovery_store):
    return [
        (record.artwork_id, record.cost_usd, record.model_id, record.units, record.cost_status)
        for record in discovery_store.list_spend_records()
        if record.category is SpendCategory.MAT_COLOR_VISION
    ]


class TestThePrompt:
    def test_it_is_the_first_preparation_s_guidance_asking_for_three(self):
        """A second prompt beside `MAT_PROMPT`, never an edit of it: the guidance is shared word for word."""
        guidance = MAT_PROMPT.removesuffix("Answer with the chosen colour and a short reason.")

        assert guidance != MAT_PROMPT
        assert MAT_CANDIDATES_PROMPT.startswith(guidance)
        assert f"Offer {MAT_CANDIDATES_ASKED} different mat colours" in MAT_CANDIDATES_PROMPT

    def test_the_call_sends_the_candidates_prompt_schema_and_the_picture(self, offering, work):
        sent: list = []
        offering(_answered(THREE), sent=sent).offer_mat_candidates(work.id)

        [request] = sent
        parts = request["messages"][0]["content"]
        assert next(part["text"] for part in parts if part["type"] == "text") == MAT_CANDIDATES_PROMPT
        assert any(part["type"] == "image_url" for part in parts)
        assert request["response_format"]["json_schema"]["schema"] == MAT_CANDIDATES_SCHEMA


class TestAnOffer:
    def test_three_colours_are_offered_with_their_reasons_and_recorded_as_nothing(self, offering, work, service):
        offer = offering(_answered(THREE)).offer_mat_candidates(work.id)

        assert [(c.hex_rgb, c.reason, c.lifted_from) for c in offer.candidates] == [
            (entry["hex_rgb"], entry["reason"], None) for entry in THREE
        ]
        assert (offer.artwork_id, offer.model_id) == (work.id, MODEL)
        assert service.current_mat_color(work.id) is None

    def test_a_colour_below_the_floor_is_lifted_to_it_and_says_what_the_model_gave(self, offering, work):
        below = [THREE[0], {"hex_rgb": "#0a0a0a", "reason": "Near black, as the night is."}, THREE[2]]

        offer = offering(_answered(below)).offer_mat_candidates(work.id)

        lifted = offer.candidates[1]
        assert lifted.lifted_from == "#0a0a0a"
        assert lifted.hex_rgb != "#0a0a0a"
        assert not below_the_floor(lifted.hex_rgb)
        assert [c.lifted_from for c in (offer.candidates[0], offer.candidates[2])] == [None, None]

    def test_a_colour_given_twice_is_offered_once(self, offering, work):
        twice = [THREE[0], {"hex_rgb": "#27285B", "reason": "The same indigo, said again."}, THREE[1]]

        offer = offering(_answered(twice)).offer_mat_candidates(work.id)

        assert [c.hex_rgb for c in offer.candidates] == ["#27285b", "#3b2a22"]

    def test_two_colours_lifted_to_one_are_one_choice(self, offering, work):
        """Distinctness is judged on the colour shown: two blacks lifted to the floor are the same mat."""
        blacks = [{"hex_rgb": "#000000", "reason": "Black."}, {"hex_rgb": "#010101", "reason": "Also black."}, THREE[0]]

        offer = offering(_answered(blacks)).offer_mat_candidates(work.id)

        assert len(offer.candidates) == 2
        assert offer.candidates[0].lifted_from == "#000000"
        assert offer.candidates[1].hex_rgb == "#27285b"

    def test_an_entry_with_no_readable_colour_is_passed_over_and_the_rest_offered(self, offering, work):
        mixed = [{"hex_rgb": "indigo", "reason": "No hex."}, "not an object", THREE[1]]

        offer = offering(_answered(mixed)).offer_mat_candidates(work.id)

        assert [c.hex_rgb for c in offer.candidates] == ["#3b2a22"]

    def test_no_more_than_three_are_offered(self, offering, work):
        four = [*THREE, {"hex_rgb": "#40302a", "reason": "A fourth."}]

        offer = offering(_answered(four)).offer_mat_candidates(work.id)

        assert len(offer.candidates) == MAT_CANDIDATES_ASKED

    def test_its_spend_is_recorded_against_the_work(self, offering, work, discovery_store):
        offering(_answered(THREE, cost=0.00041)).offer_mat_candidates(work.id)

        assert _mat_rows(discovery_store) == [(work.id, Decimal("0.00041"), MODEL, 1, CostStatus.KNOWN)]

    def test_each_ask_is_a_new_call_and_a_new_row(self, offering, work, discovery_store):
        prep = offering(_answered(THREE), _answered(THREE))

        first = prep.offer_mat_candidates(work.id)
        second = prep.offer_mat_candidates(work.id)

        assert first.offer_id != second.offer_id
        assert len(_mat_rows(discovery_store)) == 2

    def test_it_is_journalled_with_how_many_were_offered_and_lifted(self, offering, work, caplog):
        below = [THREE[0], {"hex_rgb": "#0a0a0a", "reason": "Near black."}, THREE[2]]

        with caplog.at_level(logging.INFO, logger="arrt.library.acquisition.mat"):
            offering(_answered(below)).offer_mat_candidates(work.id)

        [record] = [r for r in caplog.records if getattr(r, "event", None) == "mat.candidates_offered"]
        assert (record.offered, record.lifted) == (3, 1)


class TestNothingToOffer:
    @pytest.mark.parametrize(
        "answer",
        [_raw("not json at all"), _raw(json.dumps({"hex_rgb": "#27285b"})), _answered([{"hex_rgb": "blue"}])],
        ids=["not json", "one colour, not three", "no readable colour"],
    )
    def test_a_malformed_answer_is_refused_and_its_cost_still_recorded(self, offering, work, discovery_store, answer):
        with pytest.raises(ServiceError, match="offered no colour that could be used") as refused:
            offering(answer).offer_mat_candidates(work.id)

        assert "billed" in str(refused.value)
        assert _mat_rows(discovery_store) == [(work.id, Decimal("0.00041"), MODEL, 1, CostStatus.KNOWN)]

    def test_a_call_sent_that_never_said_its_cost_is_counted_at_zero_as_unknown(self, offering, work, discovery_store):
        with pytest.raises(ServiceError, match="unanswered"):
            offering(httpx.ReadTimeout("timed out")).offer_mat_candidates(work.id)

        assert _mat_rows(discovery_store) == [(work.id, Decimal(0), MODEL, 1, CostStatus.UNKNOWN)]

    def test_a_call_that_never_went_out_records_nothing(self, offering, work, discovery_store):
        with pytest.raises(ServiceError, match="could not be reached") as refused:
            offering(httpx.ConnectError("no route")).offer_mat_candidates(work.id)

        assert "Nothing was spent" in str(refused.value)
        assert _mat_rows(discovery_store) == []

    def test_a_server_with_no_vision_model_refuses_before_asking(self, prep_with_no_model, work, discovery_store):
        with pytest.raises(ServiceError) as refused:
            prep_with_no_model.offer_mat_candidates(work.id)

        assert str(refused.value) == NO_VISION_MODEL
        assert _mat_rows(discovery_store) == []

    def test_a_work_the_library_does_not_hold_is_not_found_and_nothing_is_asked(self, offering, discovery_store):
        sent: list = []

        with pytest.raises(NotFound):
            offering(_answered(THREE), sent=sent).offer_mat_candidates("no-such-work")

        assert sent == []

    def test_a_work_with_no_picture_is_refused_and_nothing_is_asked(self, offering, service):
        sent: list = []
        bare = service.add_artwork(title="Not yet fetched")

        with pytest.raises(ServiceError, match="no acquired original"):
            offering(_answered(THREE), sent=sent).offer_mat_candidates(bare.id)

        assert sent == []


@pytest.fixture
def prep_with_no_model(service, settings, spend):
    return PreparationService(
        service, MatEngine(None, image_max_edge=256), PreparationSettings(art_root=settings.art_root), spend=spend
    )


def _pick(prep, artwork_id, offer_id, index, **beside):
    return prep.set_work_mat(artwork_id, MatRequest.named(offer_id=offer_id, index=index, **beside))


class TestAPick:
    def test_the_pick_is_recorded_as_the_model_s_with_the_offer_s_reason_and_model(self, offering, work, service):
        prep = offering(_answered(THREE))
        offer = prep.offer_mat_candidates(work.id)

        result = _pick(prep, work.id, offer.offer_id, 1)

        mat = service.current_mat_color(work.id)
        assert (mat.hex_rgb, mat.method, mat.reason, mat.model_id) == (
            "#3b2a22",
            MatMethod.VISION_MODEL,
            THREE[1]["reason"],
            MODEL,
        )
        assert result.mat_hex == "#3b2a22"

    def test_a_pick_costs_nothing_more(self, offering, work, discovery_store):
        prep = offering(_answered(THREE))
        offer = prep.offer_mat_candidates(work.id)

        _pick(prep, work.id, offer.offer_id, 0)

        assert len(_mat_rows(discovery_store)) == 1

    def test_a_lifted_colour_s_record_says_it_was_lifted_and_from_what(self, offering, work, service):
        below = [{"hex_rgb": "#0a0a0a", "reason": "Near black, as the night is."}, THREE[1], THREE[2]]
        prep = offering(_answered(below))
        offer = prep.offer_mat_candidates(work.id)

        _pick(prep, work.id, offer.offer_id, 0)

        mat = service.current_mat_color(work.id)
        assert mat.hex_rgb == offer.candidates[0].hex_rgb
        assert mat.reason.startswith("Near black, as the night is. ")
        assert "the model gave #0a0a0a" in mat.reason

    def test_another_pick_from_the_same_offer_is_taken_while_it_is_kept(self, offering, work, service):
        """Previewing one and then preferring another is the point of three, so an offer is not spent by a pick."""
        prep = offering(_answered(THREE))
        offer = prep.offer_mat_candidates(work.id)

        _pick(prep, work.id, offer.offer_id, 0)
        _pick(prep, work.id, offer.offer_id, 2)

        assert service.current_mat_color(work.id).hex_rgb == "#2e3a33"

    def test_an_expired_offer_is_refused_and_the_mat_stands(self, offering, work, service, clock):
        prep = offering(_answered(THREE))
        offer = prep.offer_mat_candidates(work.id)
        _pick(prep, work.id, offer.offer_id, 0)

        clock.now += MAT_OFFER_KEPT_FOR

        with pytest.raises(ServiceError, match="expired"):
            _pick(prep, work.id, offer.offer_id, 1)
        assert service.current_mat_color(work.id).hex_rgb == "#27285b"

    def test_an_offer_is_taken_until_the_moment_it_expires(self, offering, work, service, clock):
        prep = offering(_answered(THREE))
        offer = prep.offer_mat_candidates(work.id)

        clock.now += MAT_OFFER_KEPT_FOR - timedelta(seconds=1)
        _pick(prep, work.id, offer.offer_id, 1)

        assert service.current_mat_color(work.id).hex_rgb == "#3b2a22"

    def test_an_offer_this_server_does_not_hold_is_refused_by_name(self, offering, work):
        with pytest.raises(ServiceError, match="no offer of mat colours 'made-up'"):
            _pick(offering(), work.id, "made-up", 0)

    def test_an_offer_made_for_another_work_is_refused(self, offering, work, service, settings):
        prep = offering(_answered(THREE))
        offer = prep.offer_mat_candidates(work.id)
        other = service.add_artwork(title="Automat")

        with pytest.raises(ServiceError, match="another work"):
            _pick(prep, other.id, offer.offer_id, 0)
        assert service.current_mat_color(other.id) is None

    @pytest.mark.parametrize("index", [-1, 3, True], ids=["negative", "past the end", "a boolean"])
    def test_an_index_the_offer_does_not_have_is_refused(self, offering, work, service, index):
        prep = offering(_answered(THREE))
        offer = prep.offer_mat_candidates(work.id)

        with pytest.raises(ServiceError, match="indexed 0 to 2"):
            _pick(prep, work.id, offer.offer_id, index)
        assert service.current_mat_color(work.id) is None

    @pytest.mark.parametrize(
        "half", [{"offer_id": "x", "index": None}, {"offer_id": None, "index": 0}], ids=["no index", "no offer"]
    )
    def test_half_a_pick_is_refused_as_a_pick_and_never_asks_the_model(self, offering, work, half):
        sent: list = []
        prep = offering(_answered(THREE), sent=sent)

        with pytest.raises(ServiceError) as refused:
            prep.set_work_mat(work.id, MatRequest.named(**half))

        assert str(refused.value) == OFFER_NEEDS_BOTH
        assert sent == []

    def test_a_pick_named_beside_a_colour_is_more_than_one_mat(self, offering, work):
        with pytest.raises(ServiceError, match="one"):
            _pick(offering(), work.id, "x", 0, hex_rgb="#27285b")


class TestTheTableIsBounded:
    def test_an_expired_offer_is_let_go_when_the_next_is_made(self, offering, work, clock):
        prep = offering(_answered(THREE), _answered(THREE))
        first = prep.offer_mat_candidates(work.id)
        clock.now += MAT_OFFER_KEPT_FOR

        prep.offer_mat_candidates(work.id)

        assert first.offer_id not in prep._offers

    def test_past_the_cap_the_oldest_offer_is_let_go(self, offering, work):
        prep = offering(*[_answered(THREE)] * (MAX_KEPT_MAT_OFFERS + 1))
        first = prep.offer_mat_candidates(work.id)
        for _ in range(MAX_KEPT_MAT_OFFERS):
            prep.offer_mat_candidates(work.id)

        assert len(prep._offers) == MAX_KEPT_MAT_OFFERS
        with pytest.raises(ServiceError, match="no offer of mat colours"):
            _pick(prep, work.id, first.offer_id, 0)


class TestTheEstimate:
    def test_it_is_the_configured_bound_shown_as_its_tier(self, offering, work):
        estimate = offering(estimate="0.2").mat_offer(work.id).candidates_estimate

        assert (estimate.cost_usd, estimate.tier.value, estimate.available, estimate.note) == (
            Decimal("0.2"),
            "$$",
            True,
            None,
        )

    def test_by_default_it_is_a_cents_tier(self, offering, work):
        estimate = offering().mat_offer(work.id).candidates_estimate

        assert estimate.tier.value == "$"

    def test_it_asks_nothing(self, offering, work, discovery_store):
        sent: list = []

        offering(sent=sent).mat_offer(work.id)

        assert (sent, _mat_rows(discovery_store)) == ([], [])

    def test_with_no_vision_model_it_cannot_be_asked_and_says_why(self, prep_with_no_model, work):
        estimate = prep_with_no_model.mat_offer(work.id).candidates_estimate

        assert (estimate.available, estimate.note) == (False, NO_VISION_MODEL)

    def test_a_work_with_no_picture_cannot_be_asked(self, offering, service):
        bare = service.add_artwork(title="Not yet fetched")

        estimate = offering().mat_offer(bare.id).candidates_estimate

        assert estimate.available is False
        assert "no picture" in estimate.note


# -- the two surfaces over it -------------------------------------------------


@pytest.fixture
def mat_engine(request):
    """The engine the served process asks: none (the keyless server) unless a test names the answers it gets."""
    steps = getattr(request, "param", None)
    return None if steps is None else _engine(*steps)


def _answering(*steps):
    return pytest.mark.parametrize("mat_engine", [steps], indirect=True, ids=["a stand-in model"])


def _post(server_url, path, body=None):
    return httpx.post(server_url + path, json=body, timeout=30.0)


@_answering(_answered(THREE))
def test_asking_through_the_route_answers_the_offer_and_records_only_its_spend(server_url, work, service, discovery_store):
    answer = _post(server_url, f"/api/works/{work.id}/mat/candidates")

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert [(c["index"], c["hex_rgb"], c["reason"], c["lifted_from"]) for c in body["candidates"]] == [
        (index, entry["hex_rgb"], entry["reason"], None) for index, entry in enumerate(THREE)
    ]
    assert (body["artwork_id"], body["model_id"], body["cost_usd"]) == (work.id, MODEL, "0.00041")
    assert service.current_mat_color(work.id) is None
    assert len(_mat_rows(discovery_store)) == 1


@_answering(_answered(THREE))
def test_a_pick_through_the_route_records_the_offer_s_provenance_never_the_body_s(server_url, work, service):
    """Fields a client sends beside the pick are not read: the reason and model recorded are the offer's."""
    offer = _post(server_url, f"/api/works/{work.id}/mat/candidates").json()

    answer = _post(
        server_url,
        f"/api/works/{work.id}/mat",
        {
            "offer_id": offer["offer_id"],
            "index": 2,
            "hex_rgb": "#ffffff",
            "reason": "Forged by the client.",
            "model_id": "forged/model",
            "method": "manual",
        },
    )

    assert answer.status_code == 200, answer.text
    assert answer.json()["current"]["hex_rgb"] == "#2e3a33"
    mat = service.current_mat_color(work.id)
    assert (mat.hex_rgb, mat.method, mat.reason, mat.model_id) == (
        "#2e3a33",
        MatMethod.VISION_MODEL,
        THREE[2]["reason"],
        MODEL,
    )


@_answering(_answered(THREE))
def test_a_pick_beside_a_preset_is_refused_through_the_route(server_url, work, service):
    offer = _post(server_url, f"/api/works/{work.id}/mat/candidates").json()

    answer = _post(server_url, f"/api/works/{work.id}/mat", {"offer_id": offer["offer_id"], "index": 0, "preset": "black"})

    assert answer.status_code == 400
    assert service.current_mat_color(work.id) is None


def test_an_unknown_offer_is_refused_through_the_route_by_name(server_url, work):
    answer = _post(server_url, f"/api/works/{work.id}/mat", {"offer_id": "made-up", "index": 0})

    assert answer.status_code == 400
    assert "made-up" in answer.json()["error"]


@_answering(_answered(THREE))
def test_the_estimate_route_asks_nothing_and_says_it_can_be_asked(server_url, work, discovery_store):
    answer = httpx.get(server_url + f"/api/works/{work.id}/mat/candidates/estimate", timeout=30.0)

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["estimated_cost_usd"], body["tier"], body["available"], body["note"]) == ("0.002", "$", True, None)
    assert _mat_rows(discovery_store) == []


def test_on_a_keyless_server_the_estimate_says_why_and_asking_is_refused_before_anything_is_spent(
    server_url, work, discovery_store
):
    estimate = httpx.get(server_url + f"/api/works/{work.id}/mat/candidates/estimate", timeout=30.0).json()
    asked = _post(server_url, f"/api/works/{work.id}/mat/candidates")

    assert (estimate["available"], estimate["note"]) == (False, NO_VISION_MODEL)
    assert (asked.status_code, asked.json()["error"]) == (400, NO_VISION_MODEL)
    assert _mat_rows(discovery_store) == []


def test_an_unknown_work_is_not_found_on_both_routes(server_url):
    assert httpx.get(server_url + "/api/works/no-such-work/mat/candidates/estimate", timeout=30.0).status_code == 404
    assert _post(server_url, "/api/works/no-such-work/mat/candidates").status_code == 404


@_answering(_answered(THREE))
def test_the_mat_read_carries_the_estimate_route_s_answer(server_url, work, services):
    """The MCP twin of the estimate route is action='mat', so the two must agree."""
    from arrt.mcp.server import dispatch

    estimate = httpx.get(server_url + f"/api/works/{work.id}/mat/candidates/estimate", timeout=30.0).json()

    assert httpx.get(server_url + f"/api/works/{work.id}/mat", timeout=30.0).json()["candidates_estimate"] == estimate
    assert dispatch(services, "art_catalogue", {"action": "mat", "artwork_id": work.id})["candidates_estimate"] == estimate


@_answering(_answered(THREE), _answered(THREE))
def test_the_mcp_twin_answers_as_the_route_and_its_pick_records_the_same(server_url, work, services, service):
    from arrt.mcp.server import dispatch

    route = _post(server_url, f"/api/works/{work.id}/mat/candidates").json()
    twin = dispatch(services, "art_catalogue", {"action": "mat_candidates", "artwork_id": work.id})

    assert twin.pop("success") is True, twin
    offer_id = twin.pop("offer_id")
    assert offer_id != route.pop("offer_id")
    twin.pop("expires_at"), route.pop("expires_at")
    assert twin == route

    picked = dispatch(
        services, "art_catalogue", {"action": "set_mat_color", "artwork_id": work.id, "offer_id": offer_id, "index": 1}
    )

    assert picked["success"] is True, picked
    mat = service.current_mat_color(work.id)
    assert (mat.hex_rgb, mat.method, mat.reason, mat.model_id) == ("#3b2a22", MatMethod.VISION_MODEL, THREE[1]["reason"], MODEL)


@_answering(_answered(THREE))
def test_the_mcp_pick_with_only_an_offer_is_refused_and_never_asks_the_model(work, services, discovery_store):
    from arrt.mcp.server import dispatch

    payload = dispatch(services, "art_catalogue", {"action": "set_mat_color", "artwork_id": work.id, "offer_id": "x"})

    assert (payload["success"], payload["error"]) == (False, OFFER_NEEDS_BOTH)
    assert _mat_rows(discovery_store) == []


# -- the estimate's setting ---------------------------------------------------


def _settings_from(monkeypatch, art_root, **environment):
    from arrt.config import Settings

    monkeypatch.setattr("arrt.config.load_dotenv", lambda **_: False)
    monkeypatch.setenv("ART_ROOT", str(art_root))
    monkeypatch.delenv("MAT_CANDIDATES_ESTIMATE_USD", raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    return Settings.from_env()


def test_the_estimate_defaults_to_a_cents_bound(monkeypatch, tmp_path):
    from arrt.defaults import DEFAULT_MAT_CANDIDATES_ESTIMATE_USD

    settings = _settings_from(monkeypatch, tmp_path)

    assert settings.mat_candidates_estimate_usd == Decimal(DEFAULT_MAT_CANDIDATES_ESTIMATE_USD) == Decimal("0.002")


def test_the_estimate_is_read_from_its_variable_and_refused_by_name_when_it_is_not_money(monkeypatch, tmp_path):
    from arrt.config import ConfigError

    assert _settings_from(monkeypatch, tmp_path, MAT_CANDIDATES_ESTIMATE_USD="0.25").mat_candidates_estimate_usd == Decimal(
        "0.25"
    )
    with pytest.raises(ConfigError, match="MAT_CANDIDATES_ESTIMATE_USD"):
        _settings_from(monkeypatch, tmp_path, MAT_CANDIDATES_ESTIMATE_USD="two cents")


def test_the_configured_estimate_reaches_the_served_mat_control(monkeypatch, tmp_path):
    """Through the entry point, so the value the operator set is the one the Work page shows as a tier."""
    import arrt.__main__ as entry_point
    from arrt.art_root import MARKER_NAME

    art_root = tmp_path / "art"
    art_root.mkdir()
    (art_root / MARKER_NAME).write_text("marked for the test", encoding="utf-8")
    settings = _settings_from(monkeypatch, art_root, MAT_CANDIDATES_ESTIMATE_USD="0.25")
    monkeypatch.setattr(type(settings), "from_env", classmethod(lambda cls: settings))
    shown: list = []

    def capture(services, **kwargs):
        # Asked while the process is up: the catalogue closes when `main` returns.
        work = services.catalogue.add_artwork(title="Nighthawks")
        shown.append(services.preparation.mat_candidates_estimate(work.id))
        return object()

    monkeypatch.setattr(entry_point, "create_app", capture)
    monkeypatch.setattr(entry_point.uvicorn, "run", lambda app, **kwargs: None)

    entry_point.main()

    [estimate] = shown
    assert (estimate.cost_usd, estimate.tier.value) == (Decimal("0.25"), "$$")
