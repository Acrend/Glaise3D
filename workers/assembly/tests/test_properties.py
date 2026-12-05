"""What the placement and the merge promise, whatever the prototype measured."""

from __future__ import annotations

import numpy as np
import pytest
import synthetic
import trimesh
from PIL import Image

from glaise_assembly import atlas, facing, image_fit, keycolour, merge, meshes
from glaise_assembly.matrix import compose, euler_xyz
from glaise_assembly.placement import PieceInput, place


def write_box(path, colour=(200, 30, 30, 255)):
    box = trimesh.creation.box(extents=(0.2, 0.4, 0.1))
    box.visual = trimesh.visual.TextureVisuals(
        material=trimesh.visual.material.PBRMaterial(baseColorFactor=colour)
    )
    return synthetic.write_glb(box, path)


def test_merging_two_boxes_keeps_every_face_and_vertex(tmp_path):
    pieces = [
        merge.MergePiece(write_box(tmp_path / "a.glb"), np.eye(4)),
        merge.MergePiece(write_box(tmp_path / "b.glb"), compose([0.5, 0, 0], [0, 30, 0], 2.0)),
    ]
    stats = merge.merge(pieces, tmp_path / "out.glb", 1024)
    assert (stats["faces"], stats["vertices"]) == (24, 16)
    merged = trimesh.load(tmp_path / "out.glb", force="mesh", process=False)
    assert len(merged.faces) == 24 and len(merged.vertices) == 16
    # The second box is where its matrix puts it, twice the size.
    second = np.asarray(merged.vertices)[8:]
    assert np.ptp(second[:, 1]) == pytest.approx(0.8)
    assert second.mean(0) == pytest.approx([0.5, 0.0, 0.0], abs=1e-6)  # GLB stores float32


def test_a_mirrored_piece_still_faces_out(tmp_path):
    mirror = compose([0.3, 0, 0], [0, 20, 0], 1.0, mirror=True)
    assert np.linalg.det(mirror[:3, :3]) < 0
    pieces = [
        merge.MergePiece(write_box(tmp_path / "a.glb"), np.eye(4)),
        merge.MergePiece(write_box(tmp_path / "b.glb"), mirror),
    ]
    merge.merge(pieces, tmp_path / "out.glb", 1024)
    merged = trimesh.load(tmp_path / "out.glb", force="mesh", process=False)
    for part in (slice(0, 12), slice(12, 24)):
        faces = np.asarray(merged.faces)[part]
        corners = np.asarray(merged.vertices)[faces]
        centre = corners.reshape(-1, 3).mean(0)
        winding = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        outward = corners.mean(1) - centre
        assert (np.einsum("ij,ij->i", winding, outward) > 0).all()
    # The stored normals point out too.
    normals = np.asarray(merged.vertex_normals)[8:]
    outward = np.asarray(merged.vertices)[8:] - np.asarray(merged.vertices)[8:].mean(0)
    assert (np.einsum("ij,ij->i", normals, outward) > 0).all()


@pytest.mark.parametrize("size", [1024, 2048, 4096])
def test_bands_fill_the_atlas_exactly(size):
    rng = np.random.default_rng(1)
    for count in (1, 2, 5, 12, 40):
        areas = rng.uniform(0.0, 3.0, count)
        areas[0] = 1e-6  # a tiny piece still gets a usable band
        widths = atlas.band_widths(list(areas), size)
        assert widths.sum() == size
        # Every share is raised to 1/16 before the shares are made to add up to the atlas.
        shares = np.maximum(areas / areas.sum(), 1 / 16)
        assert widths.min() >= np.floor(size / 16 / shares.sum())
        # A larger surface never gets a narrower band (the last one takes the remainder).
        order = np.argsort(areas[:-1], kind="stable")
        assert (np.diff(widths[:-1][order]) >= 0).all()


def test_push_pull_keeps_the_islands_and_fills_the_rest():
    pixels = np.zeros((20, 30, 3), np.uint8)
    pixels[5:10, 5:10] = (250, 10, 10)
    mask = np.zeros((20, 30), bool)
    mask[5:10, 5:10] = True
    filled = atlas.push_pull(pixels, mask)
    assert np.allclose(filled[mask], (250, 10, 10))
    assert np.allclose(filled[~mask], (250, 10, 10))  # only one colour to spread


