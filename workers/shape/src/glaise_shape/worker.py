"""The shape worker turns a picture into a textured 3D model.

It has eight tasks. The first two share the TRELLIS.2 and Pixal3D engines:

- `shape.generate` cuts the subject out of a picture, samples a 3D model of it, and exports it;
- `shape.export` exports a model that was generated before, with other settings, from its saved
  latent: seconds of decoding instead of a new generation;
- `shape.repaint` paints a finished model again from its picture with UltraTex (ADR 0049): new
  textures on every side, the same mesh (see `repaint_job.py`);
- `shape.project` projects the picture onto a finished model, as a generation does while it
  bakes: the same projection as a step of its own, after a repaint or a redrawn head (ADR 0060);
- `shape.head_cut` and `shape.head_project` are the first and last jobs of the projection of the
  picture onto the head only (ADR 0055, see `head.py`): the cut and the drawing of the head, then
  the redrawn head laid onto it;
- `shape.topology_prepare` and `shape.topology_build` are the first and last jobs of the head
  topology study (ADR 0068, see `topology/`): an editable quad mesh of the head that follows
  drawings of the image model, made beside the model, which they never change. Both run on the
  CPU; the build can be run again with other ring windows without the GPU.

The first two take an optional `faces` budget from 2,000 to 4,000,000, with the selected preset's
texture size. `normal_map`, `straighten` and `reproject` are on by default and can each be turned
off. Fine settings, neutral by default, are the prototype's advanced options: `texture_size`,
`smoothing`, `sharpness` and `crisp_metal` for both tasks, `geometry_steps` and
`geometry_guidance` for a generation. The cleaning of the mesh has three settings:
`remove_hidden_walls` (on by default), `loose_pieces` and `close_openings`. The removal leaves
the surface open where the inner skin was: a caller that needs the closed shell of earlier
versions sets `close_openings`, or `remove_hidden_walls=False` for that shell as it was. Results
report `requested_face_count`, the achieved `face_count`, the applied `yaw_degrees`, the fine
settings used, what the cleaning removed (`hidden_face_count`) and left (`open_edge_count`), and
what the projection of the source picture did (`reprojection`).

`rasteriser` chooses what draws the textures and the views: the worker's own, or nvdiffrast,
compiled into the image (ADR 0039) or downloaded from the Models window (ADR 0057). A job that
asks for nvdiffrast before it is there fails at once with `model_missing`. The result reports
the one used.

The projection needs the cut-out source picture: `shape.generate` keeps it as `cut_out.png`
beside the latent, and `shape.export` finds it there. An export of a latent kept without it (an
older generation) is made without the projection, and says so. Every task that writes a model
hands the cut-out on beside it, as its `cut_out` artefact: a repaint, a projection and a redrawn
head can follow one another in any order (ADR 0060).

Memory life cycle (the SDK calls these, the control plane decides when):

    disk --load--> RAM --load--> GPU --park--> RAM --load--> GPU ... --unload--> nothing

TRELLIS.2 keeps its networks in RAM and brings each one to the GPU for its own step (see
`backend.py`), so `load` is mostly the reading of the files and `park` mostly a clean-up.

`torch`, `trellis2` and `transformers` are never imported at the top of a module of this
package: this file only reaches them through `self.backend` and the export.
"""

from __future__ import annotations

import gc
import json
import logging
import math
import secrets
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import numpy as np

from glaise_worker import (
    InvalidParams,
    Job,
    Licence,
    Model,
    ModelMissing,
    Need,
    Result,
    Worker,
    task,
    torch_memory,
)

from . import eyes, glb, head, mvadapter, nvdiff, picture, pixal, rasterise, ultratex, weights
from .backend import Latent, TrellisBackend, TrellisInt8Backend
from .cutout import BIREFNET, RMBG, CutoutId, Cutouts
from .export import PRESETS, export_glb, simplified
from .repaint_job import (
    MV_ADAPTER,
    ULTRATEX,
    Options,
    Painter,
    mvadapter_folders,
    project_glb,
    repaint_glb,
    ultratex_folder,
    view_side,
)
from .topology import atlas as topology_atlas
from .topology import bundle as topology_bundle
from .topology import source as topology_source
from .topology import stages as topology_stages
from .topology import study as topology_study

log = logging.getLogger(__name__)

