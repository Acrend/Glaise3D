"""The eyelids of a redrawn head smoothed before it is laid (ADR 0062), on a synthetic face.

The face is a sphere with a nose and, around each eye, a thin ridge of relief: the eyelashes that
TRELLIS.2 models. A hat brim passes in front of the eyes, closer to the camera than the nose. A
fake detector stands for YuNet: it says where the eyes and the nose are on the picture.
"""

from __future__ import annotations

import io
import math

import numpy as np
import pytest
import torch
from PIL import Image

from glaise_shape import camera, eyes, glb, head

R = 0.5  # the radius of the head
# (longitude, latitude) on the sphere, in radians: the front of the face looks towards +Z.
EYES = ((-0.35, 0.15), (0.35, 0.15))
NOSE = (0.0, -0.12)
NOSE_HEIGHT, NOSE_WIDTH = 0.12 * R, 0.1
# The ridge around each eye: its angular radius, its width and its height.
RING, RIDGE_WIDTH, RIDGE = 0.08, 0.02, 0.02 * R
BRIM_Y = R * math.sin(EYES[0][1]) + 0.12 * R
BRIM_RADII = (0.7 * R, 1.4 * R, 1.8 * R)
SIDE = 768  # the side of the redrawn picture


def direction(longitude, latitude):
    return np.stack(
        np.broadcast_arrays(
            np.cos(latitude) * np.sin(longitude),
            np.sin(latitude),
            np.cos(latitude) * np.cos(longitude),
        ),
        axis=-1,
    )


def angle(directions, towards):
    return np.arccos(np.clip(directions @ direction(*towards), -1, 1))


def ridge(directions):
    """The height of the ridges at each direction."""
    rings = [np.exp(-(((angle(directions, eye) - RING) / RIDGE_WIDTH) ** 2) / 2) for eye in EYES]
    return RIDGE * np.maximum(*rings)


def face(rows=120, columns=200, brim=True, visor=False):
    """The sphere with its nose and ridges, and the brim. Returns (positions, triangles, sphere
    vertex count)."""
    latitudes = np.linspace(-1.45, 1.45, rows)
    longitudes = np.linspace(0, 2 * math.pi, columns, endpoint=False)
    lon, lat = np.meshgrid(longitudes, latitudes)
    directions = direction(lon.ravel(), lat.ravel())
    nose = NOSE_HEIGHT * np.exp(-((angle(directions, NOSE) / NOSE_WIDTH) ** 2) / 2)
    positions = directions * (R + ridge(directions) + nose)[:, None]
    triangles = []
    for row in range(rows - 1):
        for column in range(columns):
            a = row * columns + column
            b = row * columns + (column + 1) % columns
            triangles += [(a, b, b + columns), (a, b + columns, a + columns)]
    parts = [(positions, np.array(triangles))]
    if brim:
        segments = 64
        ring = np.linspace(0, 2 * math.pi, segments, endpoint=False)
        points = [
            (radius * math.sin(t), BRIM_Y, radius * math.cos(t))
            for radius in BRIM_RADII
            for t in ring
        ]
        faces = []
        for band in range(len(BRIM_RADII) - 1):
            for k in range(segments):
                a, b = band * segments + k, band * segments + (k + 1) % segments
                faces += [(a, b, b + segments), (a, b + segments, a + segments)]
        parts.append((np.array(points), np.array(faces)))
    if visor:  # a plate in front of both eyes, nearer than the nose
        y = R * math.sin(EYES[0][1])
        z = R + NOSE_HEIGHT + 0.1 * R
        points = [(x, y + dy, z) for dy in (-0.2 * R, 0.2 * R) for x in (-0.8 * R, 0.8 * R)]
        parts.append((np.array(points), np.array([(0, 1, 3), (0, 3, 2)])))
    offset, all_positions, all_triangles = 0, [], []
    for part_positions, part_triangles in parts:
        all_positions.append(part_positions)
        all_triangles.append(part_triangles + offset)
        offset += len(part_positions)
    return np.concatenate(all_positions), np.concatenate(all_triangles), len(positions)


