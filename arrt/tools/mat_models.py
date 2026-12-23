"""Send the operator's masters to the mat engine with a chosen vision model, and score what it chose.

The mat model was chosen on 2026-08-03 from ten corpus images
(`openrouter-api-findings.md` § The vision call). This re-measures it, and the
candidates, on the corpus's own inputs: each master the catalogue holds that
`all.json` gives a hand-tuned mat for, paired as `mat_masters.py` pairs them, is
sent through the product's own `MatEngine` (its prompt, its schema, its floor
and its one retry) with the model named. The bar, in order:

1. a usable answer every time: the colour is the model's, not the fallback's;
2. never a mat lighter than the work, which glares on an emissive panel;
3. then cost.

**It spends, so it refuses to start unless told how much it may.** It prints the
run's bound before its first call and sends nothing unless `ART_EVAL_SPEND_USD`
names the most it may spend; a call is sent only while the spend so far plus that
call's bound stays within the amount (`tools/eval_spend.py`). It needs
`OPENROUTER_API_KEY` and the masters, which are on the operator's machine.
It writes nothing under `ART_ROOT` and no catalogue row:

    cd arrt
    ART_EVAL_SPEND_USD=1 uv run python tools/mat_models.py ../all.json \\
        --model qwen/qwen3.7-flash --model google/gemini-3.8-flash --rounds 2

`--record FILE` appends one JSON line per choice, which the artifact's table is
built from.
"""

import argparse
import functools
import json
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Final

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from eval_spend import SPEND_SWITCH, Ledger, NotAuthorised, authorise, price_of
from mat_masters import _pairs

from arrt.config import DEFAULT_MAT_IMAGE_MAX_EDGE, DEFAULT_MAT_MAX_OUTPUT_TOKENS, DEFAULT_MAT_MODEL
from arrt.library.acquisition.color import parse_hex, rgb_to_lab
from arrt.library.acquisition.mat import REQUIREMENT_MAX_LIGHTNESS, MatChoice, MatEngine
from arrt.library.discovery.openrouter import OpenRouterClient
from arrt.persistence.records import MatMethod

#: The calls one choice may make: the engine asks once more after an answer below the floor.
CALLS_PER_CHOICE: Final[int] = 2

#: What one mat call may read, in tokens: the prompt and a 768-pixel JPEG, which
#: bills in the low hundreds (`openrouter-api-findings.md` § The vision call),
#: with room. The output is the reservation the engine sends, a physical bound.
CALL_INPUT_TOKENS: Final[int] = 2_000

#: The edge a work is shrunk to before its lightness is read: enough pixels for a
#: median, few enough that forty masters read in seconds.
_LIGHTNESS_EDGE: Final[int] = 64

#: One work as the pairing gives it: its title, its master on disk, and the 2024 colour.
Pair = tuple[str, Path, str]


def pairs(art_root: Path, corpus: Path) -> tuple[list[Pair], int, int]:
    """The paired works, and how many had no master on disk and how many no hand-tuned mat.

    `mat_masters._pairs` is the one pairing, so both tools measure the same works.
    """
    paired, no_master, no_hand_tuned = _pairs(art_root, corpus)
    return paired, len(no_master), len(no_hand_tuned)


def choice_bound_usd(model: str) -> Decimal:
    """The most one choice on `model` may cost: both calls, at the bound input and the full reservation."""
    price = price_of(model)
    return CALLS_PER_CHOICE * price.call_usd(input_tokens=CALL_INPUT_TOKENS, output_tokens=DEFAULT_MAT_MAX_OUTPUT_TOKENS)


def counted_usd(model: str, choice: MatChoice) -> Decimal:
    """What the ledger counts for a choice: its cost, and a call's whole bound for each call that never said its cost.

    A call sent and not costed may have been billed, so counting it as free
    would let the run pass the amount authorised.
    """
    call_bound = choice_bound_usd(model) / CALLS_PER_CHOICE
    return choice.cost_usd + choice.unknown_cost_calls * call_bound


