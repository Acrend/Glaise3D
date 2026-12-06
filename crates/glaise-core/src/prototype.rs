//! Reading a library of the prototype: what one of its items becomes here.
//!
//! The prototype kept one folder per item, with a `meta.json` that lists the picture, the 3D
//! models exported from it, their rigs and the clips of each rig. Here the same things are jobs
//! that have already succeeded, linked as if this application had made them: a picture, then
//! its models, the rigs of a model, the clips of a rig. An imported library is then browsed,
//! rigged, animated and downloaded like any other.
//!
//! This module only decides: it reads the description of an item and answers with the jobs to
//! record and the files each one keeps. Copying files and storing jobs is the server's part.

use glaise_protocol::common::TimestampMs;
use serde_json::{Map, Value, json};

/// The task names an imported job takes: those of the workers that make the same thing.
const PICTURE: &str = "image.import";
const EDIT: &str = "image.edit";
const CHARACTER: &str = "image.character";
const PIECE: &str = "image.piece";
const MODEL: &str = "shape.generate";
const ASSEMBLY: &str = "assembly.merge";
const RIG: &str = "rig.generate";
const CLIP: &str = "animation.generate";

const GLB: &str = "model/gltf-binary";
const PNG: &str = "image/png";
const BINARY: &str = "application/octet-stream";

/// One job to record for an item, with the files it keeps.
#[derive(Debug, Clone, PartialEq)]
pub struct Planned {
    /// Names the job inside the plan of its item: `picture`, `model:<id>`, `rig:<id>`,
    /// `clip:<id>`.
    pub key: String,
    pub task: &'static str,
    /// Its parameters, without the file it is given.
    pub params: Value,
    /// The job of the same plan it is made from, and how it receives the file of that job.
    pub made_from: Option<Given>,
    /// For the picture of an item drawn from another item (a piece, an edit): the identifier
    /// of that item in the prototype.
    pub source_item: Option<String>,
    /// The first file is the one the job cannot exist without.
    pub files: Vec<File>,
    pub metadata: Map<String, Value>,
    pub created_at: TimestampMs,
}

/// The file a job was given: the artefact of role `role` of the job `key`, as parameter `param`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Given {
    pub key: String,
    pub param: &'static str,
    pub role: &'static str,
}

/// A file of the item's folder and what it becomes in the folder of its job.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct File {
    /// Its name in the folder of the item.
    pub from: String,
    /// Its name in the folder of the job.
    pub name: &'static str,
    pub role: &'static str,
    pub media_type: &'static str,
}

#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum NotAnItem {
    #[error("the description is not an object")]
    NotAnObject,
    #[error("the item has no identifier")]
    NoIdentifier,
    #[error("the item has no picture")]
    NoPicture,
}

/// The identifier of an item, when its description has one.
pub fn item_id(meta: &Value) -> Option<&str> {
    meta.get("id")?.as_str().filter(|id| !id.is_empty())
}

/// The jobs of one item, the picture first and every job after the one it is made from.
///
/// A model, a rig or a clip whose description names no file is left out, with what hangs
/// under it. Whether a named file really exists is for the caller to check.
pub fn plan_item(meta: &Value) -> Result<Vec<Planned>, NotAnItem> {
    let item = meta.as_object().ok_or(NotAnItem::NotAnObject)?;
    item_id(meta).ok_or(NotAnItem::NoIdentifier)?;
    let mut plan = vec![picture(item)?];
    let mut model_keys = Vec::new();
    for export in list(item, "exports") {
        let (Some(id), Some(file)) = (text(export, "id"), text(export, "file")) else {
            continue;
        };
        let key = format!("model:{id}");
        plan.push(model(item, export, key.clone(), file));
        model_keys.push((id.to_string(), key));
    }
    for rig in list(item, "rigs") {
        let (Some(id), Some(file)) = (text(rig, "id"), text(rig, "file")) else {
            continue;
        };
        // A rig is the rig of one exported model; without that model it has no place.
        let export = text(rig, "export_id").unwrap_or_default();
        let Some((_, model_key)) = model_keys.iter().find(|(known, _)| known == export) else {
            continue;
        };
        let key = format!("rig:{id}");
        plan.push(rig_job(rig, key.clone(), model_key.clone(), file));
        for clip in list(rig, "anims") {
            if let (Some(id), Some(file)) = (text(clip, "id"), text(clip, "file")) {
                plan.push(clip_job(rig, clip, format!("clip:{id}"), key.clone(), file));
            }
        }
    }
    Ok(plan)
}

