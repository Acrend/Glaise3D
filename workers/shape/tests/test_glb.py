"""The GLB writer and reader, including layouts that the assembly worker can write."""

from __future__ import annotations

import hashlib
import io
import json
import struct

import numpy as np
import pytest
from PIL import Image

from glaise_shape import glb

# Odd lengths on purpose: the writer must pad them.
BASE_PNG = b"\x89PNG-base-colour!"  # 17 bytes
MATERIAL_PNG = b"\x89PNG-material"  # 13 bytes


def model(**changes) -> glb.Model:
    values = {
        "positions": np.array([[0, 0, 0], [1, 2, 3], [-1, 0.5, 2]], dtype=np.float64),
        "normals": np.array([[0, 0, 1]] * 3, dtype=np.float64),
        "uvs": np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float64),
        "triangles": np.array([[0, 1, 2], [2, 1, 0]], dtype=np.int64),
        "base_colour_png": BASE_PNG,
        "metallic_roughness_png": MATERIAL_PNG,
    }
    return glb.Model(**{**values, **changes})


def parse(data: bytes):
    """Return (document, binary chunk), checking the container on the way."""
    magic, version, length = struct.unpack_from("<III", data, 0)
    assert (magic, version) == (0x46546C67, 2) and data[:4] == b"glTF"
    assert length == len(data)
    json_length, json_type = struct.unpack_from("<II", data, 12)
    assert json_type == 0x4E4F534A and data[16:20] != b""
    assert json_length % 4 == 0
    text = data[20 : 20 + json_length]
    bin_start = 20 + json_length
    bin_length, bin_type = struct.unpack_from("<II", data, bin_start)
    assert bin_type == 0x004E4942 and bin_length % 4 == 0
    assert bin_start + 8 + bin_length == len(data)  # nothing after the last chunk
    return json.loads(text), data[bin_start + 8 :]


def view_bytes(document, binary, index):
    view = document["bufferViews"][index]
    return binary[view["byteOffset"] : view["byteOffset"] + view["byteLength"]]


def test_the_container_is_well_formed_and_aligned():
    document, binary = parse(glb.encode(model()))
    assert document["asset"] == {"version": "2.0", "generator": "Glaise3D"}
    assert document["buffers"] == [{"byteLength": len(binary)}]
    ends = []
    for view in document["bufferViews"]:
        assert view["buffer"] == 0 and view["byteOffset"] % 4 == 0
        ends.append(view["byteOffset"] + view["byteLength"])
        assert ends[-1] <= len(binary)
    starts = [v["byteOffset"] for v in document["bufferViews"]]
    assert starts == sorted(starts) and all(e <= s for e, s in zip(ends, starts[1:], strict=False))


def test_the_json_chunk_is_padded_with_spaces_and_still_parses():
    data = glb.encode(model(generator="x"))  # the length of the text depends on the generator
    for generator in ("", "ab", "abc", "abcd"):
        data = glb.encode(model(generator=generator))
        json_length = struct.unpack_from("<I", data, 12)[0]
        assert json_length % 4 == 0
        parse(data)


def test_accessors_have_the_right_counts_types_and_bounds():
    document, _ = parse(glb.encode(model()))
    position, normal, uv, index = document["accessors"]
    assert (position["componentType"], position["type"], position["count"]) == (5126, "VEC3", 3)
    assert position["min"] == [-1.0, 0.0, 0.0] and position["max"] == [1.0, 2.0, 3.0]
    assert (normal["componentType"], normal["type"], normal["count"]) == (5126, "VEC3", 3)
    assert (uv["componentType"], uv["type"], uv["count"]) == (5126, "VEC2", 3)
    assert (index["componentType"], index["type"], index["count"]) == (5125, "SCALAR", 6)
    views = document["bufferViews"]
    assert views[position["bufferView"]]["target"] == 34962
    assert views[index["bufferView"]]["target"] == 34963
    assert views[position["bufferView"]]["byteLength"] == 3 * 12
    assert views[uv["bufferView"]]["byteLength"] == 3 * 8
    assert views[index["bufferView"]]["byteLength"] == 6 * 4


