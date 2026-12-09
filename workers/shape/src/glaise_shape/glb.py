"""Read and write binary glTF 2.0 files (GLB) with one textured triangle primitive.

A GLB is a small JSON description followed by one block of bytes that the description cuts into
"buffer views" (vertex attributes, triangle indices, encoded images). The format is simple and the
worker writes one kind of file, so it is written here directly, with numpy and the standard
library. The reader also understands the layout of the assembly worker's exports.

Specification: https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html
"""

from __future__ import annotations

import io
import json
import struct
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image

GLB_MAGIC = 0x46546C67  # "glTF"
CHUNK_JSON = 0x4E4F534A  # "JSON"
CHUNK_BINARY = 0x004E4942  # "BIN"

FLOAT = 5126
UNSIGNED_BYTE = 5121
UNSIGNED_SHORT = 5123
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


@dataclass
class Decoded:
    """The mesh in glTF world axes and its material's embedded images."""

    positions: np.ndarray  # [V, 3] float32
    normals: np.ndarray  # [V, 3] float32, unit length where defined
    uvs: np.ndarray  # [V, 2] float32, v down
    triangles: np.ndarray  # [F, 3] int64
    base_colour: np.ndarray  # [H, W, 3] uint8
    metallic_roughness: np.ndarray | None  # RGB uint8, roughness in G and metalness in B
    normal_png: bytes | None
    double_sided: bool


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


def decode(data: bytes) -> Decoded:
    """Read the mesh and material of a shape or assembly export."""
    document, binary = _chunks(data)
    try:
        return _decode(document, binary)
    # `AttributeError`: for one, a part of the document that should be an object and is not.
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError("The GLB contains invalid geometry or material references.") from error


def _chunks(data: bytes) -> tuple[dict[str, Any], memoryview]:
    try:
        magic, version, length = struct.unpack_from("<III", data)
        if (magic, version, length) != (GLB_MAGIC, 2, len(data)):
            raise ValueError("The input must be a binary glTF 2.0 file.")
        text_size, text_type = struct.unpack_from("<II", data, 12)
        bin_start = 20 + text_size
        bin_size, bin_type = struct.unpack_from("<II", data, bin_start)
        if text_type != CHUNK_JSON or bin_type != CHUNK_BINARY or bin_start + 8 + bin_size > length:
            raise ValueError("The GLB must contain a JSON document and an embedded buffer.")
        document = json.loads(data[20:bin_start])
    except (struct.error, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("The GLB header or JSON document is invalid.") from error
    if not isinstance(document, dict):
        raise ValueError("The GLB JSON document must be an object.")
    return document, memoryview(data)[bin_start + 8 : bin_start + 8 + bin_size]


def _decode(document: dict[str, Any], binary: memoryview) -> Decoded:
    nodes = document.get("nodes", [])
    if document.get("skins") or any("skin" in node for node in nodes):
        raise ValueError("The GLB must not contain a skin.")
    primitives = [
        (mesh, primitive)
        for mesh, entry in enumerate(document.get("meshes", []))
        for primitive in entry["primitives"]
    ]
    if len(primitives) != 1:
        raise ValueError("The GLB must contain exactly one mesh primitive.")
    mesh, primitive = primitives[0]
    if primitive.get("mode", 4) != 4:
        raise ValueError("The GLB primitive must use triangle mode.")
    attributes = primitive["attributes"]
    if "TEXCOORD_0" not in attributes:
        raise ValueError("The GLB must have texture coordinates in TEXCOORD_0.")
    material = document["materials"][primitive["material"]] if "material" in primitive else {}
    pbr = material.get("pbrMetallicRoughness", {})
    if "baseColorTexture" not in pbr:
        raise ValueError("The GLB must have a base colour texture.")

    def attribute(name: str, kind: str) -> np.ndarray:
        return _accessor(document, binary, attributes[name], kind, name).astype(np.float32)

    positions = attribute("POSITION", "VEC3")
    uvs = attribute("TEXCOORD_0", "VEC2")
    normals = attribute("NORMAL", "VEC3") if "NORMAL" in attributes else None
    if len(uvs) != len(positions) or (normals is not None and len(normals) != len(positions)):
        raise ValueError("The GLB vertex attributes must have the same number of entries.")
    indices = (
        _accessor(document, binary, primitive["indices"], "SCALAR", "indices").astype(np.int64)
        if "indices" in primitive
        else np.arange(len(positions), dtype=np.int64)
    )
    if indices.size % 3 or (indices.size and indices.max() >= len(positions)):
        raise ValueError("The GLB triangle indices do not match its vertices.")
    triangles = indices.reshape(-1, 3)
    transform = _world_transform(document, mesh)
    linear = transform[:3, :3]
    positions = positions @ linear.T + transform[:3, 3]
    # glTF reverses the front-face winding of a mirrored node. Keep that facing when flattening.
    if np.linalg.det(linear) < 0:
        triangles = triangles[:, [0, 2, 1]]
    if normals is None:
        normals = _vertex_normals(positions, triangles)
    else:
        try:
            normals = normals @ np.linalg.inv(linear)
        except np.linalg.LinAlgError as error:
            raise ValueError("The GLB mesh has a singular node transform.") from error
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    # Keep stored unit normals exact when the length differs only by float32 rounding.
    needs_normalising = (lengths > 0) & (np.abs(lengths - 1) > np.finfo(np.float32).eps)
    normals /= np.where(needs_normalising, lengths, 1)

    def image(info: dict[str, Any]) -> tuple[Image.Image, bytes, str | None]:
        return _texture(document, binary, info)

    base, _, _ = image(pbr["baseColorTexture"])
    packed = pbr.get("metallicRoughnessTexture")
    normal_png = None
    if "normalTexture" in material:
        normal, original, format_name = image(material["normalTexture"])
        if format_name == "PNG":
            normal_png = original
        else:
            output = io.BytesIO()
            normal.save(output, format="PNG")
            normal_png = output.getvalue()
    return Decoded(
        positions.astype(np.float32),
        normals.astype(np.float32),
        uvs,
        triangles,
        np.array(base),
        np.array(image(packed)[0]) if packed is not None else None,
        normal_png,
        bool(material.get("doubleSided", False)),
    )


def _world_transform(document: dict[str, Any], mesh: int) -> np.ndarray:
    """Follow the default scene's nodes, composing transforms from parent to child."""
    nodes = document.get("nodes", [])
    if not nodes:
        return np.eye(4)
    scenes = document.get("scenes", [])
    if scenes:
        roots = scenes[document.get("scene", 0)].get("nodes", [])
    else:
        children = {child for node in nodes for child in node.get("children", [])}
        roots = [index for index in range(len(nodes)) if index not in children]
    stack = [(index, np.eye(4)) for index in roots]
    seen = set()
    transform = None
    while stack:
        index, parent = stack.pop()
        if index in seen:
            raise ValueError("The GLB scene must have a tree of nodes.")
        seen.add(index)
        node = nodes[index]
        world = parent @ _local_transform(node)
        stack.extend((child, world) for child in node.get("children", []))
        if node.get("mesh") == mesh:
            if transform is not None:
                raise ValueError("The GLB scene must contain only one instance of the mesh.")
            transform = world
    if transform is None:
        raise ValueError("The GLB scene does not reference its mesh.")
    return transform


def _local_transform(node: dict[str, Any]) -> np.ndarray:
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=np.float64).reshape(4, 4).T
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    rotation = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )
    transform = np.eye(4)
    transform[:3, :3] = rotation * node.get("scale", (1, 1, 1))
    transform[:3, 3] = node.get("translation", (0, 0, 0))
    return transform


