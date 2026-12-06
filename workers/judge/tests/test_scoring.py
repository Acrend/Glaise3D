"""The overall mark, and the reading of the model's answer."""

from __future__ import annotations

import json

from conftest import GOOD_ANSWER

from glaise_judge.criteria import criteria_for
from glaise_judge.scoring import BLOCKING_CAP, MAJOR_CAP, review_from, score
from glaise_worker.protocol import CriterionMark, Defect


def criterion(weight: int, mark: int | None) -> CriterionMark:
    return CriterionMark(key="any", weight=weight, mark=mark, finding="")


def defect(severity: str) -> Defect:
    return Defect(severity=severity, description="something")


# The examples below are those of crates/glaise-core/src/review.rs: both sides must agree.


def test_the_mark_is_the_weighted_mean_out_of_100():
    assert score([criterion(3, 10), criterion(1, 6)], []) == 90
    assert score([criterion(2, 10)], []) == 100
    assert score([criterion(2, 0)], []) == 0


def test_the_mean_is_rounded_to_the_nearest_mark():
    assert score([criterion(3, 9), criterion(3, 9), criterion(6, 8)], []) == 85
    assert score([criterion(3, 9), criterion(1, 6)], []) == 83  # 82.5: halves go up


def test_a_criterion_that_does_not_apply_is_left_out():
    assert score([criterion(3, None), criterion(2, 8)], []) == 80
    assert score([criterion(3, None)], []) == 0
    assert score([], []) == 0


def test_the_worst_defect_caps_the_mark():
    perfect = [criterion(1, 10)]
    assert score(perfect, [defect("minor")]) == 100
    assert score(perfect, [defect("major")]) == MAJOR_CAP
    assert score(perfect, [defect("major"), defect("blocking")]) == BLOCKING_CAP
    assert score([criterion(1, 2)], [defect("major")]) == 20  # a cap never raises a mark


def test_a_mark_above_the_scale_counts_as_the_top_of_the_scale():
    assert score([criterion(1, 200)], []) == 100


def test_an_answer_becomes_a_review_with_the_weights_of_the_criteria():
    review = review_from(GOOD_ANSWER, "fr")
    assert [(c.key, c.weight, c.mark) for c in review.criteria] == [
        ("anatomy", 3, None),
        ("structure", 3, 9),
        ("cleanliness", 2, 9),
        ("fidelity", 2, 8),
        ("ready_for_3d", 2, 9),
    ]
    assert review.score == 88
    assert (review.language, review.summary) == ("fr", "Ready for 3D.")
    assert review.criteria[1].finding == "Handle, spout and lid are whole."


def test_what_is_missing_or_malformed_in_an_answer_is_left_out():
    answer = {
        "criteria": {"structure": {"mark": "nine"}, "cleanliness": {"mark": 14.7}, "fidelity": 3},
        "defects": [
            {"severity": "major", "description": "  The spout is cut.  "},
            {"severity": "fatal", "description": "Unknown severity."},
            {"severity": "minor", "description": "   "},
            "not a defect",
        ],
        "summary": 12,
    }
    review = review_from(answer, "en")
    assert [c.mark for c in review.criteria] == [None, None, 10, None, None]
    assert [(d.severity, d.description) for d in review.defects] == [
        ("major", "The spout is cut."),
        ("minor", "Unknown severity."),
    ]
    assert (review.summary, review.description) == ("", "")
    assert review.score == MAJOR_CAP


def test_a_mark_that_is_not_a_finite_number_is_no_mark():
    # The server should keep the answer to the schema; one that does not may write these.
    text = '{"criteria": {"structure": {"mark": NaN}, "cleanliness": {"mark": Infinity}, '
    text += '"fidelity": {"mark": 1e999}, "ready_for_3d": {"mark": 8}}}'
    review = review_from(json.loads(text), "en")
    assert [c.mark for c in review.criteria] == [None, None, None, None, 8]


def test_a_criterion_the_model_was_not_asked_about_has_no_mark_whatever_it_says():
    review = review_from(GOOD_ANSWER, "en", criteria_for(None))
    fidelity = next(c for c in review.criteria if c.key == "fidelity")
    assert (fidelity.mark, fidelity.finding, fidelity.weight) == (None, "", 2)
    assert len(review.criteria) == 5
    assert review.score == 90  # the mean of 9, 9 and 9, without the 8 of fidelity


def test_an_empty_answer_is_a_review_that_judged_nothing():
    review = review_from({}, "en")
    assert review.score == 0 and review.defects == []
    assert all(c.mark is None for c in review.criteria)
