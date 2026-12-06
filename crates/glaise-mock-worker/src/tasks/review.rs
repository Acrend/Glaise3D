//! `image.review` and `model.review`: hand back one of three ready-made reviews of a picture,
//! or of a 3D model on the board of its views.
//!
//! Nothing looks at the file. Which review comes back depends only on its path, so the same
//! picture always gets the same one, and a demo shows a good result, a result with a detail to
//! look at and a result with a serious defect. The texts are always in English: the review
//! says so in its `language`, whatever was asked for.

use std::io;
use std::path::Path;

use glaise_core::review::score;
use glaise_protocol::review::{CriterionMark, Defect, REVIEW_KEY, Review, Severity};
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::{Output, SimulatedFailure, Stage, fnv1a, safe_relative};

pub const TASK: &str = "image.review";
pub const MODEL_TASK: &str = "model.review";
pub const MODEL: &str = "qwen3.5-9b";

/// The criteria of the real judge for a picture, with their weights.
const CRITERIA: [(&str, u8); 5] =
    [("anatomy", 3), ("structure", 3), ("cleanliness", 2), ("fidelity", 2), ("ready_for_3d", 2)];
/// The criteria of the real judge for a 3D model, with their weights.
const MODEL_CRITERIA: [(&str, u8); 5] =
    [("geometry", 3), ("all_sides", 3), ("anatomy", 2), ("fidelity", 2), ("textures", 2)];

const LANGUAGES: [&str; 2] = ["en", "fr"];

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Params {
    /// Path of an image artefact, relative to the data directory.
    image: String,
    /// What the picture was asked to show, when it was generated from a prompt.
    #[allow(dead_code)] // accepted like the real worker does; the simulation has no use for it
    request: Option<String>,
    language: Option<String>,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl Params {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if let Some(language) = &params.language
            && !LANGUAGES.contains(&language.as_str())
        {
            return Err(format!("`language` must be one of en, fr, got {language}"));
        }
        let image = safe_relative(&params.image).map_err(|e| format!("`image`: {e}"))?;
        if !data_dir.join(image).is_file() {
            return Err(format!("`image`: no file `{}` in the data directory", params.image));
        }
        Ok(params)
    }

    pub fn write(&self) -> io::Result<Output> {
        let mut metadata = Map::new();
        let review = review_of(&self.image, &CRITERIA, &OPINIONS, "this picture");
        metadata.insert(REVIEW_KEY.into(), serde_json::to_value(review)?);
        metadata.insert("source_image".into(), json!(self.image));
        Ok(Output { artefacts: Vec::new(), metadata })
    }
}

/// Parameters of `model.review`.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModelParams {
    /// Path of the board of views of a model, relative to the data directory.
    board: String,
    /// Path of the picture the model was made from, when it is known.
    reference: Option<String>,
    #[allow(dead_code)] // accepted like the real worker does; the simulation has no use for it
    request: Option<String>,
    language: Option<String>,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl ModelParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if let Some(language) = &params.language
            && !LANGUAGES.contains(&language.as_str())
        {
            return Err(format!("`language` must be one of en, fr, got {language}"));
        }
        let files = [("board", Some(&params.board)), ("reference", params.reference.as_ref())];
        for (name, path) in files {
            let Some(path) = path else { continue };
            let file = safe_relative(path).map_err(|e| format!("`{name}`: {e}"))?;
            if !data_dir.join(file).is_file() {
                return Err(format!("`{name}`: no file `{path}` in the data directory"));
            }
        }
        Ok(params)
    }

    pub fn write(&self) -> io::Result<Output> {
        let mut metadata = Map::new();
        let mut review = review_of(&self.board, &MODEL_CRITERIA, &MODEL_OPINIONS, "this model");
        if self.reference.is_none() {
            // Like the real judge: without the picture there is nothing to be faithful to.
            for criterion in review.criteria.iter_mut().filter(|c| c.key == "fidelity") {
                criterion.mark = None;
                criterion.finding = String::new();
            }
            review.score = score(&review.criteria, &review.defects);
        }
        metadata.insert(REVIEW_KEY.into(), serde_json::to_value(review)?);
        metadata.insert("source_board".into(), json!(self.board));
        if let Some(reference) = &self.reference {
            metadata.insert("source_image".into(), json!(reference));
        }
        Ok(Output { artefacts: Vec::new(), metadata })
    }
}

