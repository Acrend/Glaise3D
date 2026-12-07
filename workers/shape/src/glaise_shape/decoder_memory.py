"""Memory bounds for the pointwise operations of the native TRELLIS.2 decoders."""

from __future__ import annotations

from types import MethodType
from typing import Any

import torch
from torch import nn
from torch.nn import functional as F

# The largest feature grids can contain millions of occupied voxels, and the MLP widens each
# row fourfold. Bound its temporary allocations without changing the sparse convolutions.
MLP_ROWS = 32_768


class ChunkedMLP(nn.Sequential):
    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        if len(inputs) <= MLP_ROWS:
            return super().forward(inputs)

        # A voxel's MLP output depends only on its own row. Write each chunk into the result
        # so the temporary hidden activations can be freed before the next chunk.
        output = torch.empty_like(inputs)
        for start in range(0, len(inputs), MLP_ROWS):
            part = slice(start, start + MLP_ROWS)
            output[part] = super().forward(inputs[part])
        return output


def _subdivide(block: Any, source: Any, subdivision: Any = None) -> Any:
    """The upstream sparse upsampling block with an in-place residual add."""
    if block.pred_subdiv:
        subdivision = block.to_subdiv(source)
    mask = subdivision.replace(subdivision.feats > 0) if subdivision is not None else None
    hidden = block.conv1(source.replace(F.silu(block.norm1(source.feats), inplace=True)))
    hidden = block.updown(hidden, mask)
    # Release the pre-normalization features before the convolution allocates its output.
    hidden = hidden.replace(F.silu(block.norm2(hidden.feats), inplace=True))
    hidden = block.conv2(hidden)

    # Each skip channel is added to a group of consecutive output channels. Broadcast it
    # across that group in place instead of expanding the skip and allocating a second output.
    skip = block.updown(source, mask).feats
    hidden.feats.unflatten(-1, (skip.shape[-1], -1)).add_(skip.unsqueeze(-1))
    return (hidden, subdivision) if block.pred_subdiv else hidden


def limit_decoder_activations(decoder: nn.Module) -> None:
    from trellis2.models.sc_vaes.sparse_unet_vae import SparseConvNeXtBlock3d, SparseResBlockC2S3d

    # FlexGEMM checks its inputs' requires_grad flags even under inference_mode. With frozen
    # weights it can build an inference-only neighbor map without the backward indices.
    decoder.requires_grad_(False)
    for block in decoder.modules():
        if isinstance(block, SparseResBlockC2S3d):
            norm = block.norm2
            # PyTorch accumulates the statistics in FP32 without casting the entire input.
            # This norm is parameter-free, so the change needs no weight conversion.
            block.norm2 = nn.LayerNorm(
                norm.normalized_shape, eps=norm.eps, elementwise_affine=False
            )
            block._forward = MethodType(_subdivide, block)
        elif isinstance(block, SparseConvNeXtBlock3d):
            block.mlp = ChunkedMLP(*block.mlp)


def _project(layer: nn.Linear, hidden: torch.Tensor, dtype: torch.dtype) -> torch.Tensor:
    """Keep the original projection precision without widening the full feature grid."""
    output = torch.empty((len(hidden), layer.out_features), device=hidden.device, dtype=dtype)
    for start in range(0, len(hidden), MLP_ROWS):
        part = slice(start, start + MLP_ROWS)
        features = hidden[part].to(dtype)
        output[part] = F.linear(
            F.layer_norm(features, features.shape[-1:]), layer.weight, layer.bias
        )
    return output


def use_chunked_projection(decoder: nn.Module) -> None:
    from trellis2.models.sc_vaes.fdg_vae import FlexiDualGridVaeDecoder
    from trellis2.models.sc_vaes.sparse_unet_vae import SparseResBlockC2S3d, SparseUnetVaeDecoder

    class SparseDecoder(SparseUnetVaeDecoder):
        def forward(self, latent, guide_subs=None, return_subs=False):
            # Keep the upstream sparse stages and subdivision order. The output norm and
            # projection are independent per voxel, so only a slice needs to be in FP32.
            hidden = self.from_latent(latent).type(self.dtype)
            subdivisions = []
            for index, stage in enumerate(self.blocks):
                for block in stage:
                    if not isinstance(block, SparseResBlockC2S3d):
                        hidden = block(hidden)
                    elif self.pred_subdiv:
                        hidden, subdivision = block(hidden)
                        subdivisions.append(subdivision)
                    else:
                        guidance = None if guide_subs is None else guide_subs[index]
                        hidden = block(hidden, subdiv=guidance)
            hidden.clear_spatial_cache()
            hidden = hidden.replace(_project(self.output_layer, hidden.feats, latent.dtype))
            return (hidden, subdivisions) if return_subs else hidden

    class ShapeDecoder(FlexiDualGridVaeDecoder, SparseDecoder):
        """Reuse the upstream surface extraction after the bounded sparse decoder."""

    classes = {FlexiDualGridVaeDecoder: ShapeDecoder, SparseUnetVaeDecoder: SparseDecoder}
    decoder.__class__ = classes[type(decoder)]
