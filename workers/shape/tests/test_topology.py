"""The head topology study, stage by stage, on small synthetic shapes and drawings."""

from __future__ import annotations

import itertools
import json
import math

import numpy as np
import pytest
from heads import CENTRE, RADIUS, character, draw_ellipse, draw_grid, textured_glb
from PIL import Image, ImageDraw

from glaise_shape import glb
from glaise_shape.topology import checks, landmarks, stages
from glaise_shape.topology.assemble import one_vertex_per_place
from glaise_shape.topology.atlas import Atlas
from glaise_shape.topology.audit import closed_loops
from glaise_shape.topology.bundle import Bundle, Drawing, Request
from glaise_shape.topology.cells import extract
from glaise_shape.topology.derive import chin_height
from glaise_shape.topology.quads import divide, quality, untangle
from glaise_shape.topology.source import Source, from_glb, welded
from glaise_shape.topology.study import Study, StudyError, obj_text, read_obj_text
from glaise_worker import InvalidParams
from glaise_worker.params import parse

# ─── The study, its cameras and its files ──────────────────────────────────────────────────────


def a_study(size=1024):
    """Two cameras 1 away from the origin: one in front (+Z), one on the right (+X)."""
    front = {"eye": [0, 0, 1], "rot": np.eye(3).tolist()}
    side = {"eye": [1, 0, 0], "rot": [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]}
    return Study({"size": size, "focal": 2000.0, "views": {"6": front, "9": side}})


def test_a_point_lifted_from_its_pixel_and_depth_is_the_point():
    study = a_study()
    points = np.array([[0.01, 0.02, 0.0], [-0.03, 0.05, 0.1], [0.0, 0.0, -0.2]])
    for view in (6, 9):
        xy, depth = study.project(view, points)
        assert np.allclose(study.lift(view, xy, depth), points)
    xy, depth = study.project(6, np.zeros((1, 3)))
    assert np.allclose(xy, [[512, 512]]) and np.allclose(depth, [1])  # on the optical axis


def test_a_failure_names_its_stage_and_view():
    assert (
        str(StudyError("read", "the drawing is blank", 6)) == "read, view 6: the drawing is blank"
    )
    assert str(StudyError("audit", "the mesh folds")) == "audit: the mesh folds"
    with pytest.raises(StudyError, match=r"^read, view 7: the cage drawing is missing"):
        a_study().drawing_path("cage", 7)
    with pytest.raises(StudyError, match="no depth buffer"):
        a_study().depth(6)


def test_an_obj_is_read_back_as_it_was_written():
    vertices = np.array([[0.123456789, 1, 2], [3, 4, 5], [6, 7, 8.5], [9, 10, 11]])
    text = obj_text(vertices, [[0, 1, 2, 3]])
    assert text.splitlines()[0] == "v 0.12345679 1.00000000 2.00000000"
    assert text.splitlines()[-1] == "f 1 2 3 4"
    read, faces = read_obj_text(text)
    assert faces == [[0, 1, 2, 3]] and np.allclose(read, vertices, atol=5e-9)


def test_a_bundle_is_read_back_as_it_was_written():
    bundle = Bundle(
        model="jobs/a/model.glb",
        settings="jobs/b/settings.json",
        data="jobs/b/topology.npz",
        face="jobs/b/face.png",
        requests=[Request("cage", 6, "jobs/b/render_6.png", 768)],
    )
    text = bundle.dumps()
    assert json.loads(text)["format"] == "glaise3d.topology/1" and "drawings" not in text
    assert Bundle.loads(text) == bundle
    bundle.drawings = [Drawing("cage", 6, "jobs/c/topology_cage_6.png")]
    assert Bundle.loads(bundle.dumps()) == bundle
    assert bundle.drawing("cage", 6) == "jobs/c/topology_cage_6.png"
    assert bundle.drawing("contour", 6) is None


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        json.dumps({"format": "glaise3d.head/1"}),
        json.dumps({"format": "glaise3d.topology/1", "model": "m.glb"}),
        json.dumps(
            {
                "format": "glaise3d.topology/1",
                **{key: "a" for key in ("model", "settings", "data", "face")},
                "requests": [{"role": "sketch", "view": 6, "render": "r.png", "size": 768}],
            }
        ),
    ],
)
def test_anything_but_a_bundle_is_refused(text):
    with pytest.raises(ValueError):
        Bundle.loads(text)


