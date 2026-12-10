"""UltraTex's schedule, input layout, LoRAs and spared autoencoder with small CPU tensors."""

from __future__ import annotations

from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest
import torch
import upstream_autoencoder
from PIL import Image
from safetensors.torch import save_file
from torch import nn

from glaise_shape import ultratex

ORDER = (0, 1, 3, 2, 4, 5)


def test_schedule_decreases_from_noise_to_zero_and_shifts_for_longer_sequences():
    short = ultratex.schedule(8, 256)
    long = ultratex.schedule(8, 4096)
    for times in (short, long):
        assert len(times) == 9
        assert times[0] == 1 and times[-1] == 0
        assert all(now > later for now, later in pairwise(times))
    assert all(a > b for a, b in zip(long[1:-1], short[1:-1], strict=True))


def test_canvas_places_the_six_rectangular_views_in_ultratex_order():
    tiles = [np.full((2, 3, 3), view, dtype=np.uint8) for view in range(6)]
    canvas = ultratex.canvas(tiles)
    assert canvas.shape == (4, 9, 3) and canvas.dtype == np.uint8
    for cell, view in enumerate(ORDER):
        row, column = divmod(cell, 3)
        np.testing.assert_array_equal(
            canvas[row * 2 : row * 2 + 2, column * 3 : column * 3 + 3], tiles[view]
        )


def test_prepare_composites_on_white_and_dilates_the_tokens_in_canvas_order():
    side, tokens = 64, 4
    rgba = np.zeros((6, side, side, 4), dtype=np.uint8)
    locations = [(1, 1), (0, 1), (1, 0), (2, 2), (2, 1), (1, 2)]
    colours = [(view * 30, 0, 255 - view * 30) for view in range(6)]
    for view, ((row, column), colour) in enumerate(zip(locations, colours, strict=True)):
        y, x = row * 16 + 7, column * 16 + 7
        rgba[view, ..., :3] = colour
        rgba[view, y : y + 2, x : x + 2, 3] = 255
    picture = Image.new("RGBA", (side, side), (15, 25, 35, 0))
    picture.paste((0, 55, 255, 255), (23, 23, 25, 25))
    inputs = ultratex.prepare(ultratex.Views(rgba, picture), side)

    assert inputs.normals.shape == (1, 3, 2 * side, 3 * side)
    assert inputs.picture.shape == (1, 3, side, side)
    assert inputs.target_tokens.shape == inputs.normal_tokens.shape == (2 * tokens, 3 * tokens)
    assert inputs.picture_tokens.shape == (tokens, tokens)
    assert inputs.full_masks.shape == (6, side, side) and inputs.full_masks.dtype == np.bool_
    np.testing.assert_array_equal(inputs.full_masks, rgba[..., 3] > 0)
    for image in (inputs.normals, inputs.picture):
        assert image.dtype == torch.float32 and image.device.type == "cpu"
        assert image.min() == -1 and image.max() == 1
    for mask in (inputs.target_tokens, inputs.normal_tokens, inputs.picture_tokens):
        assert mask.dtype == torch.bool and mask.device.type == "cpu"
    torch.testing.assert_close(inputs.normal_tokens, inputs.target_tokens)

    white = torch.ones(3)
    for cell, view in enumerate(ORDER):
        row, column = divmod(cell, 3)
        view_pixels = inputs.normals[
            0, :, row * side : (row + 1) * side, column * side : (column + 1) * side
        ]
        y, x = locations[view]
        torch.testing.assert_close(
            view_pixels[:, y * 16 + 7, x * 16 + 7], torch.tensor(colours[view]) / 127.5 - 1
        )
        torch.testing.assert_close(view_pixels[:, 0, 0], white)
        tile = inputs.target_tokens[
            row * tokens : (row + 1) * tokens, column * tokens : (column + 1) * tokens
        ]
        expected = torch.zeros((tokens, tokens), dtype=torch.bool)
        expected[y : y + 2, x : x + 2] = True
        torch.testing.assert_close(tile, expected)

    picture_mask = torch.zeros((tokens, tokens), dtype=torch.bool)
    picture_mask[1:3, 1:3] = True
    torch.testing.assert_close(inputs.picture_tokens, picture_mask)
    torch.testing.assert_close(inputs.picture[0, :, 23, 23], torch.tensor([0, 55, 255]) / 127.5 - 1)
    torch.testing.assert_close(inputs.picture[0, :, 0, 0], white)


class Scale(nn.Module):
    def __init__(self):
        super().__init__()
        self.scale = nn.Parameter(torch.tensor([0.75, 1, 1.25, 0.5]))

    def forward(self, inputs):
        return inputs * self.scale


class TinyFlux(nn.Module):
    def __init__(self):
        super().__init__()
        double = nn.Module()
        double.img_attn = nn.Module()
        double.img_attn.qkv = nn.Linear(4, 3, bias=False)
        double.img_norm = Scale()
        single = nn.Module()
        single.linear1 = nn.Linear(4, 2, bias=False)
        self.double_blocks = nn.ModuleList([double])
        self.single_blocks = nn.ModuleList([single])
        with torch.no_grad():
            double.img_attn.qkv.weight.copy_(
                torch.arange(12, dtype=torch.float32).reshape(3, 4) / 16
            )
            single.linear1.weight.copy_(torch.arange(8, dtype=torch.float32).reshape(2, 4) / 8)

    def forward(self, inputs):
        double = self.double_blocks[0]
        scaled = double.img_norm(inputs)
        return double.img_attn.qkv(scaled), self.single_blocks[0].linear1(scaled)


