"""Turn the mixed surface into quads only, then fit it to the dense model.

A triangle needs a midpoint on each side. A split is carried across the opposite edge of every
quad it meets, until it reaches another triangle or the rim, so lines stay continuous.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
from scipy import sparse

from . import checks
from .assemble import edges, norm
from .source import Source
from .study import StudyError


def key(a: int, b: int) -> tuple[int, int]:
    return min(a, b), max(a, b)


def straight_cuts(faces: list[list[int]]) -> set[tuple[int, int]]:
    """The edges to cut in two: every side of a triangle, carried straight across the quads."""
    opposite: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    cut: set[tuple[int, int]] = set()
    for p in faces:
        ring = [key(*e) for e in edges(p)]
        if len(p) == 3:
            cut.update(ring)
        else:
            for j, e in enumerate(ring):
                opposite[e].append(ring[j - 2])
    stack = list(cut)
    while stack:
        for edge in opposite[stack.pop()]:
            if edge not in cut:
                stack.append(edge)
                cut.add(edge)
    return cut


def divide(
    v: np.ndarray, faces: list[list[int]], labels: list[int]
) -> tuple[np.ndarray, list[list[int]], list[int]]:
    """Every polygon made of quads: a triangle into three, a quad crossed by a cut into two."""
    cut = straight_cuts(faces)
    pts = list(v)
    mid = {}
    for a, b in sorted(cut):
        mid[a, b] = len(pts)
        pts.append((v[a] + v[b]) / 2)
    result: list[list[int]] = []
    out_labels: list[int] = []
    for p, label in zip(faces, labels, strict=True):
        mids = [mid.get(key(*e)) for e in edges(p)]
        n = len(mids) - mids.count(None)
        before = len(result)
        if n == 0:
            result.append(p)
        elif n == len(p):
            c = len(pts)
            pts.append(v[p].mean(0))
            result.extend([[a, mids[j], c, mids[j - 1]] for j, a in enumerate(p)])
        else:
            # A quad crossed by one line: the two cut sides face each other.
            if len(p) != 4 or n != 2:
                raise StudyError("quads", f"a polygon of {len(p)} sides is cut on {n} of them")
            j = next(j for j in range(4) if mids[j] and not mids[j - 1])
            a, b, c, d = p[j:] + p[:j]
            x, _, z, _ = mids[j:] + mids[:j]
            if z is None:
                raise StudyError("quads", "a quad is cut on two sides that touch")
            result.extend([[a, x, z, d], [x, b, c, z]])
        out_labels.extend([label] * (len(result) - before))
    return np.array(pts), result, out_labels


def quality(v: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Smallest corner sine of each quad against its mean normal. Zero or less: a folded quad."""
    e = v[np.roll(q, -1, axis=1)] - v[q]
    e /= np.maximum(norm(e, axis=2, keepdims=True), 1e-14)
    normals = np.cross(e, np.roll(e, -1, axis=1))
    mean = normals.mean(1)
    mean /= np.maximum(norm(mean, axis=1, keepdims=True), 1e-14)
    return (normals * mean[:, None]).sum(2).min(1)


def fit(source: Source, v: np.ndarray, faces: list[list[int]]) -> np.ndarray:
    """Draw the vertices to the dense model while keeping the quads even. `v` changes in place."""
    q = np.array(faces)
    a, b = np.array([e for p in faces for e in edges(p)]).T
    adj = sparse.csr_matrix((np.ones(len(a)), (a, b)), shape=(len(v), len(v)))
    adj = adj.maximum(adj.T)
    adj = sparse.diags(1 / adj.sum(1).A1) @ adj
    target = v.copy()
    # Damp the displacement instead of snapping an eyelid onto a neighbouring fold of the
    # source. Keep smoothing local around distorted corners.
    for step in range(24):
        score = quality(v, q)
        alpha = np.full(len(v), 0.12 if step < 5 else 0.026)
        np.maximum.at(alpha, q, np.clip(0.53 - score[:, None], 0, 0.55))
        near = source.closest(v)
        v += alpha[:, None] * (adj @ v - v) + 0.13 * (near - v) + 0.035 * (target - v)
    for _ in range(45):
        score = quality(v, q)
        if score.min() > 0.10:
            break
        bad = q[score <= 0.10]
        # At a reflex corner move the offending vertex towards the midpoint of its neighbours,
        # then a little beyond.
        u = v[bad]
        e = np.roll(u, -1, axis=1) - u
        n = np.cross(e, np.roll(e, -1, axis=1))
        facing = (n * n.mean(1)[:, None]).sum(-1) / np.maximum(norm(n, axis=2), 1e-15)
        worst = facing.argmin(1)
        ix = np.arange(len(bad))
        j = bad[ix, (worst + 1) % 4]
        opposite = bad[ix, (worst + 3) % 4]
        middle = (v[bad[ix, worst]] + v[bad[ix, (worst + 2) % 4]]) / 2
        v[j] += 0.35 * (middle - v[j]) + 0.055 * (middle - v[opposite])
    return v


# How many times a mesh whose faces cross or fold is smoothed there, at most.
UNTANGLE_STEPS = 60
# Once the smoothing has begun, a quad this close to folding is smoothed too: without a margin,
# separating two quads folds the next one.
NEARLY_FOLDED = 0.005


def untangle(v: np.ndarray, faces: list[list[int]]) -> np.ndarray:
    """Smooth the mesh round the quads that cut through each other or fold, until none does.

    The fit can push a lock of hair or an eyelid through its neighbour: a handful of quads, far
    from the rest. Only they and the vertices close to them move, a little further out each time
    it was not enough. A mesh with no such quad comes back as it is; one that cannot be untangled
    comes back changed, and the audit refuses it.
    """
    q = np.array(faces)
    sides = np.array([e for p in faces for e in edges(p)])
    a, b = sides.T
    joined = sparse.csr_matrix((np.ones(len(a)), (a, b)), shape=(len(v), len(v)))
    joined = joined.maximum(joined.T)
    mean = sparse.diags(1 / joined.sum(1).A1) @ joined
    # The rim stays where the neck was cut.
    directed = set(map(tuple, sides.tolist()))
    rim = sorted({i for i, j in directed if (j, i) not in directed})
    # The triangles the audit tests: two per quad, in the order of the quads.
    fans = q[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3)
    v = v.copy()
    for step in range(UNTANGLE_STEPS):
        bad = np.unique(checks.crossings(v, fans) // 2)
        bad = np.union1d(bad, np.flatnonzero(quality(v, q) <= (NEARLY_FOLDED if step else 0)))
        if not len(bad):
            break
        share = np.zeros(len(v))
        share[q[bad]] = 1
        for _ in range(1 + step // 10):
            near = np.zeros(len(v))
            np.maximum.at(near, a, share[b])
            np.maximum.at(near, b, share[a])
            share = np.maximum(share, 0.6 * near)
        share[rim] = 0
        v += 0.5 * share[:, None] * (mean @ v - v)
    return v