MODEL_ID = "trellis-2-4b"
INT8_ID = f"{MODEL_ID}-int8"
INT8_REMESH_GRID_LIMIT = 384
SHAPE_MODELS = (MODEL_ID, INT8_ID, pixal.PIXAL_ID)
# What draws the textures and the views of an export (ADR 0039). They are declared like models
# so that each comes with its licence. There is nothing to load: the worker's own is this code.
# nvdiffrast is downloaded like a model's files, from the Models window once the user accepts its
# licence (ADR 0057), unless it was compiled into the image.
RASTERISERS = {
    rasterise.OWN: Model(
        id=rasterise.OWN,
        title="Glaise3D rasteriser",
        role="rasteriser",
        summary="The worker's own, written with PyTorch. Nothing to install.",
        licence=Licence("Apache-2.0", "allowed", "https://www.apache.org/licenses/LICENSE-2.0"),
        vram_mb=0,
        ram_mb=0,
        parked_ram_mb=0,
    ),
    rasterise.NVDIFFRAST: Model(
        id=rasterise.NVDIFFRAST,
        title="nvdiffrast",
        role="rasteriser",
        summary="NVIDIA's rasteriser, the one TRELLIS.2 was written with. For research and "
        "evaluation only: what is exported with it may not be used commercially.",
        licence=Licence(
            "NVIDIA Source Code License (non-commercial)",
            "forbidden",
            "https://github.com/NVlabs/nvdiffrast/blob/main/LICENSE.txt",
        ),
        vram_mb=0,
        ram_mb=0,
        parked_ram_mb=0,
        download_mb=None if nvdiff.WHEEL.size is None else math.ceil(nvdiff.WHEEL.size / 1024**2),
        archives=() if nvdiff.BUILT_IN else (nvdiff.WHEEL,),
    ),
}
# Both are always offered: nvdiffrast can arrive while the worker runs, and the schema of the
# tasks is written once, at start. A job that asks for it before then fails with `model_missing`.
RasteriserId = Literal[rasterise.OFFERED]  # type: ignore[valid-type]
RASTERISER = {
    "description": "What draws the textures and the views of the job: the bake, the projection "
    "of the picture and a repaint's views. `glaise` is the worker's own rasteriser; `nvdiffrast` "
    "must first be downloaded from the Models window, and forbids commercial use of the result."
}
# The cut-out source picture, kept by a generation in its folder, beside its latent.
CUT_OUT_FILE = "cut_out.png"
# The cut of a character's head and the projection of its redrawn picture (ADR 0055) are code,
# not weights: declared as a model so that the control plane plans their memory before they run,
# and moves a model of the image worker off the card first. Measured on an RTX 5060 Laptop
# (8 December 2026): the cut and the drawing peak at 674 MiB of VRAM.
HEAD = Model(
    id="glaise-head",
    title="Glaise3D head projection",
    role="head",
    summary="Cuts the head of a character, draws it alone, and lays its redrawn picture back "
    "onto it, the eyelids smoothed where the YuNet face detector finds the eyes. Nothing to "
    "install.",
    licence=Licence(
        "Apache-2.0, with the YuNet face detector under MIT",
        "allowed",
        "https://www.apache.org/licenses/LICENSE-2.0",
    ),
    vram_mb=1024,
    ram_mb=6000,
    parked_ram_mb=0,
)
HEAD_DEVICE = "cuda"
# The projection of the picture onto a model that exists (`shape.project`, ADR 0060) is code too,
# declared as a model for the same reason. It fits the camera and projects onto the whole
# texture, where the head's jobs work on the head alone: more memory than they take. Measured on
# an RTX 5090 (9 December 2026): 3,232 MiB of VRAM at the peak on 930,000 triangles with a 4K
# texture, 1,634 MiB on 58,000 triangles with a 2K texture; the process peaked at 7,214 to
# 8,549 MiB of RAM, not counting a model parked in memory beside the job.
PROJECTION = Model(
    id="glaise-projection",
    title="Glaise3D picture projection",
    role="projection",
    summary="Projects the source picture onto a finished model, where the picture sees it. "
    "Nothing to install.",
    licence=Licence("Apache-2.0", "allowed", "https://www.apache.org/licenses/LICENSE-2.0"),
    vram_mb=4096,
    ram_mb=9000,
    parked_ram_mb=0,
)
PROJECTION_DEVICE = "cuda"
# The head topology study (ADR 0068) is code too, declared as a model for the same reason: its
# RAM is planned before it runs. It runs on the CPU. Measured on the lab's reference head (a GLB
# of 986,000 triangles, 14 December 2026): the preparation peaked at 1.8 GB of RAM in 19 s, the
# build at 0.8 GB in 8 s, beside the worker's own memory.
TOPOLOGY = Model(
    id="glaise-topology",
    title="Glaise3D head topology study",
    role="topology",
    summary="Makes an editable all-quad mesh of the head of a character, its edges following "
    "drawings of the image model, beside the model, which it never changes. Experimental. "
    "Nothing to install.",
    licence=Licence(
        "Apache-2.0, with libigl under MPL-2.0 and the YuNet face detector under MIT",
        "allowed",
        "https://www.apache.org/licenses/LICENSE-2.0",
    ),
    vram_mb=0,
    ram_mb=4000,
    parked_ram_mb=0,
)
SEED = {"minimum": 0, "maximum": 4294967295}
# The raw surface holds 10 million triangles on a 1024 grid and 24 million on a 1536 grid, so a
# budget above the all-round preset keeps real detail. The ceiling is the time of the UV layout,
# which grows faster than the budget: measured on an RTX 5090, a whole export took 40 s for
# 1 million triangles, 2 minutes for 2 million and 6 to 8 minutes for 4 million (190 MB), with
# no more memory than at 500,000.
FACES = {
    "minimum": 2_000,
    "maximum": 4_000_000,
    "description": "Target triangle count. Defaults to the preset's count.",
}
TEXTURE_SIZE = {
    "description": "Side of the square textures, in texels. Defaults to the preset's size."
}
SMOOTHING = {
    "minimum": 0,
    "maximum": 40,
    "description": "Smoothing passes on the mesh: they remove the grain of the voxels.",
}
SHARPNESS = {
    "minimum": 0.0,
    "maximum": 1.0,
    "description": "Strength of the sharpening of the base colour texture. 0 leaves it as it is.",
}
CRISP_METAL = {
    "description": (
        "Push an undecided metal map to metal or not metal: stylised subjects stop shining "
        "like chrome."
    )
}
REMOVE_HIDDEN_WALLS = {
    "description": (
        "Remove the triangles no camera around the model can see (the inner skin, what clothes "
        "cover): about half of them, which the visible surface then gets."
    )
}
LOOSE_PIECES = {
    "minimum": 0.0,
    "maximum": 0.02,
    "description": (
        "Loose pieces smaller than this share of the surface are removed. 0 removes only dust."
    ),
}
CLOSE_OPENINGS = {
    "description": (
        "Fill every opening left in the mesh, whatever its size: for a rig or a print. "
        "What is seen of the model does not change."
    )
}
GEOMETRY_STEPS = {
    "minimum": 4,
    "maximum": 50,
    "description": "Sampling steps of the geometry. Defaults to the model's own count (12).",
}
GEOMETRY_GUIDANCE = {
    "minimum": 1.0,
    "maximum": 12.0,
    "description": "How closely the geometry follows the picture. Defaults to the model's (7.5).",
}
REPROJECT = {
    "description": (
        "Project the cut-out source picture onto the texture where it sees the surface well: "
        "sharper colours on the side the picture shows."
    )
}

# The share of a generation's progress bar each part takes: (start, end).
PREPARING = (0.0, 0.05)
SAMPLING = (0.05, 0.60)
DECODING = (0.60, 0.68)
EXPORTING = (0.68, 1.0)
# The same for a repaint. Painting is most of it: about 25 s for both passes on an RTX 5090,
# where the rest takes a few seconds.
# The share of a repaint each painting takes: the base colour alone, or then the materials.
PAINTING_SPAN = (0.10, 0.78)
PAINTING_LABELS = {"albedo": "Painting the colours", "material": "Painting the materials"}
REPAINT_MODELS = (ULTRATEX.id, MV_ADAPTER.id)


@dataclass
class GenerateParams:
    image: str = field(
        metadata={
            "min_length": 1,
            "description": "Path of an image artefact, relative to the data directory.",
        }
    )
    cutout: CutoutId = field(
        default="birefnet",
        metadata={"description": "Background remover used for opaque images."},
    )
    # The side of the grid the model is sampled on: detail, time and memory all grow with it.
    resolution: Literal[512, 1024, 1536] = field(
        default=1024, metadata={"description": "Pixal3D uses 1024 when given 512."}
    )
    seed: int | None = field(default=None, metadata=SEED)
    preset: Literal["all_round", "game"] = field(
        default="all_round",
        metadata={
            "description": "Size of the file: 500k triangles and 4K textures, or 60k and 2K."
        },
    )
    faces: int | None = field(default=None, metadata=FACES)
    normal_map: bool = True
    straighten: bool = True
    reproject: bool = field(default=True, metadata=REPROJECT)
    texture_size: Literal[1024, 2048, 4096] | None = field(default=None, metadata=TEXTURE_SIZE)
    smoothing: int = field(default=0, metadata=SMOOTHING)
    sharpness: float = field(default=0.0, metadata=SHARPNESS)
    crisp_metal: bool = field(default=False, metadata=CRISP_METAL)
    remove_hidden_walls: bool = field(default=True, metadata=REMOVE_HIDDEN_WALLS)
    loose_pieces: float = field(default=0.001, metadata=LOOSE_PIECES)
    close_openings: bool = field(default=False, metadata=CLOSE_OPENINGS)
    rasteriser: RasteriserId = field(default=rasterise.OWN, metadata=RASTERISER)
    geometry_steps: int | None = field(default=None, metadata=GEOMETRY_STEPS)
    geometry_guidance: float | None = field(default=None, metadata=GEOMETRY_GUIDANCE)


