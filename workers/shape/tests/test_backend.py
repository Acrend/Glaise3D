"""The saved latent: what a later `shape.export` reads back."""

from __future__ import annotations

import numpy as np
import pytest

from glaise_shape import backend, weights
from glaise_shape.backend import Latent


def test_a_latent_survives_saving_and_loading(tmp_path):
    latent = Latent(
        shape=np.random.default_rng(0).normal(size=(5, 32)).astype(np.float32),
        texture=np.random.default_rng(1).normal(size=(5, 16)).astype(np.float32),
        coords=np.array([[0, 1, 2, 3]] * 5, dtype=np.int32),
        grid_size=1024,
    )
    path = tmp_path / "latent.npz"
    latent.save(path)
    loaded = Latent.load(path)
    assert np.array_equal(loaded.shape, latent.shape) and loaded.shape.dtype == np.float32
    assert np.array_equal(loaded.texture, latent.texture)
    assert np.array_equal(loaded.coords, latent.coords) and loaded.coords.dtype == np.int32
    assert loaded.grid_size == 1024 and isinstance(loaded.grid_size, int)


def test_a_latent_file_that_holds_pickled_objects_is_refused(tmp_path):
    path = tmp_path / "evil.npz"
    np.savez(
        path,
        shape=np.array([object()], dtype=object),
        texture=np.zeros(1),
        coords=np.zeros(1),
        grid_size=1,
    )
    with pytest.raises(ValueError, match="pickle"):
        Latent.load(path)


def test_the_int8_version_reads_its_flows_from_the_int8_file(monkeypatch, tmp_path):
    from glaise_shape import decoder_memory

    built = []
    decoders = []
    projections = []
    monkeypatch.setattr(decoder_memory, "limit_decoder_activations", decoders.append)
    monkeypatch.setattr(decoder_memory, "use_chunked_projection", projections.append)
    monkeypatch.setattr(
        backend,
        "int8_flow",
        lambda models, config, file, prefix: built.append((config.name, file, prefix)) or prefix,
    )

    class Models:
        @staticmethod
        def from_pretrained(path: str) -> str:
            return f"read {path.rsplit('/', 1)[-1]}"

    folders = backend.Folders(tmp_path / "t", tmp_path / "d", tmp_path / "e", tmp_path / "f.st")
    names = {
        "sparse_structure_flow_model": "ckpts/ss_flow",
        "shape_slat_flow_model_512": "ckpts/shape_512",
        "shape_slat_flow_model_1024": "ckpts/shape_1024",
        "tex_slat_flow_model_512": "ckpts/tex_512",
        "tex_slat_flow_model_1024": "ckpts/tex_1024",
        "shape_slat_decoder": "ckpts/shape_dec",
        "tex_slat_decoder": "ckpts/tex_dec",
        "sparse_structure_decoder": "microsoft/TRELLIS-image-large/ckpts/ss_dec",
    }
    networks = backend.TrellisInt8Backend().read_networks(Models, folders, names)

    assert networks == {
        "sparse_structure_flow_model": "structure_model",
        "shape_slat_flow_model_512": "img2shape_512",
        "shape_slat_flow_model_1024": "img2shape",
        "tex_slat_flow_model_512": "shape2txt",
        "tex_slat_flow_model_1024": "shape2txt",
        "shape_slat_decoder": "read shape_dec",
        "tex_slat_decoder": "read tex_dec",
        "sparse_structure_decoder": "read ss_dec",
    }
    assert {file for _, file, _ in built} == {tmp_path / "f.st"}
    assert [prefix for _, _, prefix in built].count("shape2txt") == 1  # read once, used twice
    assert decoders == ["read shape_dec", "read tex_dec"]
    assert projections == decoders
    # The INT8 version downloads the configurations of the flows, not their BF16 weights.
    trellis = weights.INT8_REPOS[0]
    flows = [name for name in trellis.files if "_flow_" in name]
    assert flows and all(name.endswith(".json") for name in flows)
    assert weights.INT8_REPOS[-1].files == (weights.INT8_FLOW_FILE,)


@pytest.mark.parametrize(("resolution", "painted_at"), [(512, 1024), (1024, 1024)])
def test_the_int8_version_paints_with_the_picture_read_at_1024(monkeypatch, resolution, painted_at):
    readings = []

    class Pipe:
        def get_cond(self, pictures, size):
            readings.append(size)
            return f"read at {size}"

        def sample_tex_slat(self, cond, flow, *args):
            return cond

    pipe = Pipe()

    def run(self, pipe, picture, resolution, seed, on_step, geometry=None):
        return pipe.sample_tex_slat(f"read at {resolution}", "texture flow"), None

    monkeypatch.setattr(backend.TrellisBackend, "generate", run)
    painted, _ = backend.TrellisInt8Backend().generate(pipe, "picture", resolution, 1, None)

    assert painted == f"read at {painted_at}"
    assert "sample_tex_slat" not in vars(pipe)  # the pipeline's own method again


