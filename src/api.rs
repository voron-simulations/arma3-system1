//! Client for the decision model endpoint, a System One compatible service
//! (`POST {base}/api/alpha/decisions`), reached through the `jev` crate.

use crate::request::DecisionRequest;
use jev::{ChoiceAnswer, State, TypeSafeClient, TypeSafeError};
use std::fmt;
use std::time::Duration;

const TIMEOUT: Duration = Duration::from_secs(10);

/// The model's answer, checked against the options it was asked about.
#[derive(Debug, Clone, PartialEq)]
pub struct Answer {
    pub choice: String,
    /// Option name and probability, in the order the options were sent.
    pub probabilities: Vec<(String, f64)>,
    pub confidence: f64,
}

#[derive(Debug, Clone, PartialEq)]
pub enum ApiError {
    Http { status: u16, detail: String },
    Transport(String),
    Parse(String),
}

impl ApiError {
    /// Status code reported to SQF; 0 for errors without an HTTP response.
    pub fn status(&self) -> u16 {
        match self {
            ApiError::Http { status, .. } => *status,
            ApiError::Transport(_) | ApiError::Parse(_) => 0,
        }
    }

    pub fn detail(&self) -> String {
        match self {
            ApiError::Http { detail, .. } => detail.clone(),
            ApiError::Transport(m) => format!("transport error: {m}"),
            ApiError::Parse(m) => format!("invalid response: {m}"),
        }
    }
}

impl fmt::Display for ApiError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ApiError::Http { status, detail } => write!(f, "HTTP {status}: {detail}"),
            _ => f.write_str(&self.detail()),
        }
    }
}

impl std::error::Error for ApiError {}

impl From<TypeSafeError> for ApiError {
    fn from(e: TypeSafeError) -> Self {
        match e {
            TypeSafeError::Api { status, message } => ApiError::Http {
                status,
                detail: extract_detail(&message),
            },
            TypeSafeError::InvalidResponse(m) => ApiError::Parse(m),
            e @ TypeSafeError::UnexpectedAnswer { .. } => ApiError::Parse(e.to_string()),
            // Key errors cannot occur: the client is built keyless.
            e => ApiError::Transport(e.to_string()),
        }
    }
}

/// Rejects an answer that picks an option SQF did not offer or leaves one
/// without a probability, so SQF only ever sees its own option names.
fn check_answer(request: &DecisionRequest, answer: ChoiceAnswer) -> Result<Answer, ApiError> {
    let options = request.options();
    if !options.iter().any(|(name, _)| *name == answer.choice) {
        return Err(ApiError::Parse(format!(
            "unknown choice {:?}",
            answer.choice
        )));
    }
    let probabilities = options
        .iter()
        .map(|(name, _)| {
            answer
                .probabilities
                .get(name)
                .map(|p| (name.clone(), *p))
                .ok_or_else(|| ApiError::Parse(format!("no probability for {name:?}")))
        })
        .collect::<Result<_, _>>()?;
    Ok(Answer {
        choice: answer.choice,
        probabilities,
        confidence: answer.confidence,
    })
}

/// jev reports the response body (compact JSON, or a JSON string for a
/// non-JSON body) when it finds no top-level `message`. The service nests
/// its message as `{"error": {"message": ...}}`; FastAPI validation failures
/// use `detail`, which may be an array.
fn extract_detail(body: &str) -> String {
    match serde_json::from_str::<serde_json::Value>(body) {
        Ok(serde_json::Value::String(s)) => s,
        Ok(serde_json::Value::Object(mut o)) => {
            if let Some(serde_json::Value::String(m)) = o
                .get_mut("error")
                .and_then(|e| e.as_object_mut())
                .and_then(|e| e.remove("message"))
            {
                return m;
            }
            match o.remove("detail") {
                Some(serde_json::Value::String(s)) => s,
                Some(other) => other.to_string(),
                None => body.to_owned(),
            }
        }
        _ => body.to_owned(),
    }
}

/// Shared by every `decide` call so connections are pooled. Endpoint and
/// model are left empty here because SQF supplies both with each request.
pub fn new_client() -> Result<TypeSafeClient, ApiError> {
    Ok(TypeSafeClient::local("", "")?.with_timeout(TIMEOUT))
}

