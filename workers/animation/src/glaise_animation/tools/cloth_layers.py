"""Place an outer rest mesh beyond the folds of a lower layer, in world metres."""

import numpy as np


def fit(points, edges, lower, shell, body, skirt, gap):
    """Cast from outside so a deep crossing reaches the outermost fold."""
    low, high = lower.min(0), lower.max(0)
    centre = (low + high) / 2
    reach = np.linalg.norm(high - low)
    direction = np.zeros_like(points)
    offset = np.zeros(len(points))
    for i, point in enumerate(points):
        sample = point.copy()
        if skirt:
            # One skirt surrounds both legs. Following the nearest shin would
            # send adjacent vertices in opposite directions between the legs.
            axis = point - centre
            axis[2] = 0
            # Sample just inside the last ring so edges spanning the hem clear it too.
            if low[2] - 0.04 < point[2] < high[2] + 0.02 and high[2] - low[2] > 0.03:
                sample[2] = np.clip(point[2], low[2] + 0.02, high[2] - 0.01)
        else:
            skin, normal, _, _ = body.find_nearest(point)
            if skin is None:
                continue
            axis = point - skin
            if np.dot(axis, normal) < 0.001:
                axis = np.array(normal)
        length = np.linalg.norm(axis)
        if length < 1e-8:
            continue
        axis /= length
        direction[i] = axis
        hit, normal, _, _ = shell.ray_cast(sample + axis * reach, -axis, reach + 0.025)
        if hit is None:
            continue
        depth = np.dot(np.array(hit) - sample, axis)
        # A sleeve on the far side of an arm is a different patch of cloth.
        if not skirt and depth > 0 and body.ray_cast(point, axis, depth)[0] is not None:
            continue
        # Convert normal clearance to travel along the ray. Open panels can
        # have either winding. Bound the extension at grazing incidence.
        cosine = abs(np.dot(normal, axis))
        offset[i] = max(0, depth + gap / max(0.35, cosine))

    # Carry support across nearby edges without pulling a cleared point back
    # inside. A fold's influence falls to about one fifth after twelve edges.
    if len(edges) and offset.any():
        links = np.asarray(edges)
        src, dst = np.concatenate((links, links[:, ::-1])).T
        for _ in range(12):
            np.maximum.at(offset, dst, offset[src] * 0.88)
    return points + direction * offset[:, None]


def release_fold(cut, draped, edges):
    """Unroll fitted fabric caught on a hip during the stationary fitting pass."""
    lift = draped[:, 2] - cut[:, 2]
    # The rig has not moved yet. Several centimetres of upward travel mean
    # the cloth has climbed the collider instead of settling under gravity.
    weight = np.clip((lift - 0.025) / 0.025, 0, 1)
    if not weight.any():
        return draped
    # Carry the correction around the fold, including its downward-facing
    # side. Fade along the mesh so a nearby sleeve keeps its own drape.
    links = np.asarray(edges, dtype=int).reshape(-1, 2)
    links = links[(links < len(cut)).all(axis=1)]
    src, dst = np.concatenate((links, links[:, ::-1])).T
    falloff = np.linalg.norm(cut[src] - cut[dst], axis=1) / 0.09
    for _ in range(12):
        np.maximum.at(weight, dst, weight[src] - falloff)
    return draped + weight[:, None] * (cut - draped)