def test_the_vertex_data_survives_the_round_trip():
    source = model()
    document, binary = parse(glb.encode(source))
    position, normal, uv, index = document["accessors"]
    read = lambda accessor, dtype, shape: np.frombuffer(  # noqa: E731
        view_bytes(document, binary, accessor["bufferView"]), dtype=dtype
    ).reshape(shape)
    assert np.array_equal(read(position, "<f4", (-1, 3)), source.positions.astype("<f4"))
    assert np.array_equal(read(normal, "<f4", (-1, 3)), source.normals.astype("<f4"))
    assert np.array_equal(read(uv, "<f4", (-1, 2)), source.uvs.astype("<f4"))
    assert np.array_equal(read(index, "<u4", (-1, 3)), source.triangles.astype("<u4"))


def test_indices_are_unsigned_32_bit_even_when_given_as_signed_or_narrow():
    for dtype in (np.int64, np.int32, np.uint16):
        triangles = np.array([[0, 1, 2]], dtype=dtype)
        document, binary = parse(glb.encode(model(triangles=triangles)))
        index = document["accessors"][3]
        assert index["componentType"] == 5125
        assert len(view_bytes(document, binary, index["bufferView"])) == 12
        assert np.frombuffer(view_bytes(document, binary, index["bufferView"]), "<u4").tolist() == [
            0,
            1,
            2,
        ]


def test_the_images_are_stored_unchanged_and_referenced_by_the_material():
    document, binary = parse(glb.encode(model()))
    first, second = document["images"]
    assert first["mimeType"] == second["mimeType"] == "image/png"
    assert view_bytes(document, binary, first["bufferView"]) == BASE_PNG
    assert view_bytes(document, binary, second["bufferView"]) == MATERIAL_PNG
    for image in (first, second):
        assert "target" not in document["bufferViews"][image["bufferView"]]
    material = document["materials"][0]["pbrMetallicRoughness"]
    textures = document["textures"]
    assert textures[material["baseColorTexture"]["index"]]["source"] == 0
    assert textures[material["metallicRoughnessTexture"]["index"]]["source"] == 1


def test_no_normal_texture_preserves_the_original_glb_bytes():
    baseline = "86467f1be4c75185c69a047a62f020529c2a4dc93eed0a649253a53bd8b347b2"
    assert hashlib.sha256(glb.encode(model(normal_png=None))).hexdigest() == baseline


def test_the_normal_texture_adds_one_image_and_retains_all_geometry_accessors():
    png = io.BytesIO()
    Image.new("RGB", (1, 1), (128, 128, 255)).save(png, "PNG")
    document, binary = parse(glb.encode(model(normal_png=png.getvalue())))
    original, _ = parse(glb.encode(model()))
    assert len(document["images"]) == len(document["textures"]) == 3
    texture = document["materials"][0]["normalTexture"]["index"]
    image = document["images"][document["textures"][texture]["source"]]
    assert image["mimeType"] == "image/png"
    data = view_bytes(document, binary, image["bufferView"])
    with Image.open(io.BytesIO(data)) as decoded:
        assert decoded.getpixel((0, 0)) == (128, 128, 255)
    assert document["accessors"] == original["accessors"]
    assert document["meshes"] == original["meshes"]
    assert document["bufferViews"][:-1] == original["bufferViews"]
    assert document["buffers"] == [{"byteLength": len(binary)}]


def test_double_sided_follows_the_model():
    assert parse(glb.encode(model()))[0]["materials"][0]["doubleSided"] is True
    assert parse(glb.encode(model(double_sided=False)))[0]["materials"][0]["doubleSided"] is False


def test_the_scene_points_to_one_mesh_with_all_its_attributes():
    document, _ = parse(glb.encode(model()))
    [primitive] = document["meshes"][0]["primitives"]
    assert primitive["attributes"] == {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}
    assert primitive["indices"] == 3 and primitive["material"] == 0
    assert document["scenes"][document["scene"]]["nodes"] == [0]
    assert document["nodes"][0]["mesh"] == 0


def test_an_empty_mesh_still_gives_a_readable_file():
    empty = model(
        positions=np.zeros((0, 3)),
        normals=np.zeros((0, 3)),
        uvs=np.zeros((0, 2)),
        triangles=np.zeros((0, 3), dtype=np.int64),
    )
    document, _ = parse(glb.encode(empty))
    assert document["accessors"][0]["count"] == 0
    assert document["accessors"][0]["min"] == [0.0, 0.0, 0.0]


