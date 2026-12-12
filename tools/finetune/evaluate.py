"""Asks a checkpoint the SQF question about the hand-labelled set and the generated test split, in process on GPU."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from finetune import handset, metrics, question
from finetune.generate import iter_pairs, read_jsonl
from finetune.scenario import Label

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


def ask(
    agent, state: str, reverse: bool = False
) -> tuple[Label, dict[str, float], float]:
    """The choice, probabilities and confidence the service would return for `state`."""
    a = agent.predict(state, question.service_questions(reverse))["answers"][
        question.QUESTION_ID
    ]
    return Label(a["choice"]), a["probabilities"], a["confidence"]


def answer(agent, id: str, note: str, state: str, expected: Label) -> metrics.Answer:
    choice, probabilities, confidence = ask(agent, state)
    reversed_choice, _, _ = ask(agent, state, reverse=True)
    return metrics.Answer(
        id, note, state, expected, choice, probabilities, confidence, reversed_choice
    )


def hand_set(agent) -> dict:
    answers = [
        answer(agent, c.id, c.note, c.scenario.render(), c.label) for c in handset.CASES
    ]
    return metrics.score(answers, [(p.a, p.b, p.fact) for p in handset.PAIRS])


def generated_set(agent, path: Path, limit: int | None) -> dict:
    examples = read_jsonl(path)[:limit]
    answers = [
        answer(agent, ex.id, ex.reason.value, ex.state, ex.label) for ex in examples
    ]
    return metrics.score(
        answers, [(a.id, b.id, a.fact) for a, b in iter_pairs(examples)]
    )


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
    sets = {"hand-labelled": hand_set(agent)}
    if args.data.exists():
        sets[f"generated ({args.data.name})"] = generated_set(
            agent, args.data, args.limit
        )
    else:
        print(
            f"{args.data} not found: scoring the hand-labelled set only (run `generate` first)"
        )

    out = args.out / name
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "name": name,
        "checkpoint": str(args.checkpoint),
        "device": str(agent.device),
        "sets": sets,
    }
    (out / "report.json").write_text(
        json.dumps(report, indent=1) + "\n", encoding="utf-8"
    )
    text = metrics.report_markdown(name, str(args.checkpoint), sets)
    (out / "report.md").write_text(text + "\n", encoding="utf-8")
    print(text.split("\nConfusion")[0])
    for title, m in sets.items():
        print(f"{title}: {m['correct']}/{m['n']} ({100 * m['accuracy']:.1f}%)")
    print(f"Full report: {out / 'report.md'}")
    return 0