@dataclass
class ExportParams:
    latent: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of a latent artefact of `shape.generate`, relative to the data directory."
            ),
        }
    )
    preset: Literal["all_round", "game"] = "all_round"
    faces: int | None = field(default=None, metadata=FACES)
    normal_map: bool = True
    straighten: bool = True
    reproject: bool = field(default=True, metadata=REPROJECT)
    texture_size: Literal[1024, 2048, 4096] | None = field(default=None, metadata=TEXTURE_SIZE)
    smoothing: int = field(default=0, metadata=SMOOTHING)
    sharpness: float = field(default=0.0, metadata=SHARPNESS)
    crisp_metal: bool = field(default=False, metadata=CRISP_METAL)
    remove_hidden_walls: bool = field(default=True, metadata=REMOVE_HIDDEN_WALLS)
    loose_pieces: float = field(default=0.001, metadata=LOOSE_PIECES)
    close_openings: bool = field(default=False, metadata=CLOSE_OPENINGS)
    rasteriser: RasteriserId = field(default=rasterise.OWN, metadata=RASTERISER)


@dataclass
class RepaintParams:
    # The model's path comes first in the order of the names: the control plane makes the job a
    # child of the job of the first parameter that names one of its files, and a repaint is a
    # new version of the model, not of the picture.
    source_model: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the 3D model to paint again (a GLB artefact), relative to the data "
                "directory."
            ),
        }
    )
    source_picture: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the picture the model was made from, relative to the data directory. "
                "An opaque picture is cut out first."
            ),
        }
    )
    materials: bool = field(
        default=True,
        metadata={"description": "Paint the metalness and roughness as well (8 more steps)."},
    )
    reproject: bool = field(default=True, metadata=REPROJECT)
    view_size: Literal[768, 1024, 1536, 2048] | None = field(
        default=None,
        metadata={
            "description": (
                "Side of each of the six painted views, in pixels: larger views give a sharper "
                "texture and need more GPU memory. UltraTex paints at 1024, 1536 or 2048, "
                "MV-Adapter at 768 or 1024. Left out, the painter's usual size: the first of "
                "its list."
            ),
        },
    )
    seed: int | None = field(default=None, metadata=SEED)
    rasteriser: RasteriserId = field(default=rasterise.OWN, metadata=RASTERISER)


@dataclass
class ProjectParams:
    # The model's path comes first, as in `RepaintParams` and for the same reason: the projection
    # is a new version of the model.
    source_model: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the 3D model to project the picture onto (a GLB artefact), relative to "
                "the data directory."
            ),
        }
    )
    source_picture: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the picture the model was made from, relative to the data directory. "
                "An opaque picture is cut out first."
            ),
        }
    )
    rasteriser: RasteriserId = field(default=rasterise.OWN, metadata=RASTERISER)


@dataclass
class HeadCutParams:
    source_model: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the character to cut (a GLB artefact of the shape worker), relative to "
                "the data directory. The cut-out source picture is read beside it."
            ),
        }
    )


@dataclass
class HeadProjectParams:
    head: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the `head.json` bundle of `image.head`, relative to the data directory: "
                "it names the model, its cut, the camera and the redrawn head."
            ),
        }
    )
    smooth_eyes: bool = field(
        default=True,
        metadata={
            "description": (
                "Smooth the relief of the eyelids where the redrawn picture shows the eyes, "
                "before the picture is laid (ADR 0062): the painted lashes then do not fall "
                "beside ridges of the mesh. Nothing in front of the tip of the nose moves."
            ),
        },
    )


@dataclass
class TopologyPrepareParams:
    model: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the 3D model whose head is studied (a GLB artefact), relative to the data "
                "directory. It is read, never changed."
            ),
        }
    )


@dataclass
class RingWindow:
    """Where a ring of quads is placed round a feature, in pixels of the 1024 px views."""

    name: str = field(
        metadata={
            "min_length": 1,
            "max_length": 40,
            "description": "The feature: left eye, right eye, left nostril, right nostril, "
            "mouth, left ear or right ear (left is the left of the front picture).",
        }
    )
    view: int = field(
        metadata={"minimum": 6, "maximum": 14, "description": "The view the window is drawn in."}
    )
    drawing: Literal["contour", "front", "cage"] = field(
        metadata={"description": "The drawing of that view whose contour the ring follows."}
    )
    centre: list[float] = field(
        metadata={"min_length": 2, "max_length": 2, "minimum": 0.0, "maximum": 1024.0}
    )
    axes: list[float] = field(
        metadata={
            "min_length": 2,
            "max_length": 2,
            "minimum": 1.0,
            "maximum": 512.0,
            "description": "The two half-axes of the ellipse of the window.",
        }
    )
    tilt: float = field(
        metadata={"minimum": -180.0, "maximum": 180.0, "description": "Its turn, in degrees."}
    )
    grid: list[int] = field(
        metadata={
            "min_length": 2,
            "max_length": 2,
            "minimum": 1,
            "maximum": 24,
            "description": "Quads across and down the grid in the middle of the patch.",
        }
    )
    scales: list[float] = field(
        metadata={
            "min_length": 1,
            "max_length": 12,
            "minimum": 0.05,
            "maximum": 4.0,
            "description": "The size of the middle grid, then of each ring round it, as shares "
            "of the window; they grow outwards.",
        }
    )
    disabled: bool = field(default=False, metadata={"description": "Leave this ring out."})
    # What the report says of a window, so that its windows can be sent back as they are.
    confidence: float | None = field(default=None, metadata={"description": "Ignored."})
    loops: int | None = field(default=None, metadata={"description": "Ignored."})

    def __post_init__(self) -> None:
        if any(b <= a for a, b in zip(self.scales, self.scales[1:], strict=False)):
            raise ValueError(f"`rings`: the scales of {self.name!r} must grow outwards")

    def window(self) -> dict[str, Any]:
        """The window as the study reads it."""
        keys = ("name", "view", "drawing", "centre", "axes", "tilt", "grid", "scales", "disabled")
        return {key: getattr(self, key) for key in keys}


@dataclass
class TopologyBuildParams:
    topology: str = field(
        metadata={
            "min_length": 1,
            "description": (
                "Path of the `topology.json` bundle of `image.topology`, relative to the data "
                "directory: it names the model, the prepared study and the drawings."
            ),
        }
    )
    rings: list[RingWindow] | None = field(
        default=None,
        metadata={
            "max_length": 12,
            "description": (
                "Ring windows to use instead of those proposed from the face: running the build "
                "again with moved, resized or turned-off windows applies a correction without "
                "the GPU."
            ),
        },
    )


