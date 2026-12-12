"""The parts of the FP8 encoder of FLUX.2 klein 4B that need no torch."""

from __future__ import annotations

from glaise_image import fp8


def test_the_encoder_keeps_one_layer_more_than_the_deepest_one_flux2_reads():
    # FLUX.2 klein reads hidden states 9, 18 and 27; transformers normalises the last one.
    assert fp8.KEPT_LAYERS == 28


def test_only_the_layers_read_and_the_shared_tensors_are_kept():
    assert fp8.kept("model.embed_tokens.weight")
    assert fp8.kept("model.norm.weight")
    assert fp8.kept("model.layers.0.self_attn.q_proj.weight")
    assert fp8.kept("model.layers.27.mlp.down_proj.weight")
    assert not fp8.kept("model.layers.28.mlp.down_proj.weight")
    assert not fp8.kept("model.layers.35.input_layernorm.weight")
    assert not fp8.kept("lm_head.weight")  # tied to the embedding table