pub fn model_schema() -> Value {
    json!({
        "type": "object",
        "required": ["board"],
        "additionalProperties": false,
        "properties": {
            "board": {
                "type": "string",
                "description": "Path of the board of views of a model, relative to the data directory."
            },
            "reference": {
                "type": "string",
                "description": "Path of the picture the model was made from."
            },
            "request": {
                "type": "string",
                "description": "What the model was asked to show."
            },
            "language": { "type": "string", "enum": LANGUAGES, "default": "en" },
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            }
        }
    })
}

pub fn stages() -> Vec<Stage> {
    vec![
        Stage { name: "looking", label: "Looking at what was sent", steps: 0, millis: 700 },
        Stage { name: "judging", label: "Judging each criterion", steps: 5, millis: 2500 },
    ]
}

pub fn schema() -> Value {
    json!({
        "type": "object",
        "required": ["image"],
        "additionalProperties": false,
        "properties": {
            "image": {
                "type": "string",
                "description": "Path of an image artefact, relative to the data directory."
            },
            "request": {
                "type": "string",
                "description": "What the picture was asked to show."
            },
            "language": { "type": "string", "enum": LANGUAGES, "default": "en" },
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            }
        }
    })
}

/// One ready-made opinion: a mark per criterion, in the order of the criteria it is about
/// ([`CRITERIA`] or [`MODEL_CRITERIA`]), and its defects.
struct Opinion {
    marks: [Option<u8>; 5],
    findings: [&'static str; 5],
    defects: &'static [(Severity, &'static str)],
    summary: &'static str,
}

const OPINIONS: [Opinion; 3] = [
    Opinion {
        marks: [None, Some(9), Some(9), Some(8), Some(9)],
        findings: [
            "No living being in the picture.",
            "Every part is whole and plausibly attached.",
            "Sharp, with no visible artefact.",
            "The subject and its materials match what was asked.",
            "One object, whole in the frame, on a plain background.",
        ],
        defects: &[],
        summary: "A clean picture, ready to become a 3D model.",
    },
    Opinion {
        marks: [None, Some(8), Some(7), Some(9), Some(7)],
        findings: [
            "No living being in the picture.",
            "The shape holds together.",
            "A slightly blurred area near the lower edge.",
            "The subject matches what was asked.",
            "The object is whole, with a soft shadow under it.",
        ],
        defects: &[(Severity::Minor, "A soft shadow under the object may end up in the texture.")],
        summary: "A good picture with one detail to keep an eye on.",
    },
    Opinion {
        marks: [Some(5), Some(6), Some(8), Some(7), Some(4)],
        findings: [
            "One limb looks doubled on the left side.",
            "Two parts seem fused where they should be apart.",
            "Sharp, with no visible artefact.",
            "The subject is the one asked for, with a different colour.",
            "The subject is cut by the edge of the frame.",
        ],
        defects: &[
            (Severity::Major, "The subject is cut by the right edge of the frame."),
            (Severity::Minor, "The colour differs from what was asked."),
        ],
        summary: "Usable with care: the cut edge will show on the 3D model.",
    },
];

const MODEL_OPINIONS: [Opinion; 3] = [
    Opinion {
        marks: [Some(9), Some(9), None, Some(9), Some(8)],
        findings: [
            "A full volume with no hole and no floating piece.",
            "The back and the sides are plausible.",
            "No living being.",
            "The front view matches the picture.",
            "Even colours, no visible seam.",
        ],
        defects: &[],
        summary: "A clean model from every side.",
    },
    Opinion {
        marks: [Some(8), Some(7), None, Some(8), Some(6)],
        findings: [
            "The shape holds together.",
            "The back is plainer than the front.",
            "No living being.",
            "The outline is the one of the picture.",
            "The texture is blurred on the back.",
        ],
        defects: &[(Severity::Minor, "The texture loses its detail on the back.")],
        summary: "A good model whose back deserves a look.",
    },
    Opinion {
        marks: [Some(4), Some(5), None, Some(7), Some(6)],
        findings: [
            "A thin part is broken and a piece floats beside it.",
            "The back is flat, as if pressed.",
            "No living being.",
            "The front view is close to the picture.",
            "A seam shows on one side.",
        ],
        defects: &[
            (Severity::Major, "A thin part is broken off the body."),
            (Severity::Minor, "A seam shows on one side."),
        ],
        summary: "Usable with care: the broken part will show.",
    },
];