class SamplingProgress:
    """Turns TRELLIS.2's sampling loops into one fraction that only grows.

    TRELLIS.2 samples the occupied voxels, then the shape, then the textures. At 1024 and 1536
    the shape is sampled twice: coarsely, then on the final grid. Each loop reports its own steps
    under its own name; this places them on a common scale by their usual share of the time.
    """

    STRUCTURE = "Sampling sparse structure"
    SHAPE = "Sampling shape SLat"
    TEXTURE = "Sampling texture SLat"
    LABELS = {
        STRUCTURE: "Sampling the structure",
        SHAPE: "Sampling the shape",
        TEXTURE: "Sampling the textures",
    }
    STAGES = {STRUCTURE: "structure", SHAPE: "shape", TEXTURE: "texture"}

    def __init__(self, resolution: int) -> None:
        shape_passes = 1 if resolution == 512 else 2
        # (name, weight) in the order they run. A shape pass costs about three structure passes.
        plan = [(self.STRUCTURE, 1.0)] + [(self.SHAPE, 3.0)] * shape_passes + [(self.TEXTURE, 3.0)]
        total = sum(weight for _, weight in plan)
        self._spans: list[tuple[str, float, float]] = []
        start = 0.0
        for name, weight in plan:
            self._spans.append((name, start, start + weight / total))
            start += weight / total
        self._current = -1

    def step(self, desc: str, done: int, total: int) -> tuple[str, str, float]:
        """Return (stage, label, fraction of the sampling done) for one report of a loop."""
        if done == 0 or self._current < 0:
            # A loop starts: it is the next one of the plan with that name.
            for index in range(self._current + 1, len(self._spans)):
                if self._spans[index][0] == desc:
                    self._current = index
                    break
        name, start, end = self._spans[max(self._current, 0)]
        share = done / total if total else 0.0
        return (
            self.STAGES.get(name, "sampling"),
            self.LABELS.get(name, "Sampling"),
            start + (end - start) * share,
        )


# TRELLIS.2 with its flows in INT8 ConvRot, for a machine with 8 GB of VRAM and 32 GB of RAM
# (ADR 0035). Measured on an RTX 5060 Laptop with 8 GB (6 December 2026) with
# scripts/gpu-memory-tiers.sh, under a VRAM budget of 5800 MiB and WSL 2 given 28 GB: 1024 grids
# peak at 5106 MiB of VRAM and 20916 MiB of RAM with either preset. A 1536 grid ran out of VRAM
# there, so this version works at 512 or 1024 (ADR 0052). The full need keeps the BF16 figure:
# on a large card PyTorch caches more, and nothing measured it.
INT8 = Model(
    id=INT8_ID,
    title="TRELLIS.2 4B INT8",
    role="shape",
    variant_of=MODEL_ID,
    variant="int8",
    download_mb=8260,
    summary="INT8 flows at 512 or 1024, for machines with 8 GB of VRAM and 32 GB of RAM.",
    licence=Licence(
        name="MIT, with DINOv3 under the DINOv3 License",
        commercial_use="conditional",
        url="https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m",
    ),
    vram_mb=15500,
    ram_mb=21000,
    parked_ram_mb=12500,
    reduced_vram_mb=5120,
    reduced_ram_mb=21000,
    repos=weights.INT8_REPOS,
)


