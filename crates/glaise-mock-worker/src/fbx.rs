//! A stand-in for the FBX file of a rig or of a clip: the mesh alone, as an ASCII FBX 7.4
//! document. The real workers have Blender write theirs, with the skeleton and the movement.

use std::fmt::Write;

use crate::glb::Mesh;

/// Encode the triangles of the mesh as one FBX geometry attached to one model.
pub fn encode(mesh: &Mesh) -> String {
    let vertices: Vec<String> =
        mesh.positions.iter().flatten().map(|value| value.to_string()).collect();
    // FBX closes a polygon by writing its last index as `-(index + 1)`.
    let (triangles, _) = mesh.indices.as_chunks::<3>();
    let indices: Vec<String> = triangles
        .iter()
        .flat_map(|&[a, b, c]| [i64::from(a), i64::from(b), -i64::from(c) - 1])
        .map(|index| index.to_string())
        .collect();

    let mut out = String::from(HEADER);
    // Writing to a `String` cannot fail.
    let _ = write!(
        out,
        "Objects:  {{\n\
         \tGeometry: 1000, \"Geometry::model\", \"Mesh\" {{\n\
         \t\tVertices: *{} {{\n\t\t\ta: {}\n\t\t}}\n\
         \t\tPolygonVertexIndex: *{} {{\n\t\t\ta: {}\n\t\t}}\n\
         \t}}\n\
         \tModel: 2000, \"Model::model\", \"Mesh\" {{\n\t\tVersion: 232\n\t}}\n\
         }}\n",
        vertices.len(),
        vertices.join(","),
        indices.len(),
        indices.join(","),
    );
    out.push_str(CONNECTIONS);
    out
}

const HEADER: &str = "; FBX 7.4.0 project file\n\
; Simulated by glaise-mock-worker: the mesh alone, without skeleton or movement.\n\
FBXHeaderExtension:  {\n\
\tFBXHeaderVersion: 1003\n\
\tFBXVersion: 7400\n\
\tCreator: \"glaise-mock-worker\"\n\
}\n\
Definitions:  {\n\
\tVersion: 100\n\
\tCount: 2\n\
\tObjectType: \"Geometry\" {\n\t\tCount: 1\n\t}\n\
\tObjectType: \"Model\" {\n\t\tCount: 1\n\t}\n\
}\n";

/// The geometry belongs to the model, and the model to the scene (object 0).
const CONNECTIONS: &str = "Connections:  {\n\
\tC: \"OO\",1000,2000\n\
\tC: \"OO\",2000,0\n\
}\n";

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_triangle_is_written_with_its_closing_index() {
        let mesh = Mesh {
            positions: vec![[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 2.5, 0.0]],
            normals: vec![[0.0, 0.0, 1.0]; 3],
            indices: vec![0, 1, 2],
        };
        let fbx = encode(&mesh);
        assert!(fbx.starts_with("; FBX 7.4.0 project file\n"));
        assert!(fbx.contains("Vertices: *9 {\n\t\t\ta: 0,0,0,1,0,0,0,2.5,0\n"));
        assert!(fbx.contains("PolygonVertexIndex: *3 {\n\t\t\ta: 0,1,-3\n"));
        assert!(fbx.contains("C: \"OO\",1000,2000"));
        assert_eq!(fbx.matches('{').count(), fbx.matches('}').count());
    }
}
