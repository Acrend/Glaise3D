"""Retouches of a generated animation clip, made directly in the GLB file (numpy alone).

  ground   the model no longer sinks into the floor: the root is lifted, frame by frame,
           by what it takes for the lowest point to stay at the level of the rest pose
           floor (jumps are left untouched).
  loop     the clip repeats without a jolt: we look for the two most similar frames, far
           enough from each other, keep only what lies between them, and blend the end
           toward the beginning. Ground displacement is kept (a walk cycle keeps advancing).
  smoothing  temporal smoothing (a Gaussian of `smooth` frames standard deviation): erases
           the frame-to-frame trembling.
  feet     the feet no longer slide: on each frame, the horizontal slip of the bones resting
           on the ground is removed from the root displacement. The planted foot stays where
           it is and it is the body that moves forward, as in real life; the distance covered
           becomes the one the steps justify.
  ik       locking of the feet: as long as a foot (or a paw) is planted, its ankle is held at
           a fixed point of the ground and the leg is recomputed to reach it (two-bone inverse
           kinematics, knee plane kept). Completes "feet", which can do nothing when two
           planted feet slide in opposite directions.

The mesh, the skin and the textures are not touched: only the animation tracks are rewritten,
at the end of the binary buffer.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import numpy as np

from glaise_rig.measures import deform, quat_mat

from .measures import AnimatedGlb


def _resample(
    glb: AnimatedGlb,
    clip: dict[str, Any],
    fps: float = 30.0,
) -> tuple[np.ndarray, dict[tuple[int, str], np.ndarray]]:
    """All tracks of the clip, sampled on one and the same regular time grid."""
    n = max(2, round(clip["duration"] * fps) + 1)
    times = np.linspace(0.0, clip["duration"], n)
    tracks: dict[tuple[int, str], np.ndarray] = {}
    for node, path, t, vals, interp in clip["channels"]:
        out = np.zeros((n, vals.shape[1]))
        for k, tt in enumerate(times):
            i = int(np.clip(np.searchsorted(t, tt) - 1, 0, max(len(t) - 2, 0)))
            if len(t) == 1 or interp == "STEP":
                out[k] = vals[min(i, len(vals) - 1)]
                continue
            u = float(np.clip((tt - t[i]) / max(t[i + 1] - t[i], 1e-9), 0, 1))
            a, b = vals[i], vals[i + 1]
            if path == "rotation":
                if a @ b < 0:
                    b = -b
                v = a * (1 - u) + b * u
                out[k] = v / np.linalg.norm(v)
            else:
                out[k] = a * (1 - u) + b * u
        tracks[(node, path)] = out
    return times, tracks


def _poses(
    glb: AnimatedGlb,
    tracks: dict[tuple[int, str], np.ndarray],
    k: int,
) -> dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    pose: dict[int, list[np.ndarray]] = {}
    for (node, path), vals in tracks.items():
        cur = pose.setdefault(node, list(glb.rest[node]))
        cur[{"translation": 0, "rotation": 1, "scale": 2}[path]] = vals[k]
    return {n: tuple(v) for n, v in pose.items()}


def _root_track(
    glb: AnimatedGlb,
    sk: dict[str, Any],
    tracks: dict[tuple[int, str], np.ndarray],
) -> int | None:
    """The node carrying the overall displacement: the root of the skeleton, or an ancestor."""
    node = sk["joints"][0]
    while node >= 0:
        if (node, "translation") in tracks:
            return node
        node = glb.parent[node]
    return None


def _q_conj(q: np.ndarray) -> np.ndarray:
    return np.array([-q[0], -q[1], -q[2], q[3]])


def _q_mul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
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


def _q_rot(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    return quat_mat(q) @ v


def _q_axis(axis: np.ndarray, angle: float) -> np.ndarray:
    n = np.linalg.norm(axis)
    if n < 1e-9:
        return np.array([0.0, 0.0, 0.0, 1.0])
    a = axis / n * np.sin(angle / 2)
    return np.array([a[0], a[1], a[2], np.cos(angle / 2)])


def _wrot(m: np.ndarray) -> np.ndarray:
    """World rotation of a node (quaternion), scale removed."""
    r = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-12)
    return _mat_quat(r)


def _mat_quat(m: np.ndarray) -> np.ndarray:
    """Convert a 3x3 rotation matrix to a quaternion (x, y, z, w)."""
    t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1) * 2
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
    s = np.sqrt(max(1 + m[i, i] - m[j, j] - m[k, k], 1e-12)) * 2
    q = np.zeros(4)
    q[i], q[j], q[k], q[3] = (
        s / 4,
        (m[j, i] + m[i, j]) / s,
        (m[k, i] + m[i, k]) / s,
        (m[k, j] - m[j, k]) / s,
    )
    return q


def _legs(
    glb: AnimatedGlb,
    sk: dict[str, Any],
    height: float,
    floor: float,
) -> list[tuple[int, int, int]]:
    """Chains (hip, knee, ankle) whose ankle rests near the ground: legs, front and hind paws.

    Found by geometry alone: a support bone (less than 12 % of the rest height), its parent
    and its grandparent, provided both segments have a real length. One triplet per limb,
    the highest one.
    """
    w0 = glb.world()
    joints = set(sk["joints"])
    out, used = [], set()
    ends = sorted(
        (n for n in sk["joints"] if w0[n][1, 3] < floor + 0.12 * height),
        key=lambda n: -w0[n][1, 3],
    )
    for c in ends:
        b = glb.parent[c]
        a = glb.parent[b] if b >= 0 else -1
        if a < 0 or b not in joints or a not in joints or {a, b, c} & used:
            continue
        l1 = np.linalg.norm(w0[b][:3, 3] - w0[a][:3, 3])
        l2 = np.linalg.norm(w0[c][:3, 3] - w0[b][:3, 3])
        if min(l1, l2) < 0.04 * height:
            continue
        out.append((a, b, c))
        used |= {a, b, c}
    return out


def _lock_feet(
    glb: AnimatedGlb,
    sk: dict[str, Any],
    tracks: dict[tuple[int, str], np.ndarray],
    n: int,
    height: float,
    floor: float,
) -> dict[str, Any] | None:
    legs = _legs(glb, sk, height, floor)
    if not legs:
        return None
    worlds = [glb.world(_poses(glb, tracks, k)) for k in range(n)]
    moved, frames = 0.0, 0
    for a, b, c in legs:
        P = np.array([w[c][:3, 3] for w in worlds])
        rest_y = float(np.percentile(P[:, 1], 5))
        # Support weight: 1 when the ankle is at that level, fading up to 2.5 % of height above.
        wgt = np.clip(1.0 - (P[:, 1] - rest_y) / (0.025 * height), 0.0, 1.0)
        on = wgt > 0.5
        target = P.copy()
        k = 0
        while k < n:
            if not on[k]:
                k += 1
                continue
            e = k
            while e + 1 < n and on[e + 1]:
                e += 1
            if e - k >= 2:
                # During the support, the ankle stays at the mean point of the phase
                # (flat, at its rest height at most).
                anchor = P[k : e + 1].mean(0)
                target[k : e + 1, 0], target[k : e + 1, 2] = anchor[0], anchor[2]
                target[k : e + 1, 1] = np.minimum(P[k : e + 1, 1], rest_y + 0.01 * height)
            k = e + 1
        # Entry and exit blend of the support: the target rejoins the original trajectory
        # without a jolt.
        blend = np.convolve(np.pad(on.astype(float), 2, mode="edge"), np.ones(5) / 5, mode="valid")
        target = P + (target - P) * blend[:, None]
        for key in ((a, "rotation"), (b, "rotation"), (c, "rotation")):
            if key not in tracks:
                tracks[key] = np.tile(glb.rest[key[0]][1], (n, 1))
        for k in range(n):
            if blend[k] < 1e-3:
                continue
            w = worlds[k]
            pa, pb, pc, pt = w[a][:3, 3], w[b][:3, 3], w[c][:3, 3], target[k]
            l1, l2 = np.linalg.norm(pb - pa), np.linalg.norm(pc - pb)
            lat = float(np.clip(np.linalg.norm(pt - pa), 1e-6, l1 + l2 - 1e-5))
            lac = float(np.linalg.norm(pc - pa))
            if lac < 1e-6:
                continue
            a_gr, b_gr = _wrot(w[a]), _wrot(w[b])

            def ang(u: np.ndarray, v: np.ndarray) -> float:
                return float(
                    np.arccos(
                        np.clip(
                            u @ v / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-12),
                            -1,
                            1,
                        )
                    )
                )

            ac_ab_0, ba_bc_0 = ang(pc - pa, pb - pa), ang(pa - pb, pc - pb)
            ac_ab_1 = float(
                np.arccos(np.clip((l2 * l2 - l1 * l1 - lat * lat) / (-2 * l1 * lat), -1, 1))
            )
            ba_bc_1 = float(
                np.arccos(np.clip((lat * lat - l1 * l1 - l2 * l2) / (-2 * l1 * l2), -1, 1))
            )
            axis0 = np.cross(pc - pa, pb - pa)
            if np.linalg.norm(axis0) < 1e-9:
                continue
            axis1 = np.cross(pc - pa, pt - pa)
            r0 = _q_axis(_q_rot(_q_conj(a_gr), axis0), ac_ab_1 - ac_ab_0)
            r1 = _q_axis(_q_rot(_q_conj(b_gr), axis0), ba_bc_1 - ba_bc_0)
            r2 = _q_axis(_q_rot(_q_conj(a_gr), axis1), ang(pc - pa, pt - pa))
            ta, tb, tc = tracks[(a, "rotation")], tracks[(b, "rotation")], tracks[(c, "rotation")]
            foot_world = _wrot(w[c])
            ta[k] = _q_mul(ta[k], _q_mul(r0, r2))
            tb[k] = _q_mul(tb[k], r1)
            ta[k] /= np.linalg.norm(ta[k])
            tb[k] /= np.linalg.norm(tb[k])
            # The foot keeps its orientation in the world (it stays flat) despite the
            # recomputed leg.
            pr = glb.parent[a]
            parent_rot = _wrot(w[pr]) if pr >= 0 else np.array([0.0, 0.0, 0.0, 1.0])
            shin_world = _q_mul(_q_mul(parent_rot, ta[k]), tb[k])
            tc[k] = _q_mul(_q_conj(shin_world), foot_world)
            tc[k] /= np.linalg.norm(tc[k])
            moved += float(np.linalg.norm(pt - pc))
            frames += 1
    return {
        "limbs": len(legs),
        "frames": frames,
        "average_correction": round(moved / max(frames, 1) / height, 4),
    }


def _up_axis(glb: AnimatedGlb, node: int) -> np.ndarray:
    """Direction of the world "up" expressed in the frame where the translation of `node` is written
    (that of its parent)."""
    p = glb.parent[node]
    if p < 0:
        return np.array([0.0, 1.0, 0.0])
    m = glb.world()[p][:3, :3]
    return np.linalg.solve(m, np.array([0.0, 1.0, 0.0]))


def _write(
    src: str | Path,
    dst: str | Path,
    glb: AnimatedGlb,
    clip_index: int,
    times: np.ndarray,
    tracks: dict[tuple[int, str], np.ndarray],
) -> None:
    """Rewrite the clip tracks: new data appended at the end of the buffer, accessors repointed."""
    with open(src, "rb") as f:
        data = f.read()
    size = struct.unpack_from("<I", data, 12)[0]
    gj = json.loads(data[20 : 20 + size])
    off = 20 + size
    blen = struct.unpack_from("<I", data, off)[0]
    blob = bytearray(data[off + 8 : off + 8 + blen])
    while len(blob) % 4:
        blob += b"\x00"

    def add(arr: np.ndarray, kind: str, minmax: bool = False) -> int:
        raw = np.ascontiguousarray(arr.astype(np.float32)).tobytes()
        gj["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        blob.extend(raw)
        acc = {
            "bufferView": len(gj["bufferViews"]) - 1,
            "componentType": 5126,
            "count": int(arr.shape[0]),
            "type": kind,
        }
        if minmax:
            acc["min"], acc["max"] = [float(arr.min())], [float(arr.max())]
        gj["accessors"].append(acc)
        return len(gj["accessors"]) - 1

    anim = gj["animations"][
        [i for i, a in enumerate(gj["animations"]) if a.get("channels")][clip_index]
    ]
    t_acc = add(times.reshape(-1, 1)[:, 0], "SCALAR", minmax=True)
    samplers, channels = [], []
    for (node, path), vals in tracks.items():
        samplers.append(
            {
                "input": t_acc,
                "output": add(vals, "VEC4" if path == "rotation" else "VEC3"),
                "interpolation": "LINEAR",
            }
        )
        channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})
    anim["samplers"], anim["channels"] = samplers, channels
    gj["buffers"][0]["byteLength"] = len(blob)
    js = json.dumps(gj, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    with open(dst, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<I4s", len(js), b"JSON"))
        f.write(js)
        f.write(struct.pack("<I4s", len(blob), b"BIN\x00"))
        f.write(bytes(blob))


def _smooth_tracks(
    tracks: dict[tuple[int, str], np.ndarray],
    n: int,
    smooth: float,
) -> None:
    """Temporal smoothing (Gaussian of `smooth` frames std dev): erases frame-to-frame trembling."""
    r = int(max(1, round(3 * smooth)))
    ker = np.exp(-0.5 * (np.arange(-r, r + 1) / smooth) ** 2)
    ker /= ker.sum()
    for key, vals in list(tracks.items()):
        v = vals.copy()
        if key[1] == "rotation":
            for k in range(1, n):
                if v[k] @ v[k - 1] < 0:
                    v[k] = -v[k]
        pad = np.pad(v, ((r, r), (0, 0)), mode="edge")
        out = np.stack([np.convolve(pad[:, c], ker, mode="valid") for c in range(v.shape[1])], 1)
        if key[1] == "rotation":
            out /= np.linalg.norm(out, axis=1, keepdims=True)
        tracks[key] = out


def _loop_clip(
    glb: AnimatedGlb,
    sk: dict[str, Any],
    tracks: dict[tuple[int, str], np.ndarray],
    n: int,
    dt: float,
    height: float,
    root: int | None,
    min_loop_s: float,
    blend_s: float,
) -> tuple[dict[tuple[int, str], np.ndarray], int, np.ndarray, dict[str, Any]]:
    """Find the two most similar frames far enough apart, keep what lies between, blend the end."""
    sub = {**sk}
    pick = np.random.default_rng(0).choice(len(sk["v"]), min(len(sk["v"]), 8000), replace=False)
    sub["v"] = sk["v"][pick]
    sub["j"] = sk["j"][pick]
    sub["w"] = sk["w"][pick]

    def cloud(k: int) -> np.ndarray:
        return deform(sub, glb.world(_poses(glb, tracks, k)))

    P = np.array([cloud(k) for k in range(n)])
    P = P - P.mean(1, keepdims=True)
    vel = np.gradient(P, dt, axis=0)
    gap = round(min_loop_s / dt)
    best, pair = 1e9, (0, n - 1)
    for i in range(0, n - gap):
        for j in range(i + gap, n):
            d = (
                np.linalg.norm(P[i] - P[j], axis=1).mean()
                + 0.08 * np.linalg.norm(vel[i] - vel[j], axis=1).mean()
            )
            d -= 0.0005 * height * (j - i)
            if d < best:
                best, pair = d, (i, j)
    i, j = pair
    info: dict[str, Any] = {
        "from": round(i * dt, 2),
        "to": round(j * dt, 2),
        "gap": round(float(np.linalg.norm(P[i] - P[j], axis=1).mean() / height), 4),
    }
    m = j - i + 1
    k_blend = int(max(2, min(m // 3, round(blend_s / dt))))
    new: dict[tuple[int, str], np.ndarray] = {}
    for key, vals in tracks.items():
        seg = vals[i : j + 1].copy()
        target = seg[0].copy()
        if key == (root, "translation"):
            up = _up_axis(glb, root)
            for b in range(k_blend):
                w = (b + 1) / k_blend
                idx = m - k_blend + b
                full = seg[idx] - up * float((seg[idx] - seg[0]) @ up)
                seg[idx] = seg[idx] * (1 - w) + full * w
        else:
            for b in range(k_blend):
                w = (b + 1) / k_blend
                idx = m - k_blend + b
                if key[1] == "rotation":
                    q = target if seg[idx] @ target >= 0 else -target
                    v = seg[idx] * (1 - w) + q * w
                    seg[idx] = v / np.linalg.norm(v)
                else:
                    seg[idx] = seg[idx] * (1 - w) + target * w
        new[key] = seg
    times = np.arange(m) * dt
    return new, m, times, info


def _fix_feet(
    glb: AnimatedGlb,
    sk: dict[str, Any],
    tracks: dict[tuple[int, str], np.ndarray],
    n: int,
    height: float,
    floor: float,
    root: int | None,
) -> dict[str, Any] | None:
    """Remove horizontal slip of ground-contacting bones from the root displacement."""
    if root is None or n <= 2:
        return None
    w0 = glb.world()
    jn = np.array(sk["joints"])
    rest_y = w0[jn][:, 1, 3]
    cand = jn[rest_y < floor + 0.10 * height]
    if len(cand) == 0:
        return None
    P = np.array([glb.world(_poses(glb, tracks, k))[cand][:, :3, 3] for k in range(n)])
    base_y = np.percentile(P[..., 1], 5, axis=0)
    c = np.clip(1.0 - (P[..., 1] - base_y[None]) / (0.025 * height), 0.0, 1.0)
    wgt = np.minimum(c[1:], c[:-1])
    d = (P[1:] - P[:-1])[..., [0, 2]]
    tot = wgt.sum(1)
    slip = (wgt[..., None] * d).sum(1) / np.maximum(tot, 1e-9)[:, None]
    slip *= np.clip(tot, 0.0, 1.0)[:, None]
    off = np.zeros((n, 3))
    off[1:, 0] = -np.cumsum(slip[:, 0])
    off[1:, 2] = -np.cumsum(slip[:, 1])
    par = glb.parent[root]
    local = off if par < 0 else np.linalg.solve(glb.world()[par][:3, :3], off.T).T
    tracks[(root, "translation")] = tracks[(root, "translation")] + local
    return {
        "bones": len(cand),
        "slip_removed": round(float(np.abs(slip).sum() / height), 3),
        "fraction_on_ground": round(float((tot > 0.5).mean()), 2),
    }


def _fix_ground(
    glb: AnimatedGlb,
    sk: dict[str, Any],
    tracks: dict[tuple[int, str], np.ndarray],
    n: int,
    dt: float,
    height: float,
    floor: float,
    root: int | None,
) -> dict[str, Any] | None:
    """Lift the root so the lowest point stays at the rest-pose floor level."""
    if root is None:
        return None
    sub = {**sk}
    pick = np.random.default_rng(0).choice(len(sk["v"]), min(len(sk["v"]), 8000), replace=False)
    sub["v"] = sk["v"][pick]
    sub["j"] = sk["j"][pick]
    sub["w"] = sk["w"][pick]

    def cloud(k: int) -> np.ndarray:
        return deform(sub, glb.world(_poses(glb, tracks, k)))

    low = np.array([cloud(k)[:, 1].min() for k in range(n)])
    lift = np.maximum(floor - low, 0.0)
    if lift.max() <= 0.002 * height:
        return None
    win = max(1, round(0.1 / dt))
    env = np.array([lift[max(0, k - win) : k + win + 1].max() for k in range(n)])
    ker = np.hanning(2 * win + 3)[1:-1]
    env = np.convolve(np.pad(env, win, mode="edge"), ker / ker.sum(), mode="valid")[:n]
    env = np.maximum(env, lift)
    tracks[(root, "translation")] = (
        tracks[(root, "translation")] + env[:, None] * _up_axis(glb, root)[None]
    )
    return {
        "max": round(float(lift.max() / height), 4),
        "frames": int((lift > 0.002 * height).sum()),
    }


def retouch_clip(
    source: str | Path,
    target: str | Path,
    ground: bool = True,
    loop: bool = False,
    feet: bool = False,
    min_loop_s: float = 0.8,
    blend_s: float = 0.2,
    clip_index: int = 0,
    smooth: float = 0.0,
    ik: bool = False,
) -> dict[str, Any]:
    """Write `target`, the file `source` with its clip retouched. Returns what was changed."""
    glb = AnimatedGlb(source)
    sk = glb.skinned()
    clips = glb.clips()
    if not clips:
        raise ValueError("this GLB contains no animation")
    clip = clips[clip_index]
    times, tracks = _resample(glb, clip)
    n = len(times)
    dt = float(times[1] - times[0])
    v0 = deform(sk, glb.world())
    height = float(np.ptp(v0[:, 1])) or 1.0
    floor = float(v0[:, 1].min())
    pick = np.random.default_rng(0).choice(len(v0), min(len(v0), 8000), replace=False)
    sub = {**sk, "v": sk["v"][pick], "j": sk["j"][pick], "w": sk["w"][pick]}
    info: dict[str, Any] = {"frames": n}
    root = _root_track(glb, sk, tracks)

    if smooth > 0 and n > 4:
        _smooth_tracks(tracks, n, smooth)
        info["smoothing"] = smooth

    def cloud(k: int) -> np.ndarray:
        return deform(sub, glb.world(_poses(glb, tracks, k)))

    if loop and n * dt >= min_loop_s + 0.2:
        tracks, n, times, loop_info = _loop_clip(
            glb, sk, tracks, n, dt, height, root, min_loop_s, blend_s
        )
        info["loop"] = loop_info

    if feet:
        feet_info = _fix_feet(glb, sk, tracks, n, height, floor, root)
        if feet_info is not None:
            info["feet"] = feet_info

    if ik and n > 4:
        done = _lock_feet(glb, sk, tracks, n, height, floor)
        if done:
            info["ik"] = done

    if ground:
        ground_info = _fix_ground(glb, sk, tracks, n, dt, height, floor, root)
        if ground_info is not None:
            info["ground"] = ground_info

    _write(source, target, glb, clip_index, times, tracks)
    info["duration_s"] = round(float(times[-1]), 2)
    return info
