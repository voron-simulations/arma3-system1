"""Fine-tunes a Laya checkpoint on the generated train split: cross-entropy over the option logits, the SQF question
asked with a varied set of options in a random order and wording per example (finetune.augment). The best epoch by
validation accuracy is kept, and only if it beats the base checkpoint.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from laya.common import QTYPES, build_sequence, collate_items

from finetune import augment, checkpoint, question
from finetune.evaluate import BASE_CHECKPOINT, load_agent
from finetune.generate import Example, read_jsonl
from finetune.question import Descriptions, OptionSet


@dataclass(frozen=True)
class TrainConfig:
    name: str
    base: Path = BASE_CHECKPOINT
    data: Path = Path("target/finetune/data")
    out: Path = Path("target/finetune/checkpoints")
    logs: Path = Path("target/finetune/logs")
    epochs: int = 3
    batch_size: int = 32
    # The pretrained encoder needs only a nudge; the small head adapts faster at a higher rate.
    lr_encoder: float = 1e-5
    lr_head: float = 5e-5
    weight_decay: float = 0.01
    warmup: float = 0.06
    grad_clip: float = 1.0
    seed: int = 0
    limit: int | None = None
    log_every: int = 20
    full_set_share: float = augment.FULL_SET_SHARE
    bare_share: float = augment.BARE_SHARE
    hold_out: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.epochs < 1 or self.batch_size < 1:
            raise ValueError("epochs and batch_size must be positive")
        if not 0 <= self.warmup < 1:
            raise ValueError("warmup is a fraction of the steps, in [0, 1)")
        self.augment  # validates the shares and the held-out options

    @property
    def augment(self) -> augment.Augment:
        return augment.Augment(self.full_set_share, self.bare_share, self.hold_out)


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def build_item(
    tok,
    cfg: dict,
    state: str,
    label: str,
    options: OptionSet,
    order: list[int] | tuple[int, ...],
    descriptions: Descriptions = Descriptions.SHIPPED,
) -> dict:
    """One training item with `options` laid out in `order`, its label pointing at the true option's marker."""
    ids, markers = build_sequence(
        tok,
        state,
        question.internal_question(options, descriptions),
        cfg.get("max_len", 512),
        cfg.get("head_max_len", 192),
        option_order=list(order),
    )
    if len(markers) != len(options.names):
        raise ValueError(
            "the question's options do not fit the checkpoint's head window"
        )
    return {
        "ids": ids,
        "markers": markers,
        "qtype": QTYPES["choice"],
        "label": question.marker_index(order, options.index(label)),
        "name": label,
    }


def batches(items: list[dict], size: int, pad_id: int):
    for i in range(0, len(items), size):
        yield collate_items([items[i : i + size]], pad_id)


def forward_loss(model, batch: dict, device) -> tuple[torch.Tensor, torch.Tensor]:
    """Cross-entropy over the option logits; padding options are already masked to -1e4 by the model."""
    with torch.autocast(
        device_type=device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"
    ):
        logits, _ = model(
            batch["input_ids"].to(device),
            batch["attention_mask"].to(device),
            batch["marker_pos"].to(device),
            batch["marker_mask"].to(device),
            batch["qtype"].to(device),
        )
    labels = batch["label"].to(device)
    return F.cross_entropy(logits.float(), labels), logits


def param_groups(
    model, lr_encoder: float, lr_head: float, weight_decay: float
) -> list[dict]:
    """Encoder and decision head at their own rates. act_head (escalation) is not part of the choice and stays
    frozen. Biases, norms and embeddings are not decayed: decay would shrink every unused vocabulary row.
    """
    for p in model.act_head.parameters():
        p.requires_grad_(False)
    groups: dict[tuple[str, bool], list] = {}
    for name, p in model.named_parameters():
        if not p.requires_grad:
            continue
        part = "encoder" if name.startswith("encoder.") else "head"
        decay = p.ndim >= 2 and "embed" not in name and "type_emb" not in name
        groups.setdefault((part, decay), []).append(p)
    lr = {"encoder": lr_encoder, "head": lr_head}
    return [
        {
            "params": ps,
            "lr": lr[part],
            "weight_decay": weight_decay if decay else 0.0,
            "name": f"{part}",
        }
        for (part, decay), ps in groups.items()
    ]


def schedule(step: int, total: int, warmup_steps: int) -> float:
    """Linear warmup, then cosine decay to zero."""
    if step < warmup_steps:
        return (step + 1) / warmup_steps
    progress = (step - warmup_steps) / max(1, total - warmup_steps)
    return 0.5 * (1 + math.cos(math.pi * min(1.0, progress)))


@torch.no_grad()
def validate(model, items: list[dict], batch_size: int, pad_id: int, device) -> dict:
    model.eval()
    losses, right = [], {}
    for b in batches(items, batch_size, pad_id):
        loss, logits = forward_loss(model, b, device)
        losses.append(loss.item() * len(b["label"]))
        pred = logits.argmax(-1).cpu()
        for p, y, meta in zip(pred.tolist(), b["label"].tolist(), b["meta"]):
            r = right.setdefault(meta["name"], [0, 0])
            r[0] += p == y
            r[1] += 1
    n = len(items)
    return {
        "val_loss": sum(losses) / n,
        "val_accuracy": sum(r[0] for r in right.values()) / n,
        "val_per_class": {k: r[0] / r[1] if r[1] else 0.0 for k, r in right.items()},
    }


