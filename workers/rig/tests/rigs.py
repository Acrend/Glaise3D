"""Small rigged models written by the tests, with or without a clip: no file is shipped."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import numpy as np

RINGS = 13
VERTICES = RINGS * 4
KEYS = 31


def write_rig(
    path: Path,
    bones: int = 3,
    leak: float = 0.0,
    sway: float | None = None,
    travel: float = 0.0,
    seconds: float = 1.0,
) -> Path:
    """Write a small rigged GLB: a square tube standing on the origin, one unit high.

    Its skeleton is a chain of `bones` bones up the tube, and each vertex follows the bone at
    its height. `leak` is the share of every weight given to a bone far away instead: such a
    rig tears when a joint bends, so the more it leaks the worse it measures.

    With `sway` (an angle in radians) the file also holds a clip of `seconds` seconds: the
    second bone leans by that angle and comes back, while the whole tube moves `travel` units
    forward.
    """
    heights = np.repeat(np.linspace(0.0, 1.0, RINGS), 4)
    corners = np.tile(np.array([[-0.1, -0.1], [0.1, -0.1], [0.1, 0.1], [-0.1, 0.1]]), (RINGS, 1))
    positions = np.column_stack([corners[:, 0], heights, corners[:, 1]]).astype(np.float32)
    faces = []
    for ring in range(RINGS - 1):
        for side in range(4):
            a, b = ring * 4 + side, ring * 4 + (side + 1) % 4
            faces += [[a, b, a + 4], [b, b + 4, a + 4]]
    indices = np.array(faces, dtype=np.uint16)

    own = np.minimum((heights * bones).astype(int), bones - 1)
    far = (own + max(1, bones // 2)) % bones
    joints = np.zeros((VERTICES, 4), dtype=np.uint8)
    joints[:, 0], joints[:, 1] = own, np.where(leak > 0, far, 0)
    weights = np.zeros((VERTICES, 4), dtype=np.float32)
    weights[:, 0], weights[:, 1] = 1.0 - leak, leak

    # Bone `i` starts at the height i / bones; glTF stores matrices column by column.
    inverse_binds = np.tile(np.eye(4, dtype=np.float32), (bones, 1, 1))
    inverse_binds[:, 1, 3] = -np.arange(bones) / bones
    blocks = [
        positions.tobytes(),
        indices.tobytes(),
        joints.tobytes(),
        weights.tobytes(),
        inverse_binds.transpose(0, 2, 1).tobytes(),
    ]
    if sway is not None:
        # 31 keys: the lean follows half a sine, so the clip ends as it starts.
        times = np.linspace(0.0, seconds, KEYS, dtype=np.float32)
        angles = sway * np.sin(np.pi * times / seconds)
        leans = np.zeros((KEYS, 4), dtype=np.float32)
        leans[:, 2], leans[:, 3] = np.sin(angles / 2), np.cos(angles / 2)
        steps = np.zeros((KEYS, 3), dtype=np.float32)
        steps[:, 2] = travel * times / seconds
        blocks += [times.tobytes(), leans.tobytes(), steps.tobytes()]
    views, binary = [], b""
    for block in blocks:
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(block)})
        binary += block + b"\0" * (-len(block) % 4)

    def accessor(view: int, component: int, count: int, kind: str, **more: Any) -> dict[str, Any]:
        return {"bufferView": view, "componentType": component, "count": count, "type": kind} | more

    low, high = positions.min(0).tolist(), positions.max(0).tolist()
    nodes: list[dict[str, Any]] = [{"name": "tube", "mesh": 0, "skin": 0}]
    for bone in range(bones):
        node: dict[str, Any] = {
            "name": f"bone{bone}",
            "translation": [0.0, 0.0 if bone == 0 else 1.0 / bones, 0.0],
        }
        if bone + 1 < bones:
            node["children"] = [bone + 2]
        nodes.append(node)
    document: dict[str, Any] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1]}],
        "nodes": nodes,
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "JOINTS_0": 2, "WEIGHTS_0": 3},
                        "indices": 1,
                    }
                ]
            }
        ],
        "skins": [{"joints": list(range(1, bones + 1)), "inverseBindMatrices": 4}],
        "accessors": [
            accessor(0, 5126, VERTICES, "VEC3", min=low, max=high),
            accessor(1, 5123, indices.size, "SCALAR"),
            accessor(2, 5121, VERTICES, "VEC4"),
            accessor(3, 5126, VERTICES, "VEC4"),
            accessor(4, 5126, bones, "MAT4"),
        ],
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    if sway is not None:
        document["accessors"] += [
            accessor(5, 5126, KEYS, "SCALAR", min=[0.0], max=[float(seconds)]),
            accessor(6, 5126, KEYS, "VEC4"),
            accessor(7, 5126, KEYS, "VEC3"),
        ]
        document["animations"] = [
            {
                "name": "sway",
                "samplers": [
                    {"input": 5, "output": 6, "interpolation": "LINEAR"},
                    {"input": 5, "output": 7, "interpolation": "LINEAR"},
                ],
                "channels": [
                    {"sampler": 0, "target": {"node": min(2, bones), "path": "rotation"}},
                    {"sampler": 1, "target": {"node": 1, "path": "translation"}},
                ],
            }
        ]
    text = json.dumps(document, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        file.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + 8 + len(binary)))
        file.write(struct.pack("<I4s", len(text), b"JSON") + text)
        file.write(struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    return path
