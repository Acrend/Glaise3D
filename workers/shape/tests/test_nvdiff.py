"""The nvdiffrast adapter against a stand-in that follows nvdiffrast's documented conventions.

nvdiffrast itself needs a GPU and is not in the test environment. The stand-in below draws with
the worker's own rasteriser and answers the way nvdiffrast does: clip space from -1 to 1, the
first row at y = -1, triangles numbered from 1, the weights of the first and second corners. The
adapter was compared with the real one on a GPU (the hardware page of the documentation); what
these tests check is the translation.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import io
import sys
import types
import zipfile
from pathlib import Path

import pytest
import tomllib
import torch
from conftest import make_job

from glaise_shape import nvdiff, rasterise
from glaise_worker import Archive, archives


class StandIn(types.ModuleType):
    """`nvdiffrast.torch`, as far as the adapter uses it."""

    def __init__(self) -> None:
        super().__init__("nvdiffrast.torch")
        self.contexts = 0

    def RasterizeCudaContext(self) -> object:  # nvdiffrast's own name
        self.contexts += 1
        return object()

    def rasterize(self, context, clip, faces, resolution):
        assert clip.dim() == 3 and clip.shape[0] == 1 and clip.shape[2] == 4
        assert faces.dtype == torch.int32 and resolution[0] == resolution[1]
        points = clip[0]
        assert bool((points[:, 3] == 1).all()) and float(points[:, 2].abs().max()) <= 1
        xy = (points[:, :2] + 1) / 2
        with rasterise.drawing_with(rasterise.OWN):  # the stand-in must not call itself
            face, weights = rasterise.rasterise_view(xy, points[:, 2], faces, resolution[0])
        drawn = torch.cat(
            [weights[..., :2], torch.zeros_like(weights[..., :1]), (face + 1).unsqueeze(-1)],
            dim=-1,
        )
        return drawn.unsqueeze(0), None


@pytest.fixture
def stand_in(monkeypatch):
    module = StandIn()
    package = types.ModuleType("nvdiffrast")
    package.torch = module
    monkeypatch.setitem(sys.modules, "nvdiffrast", package)
    monkeypatch.setitem(sys.modules, "nvdiffrast.torch", module)
    monkeypatch.setattr(nvdiff, "_context", None)
    monkeypatch.setattr(nvdiff, "installed", lambda: True)
    return module


def scattered_triangles(count: int, seed: int = 0):
    generator = torch.Generator().manual_seed(seed)
    corners = torch.rand(count, 1, 2, generator=generator) * 0.8
    corners = corners + torch.rand(count, 3, 2, generator=generator) * 0.2
    depth = torch.rand(count * 3, generator=generator)
    return corners.reshape(-1, 2), depth, torch.arange(count * 3).reshape(count, 3)


def test_a_uv_layout_is_drawn_as_the_own_rasteriser_draws_it(stand_in):
    uv, _, faces = scattered_triangles(40)
    # Charts of a layout do not overlap: one triangle at a time, so that neither rasteriser has
    # to choose between two.
    for triangle in faces[:10]:
        with rasterise.drawing_with(rasterise.NVDIFFRAST):
            face, weights = rasterise.rasterise_uv(uv, triangle[None], 64)
        own_face, own_weights = rasterise.rasterise_uv(uv, triangle[None], 64)
        assert int((face >= 0).sum()) > 0
        assert torch.equal(face, own_face)
        assert torch.allclose(weights, own_weights, atol=1e-5)
    assert stand_in.contexts == 1


def test_a_view_keeps_the_nearest_triangle(stand_in):
    xy, depth, faces = scattered_triangles(60, seed=1)
    face, weights = nvdiff.rasterise_view(xy, depth, faces, 96)
    own_face, own_weights = rasterise.rasterise_view(xy, depth, faces, 96)
    assert torch.equal(face, own_face)
    assert torch.allclose(weights, own_weights, atol=1e-5)
    assert bool((weights[face < 0] == 0).all())
    covered = weights[face >= 0]
    assert torch.allclose(covered.sum(dim=-1), torch.ones(len(covered)), atol=1e-5)


def test_a_silhouette_is_what_any_triangle_covers(stand_in):
    xy, _, faces = scattered_triangles(30, seed=2)
    assert torch.equal(
        nvdiff.rasterise_mask(xy, faces, 80), rasterise.rasterise_mask(xy, faces, 80)
    )


def test_one_context_serves_every_drawing(stand_in):
    xy, depth, faces = scattered_triangles(5)
    nvdiff.rasterise_view(xy, depth, faces, 16)
    nvdiff.rasterise_mask(xy, faces, 16)
    assert stand_in.contexts == 1


def test_the_engine_is_chosen_for_a_stretch_of_code(stand_in):
    xy, depth, faces = scattered_triangles(5)
    assert rasterise.engine() == rasterise.OWN
    with rasterise.drawing_with(rasterise.NVDIFFRAST):
        assert rasterise.engine() == rasterise.NVDIFFRAST
        rasterise.rasterise_view(xy, depth, faces, 16)
        assert stand_in.contexts == 1
    assert rasterise.engine() == rasterise.OWN
    rasterise.rasterise_view(xy, depth, faces, 16)
    assert stand_in.contexts == 1


def test_an_engine_that_is_not_installed_is_refused(monkeypatch):
    monkeypatch.setattr(nvdiff, "installed", lambda: False)
    with pytest.raises(rasterise.NotInstalled), rasterise.drawing_with(rasterise.NVDIFFRAST):
        pass


# ─── The downloaded wheel (ADR 0057) ────────────────────────────────────────────────────────────


def wheel_file(tmp_path: Path) -> Archive:
    """A wheel shaped like nvdiffrast's, with no compiled code, as an archive at a local path."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as wheel:
        wheel.writestr("nvdiffrast/__init__.py", "FROM_THE_DOWNLOAD = True\n")
        wheel.writestr(
            "nvdiffrast-0.4.0.dist-info/METADATA",
            "Metadata-Version: 2.4\nName: nvdiffrast\nVersion: 0.4.0\n",
        )
        wheel.writestr("nvdiffrast-0.4.0.dist-info/licenses/LICENSE.txt", "The licence")
    path = tmp_path / "nvdiffrast.whl"
    path.write_bytes(buffer.getvalue())
    return Archive("nvdiffrast", str(path), hashlib.sha256(buffer.getvalue()).hexdigest())


