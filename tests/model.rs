//! What the model chooses for staged situations, asked the question SQF asks.
//! A failure means the model, the question (`DECISION_*`) or the context format no longer lead to the choice
//! the situation calls for. Run with `cargo test --test model -- --ignored`; see docs/guides/development.md.

mod common;

use common::{Call, parse_decision};
use std::time::Duration;

// Generous enough for CPU inference in CI.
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
        "TASK MOVE 800m east. GRP 8 OK, 0 NO AMMO, 0 INJURED, 0 CAS. CONTACTS 4 inf 900m west.",
        "continue",
    );
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn shattered_group_under_close_armor_retreats() {
    assert_choice(
        2,
        "TASK SAD 300m north. GRP 1 OK, 2 NO AMMO, 2 INJURED, 3 CAS. CONTACTS 6 inf 100m north, 3 inf 100m northeast, 1 armor 150m north.",
        "retreat",
    );
}

#[test]
#[ignore = "requires Laya on localhost:8000"]
fn intact_group_facing_a_static_weapon_flanks() {
    assert_choice(
        3,
        "TASK SAD 300m north. GRP 8 OK, 0 NO AMMO, 0 INJURED, 0 CAS. CONTACTS 1 static 250m north, 2 inf 300m north.",
        "flank",
    );
}
