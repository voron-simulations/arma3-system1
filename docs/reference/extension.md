# Extension

The extension (`system1_x64.dll` on Windows, `system1_x64.so` on Linux) has one command, `decide`, called
through `System1_fnc_call`. Why it is built this way: [layers](../architecture/layers.md).

## decide

```sqf
["decide", [_endpoint, _model, _id, _state, _instructions, _options]] call System1_fnc_call
```

| Argument | Type | Rule |
| --- | --- | --- |
| `_endpoint` | STRING | `http://` or `https://` URL with a host, path included; posted to as given |
| `_model` | STRING | Not blank; sent as the request's `model` |
| `_id` | NUMBER | Non-negative integer, returned unchanged in the callback |
| `_state` | STRING | Not blank; the situation text ([context format](context-format.md)) |
| `_instructions` | STRING | Not blank; what to decide |
| `_options` | ARRAY | `[[name, description], ...]`, at least 2, names not blank and unique |

Returns `OK` (code 0) once the request is accepted. An invalid request returns `invalid decision request: ...`
with code 9, makes no call and sends no callback; `System1_fnc_call` shows it as a script error.

## Callbacks

Name `system1`; data is an SQF array.

| Function | Data | When |
| --- | --- | --- |
| `decision` | `[id, choice, [[option, probability], ...], confidence]` | The service answered with one of the options |
| `error` | `[id, status, detail]` | The call failed; `status` is the HTTP status, 0 without an HTTP response |

Probabilities come in the order of `_options`. An answer that picks an option not in `_options`, or lacks a
probability for one, is an `error` with status 0.

## Decision service

The extension posts one `choice` question to `_endpoint` through the `jev` crate, with a 10 s timeout and no API
key. Services mount the same request and response at different paths: Laya and OpenRouter at
`/api/alpha/decisions`, a self-hosted Clef at `/v1/systemone`. The request body is `model`, `state` and `questions.choice` (`instructions` plus `criteria`, option
name to description).

| Service response | Callback |
| --- | --- |
| 2xx with a valid answer | `decision` |
| 400 `{"error": {"code": 400, "message": "..."}}`, e.g. a state over the model's 4096-token limit or a model the service doesn't serve | `error` with the message |
| 4xx/5xx with FastAPI `detail` | `error` with `detail`, compact JSON if it is not a string |
| Other non-2xx | `error` with the raw body |
| Connection failure, timeout, unreadable body | `error`, status 0 |