def _buffer_view(
    document: dict[str, Any], binary: memoryview, index: int
) -> tuple[dict[str, Any], memoryview]:
    view = document["bufferViews"][index]
    start = view.get("byteOffset", 0)
    end = start + view["byteLength"]
    if view["buffer"] != 0 or not 0 <= start <= end <= len(binary):
        raise ValueError("The GLB buffer view must fit inside the embedded buffer.")
    return view, binary[start:end]


def _accessor(
    document: dict[str, Any], binary: memoryview, index: int, kind: str, name: str
) -> np.ndarray:
    accessor = document["accessors"][index]
    component = accessor["componentType"]
    if name == "TEXCOORD_0" and component != FLOAT:
        raise ValueError(
            "The GLB must use float UVs because normalised integer UVs are unsupported."
        )
    types = (
        {UNSIGNED_BYTE: "u1", UNSIGNED_SHORT: "<u2", UNSIGNED_INT: "<u4"}
        if name == "indices"
        else {FLOAT: "<f4"}
    )
    if (
        accessor["type"] != kind
        or component not in types
        or accessor.get("normalized")
        or "sparse" in accessor
    ):
        raise ValueError(f"The GLB accessor for {name} has an unsupported format.")
    dtype = np.dtype(types[component])
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[kind]
    view, buffer = _buffer_view(document, binary, accessor["bufferView"])
    offset, count = accessor.get("byteOffset", 0), accessor["count"]
    item = width * dtype.itemsize
    stride = view.get("byteStride", item)
    end = offset + ((count - 1) * stride + item if count else 0)
    if count < 0 or stride < item or not 0 <= offset <= end <= len(buffer):
        raise ValueError(f"The GLB accessor for {name} does not fit its buffer view.")
    return np.ndarray((count, width), dtype, buffer, offset, (stride, dtype.itemsize))


def _vertex_normals(positions: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Sum the oriented area of the faces at each vertex, as export.vertex_normals does."""
    a, b, c = (positions[triangles[:, corner]] for corner in range(3))
    area = np.cross(b - a, c - a)
    summed = np.zeros_like(positions)
    for corner in range(3):
        np.add.at(summed, triangles[:, corner], area)
    return summed


def _texture(
    document: dict[str, Any], binary: memoryview, info: dict[str, Any]
) -> tuple[Image.Image, bytes, str | None]:
    if info.get("texCoord", 0) != 0:
        raise ValueError("The GLB textures must use TEXCOORD_0.")
    texture = document["textures"][info["index"]]
    image = document["images"][texture["source"]]
    if "bufferView" not in image:
        raise ValueError("The GLB textures must be embedded in the binary buffer.")
    _, view = _buffer_view(document, binary, image["bufferView"])
    original = bytes(view)
    try:
        with Image.open(io.BytesIO(original)) as decoded:
            return decoded.convert("RGB"), original, decoded.format
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("The GLB contains a texture that Pillow cannot read.") from error