class ShapeWorker(Worker):
    name = "shape"
    # Measured on an RTX 5090 (5 December 2026) with scripts/gpu-memory-tiers.sh, PyTorch capped
    # at the budget. The heaviest job, a 1536 grid exported with the all-round preset, peaks at
    # 9364 MiB of VRAM under a cap of 10800 MiB and fails for lack of memory under 6700 MiB;
    # left alone on a large card PyTorch reserves up to 15.6 GB for it, which is cache, not need.
    # Grids of 512 and 1024 peak at 5314 MiB with either preset: that is the reduced need, and a
    # 1536 grid asked under it ends with an out-of-memory error of its own. RAM: 37.0 GB at the
    # peak of a cold start, 19.6 GB at rest. The networks live in RAM and visit the GPU in turn,
    # so "parked" is simply the worker at rest.
    models = [
        Model(
            id=MODEL_ID,
            title="TRELLIS.2 4B",
            role="shape",
            download_mb=15650,
            summary="Generates textured 3D models from a single image.",
            # TRELLIS.2 itself is MIT. It reads the picture through DINOv3, which Meta gives
            # under its own licence: commercial use is allowed under that licence's conditions.
            # The model is reported with the stricter of the two.
            licence=Licence(
                name="MIT, with DINOv3 under the DINOv3 License",
                commercial_use="conditional",
                url="https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m",
            ),
            # The peak depends on the object: 7.5 to 13.0 GiB were measured on 2026-12-06 at the
            # default settings, and one job ran out of memory near 14.7 GiB beside a judge that
            # the lower figure used before had let stay on the card.
            vram_mb=15500,
            ram_mb=37500,
            parked_ram_mb=20000,
            reduced_vram_mb=5800,
            reduced_ram_mb=37500,
            # The reduced figure holds for grids of 512 and 1024 only. A 1536 grid is planned
            # with 9400 MiB, its measured 9364 rounded up (ADR 0040), so that it is refused at
            # once where it cannot run, and what else sits on the card is moved off first. The
            # INT8 version needs no such entry: it never works above 1024.
            needs=(
                Need(
                    "resolution",
                    1536,
                    vram_mb=15500,
                    ram_mb=37500,
                    reduced_vram_mb=9400,
                    reduced_ram_mb=37500,
                ),
            ),
            repos=weights.REPOS,
        ),
        INT8,
        pixal.PIXAL,
        BIREFNET,
        RMBG,
        ULTRATEX,
        MV_ADAPTER,
        HEAD,
        PROJECTION,
        TOPOLOGY,
        *RASTERISERS.values(),
    ]

    def __init__(
        self, backend: Any | None = None, find_weights: weights.FindWeights | None = None
    ) -> None:
        self.backend = backend or TrellisBackend()
        self._cutouts = Cutouts()
        self._backends = {
            MODEL_ID: (self.backend, find_weights or weights.ensure_weights),
            INT8_ID: (TrellisInt8Backend(), weights.ensure_int8_weights),
            pixal.PIXAL_ID: (pixal.PixalBackend(), weights.ensure_pixal_weights),
        }
        self._pipe: Any | None = None  # in RAM once loaded; its networks visit the GPU in turn
        # UltraTex or MV-Adapter, when one is the worker's model. The SDK keeps one model at a
        # time, so a painter never shares the worker with TRELLIS.2, Pixal3D or the other painter:
        # `unload` drops whichever is there.
        self._painter: Painter | None = None

    # ─── Memory operations ──────────────────────────────────────────────────────────────────────

    def load(self, model: Model, job: Job) -> None:
        if model.role == "cutout":
            self._cutouts.load(model.id, job)
            return
        if model.role in ("rasteriser", "head", "projection", "topology"):
            return  # code, not weights: there is nothing to bring into memory
        if model.role == "repaint":
            self._load_painter(model, job)
            return
        if model.id not in self._backends:
            raise InvalidParams(f"Unknown shape model {model.id!r}.")
        backend, find_weights = self._backends[model.id]
        if self._pipe is None:
            self.backend = backend
            job.progress("loading", "Looking for the model on disk", fraction=0.0)
            folders = find_weights(job)
            job.check()
            job.progress("loading", "Reading the model into memory", fraction=0.5)
            self._pipe = self.backend.open_pipeline(folders)
            job.check()
        torch_memory.cap_vram(self.vram_budget_mb)
        self.backend.to_gpu(self._pipe)
        job.progress("loading", "Model ready", fraction=1.0)

    def _load_painter(self, model: Model, job: Job) -> None:
        if self._painter is None:
            job.progress("loading", "Looking for the model on disk", fraction=0.0)
            painter: Painter
            if model.id == MV_ADAPTER.id:
                painter = mvadapter.Painter(mvadapter_folders())
            else:
                painter = ultratex.Painter(ultratex_folder())
            job.check()
            job.progress("loading", "Reading the model into memory", fraction=0.5)
            painter.open()
            self._painter = painter
            job.check()
        torch_memory.cap_vram(self.vram_budget_mb)
        self._painter.to("cuda")
        job.progress("loading", "Model ready", fraction=1.0)

    def on_config(self) -> None:
        torch_memory.cap_vram(self.vram_budget_mb)

    def park(self) -> None:
        if self._pipe is not None:
            self.backend.to_ram(self._pipe)
        if self._painter is not None:
            self._painter.to("cpu")
        # What the model held on the card is freed into PyTorch's cache, where only this process
        # can use it. The control plane parks a model to make room for another worker's: once
        # parked, it plans as if the card were free. Kept here, MV-Adapter's 9 GB made the image
        # worker run out of memory.
        torch_memory.empty_cache()

    def unload(self) -> None:
        self._cutouts.clear()
        pipe, self._pipe = self._pipe, None
        if pipe is not None:
            self.backend.to_ram(pipe)
        del pipe
        painter, self._painter = self._painter, None
        if painter is not None:
            painter.close()
        del painter
        gc.collect()
        gc.collect()  # a second pass frees what the first one's finalisers released
        torch_memory.empty_cache()

    def vram_used_mb(self) -> int:
        return torch_memory.reserved_mb()

    def reset_vram_peak(self) -> None:
        torch_memory.reset_peak()

    def vram_peak_mb(self) -> int:
        return torch_memory.peak_reserved_mb()

    # ─── The tasks ──────────────────────────────────────────────────────────────────────────────

    @task("shape.generate", title="Generate a 3D model", models=SHAPE_MODELS)
    def generate(self, params: GenerateParams, job: Job) -> Result:
        seed = params.seed if params.seed is not None else secrets.randbits(32)
        source = job.input_file(params.image, "image")
        require_rasteriser(params.rasteriser)

        job.progress("preparing", "Cutting out the subject", fraction=PREPARING[0])
        image = picture.open_picture(source)
        if not picture.is_cut_out(image):
            image = self._cutouts.cut(params.cutout, image, job)
        uses_pixal = job.model is not None and job.model.id == pixal.PIXAL_ID
        prepared = picture.frame_subject(image, pad=pixal.PAD if uses_pixal else 1.0)
        prepared_path = job.output_dir / "input.png"
        prepared.save(prepared_path, format="PNG")
        cut_out = picture.kept_cut_out(image)
        cut_out_path = job.output_dir / CUT_OUT_FILE
        cut_out.save(cut_out_path, format="PNG")
        job.check()

        # Pixal3D starts at 512 internally and always refines it in a second pass. The INT8
        # version of TRELLIS.2 runs out of VRAM on a 1536 grid on its 8 GB cards: it works at
        # 512 or 1024.
        resolution = params.resolution
        if job.model is not None and job.model.id == INT8_ID:
            resolution = min(1024, resolution)
        elif uses_pixal:
            resolution = max(1024, resolution)
        sampling = SamplingProgress(resolution)

        def on_step(desc: str, done: int, total: int) -> None:
            # Raises `Cancelled` when asked to: the sampling stops between two steps.
            stage, label, fraction = sampling.step(desc, done, total)
            job.progress(stage, label, step=done, total=total, fraction=_within(SAMPLING, fraction))

        try:
            mesh, latent = self.backend.generate(
                self._pipe,
                prepared,
                resolution,
                seed,
                on_step,
                geometry_sampling(params.geometry_steps, params.geometry_guidance),
            )
            job.progress("decoding", "Decoding the model", fraction=DECODING[1])
            latent_path = job.output_dir / "latent.npz"
            latent.save(latent_path)
            files, facts = self._export(mesh, latent.grid_size, params, job, EXPORTING, cut_out)
            del mesh
        finally:
            self.backend.release()

        return job.result(
            artefacts=[
                *files,
                job.artefact("latent", latent_path, "application/octet-stream"),
                job.artefact("input", prepared_path, "image/png"),
                job.artefact("cut_out", cut_out_path, "image/png"),
            ],
            metadata={
                "seed": seed,
                "resolution": latent.grid_size,
                "preset": params.preset,
                "source_image": params.image,
                **({"engine": latent.engine, "camera": latent.camera} if uses_pixal else {}),
                **facts,
            },
        )

    @task("shape.export", title="Export a 3D model again", models=SHAPE_MODELS)
    def export(self, params: ExportParams, job: Job) -> Result:
        source = job.input_file(params.latent, "latent")
        require_rasteriser(params.rasteriser)
        kept = _cut_out_beside(source)
        cut_out = kept if params.reproject else None
        try:
            job.progress("decoding", "Decoding the model", fraction=0.0)
            latent = _read_latent(source)
            mesh = self.backend.decode(self._pipe, latent)
            # Either engine can decode the latent. Its origin determines the mesh coordinates.
            if latent.engine == pixal.PIXAL_ID:
                pixal.to_internal(mesh, latent.grid_size)
            files, facts = self._export(mesh, latent.grid_size, params, job, (0.3, 1.0), cut_out)
            del mesh
        finally:
            self.backend.release()
        if kept is not None:
            files = [*files, _handed_on(kept, job)]
        return job.result(
            artefacts=files,
            metadata={
                "resolution": latent.grid_size,
                "preset": params.preset,
                "source_latent": params.latent,
                **facts,
            },
        )

    @task("shape.repaint", title="Paint a 3D model again from its picture", models=REPAINT_MODELS)
    def repaint(self, params: RepaintParams, job: Job) -> Result:
        seed = params.seed if params.seed is not None else secrets.randbits(32)
        source = job.input_file(params.source_model, "source_model")
        image = picture.open_picture(job.input_file(params.source_picture, "source_picture"))
        require_rasteriser(params.rasteriser)
        assert self._painter is not None  # the SDK loads the task's model before it runs
        try:
            side = view_side(self._painter, params.view_size)
        except ValueError as error:
            raise InvalidParams(f"`view_size`: {error}") from error

        job.progress("preparing", "Cutting out the subject", fraction=0.0)
        if not picture.is_cut_out(image):
            image = self._cutouts.cut(BIREFNET.id, image, job)
        cut_out = picture.kept_cut_out(image)
        job.check()

        def report(stage: str, label: str, fraction: float) -> None:
            job.progress(stage, label, fraction=fraction)

        names = [which.name for which in self._painter.passes(params.materials)]
        low, high = PAINTING_SPAN
        share = (high - low) / len(names)

        def on_step(name: str, done: int, total: int) -> None:
            # Raises `Cancelled` when asked to: the painting stops between two steps.
            start = low + share * names.index(name)
            fraction = _within((start, start + share), done / total)
            label = PAINTING_LABELS[name]
            job.progress("painting", label, step=done, total=total, fraction=fraction)

        options = Options(
            seed=seed, materials=params.materials, reproject=params.reproject, view_side=side
        )
        try:
            # The views of the painter, their bake onto the texture and the projection are all
            # drawn by the rasteriser asked for, as an export's are.
            with rasterise.drawing_with(params.rasteriser):
                repainted = repaint_glb(
                    source.read_bytes(),
                    cut_out,
                    self._painter,
                    options,
                    report,
                    on_step,
                    simplify=simplified,
                )
        except ValueError as error:
            raise InvalidParams(f"`source_model`: {error}") from error
        model_path = job.output_dir / "model.glb"
        model_path.write_bytes(repainted.glb)
        views_path = job.output_dir / "views.png"
        views_path.write_bytes(repainted.views)
        painted_path = job.output_dir / "painted.png"
        painted_path.write_bytes(repainted.painted)
        return job.result(
            artefacts=[
                job.artefact("model", model_path, "model/gltf-binary"),
                job.artefact("views", views_path, "image/png"),
                job.artefact("painted", painted_path, "image/png"),
                _handed_on(cut_out, job),
            ],
            metadata={
                "seed": seed,
                "source_model": params.source_model,
                "source_picture": params.source_picture,
                "rasteriser": params.rasteriser,
                **repainted.facts,
            },
        )

    @task("shape.project", title="Project the picture onto a 3D model", model=PROJECTION.id)
    def project(self, params: ProjectParams, job: Job) -> Result:
        source = job.input_file(params.source_model, "source_model")
        image = picture.open_picture(job.input_file(params.source_picture, "source_picture"))
        require_rasteriser(params.rasteriser)

        job.progress("preparing", "Cutting out the subject", fraction=0.0)
        if not picture.is_cut_out(image):
            image = self._cutouts.cut(BIREFNET.id, image, job)
        cut_out = picture.kept_cut_out(image)
        job.check()

        def report(stage: str, label: str, fraction: float) -> None:
            job.progress(stage, label, fraction=fraction)

        try:
            with rasterise.drawing_with(params.rasteriser):
                projected = project_glb(
                    source.read_bytes(), cut_out, PROJECTION_DEVICE, report, simplify=simplified
                )
        except ValueError as error:
            raise InvalidParams(f"`source_model`: {error}") from error
        model_path = job.output_dir / "model.glb"
        model_path.write_bytes(projected.glb)
        views_path = job.output_dir / "views.png"
        views_path.write_bytes(projected.views)
        return job.result(
            artefacts=[
                job.artefact("model", model_path, "model/gltf-binary"),
                job.artefact("views", views_path, "image/png"),
                _handed_on(cut_out, job),
            ],
            metadata={
                "source_model": params.source_model,
                "source_picture": params.source_picture,
                "rasteriser": params.rasteriser,
                **projected.facts,
            },
        )

    @task("shape.head_cut", title="Cut the head of a character", model=HEAD.id)
    def head_cut(self, params: HeadCutParams, job: Job) -> Result:
        source = job.input_file(params.source_model, "source_model")
        cut_out = _cut_out_beside(source)
        if cut_out is None:
            raise InvalidParams(
                f"`source_model`: no readable `{CUT_OUT_FILE}` beside it, so the camera of the "
                "picture cannot be found"
            )
        job.progress("cutting", "Cutting the head", fraction=0.0)
        try:
            model = glb.decode(source.read_bytes())
        except ValueError as error:
            raise InvalidParams(f"`source_model`: {error}") from error
        job.check()
        try:
            prepared = head.prepare(model, cut_out, HEAD_DEVICE, simplify=simplified)
        except ValueError as error:
            raise InvalidParams(f"`source_model`: {error}") from error
        job.progress("drawing", "Drawing the head", fraction=0.9)
        cut_path = job.output_dir / head.CUT_FILE
        cut_path.write_bytes(head.save_cut(prepared.cut, len(model.triangles)))
        render_path = job.output_dir / head.RENDER_FILE
        prepared.render.save(render_path, format="PNG")
        source_path = job.output_dir / head.SOURCE_FILE
        prepared.source.save(source_path, format="PNG")
        cut_file = job.artefact("head_cut", cut_path, "application/octet-stream")
        render = job.artefact("head_render", render_path, "image/png")
        source_head = job.artefact("head_source", source_path, "image/png")
        bundle = head.Bundle(
            model=params.source_model,
            cut=cut_file.path,
            render=render.path,
            camera=prepared.camera,
            neck_y=prepared.cut.neck_y,
            source=source_head.path,
        )
        bundle_path = job.output_dir / head.BUNDLE_FILE
        bundle_path.write_text(bundle.dumps(), encoding="utf-8")
        return job.result(
            artefacts=[
                job.artefact("head", bundle_path, "application/json"),
                render,
                source_head,
                cut_file,
            ],
            metadata={"source_model": params.source_model, **prepared.facts},
        )

    @task("shape.head_project", title="Lay the redrawn head onto the model", model=HEAD.id)
    def head_project(self, params: HeadProjectParams, job: Job) -> Result:
        try:
            bundle = head.Bundle.loads(
                job.input_file(params.head, "head").read_text(encoding="utf-8")
            )
        except (ValueError, UnicodeDecodeError) as error:
            raise InvalidParams(f"`head`: {error}") from error
        if bundle.picture is None:
            raise InvalidParams("`head`: the head was not redrawn yet (no `picture`)")
        model_file = job.input_file(bundle.model, "head.model")
        try:
            model = glb.decode(model_file.read_bytes())
            head_faces = head.load_head_faces(
                job.input_file(bundle.cut, "head.cut").read_bytes(), len(model.triangles)
            )
        # A cut that is not an archive (`BadZipFile`) or is empty (`EOFError`) is a wrong file too.
        except (ValueError, OSError, KeyError, EOFError, zipfile.BadZipFile) as error:
            raise InvalidParams(f"`head`: {error}") from error
        with (
            _input_picture(job, bundle.render, "head.render") as render,
            _input_picture(job, bundle.picture, "head.picture") as redrawn,
        ):
            laid = head.with_silhouette(redrawn, render)
        job.check()
        job.progress("projecting", "Laying the redrawn head onto the model", fraction=0.1)
        projected = head.project(
            model,
            head_faces,
            bundle.neck_y,
            bundle.camera,
            laid,
            HEAD_DEVICE,
            simplify=simplified,
            smooth_eyes=params.smooth_eyes,
            detector=face_detector() if params.smooth_eyes else None,
        )
        model_path = job.output_dir / "model.glb"
        model_path.write_bytes(projected.glb)
        views_path = job.output_dir / "views.png"
        views_path.write_bytes(projected.views)
        artefacts = [
            job.artefact("model", model_path, "model/gltf-binary"),
            job.artefact("views", views_path, "image/png"),
        ]
        # The cut reads the cut-out beside the model it cuts: it is there unless the folder of
        # that model changed since.
        cut_out = _cut_out_beside(model_file)
        if cut_out is not None:
            artefacts.append(_handed_on(cut_out, job))
        return job.result(
            artefacts=artefacts,
            metadata={
                "source_model": bundle.model,
                "head_picture": bundle.picture,
                **projected.facts,
            },
        )

    @task(
        "shape.topology_prepare",
        title="Prepare the topology study of a head",
        model=TOPOLOGY.id,
        lane="cpu",
    )
    def topology_prepare(self, params: TopologyPrepareParams, job: Job) -> Result:
        model_file = job.input_file(params.model, "model")
        try:
            model = glb.decode(model_file.read_bytes())
        except ValueError as error:
            raise InvalidParams(f"`model`: {error}") from error
        job.check()

        def report(stage: str, label: str, fraction: float) -> None:
            job.progress(stage, label, fraction=0.95 * fraction)

        # A study that cannot be made raises `StudyError`: the job fails with its sentence.
        prepared = topology_stages.prepare(model, params.model, face_detector(), report)
        job.progress("writing", "Writing the study", fraction=0.95)
        out = job.output_dir
        settings_path = out / topology_bundle.SETTINGS_FILE
        settings_path.write_text(json.dumps(prepared.settings, indent=1), encoding="utf-8")
        data_path = out / topology_bundle.DATA_FILE
        np.savez_compressed(data_path, **prepared.arrays())
        face_path = out / topology_bundle.FACE_FILE
        prepared.face.save(face_path, format="PNG")
        renders = {}
        for view, render in sorted(prepared.renders.items()):
            render_path = out / f"render_{view}.png"
            render.save(render_path, format="PNG")
            renders[view] = job.artefact("topology_render", render_path, "image/png")
        settings_file = job.artefact("topology_settings", settings_path, "application/json")
        data_file = job.artefact("topology_data", data_path, "application/octet-stream")
        face_file = job.artefact("topology_face", face_path, "image/png")
        bundle = topology_bundle.Bundle(
            model=params.model,
            settings=settings_file.path,
            data=data_file.path,
            face=face_file.path,
            requests=[
                topology_bundle.Request(role, view, renders[view].path, size)
                for role, view, size in topology_stages.REQUESTS
            ],
        )
        bundle_path = out / topology_bundle.BUNDLE_FILE
        bundle_path.write_text(bundle.dumps(), encoding="utf-8")
        return job.result(
            artefacts=[
                job.artefact("topology", bundle_path, "application/json"),
                settings_file,
                data_file,
                face_file,
                *renders.values(),
            ],
            metadata={"source_model": params.model, **prepared.facts},
        )

    @task(
        "shape.topology_build",
        title="Build the quad mesh of a head",
        model=TOPOLOGY.id,
        lane="cpu",
    )
    def topology_build(self, params: TopologyBuildParams, job: Job) -> Result:
        study, atlas, bundle = _topology_study(job, params.topology)
        rings = None
        if params.rings is not None:
            rings = [ring.window() for ring in params.rings]
            for index, ring in enumerate(rings):
                if (ring["drawing"], ring["view"]) not in study.drawings:
                    raise InvalidParams(
                        f"`rings[{index}]`: the bundle has no {ring['drawing']} drawing of "
                        f"view {ring['view']}"
                    )
        with _input_picture(job, bundle.face, "topology.face") as opened:
            face = opened.convert("RGB")
        model_file = job.input_file(bundle.model, "topology.model")
        try:
            model = glb.decode(model_file.read_bytes())
        except ValueError as error:
            raise InvalidParams(f"`topology.model`: {error}") from error
        job.progress("reading", "Reading the model", fraction=0.02)
        source = topology_source.from_glb(model)
        height = float(np.ptp(source.positions[:, 1]))
        del model

        def report(stage: str, label: str, fraction: float) -> None:
            job.progress(stage, label, fraction=0.05 + 0.9 * fraction)

        # A study that cannot be made raises `StudyError`: the job fails with its sentence. One
        # that other windows could save succeeds without a mesh: its report holds the reason
        # and the windows to correct.
        detector = face_detector() if rings is None else None
        built = topology_stages.build(study, atlas, source, face, detector, rings, report)
        out = job.output_dir
        mesh = []
        if built.obj is not None:
            mesh_path = out / "head_quads.obj"
            mesh_path.write_text(built.obj, encoding="utf-8")
            mesh.append(job.artefact("topology_mesh", mesh_path, "model/obj"))
        report_data = topology_stages.report_of(bundle.model, built, height)
        report_path = out / "topology_report.json"
        report_path.write_text(json.dumps(report_data, indent=1), encoding="utf-8")
        windows = []
        for view, picture_of_view in sorted(built.pictures.items()):
            path = out / f"windows_{view}.png"
            picture_of_view.save(path, format="PNG")
            windows.append(job.artefact("topology_windows", path, "image/png"))
        return job.result(
            artefacts=[
                *mesh,
                job.artefact("topology_report", report_path, "application/json"),
                *windows,
            ],
            metadata={
                "source_model": bundle.model,
                "quads": report_data["quads"],
                "valid": report_data["valid"],
                "refusal": built.refusal,
                "loops": len(report_data["loops"]),
                "distance_p95": report_data["distance_p95"],
                "proposed_rings": rings is None,
                "warnings": built.warnings,
            },
        )

    def _export(
        self,
        mesh: Any,
        grid_size: int,
        params: GenerateParams | ExportParams,
        job: Job,
        span: tuple[float, float],
        cut_out: Any = None,
    ) -> tuple[list[Any], dict[str, Any]]:
        """Write `model.glb` and the board of its views, `views.png`, in the job's folder.

        `cut_out` is the cut-out source picture to project onto the texture, if it is known.
        Returns the two artefacts and the facts of the export. Cancellation is honoured between
        two stages.
        """

        def report(stage: str, label: str, fraction: float) -> None:
            job.progress(stage, label, fraction=_within(span, fraction))

        preset = PRESETS[params.preset]
        if job.model is not None and job.model.id == INT8_ID:
            preset = replace(preset, remesh_grid_limit=INT8_REMESH_GRID_LIMIT)
        settings = replace(
            preset,
            faces=preset.faces if params.faces is None else params.faces,
            normal_map=params.normal_map,
            straighten=params.straighten,
            reproject=params.reproject,
            texture_size=params.texture_size or preset.texture_size,
            smoothing=params.smoothing,
            sharpness=params.sharpness,
            crisp_metal=params.crisp_metal,
            remove_hidden_walls=params.remove_hidden_walls,
            loose_pieces=params.loose_pieces,
            close_openings=params.close_openings,
        )
        with rasterise.drawing_with(params.rasteriser):
            exported = export_glb(mesh, grid_size, settings, report, cut_out=cut_out)
        exported.facts["rasteriser"] = params.rasteriser
        model_path = job.output_dir / "model.glb"
        model_path.write_bytes(exported.glb)
        views_path = job.output_dir / "views.png"
        views_path.write_bytes(exported.views)
        files = [
            job.artefact("model", model_path, "model/gltf-binary"),
            job.artefact("views", views_path, "image/png"),
        ]
        return files, exported.facts


