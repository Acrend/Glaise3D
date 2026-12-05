"""What is done to a rig before the animation model sees it.

limit_bones     UniMate accepts at most 70 joints; SkinTokens sometimes exports
                more (a dragon had 83). Leaf bones that weigh least in the
                skinning are merged into their parent, one by one, until the
                count fits. The rest shape does not change: only the finest
                joint disappears.
fix_annotation  Our exports face +Z with the character's left on +X. UniMate
                guesses the anatomical names and the front/back pair from the
                geometry alone, and gets asymmetric subjects wrong (a dragon
                walked backwards before the fix, heading -168°). Side labels are
                re-read from the sign of x, and the orientation pair is kept,
                swapped or chosen as the most symmetric bone pair around the
                median plane.
"""

from __future__ import annotations

import json
import shutil
import struct
from pathlib import Path
from typing import Any

import numpy as np

from glaise_rig.measures import COMPONENT_COUNTS, COMPONENT_DTYPES, Glb, deform


def limit_bones(
    source: str | Path,
    target: str | Path,
    max_bones: int = 68,
) -> dict[str, Any]:
    """Write `target`, the rig `source` with at most `max_bones` bones. Returns the counts."""
    src, dst = str(source), str(target)
    glb = Glb(src)
    sk = glb.skinned()
    joints = list(sk["joints"])
    n0 = len(joints)
    if n0 <= max_bones:
        if src != dst:
            shutil.copy(src, dst)
        return {"bones_before": n0, "bones_after": n0, "merged": 0}
    idx = {node: i for i, node in enumerate(joints)}
    par = [idx.get(glb.parent[node], -1) for node in joints]
    weight = np.zeros(n0)
    np.add.at(weight, sk["j"].reshape(-1), sk["w"].reshape(-1))
    alive = [True] * n0
    # Surviving bone that takes over the vertices of each bone.
    target_map = list(range(n0))
    nkids = [0] * n0
    for p_ in par:
        if p_ >= 0:
            nkids[p_] += 1
    removed: list[int] = []
    while sum(alive) > max_bones:
        leaves = [i for i in range(n0) if alive[i] and nkids[i] == 0 and par[i] >= 0]
        if not leaves:
            break
        k = min(leaves, key=lambda i: weight[i])
        alive[k] = False
        weight[par[k]] += weight[k]
        nkids[par[k]] -= 1
        removed.append(k)
    for i in range(n0):
        t = i
        while not alive[t]:
            t = par[t]
        target_map[i] = t
    keep = [i for i in range(n0) if alive[i]]
    new_index = {old: new for new, old in enumerate(keep)}
    remap = np.array([new_index[target_map[i]] for i in range(n0)])
    nj, nw = remap[sk["j"]], sk["w"].copy()
    # Two influences that became the same bone: add them together.
    for a in range(nj.shape[1]):
        for b in range(a + 1, nj.shape[1]):
            same = (nj[:, a] == nj[:, b]) & (nw[:, b] > 0)
            nw[same, a] += nw[same, b]
            nw[same, b] = 0
            nj[same, b] = 0
    nj[nw <= 0] = 0

    with open(src, "rb") as fh:
        data = fh.read()
    size = struct.unpack_from("<I", data, 12)[0]
    gj = json.loads(data[20 : 20 + size])
    off = 20 + size
    blob = bytearray(data[off + 8 : off + 8 + struct.unpack_from("<I", data, off)[0]])
    node = gj["nodes"][sk["node"]]
    base = 0
    for prim in gj["meshes"][node["mesh"]]["primitives"]:
        at = prim["attributes"]
        if "JOINTS_0" not in at:
            continue
        count = gj["accessors"][at["POSITION"]]["count"]
        for name, vals in (
            ("JOINTS_0", nj[base : base + count]),
            ("WEIGHTS_0", nw[base : base + count]),
        ):
            a = gj["accessors"][at[name]]
            bv = gj["bufferViews"][a["bufferView"]]
            dt = np.dtype(COMPONENT_DTYPES[a["componentType"]])
            nc = COMPONENT_COUNTS[a["type"]]
            start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
            stride = bv.get("byteStride") or dt.itemsize * nc
            x = vals[:, :nc]
            if name == "WEIGHTS_0" and dt.kind in "ui":
                x = np.round(x * np.iinfo(dt).max)
            raw = np.ascontiguousarray(x.astype(dt)).tobytes()
            step = dt.itemsize * nc
            if stride == step:
                blob[start : start + len(raw)] = raw
            else:
                for i in range(count):
                    lo = start + i * stride
                    hi = start + i * stride + step
                    blob[lo:hi] = raw[i * step : (i + 1) * step]
        base += count
    # Skin: reduced joint list and binding matrices; removed nodes are detached
    # from the hierarchy.
    skin = gj["skins"][node["skin"]]
    skin["joints"] = [joints[i] for i in keep]
    while len(blob) % 4:
        blob += b"\x00"
    ibm = np.ascontiguousarray(sk["ibm"][keep].transpose(0, 2, 1).astype(np.float32)).tobytes()
    gj["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(ibm)})
    blob.extend(ibm)
    gj["accessors"].append(
        {
            "bufferView": len(gj["bufferViews"]) - 1,
            "componentType": 5126,
            "count": len(keep),
            "type": "MAT4",
        }
    )
    skin["inverseBindMatrices"] = len(gj["accessors"]) - 1
    gone = {joints[i] for i in removed}
    for n in gj["nodes"]:
        if "children" in n:
            n["children"] = [c for c in n["children"] if c not in gone]
            if not n["children"]:
                del n["children"]
    gj["buffers"][0]["byteLength"] = len(blob)
    js = json.dumps(gj, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    with open(dst, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(blob)))
        fh.write(struct.pack("<I4s", len(js), b"JSON"))
        fh.write(js)
        fh.write(struct.pack("<I4s", len(blob), b"BIN\x00"))
        fh.write(bytes(blob))
    return {"bones_before": n0, "bones_after": len(keep), "merged": len(removed)}


def joint_positions(rig: str | Path) -> tuple[dict[str, np.ndarray], float, float]:
    """Rest position of each bone (by name), abscissa of the median plane, model height."""
    glb = Glb(rig)
    sk = glb.skinned()
    w = glb.world()
    v = deform(sk, w)
    pos = {glb.nodes[n].get("name", f"node_{n}"): w[n][:3, 3] for n in sk["joints"]}
    return pos, float(np.median(v[:, 0])), float(np.ptp(v[:, 1])) or 1.0


def _sep(pos: dict[str, np.ndarray], a: str | None, b: str | None) -> float:
    """Signed x separation between two named bones, 0.0 when either is missing."""
    if a is not None and b is not None and a in pos and b in pos:
        return float(pos[b][0] - pos[a][0])
    return 0.0


def _choose_pair(
    ann: dict[str, Any],
    pos: dict[str, np.ndarray],
    cx: float,
    height: float,
) -> tuple[str | None, str | None]:
    """Most symmetric bone pair around the median plane, preferably wide and near the hips."""
    names = [j["raw"] for j in ann["joints"] if j["raw"] in pos]
    rs = [n for n in names if pos[n][0] - cx < -0.03 * height]
    ls = [n for n in names if pos[n][0] - cx > 0.03 * height]
    best: tuple[str, str] | None = None
    score = 1e9
    for a in rs:
        m = pos[a] * np.array([-1, 1, 1]) + np.array([2 * cx, 0, 0])
        for b in ls:
            err = float(np.linalg.norm(m - pos[b])) / height
            s = err - 0.3 * min(abs(pos[a][0] - cx), abs(pos[b][0] - cx)) / height
            if s < score:
                best, score = (a, b), s
    return best if best else (None, None)


def fix_annotation(path: str | Path, rig: str | Path) -> dict[str, Any]:
    """Rewrite the annotation file in place; returns what was changed."""
    path_str = str(path)
    with open(path_str) as f:
        ann = json.loads(f.read())
    pos, cx, height = joint_positions(rig)
    tol = 0.01 * height
    flipped = 0
    for j in ann["joints"]:
        p = pos.get(j["raw"])
        label = j.get("label") or ""
        if p is None or not (label.startswith("Left ") or label.startswith("Right ")):
            continue
        side, rest = label.split(" ", 1)
        dx = float(p[0] - cx)
        if abs(dx) < tol:
            continue
        want = "Left" if dx > 0 else "Right"
        if want != side:
            j["label"] = f"{want} {rest}"
            flipped += 1
    fp = ann.get("face_pair") or {}
    right, left = fp.get("right"), fp.get("left")
    info: dict[str, Any] = {"sides_fixed": flipped, "pair": "kept"}

    if (
        fp.get("body_axis")
        or _sep(pos, right, left) == 0.0
        or abs(_sep(pos, right, left)) < 0.03 * height
    ):
        # No usable pair: pick the most symmetric bone pair.
        right, left = _choose_pair(ann, pos, cx, height)
        if right is not None:
            info["pair"] = "chosen"
    elif _sep(pos, right, left) < 0:
        right, left = left, right
        info["pair"] = "swapped"
    if right in pos and left in pos:
        ann["face_pair"] = {**fp, "right": right, "left": left, "body_axis": False}
    info.update(right=right, left=left)
    with open(path_str, "w") as f:
        json.dump(ann, f, ensure_ascii=False, indent=1)
    labels = [j.get("label") or "Bone" for j in ann["joints"]]
    info["labelled"] = round(sum(lab != "Bone" for lab in labels) / max(len(labels), 1), 2)
    return info