# ─── Reading a drawing ─────────────────────────────────────────────────────────────────────────


def drawn_grid(cells=6, size=256, margin=40):
    """A grey square crossed by a grid of dark lines, on white, and the mask of the square."""
    picture = Image.new("RGB", (size, size), (255, 255, 255))
    pen = ImageDraw.Draw(picture)
    pen.rectangle([margin, margin, size - margin, size - margin], fill=(150, 150, 150))
    step = (size - 2 * margin) / cells
    for k in range(1, cells):
        at = margin + k * step
        pen.line([(at, margin), (at, size - margin)], (0, 0, 0), 2)
        pen.line([(margin, at), (size - margin, at)], (0, 0, 0), 2)
    mask = np.zeros((size, size), bool)
    mask[margin : size - margin, margin : size - margin] = True
    return picture, mask, step


def test_the_cells_of_a_drawn_grid_are_its_squares():
    picture, mask, step = drawn_grid()
    points, polygons, skipped, count = extract(picture, mask)
    assert count == 36
    # The cells along the silhouette are cut by it: only the 4 x 4 inner ones are read.
    assert len(polygons) == 16 and skipped["cut by the silhouette"] == 20
    for polygon in polygons:
        assert len(polygon) == 4
        corners = points[polygon]
        sides = np.linalg.norm(corners - np.roll(corners, 1, axis=0), axis=1)
        assert np.allclose(sides, step, atol=2.5)


def test_a_blank_drawing_has_no_cell():
    picture = Image.new("RGB", (128, 128), (150, 150, 150))
    points, polygons, _, _ = extract(picture, np.ones((128, 128), bool))
    assert len(points) == 0 and polygons == []


# ─── Quads, loops and the checks of a mesh ─────────────────────────────────────────────────────


def test_corners_that_fall_on_one_place_of_the_disk_are_one_vertex():
    # Two triangles of two views that meet at one corner, each with a vertex of its own there.
    uv = [(0.0, 0.0), (1.0, 0.0), (0.5, 0.5), (0.5, 0.5), (1.0, 1.0), (0.0, 1.0)]
    faces = one_vertex_per_place(uv, [[0, 1, 2], [3, 4, 5]])
    assert faces == [[0, 1, 2], [2, 4, 5]]


def test_a_triangle_becomes_three_quads_and_its_cuts_run_on_through_a_quad():
    v = np.array(
        [[0, 0, 0], [1, 0, 0], [2, 0, 0], [0, 1, 0], [1, 1, 0], [2, 1, 0], [1, 2, 0]], float
    )
    # Two quads side by side and a triangle on top of the right one.
    faces = [[0, 1, 4, 3], [1, 2, 5, 4], [4, 5, 6]]
    points, quads, labels = divide(v, faces, [1, 2, 3])
    assert all(len(q) == 4 for q in quads)
    # The triangle gives three quads; the cut of its bottom edge goes on straight through the
    # right quad, which becomes two. The left quad is left whole.
    assert len(quads) == 1 + 2 + 3 and labels == [1, 2, 2, 3, 3, 3]
    assert quads[0] == [0, 1, 4, 3]
    assert (quality(points, np.array(quads)) > 0).all()


def test_quads_pushed_through_each_other_are_separated_and_a_healthy_mesh_is_left_alone():
    # A sheet folded in a U, its two sides 0.2 apart, one corner pushed through the other side.
    profile = [(x, 0.0) for x in range(6)] + [(5.3, 0.1)] + [(x, 0.2) for x in range(5, -1, -1)]
    v = np.array([[x, y, z] for z in range(7) for x, y in profile], dtype=float)
    n = len(profile)
    q = [[j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i]
         for j in range(6) for i in range(n - 1)]  # fmt: skip
    fans = np.array(q)[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3)
    assert checks.crossing_pairs(v, fans) == 0
    assert np.array_equal(untangle(v, q), v)
    pushed = v.copy()
    pushed[3 * n + 2, 1] = 0.35
    assert checks.crossing_pairs(pushed, fans) > 0
    apart = untangle(pushed, q)
    assert checks.crossing_pairs(apart, fans) == 0
    assert quality(apart, np.array(q)).min() > 0
    # The rim does not move, nor what is far from the crossing.
    assert np.array_equal(apart[:n], v[:n]) and np.array_equal(apart[-n:], v[-n:])


