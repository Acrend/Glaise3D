"""What the golden tests compare, computed the same way on the prototype's results (once, to
write `golden.json`) and on this worker's (every run): scenarios, small inputs and digests."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from glaise_assembly.matrix import compose

# name -> (pieces as (role, file, keyed), with the picture, with the one-block model)
SCENARIOS: dict[str, tuple[list[tuple[str, str, bool]], bool, bool]] = {
    "two": ([("body", "body", False), ("head_hair", "head_hair", False)], True, False),
    "three": (
        [("body", "body", False), ("head", "head", False), ("hair", "hair", True)],
        True,
        False,
    ),
    "three_block": (
        [("body", "body", False), ("head", "head", False), ("hair", "hair", True)],
        True,
        True,
    ),
    "two_block": ([("body", "body", False), ("head_hair", "head_hair", False)], True, True),
    "limbs": (
        [
            ("body", "body", False),
            ("head_hair", "head_hair", False),
            ("arm", "arm", False),
            ("hand", "arm", False),
            ("object", "arm", False),
        ],
        True,
        False,
    ),
    "proportions": (
        [("body", "body", False), ("head", "head", False), ("hair", "hair", True)],
        False,
        False,
    ),
    "legs_torso": (
        [
            ("legs", "legs", False),
            ("torso", "torso", False),
            ("head_hair", "head_hair", False),
            ("foot", "arm", False),
        ],
        True,
        False,
    ),
}

HEAD_MATRIX = compose([0.0, 1.07, 0.014], [0.0, 12.0, 0.0], 0.228)
ARM_MATRIX = compose([0.3, 0.6, 0.0], [10.0, 0.0, 5.0], 0.42)
MIRRORED_ARM_MATRIX = compose([-0.3, 0.6, 0.0], [10.0, 0.0, 5.0], 0.42, mirror=True)

# name -> pieces as (file, 4x4 matrix or None, role or None, keyed)
MERGES: dict[str, list[tuple[str, Any, str | None, bool]]] = {
    "two": [("body", None, None, False), ("head_hair", HEAD_MATRIX, None, False)],
    "keyed": [
        ("body", None, None, False),
        ("head", HEAD_MATRIX, "head", False),
        ("hair", HEAD_MATRIX, "hair", True),
        ("arm", ARM_MATRIX, "arm", False),
        ("arm", MIRRORED_ARM_MATRIX, "arm", False),
    ],
}


def digest(values: np.ndarray) -> dict[str, Any]:
    values = np.asarray(values)
    return {
        "shape": list(values.shape),
        "sum": float(values.astype(np.float64).sum()),
        "md5": hashlib.md5(np.ascontiguousarray(values).tobytes()).hexdigest(),
    }


def view_digest(view: tuple[np.ndarray, np.ndarray] | None) -> dict[str, Any] | None:
    if view is None:
        return None
    rgb, alpha = view
    return {
        "shape": list(alpha.shape),
        "alpha": float(alpha.astype(np.float64).sum()),
        "rgb": float(rgb.astype(np.float64).sum()),
    }


def fit_digest(found: dict[str, Any] | None) -> list[float] | None:
    """The numbers every fit has, in a fixed order (names differ from the prototype's)."""
    if found is None:
        return None
    return [float(found[k]) for k in ("cx", "top", "h", "w", "iou")]


def drifting_texture() -> np.ndarray:
    """Brown hair whose hue drifts towards green from left to right, as the key's reflection."""
    hue = np.linspace(25.0, 110.0, 96)[None, :].repeat(40, 0)
    value = np.linspace(0.2, 0.9, 40)[:, None].repeat(96, 1)
    saturation = 0.6
    c = value * saturation
    x = c * (1 - np.abs((hue / 60.0) % 2 - 1))
    m = value - c
    sector = (hue // 60).astype(int)
    r = np.where(sector == 0, c, x) + m
    g = np.where(sector == 0, x, c) + m
    b = np.zeros_like(hue) + m
    rgb = (np.stack([r, g, b], -1) * 255).round().astype(np.uint8)
    return np.concatenate([rgb, np.full((40, 96, 1), 255, np.uint8)], -1)


def colour_ramp() -> np.ndarray:
    """Every colour of a coarse RGB grid (0..1)."""
    levels = np.linspace(0.0, 1.0, 17, dtype=np.float32)
    return np.stack(np.meshgrid(levels, levels, levels, indexing="ij"), -1).reshape(-1, 3)


def depth_inputs(files: dict[str, Path]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A head and a body as an assembly would hold them, and the one-block model's points."""
    head = np.asarray(trimesh.load(files["head"], force="mesh", process=False).vertices)
    body = np.asarray(trimesh.load(files["body"], force="mesh", process=False).vertices)
    block = np.asarray(trimesh.load(files["block"], force="mesh", process=False).vertices)
    return head * 0.211 + np.array([0.0, 1.06, 0.03]), body + np.array([0.0, 0.5, 0.0]), block


def islands() -> tuple[np.ndarray, np.ndarray]:
    """A small RGB texture of noise, and a mask of three islands on it."""
    rng = np.random.default_rng(7)
    pixels = rng.integers(0, 256, (37, 53, 3)).astype(np.uint8)
    yy, xx = np.mgrid[0:37, 0:53]
    mask = (
        ((yy - 10) ** 2 + (xx - 12) ** 2 < 40) | ((yy > 20) & (xx > 30)) | ((yy == 3) & (xx > 40))
    )
    return pixels, mask


def uv_triangles() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(3)
    uv = rng.uniform(-0.2, 1.3, (30, 2))
    faces = rng.integers(0, 30, (12, 3))
    return uv, faces


def glb_digest(path: Path) -> dict[str, Any]:
    mesh = trimesh.load(path, force="mesh", process=False)
    atlas = np.asarray(mesh.visual.material.baseColorTexture)
    return {
        "vertex_sum": float(np.asarray(mesh.vertices).sum()),
        "vertex_abs_sum": float(np.abs(mesh.vertices).sum()),
        "uv_sum": float(np.asarray(mesh.visual.uv).sum()),
        "face_md5": hashlib.md5(np.asarray(mesh.faces, np.int64).tobytes()).hexdigest(),
        "atlas": digest(atlas),
    }
