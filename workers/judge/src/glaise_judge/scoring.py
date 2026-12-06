"""From the model's answer to the review the protocol carries.

The overall mark follows the rule of `glaise-core` (`crates/glaise-core/src/review.rs`), which
the simulated judge uses too: the weighted mean of the criteria that apply, brought to 100, then
capped by the worst defect. The tests of both sides share their examples.
"""

from __future__ import annotations

import math
from typing import Any

from glaise_worker.protocol import CriterionMark, Defect, Review

from .criteria import IMAGE_CRITERIA, SEVERITIES, Criterion

MAX_MARK = 10
MAJOR_CAP = 65
BLOCKING_CAP = 35


def score(criteria: list[CriterionMark], defects: list[Defect]) -> int:
    """The overall mark from 0 to 100. Criteria without a mark do not apply and are left out."""
    marked = [(min(c.mark, MAX_MARK), c.weight) for c in criteria if c.mark is not None]
    weight = sum(w for _, w in marked)
    if weight == 0:
        return 0
    total = sum(mark * w for mark, w in marked)
    # Whole numbers only, halves up: the same arithmetic as the Rust rule, to the unit.
    mean = (total * 100 + weight * MAX_MARK // 2) // (weight * MAX_MARK)
    severities = {d.severity for d in defects}
    if "blocking" in severities:
        return min(mean, BLOCKING_CAP)
    if "major" in severities:
        return min(mean, MAJOR_CAP)
    return mean


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _mark(value: Any) -> int | None:
    """A whole mark inside the scale, or None for anything that is not a number.

    Python's JSON reader accepts `NaN`, `Infinity` and `1e999`, which no whole number stands for.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return max(0, min(MAX_MARK, int(value)))


def review_from(
    answer: dict[str, Any],
    language: str,
    asked: tuple[Criterion, ...] = IMAGE_CRITERIA,
    every: tuple[Criterion, ...] = IMAGE_CRITERIA,
) -> Review:
    """Read the model's answer leniently: what is missing or malformed is left out, not fatal.

    The answer is constrained to a schema when the model writes it, so this mostly guards
    against a model or a server that does not honour the constraint. `every` criterion of what
    is judged (a picture, a 3D model) is in the review; one the model was not `asked` about has
    no mark (it did not apply), whatever the answer says.
    """
    given = answer.get("criteria")
    given = given if isinstance(given, dict) else {}
    marks = []
    for criterion in every:
        one = given.get(criterion.key) if criterion in asked else None
        one = one if isinstance(one, dict) else {}
        marks.append(
            CriterionMark(
                key=criterion.key,
                weight=criterion.weight,
                mark=_mark(one.get("mark")),
                finding=_text(one.get("finding")),
            )
        )
    defects = []
    listed = answer.get("defects")
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict) or not _text(item.get("description")):
            continue
        severity = item.get("severity")
        defects.append(
            Defect(
                # An unknown severity is kept as a detail: the description is still worth reading.
                severity=severity if severity in SEVERITIES else "minor",
                description=_text(item.get("description")),
            )
        )
    return Review(
        score=score(marks, defects),
        criteria=marks,
        defects=defects,
        description=_text(answer.get("description")),
        summary=_text(answer.get("summary")),
        language=language,
    )