def test_a_folded_quad_has_no_quality():
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], float)
    assert quality(v, np.array([[0, 1, 3, 2]]))[0] == pytest.approx(1)
    assert quality(v, np.array([[0, 1, 2, 3]]))[0] <= 0  # a bow tie


def annulus(segments=12, circles=5):
    """Quads between concentric circles: every inner circle is a closed loop."""
    v, faces = [], []
    for c in range(circles):
        for k in range(segments):
            angle = 2 * math.pi * k / segments
            v.append(((1 + c) * math.cos(angle), (1 + c) * math.sin(angle), 0))
    for c in range(circles - 1):
        for k in range(segments):
            a, b = c * segments + k, c * segments + (k + 1) % segments
            faces.append([a, b, b + segments, a + segments])
    return np.array(v), faces


def test_the_inner_circles_of_an_annulus_are_its_closed_loops():
    v, faces = annulus()
    directed = {e for p in faces for e in zip(p, p[1:] + p[:1], strict=True)}
    rim = {a: b for a, b in directed if (b, a) not in directed}
    loops = list(closed_loops(faces, rim))
    assert len(loops) == 3
    assert sorted(sorted({int(np.hypot(*v[a][:2]).round()) for a in p}) for p in loops) == [
        [2],
        [3],
        [4],
    ]


def fans(faces):
    return np.array([[p[0], a, b] for p in faces for a, b in itertools.pairwise(p[1:])])


def test_an_annulus_is_one_orientable_manifold():
    v, faces = annulus()
    t = fans(faces)
    assert checks.components(t) == 1
    assert checks.edge_manifold(t) and checks.vertex_manifold(t) and checks.orientable(t)
    assert checks.crossing_pairs(v, t) == 0


def test_a_mobius_strip_cannot_be_oriented():
    segments = 10
    v, t = [], []
    for k in range(segments):
        angle = 2 * math.pi * k / segments
        for side in (-1, 1):
            twist = angle / 2
            radius = 2 + 0.5 * side * math.cos(twist)
            v.append(
                (radius * math.cos(angle), radius * math.sin(angle), 0.5 * side * math.sin(twist))
            )
    for k in range(segments):
        a, b = 2 * k, 2 * k + 1
        c, d = (2 * k + 2, 2 * k + 3) if k < segments - 1 else (1, 0)  # the half turn
        t += [[a, c, b], [b, c, d]]
    t = np.array(t)
    assert checks.edge_manifold(t) and checks.components(t) == 1
    assert not checks.orientable(t)


def test_the_checks_find_pieces_and_non_manifold_edges_and_vertices():
    two = np.array([[0, 1, 2], [3, 4, 5]])
    assert checks.components(two) == 2
    three_on_an_edge = np.array([[0, 1, 2], [1, 0, 3], [0, 1, 4]])
    assert not checks.edge_manifold(three_on_an_edge)
    bow_tie = np.array([[0, 1, 2], [0, 3, 4]])  # two fans that touch at one vertex
    assert checks.edge_manifold(bow_tie) and not checks.vertex_manifold(bow_tie)


def test_triangles_that_cut_through_each_other_are_counted_once():
    v = np.array(
        [
            [0, 0, 0], [1, 0, 0], [0, 1, 0],  # flat on z = 0
            [0.2, 0.2, -0.5], [0.3, 0.2, 0.5], [0.2, 0.3, 0.5],  # through the first
            [5, 5, 5], [6, 5, 5], [5, 6, 5],  # far away
            [0, 0, 0], [-1, 0, 0], [0, -1, 1],  # touches the first at a shared vertex only
            [0.1, 0.1, 0], [0.6, 0.1, 0], [0.1, 0.6, 0],  # overlaps the first in its plane
        ],
        float,
    )  # fmt: skip
    t = np.arange(15).reshape(5, 3)
    t[3, 0] = 0  # really shares the vertex: such a pair is never tested
    # The second and the fifth triangles meet the first, and each other.
    assert checks.crossing_pairs(v, t) == 3
    assert checks.crossing_pairs(v, t[[0, 2, 3]]) == 0