def test_a_downloaded_wheel_is_put_on_the_path_and_imported_from_its_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "models" / "huggingface"))
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(nvdiff, "BUILT_IN", False)
    archive = wheel_file(tmp_path)
    monkeypatch.setattr(nvdiff, "WHEEL", archive)
    assert not nvdiff.installed()
    assert rasterise.installed() == (rasterise.OWN,)

    job, _ = make_job(tmp_path)
    (folder,) = archives.ensure(job, [archive])
    try:
        # Offered as soon as it is there: the worker does not start again.
        assert rasterise.installed() == (rasterise.OWN, rasterise.NVDIFFRAST)
        assert nvdiff.installed()
        assert sys.path.count(str(folder)) == 1
        import nvdiffrast

        assert nvdiffrast.FROM_THE_DOWNLOAD
        assert Path(nvdiffrast.__file__).is_relative_to(folder)
        assert importlib.metadata.version("nvdiffrast") == "0.4.0"  # its own __init__ asks this

        archives.delete([archive])
        assert not nvdiff.installed()
        with pytest.raises(rasterise.NotInstalled), rasterise.drawing_with(rasterise.NVDIFFRAST):
            pass
    finally:
        sys.modules.pop("nvdiffrast", None)


def test_the_published_wheel_is_the_default_and_another_one_comes_with_its_sha256():
    url, sha256 = nvdiff.URL_VARIABLE, nvdiff.SHA256_VARIABLE
    assert nvdiff.wheel_from({}) is nvdiff.PUBLISHED
    given = nvdiff.wheel_from({url: " /models/nvdiffrast.whl ", sha256: "AB" * 32})
    assert given == Archive("nvdiffrast", "/models/nvdiffrast.whl", "ab" * 32)
    for environ in (
        {url: "/models/nvdiffrast.whl"},
        {sha256: "ab" * 32},
        {url: "/models/nvdiffrast.whl", sha256: "ab" * 31},
        {url: "/models/nvdiffrast.whl", sha256: "zz" * 32},
    ):
        with pytest.raises(ValueError, match="go together"):
            nvdiff.wheel_from(environ)


def test_the_published_wheel_was_built_for_the_pytorch_of_the_lock_file():
    # The wheel's compiled code links against one PyTorch. When workers/shape/uv.lock moves it,
    # build the wheel again (`task build:nvdiffrast-wheel`), publish it and pin it in nvdiff.py:
    # docs/src/content/docs/contributing/releases.md says how.
    lock = tomllib.loads((Path(__file__).resolve().parents[1] / "uv.lock").read_text())
    image_torch = {
        package["version"]
        for package in lock["package"]
        if package["name"] == "torch"
        and package["source"].get("registry") == "https://download.pytorch.org/whl/cu128"
    }
    assert image_torch == {nvdiff.BUILT_FOR_TORCH}
    torch_version, cuda = nvdiff.BUILT_FOR_TORCH.split("+")
    assert f"nvdiffrast-0.4.0-torch{torch_version}-{cuda}" == nvdiff.RELEASE
    assert f"/download/{nvdiff.RELEASE}/" in nvdiff.PUBLISHED.url
    assert nvdiff.PUBLISHED.url.endswith("-cp312-cp312-linux_x86_64.whl")
    assert len(nvdiff.PUBLISHED.sha256) == 64 and nvdiff.PUBLISHED.size