def test_merged_hair_carries_no_key_colour(files, tmp_path):
    pieces = [
        merge.MergePiece(files["body"], np.eye(4)),
        merge.MergePiece(files["hair"], np.eye(4), "hair", "bright green", files["hair_cutout"]),
    ]
    stats = merge.merge(pieces, tmp_path / "out.glb", 1024)
    merged = trimesh.load(tmp_path / "out.glb", force="mesh", process=False)
    texture = np.asarray(merged.visual.material.baseColorTexture.convert("RGB"))
    hair_band = texture[:, stats["bands"][0] :] / 255.0
    assert not keycolour.is_key(hair_band, "bright green").any()
    hair = meshes.load_mesh(files["hair"])
    assert stats["faces"] < len(meshes.load_mesh(files["body"]).faces) + len(hair.faces)


def test_compose_is_translation_rotation_scale():
    m = compose([1, 2, 3], [10, 20, 30], 2.0)
    point = np.array([0.1, -0.2, 0.3])
    assert m[:3, :3] @ point + m[:3, 3] == pytest.approx(
        euler_xyz([10, 20, 30]) @ (2 * point) + [1, 2, 3]
    )
    # A turn about Y alone is the yaw of the placement.
    assert compose([0, 0, 0], [0, 25, 0], 1.0)[:3, :3] @ point == pytest.approx(
        meshes.rotate_yaw(point[None], 25)[0]
    )


def test_a_turned_head_is_turned_back(files):
    yaw = facing.yaw_to_front(meshes.load_piece(files["head"]).vertices)
    assert abs(yaw + 21) <= 3  # written turned by 21 degrees; searched by steps of 3


def test_a_moved_head_is_found_where_the_picture_shows_it(files, tmp_path):
    """The same character drawn twice, the head moved by a known amount in the second picture:
    the fit on the picture moves the head piece by that amount, in the assembly's units."""
    shift = np.array([0.04, 0.05, 0.0])
    moved = synthetic.textured(synthetic.character_parts(head_shift=tuple(shift)))
    synthetic.render_front(moved).save(tmp_path / "moved.png")
    pieces = [
        PieceInput("body", "body", files["body"]),
        PieceInput("head", "head_hair", files["head_hair"]),
    ]
    before, _ = place(pieces, files["master"])
    after, fit = place(pieces, tmp_path / "moved.png")
    assert before[1].how == after[1].how == "image"
    assert fit["head_method"] == "image"
    body_height = np.ptp(synthetic.textured(synthetic.body_parts()).vertices[:, 1])
    expected = shift / body_height  # the body piece is one unit high
    moved_by = np.asarray(after[1].position) - np.asarray(before[1].position)
    assert moved_by[:2] == pytest.approx(expected[:2], abs=0.01)
    assert after[1].scale == pytest.approx(before[1].scale, rel=0.05)


def test_without_the_picture_everything_comes_from_proportions(files):
    pieces = [
        PieceInput("body", "body", files["body"]),
        PieceInput("head", "head_hair", files["head_hair"]),
    ]
    placed, fit = place(pieces)
    assert [p.how for p in placed] == ["proportions", "proportions"]
    assert fit["head_method"] == "proportions"
    # The body stands on the floor, centred.
    body = meshes.load_piece(files["body"]).vertices * placed[0].scale + placed[0].position
    assert body[:, 1].min() == pytest.approx(0.0, abs=1e-4)


def test_cutout_view_removes_the_key(files):
    image = np.asarray(Image.open(files["hair_cutout"]))
    assert keycolour.is_key(image[..., :3][image[..., 3] > 0] / 255.0, "bright green").any()
    rgb, alpha = image_fit.cutout_view(files["hair_cutout"], 288, "bright green")
    colours = rgb / np.maximum(alpha, 1e-3)[..., None]
    assert not keycolour.is_key(colours[alpha > 0.9], "bright green").any()
