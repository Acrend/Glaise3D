"""Writing a binary glTF 2.0 file (GLB): one mesh, one metallic-roughness material.

A GLB is a small JSON description followed by one block of bytes that the description cuts into
"buffer views" (vertex attributes, triangle indices, encoded images). The format is simple and the
worker writes one kind of file, so it is written here directly, with numpy and the standard
library: no dependency decides how the file is laid out.

Specification: https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

import numpy as np

GLB_MAGIC = 0x46546C67  # "glTF"
CHUNK_JSON = 0x4E4F534A  # "JSON"
CHUNK_BINARY = 0x004E4942  # "BIN"

FLOAT = 5126
UNSIGNED_INT = 5125
ARRAY_BUFFER = 34962  # vertex attributes
ELEMENT_ARRAY_BUFFER = 34963  # triangle indices
LINEAR = 9729
LINEAR_MIPMAP_LINEAR = 9987
CLAMP_TO_EDGE = 33071


@dataclass
class Model:
    """What goes into the file. Arrays are per vertex, except `triangles`.

    glTF conventions: +Y is up, lengths are metres, UV (0, 0) is the top-left corner of the
    image, the metallic-roughness image keeps roughness in green and metalness in blue.
    """

    positions: np.ndarray  # [V, 3] float
    normals: np.ndarray  # [V, 3] float, unit length
    uvs: np.ndarray  # [V, 2] float
    triangles: np.ndarray  # [F, 3] integers
    base_colour_png: bytes
    metallic_roughness_png: bytes
    double_sided: bool = True
    generator: str = "Glaise3D"
    normal_png: bytes | None = None  # linear RGB in tangent space


def encode(model: Model) -> bytes:
    """Return the bytes of the GLB file."""
    positions = np.ascontiguousarray(model.positions, dtype="<f4")
    normals = np.ascontiguousarray(model.normals, dtype="<f4")
    uvs = np.ascontiguousarray(model.uvs, dtype="<f4")
    triangles = np.ascontiguousarray(model.triangles, dtype="<u4")

    binary = bytearray()
    views: list[dict[str, Any]] = []

    def add_view(data: bytes, target: int | None = None) -> int:
        """Append `data` to the binary block, on a 4-byte boundary; return the view's index."""
        binary.extend(b"\x00" * (-len(binary) % 4))
        view: dict[str, Any] = {"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)}
        if target is not None:
            view["target"] = target
        binary.extend(data)
        views.append(view)
        return len(views) - 1

    accessors = [
        {
            "bufferView": add_view(positions.tobytes(), ARRAY_BUFFER),
            "componentType": FLOAT,
            "count": len(positions),
            "type": "VEC3",
            # Required for positions: viewers frame the model from these bounds.
            "min": positions.min(axis=0).tolist() if len(positions) else [0.0, 0.0, 0.0],
            "max": positions.max(axis=0).tolist() if len(positions) else [0.0, 0.0, 0.0],
        },
        {
            "bufferView": add_view(normals.tobytes(), ARRAY_BUFFER),
            "componentType": FLOAT,
            "count": len(normals),
            "type": "VEC3",
        },
        {
            "bufferView": add_view(uvs.tobytes(), ARRAY_BUFFER),
            "componentType": FLOAT,
            "count": len(uvs),
            "type": "VEC2",
        },
        {
            "bufferView": add_view(triangles.tobytes(), ELEMENT_ARRAY_BUFFER),
            "componentType": UNSIGNED_INT,
            "count": triangles.size,
            "type": "SCALAR",
        },
    ]
    images = [
        {"bufferView": add_view(model.base_colour_png), "mimeType": "image/png"},
        {"bufferView": add_view(model.metallic_roughness_png), "mimeType": "image/png"},
    ]
    textures = [{"source": 0, "sampler": 0}, {"source": 1, "sampler": 0}]
    normal_texture = {}
    if model.normal_png is not None:
        normal_texture = {"normalTexture": {"index": len(textures)}}
        textures.append({"source": len(images), "sampler": 0})
        images.append({"bufferView": add_view(model.normal_png), "mimeType": "image/png"})

    # Each chunk is padded to a multiple of four bytes: the binary one with zeros.
    binary.extend(b"\x00" * (-len(binary) % 4))

    document = {
        "asset": {"version": "2.0", "generator": model.generator},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                        "indices": 3,
                        "material": 0,
                    }
                ]
            }
        ],
        "materials": [
            {
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 1},
                    "metallicFactor": 1.0,
                    "roughnessFactor": 1.0,
                },
                "doubleSided": model.double_sided,
                **normal_texture,
            }
        ],
        "textures": textures,
        # The charts of the UV layout never wrap around the image.
        "samplers": [
            {
                "magFilter": LINEAR,
                "minFilter": LINEAR_MIPMAP_LINEAR,
                "wrapS": CLAMP_TO_EDGE,
                "wrapT": CLAMP_TO_EDGE,
            }
        ],
        "images": images,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }

    text = json.dumps(document, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)  # and the JSON chunk with spaces

    total = 12 + 8 + len(text) + 8 + len(binary)
    return b"".join(
        [
            struct.pack("<III", GLB_MAGIC, 2, total),
            struct.pack("<II", len(text), CHUNK_JSON),
            text,
            struct.pack("<II", len(binary), CHUNK_BINARY),
            bytes(binary),
        ]
    )