def test_loading_and_wearing_loras_matches_merged_weights_and_restores_the_model(tmp_path):
    qkv = "double_blocks.0.img_attn.qkv"
    linear = "single_blocks.0.linear1"
    norm = "double_blocks.0.img_norm"
    down = torch.tensor([[0.5, 0, -0.5, 1], [1, -0.25, 0.25, 0]])
    peft_up = torch.tensor([[1.0, 0.25], [0.5, -0.5], [0.125, 1.0]])
    plain_up = torch.tensor([[0.5, 0.25], [0.125, 1]])
    delta = torch.tensor([0.5, -0.5, 0.25, 0.125])
    peft_path, plain_path = tmp_path / "peft.safetensors", tmp_path / "plain.safetensors"
    save_file(
        {
            f"base_model.model.{qkv}.lora_A.default.weight": down,
            f"base_model.model.{qkv}.lora_B.default.weight": peft_up,
        },
        peft_path,
    )
    save_file(
        {
            f"diffusion_model.{linear}.lora_down.weight": down,
            f"diffusion_model.{linear}.lora_up.weight": plain_up,
            f"diffusion_model.{linear}.alpha": torch.tensor(3.0),
            f"diffusion_model.{norm}.diff": delta,
        },
        plain_path,
    )

    painter = ultratex.Painter(tmp_path)
    painter.model = model = TinyFlux().eval().requires_grad_(False)
    merged = deepcopy(model)
    with torch.no_grad():
        merged.get_submodule(qkv).weight.add_(peft_up @ down)
        merged.get_submodule(linear).weight.add_(plain_up @ down, alpha=3 / 2 * 0.5)
        merged.get_submodule(norm).scale.add_(delta, alpha=0.5)
    inputs = torch.arange(-12, 12, dtype=torch.float32).reshape(2, 3, 4) / 8
    originals = model(inputs)
    original_parameters = {name: value.clone() for name, value in model.named_parameters()}

    peft = ultratex._read_lora(peft_path, model)
    plain = ultratex._read_lora(plain_path, model)
    assert set(peft.layers) == {qkv} and peft.layers[qkv][2] == 1.0
    assert set(plain.layers) == {linear} and plain.layers[linear][2] == 1.5
    assert set(plain.deltas) == {f"{norm}.scale"}
    painter.loras = {ultratex.ALBEDO_LORA_FILE: peft, ultratex.DISTILL_LORA_FILE: plain}
    ultratex._hook_loras(model)

    for _ in range(2):
        painter._wear(ultratex.ALBEDO)
        worn = model(inputs)
        torch.testing.assert_close(worn, merged(inputs))
        assert all(
            not torch.equal(painted, base) for painted, base in zip(worn, originals, strict=True)
        )
        for layer in (qkv, linear):
            name = f"{layer}.weight"
            torch.testing.assert_close(
                model.get_parameter(name), original_parameters[name], rtol=0, atol=0
            )

        painter._wear(None)
        torch.testing.assert_close(model(inputs), originals, rtol=0, atol=0)
        for name, value in model.named_parameters():
            torch.testing.assert_close(value, original_parameters[name], rtol=0, atol=0)


# ─── The autoencoder, spared ────────────────────────────────────────────────────────────────────


def tiny_encoder():
    """Upstream's encoder at a size the CPU runs in a moment: two levels, a resnet block whose
    channels change, the asymmetric downsampling."""
    torch.manual_seed(0)
    encoder = upstream_autoencoder.Encoder(
        in_channels=3, ch=32, ch_mult=[1, 2], num_res_blocks=2, z_channels=4
    )
    with torch.no_grad():
        for parameter in encoder.parameters():
            parameter.normal_(0, 0.2)
    return encoder.eval().requires_grad_(False)


@pytest.fixture
def upstream(monkeypatch):
    """Upstream's module, put back as it was after the test."""
    monkeypatch.setattr(upstream_autoencoder, "swish", upstream_autoencoder.swish)
    monkeypatch.setattr(
        upstream_autoencoder.Encoder, "forward", upstream_autoencoder.Encoder.forward
    )
    return upstream_autoencoder


def test_the_spared_autoencoder_computes_what_upstream_does(upstream):
    encoder = tiny_encoder()
    picture = torch.rand(1, 3, 32, 32) * 2 - 1
    with torch.inference_mode():
        expected = encoder(picture)
        ultratex._spare_autoencoder(upstream)
        ultratex._spare_autoencoder(upstream)  # twice changes nothing more
        spared = encoder(picture)
        block = encoder.down[1].block[0]  # 32 channels in, 64 out
        inputs = torch.randn(1, 32, 8, 8)
        kept = inputs.clone()
        block(inputs)

    assert upstream.swish is ultratex._swish_in_place
    assert spared.shape == expected.shape == (1, 8, 16, 16)
    # The fused activation rounds differently from upstream's product, never by more.
    torch.testing.assert_close(spared, expected, rtol=1e-5, atol=1e-5)
    # In place on what the GroupNorm makes, never on the block's input, which the sum reads.
    torch.testing.assert_close(inputs, kept, rtol=0, atol=0)


def test_the_lean_encoder_gives_upstreams_output_bit_for_bit(upstream):
    encoder = tiny_encoder()
    picture = torch.rand(1, 3, 32, 32) * 2 - 1
    # Both with the same activation, so that only the list of activations differs.
    upstream.swish = ultratex._swish_in_place
    with torch.inference_mode():
        listed = encoder(picture)
        lean = ultratex._encoder_forward(encoder, picture)
    torch.testing.assert_close(lean, listed, rtol=0, atol=0)


def test_the_activation_in_place_overwrites_its_input_with_silu():
    values = torch.linspace(-6, 6, 97)
    expected = values * torch.sigmoid(values)
    with torch.inference_mode():
        x = values.clone()
        result = ultratex._swish_in_place(x)
    assert result.data_ptr() == x.data_ptr()
    torch.testing.assert_close(result, expected)