PIXELS = np.array([[[255, 0, 12], [0, 128, 22]], [[64, 101, 220], [1, 200, 3]]], np.uint8)


def image_bytes(pixels, format="PNG"):
    output = io.BytesIO()
    Image.fromarray(pixels).save(
        output, format=format, **({"quality": 95} if format == "JPEG" else {})
    )
    return output.getvalue()


def textured_model(**changes):
    maps = {
        "base_colour_png": image_bytes(PIXELS),
        "metallic_roughness_png": image_bytes(PIXELS[::-1]),
        "normal_png": image_bytes(PIXELS[:, ::-1]),
    }
    return model(**{**maps, **changes})


def pack(document, binary):
    binary += b"\0" * (-len(binary) % 4)
    document["buffers"][0]["byteLength"] = len(binary)
    payload = json.dumps(document).encode()
    payload += b" " * (-len(payload) % 4)
    return (
        struct.pack(
            "<IIIII",
            glb.GLB_MAGIC,
            2,
            28 + len(payload) + len(binary),
            len(payload),
            glb.CHUNK_JSON,
        )
        + payload
        + struct.pack("<II", len(binary), glb.CHUNK_BINARY)
        + binary
    )


def test_decode_round_trip_with_all_maps():
    normals = np.array([[1, 2, 3], [0, 0, 1], [1, 4, 9]], np.float32)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    source = textured_model(normals=normals)
    decoded = glb.decode(glb.encode(source))
    for name in ("positions", "normals", "uvs", "triangles"):
        np.testing.assert_array_equal(getattr(decoded, name), getattr(source, name))
    assert decoded.positions.dtype == decoded.normals.dtype == decoded.uvs.dtype == np.float32
    assert decoded.triangles.dtype == np.int64
    np.testing.assert_array_equal(decoded.base_colour, PIXELS)
    np.testing.assert_array_equal(decoded.metallic_roughness, PIXELS[::-1])
    assert decoded.base_colour.dtype == decoded.metallic_roughness.dtype == np.uint8
    assert decoded.normal_png == source.normal_png
    assert decoded.double_sided is True


def test_decode_composes_a_parent_trs_with_a_mesh_matrix():
    source = textured_model(normals=np.tile([2**-0.5, 2**-0.5, 0], (3, 1)))
    document, binary = parse(glb.encode(source))
    child = np.diag([2, 3, 4, 1])
    child[:3, 3] = [1, 2, 3]
    document["nodes"] = [
        {"children": [1], "translation": [5, 6, 7], "rotation": [0, 0, 2**-0.5, 2**-0.5]},
        {"mesh": 0, "matrix": child.T.flatten().tolist()},
    ]
    decoded = glb.decode(pack(document, binary))
    x, y, z = source.positions.T
    np.testing.assert_allclose(decoded.positions, np.stack((3 - 3 * y, 7 + 2 * x, 10 + 4 * z), 1))
    direction = np.array([-2, 3, 0]) / np.sqrt(13)
    np.testing.assert_allclose(decoded.normals, np.tile(direction, (3, 1)), atol=1e-7)


def test_decode_reads_interleaved_attributes_at_their_offsets():
    source = textured_model()
    document, binary = parse(glb.encode(source))
    rows = np.column_stack((source.positions, source.normals, source.uvs)).astype("<f4")
    offset = len(binary)
    document["bufferViews"].append(
        {"buffer": 0, "byteOffset": offset, "byteStride": 32, "byteLength": rows.nbytes}
    )
    for accessor, offset in zip(document["accessors"], (0, 12, 24), strict=False):
        accessor.update(bufferView=len(document["bufferViews"]) - 1, byteOffset=offset)
    decoded = glb.decode(pack(document, binary + rows.tobytes()))
    np.testing.assert_array_equal(decoded.positions, source.positions)
    np.testing.assert_array_equal(decoded.normals, source.normals)
    np.testing.assert_array_equal(decoded.uvs, source.uvs)


