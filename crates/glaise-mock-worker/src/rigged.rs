//! A rigged binary glTF 2.0 (`.glb`) writer, by hand, for one triangle mesh.
//!
//! The worker fakes a result: it gives the mesh a simulated skeleton of `BONE_COUNT` bones up the
//! Y axis and a simulated animation clip that rocks every bone but the root from side to side, then
//! writes both as a GLB that three.js's `GLTFLoader` loads without error.
//!
//! Layout of the file, all integers little-endian and every part 4-byte aligned:
//!
//! ```text
//! header   12 bytes   magic "glTF", version 2, total length of the file
//! chunk 0   8 + n     length n, type "JSON", the glTF document padded with spaces to 4 bytes
//! chunk 1   8 + m     length m, type "BIN\0", the buffer padded with zeros to 4 bytes
//! ```
//!
//! The buffer holds one block per accessor, each padded to a multiple of 4 bytes so that every
//! offset stays aligned: positions (3 x f32), normals (3 x f32), indices (u32), JOINTS_0 (4 x u16),
//! WEIGHTS_0 (4 x f32), the inverse bind matrices (one 4 x 4 f32 matrix per bone, column-major) and,
//! when there is a clip, the times (f32) followed by the rotations of each bone (4 x f32 per key).
//! Accessors keep that order, so accessors 0, 1 and 2 are exactly those of `glb::encode`.

use std::io;
use std::path::Path;

use serde_json::{Value, json};

use crate::glb::Mesh;

const MAGIC: u32 = 0x4654_6C67; // "glTF"
const VERSION: u32 = 2;
const CHUNK_JSON: u32 = 0x4E4F_534A; // "JSON"
const CHUNK_BIN: u32 = 0x004E_4942; // "BIN\0"

// glTF numeric codes.
const FLOAT: u32 = 5126;
const UNSIGNED_INT: u32 = 5125;
const UNSIGNED_SHORT: u32 = 5123;
const ARRAY_BUFFER: u32 = 34962;
const ELEMENT_ARRAY_BUFFER: u32 = 34963;

/// One bone: its name, its parent (an index into the same list; `None` for the root) and where
/// its joint is at rest, in the space of the mesh.
#[derive(Debug, Clone)]
pub struct Bone {
    pub name: String,
    pub parent: Option<usize>,
    pub head: [f32; 3],
}

/// A skeleton and, for each vertex of the mesh, the four bones that move it and their weights.
#[derive(Debug, Clone)]
pub struct Rig {
    pub bones: Vec<Bone>,
    pub joints: Vec<[u16; 4]>,
    pub weights: Vec<[f32; 4]>,
}

/// Key frames: `rotations[bone][key]` is the local rotation of a bone at `times[key]` (seconds),
/// a unit quaternion written x, y, z, w.
#[derive(Debug, Clone)]
pub struct Clip {
    pub name: String,
    pub times: Vec<f32>,
    pub rotations: Vec<Vec<[f32; 4]>>,
}

pub const BONE_COUNT: usize = 5;

/// Reads the mesh and the base colour of a GLB file: see [`decode`].
pub fn read(path: &Path) -> io::Result<(Mesh, [f32; 4])> {
    decode(&std::fs::read(path)?).map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error))
}

/// Reads back the mesh and the base colour of a GLB written by `glb::encode` or by `encode`.
pub fn decode(glb: &[u8]) -> Result<(Mesh, [f32; 4]), String> {
    let (document, bin) = read_chunks(glb)?;
    // Both encoders write the positions, the normals and the indices as accessors 0, 1 and 2.
    let accessor = |index: usize| &document["accessors"][index];
    let positions = accessor_vec3(&document, &bin, accessor(0))?;
    let normals = accessor_vec3(&document, &bin, accessor(1))?;
    let indices = accessor_u32(&document, &bin, accessor(2))?;
    let color = document["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"]
        .as_array()
        .ok_or("no base colour")?
        .clone();
    if color.len() != 4 {
        return Err("base colour is not four numbers".into());
    }
    let mut base_color = [0.0f32; 4];
    for (slot, value) in base_color.iter_mut().zip(color) {
        *slot = value.as_f64().unwrap_or(0.0) as f32;
    }
    Ok((Mesh { positions, normals, indices }, base_color))
}

