//! Calls `decide` the way SQF does and reads back what SQF would receive.

// Each test crate uses a different subset of these helpers.
#![allow(dead_code)]

use arma_rs::{IntoArma, testing::Extension, testing::Result as Handled};
use serde_json::Value;
use std::time::Duration;

/// The `system1_model` CBA setting's default.
pub const MODEL: &str = "convaiinnovations/laya-multilingual";
pub const STATE: &str = "Task: search and destroy at a point 400 m to the northeast. Group of 8 men: 1 fit, 1 out of ammunition, 1 injured, 5 dead or incapacitated. Known enemies: 2 soldiers 150 m to the north. Cover: none nearby.";
pub const INSTRUCTIONS: &str = "Choose the infantry group's next action given its state.";
/// As SQF's `str` renders `DECISION_OPTIONS`.
pub const OPTIONS: &str = r#"[["continue","keep the current task: the group can fight and the enemies are far away or clearly weaker"],["retreat","withdraw from the contacts: the group has lost most of its fighting men, is out of ammunition, or faces much stronger enemies close by and has no cover near"],["flank","maneuver around the contacts: the group can fight, but a comparable enemy force or a static weapon close ahead blocks its task"],["cover","take cover in a nearby building or forest: the group can still fight, but faces enemies it cannot fight in the open and cover is close by"]]"#;

/// One `decide` call, defaulting to what the SQF decision loop sends.
#[derive(Clone)]
pub struct Call<'a> {
    pub url: &'a str,
    pub model: &'a str,
    pub id: u32,
    pub state: &'a str,
    pub instructions: &'a str,
    /// An SQF array literal, passed verbatim.
    pub options: &'a str,
}

impl Default for Call<'_> {
    fn default() -> Self {
        Self {
            url: "http://localhost:8000/api/alpha/decisions",
            model: MODEL,
            id: 1,
            state: STATE,
            instructions: INSTRUCTIONS,
            options: OPTIONS,
        }
    }
}

impl Call<'_> {
    /// The arguments as Arma passes them: strings quoted, the options array verbatim.
    pub fn args(&self) -> Vec<String> {
        vec![
            self.url.to_owned().to_arma().to_string(),
            self.model.to_owned().to_arma().to_string(),
            self.id.to_arma().to_string(),
            self.state.to_owned().to_arma().to_string(),
            self.instructions.to_owned().to_arma().to_string(),
            self.options.to_owned(),
        ]
    }

    /// The command's immediate `(output, code)`.
    pub fn call(&self, extension: &Extension) -> (String, i32) {
        let (output, code) = extension.call("decide", Some(self.args()));
        (output, code)
    }

    /// Calls `decide` and asserts it accepted the request.
    pub fn accept(&self, extension: &Extension) {
        assert_eq!(
            self.call(extension),
            ("OK".to_owned(), 0),
            "decide must return at once"
        );
    }

    /// Runs `decide` on a fresh extension and returns the first callback.
    pub fn callback(&self, wait: Duration) -> (String, String) {
        let extension = system1::init().testing();
        self.accept(&extension);
        next_callback(&extension, wait)
    }
}

/// The next callback as `(function, data)`.
pub fn next_callback(extension: &Extension, wait: Duration) -> (String, String) {
    let handled: Handled<(String, String), ()> = extension.callback_handler(
        |name, func, data| {
            assert_eq!(name, "system1");
            let data = data.map(|d| d.to_string()).unwrap_or_default();
            Handled::Ok((func.to_owned(), data))
        },
        wait,
    );
    match handled {
        Handled::Ok(v) => v,
        other => panic!("no callback received: {other:?}"),
    }
}

/// A `decision` callback's data, parsed; panics on an `error` callback.
pub struct Decision {
    pub id: u64,
    pub choice: String,
    pub probabilities: Vec<(String, f64)>,
    pub confidence: f64,
}

pub fn parse_decision((func, data): (String, String)) -> Decision {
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

/// Whether any callback arrives within `wait`.
pub fn any_callback(extension: &Extension, wait: Duration) -> bool {
    let handled: Handled<(), ()> = extension.callback_handler(|_, _, _| Handled::Ok(()), wait);
    !matches!(handled, Handled::Timeout)
}
