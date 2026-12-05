"""Small synthetic pieces of a character, deterministic, for the tests.

A headless body of capsules (1.35 m), a bald head with a nose, a head with its hair, a hairstyle
on a bright green mannequin, and the whole character in one block. Each mesh carries a texture
atlas with one tile per part, so that colours are read through UV coordinates as on a real
piece. Pieces are written as the 3D model of a piece comes out: centred, one unit high, turned
by some yaw. Pictures are drawn by splatting surface points from the front.

The golden numbers in `golden.json` were computed once by the prototype's own functions on these
same pieces (see `test_golden.py`): change nothing here without computing them again.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

Paint = Callable[[np.ndarray, np.ndarray], np.ndarray]  # (u, v) in 0..1 -> RGB uint8

TILE = 64
SKIN = (230, 180, 150)
SHIRT = (40, 60, 200)
TROUSERS = (120, 80, 40)
HAIR = (90, 50, 20)
KEY_GREEN = (20, 235, 30)

# The true character, in metres: body 1.35 m high from the floor to the base of the neck.
BODY_HEIGHT = 1.35
HEAD_HEIGHT = 0.285
NECK_SINK = 0.045
# Longest edge of the meshes: about 1 % of the height of the piece they belong to.
BODY_EDGE = 0.014
HEAD_EDGE = 0.003


def plain(colour: tuple[int, int, int]) -> Paint:
    def paint(u: np.ndarray, v: np.ndarray) -> np.ndarray:
        return np.broadcast_to(np.array(colour, np.uint8), (*u.shape, 3)).copy()

    return paint


def shirt(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    out = plain(SHIRT)(u, v)
    out[v < 0.12] = (240, 240, 240)  # a belt
    return out


def face(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Skin with dark eyes and a red mouth on the front (u = 0.5 faces +Z)."""
    out = plain(SKIN)(u, v)
    for eye in (0.44, 0.56):
        out[(np.abs(u - eye) < 0.025) & (np.abs(v - 0.62) < 0.03)] = (30, 30, 40)
    out[(np.abs(u - 0.5) < 0.04) & (np.abs(v - 0.42) < 0.015)] = (180, 40, 40)
    return out


def dense(mesh: trimesh.Trimesh, edge: float) -> trimesh.Trimesh:
    """The mesh with its triangles split until no edge is longer than `edge`. The front view of
    a piece is drawn by its vertices at 288 pixels for its height, as dense as a real piece."""
    vertices, faces = trimesh.remesh.subdivide_to_size(mesh.vertices, mesh.faces, edge, max_iter=20)
    return trimesh.Trimesh(vertices, faces, process=False)


def capsule(
    radius: float, height: float, centre: tuple[float, float, float], edge: float = BODY_EDGE
) -> trimesh.Trimesh:
    """A capsule standing along Y."""
    mesh = trimesh.creation.capsule(height=height, radius=radius, count=[16, 16])
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    mesh.apply_translation(centre)
    return dense(mesh, edge)


def ellipsoid(
    radii: tuple[float, float, float], centre: tuple[float, float, float]
) -> trimesh.Trimesh:
    mesh = trimesh.creation.icosphere(subdivisions=3)
    mesh.apply_scale(radii)
    mesh.apply_translation(centre)
    return dense(mesh, HEAD_EDGE)