fn picture(item: &Map<String, Value>) -> Result<Planned, NotAnItem> {
    let file = text(item, "image").ok_or(NotAnItem::NoPicture)?;
    let title = text(item, "prompt").or_else(|| text(item, "title")).unwrap_or_default();
    let info = item.get("image_info").and_then(Value::as_object);
    let mut params = Map::new();
    params.insert("file_name".into(), json!(file));
    if !title.is_empty() {
        params.insert("prompt".into(), json!(title));
    }
    // What the prototype called the item: kept so that an import can be run again without
    // making the same creation twice.
    params.insert("prototype".into(), json!(text(item, "id")));

    let kind = text(item, "source").unwrap_or_default();
    let (task, source_item) = match kind {
        "edit" => {
            let edit = item.get("retouche").and_then(Value::as_object);
            if let Some(instruction) = edit.and_then(|edit| text(edit, "consigne")) {
                params.insert("instruction".into(), json!(instruction));
            }
            (EDIT, edit.and_then(|edit| text(edit, "de")))
        }
        "compose" => (CHARACTER, None),
        "piece" => {
            let piece = item.get("piece").and_then(Value::as_object);
            let role = piece.and_then(|piece| text(piece, "role")).and_then(role);
            match (piece, role) {
                (Some(piece), Some(role)) => {
                    params.insert("role".into(), json!(role));
                    if let Some(what) = text(piece, "quoi") {
                        params.insert("what".into(), json!(what));
                    }
                    (PIECE, text(piece, "de"))
                }
                // A piece of a kind this application does not know is kept as a plain picture.
                _ => (PICTURE, None),
            }
        }
        _ => (PICTURE, None),
    };

    let mut metadata = Map::new();
    for name in ["width", "height", "seed", "model"] {
        if let Some(value) = info.and_then(|info| info.get(name)).filter(|value| !value.is_null()) {
            metadata.insert(name.into(), value.clone());
        }
    }
    metadata.insert("imported_from".into(), json!("prototype"));
    Ok(Planned {
        key: "picture".into(),
        task,
        params: Value::Object(params),
        made_from: None,
        source_item: source_item.map(str::to_string),
        files: vec![File { from: file.into(), name: "image.png", role: "image", media_type: PNG }],
        metadata,
        created_at: created(item),
    })
}

