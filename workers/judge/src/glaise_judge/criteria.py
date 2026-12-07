"""What the judge looks for in a picture or in a 3D model, and how it is asked.

The criteria and their weights come from the prototype, where they were tuned on real results.
Their wording does not: worded as the ideal ("no blur, no noise"), with a scale that only said
what a 10 is, the default judge copied the criterion back as its finding and marked 10 pictures
that were blurred, cut by the frame or given a second head. Each criterion now names the flaws to
look for, and the scale gives examples of low marks. They are written in English; the model is
told in which language to write its own texts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SEVERITIES = ("blocking", "major", "minor")
LANGUAGES = {"en": "English", "fr": "French"}


@dataclass(frozen=True)
class Criterion:
    key: str  # the stable name the protocol carries; interfaces translate it
    weight: int  # its share in the overall mark
    what: str  # what the model must check


IMAGE_CRITERIA = (
    Criterion(
        "anatomy",
        3,
        "For a character, an animal or a creature. Count the heads, arms, legs, hands, fingers, "
        "eyes and ears. Look for a head, limb or finger too many or missing, a deformed face, a "
        "limb attached in the wrong place, proportions that do not hold together. Its mark is "
        "null when the picture shows no living being and no character.",
    ),
    Criterion(
        "structure",
        3,
        "Look for parts fused, duplicated, floating or passing through each other, a symmetry "
        "broken, a functional part incomplete (handle, wheel, hinge, foot).",
    ),
    Criterion(
        "cleanliness",
        2,
        "Look for blur, noise or grain, smeared areas, incoherent textures, compression blocks, "
        "unreadable text, a watermark.",
    ),
    Criterion(
        "fidelity",
        2,
        "Compare with the description: a subject, material, colour, accessory or style that is "
        "not the one asked for, or is missing.",
    ),
    Criterion(
        "ready_for_3d",
        2,
        "The picture must show one single subject, whole, large in the frame, on a plain "
        "background, seen from an angle that shows its volume. Look for a second subject, a "
        "subject cut by the edge of the frame (feet, legs, head or hands outside the picture), "
        "a subject small in the frame, a busy background, a strong cast shadow, a view that "
        "hides the volume.",
    ),
)


# A 3D model is judged on the board of its views (see the shape worker's `views.py`): six views
# with its colours, then the same six in plain clay.
MODEL_CRITERIA = (
    Criterion(
        "geometry",
        3,
        "On the clay views, look for holes, missing parts, floating pieces, fused or bumpy "
        "surfaces, broken thin parts, a volume flattened instead of full.",
    ),
    Criterion(
        "all_sides",
        3,
        "On the back and side views, look for a face or a pattern of the front copied onto the "
        "back, a hollow or flat back, details of the front stuck onto the sides.",
    ),
    Criterion(
        "anatomy",
        2,
        "For a character, an animal or a creature. Count the heads, limbs, fingers and eyes "
        "from every side; look for one too many or missing. Its mark is null when the model "
        "shows no living being and no character.",
    ),
    Criterion(
        "fidelity",
        2,
        "Compare the front view with the reference picture: a subject, outline, proportion or "
        "part that is not the one in the picture, or is missing.",
    ),
    Criterion(
        "textures",
        2,
        "On the coloured views, look for wrong colours, visible seams, smears, empty or "
        "stretched areas, blurred details on the back.",
    ),
)


# How a mark is given. The examples anchor the low end of the scale: without them the models
# marked clearly flawed pictures (blurred, cut by the frame, a second head) 9 or 10. The example
# about fidelity is left out when fidelity is not asked about (no description, no reference): it
# would invite a fidelity defect, and a defect caps the mark. The others stay even where their
# criterion is not in the form, because the default judge is sensitive to the slightest change
# of these words: removing the example about geometry from the review of a picture made it miss
# a noisy picture and a busy background again.
LOW_MARKS = (
    ("cleanliness", "a blurred or noisy picture: cleanliness 0-3"),
    (
        "ready_for_3d",
        "a subject cut by the frame, two subjects or a busy background: ready_for_3d 0-3",
    ),
    ("anatomy", "a second head or a missing arm: anatomy 0-2"),
    ("fidelity", "another subject than the one asked for: fidelity 0-2"),
    ("geometry", "a hole through the body or the legs missing: geometry 0-3"),
)


def scale(criteria: tuple[Criterion, ...]) -> str:
    """How to mark `criteria`, the criteria the model is asked about."""
    asked = {c.key for c in criteria}
    examples = "; ".join(text for key, text in LOW_MARKS if key != "fidelity" or key in asked)
    return (
        "Mark each criterion from the flaws you found for it, not from an impression of the "
        "whole: 10 = you looked for every flaw it lists and there is none; 7-9 = only small "
        "details; 4-6 = a flaw anyone notices; 0-3 = a flaw that makes the result unusable on "
        f"this criterion. Examples: {examples}. A flaw that makes a criterion worth 0-3 is also "
        "listed in the defects as blocking, one that makes it worth 4-6 as major."
    )


def model_criteria_for(reference: bool) -> tuple[Criterion, ...]:
    """The criteria the model is asked about for a 3D model, shown with its picture or not.

    Without the picture the model was made from, there is nothing to be faithful to.
    """
    return tuple(c for c in MODEL_CRITERIA if reference or c.key != "fidelity")


def criteria_for(request: str | None) -> tuple[Criterion, ...]:
    """The criteria the model is asked about for this picture.

    Without a description there is nothing to be faithful to. The model is not asked then: asked
    anyway, it marked the fidelity to a description it did not have.
    """
    return tuple(c for c in IMAGE_CRITERIA if request or c.key != "fidelity")


def system_prompt(language: str, criteria: tuple[Criterion, ...] = IMAGE_CRITERIA) -> str:
    """What the model is for, and how it marks the `criteria` it is asked about."""
    return (
        "You are a quality controller for 3D assets generated by AI. Your job is to find what "
        "is wrong: most generated results have flaws, and a review that finds none when there "
        "are some is useless. You describe only what you actually see. You explicitly count "
        "heads, limbs, fingers and eyes when there are any. A defect is an observable, located "
        'fact ("the left hand has six fingers"), never an impression. '
        f"{scale(criteria)} "
        "Answer only with the JSON that is asked for. Write every text of your answer in "
        f"{LANGUAGES[language]}."
    )


def image_prompt(request: str | None) -> str:
    lines = ["Here is a generated picture, meant to be the reference of a 3D model."]
    if request:
        lines.append(f'Description that was asked for: "{request}"')
    else:
        lines.append("No description was given with it.")
    seen = (
        "what you see, counting heads, limbs, fingers and eyes if there are any, and naming "
        "any part of the subject that is outside the frame"
    )
    return "\n".join([*lines, *_form(criteria_for(request), seen)])


def model_prompt(request: str | None, reference: bool) -> str:
    """The question about a 3D model. With `reference`, the first picture sent is the picture
    the model was made from and the second is the board; without, the board comes alone."""
    if reference:
        lines = [
            "Here is a 3D model generated from a reference picture. The first picture is the "
            "reference. The second is a board that shows the model from six sides, each view "
            "with its name in the corner: first with its colours (two rows of three views), "
            "then in grey clay to judge the shape (two more rows)."
        ]
    else:
        lines = [
            "Here is a generated 3D model, on a board that shows it from six sides, each view "
            "with its name in the corner: first with its colours (two rows of three views), "
            "then in grey clay to judge the shape (two more rows)."
        ]
    lines.append(
        "Look at the views one by one, the back and the sides in particular"
        + (", and compare the front view with the reference picture." if reference else ".")
    )
    if request:
        lines.append(f'Description of the object: "{request}"')
    seen = (
        "what the views of the board show, view by view, and not what "
        + ("the reference picture shows" if reference else "the description says")
        + ": count heads, limbs, fingers and eyes in them, and name what is missing, broken "
        "or different from one view to another"
    )
    return "\n".join([*lines, *_form(model_criteria_for(reference), seen)])


def _form(criteria: tuple[Criterion, ...], seen: str) -> list[str]:
    """How to fill the answer in: the same form whatever is judged; `seen` says what the
    description is about."""
    lines = [f'\nStart with "description": {seen}.']
    lines.append(
        'Then, for each criterion, write in "finding" the flaws you found for it, each with '
        'where it is, or "none" when you looked and there is none; do not repeat the words of '
        'the criterion. Then give its "mark" from 0 to 10. Where a criterion says that its '
        'mark is null, "mark" is the JSON value null, not a number: a criterion that does not '
        "apply must not count as a perfect one."
    )
    lines.extend(f"- {c.key}: {c.what}" for c in criteria)
    lines.append(
        '\nIn "defects", list each defect you found with its severity: blocking (makes the '
        "result unusable), major (seen at first glance), minor (a detail). An empty list only "
        "when every finding is none."
    )
    lines.append('"summary": one sentence of verdict.')
    return lines


def answer_schema(criteria: tuple[Criterion, ...]) -> dict[str, Any]:
    """The JSON Schema the model's answer is constrained to.

    The description comes first on purpose: the model says what it sees before it judges.
    """
    mark = {"anyOf": [{"type": "integer", "minimum": 0, "maximum": 10}, {"type": "null"}]}
    criterion = {
        "type": "object",
        "additionalProperties": False,
        "required": ["finding", "mark"],
        "properties": {"finding": {"type": "string", "maxLength": 450}, "mark": mark},
    }
    defect = {
        "type": "object",
        "additionalProperties": False,
        "required": ["severity", "description"],
        "properties": {
            "severity": {"type": "string", "enum": list(SEVERITIES)},
            "description": {"type": "string", "maxLength": 300},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["description", "criteria", "defects", "summary"],
        "properties": {
            "description": {"type": "string", "maxLength": 700},
            "criteria": {
                "type": "object",
                "additionalProperties": False,
                "required": [c.key for c in criteria],
                "properties": {c.key: criterion for c in criteria},
            },
            "defects": {"type": "array", "maxItems": 8, "items": defect},
            "summary": {"type": "string", "maxLength": 300},
        },
    }