/// The ready-made review of the file at `path`: always the same for the same path.
fn review_of(
    path: &str,
    criteria: &[(&str, u8); 5],
    opinions: &[Opinion; 3],
    what: &str,
) -> Review {
    let opinion = &opinions[(fnv1a(path) % opinions.len() as u64) as usize];
    let criteria: Vec<CriterionMark> = criteria
        .iter()
        .zip(opinion.marks.iter().zip(opinion.findings))
        .map(|(&(key, weight), (&mark, finding))| CriterionMark {
            key: key.into(),
            weight,
            mark,
            finding: finding.into(),
        })
        .collect();
    let defects: Vec<Defect> = opinion
        .defects
        .iter()
        .map(|&(severity, description)| Defect { severity, description: description.into() })
        .collect();
    Review {
        score: score(&criteria, &defects),
        criteria,
        defects,
        description: format!("A simulated review: nothing looked at {what}."),
        summary: opinion.summary.into(),
        language: "en".into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_bad_params() {
        let dir = std::env::temp_dir();
        assert!(Params::parse(&json!({}), &dir).is_err());
        assert!(Params::parse(&json!({"image": "../x.png"}), &dir).is_err());
        assert!(Params::parse(&json!({"image": "jobs/none/image.png"}), &dir).is_err());
        let file = dir.join("glaise-mock-review-test.png");
        std::fs::write(&file, b"x").unwrap();
        let name = "glaise-mock-review-test.png";
        assert!(Params::parse(&json!({"image": name, "language": "de"}), &dir).is_err());
        assert!(
            Params::parse(&json!({"image": name, "language": "fr", "request": "a"}), &dir).is_ok()
        );
        std::fs::remove_file(file).unwrap();
    }

    #[test]
    fn the_same_picture_always_gets_the_same_review() {
        let review = |path| review_of(path, &CRITERIA, &OPINIONS, "this picture");
        assert_eq!(review("jobs/a/image.svg"), review("jobs/a/image.svg"));
    }

    #[test]
    fn a_model_is_reviewed_with_its_own_criteria_and_without_fidelity_when_alone() {
        let dir = std::env::temp_dir();
        let name = "glaise-mock-model-review-test.svg";
        std::fs::write(dir.join(name), b"x").unwrap();
        assert!(ModelParams::parse(&json!({}), &dir).is_err());
        assert!(
            ModelParams::parse(&json!({"board": name, "reference": "none.png"}), &dir).is_err()
        );
        let marks = |params: Value| -> Vec<(String, Option<u8>)> {
            let output = ModelParams::parse(&params, &dir).unwrap().write().unwrap();
            let review: Review =
                serde_json::from_value(output.metadata[REVIEW_KEY].clone()).unwrap();
            assert_eq!(review.score, score(&review.criteria, &review.defects));
            review.criteria.into_iter().map(|c| (c.key, c.mark)).collect()
        };
        let with_picture = marks(json!({"board": name, "reference": name}));
        let keys: Vec<&str> = with_picture.iter().map(|(key, _)| key.as_str()).collect();
        assert_eq!(keys, ["geometry", "all_sides", "anatomy", "fidelity", "textures"]);
        assert!(with_picture[3].1.is_some());
        assert_eq!(marks(json!({"board": name}))[3].1, None);
        std::fs::remove_file(dir.join(name)).unwrap();
    }

    #[test]
    fn the_three_opinions_are_told_apart_by_their_marks() {
        let scores: Vec<u8> = OPINIONS
            .iter()
            .map(|opinion| {
                let criteria: Vec<CriterionMark> = CRITERIA
                    .iter()
                    .zip(opinion.marks)
                    .map(|(&(key, weight), mark)| CriterionMark {
                        key: key.into(),
                        weight,
                        mark,
                        finding: String::new(),
                    })
                    .collect();
                let defects: Vec<Defect> = opinion
                    .defects
                    .iter()
                    .map(|&(severity, d)| Defect { severity, description: d.into() })
                    .collect();
                score(&criteria, &defects)
            })
            .collect();
        // Good, good with a detail, capped by a major defect.
        assert_eq!(scores, [88, 78, 59]);
    }
}
