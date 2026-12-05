//! `decide` against a running Laya service on localhost:8000.
//! Run with `cargo test --test laya -- --ignored`; see docs/guides/development.md.

mod common;

use common::{Call, next_callback};
use serde_json::Value;
use std::collections::BTreeSet;
use std::time::Duration;

// Generous enough for CPU inference in CI.
const WAIT: Duration = Duration::from_secs(60);

/// A `decision` callback's data, parsed; panics on an `error` callback.
struct Decision {
    id: u64,
    choice: String,
    probabilities: Vec<(String, f64)>,
    confidence: f64,
}

fn parse_decision((func, data): (String, String)) -> Decision {
    assert_eq!(func, "decision", "{data}");
    let parse = || -> Option<Decision> {
        let v: Value = serde_json::from_str(&data).ok()?;
        Some(Decision {
            id: v[0].as_u64()?,
            choice: v[1].as_str()?.to_owned(),
            probabilities: v[2]
                .as_array()?
                .iter()
                .map(|p| Some((p[0].as_str()?.to_owned(), p[1].as_f64()?)))
                .collect::<Option<_>>()?,
            confidence: v[3].as_f64()?,
        })
    };
    parse().unwrap_or_else(|| panic!("malformed decision callback: {data}"))
}

fn names(d: &Decision) -> Vec<&str> {
    d.probabilities.iter().map(|(n, _)| n.as_str()).collect()
}

fn assert_distribution(d: &Decision) {
    assert!(names(d).contains(&d.choice.as_str()), "{}", d.choice);
    let sum: f64 = d.probabilities.iter().map(|(_, p)| p).sum();
    assert!((sum - 1.0).abs() < 1e-3, "probabilities sum to {sum}");
    assert!((0.0..=1.0).contains(&d.confidence), "{}", d.confidence);
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn sqf_question_yields_a_decision_over_its_options() {
    let d = parse_decision(Call::default().callback(WAIT));
    assert_eq!(d.id, 1);
    assert_eq!(names(&d), ["continue", "retreat", "flank"]);
    assert_distribution(&d);
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn any_question_sqf_defines_is_passed_through() {
    // Not alphabetical, to show the order comes from SQF and not from the service.
    let options = r#"[["hold","stay in the current position"],["advance","move towards the objective"],["regroup","gather the scattered units"]]"#;
    let call = Call {
        id: 2,
        state: "TASK MOVE 800m east. GRP 8/8 alive, 0 wnd, hp 100%. CAS 0. AMMO 100%. CONTACTS none.",
        instructions: "Choose what the group does next.",
        options,
        ..Call::default()
    };
    let d = parse_decision(call.callback(WAIT));
    assert_eq!(names(&d), ["hold", "advance", "regroup"]);
    assert_distribution(&d);
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn concurrent_requests_each_get_their_own_callback() {
    let extension = system1::init().testing();
    let ids = [10, 11, 12, 13];
    for id in ids {
        Call {
            id,
            ..Call::default()
        }
        .accept(&extension);
    }
    let answered: BTreeSet<u64> = ids
        .iter()
        .map(|_| parse_decision(next_callback(&extension, WAIT)).id)
        .collect();
    assert_eq!(answered, ids.map(u64::from).into());
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn oversized_state_yields_400() {
    let state = format!(
        "{} {}",
        common::STATE,
        "CONTACTS inf 150m north. ".repeat(20_000)
    );
    let call = Call {
        id: 3,
        state: &state,
        ..Call::default()
    };
    let (func, data) = call.callback(WAIT);
    assert_eq!(func, "error");
    assert!(data.starts_with("[3,400,"), "{data}");
    assert!(data.contains("4096"), "{data}");
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn model_laya_does_not_serve_yields_400() {
    let call = Call {
        id: 4,
        model: "jev-latest",
        ..Call::default()
    };
    let (func, data) = call.callback(WAIT);
    assert_eq!(func, "error");
    assert!(data.starts_with("[4,400,"), "{data}");
    assert!(data.contains("not a valid model ID"), "{data}");
}
