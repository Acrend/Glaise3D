"""Checks of a triangle mesh: its connected pieces, whether it is a manifold, and the pairs of its
triangles that cut through each other.

The lab measured these with Open3D, a library of several hundred megabytes. The same definitions
are written here with numpy and scipy:

- two triangles are connected when they share an edge;
- an edge is manifold when at most two triangles share it; a vertex is manifold when the
  triangles round it form one fan, joined by the edges that end at the vertex;
- a mesh is orientable when its triangles can be turned so that every shared edge is walked
  once in each direction;
- two triangles that share no vertex cross when they have a point in common.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

# Candidate pairs of triangles examined at once by the crossing test: bounds its memory.
PAIRS_AT_ONCE = 1 << 20


def _edge_triangles(triangles: np.ndarray) -> dict[tuple[int, int], list[int]]:
    shared: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (a, b, c) in enumerate(triangles.tolist()):
        for x, y in ((a, b), (b, c), (c, a)):
            shared[(x, y) if x < y else (y, x)].append(i)
    return shared


def components(triangles: np.ndarray) -> int:
    """How many pieces the triangles make, joined by shared edges."""
    if len(triangles) == 0:
        return 0
    rows, columns = [], []
    for owners in _edge_triangles(triangles).values():
        rows.extend(owners[:-1])
        columns.extend(owners[1:])
    count = len(triangles)
    graph = coo_matrix((np.ones(len(rows)), (rows, columns)), shape=(count, count))
    return int(connected_components(graph, directed=False)[0])


def edge_manifold(triangles: np.ndarray) -> bool:
    """No edge is shared by more than two triangles (an edge of the rim has one)."""
    return all(len(owners) <= 2 for owners in _edge_triangles(triangles).values())


def vertex_manifold(triangles: np.ndarray) -> bool:
    """The triangles round every vertex form one fan."""
    around: dict[int, list[int]] = defaultdict(list)
    for i, corners in enumerate(triangles.tolist()):
        for a in corners:
            around[a].append(i)
    shared = _edge_triangles(triangles)
    for vertex, star in around.items():
        # Walk the fan from one triangle, through the edges that end at this vertex.
        seen = {star[0]}
        stack = [star[0]]
        while stack:
            for other in triangles[stack.pop()].tolist():
                if other == vertex:
                    continue
                key = (vertex, other) if vertex < other else (other, vertex)
                for neighbour in shared[key]:
                    if neighbour not in seen:
                        seen.add(neighbour)
                        stack.append(neighbour)
        if len(seen) != len(star):
            return False
    return True


def orientable(triangles: np.ndarray) -> bool:
    """The triangles can be turned so that every shared edge runs both ways (manifold edges)."""
    shared = _edge_triangles(triangles)
    if any(len(owners) > 2 for owners in shared.values()):
        return False
    # Each triangle gets a turn, +1 or -1; neighbours must agree. A walk through the pieces gives
    # every triangle the turn its first neighbour asks for, then every edge is checked.
    count = len(triangles)
    neighbours: dict[int, list[tuple[int, bool]]] = defaultdict(list)
    for (x, y), owners in shared.items():
        if len(owners) == 2:
            i, j = owners
            # Same direction in both triangles: one of them must be turned over.
            flip = _runs(triangles[i], x, y) == _runs(triangles[j], x, y)
            neighbours[i].append((j, flip))
            neighbours[j].append((i, flip))
    turn = np.zeros(count, dtype=np.int8)
    for first in range(count):
        if turn[first]:
            continue
        turn[first] = 1
        stack = [first]
        while stack:
            i = stack.pop()
            for j, flip in neighbours[i]:
                wanted = -turn[i] if flip else turn[i]
                if turn[j] == 0:
                    turn[j] = wanted
                    stack.append(j)
                elif turn[j] != wanted:
                    return False
    return True


def _runs(corners: np.ndarray, x: int, y: int) -> bool:
    """Whether the triangle walks its edge from x to y (rather than from y to x)."""
    a, b, c = corners.tolist()
    return (a, b) == (x, y) or (b, c) == (x, y) or (c, a) == (x, y)


def crossing_pairs(positions: np.ndarray, triangles: np.ndarray) -> int:
    """How many pairs of triangles that share no vertex have a point in common."""
    return len(crossings(positions, triangles))


def crossings(positions: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """The pairs of triangles that share no vertex and have a point in common ([N, 2] indices).

    The pairs whose boxes overlap are found by sweeping along x (sorted by their lowest x, a
    triangle can only meet those that start before it ends), then each is tested exactly.
    """
    corners = positions[triangles]  # [T, 3, 3]
    low, high = corners.min(1), corners.max(1)
    order = np.argsort(low[:, 0], kind="stable")
    low, high, sorted_triangles = low[order], high[order], triangles[order]
    sorted_corners = corners[order]
    ends = np.searchsorted(low[:, 0], high[:, 0], side="right")
    after = np.maximum(ends - np.arange(len(order)) - 1, 0)
    found = [np.empty((0, 2), dtype=np.int64)]
    start = 0
    while start < len(order):
        # As many triangles as fit in the budget of pairs, and at least one.
        reach = np.cumsum(after[start:])
        stop = start + max(1, int(np.searchsorted(reach, PAIRS_AT_ONCE, side="right")))
        counts = after[start:stop]
        first = np.repeat(np.arange(start, stop), counts)
        offsets = np.arange(int(counts.sum())) - np.repeat(np.cumsum(counts) - counts, counts)
        second = first + 1 + offsets
        start = stop
        overlap = ((low[first] <= high[second]) & (low[second] <= high[first])).all(1)
        first, second = first[overlap], second[overlap]
        a, b = sorted_triangles[first], sorted_triangles[second]
        apart = ~(a[:, :, None] == b[:, None, :]).any((1, 2))
        first, second = first[apart], second[apart]
        if len(first):
            meet = triangles_meet(sorted_corners[first], sorted_corners[second])
            found.append(np.column_stack([order[first[meet]], order[second[meet]]]))
    return np.concatenate(found)


def triangles_meet(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """For pairs of triangles ([N, 3, 3] each), whether they have a point in common.

    Two convex shapes are apart exactly when some axis separates their projections. For two
    triangles the axes to try are the two normals, the nine cross products of an edge of each,
    and, for triangles in one plane, the directions in its plane across each of their edges.
    """
    edges_p = np.roll(p, -1, axis=1) - p  # [N, 3, 3]
    edges_q = np.roll(q, -1, axis=1) - q
    normal_p = np.cross(edges_p[:, 0], edges_p[:, 1])
    normal_q = np.cross(edges_q[:, 0], edges_q[:, 1])
    axes = [normal_p[:, None], normal_q[:, None]]
    axes.append(np.cross(edges_p[:, :, None], edges_q[:, None, :]).reshape(-1, 9, 3))
    axes.append(np.cross(normal_p[:, None], edges_p))
    axes.append(np.cross(normal_q[:, None], edges_q))
    candidates = np.concatenate(axes, axis=1)  # [N, 17, 3]
    on_p = np.einsum("nac,nkc->nak", candidates, p)  # [N, 17, 3]
    on_q = np.einsum("nac,nkc->nak", candidates, q)
    separated = (on_p.max(2) < on_q.min(2)) | (on_q.max(2) < on_p.min(2))
    # The cross product of two edges that are parallel, or nearly, is no direction at all: what
    # it would separate is rounding noise.
    scale = np.maximum(
        np.linalg.norm(edges_p, axis=2).max(1), np.linalg.norm(edges_q, axis=2).max(1)
    )
    usable = np.linalg.norm(candidates, axis=2) > 1e-9 * scale[:, None] ** 2
    return ~(separated & usable).any(1)
