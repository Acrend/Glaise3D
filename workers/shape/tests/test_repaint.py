"""UltraTex geometry on the CPU, with an unlit texture round trip."""

from __future__ import annotations

import math
import time

import numpy as np
import pytest
import torch
from PIL import Image

from glaise_shape import camera, repaint
from glaise_shape.rasterise import rasterise_mask


@pytest.fixture(scope="module", autouse=True)
def limit_threads():
    # These small drawings finish faster without launching a full thread pool for each operation.
    before = torch.get_num_threads()
    torch.set_num_threads(2)
    yield
    torch.set_num_threads(before)


def cube():
    """A cube with outward normals and a separate UV chart for each face."""
    square = torch.tensor([[-1, -1], [1, -1], [1, 1], [-1, 1]], dtype=torch.float32)
    axes = torch.eye(3)
    corners, normals, triangles, uv = [], [], [], []
    for index in range(6):
        axis = index // 2
        right, up = axes[(axis + 1) % 3], axes[(axis + 2) % 3]
        sign = 1 - index % 2 * 2
        normal = sign * axes[axis]
        corners.append(normal + square[:, :1] * right * sign + square[:, 1:] * up)
        normals.append(normal.expand(4, 3))
        triangles.extend(4 * index + torch.tensor([[0, 1, 2], [0, 2, 3]]))
        tile = torch.tensor([index % 3, index // 3])
        uv.append((tile + 0.06 + (square + 1) * 0.44) / torch.tensor([3, 2]))
    return torch.cat(corners), torch.cat(normals), torch.stack(triangles), torch.cat(uv)


def test_poses_and_projection():
    bases = repaint.poses()
    assert bases.shape == (6, 3, 4)
    eyes = torch.tensor([[0, -1, 0], [-1, 0, 0], [0, 1, 0], [1, 0, 0], [0, 0, 1], [0, 0, -1]])
    torch.testing.assert_close(bases[:, :, 3], eyes * repaint.DISTANCE)
    torch.testing.assert_close(bases[:, :, 2], eyes.float())
    right, up, back = bases[:, :, :3].unbind(dim=2)
    torch.testing.assert_close(torch.linalg.cross(right, up), back)
    torch.testing.assert_close(up[4:], torch.tensor([[0.0, 1.0, 0.0], [0.0, 1.0, 0.0]]))
    for view in range(6):
        xy, depth = repaint.project(torch.zeros(1, 3), view, 64)
        torch.testing.assert_close(xy, torch.full((1, 2), 0.5))
        torch.testing.assert_close(depth, torch.tensor([repaint.DISTANCE]))
    points = torch.tensor([[0.1, 0, 0], [0, 0, 0.1], [0, -0.1, 0]])
    xy, depth = repaint.project(points, 0, 256)
    offset = 0.1 * (6400 / 4096) / 1.67
    torch.testing.assert_close(
        xy, torch.tensor([[0.5 + offset, 0.5], [0.5, 0.5 - offset], [0.5, 0.5]])
    )
    assert depth[2] == pytest.approx(repaint.DISTANCE - 0.1)


def test_frame_turns_towards_the_picture_then_centres_and_scales():
    angle = 0.65
    camera_ray = torch.tensor([math.sin(angle), 0, math.cos(angle)])
    points = torch.stack((camera_ray, -camera_ray, torch.tensor([0, 0.3, 0])))
    points += torch.tensor([3, 0, -1])  # the frame must remove translation after turning
    frame = repaint.frame_for(points, angle)
    world = repaint.to_world(points, frame)
    assert frame.turn == -angle
    assert world.norm(dim=1).max() == pytest.approx(repaint.RADIUS)
    torch.testing.assert_close(world.amin(0) + world.amax(0), torch.zeros(3))
    torch.testing.assert_close(world[0] - world[1], torch.tensor([0.0, -2 * frame.scale, 0.0]))


def test_mv_adapter_poses_match_the_upstream_look_at_cameras():
    azimuth = torch.deg2rad(torch.tensor([-90, 0, 90, 180, 90, 90], dtype=torch.float64))
    elevation = torch.deg2rad(torch.tensor([0, 0, 0, 0, 89.99, -89.99], dtype=torch.float64))
    eye = 1.8 * torch.stack(
        (elevation.cos() * azimuth.cos(), elevation.cos() * azimuth.sin(), elevation.sin()), dim=1
    )
    look_at = -eye / eye.norm(dim=1, keepdim=True)
    world_up = look_at.new_tensor([0, 0, 1]).expand_as(look_at)
    right = torch.linalg.cross(look_at, world_up)
    right /= right.norm(dim=1, keepdim=True)
    up = torch.linalg.cross(right, look_at)
    expected = torch.stack((right, up, -look_at, eye), dim=2)
    rig = repaint.MV_ADAPTER_RIG
    torch.testing.assert_close(repaint.poses(rig).double(), expected, rtol=0, atol=1e-3)


def test_mv_adapter_orthographic_projection_keeps_the_same_xy_at_every_depth():
    points = torch.tensor([[-0.55, -0.5, 0], [-0.55, 0.5, 0], [0.55, 0, 0], [0, 0, 0.55]])
    xy, depth = repaint.project(points, 0, 64, rig=repaint.MV_ADAPTER_RIG)
    torch.testing.assert_close(xy, torch.tensor([[0, 0.5], [0, 0.5], [1, 0.5], [0.5, 0]]))
    torch.testing.assert_close(depth, torch.tensor([1.3, 2.3, 1.8, 1.8]))


def test_mv_adapter_frame_fits_a_box_with_a_largest_half_side_of_point_five():
    positions, _, _, _ = cube()
    positions = positions * torch.tensor([3, 1, 2]) + torch.tensor([2, -3, 1])
    rig = repaint.MV_ADAPTER_RIG
    world = repaint.to_world(positions, repaint.frame_for(positions, 0.32, rig))
    low, high = world.amin(dim=0), world.amax(dim=0)
    torch.testing.assert_close(low, -high)
    assert float((high - low).max() / 2) == pytest.approx(0.5)
    assert float(world.norm(dim=1).max()) > 0.5


def test_mv_adapter_geometry_matches_the_silhouette_and_faces_the_cameras():
    size = 64
    positions, normals, faces, _ = cube()
    rig = repaint.MV_ADAPTER_RIG
    frame = repaint.frame_for(positions, 0, rig)
    world = repaint.to_world(positions, frame)
    # Reverse the vertex normals to exercise the correction for visible back faces.
    rendered = repaint.geometry_views(positions, -normals, faces, frame, size, rig)
    for view, ((mask, points, directions), pose) in enumerate(
        zip(rendered, repaint.poses(rig), strict=True)
    ):
        xy, _ = repaint.project(world, view, size, rig)
        assert mask.shape == (size, size) and mask.dtype == torch.bool
        torch.testing.assert_close(mask, rasterise_mask(xy, faces, size))
        assert mask.any() and (~mask).any()
        assert points.shape == directions.shape == (int(mask.sum()), 3)
        torch.testing.assert_close(directions, pose[:, 2].expand_as(directions))
        torch.testing.assert_close(points @ pose[:, 2], torch.full_like(points[:, 0], 0.5))


def test_mv_adapter_bakes_each_view_onto_its_box_face():
    positions, normals, faces, uv = cube()
    rig = repaint.MV_ADAPTER_RIG
    frame = repaint.frame_for(positions, 0, rig)
    colours = np.array(
        [[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 0], [255, 0, 255], [0, 255, 255]],
        dtype=np.uint8,
    )
    views = np.broadcast_to(colours[:, None, None, :], (6, 64, 64, 3)).copy()
    baked, face_map, _ = repaint.bake(positions, normals, faces, uv, frame, views, 64, 64, rig)
    chart = face_map[face_map >= 0] // 2
    expected = torch.from_numpy(colours[[1, 3, 4, 5, 0, 2]]).float() / 255
    assert set(chart.tolist()) == set(range(6))
    assert (baked.weights > 0).all()
    torch.testing.assert_close(baked.colours, expected[chart])


def test_normals_match_the_silhouette_and_face_the_camera():
    size = 96
    positions, normals, faces, _ = cube()
    frame = repaint.frame_for(positions, 0)
    world = repaint.to_world(positions, frame)
    rendered = repaint.render_normals(positions, normals, faces, frame, size)
    assert rendered.shape == (6, size, size, 4) and rendered.dtype == np.uint8
    for view, pose in enumerate(repaint.poses()):
        rgba = rendered[view]
        xy, _ = repaint.project(world, view, size)
        mask = rasterise_mask(xy, faces, size).numpy()
        np.testing.assert_array_equal(rgba[..., 3], mask.astype(np.uint8) * 255)
        assert mask.any() and (~mask).any()
        assert not rgba[~mask].any()
        centre = rgba[size // 2, size // 2, :3] / 127.5 - 1
        centre[2] *= -1
        np.testing.assert_allclose(centre, pose[:, 2].numpy(), atol=1 / 255 + 1e-8)
    assert not np.array_equal(rendered[4], rendered[5])


def test_normals_flip_the_back_of_an_open_surface():
    points = torch.tensor([[-1.0, -1, 0], [1.0, -1, 0], [0.0, 1, 0]])
    normals = torch.tensor([[0.0, 0, -1]]).expand_as(points)
    faces = torch.tensor([[0, 2, 1]])
    frame = repaint.frame_for(points, 0)
    images = repaint.render_normals(points, normals, faces, frame, size=64)
    np.testing.assert_array_equal(images[0, 32, 32], [128, 0, 128, 255])
    np.testing.assert_array_equal(images[2, 32, 32], [128, 255, 128, 255])


def test_reference_keeps_pixels_and_centres_the_alpha_crop():
    cut_out = Image.new("RGBA", (230, 160))
    cut_out.paste((50, 60, 70, 127), (21, 33, 149, 109))
    reference = repaint.reference(cut_out)
    assert reference.size == (160, 160)
    assert reference.getchannel("A").getbbox() == (16, 42, 144, 118)
    assert reference.getpixel((17, 43)) == (50, 60, 70, 127)
    assert reference.getpixel((0, 0)) == (0, 0, 0, 0)


def draw_texture(world, faces, uv, texture, pose, size):
    """Render the original texture, unlit, with the worker's camera and texture sampler."""
    seen = (world - pose[:, 3]) @ pose[:, :3]
    depth = -seen[:, 2]
    near, far = 0.05, 4.67
    clip = torch.cat(
        (
            seen[:, :2] * (2 * 6400 / 4096),
            ((depth * (far + near) - 2 * far * near) / (far - near))[:, None],
            depth[:, None],
        ),
        dim=1,
    )
    drawing = camera.draw(clip, faces, size)
    colours = camera.Surface(world, faces, uvs=uv, texture=texture).colour(drawing)
    colours[~drawing.covered] = 1
    return (colours * 255).round().byte().numpy()


@pytest.mark.parametrize(("view_size", "channels", "azimuth"), [(192, 3, 0), (128, 2, 0.18)])
def test_bake_round_trips_a_textured_cube(view_size, channels, azimuth):
    start = time.perf_counter()
    positions, normals, faces, uv = cube()
    frame = repaint.frame_for(positions, azimuth)
    world = repaint.to_world(positions, frame)
    axis = (torch.arange(192) + 0.5) / 192
    v, u = torch.meshgrid(axis, axis, indexing="ij")
    gradient = torch.stack((u, v, 0.5 + 0.4 * (10 * u).sin() * (9 * v).cos()), dim=2)
    texture = (gradient[..., :channels] * 255).round().byte()
    views = np.stack(
        [
            draw_texture(world, faces, uv, texture.float() / 255, pose, view_size)
            for pose in repaint.poses()
        ]
    )
    baked, face_map, weight_map = repaint.bake(
        positions,
        normals,
        faces,
        uv,
        frame,
        views,
        texture_size=192,
        depth_size=192,
    )
    own = repaint.sample_texture(texture.numpy(), uv, faces, face_map, weight_map)
    torch.testing.assert_close(own, texture[face_map >= 0].float() / 255, atol=1e-6, rtol=0)
    seen = baked.weights > 0
    coverage = float(seen.float().mean())
    error = float((baked.colours[seen] - own[seen]).abs().mean() * 255)
    print(
        f"\n{view_size}px, {channels} channels: MAE {error:.3f}/255, "
        f"coverage {coverage:.2%}, {time.perf_counter() - start:.3f} s"
    )
    assert coverage > 0.98
    assert error < 2.0


def test_bake_leaves_an_occluded_uv_chart_unpainted():
    positions, normals, faces, uv = cube()
    face_count, vertex_count = len(faces), len(positions)
    # Copy the +Z quad inside the cube, with a UV chart in the gutter.
    positions = torch.cat((positions, positions[16:20] * 0.3))
    normals = torch.cat((normals, normals[16:20]))
    faces = torch.cat((faces, faces[8:10] - 16 + vertex_count))
    uv = torch.cat((uv, torch.tensor([[0.32, 0.07], [0.35, 0.07], [0.35, 0.15], [0.32, 0.15]])))
    frame = repaint.frame_for(positions, 0)
    views = np.full((6, 96, 96, 3), 128, dtype=np.uint8)
    baked, face_map, _ = repaint.bake(positions, normals, faces, uv, frame, views, 128, 96)
    interior = face_map[face_map >= 0] >= face_count
    assert interior.any()
    assert not baked.weights[interior].any()
    assert (baked.weights[~interior] > 0).float().mean() > 0.98


def test_edge_ramp_falls_to_zero_on_both_sides_of_a_depth_jump():
    mask = torch.zeros((24, 24), dtype=torch.bool)
    mask[1:-1, 1:-1] = True
    depth = torch.ones((24, 24))
    depth[:, 16:] += 0.03
    ramp = repaint._edge_ramp(mask, depth)
    assert ramp[12, 0] == ramp[12, 15] == ramp[12, 16] == 0
    assert ramp[12, 1] == pytest.approx(1 / 6)
    assert ramp[12, 6] == 1


def test_combine_keeps_the_own_colour_and_blends_by_weight():
    own = torch.tensor([[0.25, 0.5, 0.75]]).expand(4, 3)
    painted = torch.tensor([[0.75, 0.5, 0.25]]).expand_as(own)
    mix = repaint.Bake(painted, torch.tensor([0, 0.25, 0.5, 1.1]))
    combined = repaint.combine(own, mix, tone=False)
    torch.testing.assert_close(
        combined, torch.stack((own[0], (own[1] + painted[1]) / 2, painted[2], painted[3]))
    )
