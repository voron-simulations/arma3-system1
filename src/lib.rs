//! Arma 3 extension that forwards SQF's decision requests to the decision
//! model service. SQF owns the context text and the question; this layer only
//! validates the request, sends it and returns the answer. See
//! docs/architecture/layers.md.

pub mod api;
pub mod request;

use arma_rs::{Context, ContextState, Extension, arma};
use jev::TypeSafeClient;
use request::DecisionRequest;
use std::panic::{AssertUnwindSafe, catch_unwind};

const EXTENSION_NAME: &str = "system1";

#[arma]
pub fn init() -> Extension {
    let builder = Extension::build().command("decide", decide);
    // Without a client `decide` reports "extension state unavailable".
    match api::new_client() {
        Ok(client) => builder.state(client).finish(),
        Err(_) => builder.finish(),
    }
}

/// Returns `OK` at once for a valid request, an error otherwise; the model's
/// outcome arrives as a `decision` or `error` callback so that a slow model
/// never stalls the game thread.
fn decide(
    ctx: Context,
    base_url: String,
    model: String,
    id: u32,
    state: String,
    instructions: String,
    options: Vec<(String, String)>,
) -> Result<&'static str, String> {
    let request = DecisionRequest::new(&base_url, model, state, instructions, options)
        .map_err(|e| format!("invalid decision request: {e}"))?;
    let client = ctx
        .global()
        .get::<TypeSafeClient>()
        .ok_or_else(|| "extension state unavailable".to_owned())?
        .clone();

    std::thread::spawn(move || {
        // A panic would otherwise leave SQF's in-flight flag set forever.
        let result = catch_unwind(AssertUnwindSafe(|| api::decide(&client, &request)))
            .unwrap_or_else(|_| Err(api::ApiError::Transport("worker thread panicked".into())));
        let sent = match result {
            Ok(a) => ctx.callback_data(
                EXTENSION_NAME,
                "decision",
                (id, a.choice, a.probabilities, a.confidence),
            ),
            Err(e) => ctx.callback_data(
                EXTENSION_NAME,
                "error",
                (id, u32::from(e.status()), e.detail()),
            ),
        };
        // Nothing to report to: the game is shutting down.
        let _ = sent;
    });
    Ok("OK")
}
