"""The garments, cut to the measures of the collider. Runs with Blender as a Python module.

Every garment is a grid of rings around the body, one centimetre apart, each ring pushed out to
the outline of the collider at its height (a tape measure: the convex hull of a horizontal cut),
plus the ease. The generated 3D model of the garment only gives its colours (`cloth_look.py`):
it is never the cloth, since a mesh made for the eye is not a mesh a solver can drape.

  upper   from a band under the armpits (length 0) to a tunic over the hips (length 1); the top
          edge dips under each armpit, where the skin of the arm is welded to the chest; two
          straps over the shoulders if asked.
  lower   a skirt from the waist, from just under the hips (length 0) to the knee (length 1),
          pleated or not, flared or not. Below the hips it hangs from the widest part above it.
  back    a cape gathered at the base of the neck, from mid-back (length 0) to the knee
          (length 1), over the back and the sides.
  head    a hood from the crown, from a cap over the forehead (length 0) to the base of the
          neck (length 1), open on the face below the brow.

All distances are in metres for a character of the reference height (`cloth_body.py`).
"""

from __future__ import annotations

import math

import numpy as np
from cloth_body import angle_dirs, vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

RING = 0.01
# Each layer over another garment is this much further out.
LAYER_GAP = 0.006
# Garments of the back go over those of the chest, which go over the skirt.
SLOT_LAYER = {"lower": 0, "upper": 1, "back": 2, "head": 0}


class Collider:
    """The collider at rest, as points, edges and triangles, with the cuts it gives."""

    def __init__(self, points, edges, triangles):
        self.points = points
        self.edges = edges
        self.tree = BVHTree.FromPolygons(points.tolist(), triangles.tolist())

    def cut(self, axis, value):
        a, b = self.points[self.edges[:, 0]], self.points[self.edges[:, 1]]
        da, db = a[:, axis] - value, b[:, axis] - value
        crossing = (da * db) < 0
        t = da[crossing] / (da[crossing] - db[crossing])
        return a[crossing] + t[:, None] * (b[crossing] - a[crossing])

    def clearance(self, points):
        """Signed distance of each point to the collider: negative inside."""
        out = []
        for q in points:
            location, normal, _, d = self.tree.find_nearest(vector(q), 0.3)
            if location is None:
                out.append(0.3)
                continue
            out.append(d if (vector(q) - location).dot(normal) >= 0 else -d)
        return np.array(out)


def hull2d(points):
    pts = sorted(set(map(tuple, np.round(points, 6))))
    if len(pts) < 3:
        return np.array(pts)

    def half(seq):
        h = []
        for p in seq:
            while (
                len(h) >= 2
                and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1])
                - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0])
                <= 0
            ):
                h.pop()
            h.append(p)
        return h

    lower, upper = half(pts), half(pts[::-1])
    return np.array(lower[:-1] + upper[:-1])


def girth(hull):
    return float(np.linalg.norm(hull - np.roll(hull, -1, 0), axis=1).sum()) if len(hull) else 0.0


def ray_hull(hull, centre, dirs):
    """Distance from `centre` to the outline `hull` along each of `dirs`."""
    a, b = hull, np.roll(hull, -1, 0)
    e = b - a
    w = a - centre
    out = np.zeros(len(dirs))
    for j, u in enumerate(dirs):
        den = u[0] * (-e[:, 1]) - u[1] * (-e[:, 0])
        den = np.where(np.abs(den) < 1e-12, 1e-12, den)
        t = (w[:, 0] * (-e[:, 1]) - w[:, 1] * (-e[:, 0])) / den
        s = (u[0] * w[:, 1] - u[1] * w[:, 0]) / den
        ok = (s >= -1e-6) & (s <= 1 + 1e-6) & (t > 0)
        out[j] = t[ok].max() if ok.any() else 0.0
    return out


