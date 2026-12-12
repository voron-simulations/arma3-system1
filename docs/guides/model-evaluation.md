# Model evaluation

`tools/ablation.py` asks a decision service the SQF question about 20 staged situations. It varies the state
text and the option descriptions, and reports how often the model chooses the expected option. Run it before
changing `fnc_collectContext` or `DECISION_OPTIONS`, or to compare models.

## Run

It needs only Python, run through `uv`:

```sh
# self-hosted Clef
uv run tools/ablation.py --url http://127.0.0.1:8080/v1/systemone --model cloudflare/clef-flash
# OpenRouter: the key file holds the bearer token
uv run tools/ablation.py --url https://openrouter.ai/api/alpha/decisions --model cloudflare/clef --key-file <path>
```

- A run is about 1,100 requests. The report and raw answers go to `target/ablation/<model>/`, or to `--out`.
- Answers are cached there as they arrive, so a stopped run resumes where it stopped.
- `--threads` sets how many requests are in flight at once (default 4).
- On Windows, use `127.0.0.1`, not `localhost`. Python tries IPv6 first and waited about 21 s per request.

## What it varies

| Variation | Values |
| --- | --- |
| State text | `shipped`, as `fnc_collectContext` renders it; `base`, shorter wording; `base` with one change each: zero counts left out, each enemy's bearing relative to the objective, one sentence per line, enemies first; the same text as structured facts; `base` without the task, the group or the enemies |
| Question | `shipped`, `DECISION_INSTRUCTIONS` and `DECISION_OPTIONS`; `bare descriptions`, each description cut at its colon; `names only`; `describe the state`, instructions that say what the state contains |

The question variants are read from `addons/decision/script_component.hpp`. The `shipped` state text is
reimplemented in Python in `tools/sqf_mirror.py`, so it must change with `fnc_collectContext`.

To fine-tune a model on these situations and more, see [fine-tuning.md](fine-tuning.md).

## Reading the report

| Section | Shows |
| --- | --- |
| Correct out of 20 | Expected choices per state text and question, split into continue/retreat/flank; always answering `continue` scores 8 |
| Minimal pairs | Pairs of situations that differ in one fact (distance, direction, casualties, ammo, enemy type, enemy count): both answered as expected, and answered differently |
| Option order reversed | Choices that stay the same when the options are sent in reverse order |
| Repeat | Choices that stay the same when the shipped setup is asked again |

The expected answers are judgment calls. For example, `continue` is defensible for `f3`, a search-and-destroy
task with an equal enemy force on the objective. Removing a part of the state should lower the score. If it
doesn't, the model is not reading that part.
