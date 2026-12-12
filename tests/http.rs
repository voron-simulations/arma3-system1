//! End-to-end checks of the `decide` command against a mock model server,
//! observing the result and callbacks the SQF side would receive.

mod common;

use common::{Call, INSTRUCTIONS, MODEL, STATE, any_callback};
use std::time::Duration;
use system1::init;

const WAIT: Duration = Duration::from_secs(15);
// Not Laya's path, to show the endpoint is posted to as given.
const PATH: &str = "/v1/systemone";

const OK_BODY: &str = r#"{"id":"x","model":"convaiinnovations/laya-multilingual","answers":{"choice":{"choice":"flank","probabilities":{"continue":0.2,"cover":0.1,"flank":0.4,"retreat":0.3},"confidence":0.14}},"usage":{"input_tokens":40,"output_tokens":0}}"#;

fn decide(server: &str, id: u32) -> (String, String) {
    Call {
        url: &format!("{server}{PATH}"),
        id,
        ..Call::default()
    }
    .callback(WAIT)
}

/// Asserts `call` is refused at once with a message containing `reason`.
/// Code 9 means `decide` returned before spawning a request, so no callback follows.
fn assert_rejected(call: Call, reason: &str) {
    let extension = init().testing();
    let (output, code) = call.call(&extension);
    assert_eq!(code, 9, "{output}");
    assert!(output.contains(reason), "{output}");
    assert!(!any_callback(&extension, Duration::from_millis(500)));
}

#[test]
fn ok_response_becomes_decision_callback() {
    let mut server = mockito::Server::new();
    let mock = server
        .mock("POST", PATH)
        .match_body(mockito::Matcher::PartialJson(serde_json::json!({
            "model": MODEL,
            "state": STATE,
            "questions": {"choice": {
                "type": "choice",
                "instructions": INSTRUCTIONS,
                "criteria": {
                    "continue": "keep the current task: the group can fight and the enemies are far away or clearly weaker",
                    "retreat": "withdraw from the contacts: the group has lost most of its fighting men, is out of ammunition, or faces much stronger enemies close by and has no cover near",
                    "flank": "maneuver around the contacts: the group can fight, but a comparable enemy force or a static weapon close ahead blocks its task",
                    "cover": "take cover in a nearby building or forest: the group can still fight, but faces enemies it cannot fight in the open and cover is close by"
                }
            }}
        })))
        .with_body(OK_BODY)
        .create();

    let (func, data) = decide(&server.url(), 7);
    mock.assert();
    assert_eq!(func, "decision");
    // Probabilities follow the order SQF sent the options in.
    assert_eq!(
        data,
        r#"[7,"flank",[["continue",0.2],["retreat",0.3],["flank",0.4],["cover",0.1]],0.14]"#
    );
}

#[test]
fn model_comes_from_sqf() {
    let mut server = mockito::Server::new();
    let mock = server
        .mock("POST", PATH)
        .match_body(mockito::Matcher::PartialJson(
            serde_json::json!({"model": "other/model"}),
        ))
        .with_body(OK_BODY)
        .create();

    let (func, _) = Call {
        url: &format!("{}{PATH}", server.url()),
        model: "other/model",
        ..Call::default()
    }
    .callback(WAIT);
    mock.assert();
    assert_eq!(func, "decision");
}

#[test]
fn too_few_options_are_rejected() {
    let call = Call {
        options: r#"[["continue","keep the current task"]]"#,
        ..Call::default()
    };
    assert_rejected(call, "at least 2");
}

#[test]
fn blank_model_is_rejected() {
    let call = Call {
        model: "",
        ..Call::default()
    };
    assert_rejected(call, "model is empty");
}

#[test]
fn non_http_endpoint_is_rejected() {
    let call = Call {
        url: "localhost:8000",
        ..Call::default()
    };
    assert_rejected(call, "not an http(s) URL");
}

#[test]
fn http_400_becomes_error_callback_with_detail() {
    let mut server = mockito::Server::new();
    server
        .mock("POST", PATH)
        .with_status(400)
        .with_body(r#"{"error":{"code":400,"message":"question 'decision' needs 120015 tokens, exceeding the model limit of 4096"}}"#)
        .create();

    let (func, data) = decide(&server.url(), 3);
    assert_eq!(func, "error");
    assert!(data.starts_with("[3,400,"), "{data}");
    assert!(data.contains("needs 120015 tokens"), "{data}");
}

#[test]
fn http_500_becomes_error_callback() {
    let mut server = mockito::Server::new();
    server
        .mock("POST", PATH)
        .with_status(500)
        .with_body("boom")
        .create();

    let (func, data) = decide(&server.url(), 1);
    assert_eq!(func, "error");
    assert!(data.starts_with("[1,500,"), "{data}");
    assert!(data.contains("boom"), "{data}");
}

#[test]
fn choice_outside_the_options_becomes_status_zero_error() {
    let mut server = mockito::Server::new();
    server
        .mock("POST", PATH)
        .with_body(OK_BODY.replace("\"flank\",", "\"charge\","))
        .create();

    let (func, data) = decide(&server.url(), 2);
    assert_eq!(func, "error");
    assert!(data.starts_with("[2,0,"), "{data}");
    assert!(data.contains("unknown choice"), "{data}");
}

#[test]
fn connection_refused_becomes_status_zero_error() -> std::io::Result<()> {
    // Bind then drop to get a port that is known to be closed.
    let port = std::net::TcpListener::bind("127.0.0.1:0")?
        .local_addr()?
        .port();
    let (func, data) = decide(&format!("http://127.0.0.1:{port}"), 9);
    assert_eq!(func, "error");
    assert!(data.starts_with("[9,0,"), "{data}");
    Ok(())
}
