//! What the model chooses for staged situations, asked the question SQF asks.
//! A failure means the model, the question (`DECISION_*`) or the context format no longer lead to the choice
//! the situation calls for. Run with `cargo test --test model -- --ignored`; see docs/guides/development.md.

mod common;

use common::{Call, parse_decision};
use std::time::Duration;

// Generous enough for CPU inference.
const WAIT: Duration = Duration::from_secs(60);

fn assert_choice(id: u32, state: &str, expected: &str) {
    let call = Call {
        id,
        state,
        ..Call::default()
    };
    let d = parse_decision(call.callback(WAIT));
    assert_eq!(
        d.choice, expected,
        "{state}\nprobabilities {:?}, confidence {}",
        d.probabilities, d.confidence
    );
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn intact_group_with_distant_contacts_continues() {
    assert_choice(
        1,
        "Task: move to a point 800 m to the east. Group of 8 men: 8 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: 4 soldiers 900 m to the west. Cover: none nearby.",
        "continue",
    );
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn shattered_group_under_close_armor_retreats() {
    assert_choice(
        2,
        "Task: search and destroy at a point 300 m to the north. Group of 8 men: 1 fit, 2 out of ammunition, 2 injured, 3 dead or incapacitated. Known enemies: 6 soldiers 100 m to the north; 3 soldiers 100 m to the northeast; 1 tank 150 m to the north. Cover: none nearby.",
        "retreat",
    );
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn intact_group_facing_a_static_weapon_flanks() {
    assert_choice(
        3,
        "Task: search and destroy at a point 300 m to the north. Group of 8 men: 8 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: 1 static weapon 250 m to the north; 2 soldiers 300 m to the north. Cover: none nearby.",
        "flank",
    );
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn outgunned_group_with_a_house_nearby_takes_cover() {
    assert_choice(
        4,
        "Task: move to a point 600 m to the north. Group of 4 men: 4 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: 12 soldiers 250 m to the north. Cover: building 50 m to the south.",
        "cover",
    );
}
