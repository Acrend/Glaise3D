"""The cut of a character's head, the files the head's jobs pass on, and the projection."""

from __future__ import annotations

import io
import json
import math

import numpy as np
import pytest
import torch
from PIL import Image

from glaise_shape import glb, head

SEGMENTS = 24
# A character turned on a lathe, height 1, its axis on Y: a body, a neck, a head. (height, radius)
PROFILE = [
    (0.00, 0.09),
    (0.70, 0.09),
    (0.76, 0.09),
    (0.80, 0.04),
    (0.84, 0.04),
    (0.86, 0.08),
    (0.96, 0.08),
    (1.00, 0.02),
]


def lathe(profile, segments=SEGMENTS):
    """Rings at each height of `profile`, joined by quads: one connected surface.

    The triangles are wound to face away from the axis, as the skin of a model faces outwards:
    the projection leaves alone a surface that it sees from behind.
    """
    positions, triangles = [], []
    for y, r in profile:
        for k in range(segments):
            angle = 2 * math.pi * k / segments
            positions.append((r * math.cos(angle), y, r * math.sin(angle)))
    for ring in range(len(profile) - 1):
        for k in range(segments):
            a, b = ring * segments + k, ring * segments + (k + 1) % segments
            c, d = a + segments, b + segments
            triangles += [(a, d, b), (a, c, d)]
    return np.array(positions, dtype=np.float64), np.array(triangles, dtype=np.int64)


RINGS = 73


def refined(profile, rings=RINGS):
    """The same profile with `rings` rings, so that pieces can be cut on any height. Their step
    is not a multiple of the step of the sections: no section runs along a ring."""
    heights = np.linspace(profile[0][0], profile[-1][0], rings)
    ys, rs = zip(*profile, strict=True)
    return [(float(y), float(np.interp(y, ys, rs))) for y in heights]


def strip(top_left, top_right, bottom_y, depth):
    """A braid: a strip that hangs from two points down to `bottom_y`, `depth` behind them."""
    rows = 12
    positions, triangles = [], []
    for row in range(rows + 1):
        share = row / rows
        for x, y, z in (top_left, top_right):
            positions.append((x, y + (bottom_y - y) * share, z - depth * share))
    for row in range(rows):
        a = 2 * row
        triangles += [(a, a + 1, a + 3), (a, a + 3, a + 2)]
    return np.array(positions), np.array(triangles)


