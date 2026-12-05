# Layers

SQF owns everything that needs game knowledge or configuration: when to ask, what the situation is, what the
question is, which service and model to ask, and what to do with the answer. The Rust extension only validates a
request, forwards it to the decision service and returns the answer.

| Layer | Owns | Code |
| --- | --- | --- |
| SQF decision loop | Per-group loop, context text, question (instructions and options), acting on the answer | `addons/decision` |
| SQF settings | Service endpoint and model (CBA settings) | `addons/main` |
| SQF extension wrapper | `callExtension` error reporting, callback dispatch | `addons/extension` |
| Rust extension | Request validation, the HTTP call, answer validation, callbacks | `src/` |
| Decision service | Picking an option and its probabilities | System One compatible service, such as Laya |

```mermaid
sequenceDiagram
    participant L as fnc_makeDecisions
    participant E as Extension (decide)
    participant W as Worker thread
    participant S as Decision service
    participant C as fnc_callback
    L->>L: collectContext renders the state text
    L->>E: decide [endpoint, model, id, state, instructions, options]
    E->>E: validate request
    E-->>L: OK, or error text
    E->>W: spawn
    W->>S: POST /api/alpha/decisions
    S-->>W: choice, probabilities, confidence
    W->>W: validate answer against the options
    W->>C: decision [id, choice, probabilities, confidence] or error [id, status, detail]
    C->>C: applyDecision or onDecisionError
```

The extension knows no model or option names, no context format and no groups: `id` is an opaque number SQF uses to find
the group again. Its interface is in [the extension reference](../reference/extension.md); the state text is in
[the context format](../reference/context-format.md).

## Why SQF owns the context and the question

The game state is read in SQF, so the code that turns it into text and the code that acts on the chosen option
change together with it. Keeping both there means a new option, a reworded instruction or a different context
line is an SQF-only change: no native library rebuild, and no second copy of the format to keep in sync. The
extension stays a generic bridge to the decision service.

## Why not render the context in Rust

Rust rendering needs a positional snapshot array that both layers parse identically, and puts the option names
in Rust while the code that acts on them is in SQF: two copies of one contract. The price of SQF rendering is
that its tests need Arma 3 (`hemtt test`), so they don't run in CI.

## Why an asynchronous callback

`callExtension` blocks the game thread, and a model call can take seconds. `decide` validates the request,
spawns a worker thread and returns `OK` at once; the worker reports through `ExtensionCallback`. A panic in the
worker is caught and reported as `error`, otherwise the group's in-flight flag would never clear.

Consequences:

- Each group has at most one request in flight (`system1_decision_inFlight`), so one slow group doesn't block
  others and stale decisions don't queue up.
- Group ids travel through the extension because a callback can't carry a group reference.
- A decision that arrives after its group died is dropped.

## Why a callback whitelist

`fnc_callback` dispatches `decision` and `error` through a `switch` rather than looking a handler up by name:
callback names come from outside SQF.
