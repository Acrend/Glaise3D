"""Clothes for a rigged character: garments cut to its body, then simulated on its clips.

The CPU tasks use Blender. The GPU task cloth.nedo uses the bundled optimizer
through the Blender module of the tool's environment (`/opt/tool`), as a child process for the
time of a job, like the rest of this worker (see `tools/cloth_run.py` for the method):

- `cloth.garment` cuts one garment for one part of the body (upper, lower, back, head) to the
  collider of the rig at rest, and colours it from a generated 3D model of that garment: the
  look comes from the image and shape workers, the cloth is always cut here.
- `cloth.simulate` drapes garments on the character of a clip and writes the clip again, with
  the garments moving as morph targets.
"""

from __future__ import annotations

import json
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from glaise_worker import InvalidParams, Job, child

from .pattern import parse_pattern, validate_slot
from .unimate import TOOL_PYTHON

TOOLS = Path(__file__).resolve().parent / "tools"
SCRIPT = TOOLS / "cloth_run.py"
GLB_TYPE = "model/gltf-binary"
# A .blend file has no registered media type.
BLEND_TYPE = "application/octet-stream"
# Cutting a garment takes about 30 s; a clip about 0.3 s a frame per character.
TIMEOUT_S = 3600
PROGRESS = "GLAISE_PROGRESS "
MAX_GARMENTS = 12

Slot = Literal["upper", "lower", "back", "head"]

_UNIT = {"minimum": 0.0, "maximum": 1.0}


@dataclass
class GarmentParams:
    look: str = field(
        metadata={"description": "Path of the generated 3D model of the garment (GLB): its colours"}
    )
    rig: str = field(metadata={"description": "Path of the rigged GLB the garment is cut for"})
    slot: Slot = field(metadata={"description": "The part of the body the garment covers"})
    pattern: str = field(default="", metadata={"description": "Versioned garment pattern JSON"})
    length: float = field(
        default=0.5,
        metadata={
            **_UNIT,
            "description": "From the shortest cut of the slot (0) to the longest (1)",
        },
    )
    fullness: float = field(
        default=0.5,
        metadata={**_UNIT, "description": "How far the garment flares away from the body"},
    )
    pleats: int = field(
        default=12,
        metadata={"minimum": 0, "maximum": 24, "description": "Pleats of a skirt; 0 for none"},
    )
    straps: bool = field(
        default=True, metadata={"description": "Straps over the shoulders (upper)"}
    )
    ease_mm: float = field(
        default=5.0,
        metadata={"minimum": 0.0, "maximum": 30.0, "description": "Room between body and cloth"},
    )
    layer: int = field(
        default=0,
        metadata={
            "minimum": 0,
            "maximum": 3,
            "description": "Rank over other garments of the slot",
        },
    )
    roughness: float = field(
        default=0.75, metadata={**_UNIT, "description": "Matte (1) or shiny (0)"}
    )
    sheen: float = field(
        default=0.4, metadata={**_UNIT, "description": "Velvet sheen of the fabric"}
    )
    stiffness: float = field(
        default=0.5, metadata={**_UNIT, "description": "From a soft fabric (0) to a stiff one (1)"}
    )
    weight: float = field(
        default=0.5, metadata={**_UNIT, "description": "From a light fabric (0) to a heavy one (1)"}
    )


@dataclass
class SimulateParams:
    animation: str = field(metadata={"description": "Path of the clip (GLB) to dress"})
    garments: list[str] = field(
        metadata={
            "min_length": 1,
            "max_length": MAX_GARMENTS,
            "description": "Paths of garments written by `cloth.garment` (.blend)",
        }
    )
    rest_preview: bool = field(
        default=False,
        metadata={"description": "Use the supplied rig at rest and blow a gentle breeze"},
    )
    settle: int = field(
        default=16,
        metadata={
            "minimum": 4,
            "maximum": 60,
            "description": "Frames to reach the first pose of the clip from the rest pose; as "
            "many again hold it while the cloth comes to rest",
        },
    )


