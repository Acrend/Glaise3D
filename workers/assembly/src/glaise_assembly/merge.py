"""Merging placed pieces into one GLB: one mesh, one material, one texture atlas.

Each mesh of each piece is moved by its piece's 4x4 transform (times the node's own), its
normals by the inverse transpose; a mirrored piece (negative determinant) has its triangles
turned around so that they still face out. Its normal map is copied as it is (a known limit).
Vertices are not welded and intersections stay: this is a merge, not a remesh.

A hair piece drawn on a mannequin of a key colour loses the mannequin's faces, and its texture
is repaired where the key shows. A bald head loses what is under its neck where it flares into a
bust (the image model often draws the start of shoulders and a white collar under a head alone,
which stuck out of the body's collar).

Ported from the prototype (`services/web/assemble.py`: `_parts`, `assemble`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from PIL import Image

from . import atlas as atlases
from .colours import hsv, hue_distance, vertex_colours
from .keycolour import faces_to_keep, from_mannequin, palette, without_reflection
from .neck import neck_landmarks
from .views import board

# A keyed piece is cleaned only when more than this many faces stay.
KEYED_MINIMUM = 100
# Below the mannequin's neck, its bust goes too when this many vertices of it were found.
BUST_MINIMUM = 500
# A bald head is cut below its flare when the flare is in its lowest 45 % and the cut takes
# less than 40 % of its faces.
FLARE_LOW = 0.45
FLARE_FACES = 0.4
# Grey of a mesh without a texture or a material colour.
PLAIN = (200, 200, 200, 255)


class NoMesh(ValueError):
    """A piece's file holds no mesh with faces."""


@dataclass
class MergePiece:
    model: Path
    matrix: np.ndarray  # 4x4
    role: str | None = None
    key: str | None = None
    cutout: Path | None = None


def mesh_parts(piece: MergePiece) -> list[dict[str, Any]]:
    """The meshes of a GLB, their vertices brought into the assembly's frame, with their maps."""
    scene = trimesh.load(piece.model, force="scene", process=False)
    pal = palette(piece.cutout, piece.key) if piece.key else None
    out = []
    for node in scene.graph.nodes_geometry:
        transform, name = scene.graph[node]
        mesh = scene.geometry[name]
        if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
            continue
        m = piece.matrix @ np.asarray(transform)
        vertices = np.asarray(mesh.vertices) @ m[:3, :3].T + m[:3, 3]
        normals = np.asarray(mesh.vertex_normals) @ np.linalg.inv(m[:3, :3])  # inverse transpose
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
        faces = np.asarray(mesh.faces)
        local = (
            np.asarray(mesh.vertices) @ np.asarray(transform)[:3, :3].T
            + np.asarray(transform)[:3, 3]
        )
        if piece.key:
            faces = _without_mannequin(mesh, faces, local, piece.key, piece.cutout, pal)
        if piece.role == "head":
            faces = _without_bust(faces, local)
        if np.linalg.det(m[:3, :3]) < 0:  # a mirror: the order of the corners turns around
            faces = faces[:, ::-1]
        uv, maps = _maps(mesh, piece.key, pal)
        uv_ok = uv is not None and len(uv) == len(vertices)
        if not uv_ok:
            uv = np.full((len(vertices), 2), 0.5)
        used = np.unique(faces)
        if len(used) < len(vertices):  # vertices left alone (the mannequin removed) do not go
            back = np.full(len(vertices), -1, dtype=np.int64)
            back[used] = np.arange(len(used))
            vertices, normals, uv, faces = (
                vertices[used],
                normals[used],
                np.asarray(uv)[used],
                back[faces],
            )
        out.append(
            {
                "v": vertices,
                "n": normals,
                "f": faces,
                "uv": np.asarray(uv, np.float64),
                "tex": maps,
                "uv_ok": uv_ok,
                "area": float(trimesh.triangles.area(vertices[faces]).sum()),
            }
        )
    return out


def _without_mannequin(
    mesh: Any, faces: np.ndarray, local: np.ndarray, key: str, cutout: Path | None, pal: Any
) -> np.ndarray:
    """The faces of a hair piece without its mannequin. Under the mannequin's neck, its bust
    goes too: what is pale and not of the hair's hue, whatever its hue (the white underside, the
    pale green of parts never seen). Without a known hue (white or grey hair) nothing more is
    sorted."""
    keep = faces_to_keep(mesh, key, cutout)
    if not KEYED_MINIMUM < keep.sum() < len(faces):
        return faces
    gone = np.unique(faces[~keep])
    colours = vertex_colours(mesh)
    if len(gone) > BUST_MINIMUM and colours is not None:
        neck = neck_landmarks(local[gone]).neck
        hue, saturation, value = hsv(colours[faces].mean(1))
        if pal is not None and pal.hue is not None:
            not_hair = (saturation < 0.08) | (hue_distance(hue, pal.hue) > 25)
            pale = (saturation < 0.3) & (value > 0.4) & not_hair
            keep &= ~(pale & (local[faces][:, :, 1].mean(1) < neck))
    return faces[keep]


