"""A common disk on which the cells of different cameras are compared.

A helper surface is carved from the depth buffers and flattened. It only gives coordinates for
overlap tests: the vertices of the result stay the drawn crossings put on the dense model.

The surface is a disk whose only rim is the neck: a grid of points near the head's own surface,
filled level by level and carved by the cameras; then the lightest closing that leaves no handle
(hair leaves tunnels between its locks and the head), and as a last resort the solid seen from the
vertical axis, which has no handle by construction. The opening is the largest piece of that
surface that is not surface of the model: the section where the body was cut off.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import ndimage, sparse
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

from .source import Source
from .study import Study, StudyError


def carve(
    study: Study, head_positions: np.ndarray, head_triangles: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """The helper surface: a disk whose only rim is the neck. Its vertices and triangles."""
    import trimesh
    from skimage.measure import marching_cubes

    c = study.settings["carve"]
    step = c["step"]
    # Room round the grid: closing must not meet the border, and the surface must close under it.
    pad = 14
    shape = tuple(n + 2 * pad for n in c["shape"])
    origin = np.array(c["origin"]) - pad * step
    pos = np.indices(shape).reshape(3, -1).T * step + origin
    # Only what lies against the surface the head cut gave to the head: not a pauldron that
    # rises beside it. Below the neck, only what hangs in front: a beard, a chin.
    index = np.indices(shape).reshape(3, -1).T
    inside_grid = ((index >= pad) & (index < np.array(shape) - pad)).all(1)
    in_front = (pos[:, 2] > c["front_z"]) & (
        np.abs(pos[:, 0] - c["front_x"]) < c["front_half_width"]
    )
    wanted = inside_grid & ((pos[:, 1] > c["neck"]) | ((pos[:, 1] > c["floor"]) & in_front))
    ids = np.flatnonzero(wanted)
    near, _ = cKDTree(head_positions).query(pos[ids], distance_upper_bound=5 * step)
    keep = np.zeros(len(pos), bool)
    keep[ids[np.isfinite(near)]] = True
    # So far a shell round the surface: fill it level by level (each level is a closed ring),
    # then let the cameras carve what they see through.
    keep = keep.reshape(shape)
    for k in range(shape[1]):
        keep[:, k, :] = ndimage.binary_fill_holes(keep[:, k, :])
    keep = carve_by_cameras(study, c, pos, keep.ravel()).reshape(shape)
    # Hair leaves tunnels between its locks and the head. Closing fills the tunnels narrower than
    # its reach; filling every flat slice along the three axes fills those a lock makes when it
    # leaves the head and touches it again. Take the lightest treatment that leaves no handle.
    axis = ((np.array([c["front_x"], 0, study.settings["centre"][2]]) - origin) / step)[[0, 2]]
    treatments = ((3, None), (5, None), (3, "slices"), (5, "slices"), (3, "round"))
    for reach, treatment in treatments:
        solid = ndimage.binary_fill_holes(ndimage.binary_closing(keep, iterations=reach))
        if treatment == "slices":
            solid = fill_slices(solid)
        if treatment == "round":
            # Always without a handle, at the price of the hollows the axis of the head does
            # not see (behind an ear, under a ponytail).
            solid = seen_from_the_axis(solid, axis)
        parts, count = ndimage.label(solid)
        if count > 1:
            solid = parts == 1 + np.argmax(ndimage.sum(solid, parts, np.arange(1, count + 1)))
        field = ndimage.gaussian_filter(solid.astype(float), 1.15)
        p, t, _, _ = marching_cubes(field, 0.5)
        m = trimesh.Trimesh(p * step + origin, t, process=True)
        m = max(m.split(only_watertight=False, repair=False), key=lambda part: part.area)
        if m.is_watertight and m.euler_number == 2:
            break
    else:
        raise StudyError(
            "map",
            f"the head has handles that closing does not fill (Euler number {m.euler_number}): "
            "hair or an accessory forms a loop",
        )
    # The opening is the largest piece of this surface that is not surface of the model: the
    # section where the body was cut off.
    head = Source(head_positions, head_triangles)
    far = head.distance(m.triangles_center) > 4 * step
    opening = largest_piece(m, far)
    rest = largest_piece(m, ~opening)
    m.update_faces(rest)
    m.remove_unreferenced_vertices()
    if m.euler_number != 1:
        raise StudyError(
            "map",
            "the head surface is not a disk once the neck is opened "
            f"(Euler number {m.euler_number})",
        )
    trimesh.smoothing.filter_laplacian(m, iterations=4, volume_constraint=False)
    m.fix_normals()
    return np.array(m.vertices), np.array(m.faces, dtype=np.int64)


def carve_by_cameras(
    study: Study, c: dict[str, Any], pos: np.ndarray, keep: np.ndarray
) -> np.ndarray:
    """Drop the points of the grid that a camera sees in front of the model."""
    for view in c["views"]:
        depth = study.depth(view)
        ids = np.where(keep)[0]
        xy, d = study.project(view, pos[ids])
        u, v = xy.astype(int).T
        ok = (xy.min(1) >= 0) & (xy.max(1) < study.size)
        keep[ids[ok]] = d[ok] >= depth[v[ok], u[ok]]
    return keep


def seen_from_the_axis(solid: np.ndarray, axis: np.ndarray) -> np.ndarray:
    """At every level, fill from the vertical axis out to the farthest point of the solid in
    each direction: the result is a height field round the axis, so it has no handle."""
    nx, _, nz = solid.shape
    x, z = np.meshgrid(np.arange(nx) - axis[0], np.arange(nz) - axis[1], indexing="ij")
    radius = np.hypot(x, z)
    bins = 360
    angle = ((np.arctan2(z, x) + np.pi) / (2 * np.pi) * bins).astype(int) % bins
    result = np.zeros_like(solid)
    levels = np.flatnonzero(solid.any(axis=(0, 2)))
    for k in levels:
        layer = solid[:, k, :]
        reach = np.full(bins, 1.5)
        np.maximum.at(reach, angle[layer], radius[layer])
        reach = ndimage.maximum_filter1d(reach, 3, mode="wrap")
        result[:, k, :] = radius <= reach[angle]
    return result


def fill_slices(solid: np.ndarray) -> np.ndarray:
    """Fill the holes of every slice of the grid, along each axis, until nothing changes."""
    for _ in range(4):
        before = solid.sum()
        for axis in range(3):
            moved = np.moveaxis(solid, axis, 0)
            for k in range(len(moved)):
                if moved[k].any():
                    moved[k] = ndimage.binary_fill_holes(moved[k], structure=None)
        solid = ndimage.binary_fill_holes(solid)
        if solid.sum() == before:
            break
    return solid


def largest_piece(mesh: Any, chosen: np.ndarray) -> np.ndarray:
    """Among the chosen faces, those of the connected piece with the largest area."""
    import trimesh

    result = np.zeros(len(mesh.faces), bool)
    if not chosen.any():
        return result
    adjacency = mesh.face_adjacency
    inside = chosen[adjacency].all(1)
    pieces = trimesh.graph.connected_components(adjacency[inside], nodes=np.flatnonzero(chosen))
    result[max(pieces, key=lambda piece: mesh.area_faces[piece].sum())] = True
    return result


def flatten(v: np.ndarray, t: np.ndarray) -> dict[str, np.ndarray]:
    """The disk mapped onto the unit circle: its rim on the circle, the inside harmonic.

    Returns the arrays the atlas is made of: `v`, `t`, `b` (the rim, in order) and `uv`.
    """
    import igl

    b = igl.boundary_loop(t)[::-1]
    seg = np.linalg.norm(v[b] - v[np.roll(b, -1)], axis=1)
    theta = np.r_[0, np.cumsum(seg[:-1])] * 2 * np.pi / seg.sum()
    uv = np.zeros((len(v), 2))
    uv[b] = np.stack([np.cos(theta), np.sin(theta)], -1)
    # Positive weights and a convex rim keep the inside injective.
    w = igl.cotmatrix(v, t).tocsr()
    w.setdiag(0)
    w.data = np.clip(w.data, 0.08, 4)
    w.setdiag(0)
    lap = sparse.diags(w.sum(1).A1) - w
    inside = np.setdiff1d(np.arange(len(v)), b)
    uv[inside] = spsolve(lap[inside][:, inside], -(lap @ uv)[inside])
    if not np.isfinite(uv).all():
        raise StudyError("map", "the head surface could not be flattened")
    return {"v": v, "t": t, "b": b, "uv": uv}


class Atlas:
    """The flattened disk, and where a point of the head falls on it."""

    def __init__(self, v: np.ndarray, t: np.ndarray, b: np.ndarray, uv: np.ndarray) -> None:
        import igl

        self.v, self.t, self.b, self.uv = v, t, b, uv
        self.tree = igl.AABB()
        self.tree.init(self.v, self.t)

    def locate(self, points: Any) -> tuple[np.ndarray, np.ndarray]:
        """Disk coordinates of 3D points, and how far each is from the helper surface."""
        import igl

        dist, idx, q = self.tree.squared_distance(self.v, self.t, points)
        tri = self.t[idx]
        weights = igl.barycentric_coordinates(q, *self.v[tri].transpose(1, 0, 2))
        return (weights[:, :, None] * self.uv[tri]).sum(1), np.sqrt(dist)
