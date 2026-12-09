//! `image.generate`: draws a deterministic abstract picture as an SVG.
//!
//! The picture is not a rendering of the prompt. It only has to depend on the prompt and the seed,
//! so that the same request gives the same file and different requests are told apart on screen.

use std::io;
use std::path::Path;

use glaise_protocol::common::Artefact;
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::{Output, Rng, SimulatedFailure, Stage, artefact_path, default_seed, fnv1a};

pub const TASK: &str = "image.generate";
pub const MODEL: &str = "flux-2-klein-4b";

const DEFAULT_SIZE: u32 = 1024;
const SIZE_RANGE: std::ops::RangeInclusive<u32> = 256..=2048;
/// Longest prompt drawn on the picture; the full text stays in the metadata.
const MAX_CAPTION_CHARS: usize = 70;
/// Longest job a request may ask for with `simulate_seconds`.
const MAX_SIMULATED_SECONDS: f64 = 600.0;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Params {
    prompt: String,
    #[serde(default = "default_size")]
    width: u32,
    #[serde(default = "default_size")]
    height: u32,
    seed: Option<u32>,
    /// What the real worker adds to the prompt so that the picture suits the 3D step. Accepted
    /// and reported here, without any effect on the drawing.
    framing: Option<Framing>,
    pub simulate_failure: Option<SimulatedFailure>,
    /// How long the whole job lasts, whatever the speed of the worker: a test that cancels a job
    /// needs it to be still running when the click arrives.
    pub simulate_seconds: Option<f64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, serde::Serialize)]
#[serde(rename_all = "snake_case")]
enum Framing {
    Auto,
    Object,
    Character,
    Creature,
    None,
}

fn default_size() -> u32 {
    DEFAULT_SIZE
}

impl Params {
    pub fn parse(value: &Value) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if params.prompt.trim().is_empty() {
            return Err("`prompt` must not be empty".into());
        }
        for (name, size) in [("width", params.width), ("height", params.height)] {
            if !SIZE_RANGE.contains(&size) {
                return Err(format!("`{name}` must be between 256 and 2048, got {size}"));
            }
        }
        if let Some(seconds) = params.simulate_seconds
            && !(seconds > 0.0 && seconds <= MAX_SIMULATED_SECONDS)
        {
            return Err(format!(
                "`simulate_seconds` must be above 0 and at most {MAX_SIMULATED_SECONDS}, got {seconds}"
            ));
        }
        Ok(params)
    }

    pub fn write(&self, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let seed = self.seed.unwrap_or_else(|| default_seed(&self.prompt));
        let svg = render(&self.prompt, self.width, self.height, u64::from(seed));
        std::fs::write(dir.join("image.svg"), &svg)?;

        let artefact = Artefact {
            role: "image".into(),
            path: artefact_path(output_dir, "image.svg"),
            media_type: "image/svg+xml".into(),
            bytes: svg.len() as u64,
        };
        let mut metadata = Map::new();
        metadata.insert("seed".into(), json!(seed));
        metadata.insert("width".into(), json!(self.width));
        metadata.insert("height".into(), json!(self.height));
        metadata.insert("prompt".into(), json!(self.prompt));
        metadata.insert("framing".into(), json!(self.framing.unwrap_or(Framing::Auto)));
        Ok(Output { artefacts: vec![artefact], metadata })
    }
}

pub fn stages() -> Vec<Stage> {
    vec![
        Stage { name: "encoding", label: "Encoding the prompt", steps: 0, millis: 600 },
        Stage { name: "sampling", label: "Sampling", steps: 20, millis: 5000 },
        Stage { name: "decoding", label: "Decoding the image", steps: 0, millis: 900 },
    ]
}

pub fn schema() -> Value {
    json!({
        "type": "object",
        "required": ["prompt"],
        "additionalProperties": false,
        "properties": {
            "prompt": { "type": "string", "minLength": 1 },
            "width": { "type": "integer", "minimum": 256, "maximum": 2048, "default": 1024 },
            "height": { "type": "integer", "minimum": 256, "maximum": 2048, "default": 1024 },
            "seed": { "type": "integer", "minimum": 0, "maximum": u32::MAX },
            "framing": {
                "description": "How the subject is framed for the 3D step.",
                "type": "string",
                "enum": ["auto", "object", "character", "creature", "none"],
                "default": "auto"
            },
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            },
            "simulate_seconds": {
                "description": "Mock worker only: make the whole job last this long, whatever the speed of the worker.",
                "type": "number",
                "exclusiveMinimum": 0,
                "maximum": MAX_SIMULATED_SECONDS
            }
        }
    })
}

