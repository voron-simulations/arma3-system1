"""Asks a checkpoint the SQF question about the hand-labelled set and the generated test split, in process on GPU:
with every shipped option offered, as the game asks, and with only the legacy options, as a regression check."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from finetune import checkpoint, handset, metrics, question
from finetune.generate import iter_pairs, read_jsonl
from finetune.question import LEGACY, SHIPPED, OptionSet

BASE_CHECKPOINT = Path("/opt/model")
# The Laya service widens the checkpoint's window to this before answering; mirrored so answers match it exactly.
SERVICE_MAX_LEN = 4096


def load_agent(checkpoint: Path, device: str):
    import laya
    import torch

    # laya.load falls back to CPU silently; an evaluation meant for the GPU should fail instead.
    if device.startswith("cuda") and not torch.cuda.is_available():
        raise SystemExit(
            "CUDA is not available: run through tools/finetune/run.sh, which passes --gpus all"
        )
    agent = laya.load(str(checkpoint), device=device)
    agent.cfg["max_len"] = SERVICE_MAX_LEN
    return agent


# Report sections: the set the game asks with first, then the regression check.
OPTION_SETS = {"shipped options": SHIPPED, "legacy options": LEGACY}


def ask(
    agent, state: str, options: OptionSet = SHIPPED, reverse: bool = False
) -> tuple[str, dict[str, float], float]:
    """The choice, probabilities and confidence the service would return for `state`."""
    a = agent.predict(state, question.service_questions(options, reverse))["answers"][
        question.QUESTION_ID
    ]
    if a["choice"] not in options.names:
        raise ValueError(f"the model chose {a['choice']!r}, not among {options.key}")
    return a["choice"], a["probabilities"], a["confidence"]


def answer(
    agent, id: str, note: str, state: str, expected: str, options: OptionSet
) -> metrics.Answer:
    choice, probabilities, confidence = ask(agent, state, options)
    reversed_choice, _, _ = ask(agent, state, options, reverse=True)
    return metrics.Answer(
        id, note, state, expected, choice, probabilities, confidence, reversed_choice
    )


def _pairs(pairs: list[tuple[str, str, str]], ids: set[str]) -> list[tuple[str, str, str]]:
    """Pairs with both members scored and labelled differently: a pair whose members agree with an option taken
    away no longer tests its fact."""
    return [p for p in pairs if p[0] in ids and p[1] in ids]


def hand_set(agent, options: OptionSet = SHIPPED) -> dict:
    labelled = [(c, c.label_for(options)) for c in handset.CASES]
    answers = [
        answer(agent, c.id, c.note, c.scenario.render(), label, options)
        for c, label in labelled
        if label is not None
    ]
    expected = {a.id: a.expected for a in answers}
    pairs = [
        p
        for p in _pairs([(p.a, p.b, p.fact) for p in handset.PAIRS], set(expected))
        if expected[p[0]] != expected[p[1]]
    ]
    return metrics.score(answers, pairs, options.names)


def generated_set(
    agent, path: Path, limit: int | None, options: OptionSet = SHIPPED
) -> dict:
    examples = read_jsonl(path)[:limit]
    labelled = [(ex, ex.label_for(options)) for ex in examples]
    answers = [
        answer(agent, ex.id, ex.reason.value, ex.state, label, options)
        for ex, label in labelled
        if label is not None
    ]
    expected = {a.id: a.expected for a in answers}
    pairs = [
        p
        for p in _pairs([(a.id, b.id, a.fact) for a, b in iter_pairs(examples)], set(expected))
        if expected[p[0]] != expected[p[1]]
    ]
    return metrics.score(answers, pairs, options.names)


def held_out(path: Path) -> tuple[str, ...]:
    """The options a fine-tuned checkpoint never saw in training, from its config; none for the base."""
    cfg = json.loads((path / checkpoint.CONFIG).read_text(encoding="utf-8"))
    return tuple(cfg.get("training", {}).get("fine_tune", {}).get("hold_out", ()))


def default_name(checkpoint: Path) -> str:
    return "base" if checkpoint == BASE_CHECKPOINT else checkpoint.name


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="finetune eval", description=__doc__.splitlines()[0]
    )
    ap.add_argument(
        "--checkpoint",
        type=Path,
        default=BASE_CHECKPOINT,
        help="Laya checkpoint directory",
    )
    ap.add_argument(
        "--name",
        help="report name (default: base for /opt/model, else the directory name)",
    )
    ap.add_argument(
        "--data",
        type=Path,
        default=Path("target/finetune/data/test.jsonl"),
        help="generated split to score",
    )
    ap.add_argument(
        "--limit", type=int, help="score only the first N generated examples"
    )
    ap.add_argument("--device", default="cuda")
    ap.add_argument(
        "--out",
        type=Path,
        default=Path("target/finetune/eval"),
        help="reports go to <out>/<name>/",
    )
    args = ap.parse_args(argv)
    name = args.name or default_name(args.checkpoint)

    agent = load_agent(args.checkpoint, args.device)
    if not args.data.exists():
        print(
            f"{args.data} not found: scoring the hand-labelled set only (run `generate` first)"
        )
    sets = {}
    for title, options in OPTION_SETS.items():
        sets[f"hand-labelled, {title}"] = hand_set(agent, options)
        if args.data.exists():
            sets[f"generated ({args.data.name}), {title}"] = generated_set(
                agent, args.data, args.limit, options
            )
    hold_out = held_out(args.checkpoint)

    out = args.out / name
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "name": name,
        "checkpoint": str(args.checkpoint),
        "device": str(agent.device),
        "hold_out": list(hold_out),
        "sets": sets,
    }
    (out / "report.json").write_text(
        json.dumps(report, indent=1) + "\n", encoding="utf-8"
    )
    text = metrics.report_markdown(name, str(args.checkpoint), sets, hold_out)
    (out / "report.md").write_text(text + "\n", encoding="utf-8")
    print(text.split("\nConfusion")[0])
    for title, m in sets.items():
        print(f"{title}: {m['correct']}/{m['n']} ({100 * m['accuracy']:.1f}%)")
    print(f"Full report: {out / 'report.md'}")
    return 0
