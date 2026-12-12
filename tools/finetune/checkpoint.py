"""Writes a fine-tuned model as a checkpoint directory the unmodified Laya image can serve from /opt/model."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import torch
from safetensors import safe_open
from safetensors.torch import save_file

WEIGHTS = "model.safetensors"
CONFIG = "rl_agent_config.json"
# Copied verbatim: Laya builds the encoder from encoder/config.json and the image's tokenizer config is already
# patched for its transformers version.
COPIED_DIRS = ("encoder", "tokenizer")

_DTYPES = {"F16": torch.float16, "BF16": torch.bfloat16, "F32": torch.float32}


def tensor_layout(path: Path) -> dict[str, tuple[str, tuple[int, ...]]]:
    """Each tensor's dtype and shape in a safetensors file, without loading the data."""
    with safe_open(str(path), framework="pt") as f:
        return {
            k: (f.get_slice(k).get_dtype(), tuple(f.get_slice(k).get_shape()))
            for k in f.keys()
        }


def save(model: torch.nn.Module, base: Path, out: Path, training: dict) -> None:
    """Saves `model` with the base checkpoint's exact tensor names, dtypes and shapes and its config, with
    `training` merged into the config's training metadata."""
    layout = tensor_layout(base / WEIGHTS)
    state = model.state_dict()
    if set(state) != set(layout):
        raise ValueError(
            f"model and base checkpoint tensors differ: {sorted(set(state) ^ set(layout))[:5]}"
        )
    tensors = {
        k: state[k].detach().to(device="cpu", dtype=_DTYPES[dtype]).contiguous()
        for k, (dtype, _) in layout.items()
    }
    out.mkdir(parents=True, exist_ok=True)
    save_file(tensors, str(out / WEIGHTS))
    # safetensors writes the file owner-only; the Laya image reads the mounted checkpoint as another user.
    (out / WEIGHTS).chmod(0o644)

    cfg = json.loads((base / CONFIG).read_text(encoding="utf-8"))
    cfg["training"] = {
        **cfg.get("training", {}),
        **training,
        "fine_tuned_from_checkpoint": True,
    }
    (out / CONFIG).write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    for d in COPIED_DIRS:
        shutil.copytree(base / d, out / d, dirs_exist_ok=True)