def test_the_crossing_test_holds_when_the_pairs_come_in_several_batches(monkeypatch):
    v, faces = annulus(segments=40, circles=12)
    v = np.column_stack([v[:, :2], 0.01 * v[:, 0] ** 2])  # bent, so the boxes overlap in z
    t = fans(faces)
    monkeypatch.setattr(checks, "PAIRS_AT_ONCE", 50)
    assert checks.crossing_pairs(v, t) == 0
    crossing = np.vstack([v, [[3, 3, -1], [3.5, 3, 1], [3, 3.5, 1]]])
    assert checks.crossing_pairs(crossing, np.vstack([t, [[len(v), len(v) + 1, len(v) + 2]]])) > 0


# ─── The dense model ───────────────────────────────────────────────────────────────────────────


def test_the_split_points_of_a_textured_model_are_welded_and_queried():
    positions, triangles = character()
    model = glb.decode(textured_glb(positions, triangles))
    assert len(model.positions) == 3 * len(triangles)  # every triangle its own corners
    v, t = welded(model.positions, model.triangles)
    assert len(v) == len(positions) and len(t) == len(triangles)
    source = Source(v, t)
    above = CENTRE + np.array([0, RADIUS + 0.01, 0])
    assert source.distance(above[None])[0] == pytest.approx(0.01, abs=1e-3)
    assert np.allclose(source.closest(above[None])[0], CENTRE + np.array([0, RADIUS, 0]), atol=1e-3)


# ─── The whole study on a synthetic head ───────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def prepared():
    model = glb.decode(textured_glb(*character()))
    return model, stages.prepare(model, "jobs/gen/model.glb", None)


def drawn(prepared_study):
    """The study with the grid of the ball drawn over every render, as the image model would."""
    model, prepared = prepared_study
    study = Study(json.loads(json.dumps(prepared.settings)), prepared.depths)
    return model, prepared, study


def draw_all(study, prepared, folder):
    for role, view, _ in stages.REQUESTS:
        path = folder / f"{role}_{view}.png"
        draw_grid(study, view, prepared.renders[view]).save(path)
        study.drawings[(role, view)] = path


def window_on_the_ball(study, folder, offset=(0.35, 0.2, 0.92), axes=(40, 22), drawing=True):
    """A ring window round a point of the front of the ball, its contour drawn if asked."""
    xy, _ = study.project(6, (CENTRE + RADIUS * np.array(offset))[None])
    centre = [float(xy[0, 0]), float(xy[0, 1])]
    if drawing:
        path = study.drawings[("contour", 6)]
        with Image.open(path) as picture:
            draw_ellipse(picture.convert("RGB"), centre, axes).save(path)
    return {
        "name": "left eye",
        "view": 6,
        "drawing": "contour",
        "centre": centre,
        "axes": list(axes),
        "tilt": 0,
        "grid": [6, 2],
        "scales": [0.66, 1, 1.4],
    }


def test_the_preparation_derives_cameras_and_renders_from_the_model(prepared):
    _, prepared = prepared
    settings = prepared.settings
    assert settings["source"] == "jobs/gen/model.glb" and settings["size"] == 1024
    assert settings["head"]["neck"] == pytest.approx(0.81, abs=0.015)
    assert sorted(prepared.depths) == list(range(6, 18))
    assert sorted(prepared.renders) == list(range(6, 15))  # the views that are drawn over
    front = prepared.depths[6]
    assert np.isinf(front[0, 0])
    # The pixels of the ball, lifted back to 3D by their depth, lie on the ball.
    study = Study(settings, prepared.depths)
    ys, xs = np.mgrid[200:600:20, 300:700:20]
    xy = np.column_stack([xs.ravel(), ys.ravel()]).astype(float)
    points = study.lift(6, xy, front[ys.ravel(), xs.ravel()])
    assert np.allclose(np.linalg.norm(points - CENTRE, axis=1), RADIUS, atol=1e-3)
    render = np.asarray(prepared.renders[6])
    assert render.shape == (1024, 1024, 3) and (render[0, 0] == 255).all()
    assert 95 <= render[512, 512, 0] < 255  # grey on the head
    assert np.asarray(prepared.face)[512, 512].tolist() == [200, 160, 130]  # its texture
    # The common disk has one rim, mapped onto the unit circle.
    atlas = prepared.atlas
    assert np.allclose(np.linalg.norm(atlas["uv"][atlas["b"]], axis=1), 1)
    assert (np.linalg.norm(atlas["uv"], axis=1) <= 1 + 1e-9).all()
    arrays = prepared.arrays()
    assert {"depth_6", "atlas_v", "atlas_uv", "head_positions", "head_triangles"} <= set(arrays)


