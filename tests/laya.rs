//! `decide` against a running Laya service on localhost:8000.
//! Run with `cargo test --test laya -- --ignored`; see docs/guides/development.md.

mod common;

use common::{Call, Decision, next_callback, parse_decision};
use std::collections::BTreeSet;
use std::time::Duration;

// Generous enough for CPU inference.
const WAIT: Duration = Duration::from_secs(60);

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
    assert_eq!(names(&d), ["continue", "retreat", "flank", "cover"]);
    assert_distribution(&d);
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn any_question_sqf_defines_is_passed_through() {
    // Not alphabetical, to show the order comes from SQF and not from the service.
    let options = r#"[["hold","stay in the current position"],["advance","move towards the objective"],["regroup","gather the scattered units"]]"#;
    let call = Call {
        id: 2,
        state: "Task: move to a point 800 m to the east. Group of 8 men: 8 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: none. Cover: none nearby.",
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
        "Known enemies: 2 soldiers 150 m to the north. ".repeat(20_000)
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
