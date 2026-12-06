"""The words and the form given to the model."""

from __future__ import annotations

from glaise_judge.criteria import (
    IMAGE_CRITERIA,
    MODEL_CRITERIA,
    answer_schema,
    criteria_for,
    image_prompt,
    model_criteria_for,
    model_prompt,
    system_prompt,
)


def test_the_form_asks_for_every_criterion_and_nothing_else():
    schema = answer_schema(IMAGE_CRITERIA)
    criteria = schema["properties"]["criteria"]
    keys = [c.key for c in IMAGE_CRITERIA]
    assert keys == ["anatomy", "structure", "cleanliness", "fidelity", "ready_for_3d"]
    assert criteria["required"] == keys and list(criteria["properties"]) == keys
    assert criteria["additionalProperties"] is False
    # What the model sees comes before what it judges.
    assert next(iter(schema["properties"])) == "description"


def test_a_mark_is_a_whole_number_from_0_to_10_or_nothing():
    mark = answer_schema(IMAGE_CRITERIA)["properties"]["criteria"]["properties"]["anatomy"][
        "properties"
    ]["mark"]
    assert mark == {"anyOf": [{"type": "integer", "minimum": 0, "maximum": 10}, {"type": "null"}]}


def test_the_prompt_quotes_the_request_or_says_there_is_none():
    assert 'Description that was asked for: "a blue teapot"' in image_prompt("a blue teapot")
    assert "No description was given" in image_prompt(None)
    for criterion in IMAGE_CRITERIA:
        assert f"- {criterion.key}: " in image_prompt("a blue teapot")


def test_without_a_request_the_model_is_not_asked_about_fidelity():
    keys = [c.key for c in criteria_for(None)]
    assert keys == ["anatomy", "structure", "cleanliness", "ready_for_3d"]
    assert criteria_for("") == criteria_for(None)
    assert "- fidelity: " not in image_prompt(None)
    form = answer_schema(criteria_for(None))["properties"]["criteria"]
    assert form["required"] == keys and "fidelity" not in form["properties"]


def test_the_model_is_told_which_language_to_write_in():
    assert system_prompt("fr").endswith("in French.")
    assert system_prompt("en").endswith("in English.")


def test_a_model_has_its_own_criteria_with_the_same_total_weight():
    assert sum(c.weight for c in MODEL_CRITERIA) == sum(c.weight for c in IMAGE_CRITERIA) == 12
    assert [c.key for c in model_criteria_for(reference=False)] == [
        "geometry",
        "all_sides",
        "anatomy",
        "textures",
    ]
    assert model_criteria_for(reference=True) == MODEL_CRITERIA


def test_the_question_about_a_model_names_the_pictures_in_the_order_they_are_sent():
    with_picture = model_prompt("a blue teapot", reference=True)
    assert "The first picture is the reference. The second is a board" in with_picture
    assert "compare the front view with the reference picture" in with_picture
    assert "- fidelity: " in with_picture
    alone = model_prompt(None, reference=False)
    assert "reference" not in alone and "- fidelity: " not in alone
    assert "Description of the object" not in alone
    assert "- geometry: " in alone