def framed(positions):
    tensor = torch.from_numpy(positions).float()
    centre, scale = camera.framing(tensor)
    return (tensor - centre) * scale


def unframed(length, positions):
    """A length of the framed model in the units of `positions`."""
    return length / camera.framing(torch.from_numpy(positions).float())[1]


def front_camera(positions, triangles):
    vertices = framed(positions)
    surface = camera.Surface(vertices=vertices, faces=torch.from_numpy(triangles).long())
    every = torch.arange(len(triangles))
    return head.head_camera(surface, camera.start(0.0, 0.0), every)


def on_picture(positions, points, settings):
    """Where the points (in the axes of `positions`) fall on the picture, 0..1."""
    tensor = torch.from_numpy(positions).float()
    centre, scale = camera.framing(tensor)
    matrix, _ = camera.camera_matrix(settings)
    clip = camera.to_clip((torch.as_tensor(points).float() - centre) * scale, matrix)
    ndc = clip[:, :2] / clip[:, 3:4]
    return torch.stack([(ndc[:, 0] + 1) / 2, (1 - ndc[:, 1]) / 2], dim=1).numpy()


def detector_for(positions, settings, score=0.93):
    """A fake YuNet that finds the eyes and the nose where the camera sees them."""
    landmarks = [direction(*eye) * R for eye in EYES] + [direction(*NOSE) * (R + NOSE_HEIGHT)]
    seen = on_picture(positions, np.array(landmarks), settings) * SIDE
    # YuNet gives the right eye of the person first: the one on the left of the picture.
    right, left = sorted(seen[:2], key=lambda point: point[0])
    nose = seen[2]
    row = np.array([0, 0, SIDE, SIDE, *right, *left, *nose, 0, 0, 0, 0, score], np.float32)

    def detect(picture):
        assert picture.shape == (SIDE, SIDE, 3)
        return row[None]

    return detect


def nothing_found(picture):
    return np.zeros((0, 15), np.float32)


PICTURE = np.zeros((SIDE, SIDE, 3), np.uint8)


def window_of(positions, triangles, head_faces=None, detector=None):
    settings = front_camera(positions, triangles)
    landmarks = eyes.find(PICTURE, detector or detector_for(positions, settings))
    head_faces = np.arange(len(triangles)) if head_faces is None else head_faces
    window = eyes.weights(
        framed(positions),
        torch.from_numpy(triangles).long(),
        head_faces,
        head._welded(positions),
        settings,
        landmarks,
    )
    return window, settings


def ridge_height(positions, sphere):
    """The highest point of the ridges above the sphere, around the eyes."""
    directions = positions[:sphere] / np.linalg.norm(positions[:sphere], axis=1, keepdims=True)
    near = np.minimum(*[angle(directions, eye) for eye in EYES]) < RING + 3 * RIDGE_WIDTH
    return float((np.linalg.norm(positions[:sphere], axis=1)[near] - R).max())


# ─── Finding the face ───────────────────────────────────────────────────────────────────────────


def test_the_best_face_gives_the_eyes_and_the_nose_in_picture_coordinates():
    rows = np.zeros((2, 15), np.float32)
    rows[0, 4:10] = (100, 200, 300, 200, 200, 300)
    rows[0, 14] = 0.7
    rows[1, 4:10] = (384, 384, 500, 384, 440, 450)
    rows[1, 14] = 0.95
    found = eyes.find(PICTURE, lambda _: rows)
    assert found is not None and found.score == pytest.approx(0.95)
    assert found.eyes == ((0.5, 0.5), (500 / SIDE, 0.5))
    assert found.nose == (440 / SIDE, 450 / SIDE)


def test_no_face_or_a_doubtful_one_is_no_face():
    assert eyes.find(PICTURE, nothing_found) is None
    doubtful = np.zeros((1, 15), np.float32)
    doubtful[0, 14] = eyes.MIN_SCORE - 0.01
    assert eyes.find(PICTURE, lambda _: doubtful) is None


# ─── The weights and the smoothing ─────────────────────────────────────────────────────────────