/// A chain of `BONE_COUNT` bones up the Y axis of the mesh.
pub fn rig_for(mesh: &Mesh) -> Rig {
    let (min, max) =
        if mesh.positions.is_empty() { ([0.0; 3], [0.0; 3]) } else { bounds(&mesh.positions) };
    let (low, high) = (min[1], max[1]);
    let (cx, cz) = ((min[0] + max[0]) / 2.0, (min[2] + max[2]) / 2.0);

    let mut bones = Vec::with_capacity(BONE_COUNT);
    for i in 0..BONE_COUNT {
        let t = i as f32 / BONE_COUNT as f32;
        bones.push(Bone {
            name: format!("bone_{i}"),
            parent: i.checked_sub(1),
            head: [cx, low + (high - low) * t, cz],
        });
    }

    let span = high - low;
    let mut joints = Vec::with_capacity(mesh.positions.len());
    let mut weights = Vec::with_capacity(mesh.positions.len());
    for p in &mesh.positions {
        // A flat mesh has no height to follow: every vertex hangs on the root bone.
        let t = if span > 0.0 {
            ((p[1] - low) / span * BONE_COUNT as f32 - 0.5).clamp(0.0, BONE_COUNT as f32 - 1.0)
        } else {
            0.0
        };
        let lower = t.floor() as usize;
        let upper = (lower + 1).min(BONE_COUNT - 1);
        let blend = if lower == upper { 0.0 } else { t - t.floor() };
        joints.push([lower as u16, upper as u16, 0, 0]);
        weights.push([1.0 - blend, blend, 0.0, 0.0]);
    }
    Rig { bones, joints, weights }
}

/// A clip of `seconds` seconds in which every bone but the root rocks from side to side.
pub fn sway(rig: &Rig, seconds: f32, seed: u64) -> Clip {
    const KEYS: usize = 9;
    const AMPLITUDE: f32 = 0.12; // radians, the widest tilt of a bone
    let times: Vec<f32> = (0..KEYS).map(|k| seconds * k as f32 / (KEYS - 1) as f32).collect();
    let phase_of = |i: usize| i as f32 * 0.6 + (seed % 7) as f32 * 0.3;

    let mut rotations = Vec::with_capacity(rig.bones.len());
    for (i, _) in rig.bones.iter().enumerate() {
        let mut keys = Vec::with_capacity(KEYS);
        for k in 0..KEYS {
            // The root keeps the identity; the others rock around Z, one swing over the clip.
            // The last key is computed as the first, so that the clip loops without a jump.
            let turn = (k % (KEYS - 1)) as f32 / (KEYS - 1) as f32;
            let angle = if i == 0 {
                0.0
            } else {
                AMPLITUDE * f32::sin(std::f32::consts::TAU * turn + phase_of(i))
            };
            keys.push([0.0, 0.0, f32::sin(angle / 2.0), f32::cos(angle / 2.0)]);
        }
        rotations.push(keys);
    }
    Clip { name: "sway".into(), times, rotations }
}

