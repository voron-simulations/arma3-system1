//! Calls `decide` the way SQF does and reads back what SQF would receive.

// Each test crate uses a different subset of these helpers.
#![allow(dead_code)]

use arma_rs::{IntoArma, testing::Extension, testing::Result as Handled};
use std::time::Duration;

/// The `system1_model` CBA setting's default.
pub const MODEL: &str = "convaiinnovations/laya-multilingual";
pub const STATE: &str = "TASK SAD 400m northeast. GRP 2/8 alive, 1 wnd, hp 85%. CAS 6. AMMO 45%. CONTACTS inf 150m north.";
pub const INSTRUCTIONS: &str = "Choose the infantry group's next action given its state.";
/// As SQF's `str` renders `DECISION_OPTIONS`.
pub const OPTIONS: &str = r#"[["continue","keep the current task"],["retreat","withdraw from the contacts"],["flank","maneuver around the contacts"]]"#;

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
            url: "http://localhost:8000",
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

/// Whether any callback arrives within `wait`.
pub fn any_callback(extension: &Extension, wait: Duration) -> bool {
    let handled: Handled<(), ()> = extension.callback_handler(|_, _, _| Handled::Ok(()), wait);
    !matches!(handled, Handled::Timeout)
}