def test_the_ridges_flatten_and_the_brim_in_front_of_the_eyes_does_not_move():
    positions, triangles, sphere = face()
    window, _ = window_of(positions, triangles)
    assert window.eyes == 2
    # The brim lies across the windows on the picture, but nearer than the nose: weight 0.
    assert (window.weights[sphere:] == 0).all()
    assert (window.weights[:sphere] > 0).sum() > 100
    welded = head._welded(positions)
    smoothed = eyes.smooth(
        positions,
        np.zeros_like(positions),
        triangles,
        welded,
        window.weights,
        unframed(window.apart, positions),
    )
    assert eyes.PASSES[0] <= smoothed.passes <= eyes.PASSES[1]
    before, after = ridge_height(positions, sphere), ridge_height(smoothed.positions, sphere)
    assert before > 0.9 * RIDGE
    assert after < 0.3 * before, (before, after)
    assert (smoothed.positions[sphere:] == positions[sphere:].astype(np.float32)).all()
    # Away from the eyes nothing moves: the nose, the back of the head.
    still = window.weights == 0
    assert (smoothed.positions[still] == positions[still].astype(np.float32)).all()
    assert 0 < smoothed.largest_move < 2 * RIDGE


def test_without_the_guard_of_the_nose_the_brim_would_have_moved():
    positions, triangles, sphere = face()
    settings = front_camera(positions, triangles)
    landmarks = eyes.find(PICTURE, detector_for(positions, settings))
    brim = on_picture(positions, positions[sphere:], settings)
    eye = np.array(landmarks.eyes)
    apart = np.linalg.norm(eye[1] - eye[0])
    in_window = [
        np.hypot(*((brim - e) / (eyes.WINDOW_ALONG * apart, eyes.WINDOW_ACROSS * apart)).T) < 1
        for e in eye
    ]
    # The test means something: some brim points do lie in the windows on the picture.
    assert np.logical_or(*in_window).any()


def test_the_seam_with_the_body_never_moves():
    positions, triangles, _ = face(brim=False)
    window_all, _ = window_of(positions, triangles)
    # The triangles under the left eye are the body: the points they touch must keep weight 0.
    centres = positions[triangles].mean(axis=1)
    eye = direction(*EYES[1]) * R
    body = (np.linalg.norm(centres - eye, axis=1) < 0.06 * R) & (centres[:, 1] < eye[1])
    window, _ = window_of(positions, triangles, head_faces=np.nonzero(~body)[0])
    touched = np.unique(triangles[body])
    assert (window_all.weights[touched] > 0).any()  # they were in the window
    assert (window.weights[touched] == 0).all()


def test_a_visor_in_front_of_both_eyes_covers_them():
    positions, triangles, _ = face(brim=False, visor=True)
    window, _ = window_of(positions, triangles)
    assert window.eyes == 0 and not (window.weights > 0).any()


def test_points_split_by_the_uv_layout_move_together():
    positions, triangles, _ = face(rows=60, columns=100, brim=False)
    # Each triangle its own three vertices, as an export splits them along its seams.
    split = positions[triangles.ravel()]
    faces = np.arange(len(split)).reshape(-1, 3)
    window, _ = window_of(split, faces)
    welded = head._welded(split)
    normals = np.repeat(np.cross(*(split[faces[:, k]] - split[faces[:, 0]] for k in (1, 2))), 3, 0)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    apart = unframed(window.apart, split)
    smoothed = eyes.smooth(split, normals, faces, welded, window.weights, apart)
    assert smoothed.points > 0
    for point in np.unique(welded[window.weights > 0])[:200]:
        copies = smoothed.positions[welded == point]
        assert (copies == copies[0]).all()
    moved = window.weights > 0
    assert np.allclose(np.linalg.norm(smoothed.normals[moved], axis=1), 1, atol=1e-5)
    assert (smoothed.normals[~moved] == normals[~moved].astype(np.float32)).all()


# ─── The normal map ─────────────────────────────────────────────────────────────────────────────


