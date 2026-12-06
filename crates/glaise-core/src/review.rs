//! How the marks of a quality review become one mark out of 100.
//!
//! The rule comes from the prototype, where it was tuned on real results: the mean of the
//! criteria, weighted, says how good the result looks overall, and one serious defect must not be
//! drowned in good marks elsewhere. So the worst defect caps the mark.

use glaise_protocol::review::{CriterionMark, Defect, MAX_MARK, Severity};

/// Highest overall mark of a result with a major defect.
pub const MAJOR_CAP: u8 = 65;
/// Highest overall mark of a result with a blocking defect.
pub const BLOCKING_CAP: u8 = 35;

/// The overall mark, from 0 to 100.
///
/// Criteria without a mark do not apply and are left out of the mean. With no mark at all the
/// model judged nothing, and the mark is 0.
pub fn score(criteria: &[CriterionMark], defects: &[Defect]) -> u8 {
    let marked = criteria.iter().filter_map(|c| c.mark.map(|mark| (mark.min(MAX_MARK), c.weight)));
    let (total, weight) = marked.fold((0u32, 0u32), |(total, weight), (mark, w)| {
        (total + u32::from(mark) * u32::from(w), weight + u32::from(w))
    });
    if weight == 0 {
        return 0;
    }
    // A weighted mean of marks out of 10, brought to 100 and rounded to the nearest whole mark.
    let mean =
        ((total * 100 + weight * u32::from(MAX_MARK) / 2) / (weight * u32::from(MAX_MARK))) as u8;
    mean.min(cap(defects))
}

fn cap(defects: &[Defect]) -> u8 {
    let has = |severity| defects.iter().any(|d| d.severity == severity);
    if has(Severity::Blocking) {
        BLOCKING_CAP
    } else if has(Severity::Major) {
        MAJOR_CAP
    } else {
        100
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn criterion(weight: u8, mark: Option<u8>) -> CriterionMark {
        CriterionMark { key: "any".into(), weight, mark, finding: String::new() }
    }

    fn defect(severity: Severity) -> Defect {
        Defect { severity, description: "something".into() }
    }

    #[test]
    fn the_mark_is_the_weighted_mean_out_of_100() {
        let criteria = [criterion(3, Some(10)), criterion(1, Some(6))];
        assert_eq!(score(&criteria, &[]), 90);
        assert_eq!(score(&[criterion(2, Some(10))], &[]), 100);
        assert_eq!(score(&[criterion(2, Some(0))], &[]), 0);
    }

    #[test]
    fn the_mean_is_rounded_to_the_nearest_mark() {
        // 8.5 out of 10, then 8.25: halves go up.
        let high = [criterion(3, Some(9)), criterion(3, Some(9)), criterion(6, Some(8))];
        assert_eq!(score(&high, &[]), 85);
        let criteria = [criterion(3, Some(9)), criterion(1, Some(6))];
        assert_eq!(score(&criteria, &[]), 83); // 8.25 → 82.5 → 83
    }

    #[test]
    fn a_criterion_that_does_not_apply_is_left_out() {
        let criteria = [criterion(3, None), criterion(2, Some(8))];
        assert_eq!(score(&criteria, &[]), 80);
        assert_eq!(score(&[criterion(3, None)], &[]), 0);
        assert_eq!(score(&[], &[]), 0);
    }

    #[test]
    fn the_worst_defect_caps_the_mark() {
        let perfect = [criterion(1, Some(10))];
        assert_eq!(score(&perfect, &[defect(Severity::Minor)]), 100);
        assert_eq!(score(&perfect, &[defect(Severity::Major)]), MAJOR_CAP);
        let both = [defect(Severity::Major), defect(Severity::Blocking)];
        assert_eq!(score(&perfect, &both), BLOCKING_CAP);
        // A cap never raises a low mark.
        assert_eq!(score(&[criterion(1, Some(2))], &[defect(Severity::Major)]), 20);
    }

    #[test]
    fn a_mark_above_the_scale_counts_as_the_top_of_the_scale() {
        assert_eq!(score(&[criterion(1, Some(200))], &[]), 100);
    }
}