def run_bound_usd(models: Sequence[str], works: int, rounds: int) -> Decimal:
    return sum((choice_bound_usd(model) * works * rounds for model in models), Decimal(0))


def work_lightness(path: Path) -> float:
    """The work's own lightness: the median L* of its pixels, read small.

    The median rather than the mean colour, so a few bright highlights do not
    make a dark work read as light.
    """
    with Image.open(path) as image:
        image.draft("RGB", (_LIGHTNESS_EDGE, _LIGHTNESS_EDGE))
        frame = (ImageOps.exif_transpose(image) or image).convert("RGB")
        frame.thumbnail((_LIGHTNESS_EDGE, _LIGHTNESS_EDGE))
        pixels = list(frame.get_flattened_data())
    return median(rgb_to_lab(pixel).l for pixel in pixels)


@dataclass(frozen=True, slots=True)
class Judged:
    """One choice, against the bar."""

    model: str
    round: int
    title: str
    hex_rgb: str
    #: The colour is the model's: it answered, usably, above the floor (on the first or the second ask).
    answered: bool
    mat_l: float
    work_l: float
    human_l: float
    cost_usd: Decimal
    unknown_cost_calls: int
    fallback_detail: str | None

    @property
    def lighter_than_the_work(self) -> bool:
        """The failure the bar names. Only a model's colour can commit it; a fallback is the engine's."""
        return self.answered and self.mat_l > self.work_l

    @property
    def lighter_than_the_human(self) -> bool:
        return self.answered and self.mat_l > self.human_l

    @property
    def over_the_requirement(self) -> bool:
        return self.answered and self.mat_l > REQUIREMENT_MAX_LIGHTNESS


def judge(model: str, round_: int, pair: Pair, choice: MatChoice) -> Judged:
    title, path, human_hex = pair
    return Judged(
        model=model,
        round=round_,
        title=title,
        hex_rgb=choice.hex_rgb,
        answered=choice.method == MatMethod.VISION_MODEL,
        mat_l=rgb_to_lab(parse_hex(choice.hex_rgb)).l,
        work_l=work_lightness(path),
        human_l=rgb_to_lab(parse_hex(human_hex)).l,
        cost_usd=choice.cost_usd,
        unknown_cost_calls=choice.unknown_cost_calls,
        fallback_detail=choice.fallback_detail,
    )


def measure(
    engines: Sequence[MatEngine],
    paired: Sequence[Pair],
    *,
    rounds: int,
    ledger: Ledger,
    say: Callable[[str], None],
    keep: Callable[[Judged], None] | None = None,
) -> tuple[list[Judged], str | None]:
    """Every choice, each model in turn, round by round; and why the run stopped early, if it did.

    `keep` is handed each choice as it is made, so a run that is interrupted has
    recorded what it had already paid for.
    """
    judged: list[Judged] = []
    for engine in engines:
        model = engine.model_id or ""
        bound = choice_bound_usd(model)
        for round_ in range(1, rounds + 1):
            for pair in paired:
                if (refusal := ledger.refusal(bound)) is not None:
                    return judged, f"stopped before {model}, round {round_}, {pair[0]!r}: {refusal}"
                choice = engine.choose(pair[1])
                ledger.add(counted_usd(model, choice))
                judged.append(judge(model, round_, pair, choice))
                if keep is not None:
                    keep(judged[-1])
        say(f"  {model}: {sum(1 for entry in judged if entry.model == model)} choices")
    return judged, None


def append_record(path: Path, entry: Judged) -> None:
    """One JSON line for one choice, written and closed at once: a paid answer is kept the moment it is had."""
    line = {**asdict(entry), "cost_usd": str(entry.cost_usd), "lighter_than_the_work": entry.lighter_than_the_work}
    with path.open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(line, ensure_ascii=False) + "\n")


