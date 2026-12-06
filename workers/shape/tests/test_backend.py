"""The saved latent: what a later `shape.export` reads back."""

from __future__ import annotations

import numpy as np
import pytest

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
