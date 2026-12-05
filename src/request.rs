//! A decision request as SQF sends it. Construction validates it, so only a
//! well-formed request ever reaches the decision service.

use std::collections::HashSet;
use std::fmt;

/// Path of the System One decisions endpoint under the configured base URL.
pub const DECISIONS_PATH: &str = "/api/alpha/decisions";

/// Fewer options than this leaves the model nothing to decide.
const MIN_OPTIONS: usize = 2;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum InvalidRequest {
    Endpoint(String),
    EmptyModel,
    EmptyState,
    EmptyInstructions,
    TooFewOptions(usize),
    EmptyOptionName,
    DuplicateOption(String),
}

impl fmt::Display for InvalidRequest {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            InvalidRequest::Endpoint(url) => {
                write!(f, "endpoint {url:?} is not an http(s) URL")
            }
            InvalidRequest::EmptyModel => f.write_str("model is empty"),
            InvalidRequest::EmptyState => f.write_str("state is empty"),
            InvalidRequest::EmptyInstructions => f.write_str("instructions are empty"),
            InvalidRequest::TooFewOptions(n) => {
                write!(f, "{n} option(s) given, at least {MIN_OPTIONS} needed")
            }
            InvalidRequest::EmptyOptionName => f.write_str("an option has an empty name"),
            InvalidRequest::DuplicateOption(name) => write!(f, "option {name:?} is repeated"),
        }
    }
}

impl std::error::Error for InvalidRequest {}

/// A choice question, the state it is asked about, and which service and
/// model to ask.
#[derive(Debug, Clone, PartialEq)]
pub struct DecisionRequest {
    endpoint: String,
    model: String,
    state: String,
    instructions: String,
    options: Vec<(String, String)>,
}

impl DecisionRequest {
    /// `options` are name/description pairs; their order is the order the
    /// answer's probabilities come back in.
    pub fn new(
        base_url: &str,
        model: String,
        state: String,
        instructions: String,
        options: Vec<(String, String)>,
    ) -> Result<Self, InvalidRequest> {
        let endpoint = endpoint(base_url)?;
        if model.trim().is_empty() {
            return Err(InvalidRequest::EmptyModel);
        }
        if state.trim().is_empty() {
            return Err(InvalidRequest::EmptyState);
        }
        if instructions.trim().is_empty() {
            return Err(InvalidRequest::EmptyInstructions);
        }
        if options.len() < MIN_OPTIONS {
            return Err(InvalidRequest::TooFewOptions(options.len()));
        }
        let mut seen = HashSet::new();
        for (name, _) in &options {
            if name.trim().is_empty() {
                return Err(InvalidRequest::EmptyOptionName);
            }
            if !seen.insert(name.as_str()) {
                return Err(InvalidRequest::DuplicateOption(name.clone()));
            }
        }
        Ok(Self {
            endpoint,
            model,
            state,
            instructions,
            options,
        })
    }

    pub fn endpoint(&self) -> &str {
        &self.endpoint
    }

    pub fn model(&self) -> &str {
        &self.model
    }

    pub fn state(&self) -> &str {
        &self.state
    }

    pub fn instructions(&self) -> &str {
        &self.instructions
    }

    /// Name/description pairs in the order SQF sent them.
    pub fn options(&self) -> &[(String, String)] {
        &self.options
    }
}

/// The decisions URL under `base_url`, which SQF supplies as a CBA setting.
fn endpoint(base_url: &str) -> Result<String, InvalidRequest> {
    let base = base_url.trim().trim_end_matches('/');
    let host = base
        .strip_prefix("http://")
        .or_else(|| base.strip_prefix("https://"));
    match host {
        Some(h) if !h.is_empty() => Ok(format!("{base}{DECISIONS_PATH}")),
        _ => Err(InvalidRequest::Endpoint(base_url.to_owned())),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn options(names: &[&str]) -> Vec<(String, String)> {
        names
            .iter()
            .map(|n| ((*n).to_owned(), format!("do {n}")))
            .collect()
    }

    fn request(
        url: &str,
        state: &str,
        instructions: &str,
        names: &[&str],
    ) -> Result<DecisionRequest, InvalidRequest> {
        DecisionRequest::new(
            url,
            "m".to_owned(),
            state.to_owned(),
            instructions.to_owned(),
            options(names),
        )
    }

    #[test]
    fn accepts_well_formed_request() -> Result<(), InvalidRequest> {
        let r = request("http://h:8000", "TASK none.", "Pick one.", &["a", "b"])?;
        assert_eq!(r.endpoint(), "http://h:8000/api/alpha/decisions");
        assert_eq!(r.model(), "m");
        assert_eq!(r.state(), "TASK none.");
        assert_eq!(r.instructions(), "Pick one.");
        assert_eq!(r.options(), options(&["a", "b"]).as_slice());
        Ok(())
    }

    #[test]
    fn endpoint_appends_path_once() -> Result<(), InvalidRequest> {
        for (url, expected) in [
            ("http://h:8000", "http://h:8000/api/alpha/decisions"),
            ("http://h:8000/", "http://h:8000/api/alpha/decisions"),
            (" https://h/ ", "https://h/api/alpha/decisions"),
        ] {
            assert_eq!(request(url, "s", "i", &["a", "b"])?.endpoint(), expected);
        }
        Ok(())
    }

    #[test]
    fn rejects_non_http_endpoint() {
        for url in ["", "localhost:8000", "ftp://h", "http://", "https:///"] {
            assert_eq!(
                request(url, "s", "i", &["a", "b"]),
                Err(InvalidRequest::Endpoint(url.to_owned())),
                "{url:?}"
            );
        }
    }

    #[test]
    fn rejects_blank_model() {
        assert_eq!(
            DecisionRequest::new(
                "http://h",
                " ".into(),
                "s".into(),
                "i".into(),
                options(&["a", "b"])
            ),
            Err(InvalidRequest::EmptyModel)
        );
    }

    #[test]
    fn rejects_blank_state() {
        assert_eq!(
            request("http://h", " ", "i", &["a", "b"]),
            Err(InvalidRequest::EmptyState)
        );
    }

    #[test]
    fn rejects_blank_instructions() {
        assert_eq!(
            request("http://h", "s", "", &["a", "b"]),
            Err(InvalidRequest::EmptyInstructions)
        );
    }

    #[test]
    fn rejects_fewer_than_two_options() {
        assert_eq!(
            request("http://h", "s", "i", &["a"]),
            Err(InvalidRequest::TooFewOptions(1))
        );
        assert_eq!(
            request("http://h", "s", "i", &[]),
            Err(InvalidRequest::TooFewOptions(0))
        );
    }

    #[test]
    fn rejects_blank_option_name() {
        assert_eq!(
            request("http://h", "s", "i", &["a", " "]),
            Err(InvalidRequest::EmptyOptionName)
        );
    }

    #[test]
    fn rejects_duplicate_option() {
        assert_eq!(
            request("http://h", "s", "i", &["a", "b", "a"]),
            Err(InvalidRequest::DuplicateOption("a".into()))
        );
    }

    #[test]
    fn errors_name_the_problem() {
        assert_eq!(
            InvalidRequest::TooFewOptions(1).to_string(),
            "1 option(s) given, at least 2 needed"
        );
        assert_eq!(
            InvalidRequest::Endpoint("x".into()).to_string(),
            "endpoint \"x\" is not an http(s) URL"
        );
    }
}