def smoothstep(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class Pattern:
    """A garment before it is a mesh: vertices, quads, UVs per face corner, pinned vertices."""

    def __init__(self):
        self.vertices = []
        self.faces = []
        self.uvs = []
        self.pins = []
        self.report = {}

    def grid(self, rows, closed, uv_rows=(1.0, 0.0), uv_columns=(0.0, 1.0), skip=None):
        """Quads between rings of `rows` (a list of lists of points), wrapped if `closed`."""
        base = len(self.vertices)
        count = len(rows[0])
        for row in rows:
            self.vertices.extend(tuple(float(x) for x in p) for p in row)
        spans = count if closed else count - 1
        v_top, v_bottom = uv_rows
        u_left, u_right = uv_columns
        for i in range(len(rows) - 1):
            for s in range(spans):
                if skip is not None and skip(i, s):
                    continue
                a = base + i * count + s
                b = base + i * count + (s + 1) % count
                self.faces.append((a, a + count, b + count, b))
                u0 = u_left + (u_right - u_left) * s / spans
                u1 = u_left + (u_right - u_left) * (s + 1) / spans
                v0 = v_top + (v_bottom - v_top) * i / (len(rows) - 1)
                v1 = v_top + (v_bottom - v_top) * (i + 1) / (len(rows) - 1)
                self.uvs.append([(u0, v0), (u0, v1), (u1, v1), (u1, v0)])
        return base, count

    def compact(self):
        """Drop the vertices no face uses (a face opening leaves some)."""
        used = sorted({v for f in self.faces for v in f})
        new = {old: i for i, old in enumerate(used)}
        self.vertices = [self.vertices[i] for i in used]
        self.faces = [tuple(new[v] for v in f) for f in self.faces]
        self.pins = sorted(new[v] for v in set(self.pins) if v in new)


def ease_of(settings, slot):
    return settings["ease_mm"] / 1000 + LAYER_GAP * (SLOT_LAYER[slot] + settings["layer"])


# ─── The four garments ───────────────────────────────────────────────────────────────────────


def lower(col, anatomy, settings):
    """A skirt, as the prototype measured it (pleats 12, flare 6 cm, hem halfway to the knee)."""
    hip_z, knee_z = anatomy.hip_z, anatomy.knee_z
    waist_z, _ = _waist(col, anatomy)
    ease = ease_of(settings, "lower")
    hem_z = hip_z - (0.15 + 0.75 * settings["length"]) * (hip_z - knee_z)
    cut = col.cut(2, waist_z)
    cx = float((cut[:, 0].min() + cut[:, 0].max()) / 2)
    cy = float((cut[:, 1].min() + cut[:, 1].max()) / 2)
    seg = 144
    rings = max(3, round((waist_z - hem_z) / RING) + 1)
    zs = np.linspace(waist_z, hem_z, rings)
    angles, dirs = angle_dirs(seg)
    above = np.zeros((0, 2))
    profile = np.zeros((rings, seg))
    for i, z in enumerate(zs):
        # A skirt falls: the outline of everything above its ring.
        for zz in np.linspace(z, z + RING, 3):
            points = col.cut(2, zz)
            if len(points):
                above = np.vstack([above, points[:, :2]])
        above = hull2d(above)
        profile[i] = ray_hull(above, np.array([cx, cy]), dirs)
    t = np.linspace(0, 1, rings)[:, None]
    pleats = int(settings["pleats"])
    depth = 0.022 if pleats else 0.0
    amplitude = depth * smoothstep((waist_z - 0.03 - zs) / 0.08)[:, None]
    if pleats:
        square = np.tanh(3.5 * np.sin(pleats * (angles + math.pi / 2)))[None, :] / math.tanh(3.5)
    else:
        square = np.zeros((1, seg))
    flare = 0.12 * settings["fullness"]
    radius = profile + ease + flare * t**1.25 + amplitude * (1 + square)
    rows = [
        [(cx + radius[i, s] * math.cos(angles[s]), cy + radius[i, s] * math.sin(angles[s]), z)
         for s in range(seg)]
        for i, z in enumerate(zs)
    ]  # fmt: skip
    pattern = Pattern()
    pattern.grid(rows, closed=True)
    pattern.pins = list(range(3 * seg))
    pattern.report = {
        "waist_z": round(waist_z, 3),
        "hem_z": round(hem_z, 3),
        "length_cm": round((waist_z - hem_z) * 100, 1),
        "waistband_cm": round(girth(np.array(rows[0])[:, :2]) * 100, 1),
    }
    return pattern


def upper(col, anatomy, skin, settings):
    """A band or a top. `skin` holds the body's points and its arm and head shares."""
    waist_z, _ = _waist(col, anatomy)
    ease = ease_of(settings, "upper")
    points = col.points
    near_front = (
        (points[:, 2] > waist_z + 0.10)
        & (points[:, 2] < waist_z + 0.35)
        & (np.abs(points[:, 0] - anatomy.centre_x) < 0.11)
    )
    front = points[near_front]
    if not len(front):
        front = points[points[:, 2] > waist_z]
    apex_z = float(front[np.argmin(front[:, 1]), 2])
    top_z = apex_z + 0.062
    band_bottom = apex_z - 0.06
    lowest = anatomy.hip_z + 0.03
    bottom_z = band_bottom - settings["length"] * max(0.0, band_bottom - lowest)
    cut = col.cut(2, apex_z)
    bcx = float((cut[:, 0].min() + cut[:, 0].max()) / 2)
    bcy = float((cut[:, 1].min() + cut[:, 1].max()) / 2)
    seg = 112
    rings = max(3, round((top_z - bottom_z) / RING) + 1)
    zs = np.linspace(top_z, bottom_z, rings)
    _, dirs = angle_dirs(seg)
    body, arm_share, head_share = skin
    chest_skin = (arm_share < 0.3) & (head_share < 0.5)
    cache = {}

    def band_radius(z):
        """The outline at height z: the collider and the skin of the chest, arms left out."""
        k = round(z / 0.004)
        if k not in cache:
            zq = k * 0.004
            near = (
                chest_skin & (np.abs(body[:, 2] - zq) < 0.006) & (np.abs(body[:, 0] - bcx) < 0.135)
            )
            pts = np.vstack([col.cut(2, zz) for zz in (zq - 0.004, zq, zq + 0.004)] + [body[near]])
            cache[k] = ray_hull(hull2d(pts[:, :2]), np.array([bcx, bcy]), dirs)
        return cache[k]

    # The top edge dips under each armpit: the skin of a generated arm is welded to the chest,
    # and a band that starts inside the arm is pushed through it.
    arm_points = body[arm_share > 0.05]
    tree = KDTree(len(arm_points))
    for j, p in enumerate(arm_points):
        tree.insert(p, j)
    tree.balance()
    first = np.array([band_radius(z) for z in zs]) + ease
    top = np.full(seg, top_z)
    for s in range(seg):
        hits = []
        for r in range(rings):
            q = (bcx + first[r, s] * dirs[s, 0], bcy + first[r, s] * dirs[s, 1], zs[r])
            if len(arm_points) and tree.find(q)[2] < 0.012:
                hits.append(zs[r])
        if hits:
            top[s] = min(top_z, min(hits) - 0.022)
    for _ in range(6):
        top = np.minimum(top, np.minimum(np.roll(top, 1), np.roll(top, -1)))
    for _ in range(12):
        top = np.minimum(top, (np.roll(top, 1) + top + np.roll(top, -1)) / 3)
    heights = np.array(
        [[bottom_z + (zs[r] - bottom_z) * (top[s] - bottom_z) / (top_z - bottom_z)
          for s in range(seg)] for r in range(rings)]
    )  # fmt: skip
    profile = np.array([[band_radius(heights[r, s])[s] for s in range(seg)] for r in range(rings)])
    for i in range(1, rings):  # under the chest, a gentle slope, never a dent
        profile[i] = np.maximum(profile[i], profile[i - 1] - 0.8 * RING)
    for _ in range(2):
        profile = (np.roll(profile, 1, 1) + 2 * profile + np.roll(profile, -1, 1)) / 4
    profile += ease
    rows = [
        [(bcx + profile[i, s] * dirs[s, 0], bcy + profile[i, s] * dirs[s, 1], heights[i, s])
         for s in range(seg)]
        for i in range(rings)
    ]  # fmt: skip
    pattern = Pattern()
    straps = bool(settings["straps"])
    pattern.grid(rows, closed=True, uv_rows=(1.0, 0.28 if straps else 0.0))
    pattern.pins = list(range(2 * seg))
    if straps:
        _straps(pattern, col, anatomy, body, chest_skin, bcx, bcy, top_z, ease)
    pattern.report = {
        "top_z": round(top_z, 3),
        "bottom_z": round(bottom_z, 3),
        "armpit_dip_cm": round((top_z - top.min()) * 100, 1),
        "hem_cm": round(girth(np.array(rows[-1])[:, :2]) * 100, 1),
    }
    return pattern


def _straps(pattern, col, anatomy, body, chest_skin, bcx, bcy, top_z, ease):
    """Two straps over the shoulders: the outline of the body in a plane x = constant."""
    for k, side in enumerate((-1, 1)):
        xs = bcx + side * 0.092
        near = chest_skin & (np.abs(body[:, 0] - xs) < 0.008)
        pts = np.vstack([col.cut(0, xs), body[near]])
        pts = pts[pts[:, 2] > top_z - 0.04]
        if len(pts) < 8:
            continue
        centre = np.array([bcy, top_z])
        d = pts[:, 1:] - centre
        phi = np.arctan2(d[:, 1], -d[:, 0])
        rr = np.hypot(d[:, 0], d[:, 1])
        count = 44
        ph = np.linspace(-0.12, math.pi + 0.12, count)
        rad = np.array(
            [rr[np.abs(phi - p) < 0.08].max() if (np.abs(phi - p) < 0.08).any() else 0 for p in ph]
        )
        good = rad > 0
        if good.sum() < 4:
            continue
        rad = np.interp(ph, ph[good], rad[good])
        rad = np.convolve(np.pad(rad, 2, mode="edge"), np.ones(5) / 5, mode="valid") + ease + 0.002
        rows = [
            [(xs + w, centre[0] - rad[j] * math.cos(p), centre[1] + rad[j] * math.sin(p))
             for w in ((-0.0065, 0.0, 0.0065) if side < 0 else (0.0065, 0.0, -0.0065))]
            for j, p in enumerate(ph)
        ]  # fmt: skip
        u0 = 0.5 * k + 0.05
        base, width = pattern.grid(
            rows, closed=False, uv_rows=(0.04, 0.24), uv_columns=(u0, u0 + 0.4)
        )
        pattern.pins.extend(range(base, base + count * width))


def back(col, anatomy, settings):
    """A cape, gathered at the base of the neck, over the back and the sides."""
    ease = ease_of(settings, "back")
    # Gathered at the base of the neck, where the neck bone starts.
    top_z = float(anatomy.head_of[anatomy.neck_and_head[0]][2]) - 0.01
    lowest = anatomy.knee_z + 0.03
    reach = top_z - 0.25
    bottom_z = reach - settings["length"] * max(0.0, reach - lowest)
    chest = col.cut(2, anatomy.shoulder_z)
    cx = float((chest[:, 0].min() + chest[:, 0].max()) / 2)
    cy = float((chest[:, 1].min() + chest[:, 1].max()) / 2)
    columns = 72
    spread = math.radians(85 + 15 * settings["fullness"])
    angles, dirs = angle_dirs(columns, math.pi / 2 - spread, math.pi / 2 + spread, closed=False)
    rings = max(3, round((top_z - bottom_z) / RING) + 1)
    zs = np.linspace(top_z, bottom_z, rings)
    above = np.zeros((0, 2))
    profile = np.zeros((rings, columns))
    for i, z in enumerate(zs):
        for zz in np.linspace(z, z + RING, 3):
            pts = col.cut(2, zz)
            if len(pts):
                above = np.vstack([above, pts[:, :2]])
        above = hull2d(above)
        profile[i] = ray_hull(above, np.array([cx, cy]), dirs)
    t = np.linspace(0, 1, rings)[:, None]
    radius = profile + ease + 0.05 * settings["fullness"] * t**1.25
    rows = [
        [(cx + radius[i, s] * math.cos(angles[s]), cy + radius[i, s] * math.sin(angles[s]), z)
         for s in range(columns)]
        for i, z in enumerate(zs)
    ]  # fmt: skip
    pattern = Pattern()
    pattern.grid(rows, closed=False)
    pattern.pins = list(range(2 * columns))
    pattern.report = {"top_z": round(top_z, 3), "bottom_z": round(bottom_z, 3)}
    return pattern


def head(col, anatomy, settings):
    """A hood from the crown, open on the face below the brow."""
    ease = ease_of(settings, "head")
    crown = float(col.points[:, 2].max())
    neck_z = float(anatomy.head_of[anatomy.neck_and_head[0]][2])
    height = max(0.05, crown - neck_z)
    bottom_z = crown - (0.35 + 0.65 * settings["length"]) * height
    brow_z = crown - 0.38 * height
    widest = col.cut(2, crown - 0.4 * height)
    if not len(widest):
        widest = col.points[col.points[:, 2] > crown - 0.5 * height]
    cx = float((widest[:, 0].min() + widest[:, 0].max()) / 2)
    cy = float((widest[:, 1].min() + widest[:, 1].max()) / 2)
    seg = 96
    angles, dirs = angle_dirs(seg)
    top_ring = crown - 0.012
    rings = max(3, round((top_ring - bottom_z) / RING) + 1)
    zs = np.linspace(top_ring, bottom_z, rings)
    above = np.zeros((0, 2))
    profile = np.zeros((rings, seg))
    for i, z in enumerate(zs):
        for zz in np.linspace(z, z + RING, 3):
            pts = col.cut(2, zz)
            if len(pts):
                above = np.vstack([above, pts[:, :2]])
        above = hull2d(above)
        profile[i] = ray_hull(above, np.array([cx, cy]), dirs)
    t = np.linspace(0, 1, rings)[:, None]
    radius = profile + ease + 0.03 * settings["fullness"] * t
    rows = [
        [(cx + radius[i, s] * math.cos(angles[s]), cy + radius[i, s] * math.sin(angles[s]), z)
         for s in range(seg)]
        for i, z in enumerate(zs)
    ]  # fmt: skip
    # The face: an opening of 130 degrees in front (-y), below the brow.
    facing = np.abs(((angles + math.pi / 2) + math.pi) % (2 * math.pi) - math.pi)

    def opening(i, s):
        middle = (facing[s] + facing[(s + 1) % seg]) / 2
        return zs[i] < brow_z and middle < math.radians(65)

    pattern = Pattern()
    base, _ = pattern.grid(rows, closed=True, skip=opening, uv_rows=(0.9, 0.0))
    pole = len(pattern.vertices)
    pattern.vertices.append((cx, cy, crown + ease))
    for s in range(seg):
        a, b = base + s, base + (s + 1) % seg
        pattern.faces.append((pole, a, b))
        pattern.uvs.append([(0.5, 1.0), (s / seg, 0.9), ((s + 1) / seg, 0.9)])
    crown_rings = sum(1 for z in zs if z > crown - 0.25 * height)
    pattern.pins = [pole, *range(base, base + max(2, crown_rings) * seg)]
    pattern.compact()
    pattern.report = {"crown_z": round(crown, 3), "bottom_z": round(bottom_z, 3)}
    return pattern


def _waist(col, anatomy):
    """Height and girth of the waist: the narrowest cut between the hips and the chest."""
    hip_z = anatomy.hip_z
    zmax = float(col.points[:, 2].max())
    zs = np.arange(hip_z - 0.08, zmax - 0.02, 0.005)
    girths = []
    for z in zs:
        pts = col.cut(2, z)
        girths.append(girth(hull2d(pts[:, :2])) if len(pts) >= 3 else 0.0)
    girths = np.array(girths)
    window = (zs > hip_z + 0.06) & (zs < hip_z + 0.30) & (girths > 0)
    if not window.any():
        return hip_z + 0.15, 0.0
    index = int(np.argmin(np.where(window, girths, np.inf)))
    return float(zs[index]), float(girths[index])
