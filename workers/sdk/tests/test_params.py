"""Task parameters: dataclass to JSON Schema, and every way a request can be refused."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

import pytest

from glaise_worker import InvalidParams
from glaise_worker.params import json_schema, parse


@dataclass
class Everything:
    prompt: str = field(metadata={"min_length": 1, "max_length": 20, "description": "What to draw"})
    width: int = field(default=1024, metadata={"minimum": 256, "maximum": 2048})
    tile: int = field(default=64, metadata={"multiple_of": 16})
    scale: float = field(default=1.5, metadata={"minimum": 0.5, "maximum": 4})
    fast: bool = False
    seed: int | None = field(default=None, metadata={"minimum": 0})
    style: Literal["flat", "deep"] = "flat"
    level: Optional[Literal[1, 2]] = None  # noqa: UP045 - Optional[...] must work too
    tags: list[str] = field(default_factory=list, metadata={"max_length": 2})
    weights: list[float] = field(default_factory=lambda: [1.0], metadata={"minimum": 0})


def test_schema_of_every_supported_type():
    schema = json_schema(Everything)
    assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert schema["required"] == ["prompt"]
    props = schema["properties"]
    assert props["prompt"] == {
        "type": "string",
        "minLength": 1,
        "maxLength": 20,
        "description": "What to draw",
    }
    assert props["width"] == {"type": "integer", "minimum": 256, "maximum": 2048, "default": 1024}
    assert props["scale"] == {"type": "number", "minimum": 0.5, "maximum": 4, "default": 1.5}
    assert props["fast"] == {"type": "boolean", "default": False}
    assert props["seed"] == {"type": ["integer", "null"], "minimum": 0}
    assert props["style"] == {"type": "string", "enum": ["flat", "deep"], "default": "flat"}
    assert props["level"] == {"type": ["integer", "null"], "enum": [1, 2, None]}
    assert props["tags"] == {
        "type": "array",
        "items": {"type": "string"},
        "maxItems": 2,
        "default": [],
    }
    assert props["weights"]["items"] == {"type": "number", "minimum": 0}


def test_no_required_key_when_everything_has_a_default():
    @dataclass
    class Nothing:
        a: int = 1

    assert "required" not in json_schema(Nothing)


def test_valid_parameters_become_an_instance_with_defaults():
    got = parse(Everything, {"prompt": "fox", "scale": 2, "tags": ["a"], "seed": None})
    assert got == Everything(prompt="fox", scale=2.0, tags=["a"])
    assert isinstance(got.scale, float)
    assert parse(Everything, {"prompt": "x", "level": 2, "style": "deep"}).level == 2


@pytest.mark.parametrize(
    ("data", "field_name"),
    [
        ({}, "prompt"),  # missing required
        ({"prompt": "a", "oops": 1}, "oops"),  # unknown key
        ({"prompt": 3}, "prompt"),  # wrong type
        ({"prompt": ""}, "prompt"),  # too short
        ({"prompt": "x" * 21}, "prompt"),  # too long
        ({"prompt": "a", "width": 255}, "width"),
        ({"prompt": "a", "width": 2049}, "width"),
        ({"prompt": "a", "width": 1.5}, "width"),  # a float is not a whole number
        ({"prompt": "a", "width": "9"}, "width"),
        ({"prompt": "a", "width": True}, "width"),  # a bool is not an int
        ({"prompt": "a", "width": None}, "width"),  # null only where `| None`
        ({"prompt": "a", "scale": 0.1}, "scale"),
        ({"prompt": "a", "scale": True}, "scale"),
        ({"prompt": "a", "scale": float("inf")}, "scale"),
        ({"prompt": "a", "fast": 1}, "fast"),
        ({"prompt": "a", "seed": -1}, "seed"),
        ({"prompt": "a", "seed": "x"}, "seed"),
        ({"prompt": "a", "style": "other"}, "style"),
        ({"prompt": "a", "level": True}, "level"),  # True == 1 in Python, not in JSON
        ({"prompt": "a", "level": 3}, "level"),
        ({"prompt": "a", "tags": "abc"}, "tags"),
        ({"prompt": "a", "tags": ["a", "b", "c"]}, "tags"),
        ({"prompt": "a", "tags": ["a", 2]}, "tags[1]"),
        ({"prompt": "a", "weights": [1, -1]}, "weights[1]"),
    ],
)
def test_every_rejection_names_the_field(data, field_name):
    with pytest.raises(InvalidParams) as raised:
        parse(Everything, data)
    assert f"`{field_name}`" in str(raised.value)


@pytest.mark.parametrize("huge", [10**400, -(10**400)], ids=["above", "below"])
def test_a_whole_number_too_large_for_a_float_is_refused_and_names_the_field(huge):
    @dataclass
    class Free:
        strength: float = 1.0
        weights: list[float] = field(default_factory=list)

    with pytest.raises(InvalidParams, match="`strength` is too large a number"):
        parse(Free, {"strength": huge})
    with pytest.raises(InvalidParams, match=r"`weights\[1\]` is too large a number"):
        parse(Free, {"weights": [1, huge]})
    # A field with a bound on that side says the bound, as before.
    with pytest.raises(InvalidParams, match="`scale` must be at "):
        parse(Everything, {"prompt": "a", "scale": huge})


def test_a_large_whole_number_that_a_float_holds_is_accepted():
    @dataclass
    class Free:
        strength: float = 1.0

    assert parse(Free, {"strength": 10**308}).strength == 1e308


def test_params_must_be_an_object():
    with pytest.raises(InvalidParams, match="params"):
        parse(Everything, ["prompt"])


def test_post_init_errors_are_invalid_params():
    @dataclass
    class Ordered:
        low: int = 0
        high: int = 1

        def __post_init__(self):
            if self.low > self.high:
                raise ValueError("`low` must not exceed `high`")

    with pytest.raises(InvalidParams, match="exceed"):
        parse(Ordered, {"low": 5})


def test_unsupported_types_are_refused_when_the_schema_is_built():
    @dataclass
    class Bad:
        when: dict = field(default_factory=dict)

    with pytest.raises(TypeError, match=r"Bad\.when"):
        json_schema(Bad)
    with pytest.raises(TypeError, match="dataclass"):
        json_schema(dict)


@dataclass
class Piece:
    model: str = field(metadata={"description": "Path of a model"})
    weight: float = field(default=1.0, metadata={"minimum": 0})


@dataclass
class Pieces:
    pieces: list[Piece] = field(metadata={"min_length": 1, "max_length": 3})


def test_a_list_of_objects_is_described_and_checked_like_the_top_level():
    assert json_schema(Pieces)["properties"]["pieces"] == {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "Path of a model"},
                "weight": {"type": "number", "minimum": 0, "default": 1.0},
            },
            "additionalProperties": False,
            "required": ["model"],
        },
        "minItems": 1,
        "maxItems": 3,
    }
    got = parse(Pieces, {"pieces": [{"model": "a.glb"}, {"model": "b.glb", "weight": 2}]})
    assert got == Pieces([Piece("a.glb"), Piece("b.glb", 2.0)])


@pytest.mark.parametrize(
    ("data", "field_name"),
    [
        ({"pieces": ["a.glb"]}, "pieces[0]"),  # not an object
        ({"pieces": [{}]}, "pieces[0].model"),  # missing required
        ({"pieces": [{"model": "a", "oops": 1}]}, "pieces[0].oops"),  # unknown key
        ({"pieces": [{"model": "a"}, {"model": "b", "weight": -1}]}, "pieces[1].weight"),
        ({"pieces": []}, "pieces"),
    ],
)
def test_every_rejection_inside_a_list_of_objects_names_the_field(data, field_name):
    with pytest.raises(InvalidParams) as raised:
        parse(Pieces, data)
    assert f"`{field_name}`" in str(raised.value)


def test_multiple_of_is_declared_in_the_schema_and_checked():
    assert json_schema(Everything)["properties"]["tile"] == {
        "type": "integer",
        "multipleOf": 16,
        "default": 64,
    }
    assert parse(Everything, {"prompt": "a", "tile": 48}).tile == 48
    with pytest.raises(InvalidParams, match="`tile` must be a multiple of 16, got 50"):
        parse(Everything, {"prompt": "a", "tile": 50})