def settings_of(params: GarmentParams) -> dict[str, Any]:
    """What the Blender script reads of a garment: everything but its files and its slot."""
    values = asdict(params)
    for name in ("look", "rig", "slot"):
        values.pop(name)
    raw = values.pop("pattern")
    if raw:
        pattern = parse_pattern(raw)
        validate_slot(pattern, params.slot)
        values["pattern"] = pattern
    return values


def cut_garment(params: GarmentParams, job: Job, run: Any = None) -> tuple[list[Any], dict]:
    """Run `cloth.garment`. Returns the artefacts and the metadata."""
    settings = settings_of(params)
    look = job.input_file(params.look, "look") if params.look else None
    rig = job.input_file(params.rig, "rig")
    out = job.output_dir
    out.mkdir(parents=True, exist_ok=True)
    request = {
        "command": "garment",
        "rig": str(rig),
        "look": str(look) if look else "",
        "slot": params.slot,
        "settings": settings,
        "garment": str(out / "garment.blend"),
        "preview": str(out / "dressed.glb"),
        "texture": str(out / "texture.png"),
    }
    report = _run(request, job, run)
    artefacts = [
        job.artefact("model", out / "dressed.glb", GLB_TYPE),
        job.artefact("garment", out / "garment.blend", BLEND_TYPE),
        job.artefact("texture", out / "texture.png", "image/png"),
    ]
    return artefacts, {"source_rig": params.rig, **report}


def simulate(
    params: SimulateParams, job: Job, run: Any = None, *, method: str = "blender"
) -> tuple[list[Any], dict]:
    """Run the selected simulator. Returns the artefacts and the metadata."""
    animation = job.input_file(params.animation, "animation")
    garments = []
    for n, path in enumerate(params.garments):
        if not path.endswith(".blend"):
            raise InvalidParams(f"`garments[{n}]` is not a garment written by `cloth.garment`")
        garments.append(str(job.input_file(path, f"garments[{n}]")))
    out = job.output_dir
    out.mkdir(parents=True, exist_ok=True)
    request = {
        "command": "simulate",
        "method": method,
        "animation": str(animation),
        "garments": garments,
        "settle": params.settle,
        "rest_preview": params.rest_preview,
        "output": str(out / "animation.glb"),
    }
    report = _run(request, job, run)
    artefacts = [job.artefact("animation", out / "animation.glb", GLB_TYPE)]
    return artefacts, {"source_animation": params.animation, **report}


def _run(request: dict[str, Any], job: Job, run: Any = None) -> dict[str, Any]:
    """Run the Blender script on `request`; its progress becomes the job's. Returns its report."""
    run = run or child.run
    latest: list[tuple[float, str]] = []
    lock = threading.Lock()

    def on_line(line: str) -> None:
        if line.startswith(PROGRESS):
            fraction, _, label = line[len(PROGRESS) :].partition(" ")
            try:
                with lock:
                    latest.append((float(fraction), label.strip()))
            except ValueError:
                pass

    def check() -> None:
        # The child's lines arrive on another thread; the job is told here, on this one.
        with lock:
            seen = latest[-1] if latest else None
            latest.clear()
        if seen:
            job.progress("cloth", seen[1], fraction=min(0.99, seen[0]))
        job.check()

    with tempfile.TemporaryDirectory(prefix="glaise-cloth-") as folder:
        work = Path(folder)
        request["report"] = str(work / "report.json")
        (work / "request.json").write_text(json.dumps(request))
        failure = None
        try:
            run(
                [str(TOOL_PYTHON), str(SCRIPT), str(work / "request.json")],
                work,
                check,
                name="Blender",
                on_line=on_line,
                env={},
                timeout_s=TIMEOUT_S,
            )
        except child.ChildFailed as error:
            failure = error
        try:
            report = json.loads((work / "report.json").read_text())
        except (OSError, ValueError):
            if failure:
                raise failure from None
            raise RuntimeError("Blender ended without a report") from None
    if not report.pop("ok", False):
        if report.get("kind") == "not_a_body":
            raise InvalidParams(f"This rig cannot be dressed: {report.get('message')}")
        raise RuntimeError(f"Blender failed: {report.get('message')}")
    job.progress("cloth", "Done", fraction=1.0)
    return report
