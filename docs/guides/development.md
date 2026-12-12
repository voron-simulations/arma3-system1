# Development

## Build and test

```sh
cargo fmt --check
cargo clippy --all-targets
cargo test
cargo llvm-cov               # coverage
cargo build --release        # then copy the library to the repo root, as below
hemtt check && hemtt build   # hemtt needs at least one git commit; packs *.dll and *.so from the root
```

| Platform | Library | Copy to |
| --- | --- | --- |
| Windows | `target/release/system1.dll` | `system1_x64.dll` |
| Linux | `target/release/libsystem1.so` | `system1_x64.so` |

## SQF tests

`addons/*/tests/*.sqf` run in Arma 3 through `hemtt test`, which builds the mod, launches the game and reports
results; they don't run in CI. They cover the [context format](../reference/context-format.md), how a decision
sets the maneuver waypoint, and a decision round trip through the extension, so they need the Windows library at
the repo root and Laya running, as below.

`addons/decision/tests/actions.sqf` stages one situation per option and checks the model's choice and the waypoint
it leads to. Offered every option, the stock Laya checkpoint answers `cover` to almost anything, so serve a
fine-tuned one for it: `tools/finetune/run.sh serve <checkpoint>`
([fine-tuning](fine-tuning.md#serve-a-fine-tuned-checkpoint)). The other test files pass with either.

```sh
cargo build --release && cp target/release/system1.dll system1_x64.dll
hemtt test
```

`reveal` has no effect beyond about 500 m on the test world (VR): keep staged contacts closer. VR has no buildings
or forest of its own: tests create a house for cover, and nothing tests forest cover there.

## Laya tests

Two test files run `decide` against Laya on `localhost:8000`; their tests are `#[ignore]`d so `cargo test` works
without it, and they don't run in CI.

| File | Checks |
| --- | --- |
| `tests/laya.rs` | The extension and the service work together: callbacks, ordering, errors |
| `tests/model.rs` | The model's choice for staged situations, asked the question SQF asks; needs a fine-tuned checkpoint, as `actions.sqf` |

The SQF round trip test needs Laya too. Start an ephemeral Laya container; it runs on CPU, or add `--gpus all`
where the NVIDIA container runtime is installed. The model loads before the port opens.

```sh
docker run -d --rm --name laya --read-only --tmpfs /tmp:rw,nosuid,nodev,size=1g   --cap-drop=ALL --security-opt=no-new-privileges -p 127.0.0.1:8000:8000 ghcr.io/darkwanderer/laya:latest
until curl -sf http://127.0.0.1:8000/healthz; do sleep 2; done
cargo test --test laya --test model -- --ignored
docker stop laya
```

## Running in game

Endpoint errors, 4xx included, are shown as script errors and written to the server RPT; the loop retries on the
next tick.