/// Encode the mesh with its rig, and with one animation when `clip` is given.
pub fn encode(mesh: &Mesh, base_color: [f32; 4], rig: &Rig, clip: Option<&Clip>) -> Vec<u8> {
    let mut bin = Vec::new();
    let mut views = Vec::new();
    let mut accessors = Vec::new();

    // Positions and normals, accessors 0 and 1 as in `glb::encode`.
    let position_view =
        push_floats(&mut bin, &mut views, mesh.positions.as_flattened(), Some(ARRAY_BUFFER));
    let normal_view =
        push_floats(&mut bin, &mut views, mesh.normals.as_flattened(), Some(ARRAY_BUFFER));
    let (pos_min, pos_max) = bounds(&mesh.positions);
    accessors.push(json!({
        "bufferView": position_view, "componentType": FLOAT, "count": mesh.positions.len(),
        "type": "VEC3", "min": pos_min, "max": pos_max
    }));
    accessors.push(json!({
        "bufferView": normal_view, "componentType": FLOAT, "count": mesh.normals.len(),
        "type": "VEC3"
    }));

    // Indices, accessor 2 as in `glb::encode`.
    let index_view = push_indices(&mut bin, &mut views, &mesh.indices);
    accessors.push(json!({
        "bufferView": index_view, "componentType": UNSIGNED_INT, "count": mesh.indices.len(),
        "type": "SCALAR"
    }));

    // Skinning attributes: four bones per vertex and their weights.
    let joints_view = push_joints(&mut bin, &mut views, &rig.joints);
    let weights_view =
        push_floats(&mut bin, &mut views, rig.weights.as_flattened(), Some(ARRAY_BUFFER));
    accessors.push(json!({
        "bufferView": joints_view, "componentType": UNSIGNED_SHORT, "count": mesh.positions.len(),
        "type": "VEC4"
    }));
    accessors.push(json!({
        "bufferView": weights_view, "componentType": FLOAT, "count": mesh.positions.len(),
        "type": "VEC4"
    }));

    // Inverse bind matrices: the translation by minus the head of each bone, column-major.
    let bind_view = push_floats(&mut bin, &mut views, &inverse_bind_matrices(&rig.bones), None);
    let bind_accessor = accessors.len();
    accessors.push(json!({
        "bufferView": bind_view, "componentType": FLOAT, "count": rig.bones.len(), "type": "MAT4"
    }));

    // Animation data: the shared times, then the rotations of each bone.
    let (time_accessor, rotation_accessors) = match clip {
        None => (None, Vec::new()),
        Some(clip) => {
            let times_view = push_floats(&mut bin, &mut views, &clip.times, None);
            let (min, max) = scalar_bounds(&clip.times);
            accessors.push(json!({
                "bufferView": times_view, "componentType": FLOAT, "count": clip.times.len(),
                "type": "SCALAR", "min": min, "max": max
            }));
            let times_accessor = accessors.len() - 1;
            let mut out = Vec::with_capacity(clip.rotations.len());
            for keys in &clip.rotations {
                let view = push_floats(&mut bin, &mut views, keys.as_flattened(), None);
                accessors.push(json!({
                    "bufferView": view, "componentType": FLOAT, "count": keys.len(), "type": "VEC4"
                }));
                out.push(accessors.len() - 1);
            }
            (Some(times_accessor), out)
        }
    };

    let nodes = build_nodes(rig);
    let scene = json!({ "nodes": [0, 1] });
    let skin = json!({
        "joints": (1..=rig.bones.len()).collect::<Vec<_>>(),
        "skeleton": 1,
        "inverseBindMatrices": bind_accessor
    });
    let animations = clip.map(|clip| {
        vec![json!({
            "name": clip.name,
            "samplers": rotation_accessors.iter().map(|output| json!({
                "input": time_accessor, "output": output, "interpolation": "LINEAR"
            })).collect::<Vec<_>>(),
            "channels": rotation_accessors.iter().enumerate().map(|(i, _)| json!({
                "sampler": i, "target": { "node": 1 + i, "path": "rotation" }
            })).collect::<Vec<_>>()
        })]
    });

    let mut document = json!({
        "asset": { "version": "2.0", "generator": "glaise-mock-worker" },
        "scene": 0,
        "scenes": [scene],
        "nodes": nodes,
        "skins": [skin],
        "meshes": [{
            "primitives": [{
                "attributes": {
                    "POSITION": 0, "NORMAL": 1, "JOINTS_0": 3, "WEIGHTS_0": 4
                },
                "indices": 2,
                "material": 0,
                "mode": 4
            }]
        }],
        "materials": [{
            "pbrMetallicRoughness": {
                "baseColorFactor": base_color,
                "metallicFactor": 0.0,
                "roughnessFactor": 0.8
            }
        }],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{ "byteLength": bin.len() }]
    });
    if let Some(animations) = animations {
        document["animations"] = json!(animations);
    }
    write_glb(document, &mut bin)
}

/// Split a GLB into its JSON document and its BIN buffer, checking the header on the way.
fn read_chunks(glb: &[u8]) -> Result<(Value, Vec<u8>), String> {
    // The file header (12 bytes) and the header of the JSON chunk (8 bytes).
    if glb.len() < 20 {
        return Err("file is too short for a glTF header".into());
    }
    let word =
        |at: usize| -> u32 { u32::from_le_bytes(glb[at..at + 4].try_into().unwrap_or([0; 4])) };
    if word(0) != MAGIC {
        return Err("not a glTF file".into());
    }
    if word(4) != VERSION {
        return Err("only glTF version 2 is supported".into());
    }
    if word(8) as usize != glb.len() {
        return Err("the header length does not match the file".into());
    }
    if word(12) as usize + 8 > glb.len() || &glb[16..20] != b"JSON" {
        return Err("no JSON chunk".into());
    }
    let json_len = word(12) as usize;
    let json_at = 20;
    let bin_at = json_at + json_len;
    if bin_at + 8 > glb.len() || &glb[bin_at + 4..bin_at + 8] != b"BIN\0" {
        return Err("no BIN chunk".into());
    }
    let bin_len = word(bin_at) as usize;
    if bin_at + 8 + bin_len > glb.len() {
        return Err("the BIN chunk is truncated".into());
    }
    let document: Value = serde_json::from_slice(&glb[json_at..bin_at])
        .map_err(|_| "the JSON chunk is not valid JSON".to_string())?;
    Ok((document, glb[bin_at + 8..bin_at + 8 + bin_len].to_vec()))
}