def textured(parts: list[tuple[trimesh.Trimesh, Paint]]) -> trimesh.Trimesh:
    """One mesh of several parts, with a texture atlas of one tile per part. Each part's UV is
    cylindrical about its own vertical axis: U = 0.5 faces +Z, V goes up."""
    n = len(parts)
    vertices, faces, uvs, tiles, offset = [], [], [], [], 0
    grid_v, grid_u = np.mgrid[0:TILE, 0:TILE]
    u_tile, v_tile = (grid_u + 0.5) / TILE, 1 - (grid_v + 0.5) / TILE
    for i, (mesh, paint) in enumerate(parts):
        v = np.asarray(mesh.vertices, dtype=np.float64)
        centre = (v.min(0) + v.max(0)) / 2
        u_local = np.arctan2(v[:, 0] - centre[0], v[:, 2] - centre[2]) / (2 * np.pi) + 0.5
        v_local = (v[:, 1] - v[:, 1].min()) / max(np.ptp(v[:, 1]), 1e-9)
        uvs.append(np.stack([(i + 0.02 + 0.96 * u_local) / n, 0.02 + 0.96 * v_local], 1))
        vertices.append(v)
        faces.append(np.asarray(mesh.faces) + offset)
        offset += len(v)
        tiles.append(paint(u_tile, v_tile))
    texture = Image.fromarray(np.concatenate(tiles, 1), "RGB")
    material = trimesh.visual.material.PBRMaterial(baseColorTexture=texture)
    return trimesh.Trimesh(
        np.concatenate(vertices),
        np.concatenate(faces),
        process=False,
        visual=trimesh.visual.TextureVisuals(uv=np.concatenate(uvs), material=material),
    )


def body_parts() -> list[tuple[trimesh.Trimesh, Paint]]:
    """A headless body, feet on the floor, the base of the neck at 1.35 m, arms away."""
    return [
        (capsule(0.17, 0.38, (0.0, 1.06, 0.0)), shirt),
        (capsule(0.075, 0.62, (-0.09, 0.38, 0.0)), plain(TROUSERS)),
        (capsule(0.075, 0.62, (0.09, 0.38, 0.0)), plain(TROUSERS)),
        (capsule(0.05, 0.5, (-0.3, 0.95, 0.0)), plain(SHIRT)),
        (capsule(0.05, 0.5, (0.3, 0.95, 0.0)), plain(SHIRT)),
    ]


def head_parts(nose: bool = True) -> list[tuple[trimesh.Trimesh, Paint]]:
    """A bald head and its neck, the bottom of the neck at y = 0, 0.285 m high."""
    skull = ellipsoid((0.085, 0.11, 0.095), (0.0, 0.175, 0.0))
    if nose:
        v = np.asarray(skull.vertices).copy()
        # A bump on the front, at mid-height of the face.
        d = np.linalg.norm((v - [0.0, 0.16, 0.095]) * [1.0, 1.0, 0.5], axis=1)
        v[:, 2] += 0.03 * np.exp(-((d / 0.025) ** 2)) * (v[:, 2] > 0)
        skull = trimesh.Trimesh(v, skull.faces, process=False)
    neck = capsule(0.04, 0.06, (0.0, 0.06, -0.005), HEAD_EDGE)
    return [(skull, face), (neck, plain(SKIN))]


def hair_cap() -> trimesh.Trimesh:
    """The top half of a shell slightly larger than the skull."""
    shell = ellipsoid((0.095, 0.12, 0.105), (0.0, 0.18, -0.005))
    v = np.asarray(shell.vertices)
    keep = (v[np.asarray(shell.faces)][:, :, 1].mean(1) > 0.17) | (
        v[np.asarray(shell.faces)][:, :, 2].mean(1) < -0.03
    )
    return trimesh.Trimesh(v, np.asarray(shell.faces)[keep], process=False)


def head_hair_parts() -> list[tuple[trimesh.Trimesh, Paint]]:
    return [*head_parts(), (hair_cap(), plain(HAIR))]


def keyed_hair_parts() -> list[tuple[trimesh.Trimesh, Paint]]:
    """The hairstyle on a featureless mannequin head painted bright green."""
    mannequin = [(m, plain(KEY_GREEN)) for m, _ in head_parts(nose=False)]
    return [*mannequin, (hair_cap(), plain(HAIR))]


def placed(parts: list[tuple[trimesh.Trimesh, Paint]], offset: tuple[float, float, float]):
    out = []
    for mesh, paint in parts:
        moved = mesh.copy()
        moved.apply_translation(offset)
        out.append((moved, paint))
    return out


