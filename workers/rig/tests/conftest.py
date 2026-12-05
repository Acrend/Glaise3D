"""Fakes for the unit tests: no GPU, no SkinTokens, no Blender, no network."""

from __future__ import annotations

import json
import struct
import threading
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from glaise_rig.weights import Weights
from glaise_rig.worker import RigWorker
from glaise_worker import Job
from glaise_worker.protocol import Progress

RINGS = 13
VERTICES = RINGS * 4


def write_rig(path: Path, bones: int = 3, leak: float = 0.0) -> Path:
    """Write a small rigged GLB: a square tube standing on the origin, one unit high.

    Its skeleton is a chain of `bones` bones up the tube, and each vertex follows the bone at
    its height. `leak` is the share of every weight given to a bone far away instead: such a
    rig tears when a joint bends, so the more it leaks the worse it measures.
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
    document = {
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
    text = json.dumps(document, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        file.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + 8 + len(binary)))
        file.write(struct.pack("<I4s", len(text), b"JSON") + text)
        file.write(struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    return path


class FakeTool:
    """Stands for the `skintokens` module: writes small rigs where SkinTokens would.

    `leaks` holds the leak of the rig each try gets, in order: `(0.3, 0.0)` makes the second
    try the better one. A try without a leak of its own writes nothing, as a run that failed.
    """

    EXPORTED = "[OK] Exported:"
    FAILED = "[Error]"

    def __init__(self, leaks: tuple[float, ...] = (0.0, 0.0, 0.0)) -> None:
        self.leaks = leaks
        self.commands: list[list[str]] = []

    def run_folder(self, work: Path, weights: Weights) -> Path:
        folder = work / "skintokens"
        folder.mkdir()
        return folder

    def command(self, inputs: Path, outputs: Path, seed: int) -> list[str]:
        return ["rig", str(inputs), str(outputs), str(seed)]

    def fbx_command(self, source: Path, target: Path) -> list[str]:
        return ["fbx", str(source), str(target)]

    def run(self, command: list[str], cwd: Path, check: Any, on_line: Any = None) -> None:
        self.commands.append(command)
        check()
        if command[0] == "fbx":
            Path(command[2]).write_bytes(b"Kaydara FBX Binary  \0")
            return
        inputs, outputs = Path(command[1]), Path(command[2])
        for source, leak in zip(sorted(inputs.glob("*.glb")), self.leaks, strict=False):
            target = write_rig(outputs / source.name, leak=leak)
            if on_line:
                on_line(f"{self.EXPORTED} {target}")
            check()


def make_job(
    tmp_path: Path, cancel: threading.Event | None = None, job_id: str = "j"
) -> tuple[Job, list[Progress]]:
    seen: list[Progress] = []
    output = tmp_path / "jobs" / job_id
    output.mkdir(parents=True, exist_ok=True)
    return Job(job_id, tmp_path, output, cancel or threading.Event(), seen.append), seen


@pytest.fixture
def tool() -> FakeTool:
    return FakeTool()


def make_worker(tmp_path: Path, tool: FakeTool) -> RigWorker:
    files = Weights(tmp_path / "skintokens", tmp_path / "language-model")
    return RigWorker(tool=tool, find_weights=lambda _job: files)


@pytest.fixture
def worker(tool: FakeTool, tmp_path: Path) -> RigWorker:
    return make_worker(tmp_path, tool)


@pytest.fixture
def model(tmp_path: Path) -> str:
    """A 3D model in the data directory; returns its path as a parameter names it."""
    write_rig(tmp_path / "jobs" / "model" / "model.glb")
    return "jobs/model/model.glb"