@pytest.mark.parametrize(("component", "dtype"), [(5121, "u1"), (5123, "<u2")])
def test_decode_reads_small_unsigned_indices(component, dtype):
    source = textured_model()
    document, binary = parse(glb.encode(source))
    indices = source.triangles.astype(dtype).tobytes()
    accessor = document["accessors"][3]
    accessor.update(componentType=component, byteOffset=4)
    view = document["bufferViews"][accessor["bufferView"]]
    view.update(byteOffset=len(binary), byteLength=len(indices) + 4)
    decoded = glb.decode(pack(document, binary + b"\xff" * 4 + indices))
    np.testing.assert_array_equal(decoded.triangles, source.triangles)


def test_decode_computes_area_weighted_normals():
    source = textured_model(
        positions=np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0], [0, 0, 1]]),
        normals=np.zeros((4, 3)),
        uvs=np.zeros((4, 2)),
        triangles=np.array([[0, 1, 2], [0, 3, 1]]),
    )
    document, binary = parse(glb.encode(source))
    del document["meshes"][0]["primitives"][0]["attributes"]["NORMAL"]
    decoded = glb.decode(pack(document, binary))
    common = np.array([0, 1, 2]) / np.sqrt(5)
    np.testing.assert_allclose(decoded.normals, [common, common, [0, 0, 1], [0, 1, 0]])


def test_decode_uses_vertex_order_when_indices_are_absent():
    document, binary = parse(glb.encode(textured_model()))
    del document["meshes"][0]["primitives"][0]["indices"]
    decoded = glb.decode(pack(document, binary))
    np.testing.assert_array_equal(decoded.triangles, [[0, 1, 2]])


def test_decode_reads_jpeg_images_and_converts_a_jpeg_normal_map_to_png():
    jpeg = image_bytes(PIXELS, "JPEG")
    document, binary = parse(glb.encode(textured_model(base_colour_png=jpeg, normal_png=jpeg)))
    material = document["materials"][0]
    del material["pbrMetallicRoughness"]["metallicRoughnessTexture"]
    del material["doubleSided"]
    for index in (0, 2):
        document["images"][index]["mimeType"] = "image/jpeg"
    decoded = glb.decode(pack(document, binary))
    with Image.open(io.BytesIO(jpeg)) as original:
        np.testing.assert_array_equal(decoded.base_colour, np.asarray(original.convert("RGB")))
    with Image.open(io.BytesIO(decoded.normal_png)) as normal:
        assert normal.format == "PNG" and normal.mode == "RGB"
        np.testing.assert_array_equal(np.asarray(normal), decoded.base_colour)
    assert decoded.metallic_roughness is None
    assert decoded.double_sided is False


@pytest.mark.parametrize(
    ("invalid", "message"),
    [
        ("extra primitive", "exactly one mesh primitive"),
        ("no uv", "TEXCOORD_0"),
        ("no texture", "base colour texture"),
        ("lines", "triangle mode"),
        ("skin", "must not contain a skin"),
        ("integer uv", "normalised integer UVs are unsupported"),
    ],
)
def test_decode_rejects_unsupported_meshes(invalid, message):
    document, binary = parse(glb.encode(textured_model()))
    primitives = document["meshes"][0]["primitives"]
    if invalid == "extra primitive":
        primitives.append(primitives[0])
    elif invalid == "no uv":
        del primitives[0]["attributes"]["TEXCOORD_0"]
    elif invalid == "no texture":
        del document["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]
    elif invalid == "lines":
        primitives[0]["mode"] = 1
    elif invalid == "skin":
        document["nodes"][0]["skin"] = 0
    else:
        document["accessors"][2].update(componentType=5123, normalized=True)
    with pytest.raises(ValueError, match=message):
        glb.decode(pack(document, binary))


@pytest.mark.parametrize("invalid", ["primitive", "material"])
def test_decode_rejects_a_document_whose_parts_are_not_objects(invalid):
    document, binary = parse(glb.encode(textured_model()))
    if invalid == "primitive":
        document["meshes"][0]["primitives"] = ["ab"]
    else:
        document["materials"] = ["x"]
    with pytest.raises(ValueError, match="invalid geometry or material references"):
        glb.decode(pack(document, binary))
