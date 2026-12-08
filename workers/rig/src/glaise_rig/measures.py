"""Objective measures of a rig, read directly from the GLB file (numpy only).

They let the worker keep the best of several tries and decide whether a retouch
helped. All lengths are expressed as a fraction of the model's rest height, so
they are comparable from one model to another. The formulas and their weights
were tuned on the prototype's test models: change them with measurements in hand.

Rig (`measure_rig`):
  twist     each joint is bent by 35° on three axes and we look at how the mesh
            edges cope with it: `stretch_p99` (elongation at the 99th percentile,
            1 = intact) and `torn` (fraction of edges that double in length or
            crush to half). Weights that "leak" from one limb to another stretch
            the mesh between the two: this is the most visible defect during
            animation.
  reach     distance between a vertex and the bone that controls it most (95th
            percentile): an arm driven by a leg bone, for example.
  coverage  distance between a vertex and the nearest bone, whichever it is (95th
            percentile): a tail, a wing or a backpack without a bone inside.
            Without it, a poor skeleton (no fingers, no tail) would get the best
            score, since fewer bones deform less.
  bone_symmetry  average deviation between the skeleton and its left/right mirror.
  unweighted    fraction of vertices that no bone controls.
  follow      when a bone rotates, the vertices it controls and that are far from
              the joint must follow it entirely (1 = yes). Safety net: overly
              smoothed weights no longer tear anything, but the limb no longer
              follows its bone; without this measure, a rigid model would get the
              best score.
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

import numpy as np

COMPONENT_DTYPES = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
COMPONENT_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Glb:
    """A GLB file read for measuring: nodes, their parents, rest pose, accessors."""

    def __init__(self, path: str | Path) -> None:
        with open(path, "rb") as f:
            data = f.read()
        size = struct.unpack_from("<I", data, 12)[0]
        self.json: dict[str, Any] = json.loads(data[20 : 20 + size])
        offset = 20 + size
        self.bin: bytes = (
            data[offset + 8 : offset + 8 + struct.unpack_from("<I", data, offset)[0]]
            if offset < len(data)
            else b""
        )
        g = self.json
        self.nodes: list[dict[str, Any]] = g.get("nodes", [])
        self.parent: list[int] = [-1] * len(self.nodes)
        for i, node in enumerate(self.nodes):
            for child in node.get("children", []):
                self.parent[child] = i
        # Parents before children.
        self.order: list[int] = []
        stack = [i for i, p in enumerate(self.parent) if p < 0]
        while stack:
            i = stack.pop()
            self.order.append(i)
            stack.extend(self.nodes[i].get("children", []))
        self.rest: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = [_trs(n) for n in self.nodes]

    def accessor(self, index: int) -> np.ndarray:
        """Read one accessor from the binary buffer."""
        acc = self.json["accessors"][index]
        bv = self.json["bufferViews"][acc["bufferView"]]
        dt = np.dtype(COMPONENT_DTYPES[acc["componentType"]])
        nc = COMPONENT_COUNTS[acc["type"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride") or dt.itemsize * nc
        if stride == dt.itemsize * nc:
            out = np.frombuffer(self.bin, dt, acc["count"] * nc, start).reshape(acc["count"], nc)
        else:
            raw = np.frombuffer(self.bin, np.uint8, acc["count"] * stride, start).reshape(
                acc["count"], stride
            )
            out = raw[:, : dt.itemsize * nc].copy().view(dt).reshape(acc["count"], nc)
        if acc.get("normalized") and dt.kind in "ui":
            out = out.astype(np.float32) / np.iinfo(dt).max
        return out

    def world(
        self,
        pose: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None,
    ) -> np.ndarray:
        """World matrices of all nodes for a given pose (default: rest pose)."""
        out = np.zeros((len(self.nodes), 4, 4))
        for i in self.order:
            t, r, s = (pose or {}).get(i, self.rest[i])
            m = np.eye(4)
            m[:3, :3] = quat_mat(r) * s
            m[:3, 3] = t
            out[i] = m if self.parent[i] < 0 else out[self.parent[i]] @ m
        return out

    def skinned(self) -> dict[str, Any]:
        """First rigged mesh: vertices, faces, joint indices and weights, binding matrices."""
        for ni, node in enumerate(self.nodes):
            if "skin" not in node or "mesh" not in node:
                continue
            skin_data = self.json["skins"][node["skin"]]
            vs: list[np.ndarray] = []
            fs: list[np.ndarray] = []
            js: list[np.ndarray] = []
            ws: list[np.ndarray] = []
            base = 0
            for prim in self.json["meshes"][node["mesh"]]["primitives"]:
                attrs = prim["attributes"]
                if "JOINTS_0" not in attrs:
                    continue
                v = self.accessor(attrs["POSITION"]).astype(np.float64)
                f = (
                    self.accessor(prim["indices"]).reshape(-1, 3).astype(np.int64)
                    if "indices" in prim
                    else np.arange(len(v)).reshape(-1, 3)
                )
                vs.append(v)
                fs.append(f + base)
                base += len(v)
                js.append(self.accessor(attrs["JOINTS_0"]).astype(np.int64))
                ws.append(self.accessor(attrs["WEIGHTS_0"]).astype(np.float64))
            if not vs:
                continue
            joints = skin_data["joints"]
            ibm = (
                self.accessor(skin_data["inverseBindMatrices"])
                .reshape(-1, 4, 4)
                .transpose(0, 2, 1)
                .astype(np.float64)
                if "inverseBindMatrices" in skin_data
                else np.tile(np.eye(4), (len(joints), 1, 1))
            )
            return {
                "node": ni,
                "v": np.concatenate(vs),
                "f": np.concatenate(fs),
                "j": np.concatenate(js),
                "w": np.concatenate(ws),
                "joints": joints,
                "ibm": ibm,
            }
        raise ValueError("this GLB contains no rigged mesh")


def _trs(node: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract translation, rotation quaternion and scale from a node."""
    if "matrix" in node:
        m = np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
        s = np.linalg.norm(m[:3, :3], axis=0)
        return m[:3, 3].copy(), _mat_quat(m[:3, :3] / s), s
    return (
        np.array(node.get("translation", [0, 0, 0]), dtype=np.float64),
        np.array(node.get("rotation", [0, 0, 0, 1]), dtype=np.float64),
        np.array(node.get("scale", [1, 1, 1]), dtype=np.float64),
    )


