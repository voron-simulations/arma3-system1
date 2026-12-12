# AGENTS.md

Arma 3 addon: SQF (`addons/`, HEMTT) and a Rust extension (`src/`, arma-rs). Layout follows the sibling
`arma3-dynops` repo. Commands: [docs/guides/development.md](docs/guides/development.md).

- Game knowledge and configuration stay in SQF: the context text (`fnc_collectContext`), the question
  (`DECISION_*` in `addons/decision/script_component.hpp`), endpoint and model (CBA settings) and acting on the
  answer. `src/` only validates, forwards and returns; never add model or option names, context formatting or group
  logic there. See
  [docs/architecture/layers.md](docs/architecture/layers.md).
- Changing `decide`'s arguments or callback data means changing `fnc_makeDecisions`, the callback handlers and
  [docs/reference/extension.md](docs/reference/extension.md) together.
- Option names in `DECISION_OPTIONS` must match the `switch` cases in `fnc_applyDecision` and the rules in
  `tools/finetune/oracle.py`; adding one: [docs/guides/fine-tuning.md](docs/guides/fine-tuning.md#adding-an-option).
- SQF tests (`addons/*/tests`) run in Arma 3 via `hemtt test`, which launches the game: ask before running it.
  Keep `fnc_collectContext`, `fnc_findCover`, their tests,
  [docs/reference/context-format.md](docs/reference/context-format.md) and their Python copy in
  `tools/sqf_mirror.py` in line; `tools/finetune/tests/test_rendering.py` checks the copy against the SQF tests,
  the doc, `tests/model.rs` and `addons/decision/tests/actions.sqf`.
- `tools/finetune` (fine-tuning and evaluation harness) runs only in Docker on GPU via `tools/finetune/run.sh`:
  [docs/guides/fine-tuning.md](docs/guides/fine-tuning.md).
- In SQF `[a, b] select cond` evaluates both branches; use `if` when one would fail, e.g. divide by zero.
- Function tag is `System1` (`System1_fnc_*`); CBA settings are `system1_*`.
- `unwrap`/`expect` are denied outside tests (`[workspace.lints.clippy]`; tests exempt via `clippy.toml`).
- `tests/laya.rs` and `tests/model.rs` tests are `#[ignore]`d, need Laya on `localhost:8000` and don't run in CI;
  run Laya only as its Docker image, never from source.
- `hemtt` needs a git commit to run.
