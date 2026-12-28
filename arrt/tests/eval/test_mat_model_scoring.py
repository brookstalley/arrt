"""How `tools/mat_models.py` scores a vision model's mats, on hand-built masters and recorded answers.

Free: the model's answers come from a transport that is a function, so nothing
reaches a provider. The pairing is the real one, over a catalogue the server's
own store built, so the tool fails here rather than at the operator's terminal
when `mat_masters.py` changes what its pairing returns.
"""

import functools
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fakes import open_catalogue
from PIL import Image

from arrt.config import CATALOGUE_FILENAME, DEFAULT_MAT_IMAGE_MAX_EDGE
from arrt.library.acquisition.mat import MatChoice, MatEngine
from arrt.library.discovery.openrouter import OpenRouterClient
from arrt.persistence.records import (
    AcquisitionMethod,
    Artwork,
    MatMethod,
    Original,
    RightsStatus,
    Source,
    SourceClass,
)
from arrt.persistence.sqlite import SqliteCatalogue

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import mat_models  # tools/ is not a package; the path is inserted above
from eval_spend import Ledger

MOMENT = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
DARK = (20, 20, 40)
LIGHT = (235, 232, 220)


def master(path: Path, colour: tuple[int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), colour).save(path, format="JPEG", quality=95)
    return path


def choice(hex_rgb: str, method: MatMethod = MatMethod.VISION_MODEL, cost: str = "0.0001") -> MatChoice:
    return MatChoice(hex_rgb=hex_rgb, method=method, reason="r", model_id="m", cost_usd=Decimal(cost))


# -- the bar --------------------------------------------------------------------


def test_a_light_mat_on_a_dark_work_is_lighter_than_the_work(tmp_path):
    work = master(tmp_path / "dark.jpg", DARK)

    judged = mat_models.judge("m", 1, ("Night", work, "#202030"), choice("#d8d0c0"))

    assert judged.answered
    assert judged.lighter_than_the_work
    assert judged.lighter_than_the_human
    assert judged.over_the_requirement


def test_a_dark_mat_on_a_light_work_is_not_lighter_than_the_work(tmp_path):
    work = master(tmp_path / "light.jpg", LIGHT)

    judged = mat_models.judge("m", 1, ("Day", work, "#404040"), choice("#2a2a3a"))

    assert judged.answered
    assert not judged.lighter_than_the_work
    assert not judged.lighter_than_the_human
    assert not judged.over_the_requirement


def test_a_fallback_colour_is_not_the_models_answer_and_counts_against_no_bar(tmp_path):
    work = master(tmp_path / "dark.jpg", DARK)

    judged = mat_models.judge("m", 1, ("Night", work, "#202030"), choice("#d8d0c0", MatMethod.DOMINANT_COLOR_FALLBACK))

    assert not judged.answered
    assert not judged.lighter_than_the_work


def test_a_works_lightness_is_its_median_pixel_so_a_highlight_does_not_lift_it(tmp_path):
    path = tmp_path / "highlight.png"
    image = Image.new("RGB", (64, 64), DARK)
    image.paste((255, 255, 255), (0, 0, 64, 20))
    image.save(path)

    assert mat_models.work_lightness(path) < 15


# -- a run, through the product's engine ----------------------------------------


def answering(hex_rgb: str, calls: list[dict], cost: str = "0.00006"):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        content = json.dumps({"hex_rgb": hex_rgb, "lab_l": 25, "lab_a": 0, "lab_b": -10, "reason": "Recedes."})
        body = {
            "model": "some/vision",
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 600, "completion_tokens": 160, "cost": cost},
        }
        return httpx.Response(200, text=json.dumps(body))

    return httpx.Client(transport=httpx.MockTransport(handler))


def engine(http: httpx.Client) -> MatEngine:
    client = OpenRouterClient("key", model="qwen/qwen3.7-flash", max_output_tokens=8000, client=http)
    return MatEngine(client, image_max_edge=DEFAULT_MAT_IMAGE_MAX_EDGE)


def test_each_master_goes_to_the_engine_once_a_round_and_its_cost_is_counted(tmp_path):
    calls: list[dict] = []
    paired = [("Night", master(tmp_path / "a.jpg", DARK), "#202030"), ("Day", master(tmp_path / "b.jpg", LIGHT), "#404040")]
    ledger = Ledger(authorised_usd=Decimal(1))

    judged, stopped = mat_models.measure([engine(answering("#3a3a50", calls))], paired, rounds=2, ledger=ledger, say=print)

    assert stopped is None
    assert len(calls) == 4
    assert calls[0]["model"] == "qwen/qwen3.7-flash"
    assert [entry.answered for entry in judged] == [True] * 4
    assert ledger.spent_usd == Decimal("0.00024")


def test_a_call_that_never_said_its_cost_is_counted_at_a_calls_bound(tmp_path):
    """A call sent and not costed may have been billed, so the ledger must not read it as free."""
    unreadable = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="not an answer")))
    paired = [("Night", master(tmp_path / "a.jpg", DARK), "#202030")]
    ledger = Ledger(authorised_usd=Decimal(1))

    judged, _ = mat_models.measure([engine(unreadable)], paired, rounds=1, ledger=ledger, say=print)

    (entry,) = judged
    assert not entry.answered
    assert entry.cost_usd == Decimal(0)
    assert entry.unknown_cost_calls >= 1
    call_bound = mat_models.choice_bound_usd("qwen/qwen3.7-flash") / mat_models.CALLS_PER_CHOICE
    assert ledger.spent_usd == entry.unknown_cost_calls * call_bound > 0