fn model(
    item: &Map<String, Value>,
    export: &Map<String, Value>,
    key: String,
    file: &str,
) -> Planned {
    // The generation an export comes from holds the seed and the resolution of the model.
    let generation = text(export, "gen_id")
        .and_then(|id| list(item, "gens").find(|generation| text(generation, "id") == Some(id)));
    let assembled = generation.is_some_and(|generation| generation.contains_key("assemblage"));
    let mut params = Map::new();
    let mut metadata = Map::new();
    if !assembled {
        let resolution = generation.and_then(|generation| generation.get("resolution"));
        let resolution =
            resolution.and_then(Value::as_u64).filter(|r| [512, 1024, 1536].contains(r));
        params.insert("resolution".into(), json!(resolution.unwrap_or(1024)));
        // The prototype had more presets than the two kept here: its own name stays in the facts.
        let preset = if text(export, "preset") == Some("jeu") { "game" } else { "all_round" };
        params.insert("preset".into(), json!(preset));
        if let Some(seed) =
            generation.and_then(|generation| generation.get("seed")).filter(|s| s.is_u64())
        {
            params.insert("seed".into(), seed.clone());
        }
    }
    for (name, theirs) in
        [("face_count", "faces"), ("vertex_count", "vertices"), ("texture_size", "texture_size")]
    {
        if let Some(value) = export.get(theirs).filter(|value| value.is_u64()) {
            metadata.insert(name.into(), value.clone());
        }
    }
    if let Some(preset) = text(export, "preset") {
        metadata.insert("prototype_preset".into(), json!(preset));
    }
    metadata.insert("imported_from".into(), json!("prototype"));
    let mut files =
        vec![File { from: file.into(), name: "model.glb", role: "model", media_type: GLB }];
    if let Some(views) = text(export, "views") {
        files.push(File { from: views.into(), name: "views.png", role: "views", media_type: PNG });
    }
    Planned {
        key,
        task: if assembled { ASSEMBLY } else { MODEL },
        params: Value::Object(params),
        made_from: Some(Given {
            key: "picture".into(),
            param: if assembled { "master" } else { "image" },
            role: "image",
        }),
        source_item: None,
        files,
        metadata,
        created_at: created(export),
    }
}

fn rig_job(rig: &Map<String, Value>, key: String, model_key: String, file: &str) -> Planned {
    let mut params = Map::new();
    params.insert("tries".into(), json!(tries(rig)));
    if let Some(seed) = rig.get("seed").filter(|seed| seed.is_u64()) {
        params.insert("seed".into(), seed.clone());
    }
    let mut metadata = Map::new();
    if let Some(bones) = rig.get("bones").filter(|bones| bones.is_u64()) {
        metadata.insert("bone_count".into(), bones.clone());
    }
    metadata.insert("imported_from".into(), json!("prototype"));
    let mut files = vec![File { from: file.into(), name: "rig.glb", role: "rig", media_type: GLB }];
    if let Some(fbx) = text(rig, "fbx") {
        files.push(File { from: fbx.into(), name: "rig.fbx", role: "fbx", media_type: BINARY });
    }
    Planned {
        key,
        task: RIG,
        params: Value::Object(params),
        made_from: Some(Given { key: model_key, param: "model", role: "model" }),
        source_item: None,
        files,
        metadata,
        created_at: created(rig),
    }
}

fn clip_job(
    rig: &Map<String, Value>,
    clip: &Map<String, Value>,
    key: String,
    rig_key: String,
    file: &str,
) -> Planned {
    let mut params = Map::new();
    params.insert("prompt".into(), json!(text(clip, "prompt").unwrap_or_default()));
    params.insert("loop".into(), json!(clip.get("loop").and_then(Value::as_bool).unwrap_or(false)));
    params.insert("tries".into(), json!(tries(clip)));
    if let Some(seed) = clip.get("seed").filter(|seed| seed.is_u64()) {
        params.insert("seed".into(), seed.clone());
    }
    let mut metadata = Map::new();
    if let Some(seconds) = clip.get("clip_seconds").filter(|seconds| seconds.is_number()) {
        metadata.insert("duration_s".into(), seconds.clone());
    }
    if let Some(bones) = rig.get("bones").filter(|bones| bones.is_u64()) {
        metadata.insert("bone_count".into(), bones.clone());
    }
    metadata.insert("imported_from".into(), json!("prototype"));
    let mut files =
        vec![File { from: file.into(), name: "animation.glb", role: "animation", media_type: GLB }];
    if let Some(fbx) = text(clip, "fbx") {
        files.push(File {
            from: fbx.into(),
            name: "animation.fbx",
            role: "fbx",
            media_type: BINARY,
        });
    }
    Planned {
        key,
        task: CLIP,
        params: Value::Object(params),
        made_from: Some(Given { key: rig_key, param: "rig", role: "rig" }),
        source_item: None,
        files,
        metadata,
        created_at: created(clip),
    }
}

