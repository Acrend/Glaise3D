//! A minimal binary glTF 2.0 (`.glb`) writer, by hand, for triangle meshes.
//!
//! Layout of the file, all integers little-endian and every part 4-byte aligned:
//!
//! ```text
//! header   12 bytes   magic "glTF", version 2, total length of the file
//! chunk 0   8 + n     length n, type "JSON", the glTF document padded with spaces to 4 bytes
//! chunk 1   8 + m     length m, type "BIN\0", the buffer padded with zeros to 4 bytes
//! ```
//!
//! The buffer holds three blocks one after the other: positions (3 x f32 per vertex), normals
//! (3 x f32 per vertex) and triangle indices (u32). All three have a size that is a multiple of
//! 4, so the blocks need no padding between them and the buffer view offsets stay aligned.

use serde_json::json;

const MAGIC: u32 = 0x4654_6C67; // "glTF"
const VERSION: u32 = 2;
const CHUNK_JSON: u32 = 0x4E4F_534A; // "JSON"
const CHUNK_BIN: u32 = 0x004E_4942; // "BIN\0"

// glTF numeric codes.
const FLOAT: u32 = 5126;
const UNSIGNED_INT: u32 = 5125;
const ARRAY_BUFFER: u32 = 34962;
const ELEMENT_ARRAY_BUFFER: u32 = 34963;

/// Triangles with one normal per vertex. `indices` is a multiple of three long.
#[derive(Debug, Clone, Default)]
pub struct Mesh {
    pub positions: Vec<[f32; 3]>,
    pub normals: Vec<[f32; 3]>,
    pub indices: Vec<u32>,
}

/// Encode `mesh` as a GLB with one node, one mesh and one plain material of colour `base_color`.
pub fn encode(mesh: &Mesh, base_color: [f32; 4]) -> Vec<u8> {
    encode_scene(&[(mesh, base_color, None)])
}

/// Encode static meshes, each with its own colour and optional node name.
pub(crate) fn encode_scene(meshes: &[(&Mesh, [f32; 4], Option<&str>)]) -> Vec<u8> {
    let mut bin = Vec::new();
    let mut nodes = Vec::new();
    let mut gltf_meshes = Vec::new();
    let mut materials = Vec::new();
    let mut accessors = Vec::new();
    let mut views = Vec::new();
    for (index, (mesh, colour, name)) in meshes.iter().enumerate() {
        let mut node = json!({ "mesh": index });
        if let Some(name) = name {
            node["name"] = json!(name);
        }
        nodes.push(node);
        let first = accessors.len();
        gltf_meshes.push(json!({
            "primitives": [{
                "attributes": { "POSITION": first, "NORMAL": first + 1 },
                "indices": first + 2, "material": index, "mode": 4
            }]
        }));
        materials.push(json!({
            "pbrMetallicRoughness": {
                "baseColorFactor": colour, "metallicFactor": 0.0, "roughnessFactor": 0.8
            }
        }));

        let offset = bin.len();
        for v in mesh.positions.iter().chain(&mesh.normals).flatten() {
            bin.extend_from_slice(&v.to_le_bytes());
        }
        for i in &mesh.indices {
            bin.extend_from_slice(&i.to_le_bytes());
        }
        let vertex_bytes = mesh.positions.len() * 12;
        let index_bytes = mesh.indices.len() * 4;
        views.extend([
            json!({ "buffer": 0, "byteOffset": offset, "byteLength": vertex_bytes, "target": ARRAY_BUFFER }),
            json!({ "buffer": 0, "byteOffset": offset + vertex_bytes, "byteLength": vertex_bytes, "target": ARRAY_BUFFER }),
            json!({ "buffer": 0, "byteOffset": offset + 2 * vertex_bytes, "byteLength": index_bytes, "target": ELEMENT_ARRAY_BUFFER }),
        ]);
        let (min, max) = bounds(&mesh.positions);
        accessors.extend([
            json!({
                "bufferView": first, "componentType": FLOAT, "count": mesh.positions.len(),
                "type": "VEC3", "min": min, "max": max
            }),
            json!({ "bufferView": first + 1, "componentType": FLOAT, "count": mesh.normals.len(), "type": "VEC3" }),
            json!({ "bufferView": first + 2, "componentType": UNSIGNED_INT, "count": mesh.indices.len(), "type": "SCALAR" }),
        ]);
    }
    let document = json!({
        "asset": { "version": "2.0", "generator": "glaise-mock-worker" },
        "scene": 0,
        "scenes": [{ "nodes": (0..nodes.len()).collect::<Vec<_>>() }],
        "nodes": nodes, "meshes": gltf_meshes, "materials": materials,
        "accessors": accessors, "bufferViews": views, "buffers": [{ "byteLength": bin.len() }]
    });
    // Serialising a `json!` value cannot fail: its keys are strings and its numbers are finite.
    let mut json_bytes = serde_json::to_vec(&document).unwrap_or_default();

    pad(&mut json_bytes, b' ');
    pad(&mut bin, 0);

    let total = 12 + 8 + json_bytes.len() + 8 + bin.len();
    let mut out = Vec::with_capacity(total);
    for word in [MAGIC, VERSION, total as u32] {
        out.extend_from_slice(&word.to_le_bytes());
    }
    for (kind, chunk) in [(CHUNK_JSON, &json_bytes), (CHUNK_BIN, &bin)] {
        out.extend_from_slice(&(chunk.len() as u32).to_le_bytes());
        out.extend_from_slice(&kind.to_le_bytes());
        out.extend_from_slice(chunk);
    }
    out
}