def _topology_study(
    job: Job, path: str
) -> tuple[topology_study.Study, topology_atlas.Atlas, topology_bundle.Bundle]:
    """The study a bundle of `image.topology` names, with its drawings. Refuses the bundle of
    `shape.topology_prepare`, which has none yet."""
    try:
        bundle = topology_bundle.Bundle.loads(
            job.input_file(path, "topology").read_text(encoding="utf-8")
        )
    except (ValueError, UnicodeDecodeError) as error:
        raise InvalidParams(f"`topology`: {error}") from error
    if bundle.drawings is None:
        raise InvalidParams("`topology`: the image model has not drawn over it yet (no `drawings`)")
    try:
        settings = json.loads(
            job.input_file(bundle.settings, "topology.settings").read_text(encoding="utf-8")
        )
        with np.load(job.input_file(bundle.data, "topology.data"), allow_pickle=False) as data:
            depths = {
                int(key.removeprefix("depth_")): data[key]
                for key in data.files
                if key.startswith("depth_")
            }
            atlas = topology_atlas.Atlas(*(data[f"atlas_{key}"] for key in ("v", "t", "b", "uv")))
    # A data file that is not an archive (`BadZipFile`) or is empty (`EOFError`) is a wrong file.
    except (ValueError, OSError, KeyError, EOFError, zipfile.BadZipFile) as error:
        raise InvalidParams(f"`topology`: its study cannot be read: {error}") from error
    drawings = {
        (drawing.role, drawing.view): job.input_file(drawing.picture, "topology.drawings")
        for drawing in bundle.drawings
    }
    return topology_study.Study(settings, depths, drawings), atlas, bundle


