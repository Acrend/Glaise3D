"""The INT8 ConvRot transformer and text encoder of FLUX 3 Klein, built without ComfyUI (ADR 0035).

Both files come from `black-forest-labs/flux-3-image-klein-comfy`. Their tensors are named the
ComfyUI way; the architectures and configurations are the diffusers and transformers ones, read
from the diffusers repository. Each model is built empty (on the meta device), its quantised
layers are attached in INT8 (`glaise_worker.int8_convrot`), then the other tensors are assigned.

torch, diffusers and transformers are imported inside the functions, like everywhere else in
this package.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from glaise_worker import int8_convrot

# Fused attention projections of the ComfyUI file, and the three layers diffusers has instead.
FUSED_QKV = ".qkv.weight"
QKV = (".q_proj.weight", ".k_proj.weight", ".v_proj.weight")


def flux3_transformer(config: Path, file: Path) -> Any:
    """`Flux3Transformer2DModel` with its INT8 layers, from the ComfyUI single file."""
    import torch
    from accelerate import init_empty_weights
    from diffusers import Flux3Transformer2DModel
    from diffusers.loaders.single_file_utils import (
        convert_flux3_transformer_checkpoint_to_diffusers,
    )
    from safetensors import safe_open

    with safe_open(str(file), framework="pt", device="cpu") as handle:
        plain, quantised = int8_convrot.read(int8_convrot.lazy(handle))
    quantised = split_fused_qkv(quantised)

    # Diffusers renames the original keys and only reorders one plain tensor. The quantised
    # weights travel through its conversion as empty placeholders, followed by identity.
    placeholders = {}
    for key, weight in quantised.items():
        marker = torch.empty(0)
        placeholders[id(marker)] = weight
        plain[key] = marker
    converted = convert_flux3_transformer_checkpoint_to_diffusers(plain)
    state = {k: v for k, v in converted.items() if id(v) not in placeholders}
    int8 = {k: placeholders[id(v)] for k, v in converted.items() if id(v) in placeholders}

    with init_empty_weights():
        model = Flux3Transformer2DModel.from_config(Flux3Transformer2DModel.load_config(config))
    return _fill(model, state, int8, torch.bfloat16, "FLUX 3 transformer")


def split_fused_qkv(quantised: dict[str, Any]) -> dict[str, Any]:
    """`P.qkv.weight` becomes `P.q_proj.weight`, `P.k_proj.weight` and `P.v_proj.weight`."""
    split = {}
    for key, weight in quantised.items():
        if key.endswith(FUSED_QKV):
            stem = key[: -len(FUSED_QKV)]
            split.update(zip((stem + name for name in QKV), weight.rows(3), strict=True))
        else:
            split[key] = weight
    return split


def qwen3vl_encoder(config: Path, file: Path) -> Any:
    """`Qwen3VLForConditionalGeneration` with its INT8 layers, from the ComfyUI file.

    The file names its tensors as transformers does. Its embedding table is quantised too: it is
    rebuilt in BF16 once (0.7 GiB), since a lookup reads a few rows, not a whole matrix.
    """
    import torch
    from accelerate import init_empty_weights
    from safetensors import safe_open
    from transformers import AutoConfig, Qwen3VLForConditionalGeneration

    with safe_open(str(file), framework="pt", device="cpu") as handle:
        plain, quantised = int8_convrot.read(int8_convrot.lazy(handle))
    with init_empty_weights():
        model = Qwen3VLForConditionalGeneration._from_config(
            AutoConfig.from_pretrained(str(config), local_files_only=True),
            dtype=torch.bfloat16,
        )
    embeddings = model.get_input_embeddings()
    for key in list(quantised):
        if model.get_submodule(key.removesuffix(".weight")) is embeddings:
            plain[key] = quantised.pop(key).plain(torch.bfloat16)
    # The file has no output head: the encoder's hidden states are what FLUX 3 reads, and the
    # head of Qwen3-VL 4B shares the embedding table.
    model = _fill(model, plain, quantised, torch.bfloat16, "Qwen3-VL encoder", absent={"lm_head"})
    model.lm_head.weight = embeddings.weight
    return model


def qwen35_upsampler(config: Path, file: Path) -> Any:
    """`Qwen3_5ForConditionalGeneration`, the prompt upsampler, with its INT8 layers.

    The file names its tensors as transformers does, and adds the multi-token prediction head
    (`mtp.`), which generation does not use: it is left out. Its embedding table is quantised
    too, and rebuilt in BF16 once (1.9 GiB), as the encoder's is; its output head, which is not
    tied to the table, stays in INT8.
    """
    import torch
    from accelerate import init_empty_weights
    from safetensors import safe_open
    from transformers import AutoConfig, Qwen3_5ForConditionalGeneration

    with safe_open(str(file), framework="pt", device="cpu") as handle:
        plain, quantised = int8_convrot.read(int8_convrot.lazy(handle))
    plain = {key: tensor for key, tensor in plain.items() if not key.startswith(UNUSED)}
    quantised = {key: weight for key, weight in quantised.items() if not key.startswith(UNUSED)}
    with init_empty_weights():
        model = Qwen3_5ForConditionalGeneration._from_config(
            AutoConfig.from_pretrained(str(config), local_files_only=True),
            dtype=torch.bfloat16,
        )
    embeddings = model.get_input_embeddings()
    for key in list(quantised):
        if model.get_submodule(key.removesuffix(".weight")) is embeddings:
            plain[key] = quantised.pop(key).plain(torch.bfloat16)
    return _fill(model, plain, quantised, torch.bfloat16, "Qwen3.5 prompt upsampler")


# The multi-token prediction head of the upsampler's file.
UNUSED = ("mtp.",)


def _fill(
    model: Any,
    state: dict[str, Any],
    int8: dict[str, Any],
    dtype: Any,
    name: str,
    absent: set[str] = frozenset(),
) -> Any:
    """Attach the INT8 layers, assign the rest, and check that nothing is left empty."""
    for key, weight in int8.items():
        int8_convrot.attach(model.get_submodule(key.removesuffix(".weight")), weight, dtype)
    result = model.load_state_dict(state, strict=False, assign=True)
    attached = {f"{key[: -len('.weight')]}.{buffer}" for key in int8 for buffer in BUFFERS}
    missing = [
        key
        for key in result.missing_keys
        if key not in attached and key.split(".")[0] not in absent
    ]
    if missing or result.unexpected_keys:
        raise RuntimeError(
            f"{name} weights: {len(missing)} missing, {len(result.unexpected_keys)} unexpected "
            f"({(missing + result.unexpected_keys)[:3]})"
        )
    empty = [
        key
        for key, tensor in (*model.named_parameters(), *model.named_buffers())
        if tensor.is_meta and key.split(".")[0] not in absent
    ]
    if empty:
        raise RuntimeError(f"{name} weights: {len(empty)} tensors left empty ({empty[:3]})")
    # What `from_pretrained` would keep in FP32 (the query and key norms of FLUX 3).
    kept = getattr(model, "_keep_in_fp32_modules", None) or []
    for module_name, module in model.named_modules():
        if any(part in module_name.split(".") for part in kept):
            module.float()
    return model.eval()


BUFFERS = ("weight_int8", "weight_int8_scale")
