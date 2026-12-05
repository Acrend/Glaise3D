"""The assembly worker: a character made of pieces becomes one model.

Two tasks, both on the CPU lane and without a model:

- `assembly.place` computes where each piece of one character goes (a starting placement, to be
  finished by hand in the interface);
- `assembly.merge` writes the placed pieces into one GLB with one mesh, one material and one
  texture atlas.

All paths are relative to the data directory, nested ones included, and are checked by
`job.input_file` like any other.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np

from glaise_worker import InvalidParams, Job, Result, Worker, task

from . import merge as merging
from . import placement
from .matrix import compose, row_major

Role = Literal[
    "body",
    "head_hair",
    "head",
    "hair",
    "torso",
    "legs",
    "arm",
    "hand",
    "foot",
    "garment",
    "object",
]
Key = Literal["bright green", "bright magenta", "bright pure blue"]

_KEY_HELP = "Key colour of the hair mannequin the piece was drawn on, when it was"


@dataclass
class PlacePiece:
    id: str = field(
        metadata={"min_length": 1, "max_length": 200, "description": "Name chosen by the caller"}
    )
    model: str = field(metadata={"description": "Path of the piece's GLB, in the data directory"})
    role: Role = field(metadata={"description": "What the piece is"})
    cutout: str | None = field(
        default=None,
        metadata={"description": "Path of the piece's cutout (RGBA PNG), in the data directory"},
    )
    key: Key | None = field(default=None, metadata={"description": _KEY_HELP})


@dataclass
class PlaceParams:
    master: str = field(
        metadata={
            "description": "Path of the picture of the whole character, in the data directory"
        }
    )
    pieces: list[PlacePiece] = field(metadata={"min_length": 1, "max_length": 12})
    master_cutout: str | None = field(
        default=None,
        metadata={
            "description": "Path of the same picture without its background (RGBA PNG); "
            "without it, the pieces are not looked for in the picture"
        },
    )
    block: str | None = field(
        default=None,
        metadata={"description": "Path of a GLB of the whole character in one block"},
    )


@dataclass
class MergePiece:
    model: str = field(metadata={"description": "Path of the piece's GLB, in the data directory"})
    matrix: list[float] | None = field(
        default=None,
        metadata={
            "min_length": 16,
            "max_length": 16,
            "description": "4x4 transform of the piece, row by row (identity by default)",
        },
    )
    role: Role | None = field(default=None, metadata={"description": "What the piece is"})
    key: Key | None = field(default=None, metadata={"description": _KEY_HELP})
    cutout: str | None = field(
        default=None,
        metadata={
            "description": "Path of the piece's cutout (RGBA PNG): with `key`, the colours of the "
            "hair tell it from the mannequin better"
        },
    )


@dataclass
class MergeParams:
    master: str = field(
        metadata={
            "description": "Path of the picture of the whole character, in the data directory"
        }
    )
    pieces: list[MergePiece] = field(metadata={"min_length": 2, "max_length": 12})
    atlas: Literal[1024, 2048, 4096] = field(
        default=4096, metadata={"description": "Side of the texture atlas, in pixels"}
    )


class AssemblyWorker(Worker):
    name = "assembly"
    models = []  # plain geometry: no model to load

    @task("assembly.place", title="Place the pieces of a character", lane="cpu")
    def place(self, params: PlaceParams, job: Job) -> Result:
        started = time.monotonic()
        job.input_file(params.master, "master")  # ties the placement to its character
        cutout = _optional(job, params.master_cutout, "master_cutout")
        block = _optional(job, params.block, "block")
        pieces = [
            placement.PieceInput(
                id=p.id,
                role=p.role,
                model=job.input_file(p.model, f"pieces[{n}].model"),
                cutout=_optional(job, p.cutout, f"pieces[{n}].cutout"),
                key=p.key,
            )
            for n, p in enumerate(params.pieces)
        ]

        def progress(label: str, fraction: float) -> None:
            job.progress("placing", label, fraction=fraction)

        placed, fit = placement.place(pieces, cutout, block, progress)
        fit["method"] = fit["head_method"] or _method_without_head(placed)
        entries = placement_entries(pieces, placed)
        path = job.output_dir / "placement.json"
        text = json.dumps({"pieces": entries, "fit": fit}, indent=2, default=_plain)
        path.write_text(text + "\n")
        job.progress("placing", "Placement written", fraction=1.0)
        return job.result(
            artefacts=[job.artefact("placement", path, "application/json")],
            metadata={
                "pieces": len(pieces),
                "method": fit["method"],
                "seconds": round(time.monotonic() - started, 2),
            },
        )

    @task("assembly.merge", title="Merge the pieces into one model", lane="cpu")
    def merge(self, params: MergeParams, job: Job) -> Result:
        started = time.monotonic()
        job.input_file(params.master, "master")  # ties the model to its character
        pieces = []
        for n, p in enumerate(params.pieces):
            matrix = np.eye(4) if p.matrix is None else np.asarray(p.matrix).reshape(4, 4)
            if abs(np.linalg.det(matrix[:3, :3])) < 1e-12:
                raise InvalidParams(
                    f"`pieces[{n}].matrix` flattens the piece (its determinant is 0)"
                )
            pieces.append(
                merging.MergePiece(
                    model=job.input_file(p.model, f"pieces[{n}].model"),
                    matrix=matrix,
                    role=p.role,
                    key=p.key,
                    cutout=_optional(job, p.cutout, f"pieces[{n}].cutout"),
                )
            )
        job.progress("merging", "Reading the pieces", fraction=0.05)
        out = job.output_dir / "model.glb"
        views = job.output_dir / "views.png"
        try:
            merged = merging.merge(pieces, out, params.atlas, job.check, views)
        except merging.NoMesh as error:
            raise InvalidParams(str(error)) from error
        job.progress("merging", "Model written", fraction=1.0)
        return job.result(
            artefacts=[
                job.artefact("model", out, "model/gltf-binary"),
                job.artefact("views", views, "image/png"),
            ],
            metadata={
                "faces": merged["faces"],
                "vertices": merged["vertices"],
                "pieces": merged["pieces"],
                "atlas": merged["atlas"],
                "bands": merged["bands"],
                "seconds": round(time.monotonic() - started, 2),
            },
        )


def _plain(value: Any) -> Any:
    """A numpy number or array in the measures, as JSON can hold it."""
    if isinstance(value, np.generic | np.ndarray):
        return value.tolist()
    raise TypeError(f"{type(value).__name__} cannot be written as JSON")


def _optional(job: Job, path: str | None, name: str) -> Path | None:
    return job.input_file(path, name) if path else None


def _method_without_head(placed: list[placement.Placed]) -> str:
    return "image" if any(p.how == placement.IMAGE for p in placed) else "proportions"


def placement_entries(
    pieces: list[placement.PieceInput], placed: list[placement.Placed]
) -> list[dict[str, Any]]:
    """One entry per piece, and a mirrored twin for a piece that serves twice (arm, hand, foot):
    across the axis (negated X), with a negative X scale, the rest unchanged, as the prototype's
    interface did."""
    entries = []
    for piece, p in zip(pieces, placed, strict=True):
        rotation = [0.0, float(p.yaw), 0.0]
        entry = {
            "id": piece.id,
            "role": piece.role,
            "position": list(p.position),
            "rotation": rotation,
            "scale": p.scale,
            "mirror": False,
            "matrix": row_major(compose(p.position, rotation, p.scale)),
            "note": p.note,
        }
        entries.append(entry)
        if piece.role in placement.MIRRORED_ROLES:
            position = [-p.position[0], p.position[1], p.position[2]]
            twin = {
                **entry,
                "position": position,
                "mirror": True,
                "matrix": row_major(compose(position, rotation, p.scale, mirror=True)),
            }
            entries.append(twin)
    return entries
