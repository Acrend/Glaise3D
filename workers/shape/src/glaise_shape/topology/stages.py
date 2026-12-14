"""The two stages of a head study the shape worker runs, around the drawing by the image model.

`prepare` (task `shape.topology_prepare`): cut the head, correct the neck from the face, derive
the cameras, cast the depth buffers, draw the grey renders and the textured front picture, and
flatten the common disk. `build` (task `shape.topology_build`, no GPU): propose the ring windows,
read the drawings, assemble, make quads, fit them to the model twice and audit the result.

Neither stage writes a file: the worker does, from what they return.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from .. import glb, head
from ..eyes import Detector
from . import derive as deriving
from . import landmarks
from .assemble import assemble, compact
from .atlas import Atlas, carve, flatten
from .audit import audit
from .quads import divide, fit
from .source import Source, welded
from .study import Study, StudyError, obj_text, read_obj_text
from .views import cast, grey_render, textured_render

# What the image model is asked to draw: (role, view, side of the picture it draws at). A sparse
# cage on the nine views round the head, contours on the front and the profiles, and one detailed
# front, where the mouth is read (the contour prompt misses it).
REQUESTS = (
    *(("cage", view, 768) for view in deriving.ROUND_VIEWS),
    *(("contour", view, 768) for view in deriving.CONTOUR_VIEWS),
    ("front", deriving.FRONT_VIEW, 1024),
)
# The neck is raised to under the chin only when the face moves it by more than this share of
# the head's height: long hair on the shoulders can send the head cut under them.
NECK_RAISE = 0.1

Report = Callable[[str, str, float], None]


def _quiet(stage: str, label: str, fraction: float) -> None:
    """A progress report that goes nowhere."""


@dataclass
class Prepared:
    settings: dict[str, Any]
    depths: dict[int, np.ndarray]
    renders: dict[int, Any]  # the grey renders the image model draws over, by view
    face: Any  # the textured front picture
    atlas: dict[str, np.ndarray]  # the common disk: v, t, b, uv
    head_positions: np.ndarray
    head_triangles: np.ndarray
    facts: dict[str, Any] = field(default_factory=dict)

    def arrays(self) -> dict[str, np.ndarray]:
        """What goes into `topology.npz`."""
        data = {f"depth_{view}": depth for view, depth in self.depths.items()}
        data.update({f"atlas_{key}": value for key, value in self.atlas.items()})
        data["head_positions"] = self.head_positions
        data["head_triangles"] = self.head_triangles
        return data


def prepare(
    model: glb.Decoded, model_path: str, detector: Detector | None, report: Report = _quiet
) -> Prepared:
    """Everything the image model and the build need, from the model alone."""
    report("cutting", "Cutting the head", 0.0)
    try:
        positions, triangles = welded(model.positions, model.triangles)
        found = head.cut(positions, triangles)
    except ValueError as error:
        raise StudyError("derive", f"no head could be cut from the model: {error}") from error
    settings = deriving.derive(model_path, positions, triangles, found.neck_y, found.head_faces)
    head_faces = found.head_faces
    neck_y = found.neck_y
    raised = False
    if detector is not None:
        # Long hair on the shoulders can send the cut under them. A face says where the chin
        # is: the neck is never taken lower than a little under it.
        report("cutting", "Looking for the face", 0.05)
        study = Study(settings)
        front = settings["front_view"]
        study.depths[front] = cast(study, front, positions, triangles).depth
        face = landmarks.detect_face(textured_render(study, front, model), detector)
        chin = deriving.chin_height(study, face)
        if chin is not None and chin > found.neck_y + NECK_RAISE * settings["head"]["height"]:
            floor = chin - 0.235 * (settings["head"]["top"] - chin)
            centres = positions[triangles[found.head_faces]].mean(1)
            head_faces = found.head_faces[centres[:, 1] > floor]
            settings = deriving.derive(model_path, positions, triangles, chin, head_faces)
            neck_y, raised = chin, True

    study = Study(settings)
    renders = {}
    drawn = {view for _, view, _ in REQUESTS}
    views = list(settings["views"])
    for k, view in enumerate(views):
        report("viewing", "Seeing the head from its cameras", 0.1 + 0.4 * k / len(views))
        hits = cast(study, view, positions, triangles)
        study.depths[int(view)] = hits.depth
        if int(view) in drawn:
            renders[int(view)] = grey_render(study, view, hits, positions, triangles)
    face_picture = textured_render(study, settings["front_view"], model)

    report("mapping", "Flattening the head onto a disk", 0.55)
    used = np.unique(triangles[head_faces])
    index = np.full(len(positions), -1, dtype=np.int64)
    index[used] = np.arange(len(used))
    head_positions, head_triangles = positions[used], index[triangles[head_faces]]
    atlas = flatten(*carve(study, head_positions, head_triangles))
    return Prepared(
        settings=settings,
        depths=study.depths,
        renders=renders,
        face=face_picture,
        atlas=atlas,
        head_positions=head_positions,
        head_triangles=head_triangles,
        facts={
            "neck_y": neck_y,
            "neck_raised_by_the_face": raised,
            "head_height": settings["head"]["height"],
            "head_face_count": len(head_faces),
            "face_count": len(model.triangles),
        },
    )


@dataclass
class Built:
    obj: str  # the quad mesh, as an OBJ file
    facts: dict[str, Any]  # the audit
    windows: list[dict[str, Any]]  # the ring windows the mesh was built with
    loops: list[tuple[int, list[int]]]  # (window, closed edge path) for each loop found
    warnings: list[str]
    pictures: dict[int, Any]  # by view: the contour drawing with the windows drawn on it


def build(
    study: Study,
    atlas: Atlas,
    source: Source,
    face: Any,
    detector: Detector | None,
    rings: list[dict[str, Any]] | None = None,
    report: Report = _quiet,
) -> Built:
    """The quad mesh of the head. `rings` replaces the proposed windows when it is given.

    Raises `StudyError` when the study cannot be made, a mesh that fails the audit included.
    """
    warnings: list[str] = []
    report("placing", "Placing the rings round the features", 0.0)
    if rings is None:
        rings = propose(study, face, detector, warnings)
    else:
        rings = [dict(window) for window in rings]
        for window in rings:
            with Image.open(study.drawing_path(window["drawing"], window["view"])) as drawing:
                window["confidence"] = landmarks.confidence(
                    landmarks.contour_strength(drawing), window
                )
    study.settings["rings"] = rings

    report("assembling", "Reading the drawings", 0.1)
    v, faces, labels, _ = assemble(study, atlas)
    report("quads", "Making quads", 0.5)
    v, q, labels = divide(v, faces, labels)
    v, q = compact(v, q)
    report("fitting", "Fitting the quads to the model", 0.6)
    # Two fits. The second starts from what an export of the first holds (8 decimals): the lab's
    # reference was made through a file between them.
    first = obj_text(fit(source, v, q), q)
    v, q = read_obj_text(first)
    text = obj_text(fit(source, v, q), q)
    report("auditing", "Checking the mesh", 0.9)
    facts, loops = audit(study, source, text)
    if not facts["valid"]:
        raise StudyError("audit", f"the mesh fails the geometry checks ({_failed(facts)})")
    for window, count in zip(rings, facts["loops"], strict=True):
        if not window.get("disabled") and count == 0:
            warnings.append(f"{window['name']}: no closed loop of the mesh goes round it")
        window["loops"] = count
    return Built(
        obj=text,
        facts=facts,
        windows=rings,
        loops=loops,
        warnings=warnings,
        pictures=window_pictures(study, rings),
    )


def propose(
    study: Study, face: Any, detector: Detector | None, warnings: list[str]
) -> list[dict[str, Any]]:
    """The windows proposed from the face found on the front picture and the drawings."""
    front = study.settings["front_view"]
    if detector is None:
        raise StudyError("propose", "this worker has no face detector: give the ring windows")
    windows, found = landmarks.propose(study, face, detector)
    if found is None:
        raise StudyError(
            "propose",
            "no face was found on the front of the head: the study needs a visible human face",
            front,
        )
    names = {window["name"] for window in windows}
    for missing in ("left ear", "right ear"):
        if missing not in names:
            warnings.append(
                f"{missing}: the eyes have no depth on the front view, it was not placed"
            )
    for window in windows:
        window.setdefault("disabled", False)
        if window["disabled"]:
            warnings.append(f"{window['name']}: no clear contour was drawn, its ring was left out")
    return windows


def _failed(facts: dict[str, Any]) -> str:
    """The checks a mesh failed, in words."""
    failed = []
    if facts["quads"] != facts["faces"]:
        failed.append("not all quads")
    if facts["rims"] != 1:
        failed.append(f"{facts['rims']} rims instead of one")
    if facts["components"] != 1:
        failed.append(f"{facts['components']} pieces")
    if not facts["manifold"]:
        failed.append("not a manifold")
    if facts["crossings"]:
        failed.append(f"{facts['crossings']} crossing triangle pairs")
    if facts["folded"]:
        failed.append(f"{facts['folded']} folded quads")
    return ", ".join(failed) + ": move or turn off a ring window, or draw again with another seed"


def window_pictures(study: Study, windows: list[dict[str, Any]]) -> dict[int, Any]:
    """For each view with a window, its contour drawing (or the drawing of its first window)
    with the windows drawn on it: blue when used, grey when turned off, and in red the contour
    traced for each ring."""
    pictures = {}
    for view in sorted({w["view"] for w in windows}):
        first = next(w["drawing"] for w in windows if w["view"] == view)
        role = "contour" if ("contour", view) in study.drawings else first
        with Image.open(study.drawing_path(role, view)) as drawing:
            picture = drawing.convert("RGB")
        pen = ImageDraw.Draw(picture)
        for k, w in enumerate(windows):
            if w["view"] != view:
                continue
            (x, y), (rx, ry) = w["centre"], w["axes"]
            t = np.linspace(0, 2 * np.pi, 60)
            c, s = np.cos(np.deg2rad(w["tilt"])), np.sin(np.deg2rad(w["tilt"]))
            turn = np.array([[c, s], [-s, c]])
            pts = (np.array([np.cos(t) * rx, np.sin(t) * ry]).T @ turn) + [x, y]
            colour = (120, 120, 120) if w.get("disabled") else (20, 90, 220)
            pen.line([tuple(p) for p in pts], colour, 2)
            if k in study.traced:
                line = study.traced[k]
                pen.line([tuple(a) for a in line] + [tuple(line[0])], (190, 50, 24), 2)
        pictures[view] = picture
    return pictures


def report_of(model: str, built: Built, model_height: float) -> dict[str, Any]:
    """`topology_report.json`, format `glaise3d.topology-report/1`."""
    facts = built.facts
    keys = ("name", "view", "centre", "axes", "tilt", "grid", "scales", "drawing")
    return {
        "format": "glaise3d.topology-report/1",
        "model": model,
        "quads": facts["quads"],
        "vertices": facts["vertices"],
        "valid": facts["valid"],
        "checks": {
            "all_quads": facts["quads"] == facts["faces"],
            "one_rim": facts["rims"] == 1,
            "connected": facts["components"] == 1,
            "manifold": facts["manifold"],
            "crossings": facts["crossings"],
            "folded": facts["folded"],
        },
        "irregular_vertices": facts["irregular"],
        # In thousandths of the model's height: comparable between models of any size.
        "distance_p95": round(facts["p95"] / max(model_height, 1e-12), 3),
        "rings": [
            {
                **{key: w[key] for key in keys},
                "confidence": w.get("confidence"),
                "disabled": bool(w.get("disabled", False)),
                "loops": w["loops"],
            }
            for w in built.windows
        ],
        "loops": [path for _, path in built.loops],
        "warnings": built.warnings,
    }