def test_a_run_cut_short_has_already_recorded_each_choice_it_paid_for(tmp_path):
    """The record is written a choice at a time: an interrupted run keeps the answers it had."""
    calls: list[dict] = []
    answers = answering("#3a3a50", calls)

    class Interrupted(MatEngine):
        def choose(self, image_path):
            if len(calls) == 2:
                raise KeyboardInterrupt
            return super().choose(image_path)

    client = OpenRouterClient("key", model="qwen/qwen3.7-flash", max_output_tokens=8000, client=answers)
    paired = [("Night", master(tmp_path / "a.jpg", DARK), "#202030"), ("Day", master(tmp_path / "b.jpg", LIGHT), "#404040")]
    record = tmp_path / "choices.jsonl"

    with pytest.raises(KeyboardInterrupt):
        mat_models.measure(
            [Interrupted(client, image_max_edge=DEFAULT_MAT_IMAGE_MAX_EDGE)],
            paired,
            rounds=2,
            ledger=Ledger(authorised_usd=Decimal(1)),
            say=print,
            keep=functools.partial(mat_models.append_record, record),
        )

    kept = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]
    assert [(line["title"], line["round"], line["cost_usd"]) for line in kept] == [("Night", 1, "0.00006"), ("Day", 1, "0.00006")]


def test_a_run_sends_nothing_once_the_next_choice_could_pass_the_amount_authorised(tmp_path):
    calls: list[dict] = []
    paired = [("Night", master(tmp_path / "a.jpg", DARK), "#202030")]
    bound = mat_models.choice_bound_usd("qwen/qwen3.7-flash")
    # Room for one choice's bound and half of what one call really costs: the
    # first is sent, and after it the next bound no longer fits.
    ledger = Ledger(authorised_usd=bound + Decimal("0.00003"))

    judged, stopped = mat_models.measure([engine(answering("#3a3a50", calls))], paired, rounds=3, ledger=ledger, say=print)

    assert len(calls) == 1
    assert len(judged) == 1
    assert stopped is not None
    assert "round 2" in stopped


def test_the_tool_refuses_to_start_without_the_switch_and_says_the_bound(tmp_path, monkeypatch, capsys):
    art_root, corpus = library(tmp_path)
    monkeypatch.delenv("ART_EVAL_SPEND_USD", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "key")
    monkeypatch.setattr(sys, "argv", ["mat_models.py", str(corpus), "--art-root", str(art_root)])

    def sent(*_, **__):
        raise AssertionError("a call was sent without the switch")

    monkeypatch.setattr(OpenRouterClient, "complete", sent)

    assert mat_models.main() == 2
    said = capsys.readouterr().out
    assert "1 works paired; 1 with no master on disk, 1 with no hand-tuned mat" in said
    assert "may spend up to $" in said
    assert "Nothing was sent" in said


# -- the pairing is mat_masters' ------------------------------------------------


def library(tmp_path: Path) -> tuple[Path, Path]:
    """Three works by the server's own store: one paired, one with no master on disk, one with no 2024 mat."""
    art_root = tmp_path / "art"
    art_root.mkdir()
    master(art_root / "raw/night.jpg", DARK)
    master(art_root / "raw/newer.jpg", LIGHT)
    works = {"Night": "raw/night.jpg", "Added Since 2024": "raw/newer.jpg", "Lost Master": "raw/lost.jpg"}
    catalogue = SqliteCatalogue(open_catalogue(art_root / CATALOGUE_FILENAME))
    try:
        for index, (title, relative_path) in enumerate(works.items()):
            catalogue.add_artwork(Artwork(id=f"w{index}", title=title, created_at=MOMENT))
            catalogue.add_source(
                Source(
                    id=f"s{index}",
                    artwork_id=f"w{index}",
                    url=f"https://museum.example/{index}",
                    provider="artic",
                    source_class=SourceClass.INSTITUTIONAL,
                    acquisition_method=AcquisitionMethod.DEZOOMIFY,
                    rights_status=RightsStatus.PUBLIC_DOMAIN,
                )
            )
            catalogue.add_original(
                Original(
                    id=f"o{index}",
                    artwork_id=f"w{index}",
                    source_id=f"s{index}",
                    relative_path=relative_path,
                    width=64,
                    height=48,
                    byte_size=1024,
                    content_hash=f"sha256:{index}",
                )
            )
    finally:
        catalogue.close()
    records = [
        {
            "url": f"https://www.artic.edu/artworks/{index}",
            "raw_file": f"{index}.jpg",
            "metadata": {"title": title, "artist": "Ellsworth Kelly"},
            "mat_hexrgb": mat,
        }
        for index, (title, mat) in enumerate({"Night": "#202030", "Lost Master": "#303030"}.items())
    ]
    corpus = tmp_path / "all.json"
    corpus.write_text(json.dumps({"art": records}), encoding="utf-8")
    return art_root, corpus


def test_the_tool_pairs_works_through_mat_masters_and_counts_what_did_not_pair(tmp_path):
    art_root, corpus = library(tmp_path)

    paired, no_master, no_hand_tuned = mat_models.pairs(art_root, corpus)

    assert paired == [("Night", art_root / "raw/night.jpg", "#202030")]
    assert (no_master, no_hand_tuned) == (1, 1)