def _mat_quat(m: np.ndarray) -> np.ndarray:
    """Convert a 3x3 rotation matrix to a quaternion (x, y, z, w)."""
    t = np.trace(m)
    if t > 0:
        s = math.sqrt(t + 1) * 2
        return np.array(
            [
                (m[2, 1] - m[1, 2]) / s,
                (m[0, 2] - m[2, 0]) / s,
                (m[1, 0] - m[0, 1]) / s,
                s / 4,
            ]
        )
    i = int(np.argmax(np.diag(m)))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(max(1 + m[i, i] - m[j, j] - m[k, k], 1e-12)) * 2
    q = np.zeros(4)
    q[i], q[j], q[k], q[3] = (
        s / 4,
        (m[j, i] + m[i, j]) / s,
        (m[k, i] + m[i, k]) / s,
        (m[k, j] - m[j, k]) / s,
    )
    return q


def quat_mat(quaternion: np.ndarray) -> np.ndarray:
    """Convert a quaternion (x, y, z, w) to a 3x3 rotation matrix."""
    x, y, z, w = quaternion / (np.linalg.norm(quaternion) or 1.0)
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def quat_mul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Multiply two quaternions (x, y, z, w)."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array(
        [
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        ]
    )


def deform(skin: dict[str, Any], world: np.ndarray) -> np.ndarray:
    """Mesh vertices for given world matrices (linear skinning, like game engines)."""
    m = world[skin["joints"]] @ skin["ibm"]
    vh = np.concatenate([skin["v"], np.ones((len(skin["v"]), 1))], 1)
    out = np.zeros((len(vh), 3))
    for k in range(skin["j"].shape[1]):
        w = skin["w"][:, k]
        if not w.any():
            continue
        out += w[:, None] * np.einsum("nij,nj->ni", m[skin["j"][:, k], :3, :], vh)
    return out


def edges(faces: np.ndarray, limit: int = 120000) -> np.ndarray:
    """Unique sorted edges from triangle faces, capped at *limit* edges."""
    e = np.unique(
        np.sort(
            np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]),
            axis=1,
        ),
        axis=0,
    )
    if len(e) > limit:
        e = e[np.random.default_rng(0).choice(len(e), limit, replace=False)]
    return e