def test_the_built_mesh_follows_the_drawings_and_passes_the_audit(prepared, tmp_path):
    model, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    window = window_on_the_ball(study, tmp_path)
    atlas = Atlas(*(prepared.atlas[key] for key in ("v", "t", "b", "uv")))
    built = stages.build(study, atlas, from_glb(model), None, None, rings=[window])
    facts = built.facts
    assert facts["valid"] and facts["quads"] == facts["faces"] > 300
    assert facts["crossings"] == 0 and facts["folded"] == 0 and facts["rims"] == 1
    assert facts["loops"] == [len(built.loops)] and len(built.loops) >= 1
    assert built.windows[0]["confidence"] > 0.42 and built.warnings == []
    v, quads = read_obj_text(built.obj)
    assert all(len(q) == 4 for q in quads)
    # Fitted to the model: the vertices lie on the ball, the neck or the body.
    assert np.percentile(from_glb(model).distance(v), 95) < 0.03 * RADIUS
    report = stages.report_of("jobs/gen/model.glb", built, model_height=1.0)
    assert report["format"] == "glaise3d.topology-report/1" and report["valid"]
    assert report["quads"] == len(quads) and report["vertices"] == len(v)
    assert report["checks"] == {
        "all_quads": True,
        "one_rim": True,
        "connected": True,
        "manifold": True,
        "crossings": 0,
        "folded": 0,
    }
    [ring] = report["rings"]
    assert ring["name"] == "left eye" and ring["loops"] >= 1 and ring["disabled"] is False
    for loop in report["loops"]:
        assert all(0 <= a < len(v) for a in loop)
    assert sorted(built.pictures) == [6]


def test_a_turned_off_window_is_left_out(prepared, tmp_path):
    model, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    window = {**window_on_the_ball(study, tmp_path), "disabled": True}
    atlas = Atlas(*(prepared.atlas[key] for key in ("v", "t", "b", "uv")))
    built = stages.build(study, atlas, from_glb(model), None, None, rings=[window])
    assert built.facts["valid"] and built.windows[0]["disabled"] is True


def test_a_window_that_leaves_the_model_is_refused(prepared, tmp_path):
    model, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    window = {**window_on_the_ball(study, tmp_path), "centre": [60.0, 60.0]}
    atlas = Atlas(*(prepared.atlas[key] for key in ("v", "t", "b", "uv")))
    built = stages.build(study, atlas, from_glb(model), None, None, rings=[window])
    assert built.refusal.startswith("rings, view 6: the window of ring 0 (left eye)")
    assert built.obj is None and built.facts is None and built.loops == []
    # The window comes back to be corrected, on its drawing.
    assert built.windows[0]["centre"] == [60.0, 60.0] and built.windows[0]["loops"] == 0
    assert sorted(built.pictures) == [6]


def test_two_windows_that_overlap_are_refused(prepared, tmp_path):
    model, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    window = window_on_the_ball(study, tmp_path)
    other = {
        **window,
        "name": "right eye",
        "centre": [window["centre"][0] + 20, window["centre"][1]],
    }
    atlas = Atlas(*(prepared.atlas[key] for key in ("v", "t", "b", "uv")))
    built = stages.build(study, atlas, from_glb(model), None, None, rings=[window, other])
    assert "the rings left eye and right eye overlap" in built.refusal and built.obj is None


def test_a_mesh_that_fails_the_audit_is_not_handed_out(prepared, tmp_path, monkeypatch):
    model, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    audit = stages.audit

    def failing(*args):
        facts, loops = audit(*args)
        return {**facts, "crossings": 3, "valid": False}, loops

    monkeypatch.setattr(stages, "audit", failing)
    atlas = Atlas(*(prepared.atlas[key] for key in ("v", "t", "b", "uv")))
    window = window_on_the_ball(study, tmp_path)
    built = stages.build(study, atlas, from_glb(model), None, None, rings=[window])
    assert built.obj is None and built.loops == [] and "3 crossing" in built.refusal
    report = stages.report_of("m.glb", built, 1.0)
    assert report["valid"] is False and report["refusal"] == built.refusal
    assert report["checks"]["crossings"] == 3 and report["quads"] > 0
    assert report["rings"][0]["loops"] == 0


