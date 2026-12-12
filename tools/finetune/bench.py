"""Benchmarks a checkpoint on GPU: single-decision latency, as the service answers one group's question, and
training throughput over a fixed number of steps."""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import torch

from finetune import handset, question, train
from finetune.evaluate import BASE_CHECKPOINT, default_name, load_agent


def _percentile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(q * (len(xs) - 1)))]


def latency(agent, requests: int, warmup: int) -> dict:
    states = [c.scenario.render() for c in handset.CASES]
    questions = question.service_questions()
    # The first calls pay for CUDA kernel selection and allocator growth, which a running service has behind it.
    for i in range(warmup):
        agent.predict(states[i % len(states)], questions)
    times = []
    for i in range(requests):
        t = time.perf_counter()
        # predict returns host numbers, so the GPU work is finished when it returns.
        agent.predict(states[i % len(states)], questions)
        times.append(1000 * (time.perf_counter() - t))
    return {
        "requests": requests,
        "p50_ms": round(_percentile(times, 0.5), 3),
        "p95_ms": round(_percentile(times, 0.95), 3),
        "mean_ms": round(statistics.fmean(times), 3),
    }


def throughput(agent, steps: int, warmup: int, batch_size: int, base: Path) -> dict:
    mcfg = json.loads((base / "rl_agent_config.json").read_text(encoding="utf-8"))
    model, device = agent.model, agent.device
    cases = handset.CASES
    order = list(range(len(question.SHIPPED.names)))
    items = [
        train.build_item(
            agent.tok,
            mcfg,
            cases[i % len(cases)].scenario.render(),
            cases[i % len(cases)].label,
            question.SHIPPED,
            order,
        )
        for i in range(batch_size)
    ]
    batch = next(train.batches(items, batch_size, agent.tok.pad_token_id))
    optimizer = torch.optim.AdamW(train.param_groups(model, 1e-5, 5e-5, 0.01))
    model.train()

    def step() -> None:
        loss, _ = train.forward_loss(model, batch, device)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()

    for _ in range(warmup):
        step()
    torch.cuda.synchronize()
    t = time.perf_counter()
    for _ in range(steps):
        step()
    torch.cuda.synchronize()
    seconds = time.perf_counter() - t
    model.eval()
    return {
        "steps": steps,
        "batch_size": batch_size,
        "tokens_per_example": round(
            sum(len(it["ids"]) for it in items) / len(items), 1
        ),
        "examples_per_s": round(steps * batch_size / seconds, 1),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="finetune bench", description=__doc__.splitlines()[0]
    )
    ap.add_argument("--checkpoint", type=Path, default=BASE_CHECKPOINT)
    ap.add_argument(
        "--name",
        help="result name (default: base for /opt/model, else the directory name)",
    )
    ap.add_argument("--requests", type=int, default=300)
    ap.add_argument("--steps", type=int, default=30)
    ap.add_argument("--warmup", type=int, default=5)
    ap.add_argument("--batch-size", type=int, default=train.TrainConfig.batch_size)
    ap.add_argument("--out", type=Path, default=Path("target/finetune/bench"))
    args = ap.parse_args(argv)
    name = args.name or default_name(args.checkpoint)

    agent = load_agent(args.checkpoint, "cuda")
    result = {
        "name": name,
        "checkpoint": str(args.checkpoint),
        "gpu": torch.cuda.get_device_name(agent.device),
        "torch": torch.__version__,
        "latency": latency(agent, args.requests, 4 * args.warmup),
        # Last: it updates the in-memory weights, which the latency run must not see.
        "train": throughput(
            agent, args.steps, args.warmup, args.batch_size, args.checkpoint
        ),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{name}.json").write_text(
        json.dumps(result, indent=1) + "\n", encoding="utf-8"
    )
    lat, tr = result["latency"], result["train"]
    text = "\n".join(
        [
            f"# Benchmark: {name}",
            "",
            f"`{result['checkpoint']}` on {result['gpu']}, torch {result['torch']}.",
            "",
            "| Measure | Value |",
            "| --- | --- |",
            f"| Decision latency p50 / p95 / mean, batch 1 | {lat['p50_ms']} / {lat['p95_ms']} / {lat['mean_ms']} ms |",
            f"| Training throughput, batch {tr['batch_size']}, {tr['steps']} steps | {tr['examples_per_s']} examples/s |",
            "",
        ]
    )
    (args.out / f"{name}.md").write_text(text, encoding="utf-8")
    print(text)
    return 0