/// The role of a piece here, from its name in the prototype.
fn role(theirs: &str) -> Option<&'static str> {
    Some(match theirs {
        "corps" => "body",
        "tete_cheveux" => "head_hair",
        "tete" => "head",
        "cheveux" => "hair",
        "torse" => "torso",
        "jambes" => "legs",
        "bras" => "arm",
        "main" => "hand",
        "pied" => "foot",
        "vetement" => "garment",
        "objet" => "object",
        _ => return None,
    })
}

/// How many tries the prototype recorded (`essais` is a count for a clip, a list for a rig).
fn tries(of: &Map<String, Value>) -> u64 {
    match of.get("essais") {
        Some(Value::Number(count)) => count.as_u64().unwrap_or(1).max(1),
        Some(Value::Array(tries)) => (tries.len() as u64).max(1),
        _ => 1,
    }
}

/// The prototype dated things in seconds, with decimals.
fn created(of: &Map<String, Value>) -> TimestampMs {
    let seconds = of.get("created").and_then(Value::as_f64).unwrap_or(0.0);
    TimestampMs((seconds * 1000.0) as i64)
}

fn text<'a>(of: &'a Map<String, Value>, name: &str) -> Option<&'a str> {
    of.get(name)?.as_str().filter(|text| !text.is_empty())
}