fn pad(bytes: &mut Vec<u8>, with: u8) {
    while !bytes.len().is_multiple_of(4) {
        bytes.push(with);
    }
}

/// Per-axis minimum and maximum, which glTF requires on the position accessor.
pub(crate) fn bounds(positions: &[[f32; 3]]) -> ([f32; 3], [f32; 3]) {
    let mut min = [f32::MAX; 3];
    let mut max = [f32::MIN; 3];
    for p in positions {
        for axis in 0..3 {
            min[axis] = min[axis].min(p[axis]);
            max[axis] = max[axis].max(p[axis]);
        }
    }
    (min, max)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn triangle() -> Mesh {
        Mesh {
            positions: vec![[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
            normals: vec![[0.0, 0.0, 1.0]; 3],
            indices: vec![0, 1, 2],
        }
    }

    fn u32_at(bytes: &[u8], at: usize) -> u32 {
        u32::from_le_bytes(bytes[at..at + 4].try_into().expect("four bytes"))
    }

    #[test]
    fn header_and_chunks_are_consistent() {
        let glb = encode(&triangle(), [1.0, 0.5, 0.0, 1.0]);
        assert_eq!(&glb[0..4], b"glTF");
        assert_eq!(u32_at(&glb, 4), 2);
        assert_eq!(u32_at(&glb, 8) as usize, glb.len());

        let json_len = u32_at(&glb, 12) as usize;
        assert_eq!(json_len % 4, 0);
        assert_eq!(&glb[16..20], b"JSON");
        let bin_at = 20 + json_len;
        let bin_len = u32_at(&glb, bin_at) as usize;
        assert_eq!(bin_len % 4, 0);
        assert_eq!(&glb[bin_at + 4..bin_at + 8], b"BIN\0");
        assert_eq!(bin_at + 8 + bin_len, glb.len());
        assert_eq!(bin_len, 3 * 12 + 3 * 12 + 3 * 4);
    }

    #[test]
    fn position_bounds_are_exact() {
        let (min, max) = bounds(&triangle().positions);
        assert_eq!(min, [0.0, 0.0, 0.0]);
        assert_eq!(max, [1.0, 2.0, 0.0]);
    }
}
