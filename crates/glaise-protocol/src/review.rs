//! What a quality review says.
//!
//! A review is the result of a task like any other. The worker that judged a picture puts a
//! [`Review`] in the metadata of its result, under [`REVIEW_KEY`]. A review advises: nothing is
//! discarded or hidden because of it.

use serde::{Deserialize, Serialize};
use utoipa::ToSchema;

/// Key of the [`Review`] in the metadata of a review task's result.
pub const REVIEW_KEY: &str = "review";

/// Highest mark of one criterion.
pub const MAX_MARK: u8 = 10;

/// The opinion of a vision model on one result, criterion by criterion.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Review {
    /// Overall mark from 0 to 100: the weighted mean of the criteria that apply, capped by the
    /// worst defect found.
    pub score: u8,
    pub criteria: Vec<CriterionMark>,
    pub defects: Vec<Defect>,
    /// What the model says it sees, before it judges.
    pub description: String,
    /// One sentence of verdict.
    pub summary: String,
    /// Language of the texts of this review, as a two-letter code (`en`, `fr`).
    pub language: String,
}

/// The mark of one criterion.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct CriterionMark {
    /// Stable name of the criterion, for example `anatomy`. Interfaces translate it.
    pub key: String,
    /// Share of the criterion in the overall mark, relative to the other weights.
    pub weight: u8,
    /// From 0 to 10. Absent when the criterion does not apply (anatomy of a teapot).
    pub mark: Option<u8>,
    /// What the model observed for this criterion.
    pub finding: String,
}

/// Something wrong that the model can point at.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Defect {
    pub severity: Severity,
    pub description: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum Severity {
    /// Makes the result unusable for what comes next.
    Blocking,
    /// Seen at first glance.
    Major,
    /// A detail.
    Minor,
}