/// The bytes of an accessor, found through its buffer view.
fn accessor_bytes<'a>(
    document: &Value,
    bin: &'a [u8],
    accessor: &Value,
) -> Result<&'a [u8], String> {
    let view = accessor["bufferView"].as_u64().ok_or("accessor has no bufferView")? as usize;
    let view = document["bufferViews"].get(view).ok_or("bufferView index out of range")?;
    let offset = view["byteOffset"].as_u64().unwrap_or(0) as usize;
    let length = view["byteLength"].as_u64().ok_or("bufferView has no byteLength")? as usize;
    let end = offset.checked_add(length).ok_or("bufferView overflows")?;
    if end > bin.len() {
        return Err("bufferView lies outside the buffer".into());
    }
    Ok(&bin[offset..end])
}

/// Read the elements of a VEC3 float accessor.
fn accessor_vec3(document: &Value, bin: &[u8], accessor: &Value) -> Result<Vec<[f32; 3]>, String> {
    let count = accessor["count"].as_u64().ok_or("accessor has no count")? as usize;
    let bytes = accessor_bytes(document, bin, accessor)?;
    if bytes.len() / 12 < count {
        return Err("accessor is longer than its buffer view".into());
    }
    let float = |at: usize| f32::from_le_bytes(bytes[at..at + 4].try_into().unwrap_or([0; 4]));
    Ok((0..count).map(|element| [0, 4, 8].map(|slot| float(element * 12 + slot))).collect())
}

/// Read the unsigned int elements of a SCALAR accessor.
fn accessor_u32(document: &Value, bin: &[u8], accessor: &Value) -> Result<Vec<u32>, String> {
    let count = accessor["count"].as_u64().ok_or("accessor has no count")? as usize;
    let bytes = accessor_bytes(document, bin, accessor)?;
    if bytes.len() / 4 < count {
        return Err("accessor is longer than its buffer view".into());
    }
    let mut out = Vec::with_capacity(count);
    for element in 0..count {
        let at = element * 4;
        out.push(u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap_or([0; 4])));
    }
    Ok(out)
}

/// Append `indices` to the buffer and describe them as one SCALAR unsigned int buffer view.
fn push_indices(bin: &mut Vec<u8>, views: &mut Vec<Value>, indices: &[u32]) -> usize {
    let offset = bin.len();
    for i in indices {
        bin.extend_from_slice(&i.to_le_bytes());
    }
    push_view(views, bin, offset, indices.len() * 4, Some(ELEMENT_ARRAY_BUFFER))
}

/// Append `joints` to the buffer and describe them as one VEC4 unsigned short buffer view.
fn push_joints(bin: &mut Vec<u8>, views: &mut Vec<Value>, joints: &[[u16; 4]]) -> usize {
    let offset = bin.len();
    for j in joints {
        for bone in j {
            bin.extend_from_slice(&bone.to_le_bytes());
        }
    }
    push_view(views, bin, offset, joints.len() * 8, Some(ARRAY_BUFFER))
}

/// Append a block of floats to the buffer and describe it as one buffer view.
fn push_floats(
    bin: &mut Vec<u8>,
    views: &mut Vec<Value>,
    values: &[f32],
    target: Option<u32>,
) -> usize {
    let offset = bin.len();
    for value in values {
        bin.extend_from_slice(&value.to_le_bytes());
    }
    push_view(views, bin, offset, values.len() * 4, target)
}

/// The inverse bind matrix of every bone, column-major: the translation by minus its head.
fn inverse_bind_matrices(bones: &[Bone]) -> Vec<f32> {
    let matrix = |bone: &Bone| {
        let [hx, hy, hz] = bone.head;
        [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, -hx, -hy, -hz, 1.0]
    };
    bones.iter().flat_map(matrix).collect()
}