pub fn decide(client: &TypeSafeClient, request: &DecisionRequest) -> Result<Answer, ApiError> {
    let criteria: Vec<(&str, &str)> = request
        .options()
        .iter()
        .map(|(name, description)| (name.as_str(), description.as_str()))
        .collect();
    let answer = client
        .clone()
        .with_endpoint(request.endpoint())
        .with_model(request.model())
        .choose(
            &State::text(request.state()),
            request.instructions(),
            &criteria,
        )?;
    check_answer(request, answer)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::request::InvalidRequest;
    use std::error::Error;

    fn request() -> Result<DecisionRequest, InvalidRequest> {
        DecisionRequest::new(
            "http://h",
            "m".into(),
            "TASK none.".into(),
            "Pick one.".into(),
            ["continue", "retreat", "flank"]
                .map(|n| (n.to_owned(), String::new()))
                .into(),
        )
    }

    fn answer(choice: &str, probs: &[(&str, f64)]) -> ChoiceAnswer {
        ChoiceAnswer {
            choice: choice.to_owned(),
            probabilities: probs.iter().map(|(k, v)| ((*k).to_owned(), *v)).collect(),
            confidence: 0.14,
        }
    }

    // Alphabetical, as the service's map arrives, to show the reordering.
    const PROBS: [(&str, f64); 3] = [("continue", 0.2), ("flank", 0.5), ("retreat", 0.3)];

    #[test]
    fn keeps_option_order() -> Result<(), Box<dyn Error>> {
        let a = check_answer(&request()?, answer("flank", &PROBS))?;
        assert_eq!(a.choice, "flank");
        assert_eq!(
            a.probabilities,
            [("continue", 0.2), ("retreat", 0.3), ("flank", 0.5)]
                .map(|(n, p)| (n.to_owned(), p))
                .to_vec()
        );
        assert_eq!(a.confidence, 0.14);
        Ok(())
    }

    #[test]
    fn ignores_probabilities_of_unoffered_options() -> Result<(), Box<dyn Error>> {
        let mut probs = PROBS.to_vec();
        probs.push(("charge", 0.0));
        let a = check_answer(&request()?, answer("flank", &probs))?;
        assert_eq!(a.probabilities.len(), 3);
        Ok(())
    }

    #[test]
    fn unknown_choice_is_parse_error() -> Result<(), Box<dyn Error>> {
        assert!(matches!(
            check_answer(&request()?, answer("charge", &PROBS)),
            Err(ApiError::Parse(_))
        ));
        Ok(())
    }

    #[test]
    fn missing_probability_is_parse_error() -> Result<(), Box<dyn Error>> {
        assert!(matches!(
            check_answer(&request()?, answer("flank", &PROBS[..2])),
            Err(ApiError::Parse(_))
        ));
        Ok(())
    }

    #[test]
    fn detail_nested_error_message() {
        let body = r#"{"error":{"code":400,"message":"question 'decision' needs 5000 tokens"}}"#;
        assert_eq!(
            extract_detail(body),
            "question 'decision' needs 5000 tokens"
        );
    }

    #[test]
    fn detail_string() {
        assert_eq!(extract_detail(r#"{"detail":"too long"}"#), "too long");
    }

    #[test]
    fn detail_array_is_compact_json() {
        let body = r#"{"detail": [ {"loc": ["body", "state"], "msg": "field required"} ]}"#;
        assert_eq!(
            extract_detail(body),
            r#"[{"loc":["body","state"],"msg":"field required"}]"#
        );
    }

    #[test]
    fn detail_non_json_is_raw_body() {
        assert_eq!(extract_detail("Bad Gateway"), "Bad Gateway");
        assert_eq!(extract_detail(r#""boom""#), "boom");
        assert_eq!(extract_detail(r#"{"other":1}"#), r#"{"other":1}"#);
    }

    #[test]
    fn status_is_zero_without_http_response() {
        assert_eq!(ApiError::Transport("x".into()).status(), 0);
        assert_eq!(ApiError::Parse("x".into()).status(), 0);
        assert_eq!(
            ApiError::Http {
                status: 400,
                detail: String::new()
            }
            .status(),
            400
        );
    }
}