def test_the_normal_map_is_flattened_under_the_weights_only():
    uvs = np.array([(0.1, 0.1), (0.4, 0.1), (0.1, 0.4), (0.6, 0.6), (0.9, 0.6), (0.6, 0.9)])
    triangles = np.array([(0, 1, 2), (3, 4, 5)])
    weights = np.array([1.0, 1.0, 1.0, 0.0, 0.0, 0.0])
    tilted = np.full((64, 64, 3), (200, 128, 200), np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(tilted).save(buffer, format="PNG")
    flattened = eyes.flatten_normal_map(buffer.getvalue(), uvs, triangles, weights, "cpu")
    pixels = np.array(Image.open(io.BytesIO(flattened)))
    assert tuple(pixels[12, 12]) == (128, 128, 255)  # inside the weighted triangle
    assert tuple(pixels[45, 45]) == (200, 128, 200)  # inside the other
    assert tuple(pixels[60, 2]) == (200, 128, 200)  # far from both


# ─── In the projection of the head ─────────────────────────────────────────────────────────────


def lathe_head():
    from test_head import PROFILE, lathe, refined, textured

    positions, triangles = lathe(refined(PROFILE), segments=48)
    model = textured(positions, triangles)
    cut = head.cut(model.positions, model.triangles)
    surface = head.surface_of(model, "cpu")
    faces = torch.from_numpy(cut.head_faces).long()
    settings = head.head_camera(surface, camera.start(0.0, 0.0), faces)
    render = head.draw_head(surface, faces, settings, size=SIDE)
    picture = head.with_silhouette(Image.new("RGB", (SIDE, SIDE), (230, 20, 20)), render)
    return model, cut, settings, picture


def lathe_detector(model, settings):
    """Eyes and nose on the front of the lathe's head (radius 0.08, from 0.86 to 0.96)."""
    points = np.array([(-0.03, 0.925, 0.074), (0.03, 0.925, 0.074), (0.0, 0.9, 0.08)])
    seen = on_picture(model.positions.astype(np.float64), points, settings) * SIDE
    row = np.array([0, 0, SIDE, SIDE, *seen[0], *seen[1], *seen[2], 0, 0, 0, 0, 0.9], np.float32)
    return lambda picture: row[None]


def project(model, cut, settings, picture, **options):
    projected = head.project(
        model, cut.head_faces, cut.neck_y, [float(v) for v in settings], picture, "cpu", **options
    )
    return projected, glb.decode(projected.glb)


def test_the_head_is_laid_with_its_eyelids_smoothed_and_its_seam_kept():
    model, cut, settings, picture = lathe_head()
    detector = lathe_detector(model, settings)
    projected, after = project(model, cut, settings, picture, smooth_eyes=True, detector=detector)
    facts = projected.facts["eyes"]
    assert facts["smoothed"] is True and facts["eyes"] == 2
    assert facts["vertices"] > 0 and eyes.PASSES[0] <= facts["passes"] <= eyes.PASSES[1]
    assert facts["largest_move"] > 0
    moved = (after.positions != model.positions).any(axis=1)
    assert moved.any()
    body = np.setdiff1d(np.arange(len(model.triangles)), cut.head_faces)
    assert not moved[model.triangles[body]].any()  # the body and the seam never move
    assert not moved[model.triangles[cut.head_faces]].all()
    assert projected.facts["reprojection"]["accepted"] is True


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"smooth_eyes": False}, "turned_off"),
        ({"smooth_eyes": True, "detector": nothing_found}, "no_face"),
        ({"smooth_eyes": True, "detector": None}, "no_detector"),
    ],
    ids=["turned off", "no face", "no detector"],
)
def test_a_head_laid_without_smoothing_keeps_its_mesh_and_says_why(options, reason):
    model, cut, settings, picture = lathe_head()
    projected, after = project(model, cut, settings, picture, **options)
    assert projected.facts["eyes"] == {"smoothed": False, "skipped": reason}
    assert (after.positions == model.positions).all()
    assert (after.normals == model.normals).all()
    assert (after.triangles == model.triangles).all() and (after.uvs == model.uvs).all()
    assert after.normal_png == model.normal_png