def box(low, high):
    corners = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], np.float64)
    positions = np.array(low) + corners * (np.array(high) - np.array(low))
    faces = [
        (0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
        (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3),
    ]  # fmt: skip
    return positions, np.array(faces)


def joined(*parts):
    positions, triangles, offset = [], [], 0
    for part_positions, part_triangles in parts:
        positions.append(part_positions)
        triangles.append(part_triangles + offset)
        offset += len(part_positions)
    return np.concatenate(positions), np.concatenate(triangles)


def character():
    """The lathe, a braid attached to the back of the head, and a pauldron beside the neck.

    Returns the mesh and the triangle ranges of the braid and of the pauldron.
    """
    body = lathe(refined(PROFILE))
    positions = body[0]
    # Two neighbouring points at the back (-Z) of the ring nearest 0.90: the braid starts exactly
    # there, so that it is one piece with the head, and falls to 0.60.
    heights = np.linspace(PROFILE[0][0], PROFILE[-1][0], RINGS)
    ring = int(np.argmin(abs(heights - 0.90))) * SEGMENTS
    back = ring + SEGMENTS * 3 // 4
    braid = strip(positions[back], positions[back + 1], 0.60, 0.03)
    pauldron = box((0.14, 0.78, -0.04), (0.20, 0.86, 0.04))
    mesh = joined(body, braid, pauldron)
    first_braid = len(body[1])
    first_pauldron = first_braid + len(braid[1])
    return (
        mesh,
        range(first_braid, first_pauldron),
        range(first_pauldron, first_pauldron + len(pauldron[1])),
    )


# ─── The cut ────────────────────────────────────────────────────────────────────────────────────


def test_the_cut_is_made_on_the_neck_under_the_head():
    (positions, triangles), _, _ = character()
    cut = head.cut(positions, triangles)
    assert 0.79 <= cut.neck_share <= 0.85
    centres = positions[triangles].mean(axis=1)
    lathe_faces = np.arange(len(lathe(refined(PROFILE))[1]))
    in_head = np.isin(lathe_faces, cut.head_faces)
    assert (in_head == (centres[lathe_faces, 1] > cut.neck_y)).all()
    assert len(cut.seam_edges) == SEGMENTS  # one ring around the neck
    assert np.allclose(positions[cut.seam_vertices, 1], positions[cut.seam_vertices[0], 1])


def test_a_braid_that_falls_below_the_neck_follows_the_head():
    (positions, triangles), braid, _ = character()
    cut = head.cut(positions, triangles)
    assert set(braid) <= set(cut.head_faces.tolist())
    below = positions[triangles[list(braid)]].mean(axis=1)[:, 1] < cut.neck_y
    assert cut.moved_to_head == int(below.sum()) > 0


def test_a_pauldron_beside_the_neck_stays_with_the_body():
    (positions, triangles), _, pauldron = character()
    cut = head.cut(positions, triangles)
    above = positions[triangles[list(pauldron)]].mean(axis=1)[:, 1] > cut.neck_y
    assert above.any()  # it rises above the plane...
    assert not set(pauldron) & set(cut.head_faces.tolist())  # ...and is not the head


def test_points_split_by_the_uv_layout_are_one_point():
    """The export duplicates the points along the seams of the UV layout: the braid must still
    be one piece with the head when its first points are copies of the head's."""
    (positions, triangles), braid, _ = character()
    copies = positions[triangles[braid.start]]
    extra = np.arange(len(positions), len(positions) + 3)
    positions = np.concatenate([positions, copies])
    triangles = triangles.copy()
    triangles[braid.start] = extra
    cut = head.cut(positions, triangles)
    assert set(braid) <= set(cut.head_faces.tolist())


def test_a_model_with_no_neck_is_refused():
    positions, triangles = lathe(refined([(0.0, 0.08), (1.0, 0.08)]))
    with pytest.raises(ValueError, match="no neck"):
        head.cut(positions, triangles)


def test_an_empty_model_is_refused():
    with pytest.raises(ValueError, match="empty"):
        head.cut(np.zeros((3, 3)), np.zeros((0, 3), dtype=np.int64))


# ─── The files ──────────────────────────────────────────────────────────────────────────────────


def bundle(**changes):
    values = {
        "model": "jobs/a/model.glb",
        "cut": "jobs/b/head_cut.npz",
        "render": "jobs/b/head.png",
        "camera": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
        "neck_y": 0.82,
    }
    return head.Bundle(**{**values, **changes})


def test_a_bundle_is_read_back_as_it_was_written():
    written = bundle(picture="jobs/c/head_picture.png", source="jobs/b/head_source.png")
    assert head.Bundle.loads(written.dumps()) == written
    assert json.loads(bundle().dumps())["format"] == head.FORMAT
    assert "picture" not in json.loads(bundle().dumps())


def test_the_source_picture_is_cut_where_the_render_is_framed():
    """Seen from the picture's own camera, the head cut from the picture lies over the render."""
    positions, triangles = lathe(refined(PROFILE))
    model = textured(positions, triangles)
    cut = head.cut(model.positions, model.triangles)
    surface = head.surface_of(model, "cpu")
    faces = torch.from_numpy(cut.head_faces).long()
    # The camera of the "source picture": the whole model in the frame.
    settings = head.head_camera(surface, torch.zeros(6), torch.arange(len(model.triangles)))
    whole = surface.draw(settings, 256)
    alpha = (whole.covered.float() * 255).byte().numpy()
    picture = Image.fromarray(np.stack([alpha] * 4, axis=-1), "RGBA")
    crop = head.source_head(surface, settings, faces, picture)
    render = head.draw_head(surface, faces, head.head_camera(surface, settings, faces), size=128)
    assert crop.size == (head.DRAW_SIZE, head.DRAW_SIZE)
    head_alpha = np.asarray(render.split()[-1].resize(crop.size)) > 127
    crop_alpha = np.asarray(crop.split()[-1]) > 127
    # The crop also holds the neck below the head: the render's head must lie inside it.
    assert (crop_alpha[head_alpha]).mean() > 0.95


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        json.dumps([1, 2]),
        json.dumps({"format": "other/1"}),
        json.dumps({"format": head.FORMAT, "model": "m"}),
        bundle(camera=[1.0, 2.0]).dumps(),
        bundle().dumps().replace("0.1", "NaN"),
    ],
)
def test_anything_but_a_bundle_is_refused(text):
    with pytest.raises(ValueError):
        head.Bundle.loads(text)