def test_a_blank_drawing_fails_with_its_view(prepared, tmp_path):
    model, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    prepared.renders[8].save(study.drawings[("cage", 8)])  # nothing drawn over view 8
    atlas = Atlas(*(prepared.atlas[key] for key in ("v", "t", "b", "uv")))
    with pytest.raises(StudyError, match=r"^read, view 8: no cell could be read"):
        stages.build(study, atlas, from_glb(model), None, None, rings=[])


def a_face(study, eyes=((-0.35, 0.2, 0.92), (0.35, 0.2, 0.92)), nose=(0, -0.1, 1),
           mouth=((-0.25, -0.45, 0.86), (0.25, -0.45, 0.86)), score=0.9):  # fmt: skip
    """A detector that finds a face with these points of the ball, as YuNet gives it: the eye
    on the right of the picture first."""
    points = [CENTRE + RADIUS * np.array(p) for p in (eyes[1], eyes[0], nose, mouth[1], mouth[0])]
    xy, _ = study.project(6, np.array(points))
    row = np.concatenate([[100, 100, 800, 800], xy.ravel(), [score]])

    def detect(picture):
        assert picture.shape == (1024, 1024, 3)
        return row[None].astype(np.float32)

    return detect


def test_windows_are_proposed_round_the_features_and_settled_on_the_drawings(prepared, tmp_path):
    _, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    detector = a_face(study)
    face = landmarks.detect_face(prepared.face, detector)
    assert face["eyes"][0][0] < face["eyes"][1][0]  # the left of the picture first
    # A contour round the left eye only.
    path = study.drawings[("contour", 6)]
    eye = landmarks.face_windows(face)[0]
    with Image.open(path) as picture:
        draw_ellipse(picture.convert("RGB"), eye["centre"], eye["axes"]).save(path)
    warnings: list[str] = []
    windows = stages.propose(study, prepared.face, detector, warnings)
    assert [w["name"] for w in windows] == list(landmarks.NAMES)
    by_name = {w["name"]: w for w in windows}
    assert not by_name["left eye"]["disabled"]
    assert by_name["left eye"]["confidence"] > landmarks.MIN_CONFIDENCE
    assert by_name["left eye"]["centre"] == pytest.approx(eye["centre"], abs=8)
    assert by_name["mouth"]["drawing"] == "front"
    assert {by_name["left ear"]["view"], by_name["right ear"]["view"]} == {9, 10}
    for window in windows:
        if window["disabled"]:
            assert (
                f"{window['name']}: no clear contour was drawn, its ring was left out" in warnings
            )


def test_without_a_face_no_window_is_proposed(prepared, tmp_path):
    _, prepared, study = drawn(prepared)
    draw_all(study, prepared, tmp_path)
    with pytest.raises(StudyError, match=r"^propose, view 6: no face was found"):
        stages.propose(study, prepared.face, a_face(study, score=0.3), [])
    with pytest.raises(StudyError, match="no face detector"):
        stages.propose(study, prepared.face, None, [])


def test_the_chin_is_under_the_mouth_as_far_as_the_mouth_is_under_the_eyes(prepared):
    _, prepared, study = drawn(prepared)
    face = landmarks.detect_face(prepared.face, a_face(study))
    eyes_y = CENTRE[1] + 0.2 * RADIUS
    mouth_y = CENTRE[1] - 0.45 * RADIUS
    assert chin_height(study, face) == pytest.approx(eyes_y - 2.3 * (eyes_y - mouth_y), abs=1e-3)
    assert chin_height(study, None) is None


