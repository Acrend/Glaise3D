"""Smoothing of the skin weights of a rigged GLB, with numpy and scipy alone.

Weights that leak from one limb to another tear the mesh when a joint bends:
at animation time the surface breaks or stretches between two bones whose
influence boundary is too sharp. Averaging each vertex with its neighbours over
a few passes spreads the tear out and softens those boundaries.

Vertices duplicated by UV seams are welded for the computation only; otherwise
each island would be smoothed on its own and the seam would open up.

The file keeps exactly its structure: the mesh, the skeleton and the textures
are left untouched, only the two weight accessors (JOINTS_0 and WEIGHTS_0) of
the rigged primitives of the first rigged mesh are rewritten in place.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import numpy as np
from scipy import sparse

from .measures import COMPONENT_COUNTS, COMPONENT_DTYPES, Glb


def smooth_weights(
    source: str | Path,
    target: str | Path,
    iterations: int = 4,
    strength: float = 0.5,
    keep: int = 4,
) -> dict[str, Any]:
    """Write `target`, the file `source` with smoothed skin weights. Returns a few facts."""
    glb = Glb(source)
    skin = glb.skinned()
    vertices, faces = skin["v"], skin["f"]
    joints, weights = skin["j"], skin["w"]
    count_vertices = len(vertices)
    count_joints = len(skin["joints"])
    height = float(np.ptp(vertices[:, 1])) or 1.0

    # Welding: same coordinates (to the hundred-thousandth of the height) = same vertex.
    key = np.round(vertices / (1e-5 * height)).astype(np.int64)
    _, inverse = np.unique(key, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    count_welded = int(inverse.max()) + 1

    # One row of weights per welded vertex: the mean of the vertices it stands for.
    rows = np.repeat(inverse, joints.shape[1])
    shape = (count_welded, count_joints)
    welded = sparse.coo_matrix((weights.reshape(-1), (rows, joints.reshape(-1))), shape).tocsr()
    counts = np.bincount(inverse, minlength=count_welded).astype(np.float64)
    welded = sparse.diags(1.0 / np.maximum(counts, 1)) @ welded

    # The mean over the neighbours of each vertex, along the edges of the triangles.
    corners = inverse[faces]
    edges = np.concatenate([corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]]])
    edges = edges[edges[:, 0] != edges[:, 1]]
    ends = (np.concatenate([edges[:, 0], edges[:, 1]]), np.concatenate([edges[:, 1], edges[:, 0]]))
    shape = (count_welded, count_welded)
    adjacency = sparse.coo_matrix((np.ones(len(edges) * 2), ends), shape).tocsr()
    adjacency.data[:] = 1.0  # an edge shared by two triangles counts once
    degree = np.asarray(adjacency.sum(1)).reshape(-1)
    average = sparse.diags(1.0 / np.maximum(degree, 1)) @ adjacency

    for _ in range(iterations):
        welded = (1 - strength) * welded + strength * (average @ welded)

    # Keep the strongest influences of each vertex and make them sum to one again.
    trimmed = np.asarray(welded.todense())
    top = np.argsort(-trimmed, axis=1)[:, :keep]
    values = np.take_along_axis(trimmed, top, axis=1)
    values[values < 1e-4] = 0
    total = values.sum(1, keepdims=True)
    values = np.where(total > 0, values / np.maximum(total, 1e-12), 0)
    top = np.where(values > 0, top, 0)
    new_joints, new_weights = top[inverse], values[inverse]

    # In-place rewrite of the two weight accessors, in the rigged primitives of that mesh.
    with open(source, "rb") as handle:
        data = bytearray(handle.read())
    size = struct.unpack_from("<I", data, 12)[0]
    document = json.loads(bytes(data[20 : 20 + size]))
    binary_start = 20 + size + 8
    node = document["nodes"][skin["node"]]
    base = 0
    for primitive in document["meshes"][node["mesh"]]["primitives"]:
        attributes = primitive["attributes"]
        if "JOINTS_0" not in attributes:
            continue
        count = document["accessors"][attributes["POSITION"]]["count"]
        pairs = (
            ("JOINTS_0", new_joints[base : base + count]),
            ("WEIGHTS_0", new_weights[base : base + count]),
        )
        for name, values_of_accessor in pairs:
            accessor = document["accessors"][attributes[name]]
            view = document["bufferViews"][accessor["bufferView"]]
            dtype = np.dtype(COMPONENT_DTYPES[accessor["componentType"]])
            columns = COMPONENT_COUNTS[accessor["type"]]
            start = binary_start + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
            stride = view.get("byteStride") or dtype.itemsize * columns
            block = values_of_accessor[:, :columns]
            # A skeleton with fewer bones than the accessor has columns keeps fewer influences:
            # the missing ones are zeros, or each vertex would run into the start of the next.
            if block.shape[1] < columns:
                block = np.pad(block, ((0, 0), (0, columns - block.shape[1])))
            if name == "WEIGHTS_0" and dtype.kind in "ui":
                block = np.round(block * np.iinfo(dtype).max)
            raw = np.ascontiguousarray(block.astype(dtype)).tobytes()
            step = dtype.itemsize * columns
            if stride == step:
                data[start : start + len(raw)] = raw
            else:
                for i in range(count):
                    offset = start + i * stride
                    data[offset : offset + step] = raw[i * step : (i + 1) * step]
        base += count
    with open(target, "wb") as handle:
        handle.write(data)
    return {
        "vertices": count_vertices,
        "welded": count_welded,
        "iterations": iterations,
        "strength": strength,
    }
