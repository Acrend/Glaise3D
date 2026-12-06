"""The port against the prototype: the same synthetic pieces, the same numbers.

`golden.json` was written once by running the prototype's own functions (`services/web/pieces.py`
and `services/web/assemble.py` of the prototype, at the versions of numpy, Pillow, scipy and
trimesh locked here) on the pieces of `synthetic.py`, measured with `measures.py`. The prototype
is not part of this repository; to compute the file again, run the same measurements with its
functions in place of these.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import measures
import numpy as np
import pytest
import trimesh

from glaise_assembly import atlas, block_fit, facing, image_fit, keycolour, merge, meshes, neck
from glaise_assembly.placement import PieceInput, place

GOLDEN = json.loads((Path(__file__).parent / "golden.json").read_text())
KEY = "green"


def close(a, b, tol: float = 1e-9) -> bool:
    return bool(
        np.allclose(
            np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64), atol=tol, rtol=0
        )
    )


def test_yaw_to_front(files):
    for name, expected in GOLDEN["yaw"].items():
        assert facing.yaw_to_front(meshes.load_piece(files[name]).vertices) == expected, name


def test_key_colour(files):
    pal = keycolour.palette(files["hair_cutout"], KEY)
    # The hue is a mean of 32-bit floats: its last digits depend on the processor.
    assert pal.hue == pytest.approx(GOLDEN["palette"]["hue"], abs=1e-4)
    assert int(pal.table.sum()) == GOLDEN["palette"]["cells"]

    mesh = trimesh.load(files["hair"], force="mesh", process=False)
    keep = keycolour.faces_to_keep(mesh, KEY, files["hair_cutout"])
    expected = GOLDEN["faces_to_keep"]
    assert (int(keep.sum()), len(keep)) == (expected["kept"], expected["total"])
    assert int(keycolour.faces_to_keep(mesh, KEY).sum()) == expected["kept_without_cutout"]

    piece = meshes.load_piece(files["hair"], KEY, files["hair_cutout"])
    assert len(piece.vertices) == GOLDEN["hair_bounds"]["vertices"]
    assert len(piece.mannequin) == GOLDEN["hair_bounds"]["mannequin"]

    colours = measures.colour_ramp()
    assert (
        int(keycolour.from_mannequin(colours, KEY, pal).sum())
        == GOLDEN["from_mannequin"]["with_palette"]
    )
    assert (
        int(keycolour.from_mannequin(colours, KEY, None).sum())
        == GOLDEN["from_mannequin"]["without_palette"]
    )
    assert int(keycolour.is_key(colours, KEY).sum()) == GOLDEN["from_mannequin"]["is_key"]
    assert (
        int(keycolour.is_key(colours, KEY, wide=True).sum())
        == GOLDEN["from_mannequin"]["is_key_wide"]
    )

    repaired = keycolour.without_reflection(measures.drifting_texture(), KEY, pal)
    assert measures.digest(repaired) == GOLDEN["without_reflection"]


def test_neck_landmarks(files):
    names = ["top", "neck", "flare", "forehead_width", "neck_width", "height"]
    prototype = ["sommet", "cou", "evase", "front", "largeur_cou", "hauteur"]
    head = meshes.load_piece(files["head"]).vertices
    dummy = meshes.load_piece(files["hair"], KEY, files["hair_cutout"]).mannequin
    for points, expected in ((head, GOLDEN["neck"]["head"]), (dummy, GOLDEN["neck"]["mannequin"])):
        got = asdict(neck.neck_landmarks(points))
        assert close([got[n] for n in names], [expected[p] for p in prototype])


def test_views(files):
    body = meshes.load_piece(files["body"])
    view = measures.view_digest(facing.front_view(body.vertices, body.colours, 288))
    assert view["shape"] == GOLDEN["front_view"]["shape"]
    assert close(
        [view["alpha"], view["rgb"]],
        [GOLDEN["front_view"]["alpha"], GOLDEN["front_view"]["rgb"]],
        1e-6,
    )
    for name, key in (("master", None), ("hair", KEY)):
        path = files["master"] if name == "master" else files["hair_cutout"]
        got = measures.view_digest(image_fit.cutout_view(path, 288, key))
        expected = GOLDEN["cutout_view"][name]
        assert got["shape"] == expected["shape"]
        assert close([got["alpha"], got["rgb"]], [expected["alpha"], expected["rgb"]], 1e-6)


def test_fit_on_the_picture(files):
    candidates = []
    for role, name, keyed in measures.SCENARIOS["three"][0]:
        if keyed:
            view = image_fit.cutout_view(files["hair_cutout"], 288, KEY)
        else:
            g = meshes.load_piece(files[name])
            yaw = facing.yaw_to_front(g.vertices)
            vertices = meshes.rotate_yaw(g.vertices, yaw) if yaw else g.vertices
            view = facing.front_view(vertices, g.colours, 288)
        candidates.append(image_fit.Candidate(role, view))
    found = image_fit.fit_to_master(files["master"], candidates)
    for got, expected in zip(found, GOLDEN["image_fit"], strict=True):
        assert close(measures.fit_digest(got), expected)


@pytest.mark.parametrize("scenario", list(measures.SCENARIOS))
def test_placement(files, scenario):
    spec, with_master, with_block = measures.SCENARIOS[scenario]
    pieces = [
        PieceInput(
            id=role,
            role=role,
            model=files[name],
            cutout=files["hair_cutout"] if keyed else None,
            key=KEY if keyed else None,
        )
        for role, name, keyed in spec
    ]
    master = files["master"] if with_master else None
    block = files["block"] if with_block else None
    placed, _ = place(pieces, master, block)
    for got, expected in zip(placed, GOLDEN["placement"][scenario], strict=True):
        assert close(got.position, expected["position"])
        assert got.scale == pytest.approx(expected["scale"], abs=1e-9)
        assert got.yaw == expected["yaw"]
        assert got.how == expected["how"]


def test_fit_on_the_one_block_model(files):
    hair = block_fit.HairPiece(files["hair"], KEY, files["hair_cutout"])
    fitted, info = block_fit.fit_to_block(
        files["block"], files["body"], files["head"], hair, (0.0, -24.0, 0.0)
    )
    for role in ("body", "head", "hair"):
        assert fitted[role][0] == pytest.approx(GOLDEN["block_fit"][role]["scale"], abs=1e-9)
        assert close(fitted[role][1], GOLDEN["block_fit"][role]["shift"])
    assert info["body"]["front_iou"] == GOLDEN["block_fit"]["front_iou"]
    assert info["head"]["relief_agreement"] == GOLDEN["block_fit"]["relief_agreement"]


def test_head_depth_from_the_one_block_model(files):
    got = block_fit.head_depth_from_block(*measures.depth_inputs(files))
    expected = GOLDEN["head_depth"]
    assert close(
        [got["dz"], got["share"], got["wide"], got["deep"]],
        [expected["dz"], expected["part"], expected["large"], expected["prof"]],
    )


def test_atlas_helpers():
    pixels, mask = measures.islands()
    assert measures.digest(atlas.push_pull(pixels, mask)) == GOLDEN["push_pull"]
    uv, faces = measures.uv_triangles()
    assert int(atlas.coverage(uv, faces, (64, 48)).sum()) == GOLDEN["coverage"]


@pytest.mark.parametrize("name", list(measures.MERGES))
def test_merge(files, tmp_path, name):
    pieces = [
        merge.MergePiece(
            model=files[f],
            matrix=np.eye(4) if m is None else np.asarray(m),
            role=role,
            key=KEY if keyed else None,
            cutout=files["hair_cutout"] if keyed else None,
        )
        for f, m, role, keyed in measures.MERGES[name]
    ]
    out = tmp_path / "model.glb"
    stats = merge.merge(pieces, out, 1024)
    expected = GOLDEN["merge"][name]
    assert (stats["faces"], stats["vertices"]) == (expected["faces"], expected["vertices"])
    assert stats["bands"] == expected["bands"] and stats["maps"] == expected["maps"]
    got = measures.glb_digest(out)
    assert got["face_md5"] == expected["face_md5"]
    assert got["atlas"] == expected["atlas"]
    assert close(
        [got["vertex_sum"], got["vertex_abs_sum"], got["uv_sum"]],
        [expected["vertex_sum"], expected["vertex_abs_sum"], expected["uv_sum"]],
        1e-6,
    )