def report(judged: Sequence[Judged], say: Callable[[str], None]) -> None:
    """Per model: answered, lighter than the work, lighter than the human, over the bar, and cost."""
    for model in dict.fromkeys(entry.model for entry in judged):
        mine = [entry for entry in judged if entry.model == model]
        total = len(mine)
        answered = sum(1 for entry in mine if entry.answered)
        cost = sum((entry.cost_usd for entry in mine), Decimal(0))
        unknown = sum(entry.unknown_cost_calls for entry in mine)
        say(f"\n{model}: {total} choices")
        say(f"  the model's own colour ................... {answered:3d} / {total}")
        say(f"  lighter than the work .................... {sum(e.lighter_than_the_work for e in mine):3d} / {answered}")
        say(f"  lighter than the 2024 mat ................ {sum(e.lighter_than_the_human for e in mine):3d} / {answered}")
        bar = f"{REQUIREMENT_MAX_LIGHTNESS:.0f}"
        say(f"  over REQUIREMENT_MAX_LIGHTNESS = {bar} ....... {sum(e.over_the_requirement for e in mine):3d} / {answered}")
        say(f"  cost ..................................... ${cost:.6f}" + (f" and {unknown} uncosted" if unknown else ""))
        for entry in mine:
            if entry.lighter_than_the_work:
                say(f"    LIGHTER  {entry.title[:40]:40s} work L*{entry.work_l:5.1f} -> {entry.hex_rgb} L*{entry.mat_l:5.1f}")
            elif not entry.answered:
                say(f"    FELL BACK  {entry.title[:40]:40s} {entry.fallback_detail or ''}"[:160])


def _say(line: str) -> None:
    """The report, which is this tool's output."""
    print(line, flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("corpus", type=Path, help="Path to all.json, the 2024 index holding the hand-tuned mats.")
    parser.add_argument(
        "--art-root", type=Path, default=None, help="Where the masters and the catalogue live. Defaults to $ART_ROOT."
    )
    parser.add_argument(
        "--model", action="append", default=None, help=f"A vision model to measure; repeat for more. Default {DEFAULT_MAT_MODEL}."
    )
    parser.add_argument("--rounds", type=int, default=2, help="How many times each master is sent to each model.")
    parser.add_argument("--record", type=Path, default=None, help="Append one JSON line per choice to this file.")
    arguments = parser.parse_args()

    art_root = arguments.art_root or (Path(os.environ["ART_ROOT"]) if os.environ.get("ART_ROOT") else None)
    if art_root is None:
        parser.error("ART_ROOT is not set and --art-root was not given; this tool needs the operator's masters.")
    if arguments.rounds < 1:
        parser.error("--rounds must be at least 1.")
    models: list[str] = arguments.model or [DEFAULT_MAT_MODEL]

    paired, no_master, no_hand_tuned = pairs(art_root, arguments.corpus)
    _say(f"{len(paired)} works paired; {no_master} with no master on disk, {no_hand_tuned} with no hand-tuned mat")
    if not paired:
        _say("Nothing to measure, and nothing was sent.")
        return 1
    try:
        bound = run_bound_usd(models, len(paired), arguments.rounds)
        _say(f"{len(models)} model(s) x {len(paired)} works x {arguments.rounds} round(s): up to ${bound:.4f}")
        ledger = authorise(bound, os.environ)
    except NotAuthorised as exc:
        _say(str(exc))
        return 2
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        _say("OPENROUTER_API_KEY is unset, so no model can be asked; nothing was sent.")
        return 2

    _say(f"authorised by {SPEND_SWITCH}: ${ledger.authorised_usd}")
    engines = [
        MatEngine(
            OpenRouterClient(api_key, model=model, max_output_tokens=DEFAULT_MAT_MAX_OUTPUT_TOKENS),
            image_max_edge=DEFAULT_MAT_IMAGE_MAX_EDGE,
        )
        for model in models
    ]
    keep = None if arguments.record is None else functools.partial(append_record, arguments.record)
    judged, stopped = measure(engines, paired, rounds=arguments.rounds, ledger=ledger, say=_say, keep=keep)
    report(judged, _say)
    _say(f"\nspent ${ledger.spent_usd:.6f} of ${ledger.authorised_usd}")
    if stopped:
        _say(f"\nThe run ended early: {stopped}")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
