//! `image.review`: hands back one of three ready-made reviews of a picture.
//!
//! Nothing looks at the picture. Which review comes back depends only on the path of the file,
//! so the same picture always gets the same one, and a demo shows a good result, a result with a
//! detail to look at and a result with a serious defect. The texts are always in English: the
//! review says so in its `language`, whatever was asked for.

use std::io;
use std::path::Path;

use glaise_core::review::score;
use glaise_protocol::review::{CriterionMark, Defect, REVIEW_KEY, Review, Severity};
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::{Output, SimulatedFailure, Stage, fnv1a, safe_relative};

pub const TASK: &str = "image.review";
pub const MODEL: &str = "qwen3.5-9b";

/// The criteria of the real judge for a picture, with their weights.
const CRITERIA: [(&str, u8); 5] =
    [("anatomy", 3), ("structure", 3), ("cleanliness", 2), ("fidelity", 2), ("ready_for_3d", 2)];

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
        metadata.insert(REVIEW_KEY.into(), serde_json::to_value(review_of(&self.image))?);
        metadata.insert("source_image".into(), json!(self.image));
        Ok(Output { artefacts: Vec::new(), metadata })
    }
}

pub fn stages() -> Vec<Stage> {
    vec![
        Stage { name: "looking", label: "Looking at the picture", steps: 0, millis: 700 },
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

/// One ready-made opinion: a mark per criterion, in the order of [`CRITERIA`], and its defects.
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

fn review_of(image: &str) -> Review {
    let opinion = &OPINIONS[(fnv1a(image) % OPINIONS.len() as u64) as usize];
    let criteria: Vec<CriterionMark> = CRITERIA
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
        description: "A simulated review: nothing looked at this picture.".into(),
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
        assert_eq!(review_of("jobs/a/image.svg"), review_of("jobs/a/image.svg"));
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