@pytest.mark.parametrize("dtype", ["float16", "bfloat16"])
def test_upsample_norm_keeps_its_input_dtype_without_an_explicit_cast(monkeypatch, dtype):
    import sys
    from types import ModuleType

    import torch
    from torch import nn

    from glaise_shape.decoder_memory import ChunkedMLP, limit_decoder_activations

    class FullPrecisionNorm(nn.LayerNorm):
        def forward(self, inputs):
            return super().forward(inputs.float()).to(inputs.dtype)

    class SparseResBlockC2S3d(nn.Module):
        def __init__(self):
            super().__init__()
            self.norm2 = FullPrecisionNorm(16, eps=1e-6, elementwise_affine=False)

    class SparseConvNeXtBlock3d(nn.Module):
        def __init__(self):
            super().__init__()
            self.mlp = nn.Sequential(nn.Linear(16, 64), nn.SiLU(), nn.Linear(64, 16))

    upstream = ModuleType("trellis2.models.sc_vaes.sparse_unet_vae")
    upstream.SparseResBlockC2S3d = SparseResBlockC2S3d
    upstream.SparseConvNeXtBlock3d = SparseConvNeXtBlock3d
    monkeypatch.setitem(sys.modules, upstream.__name__, upstream)
    affine_norm = FullPrecisionNorm(16)
    decoder = nn.Sequential(SparseResBlockC2S3d(), affine_norm, SparseConvNeXtBlock3d())
    inputs = torch.randn(256, 16, generator=torch.Generator().manual_seed(7)).to(
        getattr(torch, dtype)
    )
    expected = decoder[0].norm2(inputs)

    limit_decoder_activations(decoder)

    norm = decoder[0].norm2
    assert type(norm) is nn.LayerNorm
    assert norm.weight is None and norm.bias is None and norm.eps == 1e-6
    assert decoder[1] is affine_norm
    assert isinstance(decoder[2].mlp, ChunkedMLP)
    assert all(not parameter.requires_grad for parameter in decoder.parameters())
    torch.testing.assert_close(norm(inputs), expected)


def test_decoder_mlp_bounds_batch_size_and_keeps_all_voxels(monkeypatch):
    import torch
    from torch import nn

    from glaise_shape import decoder_memory

    monkeypatch.setattr(decoder_memory, "MLP_ROWS", 4)
    with torch.inference_mode():
        mlp = nn.Sequential(nn.Linear(5, 20), nn.SiLU(), nn.Linear(20, 5))
        inputs = torch.randn(11, 5, generator=torch.Generator().manual_seed(7))
        expected = mlp(inputs)
        sizes = []
        mlp[0].register_forward_pre_hook(lambda module, args: sizes.append(len(args[0])))
        result = decoder_memory.ChunkedMLP(*mlp)(inputs)

    assert sizes == [4, 4, 3]
    torch.testing.assert_close(result, expected)


def test_output_projection_uses_the_original_float_precision_in_chunks(monkeypatch):
    import torch
    from torch import nn
    from torch.nn import functional as F

    from glaise_shape import decoder_memory

    monkeypatch.setattr(decoder_memory, "MLP_ROWS", 4)
    layer = nn.Linear(5, 3)
    inputs = torch.randn(11, 5, generator=torch.Generator().manual_seed(7)).half()
    expected = layer(F.layer_norm(inputs.float(), (5,)))

    projected = decoder_memory._project(layer, inputs, torch.float32)

    torch.testing.assert_close(projected, expected)


@pytest.mark.parametrize("predict", [False, True])
def test_subdivision_adds_the_same_skip_channels_in_place(predict):
    from types import SimpleNamespace

    import torch
    from torch import nn
    from torch.nn import functional as F

    from glaise_shape.decoder_memory import _subdivide

    class Sparse:
        def __init__(self, feats):
            self.feats = feats

        def replace(self, feats):
            return Sparse(feats)

    source = Sparse(torch.tensor([[1.0, -2.0], [3.0, 4.0]]))
    subdivision = Sparse(torch.tensor([[1.0], [-1.0]]))
    expected_source = source.feats.clone()
    mask = subdivision.feats[:, 0] > 0
    block = SimpleNamespace(
        pred_subdiv=predict,
        to_subdiv=lambda _: subdivision,
        norm1=nn.LayerNorm(2),
        conv1=lambda x: x.replace(x.feats.repeat(1, 2)),
        updown=lambda x, mask: x.replace(x.feats[mask.feats[:, 0]]),
        norm2=nn.LayerNorm(4),
        conv2=lambda x: x,
    )
    expected = F.silu(block.norm2(F.silu(block.norm1(source.feats))[mask].repeat(1, 2)))
    expected += source.feats[mask].repeat_interleave(2, dim=-1)

    result = _subdivide(block, source, None if predict else subdivision)

    if predict:
        result, predicted = result
        assert predicted is subdivision
    torch.testing.assert_close(result.feats, expected)
    torch.testing.assert_close(source.feats, expected_source)


def test_the_int8_version_refuses_to_start_without_its_file(tmp_path):
    folders = backend.Folders(tmp_path, tmp_path, tmp_path)
    with pytest.raises(RuntimeError, match="INT8 file"):
        backend.TrellisInt8Backend().read_networks(object(), folders, {})
