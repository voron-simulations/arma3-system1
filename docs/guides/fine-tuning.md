# Fine-tuning

`tools/finetune` generates labelled situations, fine-tunes a Laya checkpoint on the SQF question and evaluates
checkpoints against the hand-labelled and generated sets. Everything runs in Docker on the GPU through
`tools/finetune/run.sh`. It needs the NVIDIA container runtime and the Laya image. CI has neither, so there is no CI
job for it.

## Run

From the repo root. Paths given to the harness are relative to it.

```sh
tools/finetune/run.sh build                      # image: the Laya image plus pytest-cov
tools/finetune/run.sh test                       # unit and GPU tests with coverage; -m "not gpu" skips the GPU ones
tools/finetune/run.sh generate                   # train/val/test splits, 6000/600/1000 by default
tools/finetune/run.sh eval                       # baseline: the checkpoint shipped in the image, as "base"
tools/finetune/run.sh train --name run1          # a few minutes with the defaults on a 24 GB GPU
tools/finetune/run.sh eval --checkpoint target/finetune/checkpoints/run1
tools/finetune/run.sh compare base run1
tools/finetune/run.sh bench --checkpoint target/finetune/checkpoints/run1
```

`generate`, `eval`, `compare`, `train` and `bench` take `--help`; `test` passes its arguments to pytest. Containers
run as your user, so the files they write are yours.

| Output | Under `target/finetune/` |
| --- | --- |
| Splits, plus `summary.json` with the config and thresholds | `data/{train,val,test}.jsonl` |
| Evaluation report | `eval/<name>/report.{md,json}`, `eval/compare-<a>-vs-<b>.md` |
| Checkpoint, best epoch by validation accuracy | `checkpoints/<name>/` |
| Training log: loss per step, validation per epoch | `logs/<name>.jsonl` |
| Latency and training throughput | `bench/<name>.{md,json}` |
| Coverage | `coverage/index.html` |

## Serve a fine-tuned checkpoint

`serve` starts the stock Laya image with the checkpoint mounted read-only at `/opt/model`. It uses the hardening flags
from [development.md](development.md#laya-tests), plus `--gpus all`. The model name in requests stays
`convaiinnovations/laya-multilingual`.

```sh
tools/finetune/run.sh serve target/finetune/checkpoints/run1
cargo test --test model -- --ignored
docker stop laya
```

## Data

The oracle (`tools/finetune/oracle.py`) labels each situation by the conditions in `DECISION_OPTIONS`. Its thresholds
are named constants with their reasons, and it agrees with the 20 hand labels and the 6 pairs in
`tools/ablation.py`.

| Rule, in order | Label |
| --- | --- |
| Combat power (fit, plus injured at half) below half the group | `retreat` |
| Enemies within reach at least twice that power; a tank counts as 10 soldiers | `retreat` |
| A static weapon, or a large enough force, close ahead: near the line to the objective, before it or on it | `flank` |
| Enemies within reach at most three quarters of that power | `continue` |
| Otherwise (a comparable force close by, not in the way) | none: not generated |

On a search and destroy task, enemies on the objective are the target, so only a comparable force blocks it. On any
other task, a small force on the route blocks it. A group 50 m or less from its waypoint stands on it, and the
bearing to the waypoint means nothing. Enemies in any direction, no further than the waypoint's distance plus 100 m,
are on the objective, and only a comparable force blocks it, whatever the task.

The generator samples the 9 waypoint types in `scenario.Waypoint`: `MOVE`, `SAD`, `DESTROY`, `GUARD`, `HOLD`,
`SENTRY`, `LOITER`, `SUPPORT` and `GETOUT`. Arma has more, such as `GETIN`, `CYCLE` and `DISMISS`; SQF renders those
as `<type> at` too, but they are not generated. It also samples groups standing on their waypoint (0 or 50 m), half
of the time for the stationary types. It covers every enemy kind, every direction and group sizes from 1 to 12.
Groups that can still fight often show some dead, injured or out-of-ammunition men. Every situation has known
enemies, as the game only asks then. The generator keeps only situations whose label survives a 10 % change of
every threshold, so none sits on a decision boundary. A fifth of the examples are minimal pairs: two situations one
fact apart with different labels. Each split is class-balanced, and no state text appears in two splits.

`tools/finetune/handset.py` holds the hand-labelled set: the ablation scenarios and pairs, plus situations and pairs
they don't cover. Its labels are judgment calls. `tests/test_handset.py` lists those the oracle answers differently.

The state text comes from `tools/sqf_mirror.py`, the one Python copy of `fnc_collectContext`. The question is read
from `addons/decision/script_component.hpp`, with the options in name order, as the extension sends them.

## Training

- Cross-entropy over the option logits, with the options in a random order per example and epoch.
- AdamW: the encoder at `--lr-encoder` (1e-5), the decision head at `--lr-head` (5e-5), warmup then cosine decay.
- Autocast to bf16; seeds fixed by `--seed`.
- `act_head` and the temperatures stay as shipped.
- The checkpoint keeps the base's tensor names, dtypes and config, with `training.fine_tuned_from_checkpoint`
  set, so the stock image loads it.

## Reading the report

| Section | Shows |
| --- | --- |
| Accuracy | Correct choices in total and per class, beside always answering `continue` |
| Confusion | Expected against chosen option |
| Minimal pairs | Both answered as expected, and answered differently |
| Options reversed | Choices that stay the same when the options are sent in reverse order |
| Misses | Each wrong answer with its probabilities |

Latency in `bench` is one `predict` call, as the service makes for each group's request.