def require_rasteriser(name: str) -> None:
    """Refuse, before any long work, a rasteriser that is not on this machine yet."""
    if name not in rasterise.installed():
        raise ModelMissing(
            "Download nvdiffrast in the Models window after accepting its licence (research and "
            "evaluation only), or choose the Glaise3D rasteriser."
        )


def geometry_sampling(steps: int | None, guidance: float | None) -> dict[str, Any]:
    """What a request changes in the sampling of the geometry; empty for the model's settings.

    The texture keeps the model's settings: the prototype tried more guidance there and got
    burnt colours on three pictures out of four.
    """
    changed: dict[str, Any] = {}
    if steps is not None:
        changed["steps"] = steps
    if guidance is not None:
        changed["guidance_strength"] = guidance
    return changed


def _read_latent(source: Path) -> Latent:
    """The latent of an earlier generation. A file that is not one is refused by its parameter."""
    try:
        return Latent.load(source)
    except (OSError, ValueError, KeyError, TypeError, EOFError, zipfile.BadZipFile) as error:
        # The error is not quoted: numpy answers a text file with the advice to load it without
        # the guard that keeps a file from running code.
        raise InvalidParams(f"`latent`: {source.name} is not a latent that can be read") from error


def _input_picture(job: Job, path: str, name: str) -> Any:
    """The picture a bundle names (`name` is its field, for the error message), read whole: a
    file cut short opens, and fails only when its pixels are read."""
    from PIL import Image

    file = job.input_file(path, name)
    image = None
    try:
        image = Image.open(file)
        image.load()
    except (OSError, ValueError) as error:
        if image is not None:
            image.close()
        raise InvalidParams(f"`{name}`: {file.name} is not a picture that can be read") from error
    return image