def train(cfg: TrainConfig) -> dict:
    seed_everything(cfg.seed)
    agent = load_agent(cfg.base, "cuda")
    model, tok, mcfg, device = agent.model, agent.tok, agent.cfg, agent.device
    # load_agent widens the window like the service; training sequences use the checkpoint's own.
    mcfg = json.loads((cfg.base / checkpoint.CONFIG).read_text(encoding="utf-8"))
    pad_id = tok.pad_token_id

    train_set: list[Example] = read_jsonl(cfg.data / "train.jsonl")[: cfg.limit]
    val_set: list[Example] = read_jsonl(cfg.data / "val.jsonl")
    aug = cfg.augment
    # As the game asks: every option training offers, in service order, as worded in SQF. A held-out option stays
    # out here too, or choosing the best epoch would train on it after all.
    val_options = aug.full
    service_order = list(range(len(val_options.names)))
    val_items = [
        build_item(tok, mcfg, ex.state, label, val_options, service_order)
        for ex in val_set
        if (label := ex.label_for(val_options)) is not None
    ]

    optimizer = torch.optim.AdamW(
        param_groups(model, cfg.lr_encoder, cfg.lr_head, cfg.weight_decay)
    )
    steps_per_epoch = math.ceil(len(train_set) / cfg.batch_size)
    total = steps_per_epoch * cfg.epochs
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda s: schedule(s, total, max(1, round(cfg.warmup * total)))
    )
    rng = random.Random(cfg.seed)

    cfg.logs.mkdir(parents=True, exist_ok=True)
    log_path = cfg.logs / f"{cfg.name}.jsonl"
    out_dir = cfg.out / cfg.name
    started = time.time()
    step = 0
    with log_path.open("w", encoding="utf-8") as log:

        def emit(record: dict) -> None:
            log.write(json.dumps(record) + "\n")
            log.flush()
            print(json.dumps(record))

        # The base is the bar: a run whose epochs all validate worse than it must not leave a checkpoint behind.
        best = {
            "epoch": 0,
            "step": 0,
            **validate(model, val_items, cfg.batch_size * 2, pad_id, device),
        }
        emit(best)
        for epoch in range(1, cfg.epochs + 1):
            model.train()
            order = list(range(len(train_set)))
            rng.shuffle(order)
            asked = [
                (train_set[i], augment.ask(rng, dict(train_set[i].labels), aug))
                for i in order
            ]
            items = [
                build_item(
                    tok, mcfg, ex.state, a.label, a.options, a.order, a.descriptions
                )
                for ex, a in asked
                if a is not None
            ]
            for b in batches(items, cfg.batch_size, pad_id):
                loss, _ = forward_loss(model, b, device)
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(
                    [p for g in optimizer.param_groups for p in g["params"]],
                    cfg.grad_clip,
                )
                optimizer.step()
                scheduler.step()
                step += 1
                if step % cfg.log_every == 0 or step == total:
                    emit(
                        {
                            "epoch": epoch,
                            "step": step,
                            "loss": loss.item(),
                            "lr": [g["lr"] for g in optimizer.param_groups],
                        }
                    )
            metrics = validate(model, val_items, cfg.batch_size * 2, pad_id, device)
            improved = (
                metrics["val_accuracy"],
                -metrics["val_loss"],
            ) > (
                best["val_accuracy"],
                -best["val_loss"],
            )
            emit({"epoch": epoch, "step": step, **metrics, "best": improved})
            if improved:
                best = {"epoch": epoch, "step": step, **metrics}
                checkpoint.save(
                    model,
                    cfg.base,
                    out_dir,
                    {
                        "updates": step,
                        "epochs_completed": epoch,
                        "hours": round((time.time() - started) / 3600, 4),
                        "world_size": 1,
                        "fine_tune": {
                            "data": str(cfg.data),
                            "train_examples": len(train_set),
                            "seed": cfg.seed,
                            "batch_size": cfg.batch_size,
                            "lr_encoder": cfg.lr_encoder,
                            "lr_head": cfg.lr_head,
                            "full_set_share": cfg.full_set_share,
                            "bare_share": cfg.bare_share,
                            "hold_out": list(cfg.hold_out),
                            "val_options": list(val_options.names),
                            "val_accuracy": metrics["val_accuracy"],
                        },
                    },
                )
    return {
        "checkpoint": str(out_dir) if best["epoch"] > 0 else None,
        "log": str(log_path),
        "best": best,
        "steps": step,
        "seconds": round(time.time() - started, 1),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="finetune train", description=__doc__.splitlines()[0]
    )
    defaults = {
        f.name: f.default
        for f in dataclasses.fields(TrainConfig)
        if f.name not in ("name", "hold_out")
    }
    ap.add_argument("--name", required=True, help="output directory name under --out")
    ap.add_argument(
        "--hold-out",
        action="append",
        default=[],
        metavar="OPTION",
        help="never offer this option in training or validation; repeatable",
    )
    for name, default in defaults.items():
        kind = int if name == "limit" else type(default)
        ap.add_argument(f"--{name.replace('_', '-')}", type=kind, default=default)
    args = ap.parse_args(argv)
    result = train(TrainConfig(**{**vars(args), "hold_out": tuple(args.hold_out)}))
    print(json.dumps(result, indent=1))
    if result["checkpoint"] is None:
        print(
            f"no epoch beat the base on validation (accuracy {result['best']['val_accuracy']:.4f},"
            f" loss {result['best']['val_loss']:.4f}): no checkpoint written",
            file=sys.stderr,
        )
        return 1
    return 0
