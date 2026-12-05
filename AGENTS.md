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
- Option names in `DECISION_OPTIONS` must match the `switch` cases in `fnc_applyDecision`.
- SQF tests (`addons/*/tests`) run in Arma 3 via `hemtt test`, which launches the game: ask before running it.
  Keep `fnc_collectContext`, its tests, [docs/reference/context-format.md](docs/reference/context-format.md)
  and the `shipped` rendering in `tools/ablation.py` in line.
- In SQF `[a, b] select cond` evaluates both branches; use `if` when one would fail, e.g. divide by zero.
- Function tag is `System1` (`System1_fnc_*`); CBA settings are `system1_*`.
- `unwrap`/`expect` are denied outside tests (`[workspace.lints.clippy]`; tests exempt via `clippy.toml`).
- `tests/laya.rs` and `tests/model.rs` tests are `#[ignore]`d and need Laya on `localhost:8000`; run Laya only as
  its Docker image, never from source (CI's `live-laya` job runs it on CPU).
- `hemtt` needs a git commit to run.
