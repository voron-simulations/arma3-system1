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
tools/finetune/run.sh train --name run1-holdout --hold-out cover   # cover never offered in training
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

The oracle (`tools/finetune/oracle.py`) labels each situation by the conditions in `DECISION_OPTIONS`: one rule per
option says whether its description applies. The label for a set of offered options is the applicable one ranked
highest; with none applicable there is no label. Its thresholds are named constants with their reasons, and it
agrees with the 20 hand labels and the 6 pairs in `tools/ablation.py`. Offered `continue`, `flank` and `retreat`
on a state without cover, it gives the labels of the earlier three-option oracle, pinned in
`tests/data/legacy_oracle.json`.

| Option | Rank | Applies when |
| --- | --- | --- |
| `cover` | 4 | The group can fight, faces enemies much stronger or a tank or aircraft within reach, and cover is within 150 m with no ground enemy at it or on its bearing before it |
| `retreat` | 3 | Combat power (fit, plus injured at half) below half the group, or enemies within reach at least twice that power; a tank counts as 10 soldiers |
| `flank` | 2 | The group can fight, the enemies are not twice its power, and a static weapon or a large enough force is close ahead: near the line to the objective, before it or on it |
| `continue` | 1 | The group can fight and the enemies within reach are at most three quarters of its power |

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
every threshold, so none sits on a decision boundary. About half the situations have cover within 200 m. A fifth of
the examples are minimal pairs: two situations one fact apart with different labels, the fact including whether
cover is there. Each split is class-balanced by the label with every shipped option offered, and no state text
appears in two splits. Each example also carries its label for every smaller set of options (`labels`), null where
no offered option clearly applies.

`tools/finetune/handset.py` holds the hand-labelled set: the ablation scenarios and pairs, plus situations and pairs
they don't cover, cover cases included. Its labels are judgment calls; a case labelled with an option the legacy set
lacks also gives the answer without it. `tests/test_handset.py` lists those the oracle answers differently.

The state text comes from `tools/sqf_mirror.py`, the one Python copy of `fnc_collectContext`. The question is read
from `addons/decision/script_component.hpp`, with the options in name order, as the extension sends them.
`tests/test_oracle.py` fails when an option there has no rule, or a rule has no option and is not marked
`shipped=False`.

## Training

- Cross-entropy over the option logits. Per example and epoch (`finetune/augment.py`): every option training offers
  half of the time (`--full-set-share`), otherwise a random smaller set the example has a label for, with the label
  for that set; the options in a random order; descriptions cut at the colon a quarter of the time
  (`--bare-share`), as `tools/ablation.py`'s "bare descriptions". Seen with one fixed set, the model could tie
  answers to names instead of reading descriptions.
- `--hold-out <option>` never offers that option in training or validation. Evaluated with it offered, the run shows
  how well an option works from its description alone.
- Validation asks with every option training offers, in service order, as worded in SQF.
- AdamW: the encoder at `--lr-encoder` (1e-5), the decision head at `--lr-head` (5e-5), warmup then cosine decay.
- Autocast to bf16; seeds fixed by `--seed`.
- `act_head` and the temperatures stay as shipped.
- The checkpoint keeps the base's tensor names, dtypes and config, with `training.fine_tuned_from_checkpoint`
  set, so the stock image loads it.

## Reading the report

Each set is scored twice: with every shipped option offered, as the game asks, and with only `continue`, `flank` and
`retreat`, a regression check that the earlier choice still works. A run trained with `--hold-out` says so at the
top.

| Section | Shows |
| --- | --- |
| Accuracy | Correct choices in total and per class, beside always answering `continue` |
| Confusion | Expected against chosen option |
| Minimal pairs | Both answered as expected, and answered differently |
| Options reversed | Choices that stay the same when the options are sent in reverse order |
| Misses | Each wrong answer with its probabilities |

Latency in `bench` is one `predict` call, as the service makes for each group's request.

## Adding an option

1. SQF: the option and its description in `DECISION_OPTIONS`, a `case` in `fnc_applyDecision`, tests
   ([layers](../architecture/layers.md)). If the option needs a fact the state lacks, add it to `fnc_collectContext`
   and everything [the context format](../reference/context-format.md) lists as kept in line with it.
2. Oracle: the facts it reads in `measure`, a rule with a rank in `RULES`, named thresholds in `Doctrine`.
3. Generator: a recipe that makes the label likely, and a mutation for any new fact.
4. Hand set: cases labelled by judgment, with a `fallback` where the label is not a legacy option, and minimal
   pairs; list the oracle's disagreements in `tests/test_handset.py`.
5. Run the tests, `generate`, then `train` with `--hold-out <option>` and without, and `compare` the two.
