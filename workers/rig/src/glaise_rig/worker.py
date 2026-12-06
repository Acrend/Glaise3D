"""The rig worker: a skeleton and skin weights for a 3D model.

SkinTokens and UniRig run as child processes in their own Python environments. Nothing stays
in memory between two jobs and there is no parked state.

    disk --job--> GPU (in the child process) --end of the job--> nothing

What a job does: draw one rig per try, try to smooth the weights of each, measure them and
keep the best, then write the FBX beside the GLB (see `finish.py` for the rules).
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from glaise_worker import Job, Licence, Model, Result, Worker, task

from . import finish, skintokens, unirig, weights

log = logging.getLogger(__name__)

MODEL_ID = "skintokens"
MAX_SEED = 2**32 - 1
RIG_FILE = "rig.glb"
FBX_FILE = "rig.fbx"
GLB_TYPE = "model/gltf-binary"
# FBX has no registered media type: a browser is told it is a file to save.
FBX_TYPE = "application/octet-stream"


@dataclass(kw_only=True)
class RigOptions:
    tries: int = field(
        default=1,
        metadata={
            "minimum": 1,
            "maximum": 3,
            "description": "How many rigs are drawn; the one with the fewest measured defects "
            "is kept",
        },
    )
    seed: int | None = field(
        default=None,
        metadata={
            "minimum": 0,
            "maximum": MAX_SEED,
            "description": "Same seed, same model, same tries: the same rig",
        },
    )


@dataclass
class RigParams(RigOptions):
    model: str


@dataclass
class GenerateParams(RigOptions):
    # The SDK reserves `model` for model selection. The control plane translates older GLB inputs.
    source_model: str = field(
        metadata={"description": "Path of the GLB model, in the data directory"}
    )


class RigWorker(Worker):
    name = "rig"
    # The model lives in a child process, so the SDK cannot measure it: these figures were
    # measured from outside on an RTX 5090, with a margin. A rig took 3.1 GB of GPU memory
    # whatever the model and the number of tries, and the container 4.9 GB of RAM for a model
    # of 56,000 triangles, 6.8 GB for one of 480,000.
    models = [
        Model(
            id=MODEL_ID,
            title="SkinTokens",
            licence=Licence(
                name="MIT",
                commercial_use="allowed",
                url="https://github.com/VAST-AI-Research/SkinTokens",
            ),
            vram_mb=4000,
            ram_mb=8000,
            parked_ram_mb=0,
            download_mb=1560,
            repos=(weights.SKINTOKENS, weights.LANGUAGE_MODEL),
            role="rig",
            summary="Draws the skeleton and skin weights in one pass.",
        ),
        unirig.MODEL,
    ]

    def __init__(self, tool: Any = skintokens, find_weights: Any | None = None) -> None:
        self._tool = tool
        self._find_weights = find_weights or weights.ensure_weights
        self._weights: weights.Weights | None = None
        self._unirig_weights: unirig.Weights | None = None

    # ─── Memory operations ──────────────────────────────────────────────────────────────────────

    def load(self, model: Model, job: Job) -> None:
        """Nothing is loaded here: the child process of each job reads the weights itself.

        What `load` makes sure of is that the files are on disk, downloading them the first time.
        """
        job.progress("loading", "Looking for the model on disk", fraction=0.0)
        if model.id == unirig.MODEL.id:
            self._unirig_weights = unirig.ensure_weights(job)
        else:
            self._weights = self._find_weights(job)
        job.progress("loading", "Model files ready", fraction=1.0)

    def park(self) -> None:
        """There is nothing in memory between two jobs."""

    def unload(self) -> None:
        """Forget the last model's file paths when the SDK releases it."""
        self._weights = None
        self._unirig_weights = None

    # ─── The task ───────────────────────────────────────────────────────────────────────────────

    @task(
        "rig.generate",
        title="Give a 3D model a skeleton and skin weights",
        models=(MODEL_ID, unirig.MODEL.id),
    )
    def generate(self, params: GenerateParams, job: Job) -> Result:
        return self._rig(params.source_model, params, job, input_name="source_model")

    def rig(self, params: RigParams, job: Job) -> Result:
        return self._rig(params.model, params, job, input_name="model")

    def _rig(self, source_name: str, params: RigOptions, job: Job, *, input_name: str) -> Result:
        source = job.input_file(source_name, input_name)
        seed = params.seed if params.seed is not None else _seed_of(job.id)
        job.output_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="glaise-rig-") as folder:
            work = Path(folder)
            if job.model and job.model.id == unirig.MODEL.id:
                uni_files = self._unirig_weights or unirig.ensure_weights(job)
                drawn = unirig.draw(source, params.tries, seed, uni_files, work, job)
            else:
                files = self._weights or self._find_weights(job)
                drawn = self._draw(source, params.tries, seed, files, work, job)
            kept, passes, scores = self._choose(drawn, work, job)

            rig_file = job.output_dir / RIG_FILE
            shutil.copyfile(kept.path, rig_file)
            job.progress("writing", "Writing the FBX file", fraction=0.92)
            fbx_file = job.output_dir / FBX_FILE
            self._tool.run(
                self._tool.fbx_command(rig_file, fbx_file), work, job.check, name="The FBX export"
            )

        metadata: dict[str, Any] = {
            "bone_count": finish.bone_count(rig_file),
            "tries": len(drawn),
            "scores": scores,
            "smoothing_passes": passes,
            "seed": seed,
            "source_model": source_name,
        }
        if kept.measures:
            metadata["measures"] = kept.measures
        job.progress("writing", "Rig written", fraction=1.0)
        return job.result(
            artefacts=[
                job.artefact("rig", rig_file, GLB_TYPE),
                job.artefact("fbx", fbx_file, FBX_TYPE),
            ],
            metadata=metadata,
        )

    def _draw(
        self, source: Path, tries: int, seed: int, files: weights.Weights, work: Path, job: Job
    ) -> list[Path]:
        """Run SkinTokens once on as many copies of the model as there are tries."""
        inputs, outputs = work / "in", work / "out"
        inputs.mkdir()
        outputs.mkdir()
        for number in range(1, tries + 1):
            shutil.copyfile(source, inputs / f"try{number}.glb")
        folder = self._tool.run_folder(work, files)

        done = 0

        def follow(line: str) -> None:
            # Called from the thread that reads the child: it only counts. The job's own thread
            # reports, in `report` below, where a cancellation may be raised.
            nonlocal done
            if line.startswith((self._tool.EXPORTED, self._tool.FAILED)):
                done += 1

        def report() -> None:
            label = (
                "Finding the skeleton and the skin weights"
                if tries == 1
                else f"Finding the skeleton and the skin weights (try {min(done + 1, tries)} "
                f"of {tries})"
            )
            # The weights are read first (about as long as one rig), then one rig after another.
            job.progress(
                "rigging",
                label,
                step=done,
                total=tries,
                fraction=0.75 * (done + 0.5) / (tries + 0.5),
            )

        self._tool.run(self._tool.command(inputs, outputs, seed), folder, report, follow)
        drawn = sorted(outputs.glob("try*.glb"))
        if not drawn:
            raise RuntimeError("SkinTokens ended without writing a rig")
        return drawn

    def _choose(
        self, drawn: list[Path], work: Path, job: Job
    ) -> tuple[finish.Measured, int, list[float | None]]:
        """Retouch each rig, then keep the best: the rig, its smoothing passes, every score."""
        finished: list[tuple[finish.Measured, int]] = []
        for number, path in enumerate(drawn):
            job.progress(
                "measuring",
                "Measuring the rig and smoothing its skin weights",
                step=number,
                total=len(drawn),
                fraction=0.75 + 0.15 * number / len(drawn),
            )
            if finish.bone_count(path) == 0:
                log.warning("%s has no skeleton: left out", path.name)
                continue
            finished.append(finish.smoothed(finish.measured(path), work))
        if not finished:
            title = job.model.title if job.model else "SkinTokens"
            raise RuntimeError(f"{title} wrote a model without a skeleton")
        kept = finish.best_of([rig for rig, _ in finished])
        passes = next(passes for rig, passes in finished if rig is kept)
        return kept, passes, [rig.score for rig, _ in finished]


def _seed_of(job_id: str) -> int:
    """A seed for a job that asked for none: the same for a job, different between jobs."""
    return sum(ord(c) * 31**i for i, c in enumerate(job_id)) % (MAX_SEED + 1)