fn list<'a>(
    of: &'a Map<String, Value>,
    name: &str,
) -> impl Iterator<Item = &'a Map<String, Value>> {
    of.get(name).and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_object)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn archer() -> Value {
        json!({
            "id": "359d3d7aa336",
            "created": 1795804762.698,
            "title": "an elf archer",
            "source": "text",
            "prompt": "an elf archer",
            "image": "image.png",
            "image_info": { "width": 1024, "height": 1536, "seed": 11, "model": "flux", "seconds": 29.0 },
            "gens": [{ "id": "039c93", "seed": 7, "resolution": 1536, "latent": "latent_039c93.npz" }],
            "exports": [
                { "id": "e1", "gen_id": "039c93", "preset": "jeu", "file": "model_jeu.glb",
                  "views": "model_jeu_views.png", "faces": 59369, "vertices": 46363,
                  "texture_size": 2048, "created": 1795869382.3 },
                { "id": "e2", "gen_id": "039c93", "preset": "general", "file": "model_general.glb" },
                { "id": "e3", "gen_id": "039c93", "preset": "jeu", "file": null }
            ],
            "rigs": [
                { "id": "r1", "export_id": "e1", "seed": 5, "file": "rig_r1.glb", "bones": 52,
                  "essais": [{}, {}], "created": 1795840630.2,
                  "anims": [
                      { "id": "a1", "prompt": "An object walks forward.", "loop": true, "essais": 3,
                        "seed": 9, "file": "anim_a1.glb", "fbx": "anim_a1.fbx", "clip_seconds": 1.97 },
                      { "id": "a2", "prompt": "An object jumps in place.", "file": null }
                  ] },
                { "id": "r2", "export_id": "gone", "file": "rig_r2.glb" }
            ]
        })
    }

    #[test]
    fn an_item_becomes_a_picture_then_its_models_rigs_and_clips() {
        let plan = plan_item(&archer()).unwrap();
        let keys: Vec<&str> = plan.iter().map(|job| job.key.as_str()).collect();
        // The export without a file, the clip without a file and the rig of an unknown export
        // are left out.
        assert_eq!(keys, ["picture", "model:e1", "model:e2", "rig:r1", "clip:a1"]);
        let tasks: Vec<&str> = plan.iter().map(|job| job.task).collect();
        let expected = [
            "image.import",
            "shape.generate",
            "shape.generate",
            "rig.generate",
            "animation.generate",
        ];
        assert_eq!(tasks, expected);
    }

    #[test]
    fn the_picture_keeps_its_prompt_and_what_is_known_of_it() {
        let picture = &plan_item(&archer()).unwrap()[0];
        let expected = json!({ "file_name": "image.png", "prompt": "an elf archer", "prototype": "359d3d7aa336" });
        assert_eq!(picture.params, expected);
        assert_eq!(picture.metadata["seed"], 11);
        assert_eq!(picture.metadata["imported_from"], "prototype");
        assert_eq!(picture.created_at, TimestampMs(1_795_804_762_698));
        assert_eq!(picture.files[0].from, "image.png");
        assert_eq!(picture.made_from, None);
    }

    #[test]
    fn a_model_is_given_the_picture_and_keeps_its_facts() {
        let plan = plan_item(&archer()).unwrap();
        let game = &plan[1];
        assert_eq!(game.params, json!({ "resolution": 1536, "preset": "game", "seed": 7 }));
        let given = Given { key: "picture".into(), param: "image", role: "image" };
        assert_eq!(game.made_from, Some(given));
        assert_eq!(game.metadata["face_count"], 59369);
        assert_eq!(game.metadata["prototype_preset"], "jeu");
        let names: Vec<&str> = game.files.iter().map(|file| file.name).collect();
        assert_eq!(names, ["model.glb", "views.png"]);
        assert_eq!(plan[2].params["preset"], "all_round");
    }

    #[test]
    fn a_rig_hangs_under_its_model_and_a_clip_under_its_rig() {
        let plan = plan_item(&archer()).unwrap();
        let (rig, clip) = (&plan[3], &plan[4]);
        assert_eq!(rig.made_from.as_ref().unwrap().key, "model:e1");
        assert_eq!(rig.params, json!({ "tries": 2, "seed": 5 }));
        assert_eq!(rig.metadata["bone_count"], 52);
        assert_eq!(clip.made_from.as_ref().unwrap().key, "rig:r1");
        let expected =
            json!({ "prompt": "An object walks forward.", "loop": true, "tries": 3, "seed": 9 });
        assert_eq!(clip.params, expected);
        let roles: Vec<&str> = clip.files.iter().map(|file| file.role).collect();
        assert_eq!(roles, ["animation", "fbx"]);
        assert_eq!(clip.metadata["duration_s"], 1.97);
    }

    #[test]
    fn a_piece_an_edit_and_an_assembly_keep_what_they_are() {
        let piece = json!({
            "id": "p1", "source": "piece", "title": "Head · an elf", "image": "image.png",
            "piece": { "jeu": "j1", "de": "359d3d7aa336", "role": "tete_cheveux", "quoi": "" }
        });
        let picture = &plan_item(&piece).unwrap()[0];
        assert_eq!(
            (picture.task, picture.params["role"].as_str()),
            ("image.piece", Some("head_hair"))
        );
        assert_eq!(picture.source_item.as_deref(), Some("359d3d7aa336"));

        let edit = json!({
            "id": "e1", "source": "edit", "prompt": "an elf", "image": "image.png",
            "retouche": { "de": "359d3d7aa336", "consigne": "remove the hood" }
        });
        let picture = &plan_item(&edit).unwrap()[0];
        assert_eq!(picture.task, "image.edit");
        assert_eq!(picture.params["instruction"], "remove the hood");

        let assembly = json!({
            "id": "a1", "source": "assemblage", "title": "assembled", "image": "image.png",
            "gens": [{ "id": "asm", "latent": null, "assemblage": [] }],
            "exports": [{ "id": "x", "gen_id": "asm", "preset": "assemblage", "file": "model_asm.glb" }]
        });
        let model = &plan_item(&assembly).unwrap()[1];
        assert_eq!((model.task, model.params.clone()), ("assembly.merge", json!({})));
        assert_eq!(model.made_from.as_ref().unwrap().param, "master");
    }

    #[test]
    fn what_is_not_an_item_is_refused() {
        assert_eq!(plan_item(&json!([])), Err(NotAnItem::NotAnObject));
        assert_eq!(plan_item(&json!({ "image": "image.png" })), Err(NotAnItem::NoIdentifier));
        assert_eq!(plan_item(&json!({ "id": "x" })), Err(NotAnItem::NoPicture));
    }
}