def character_parts(
    hair: bool = True, head_shift: tuple[float, float, float] = (0.0, 0.0, 0.0)
) -> list[tuple[trimesh.Trimesh, Paint]]:
    """The true character: the body, the head sunk 4.5 cm into the collar (moved by
    `head_shift`), the hair on it."""
    head_at = (head_shift[0], BODY_HEIGHT - NECK_SINK + head_shift[1], head_shift[2])
    head = head_hair_parts() if hair else head_parts()
    return [*body_parts(), *placed(head, head_at)]


def as_piece(
    mesh: trimesh.Trimesh, yaw: float = 0.0, scale: float | None = None
) -> trimesh.Trimesh:
    """A mesh as a 3D model of a piece comes out: centred on its box, one unit high (or scaled by
    `scale`), turned by `yaw` degrees about Y."""
    mesh = mesh.copy()
    v = np.asarray(mesh.vertices)
    mesh.apply_translation(-(v.min(0) + v.max(0)) / 2)
    mesh.apply_scale(scale if scale is not None else 1.0 / np.ptp(v[:, 1]))
    if yaw:
        mesh.apply_transform(trimesh.transformations.rotation_matrix(np.radians(yaw), [0, 1, 0]))
    return mesh


def write_glb(mesh: trimesh.Trimesh, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(path)
    return path


def write_scenario(folder: Path) -> dict[str, Path]:
    """Every file the tests use: the pieces (as 3D models come out: centred, one unit high, some
    turned), the hair's cutout, the one-block model and the picture of the whole character."""
    folder.mkdir(parents=True, exist_ok=True)
    keyed = textured(keyed_hair_parts())
    character = textured(character_parts())
    arm = textured([(capsule(0.05, 0.5, (0.0, 0.0, 0.0), 0.006), plain(SHIRT))])
    files = {
        "body": write_glb(as_piece(textured(body_parts())), folder / "body.glb"),
        "head": write_glb(as_piece(textured(head_parts()), yaw=21), folder / "head.glb"),
        "head_hair": write_glb(
            as_piece(textured(head_hair_parts()), yaw=-12), folder / "head_hair.glb"
        ),
        "hair": write_glb(as_piece(keyed), folder / "hair.glb"),
        "arm": write_glb(as_piece(arm), folder / "arm.glb"),
        "legs": write_glb(as_piece(textured(body_parts()[1:3]), yaw=5), folder / "legs.glb"),
        "torso": write_glb(as_piece(textured(body_parts()[:1])), folder / "torso.glb"),
        "block": write_glb(as_piece(character), folder / "block.glb"),
        "hair_cutout": folder / "hair_cutout.png",
        "master": folder / "master.png",
    }
    render_front(keyed).save(files["hair_cutout"])
    render_front(character).save(files["master"])
    return files


def render_front(mesh: trimesh.Trimesh, height: int = 320, points: int = 400_000) -> Image.Image:
    """The mesh seen from the front without perspective, on a transparent background (RGBA),
    with a margin of 8 pixels: surface points coloured by their texel, the nearest wins."""
    p, face_index = trimesh.sample.sample_surface(mesh, points, seed=0)
    uv = np.asarray(mesh.visual.uv)[np.asarray(mesh.faces)[face_index]].mean(1)
    texture = np.asarray(mesh.visual.material.baseColorTexture.convert("RGB"))
    th, tw = texture.shape[:2]
    colours = texture[
        np.clip(((1 - uv[:, 1]) * (th - 1)).round().astype(int), 0, th - 1),
        np.clip((uv[:, 0] * (tw - 1)).round().astype(int), 0, tw - 1),
    ]
    low, high = p.min(0), p.max(0)
    k = (height - 17) / (high[1] - low[1])
    width = int((high[0] - low[0]) * k) + 17
    x = ((p[:, 0] - low[0]) * k).round().astype(int) + 8
    y = ((high[1] - p[:, 1]) * k).round().astype(int) + 8
    image = np.zeros((height, width, 4), np.uint8)
    order = np.argsort(p[:, 2], kind="stable")
    image[y[order], x[order], :3] = colours[order]
    image[y[order], x[order], 3] = 255
    return Image.fromarray(image, "RGBA")