/// Describe a freshly appended block, padding the buffer so that the next offset stays aligned.
fn push_view(
    views: &mut Vec<Value>,
    bin: &mut Vec<u8>,
    offset: usize,
    length: usize,
    target: Option<u32>,
) -> usize {
    pad(bin, 0);
    let mut view = json!({
        "buffer": 0, "byteOffset": offset, "byteLength": length
    });
    if let Some(target) = target {
        view["target"] = json!(target);
    }
    views.push(view);
    views.len() - 1
}

/// Node 0 carries the mesh and the skin; node `1 + i` is bone `i`, translated by the distance to
/// its parent's head, and lists the nodes of its child bones.
fn build_nodes(rig: &Rig) -> Vec<Value> {
    // The children of a bone, as nodes: node 0 is the mesh, so bone `i` is node `1 + i`.
    let mut children: Vec<Vec<usize>> = vec![Vec::new(); rig.bones.len()];
    for (i, bone) in rig.bones.iter().enumerate() {
        if let Some(parent) = bone.parent.filter(|p| *p < children.len()) {
            children[parent].push(1 + i);
        }
    }
    let mut nodes = vec![json!({ "mesh": 0, "skin": 0 })];
    for (i, bone) in rig.bones.iter().enumerate() {
        let head = bone.head;
        let parent_head = bone.parent.and_then(|p| rig.bones.get(p)).map(|p| p.head);
        let translation = match parent_head {
            Some(ph) => [head[0] - ph[0], head[1] - ph[1], head[2] - ph[2]],
            None => head,
        };
        let mut node = json!({ "name": bone.name, "translation": translation });
        if !children[i].is_empty() {
            node["children"] = json!(children[i]);
        }
        nodes.push(node);
    }
    nodes
}