def test_a_model_with_no_neck_cannot_be_studied():
    box = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    faces = np.array([
        [0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
        [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3],
    ])  # fmt: skip
    model = glb.decode(textured_glb(box, faces))
    with pytest.raises(StudyError, match=r"^derive: no head could be cut from the model"):
        stages.prepare(model, "m.glb", None)


# ─── The two jobs of the shape worker ──────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def prepared_job(tmp_path_factory):
    """`shape.topology_prepare` run once on the synthetic head, in a data directory of its own."""
    import threading

    from glaise_shape import worker as worker_module
    from glaise_worker import Job

    data = tmp_path_factory.mktemp("data")
    (data / "jobs" / "gen").mkdir(parents=True)
    (data / "jobs" / "gen" / "model.glb").write_bytes(textured_glb(*character()))
    output = data / "jobs" / "prepare"
    output.mkdir()
    seen = []
    job = Job("prepare", data, output, threading.Event(), seen.append)
    patch = pytest.MonkeyPatch()
    patch.setattr(worker_module, "face_detector", lambda: None)
    worker = worker_module.ShapeWorker()
    params = parse(worker_module.TopologyPrepareParams, {"model": "jobs/gen/model.glb"})
    result = worker.topology_prepare(params, job)
    patch.undo()
    return data, result, seen


def draw_over(data, bundle_path, seed_folder="drawn"):
    """What `image.topology` does, with the grid of the ball instead of the image model: the
    drawings, and the bundle passed on with them."""
    bundle = Bundle.loads((data / bundle_path).read_text())
    settings = json.loads((data / bundle.settings).read_text())
    with np.load(data / bundle.data) as arrays:
        depths = {int(k[6:]): arrays[k] for k in arrays.files if k.startswith("depth_")}
    study = Study(settings, depths)
    folder = data / "jobs" / seed_folder
    folder.mkdir(exist_ok=True)
    bundle.drawings = []
    for request in bundle.requests:
        with Image.open(data / request.render) as render:
            picture = draw_grid(study, request.view, render)
        path = folder / f"topology_{request.role}_{request.view}.png"
        picture.save(path)
        study.drawings[(request.role, request.view)] = path
        bundle.drawings.append(Drawing(request.role, request.view, str(path.relative_to(data))))
    (folder / "topology.json").write_text(bundle.dumps())
    return f"jobs/{seed_folder}/topology.json", study


def run_build(data, topology, rings=None, monkeypatch=None):
    import threading

    from glaise_shape import worker as worker_module
    from glaise_worker import Job

    output = data / "jobs" / "build"
    output.mkdir(exist_ok=True)
    seen = []
    job = Job("build", data, output, threading.Event(), seen.append)
    worker = worker_module.ShapeWorker()
    values = {"topology": topology}
    if rings is not None:
        values["rings"] = rings
    params = parse(worker_module.TopologyBuildParams, values)
    return worker.topology_build(params, job), seen


def test_the_tasks_run_on_the_cpu_with_a_model_that_is_code():
    from glaise_shape import worker as worker_module

    worker = worker_module.ShapeWorker()
    specs = {spec.name: spec for spec in worker.tasks()}
    topology = worker_module.TOPOLOGY
    for name in ("shape.topology_prepare", "shape.topology_build"):
        assert specs[name].lane == "cpu" and not specs[name].starts_creation
        assert specs[name].model == topology.id and specs[name].model_ids == (topology.id,)
    assert topology.role == "topology" and topology.vram_mb == 0 and not topology.repos
    assert topology.ram_mb > 0 and topology.licence.commercial_use == "allowed"
    schema = specs["shape.topology_build"].schema()
    assert schema["required"] == ["topology"]
    window = schema["properties"]["rings"]["items"]
    assert window["properties"]["drawing"]["enum"] == ["contour", "front", "cage"]
    assert set(window["required"]) == {"name", "view", "drawing", "centre", "axes", "tilt", "grid",
                                       "scales"}  # fmt: skip


def test_the_preparation_writes_the_bundle_the_image_model_reads(prepared_job):
    data, result, seen = prepared_job
    roles = [artefact.role for artefact in result.artefacts]
    assert roles[:4] == ["topology", "topology_settings", "topology_data", "topology_face"]
    assert roles[4:] == ["topology_render"] * 9
    bundle = Bundle.loads((data / result.artefacts[0].path).read_text())
    assert bundle.model == "jobs/gen/model.glb" and bundle.drawings is None
    assert bundle.settings == result.artefacts[1].path and bundle.face == result.artefacts[3].path
    asked = [(r.role, r.view, r.size) for r in bundle.requests]
    assert asked == [
        *(("cage", view, 768) for view in range(6, 15)),
        ("contour", 6, 768),
        ("contour", 9, 768),
        ("contour", 10, 768),
        ("front", 6, 1024),
    ]
    renders = {artefact.path for artefact in result.artefacts[4:]}
    assert {r.render for r in bundle.requests} == renders
    with Image.open(data / bundle.requests[0].render) as render:
        assert render.size == (1024, 1024)
    with np.load(data / bundle.data) as arrays:
        assert "depth_17" in arrays.files and "atlas_uv" in arrays.files
    assert result.metadata["source_model"] == "jobs/gen/model.glb"
    assert result.metadata["neck_raised_by_the_face"] is False
    assert seen[-1].fraction == pytest.approx(0.95)


def test_the_build_writes_the_mesh_its_report_and_the_windows(prepared_job):
    data, prepared_result, _ = prepared_job
    topology, study = draw_over(data, prepared_result.artefacts[0].path)
    window = window_on_the_ball(study, data)
    result, seen = run_build(data, topology, rings=[window])
    roles = [artefact.role for artefact in result.artefacts]
    assert roles == ["topology_mesh", "topology_report", "topology_windows"]
    mesh, report_file, windows = result.artefacts
    assert mesh.media_type == "model/obj" and mesh.path.endswith("head_quads.obj")
    text = (data / mesh.path).read_text()
    assert {line.split()[0] for line in text.splitlines()} == {"v", "f"}
    report = json.loads((data / report_file.path).read_text())
    assert report["format"] == "glaise3d.topology-report/1" and report["valid"]
    assert report["model"] == "jobs/gen/model.glb"
    # In thousandths of the model's height: the flat quads cut under the curve of the ball.
    assert 0 < report["distance_p95"] < 10
    assert report["rings"][0]["confidence"] > 0.42 and report["warnings"] == []
    assert windows.path.endswith("windows_6.png")
    assert result.metadata["quads"] == report["quads"] and result.metadata["valid"]
    assert result.metadata["proposed_rings"] is False
    assert all(0 <= progress.fraction <= 1 for progress in seen)
    # The windows of the report are accepted back as they are.
    again, _ = run_build(data, topology, rings=report["rings"])
    assert json.loads((data / again.artefacts[1].path).read_text())["quads"] == report["quads"]


def test_the_build_asks_for_the_drawings(prepared_job):
    data, prepared_result, _ = prepared_job
    with pytest.raises(InvalidParams, match="has not drawn over it yet"):
        run_build(data, prepared_result.artefacts[0].path)


def test_a_window_on_a_drawing_the_bundle_lacks_is_refused(prepared_job):
    data, prepared_result, _ = prepared_job
    topology, study = draw_over(data, prepared_result.artefacts[0].path, "drawn-again")
    window = {**window_on_the_ball(study, data, drawing=False), "view": 7}
    with pytest.raises(InvalidParams, match=r"`rings\[0\]`: the bundle has no contour drawing"):
        run_build(data, topology, rings=[window])


def test_a_refused_build_hands_back_its_windows_and_a_study_without_a_face_fails(prepared_job):
    data, prepared_result, _ = prepared_job
    topology, study = draw_over(data, prepared_result.artefacts[0].path, "drawn-off")
    window = {**window_on_the_ball(study, data, drawing=False), "centre": [60.0, 60.0]}
    result, _ = run_build(data, topology, rings=[window])
    # No mesh, but a report with the reason and the window, to be corrected and sent back.
    assert [a.role for a in result.artefacts] == ["topology_report", "topology_windows"]
    report = json.loads((data / result.artefacts[0].path).read_text())
    assert report["refusal"].startswith("rings, view 6: the window of ring 0")
    assert report["valid"] is False and report["checks"] is None and report["quads"] == 0
    assert report["rings"][0]["centre"] == [60.0, 60.0]
    assert result.metadata["refusal"] == report["refusal"]
    # Without a face detector no window can be proposed.
    with pytest.raises(StudyError, match="no face detector"):
        run_build(data, topology)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"view": 5}, "view"),
        ({"drawing": "sketch"}, "drawing"),
        ({"scales": [1, 0.8]}, "grow outwards"),
        ({"grid": [0, 2]}, "grid"),
        ({"centre": [1]}, "centre"),
    ],
)
def test_a_wrong_window_is_refused(change, message):
    from glaise_shape.worker import TopologyBuildParams

    window = {"name": "left eye", "view": 6, "drawing": "contour", "centre": [500, 300],
              "axes": [40, 20], "tilt": 0, "grid": [6, 2], "scales": [0.7, 1]}  # fmt: skip
    with pytest.raises(InvalidParams, match=message):
        parse(TopologyBuildParams, {"topology": "t.json", "rings": [{**window, **change}]})
