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
    built = []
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
        "sparse_structure_decoder": "read ss_dec",
    }
    assert {file for _, file, _ in built} == {tmp_path / "f.st"}
    assert [prefix for _, _, prefix in built].count("shape2txt") == 1  # read once, used twice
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


def test_the_int8_version_refuses_to_start_without_its_file(tmp_path):
    folders = backend.Folders(tmp_path, tmp_path, tmp_path)
    with pytest.raises(RuntimeError, match="INT8 file"):
        backend.TrellisInt8Backend().read_networks(object(), folders, {})