/// Escape text for use inside SVG character data.
fn xml_escape(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for c in text.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&apos;"),
            c => out.push(c),
        }
    }
    out
}

fn caption(prompt: &str) -> String {
    let mut chars = prompt.trim().chars();
    let head: String = chars.by_ref().take(MAX_CAPTION_CHARS).collect();
    if chars.next().is_some() { format!("{head}...") } else { head }
}

pub(super) fn render(prompt: &str, width: u32, height: u32, seed: u64) -> String {
    let mut rng = Rng::new(seed ^ fnv1a(prompt));
    let hue = rng.below(360);
    let (w, h) = (width as f32, height as f32);
    let short_side = w.min(h);

    let mut svg = format!(
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"{width}\" height=\"{height}\" viewBox=\"0 0 {width} {height}\">\n\
         <defs>\n\
         <linearGradient id=\"bg\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\">\
         <stop offset=\"0\" stop-color=\"hsl({hue},55%,22%)\"/>\
         <stop offset=\"1\" stop-color=\"hsl({},60%,45%)\"/></linearGradient>\n",
        (hue + 70) % 360
    );
    let mut shapes = String::new();
    for i in 0..4 {
        let shape_hue = (hue + 40 * (i + 1) + rng.below(30)) % 360;
        svg.push_str(&format!(
            "<radialGradient id=\"g{i}\"><stop offset=\"0\" stop-color=\"hsl({shape_hue},80%,70%)\"/>\
             <stop offset=\"1\" stop-color=\"hsl({shape_hue},70%,40%)\" stop-opacity=\"0.2\"/></radialGradient>\n"
        ));
        let (cx, cy) = (rng.unit() * w, rng.unit() * h);
        let r = short_side * (0.15 + 0.2 * rng.unit());
        shapes.push_str(&format!(
            "<circle cx=\"{cx:.1}\" cy=\"{cy:.1}\" r=\"{r:.1}\" fill=\"url(#g{i})\"/>\n"
        ));
    }
    svg.push_str("</defs>\n<rect width=\"100%\" height=\"100%\" fill=\"url(#bg)\"/>\n");
    svg.push_str(&shapes);

    let font = (short_side / 32.0).max(14.0);
    svg.push_str(&format!(
        "<rect x=\"0\" y=\"{:.1}\" width=\"{width}\" height=\"{:.1}\" fill=\"black\" fill-opacity=\"0.45\"/>\n\
         <text x=\"{:.1}\" y=\"{:.1}\" font-family=\"sans-serif\" font-size=\"{font:.1}\" fill=\"white\" text-anchor=\"middle\">{}</text>\n\
         <text x=\"{:.1}\" y=\"{:.1}\" font-family=\"sans-serif\" font-size=\"{:.1}\" fill=\"white\" fill-opacity=\"0.7\">simulated</text>\n\
         </svg>\n",
        h - font * 2.6,
        font * 2.6,
        w / 2.0,
        h - font * 1.0,
        xml_escape(&caption(prompt)),
        font * 0.6,
        font * 1.4,
        font * 0.8,
    ));
    svg
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_bad_params() {
        assert!(Params::parse(&json!({})).is_err());
        assert!(Params::parse(&json!({"prompt": "  "})).is_err());
        assert!(Params::parse(&json!({"prompt": "a", "width": 100})).is_err());
        assert!(Params::parse(&json!({"prompt": "a", "colour": "red"})).is_err());
        assert!(Params::parse(&json!({"prompt": "a", "framing": "portrait"})).is_err());
        assert!(Params::parse(&json!({"prompt": "a", "framing": "character"})).is_ok());
        assert!(Params::parse(&json!({"prompt": "a", "simulate_failure": "boom"})).is_err());
        assert!(
            Params::parse(&json!({"prompt": "a", "seed": 3, "simulate_failure": "internal"}))
                .is_ok()
        );
    }

    #[test]
    fn svg_is_deterministic_and_escapes_the_prompt() {
        let a = render("<b>&\"x\"</b>", 512, 512, 1);
        assert_eq!(a, render("<b>&\"x\"</b>", 512, 512, 1));
        assert_ne!(a, render("<b>&\"x\"</b>", 512, 512, 2));
        assert!(a.contains("&lt;b&gt;&amp;&quot;x&quot;&lt;/b&gt;"));
        assert!(!a.contains("<b>"));
    }
}