def _without_bust(faces: np.ndarray, local: np.ndarray) -> np.ndarray:
    """A bald head cut under its neck, where it flares into a bust."""
    marks = neck_landmarks(local)
    low, high = float(local[:, 1].min()), float(local[:, 1].max())
    below = local[faces][:, :, 1].mean(1) < marks.flare
    if low < marks.flare < low + FLARE_LOW * (high - low) and 0 < below.sum() < FLARE_FACES * len(
        faces
    ):
        return faces[~below]
    return faces


def _maps(mesh: Any, key: str | None, pal: Any) -> tuple[np.ndarray | None, dict[str, Image.Image]]:
    """The UV coordinates and texture maps of a mesh. Without a base colour texture, a small
    plain one of the material's colour (and no UV). The base colour factor is multiplied in. For
    a keyed piece, key-coloured texels take the median colour of the piece, and the key's
    reflection is pulled back."""
    uv = getattr(mesh.visual, "uv", None)
    material = getattr(mesh.visual, "material", None)
    maps = {
        k: getattr(material, k) for k in atlases.MODES if getattr(material, k, None) is not None
    }
    factor = getattr(material, "baseColorFactor", None)
    if "baseColorTexture" not in maps:
        colour = np.asarray(factor)[:4] if factor is not None else np.array(PLAIN)
        maps["baseColorTexture"] = Image.new(
            "RGBA", (8, 8), tuple(int(c) for c in colour.astype(np.uint8))
        )
        uv = None
    elif factor is not None and not np.allclose(np.asarray(factor, float)[:3], 255, atol=1):
        pixels = np.asarray(maps["baseColorTexture"].convert("RGBA"), np.float32)
        pixels = pixels * (np.asarray(factor, np.float32)[:4] / 255.0)
        maps["baseColorTexture"] = Image.fromarray(pixels.clip(0, 255).astype(np.uint8), "RGBA")
    if key and uv is not None:
        pixels = np.asarray(maps["baseColorTexture"].convert("RGBA")).copy()
        keyed = from_mannequin(pixels[..., :3].astype(np.float32) / 255.0, key, pal)
        if keyed.any() and not keyed.all():  # fringes at the edge of the strands
            rest = pixels[~keyed & (pixels[..., :3].max(-1) > 40)][:, :3]
            pixels[keyed, :3] = np.median(rest, axis=0).astype(np.uint8)
        pixels = without_reflection(pixels, key, pal)
        maps["baseColorTexture"] = Image.fromarray(pixels, "RGBA")
    return uv, maps


def merge(
    pieces: list[MergePiece],
    out: Path,
    atlas: int = 4096,
    check: Callable[[], None] = lambda: None,
    views_out: Path | None = None,
) -> dict[str, Any]:
    """Write the pieces into one GLB at `out`; returns what it holds.

    With `views_out`, also write the board of views of the merged model there (a PNG)."""
    parts: list[dict[str, Any]] = []
    meshes = []
    for piece in pieces:
        found = mesh_parts(piece)
        if not found:
            raise NoMesh(f"no mesh with faces in `{piece.model.name}`")
        meshes.append(len(found))
        parts += found
        check()
    atlas = int(min(4096, max(1024, atlas)))
    sheets, uvs, widths = atlases.build(parts, atlas)
    check()
    material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=sheets["baseColorTexture"],
        metallicRoughnessTexture=sheets.get("metallicRoughnessTexture"),
        normalTexture=sheets.get("normalTexture"),
        metallicFactor=1.0 if "metallicRoughnessTexture" in sheets else 0.0,
        roughnessFactor=1.0,
        doubleSided=True,
    )
    offsets = np.cumsum([0] + [len(part["v"]) for part in parts[:-1]])
    mesh = trimesh.Trimesh(
        np.concatenate([part["v"] for part in parts]),
        np.concatenate([part["f"] + offset for part, offset in zip(parts, offsets, strict=True)]),
        vertex_normals=np.concatenate([part["n"] for part in parts]),
        process=False,
        visual=trimesh.visual.TextureVisuals(uv=np.concatenate(uvs), material=material),
    )
    mesh.export(out)
    if views_out is not None:
        check()
        # trimesh holds v upwards (OpenGL); the board reads the texture as glTF does, v downwards.
        uv = mesh.visual.uv * np.array([1.0, -1.0]) + np.array([0.0, 1.0])
        texture = np.asarray(sheets["baseColorTexture"].convert("RGB"))
        views_out.write_bytes(board(mesh.vertices, mesh.vertex_normals, uv, mesh.faces, texture))
    return {
        "faces": len(mesh.faces),
        "vertices": len(mesh.vertices),
        "pieces": len(pieces),
        "meshes": meshes,
        "atlas": atlas,
        "maps": list(sheets),
        "bands": [int(w) for w in widths],
    }