def _handed_on(cut_out: Any, job: Job) -> Any:
    """The cut-out source picture written beside the model of this job, as its `cut_out` artefact.

    The step after this one is given it by its role (a repaint, a projection), or reads it beside
    the model (the cut of a head): whatever wrote the model, the next step finds its picture.
    """
    path = job.output_dir / CUT_OUT_FILE
    cut_out.save(path, format="PNG")
    return job.artefact("cut_out", path, "image/png")


def _cut_out_beside(latent: Path) -> Any:
    """The cut-out source picture kept beside a latent or a model, or None.

    `latent` was already checked to be inside the data directory; the picture is read only if it
    is a plain file in the same folder (a symbolic link could lead anywhere).
    """
    from PIL import Image

    path = latent.with_name(CUT_OUT_FILE)
    if path.is_symlink() or not path.is_file():
        return None
    try:
        with Image.open(path) as image:
            return image.convert("RGBA")
    except (OSError, ValueError):
        log.warning("the cut-out beside %s cannot be read", latent.name, exc_info=True)
        return None


def _within(span: tuple[float, float], fraction: float) -> float:
    """Place a fraction of a part on the scale of the whole job."""
    low, high = span
    return low + (high - low) * min(max(fraction, 0.0), 1.0)


def face_detector() -> eyes.Detector | None:
    """YuNet, which finds the eyes of a redrawn head (ADR 0062), or None outside the image of the
    worker: the head is then laid without its eyelids smoothed, and its facts say why."""
    global _FACE_DETECTOR
    if _FACE_DETECTOR is None:
        if not eyes.YUNET_FILE.is_file():
            log.warning("no face detector at %s: the eyelids are not smoothed", eyes.YUNET_FILE)
            return None
        _FACE_DETECTOR = eyes.yunet(eyes.YUNET_FILE)
    return _FACE_DETECTOR


# Loaded once, on the first head that asks for it: 230 kB, on the CPU.
_FACE_DETECTOR: eyes.Detector | None = None
