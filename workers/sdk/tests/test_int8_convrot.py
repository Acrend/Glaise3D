"""INT8 ConvRot: the parts that need no torch (the rotation, the layer metadata)."""

from __future__ import annotations

import pytest

from glaise_worker import int8_convrot


@pytest.mark.parametrize("size", [4, 16, 64, 256])
def test_the_rotation_is_symmetric_and_orthogonal_once_normalised(size: int) -> None:
    h = int8_convrot.regular_hadamard(size)
    assert len(h) == size
    assert all(len(row) == size and set(row) <= {1, -1} for row in h)
    assert all(h[i][j] == h[j][i] for i in range(size) for j in range(size))
    # H H = n I, so H / sqrt(n) is its own inverse: rotating twice gives the weight back.
    for i in range(size):
        for j in range(size):
            assert sum(h[i][k] * h[k][j] for k in range(size)) == (size if i == j else 0)


def test_the_rotation_is_regular_like_comfy_kitchens() -> None:
    # Every row of a regular Hadamard matrix has the same sum: sqrt(n) for this construction.
    for size in (4, 16, 256):
        assert {sum(row) for row in int8_convrot.regular_hadamard(size)} == {int(size**0.5)}
    assert int8_convrot.regular_hadamard(4)[3] == [-1, 1, 1, 1]


@pytest.mark.parametrize("size", [0, 2, 8, 32, 100])
def test_only_powers_of_four_are_rotations(size: int) -> None:
    with pytest.raises(ValueError):
        int8_convrot.regular_hadamard(size)


def test_the_group_comes_from_the_layer_metadata() -> None:
    raw = b'{"format": "int8_tensorwise", "convrot": true, "convrot_groupsize": 256}'
    assert int8_convrot.group_size(raw) == 256
    assert int8_convrot.group_size('{"format": "int8_tensorwise", "convrot": true}') == 256


@pytest.mark.parametrize(
    "raw",
    [
        '{"format": "int8_tensorwise", "convrot": false}',
        '{"format": "float8_e4m3fn"}',
        '{"format": "int8_tensorwise", "convrot": true, "convrot_groupsize": 128}',
    ],
)
def test_other_formats_are_refused(raw: str) -> None:
    with pytest.raises(ValueError):
        int8_convrot.group_size(raw)


def test_quantised_layers_are_named_by_their_metadata_entry() -> None:
    keys = [
        "blocks.0.qkv.weight",
        "blocks.0.qkv.weight_scale",
        "blocks.0.qkv.comfy_quant",
        "blocks.0.norm.scale",
        "blocks.0.comfy_attention.config",
        "blocks.1.mlp_in.comfy_quant",
    ]
    assert int8_convrot.quantised_layers(keys) == ["blocks.0.qkv", "blocks.1.mlp_in"]
    assert [key for key in keys if int8_convrot.is_ignored(key)] == [
        "blocks.0.comfy_attention.config"
    ]