def test_the_head_faces_are_read_back_for_the_model_they_were_cut_on():
    (positions, triangles), _, _ = character()
    cut = head.cut(positions, triangles)
    data = head.save_cut(cut, len(triangles))
    assert (head.load_head_faces(data, len(triangles)) == cut.head_faces).all()
    with pytest.raises(ValueError, match="another model"):
        head.load_head_faces(data, len(triangles) + 1)


# ─── The projection ─────────────────────────────────────────────────────────────────────────────


def textured(positions, triangles, side=512):
    """The character in a GLB with a grey texture, each triangle its own texel square."""
    count = len(triangles)
    columns = math.ceil(math.sqrt(count))
    cell = 1.0 / columns
    vertices, uvs, faces = [], [], []
    for index, triangle in enumerate(triangles):
        u, v = (index % columns) * cell, (index // columns) * cell
        corners = [(u + 0.1 * cell, v + 0.1 * cell), (u + 0.9 * cell, v + 0.1 * cell),
                   (u + 0.1 * cell, v + 0.9 * cell)]  # fmt: skip
        for point, uv in zip(triangle, corners, strict=True):
            vertices.append(positions[point])
            uvs.append(uv)
        faces.append((3 * index, 3 * index + 1, 3 * index + 2))
    vertices = np.array(vertices)
    a, b, c = (vertices[np.array(faces)[:, k]] for k in range(3))
    normals = np.repeat(np.cross(b - a, c - a), 3, axis=0)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-12
    grey = io.BytesIO()
    Image.new("RGB", (side, side), (128, 128, 128)).save(grey, format="PNG")
    material = io.BytesIO()
    Image.new("RGB", (8, 8), (255, 128, 0)).save(material, format="PNG")
    model = glb.Model(
        positions=vertices,
        normals=normals,
        uvs=np.array(uvs),
        triangles=np.array(faces, dtype=np.int64),
        base_colour_png=grey.getvalue(),
        metallic_roughness_png=material.getvalue(),
    )
    return glb.decode(glb.encode(model))


def test_the_redrawn_head_changes_the_head_only():
    positions, triangles = lathe(refined(PROFILE))
    model = textured(positions, triangles)
    cut = head.cut(model.positions, model.triangles)
    # The front of the character, filling the frame: azimuth, elevation, distance, zoom, shift.
    surface = head.surface_of(model, "cpu")
    settings = head.head_camera(surface, torch.zeros(6), torch.from_numpy(cut.head_faces).long())
    render = head.draw_head(surface, torch.from_numpy(cut.head_faces).long(), settings, size=128)
    red = head.with_silhouette(Image.new("RGB", (128, 128), (230, 20, 20)), render)
    projected = head.project(
        model, cut.head_faces, cut.neck_y, [float(v) for v in settings], red, "cpu"
    )
    after = glb.decode(projected.glb)
    assert after.positions.shape == model.positions.shape  # the mesh never changes
    assert (after.triangles == model.triangles).all()
    texture = after.base_colour[..., :3].astype(int)
    columns = math.ceil(math.sqrt(len(model.triangles)))
    side = texture.shape[0]

    def redness(index):
        """Red minus blue of a texel well inside the square `textured` gave to a triangle."""
        u = (index % columns + 0.4) / columns
        v = (index // columns + 0.4) / columns
        pixel = texture[int(v * side), int(u * side)]
        return int(pixel[0]) - int(pixel[2])

    # The picture reaches the part of the head that faces the camera squarely: 0.196 of its
    # texels take most of their colour from it, and 144 of its 576 triangles are red (measured).
    assert projected.facts["reprojection"]["coverage"] > 0.1
    assert np.mean([redness(index) > 40 for index in cut.head_faces]) > 0.15
    # The texels of the body keep their grey.
    body = np.setdiff1d(np.arange(len(model.triangles)), cut.head_faces)
    for index in body[:: max(1, len(body) // 50)]:
        assert abs(redness(index)) < 10
    assert projected.facts["head_texel_count"] > 0