def stretch(vertices: np.ndarray, edges: np.ndarray, rest_len: np.ndarray) -> np.ndarray:
    """Ratio of current edge length to rest length for every edge."""
    return np.linalg.norm(vertices[edges[:, 0]] - vertices[edges[:, 1]], axis=1) / rest_len


def _seg_dist(points: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distance from each point to the segment [a, b]."""
    ab = b - a
    t = np.clip(
        ((points - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12),
        0,
        1,
    )
    return np.linalg.norm(points - (a + ab * t[:, None]), axis=1)


def _depth(parent_arr: np.ndarray, i: int) -> int:
    """Depth of node *i* in the parent tree."""
    d = 0
    while parent_arr[i] >= 0:
        i = parent_arr[i]
        d += 1
    return d


def _compute_reach(
    v0: np.ndarray,
    jpos: np.ndarray,
    dom: np.ndarray,
    par: np.ndarray,
    num_joints: int,
    height: float,
) -> float:
    """Reach: distance from each vertex to its dominant bone's segment."""
    d = np.linalg.norm(v0 - jpos[dom], axis=1)
    has_par = par[dom] >= 0
    d[has_par] = np.minimum(
        d[has_par],
        _seg_dist(v0[has_par], jpos[dom[has_par]], jpos[par[dom[has_par]]]),
    )
    for c in range(num_joints):
        if par[c] < 0:
            continue
        mask = dom == par[c]
        if mask.any():
            d[mask] = np.minimum(
                d[mask],
                _seg_dist(
                    v0[mask],
                    np.tile(jpos[par[c]], (mask.sum(), 1)),
                    np.tile(jpos[c], (mask.sum(), 1)),
                ),
            )
    return round(float(np.percentile(d, 95) / height), 4)


def _compute_coverage(
    v0: np.ndarray,
    jpos: np.ndarray,
    par: np.ndarray,
    num_joints: int,
    height: float,
) -> float | None:
    """Coverage: distance from sampled vertices to the nearest bone segment."""
    seg = np.array([[jpos[par[c]], jpos[c]] for c in range(num_joints) if par[c] >= 0])
    sample = v0[np.random.default_rng(0).choice(len(v0), min(len(v0), 6000), replace=False)]
    near = np.full(len(sample), np.inf)
    for a, b in seg:
        near = np.minimum(
            near,
            _seg_dist(sample, np.tile(a, (len(sample), 1)), np.tile(b, (len(sample), 1))),
        )
    return round(float(np.percentile(near, 95) / height), 4) if len(seg) else None


def _compute_bone_symmetry(
    jpos: np.ndarray,
    v0: np.ndarray,
    height: float,
) -> float:
    """Bone symmetry: average deviation between skeleton and its left/right mirror."""
    cx = float(np.median(v0[:, 0]))
    mir = jpos * np.array([-1, 1, 1]) + np.array([2 * cx, 0, 0])
    nn = np.linalg.norm(mir[:, None] - jpos[None], axis=2).min(1)
    return round(float(nn.mean() / height), 4)


def _compute_twist(
    glb: Glb,
    skin: dict[str, Any],
    w0: np.ndarray,
    v0: np.ndarray,
    jpos: np.ndarray,
    dom: np.ndarray,
    par: np.ndarray,
    num_joints: int,
    height: float,
    bend_degrees: float,
) -> dict[str, Any]:
    """Twist: bend each joint by *bend_degrees* on three axes, measure stretching."""
    e = edges(skin["f"])
    rest_len = np.maximum(np.linalg.norm(v0[e[:, 0]] - v0[e[:, 1]], axis=1), 1e-9)
    half = math.radians(bend_degrees) / 2
    p99_list: list[float] = []
    torn_list: list[float] = []
    used: list[int] = []
    follow_list: list[float] = []
    used_bones = set(np.unique(skin["j"][skin["w"] > 0.02]).tolist())
    # Descendants of each bone (including itself), to know which vertices must follow its rotation.
    desc: list[list[int]] = [[i] for i in range(num_joints)]
    for i in sorted(range(num_joints), key=lambda k: -_depth(par, k)):
        if par[i] >= 0:
            desc[par[i]] += desc[i]
    for ji, node in enumerate(skin["joints"]):
        if par[ji] < 0 or ji not in used_bones:
            continue
        worst_p = 1.0
        worst_t = 0.0
        mine = np.isin(dom, desc[ji])
        dist = np.linalg.norm(v0 - jpos[ji], axis=1)
        far = mine & (dist > 0.5 * np.percentile(dist[mine], 90)) if mine.sum() > 20 else None
        ratios: list[float] = []
        for axis in range(3):
            q = np.zeros(4)
            q[axis] = math.sin(half)
            q[3] = math.cos(half)
            t, r, s = glb.rest[node]
            wj = glb.world({node: (t, quat_mul(r, q), s)})
            v = deform(skin, wj)
            st = stretch(v, e, rest_len)
            worst_p = max(worst_p, float(np.percentile(st, 99)))
            worst_t = max(worst_t, float(((st > 2.0) | (st < 0.5)).mean()))
            if far is not None and far.sum() > 10:
                # Actual displacement relative to that of a rigid limb attached to this bone.
                mrig = wj[node] @ np.linalg.inv(w0[node])
                ideal = (mrig[:3, :3] @ v0[far].T).T + mrig[:3, 3] - v0[far]
                norm = np.linalg.norm(ideal, axis=1)
                ok = norm > 1e-4 * height
                if ok.sum() > 5:
                    ratios.append(
                        float(
                            np.median(
                                (
                                    ((v[far] - v0[far]) * ideal).sum(1)
                                    / np.maximum(norm, 1e-12) ** 2
                                )[ok]
                            )
                        )
                    )
        p99_list.append(worst_p)
        torn_list.append(worst_t)
        used.append(ji)
        if ratios:
            follow_list.append(float(np.mean(ratios)))
    return {
        "stretch_p99": round(float(np.mean(p99_list)), 3) if p99_list else None,
        "stretch_worst": round(float(np.max(p99_list)), 3) if p99_list else None,
        "torn": round(float(np.mean(torn_list)), 5) if torn_list else None,
        "used_bones": len(used_bones),
        "follow": round(float(np.mean(follow_list)), 3) if follow_list else None,
    }


def measure_rig(path: str | Path, bend_degrees: float = 35.0) -> dict[str, Any]:
    """Measure the quality of a rig by reading the GLB file directly."""
    glb = Glb(path)
    skin = glb.skinned()
    w0 = glb.world()
    v0 = deform(skin, w0)
    height = float(np.ptp(v0[:, 1])) or 1.0
    joints = skin["joints"]
    jpos = w0[joints][:, :3, 3]
    jset = {n: i for i, n in enumerate(joints)}
    par = np.array([jset.get(glb.parent[n], -1) for n in joints])
    num_joints = len(joints)

    wsum = skin["w"].sum(1)
    out: dict[str, Any] = {
        "bones": num_joints,
        "vertices": len(v0),
        "unweighted": round(float((wsum < 1e-4).mean()), 4),
        "influences": round(float((skin["w"] > 0.02).sum(1).mean()), 2),
    }

    # Dominant bone of each vertex -> distance to that bone's segment.
    dom = skin["j"][np.arange(len(v0)), skin["w"].argmax(1)]
    out["reach_p95"] = _compute_reach(v0, jpos, dom, par, num_joints, height)
    out["coverage_p95"] = _compute_coverage(v0, jpos, par, num_joints, height)
    out["bone_symmetry"] = _compute_bone_symmetry(jpos, v0, height)

    twist = _compute_twist(glb, skin, w0, v0, jpos, dom, par, num_joints, height, bend_degrees)
    out.update(twist)

    out["score"] = rig_score(out)
    return out


def follow_of(measures: dict[str, Any]) -> float:
    """The `follow` of these measures, or 1 when it is absent.

    It is absent when no limb is long enough to tell: then nothing can be lost. A measured 0
    is a measure like another and stays 0.
    """
    follow = measures.get("follow")
    return 1.0 if follow is None else follow


def rig_score(measures: dict[str, Any]) -> float:
    """One number summarising rig quality, lower is better."""
    return round(
        100 * ((measures.get("stretch_p99") or 1) - 1)
        + 2000 * (measures.get("torn") or 0)
        + 150 * (measures.get("coverage_p95") or 0)
        + 40 * measures["reach_p95"]
        + 100 * measures["unweighted"]
        + 300 * max(0.9 - follow_of(measures), 0),
        2,
    )