/// Write the header and the two chunks, as `glb::encode` does.
fn write_glb(document: Value, bin: &mut Vec<u8>) -> Vec<u8> {
    // Serialising a `json!` value cannot fail: its keys are strings and its numbers are finite.
    let mut json_bytes = serde_json::to_vec(&document).unwrap_or_default();
    pad(&mut json_bytes, b' ');
    pad(bin, 0);

    let total = 12 + 8 + json_bytes.len() + 8 + bin.len();
    let mut out = Vec::with_capacity(total);
    for word in [MAGIC, VERSION, total as u32] {
        out.extend_from_slice(&word.to_le_bytes());
    }
    for (kind, chunk) in [(CHUNK_JSON, &json_bytes), (CHUNK_BIN, bin)] {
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
fn bounds(positions: &[[f32; 3]]) -> ([f32; 3], [f32; 3]) {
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

/// Minimum and maximum of a run of times, which glTF requires on the input of a sampler.
fn scalar_bounds(times: &[f32]) -> (Vec<f32>, Vec<f32>) {
    let mut min = f32::MAX;
    let mut max = f32::MIN;
    for t in times {
        min = min.min(*t);
        max = max.max(*t);
    }
    (vec![min], vec![max])
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A square column of 8 vertices and 12 triangles between y = 0 and y = 2.
    fn column() -> Mesh {
        let ring = |y: f32| vec![[-1.0, y, -1.0], [1.0, y, -1.0], [1.0, y, 1.0], [-1.0, y, 1.0]];
        let mut positions = ring(0.0);
        positions.extend(ring(2.0));
        let mut indices = Vec::new();
        for side in 0..4 {
            let next = (side + 1) % 4;
            // Two triangles per side of the column, wound outwards.
            indices.extend([side as u32, next as u32, 4 + next as u32]);
            indices.extend([side as u32, 4 + next as u32, 4 + side as u32]);
            // The cap and the floor.
            indices.extend([next as u32, side as u32, 4 + side as u32]);
            indices.extend([4 + side as u32, 4 + next as u32, next as u32]);
        }
        Mesh { positions, normals: vec![[0.0, 1.0, 0.0]; 8], indices }
    }

    fn u32_at(bytes: &[u8], at: usize) -> u32 {
        u32::from_le_bytes(bytes[at..at + 4].try_into().expect("four bytes"))
    }

    fn split(glb: &[u8]) -> (Value, Vec<u8>) {
        read_chunks(glb).expect("a well formed file")
    }

    #[test]
    fn decode_reads_back_a_plain_file() {
        let mesh = column();
        let color = [0.25f32, 0.5, 0.75, 1.0];
        let (back, base) = decode(&crate::glb::encode(&mesh, color)).expect("decodes");
        assert_eq!(back.positions, mesh.positions);
        assert_eq!(back.normals, mesh.normals);
        assert_eq!(back.indices, mesh.indices);
        for (got, want) in base.iter().zip(color) {
            assert!((got - want).abs() < 1e-6);
        }
    }

    #[test]
    fn decode_reads_back_a_rigged_file() {
        let mesh = column();
        let rig = rig_for(&mesh);
        let color = [1.0, 0.5, 0.0, 1.0];
        for clip in [None, Some(sway(&rig, 2.0, 3))] {
            let (back, base) = decode(&encode(&mesh, color, &rig, clip.as_ref())).expect("decodes");
            assert_eq!(back.positions, mesh.positions);
            assert_eq!(back.normals, mesh.normals);
            assert_eq!(back.indices, mesh.indices);
            for (got, want) in base.iter().zip(color) {
                assert!((got - want).abs() < 1e-6);
            }
        }
    }

    #[test]
    fn decode_refuses_broken_files() {
        let good = encode(&column(), [1.0, 1.0, 1.0, 1.0], &rig_for(&column()), None);
        assert!(decode(&good[..good.len() - 8]).is_err());
        let mut wrong_magic = good.clone();
        wrong_magic[0] = b'X';
        assert!(decode(&wrong_magic).is_err());
        assert!(decode(&[]).is_err());
    }

    #[test]
    fn rig_is_a_chain_up_the_mesh() {
        let mesh = column();
        let rig = rig_for(&mesh);
        assert_eq!(rig.bones.len(), BONE_COUNT);
        assert_eq!(rig.bones[0].parent, None);
        for i in 1..BONE_COUNT {
            assert_eq!(rig.bones[i].parent, Some(i - 1));
            assert!(rig.bones[i].head[1] > rig.bones[i - 1].head[1]);
        }
        assert_eq!(rig.joints.len(), mesh.positions.len());
        assert_eq!(rig.weights.len(), mesh.positions.len());
        for (joints, weights) in rig.joints.iter().zip(&rig.weights) {
            let sum: f32 = weights.iter().sum();
            assert!((sum - 1.0).abs() < 1e-6);
            for joint in joints {
                assert!((*joint as usize) < BONE_COUNT);
            }
        }
        // The lowest vertices hang on the root alone, the highest on the last bone alone.
        let lowest = mesh
            .positions
            .iter()
            .enumerate()
            .filter(|(_, p)| p[1] <= 0.0)
            .map(|(i, _)| i)
            .collect::<Vec<_>>();
        let highest = mesh
            .positions
            .iter()
            .enumerate()
            .filter(|(_, p)| p[1] >= 2.0)
            .map(|(i, _)| i)
            .collect::<Vec<_>>();
        assert!(!lowest.is_empty() && !highest.is_empty());
        for i in lowest {
            assert_eq!(rig.joints[i][0], 0);
            assert!((rig.weights[i][0] - 1.0).abs() < 1e-6);
        }
        for i in highest {
            assert_eq!(rig.joints[i][0], BONE_COUNT as u16 - 1);
            assert!((rig.weights[i][0] - 1.0).abs() < 1e-6);
        }
    }

    #[test]
    fn a_flat_mesh_hangs_on_the_root() {
        let mesh = Mesh {
            positions: vec![[0.0, 1.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 1.0]],
            normals: vec![[0.0, 1.0, 0.0]; 3],
            indices: vec![0, 1, 2],
        };
        let rig = rig_for(&mesh);
        for (joints, weights) in rig.joints.iter().zip(&rig.weights) {
            assert!(weights.iter().all(|w| w.is_finite()));
            assert_eq!(joints[0], 0);
            assert!((weights[0] - 1.0).abs() < 1e-6);
        }
    }

    #[test]
    fn sway_loops_and_rocks_only_the_children() {
        let rig = rig_for(&column());
        let clip = sway(&rig, 2.0, 11);
        assert_eq!(clip.name, "sway");
        assert_eq!(clip.times.len(), 9);
        assert_eq!(clip.times[0], 0.0);
        assert!((clip.times[8] - 2.0).abs() < 1e-6);
        assert_eq!(clip.rotations.len(), BONE_COUNT);
        for keys in &clip.rotations {
            assert_eq!(keys.len(), 9);
            for q in keys {
                let length = (q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]).sqrt();
                assert!((length - 1.0).abs() < 1e-6);
            }
            // The loop closes within rounding: the sine of the two ends differs only in the last bits.
            for (first, last) in keys[0].iter().zip(&keys[8]) {
                assert!((first - last).abs() < 1e-6);
            }
        }
        for q in &clip.rotations[0] {
            assert_eq!(*q, [0.0, 0.0, 0.0, 1.0]);
        }
        let other = sway(&rig, 2.0, 12);
        assert_ne!(clip.rotations[1], other.rotations[1]);
    }

    #[test]
    fn encode_without_a_clip_has_no_animation() {
        let mesh = column();
        let rig = rig_for(&mesh);
        let glb = encode(&mesh, [1.0, 0.5, 0.0, 1.0], &rig, None);
        assert_eq!(&glb[0..4], b"glTF");
        assert_eq!(u32_at(&glb, 4), 2);
        assert_eq!(u32_at(&glb, 8) as usize, glb.len());

        let json_len = u32_at(&glb, 12) as usize;
        assert!(json_len.is_multiple_of(4));
        assert_eq!(&glb[16..20], b"JSON");
        let bin_at = 20 + json_len;
        let bin_len = u32_at(&glb, bin_at) as usize;
        assert!(bin_len.is_multiple_of(4));
        assert_eq!(&glb[bin_at + 4..bin_at + 8], b"BIN\0");
        assert_eq!(bin_at + 8 + bin_len, glb.len());

        let (document, bin) = split(&glb);
        assert_eq!(document["nodes"].as_array().map(Vec::len), Some(1 + BONE_COUNT));
        assert_eq!(document["skins"][0]["joints"].as_array().map(Vec::len), Some(BONE_COUNT));
        // Each bone is the parent of the next one, and of nothing else: a node that named
        // itself would send a reader round in circles.
        for bone in 0..BONE_COUNT {
            let children = &document["nodes"][1 + bone]["children"];
            if bone + 1 < BONE_COUNT {
                assert_eq!(*children, json!([2 + bone]), "children of bone {bone}");
            } else {
                assert!(children.is_null(), "the last bone has no child");
            }
        }
        assert!(document.get("animations").is_none());
        let buffer = document["buffers"][0]["byteLength"].as_u64().unwrap_or(0) as usize;
        assert!(buffer <= bin.len());
        for view in document["bufferViews"].as_array().expect("buffer views") {
            let offset = view["byteOffset"].as_u64().unwrap_or(0) as usize;
            let length = view["byteLength"].as_u64().unwrap_or(0) as usize;
            assert!(offset.is_multiple_of(4));
            assert!(offset + length <= buffer);
        }
    }

    #[test]
    fn encode_with_a_clip_animates_every_bone() {
        let mesh = column();
        let rig = rig_for(&mesh);
        let clip = sway(&rig, 2.0, 5);
        let glb = encode(&mesh, [1.0, 0.5, 0.0, 1.0], &rig, Some(&clip));
        let (document, _) = split(&glb);
        let animations = document["animations"].as_array().expect("one animation");
        assert_eq!(animations.len(), 1);
        assert_eq!(animations[0]["name"], "sway");
        assert_eq!(animations[0]["samplers"].as_array().map(Vec::len), Some(BONE_COUNT));
        assert_eq!(animations[0]["channels"].as_array().map(Vec::len), Some(BONE_COUNT));
        for (i, channel) in
            animations[0]["channels"].as_array().expect("channels").iter().enumerate()
        {
            assert_eq!(channel["target"]["node"].as_u64(), Some(1 + i as u64));
            assert_eq!(channel["target"]["path"], "rotation");
        }
        // The times accessor follows the six fixed ones: five attributes and binds, then the times.
        let times = &document["accessors"][6];
        assert_eq!(times["type"], "SCALAR");
        assert_eq!(times["count"].as_u64(), Some(9));
        let min = times["min"].as_array().expect("min");
        assert_eq!(min.len(), 1);
        assert_eq!(min[0].as_f64(), Some(0.0));
        let max = times["max"].as_array().expect("max");
        assert_eq!(max.len(), 1);
        assert!((max[0].as_f64().unwrap_or(0.0) - 2.0).abs() < 1e-6);
    }
}
