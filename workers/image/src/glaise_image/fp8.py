"""The text encoder of FLUX.2 klein 4B with its linear layers kept in FP8.

`unsloth/FLUX.2-klein-4B-FP8` publishes the encoder (Qwen3 4B) as one safetensors file named the
way transformers names it: the weights of the linear layers are cast to FP8 (E4M3) without a
scale, everything else (embedding table, norms) stays in BF16. Each weight lands within about 3 %
of the original (relative error of the whole matrix, measured on 10 December 2026).

The weights stay in FP8 in memory, half the size of BF16, and a layer casts its weight to BF16
each time it runs. A cast needs no FP8 arithmetic, so this works on any CUDA card, an RTX 30
included (FP8 products would need an RTX 40 or newer); the encoder runs once per picture, so the
casts cost little.

FLUX.2 klein reads the hidden states after the first 9, 18 and 27 layers of the 36
(`Flux2KleinPipeline`, `hidden_states_layers`): the rest are never read, so they are not built.
One more than the deepest one read is kept, because transformers puts the final normalisation
into the last hidden state it returns.

torch and transformers are imported inside the functions, like everywhere else in this package.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

READ_LAYERS = (9, 18, 27)
KEPT_LAYERS = max(READ_LAYERS) + 1
WEIGHT = "weight_fp8"


def kept(key: str) -> bool:
    """Whether a tensor of the file belongs to the part of the encoder that is built.

    The output head is left out: Qwen3 4B ties it to the embedding table.
    """
    if key.startswith("lm_head."):
        return False
    parts = key.split(".")
    if parts[:2] == ["model", "layers"]:
        return int(parts[2]) < KEPT_LAYERS
    return True


def qwen3_encoder(config: Path, file: Path) -> Any:
    """`Qwen3ForCausalLM`, its first `KEPT_LAYERS` layers with their linear weights in FP8."""
    import torch
    from accelerate import init_empty_weights
    from safetensors import safe_open
    from transformers import AutoConfig, Qwen3ForCausalLM

    settings = AutoConfig.from_pretrained(str(config), local_files_only=True)
    settings.num_hidden_layers = KEPT_LAYERS
    settings.layer_types = settings.layer_types[:KEPT_LAYERS]
    with init_empty_weights():
        model = Qwen3ForCausalLM._from_config(settings, dtype=torch.bfloat16)

    plain = {}
    fp8 = 0
    with safe_open(str(file), framework="pt", device="cpu") as handle:
        for key in filter(kept, handle.keys()):
            tensor = handle.get_tensor(key)
            if tensor.dtype == torch.float8_e4m3fn:
                attach(model.get_submodule(key.removesuffix(".weight")), tensor)
                fp8 += 1
            else:
                plain[key] = tensor
    result = model.load_state_dict(plain, strict=False, assign=True)
    model.lm_head.weight = model.get_input_embeddings().weight
    # 7 linear layers per decoder layer (4 of attention, 3 of the MLP), every one in FP8.
    missing = [key for key in result.missing_keys if not key.endswith(f".{WEIGHT}")]
    missing = [key for key in missing if key != "lm_head.weight"]
    if fp8 != 7 * KEPT_LAYERS or missing or result.unexpected_keys:
        raise RuntimeError(
            f"FLUX.2 FP8 encoder: {fp8} FP8 layers, {len(missing)} weights missing, "
            f"{len(result.unexpected_keys)} unexpected ({(missing + result.unexpected_keys)[:3]})"
        )
    empty = [key for key, t in (*model.named_parameters(), *model.named_buffers()) if t.is_meta]
    if empty:
        raise RuntimeError(f"FLUX.2 FP8 encoder: {len(empty)} tensors left empty ({empty[:3]})")
    return model.eval()


_CLASSES: list[type] = []


def _fp8_linear_class() -> type:
    """`nn.Linear` whose weight is kept in FP8 and cast to the input's type when it runs."""
    if not _CLASSES:
        import torch

        class Fp8Linear(torch.nn.Linear):
            @property
            def weight(self) -> Any:
                return getattr(self, WEIGHT).to(torch.bfloat16)

            def forward(self, input: Any) -> Any:
                weight = getattr(self, WEIGHT).to(input.dtype)
                return torch.nn.functional.linear(input, weight, self.bias)

        _CLASSES.append(Fp8Linear)
    return _CLASSES[0]


def attach(module: Any, weight: Any) -> None:
    """Make the `nn.Linear` `module` compute with `weight`, kept in FP8.

    The weight is a buffer, so it follows `module.to(...)` and the offload hooks like a parameter.
    """
    if tuple(module.weight.shape) != tuple(weight.shape):
        raise ValueError(f"FP8 weight {tuple(weight.shape)} for a layer of {module.weight.shape}")
    del module._parameters["weight"]
    module.__class__ = _fp8_linear_class()
    module.register_buffer(WEIGHT, weight)
