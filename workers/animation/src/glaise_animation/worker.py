"""The animation worker: a clip for a rigged 3D model, from a sentence.

One model (UniMate), one task. UniMate is a set of command lines with their own Python
environment: they run as child processes for the time of a job (see `unimate.py`), so nothing
stays in memory between two jobs and there is no parked state.

Its weights forbid commercial use (CC BY-NC 4.0). They are not in the image, and a job fetches
them only when its `download` parameter says the user agreed; otherwise it fails with
`model_missing`, which the interface turns into a question (ADR 0021).

Two more tasks need no model and run on the CPU: `cloth.garment` cuts a garment to the body
of a rig and `cloth.simulate` drapes garments on a clip, with Blender's cloth solver
(see `cloth.py`). The GPU task `cloth.nedo` uses the bundled NeDO checkpoint.

What an animation job does: reduce the skeleton to what UniMate accepts, let UniMate name the
bones and correct the names from the geometry, draw one movement per try, apply each to the
model, retouch and measure the clips, keep the best, and write its FBX beside the GLB (see
`clips.py` for the rules).
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from glaise_rig import finish
from glaise_worker import Job, Licence, Model, Result, Worker, task

from . import clips, cloth, skeleton, unimate, weights

log = logging.getLogger(__name__)

MODEL_ID = "unimate"
MAX_SEED = 2**32 - 1
CLIP_FILE = "animation.glb"
FBX_FILE = "animation.fbx"
GLB_TYPE = "model/gltf-binary"
# FBX has no registered media type: a browser is told it is a file to save.
FBX_TYPE = "application/octet-stream"
# UniMate accepts 70 joints at most, two of which it adds itself.
MAX_BONES = 68


@dataclass
class AnimationParams:
    rig: str = field(metadata={"description": "Path of the rigged GLB, in the data directory"})
    prompt: str = field(
        metadata={
            "min_length": 1,
            "max_length": 500,
            "description": "The movement, in English: 'walks forward, then waves'",
        }
    )
    tries: int = field(
        default=1,
        metadata={
            "minimum": 1,
            "maximum": 4,
            "description": "How many clips are drawn; the one with the fewest measured defects "
            "is kept",
        },
    )
    seed: int | None = field(
        default=None,
        metadata={
            "minimum": 0,
            "maximum": MAX_SEED,
            "description": "Same seed, same rig, same sentence, same tries: the same clip",
        },
    )
    loop: bool = field(
        default=False,
        metadata={"description": "Cut the clip to its cycle, so that it repeats without a jolt"},
    )
    download: bool = field(
        default=False,
        metadata={
            "description": "Allow this job to download the model, whose licence forbids "
            "commercial use. Without it, a job fails with `model_missing` when the files are "
            "not on the machine"
        },
    )


class AnimationWorker(Worker):
    name = "animation"
    # The model lives in a child process, so the SDK cannot measure it: these figures are
    # declared. See docs/architecture/performance.md for the measurements behind them.
    models = [
        Model(
            id=MODEL_ID,
            title="UniMate",
            licence=Licence(
                name="CC BY-NC 4.0",
                commercial_use="forbidden",
                url="https://creativecommons.org/licenses/by-nc/4.0/",
            ),
            vram_mb=2500,
            ram_mb=6000,
            parked_ram_mb=0,
            repos=(weights.UNIMATE, weights.TEXT_ENCODER),
        )
    ]

    def __init__(
        self, tool: Any = unimate, find_weights: Any | None = None, cloth_run: Any = None
    ) -> None:
        self._tool = tool
        self._find_weights = find_weights or weights.ensure_weights
        # How the Blender script of the clothes is run: a child process, or a fake in tests.
        self._cloth_run = cloth_run

    # ─── Memory operations ──────────────────────────────────────────────────────────────────────

    def load(self, model: Model, job: Job) -> None:
        """Nothing is loaded and nothing is fetched here.

        The child processes of a job read the weights themselves, and only a job knows whether
        the user agreed to a download: the task looks for the files, not this.
        """

    def park(self) -> None:
        """There is nothing in memory between two jobs."""

    def unload(self) -> None:
        """There is nothing in memory between two jobs."""

    # ─── The task ───────────────────────────────────────────────────────────────────────────────

    @task("animation.generate", title="Animate a rigged model from a sentence", model=MODEL_ID)
    def animate(self, params: AnimationParams, job: Job) -> Result:
        source = job.input_file(params.rig, "rig")
        files = self._find_weights(job, params.download)
        seed = params.seed if params.seed is not None else _seed_of(job.id)
        job.output_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="glaise-animation-") as folder:
            work = Path(folder)
            run_folder = self._tool.run_folder(work, files)
            job.progress("preparing", "Reading the skeleton", fraction=0.02)
            asset, merged = self._prepare(source, files, work, run_folder, job)

            drawn = self._draw(params, seed, None, files, asset, work, run_folder, job, 0.15, 0.75)
            best = clips.best_of(drawn)
            if clips.is_stuck(params.prompt, best):
                log.info("the movement stays on the spot: a second batch, with a stronger guidance")
                # Another seed, within the range UniMate's seeding (numpy's among others) takes.
                again = (seed + len(drawn)) % (MAX_SEED + 1)
                drawn += self._draw(
                    params, again, clips.STRONG_GUIDANCE, files, asset, work,
                    run_folder, job, 0.75, 0.90,
                )  # fmt: skip
                best = clips.best_of(drawn)

            clip_file = job.output_dir / CLIP_FILE
            shutil.copyfile(best.path, clip_file)
            job.progress("writing", "Writing the FBX file", fraction=0.92)
            fbx_file = job.output_dir / FBX_FILE
            self._tool.run(
                self._tool.fbx_command(clip_file, fbx_file), work, job.check, name="The FBX export"
            )

        metadata: dict[str, Any] = {
            "duration_s": (best.measures or {}).get("duration_s"),
            "bone_count": finish.bone_count(clip_file),
            "tries": len(drawn),
            "scores": [clip.score if clip.measures else None for clip in drawn],
            "seed": seed,
            "loop": params.loop,
            "source_rig": params.rig,
        }
        if merged:
            metadata["bones_merged"] = merged
        if best.measures:
            metadata["measures"] = best.measures
        if best.retouches:
            metadata["retouches"] = best.retouches
        job.progress("writing", "Clip written", fraction=1.0)
        return job.result(
            artefacts=[
                job.artefact("animation", clip_file, GLB_TYPE),
                job.artefact("fbx", fbx_file, FBX_TYPE),
            ],
            metadata=metadata,
        )

    @task("cloth.garment", title="Cut a garment to the body of a rigged model", lane="cpu")
    def garment(self, params: cloth.GarmentParams, job: Job) -> Result:
        artefacts, metadata = cloth.cut_garment(params, job, self._cloth_run)
        return job.result(artefacts=artefacts, metadata=metadata)

    @task("cloth.simulate", title="Simulate garments on a clip", lane="cpu")
    def simulate(self, params: cloth.SimulateParams, job: Job) -> Result:
        artefacts, metadata = cloth.simulate(params, job, self._cloth_run)
        return job.result(artefacts=artefacts, metadata=metadata)

    @task("cloth.nedo", title="Simulate garments with NeDO", lane="gpu")
    def nedo(self, params: cloth.SimulateParams, job: Job) -> Result:
        artefacts, metadata = cloth.simulate(params, job, self._cloth_run, method="nedo")
        return job.result(artefacts=artefacts, metadata=metadata)

    def _prepare(
        self, source: Path, files: weights.Weights, work: Path, run_folder: Path, job: Job
    ) -> tuple[Path, int]:
        """Make of the rig what UniMate animates. Returns the asset and the bones merged away."""
        rig = work / f"{self._tool.CHARACTER}.glb"
        merged = skeleton.limit_bones(source, rig, MAX_BONES)["merged"]
        asset = work / "asset"
        tool = self._tool
        tool.run(tool.prepare_command(rig, asset, files.run, None), run_folder, job.check)
        annotation = asset / "annotation.json"
        log.info("annotation: %s", skeleton.fix_annotation(annotation, rig))
        job.progress("preparing", "Preparing the skeleton for the animation", fraction=0.08)
        tool.run(tool.prepare_command(rig, asset, files.run, annotation), run_folder, job.check)
        _check_fits(asset)
        return asset, merged

    def _draw(
        self,
        params: AnimationParams,
        seed: int,
        guidance: float | None,
        files: weights.Weights,
        asset: Path,
        work: Path,
        run_folder: Path,
        job: Job,
        start: float,
        end: float,
    ) -> list[clips.Clip]:
        """One batch of tries: draw the movements, apply them, retouch and measure the clips."""

        def at(share: float) -> float:
            return start + (end - start) * share

        tool = self._tool
        batch = "strong" if guidance else "first"
        samples, animated = work / f"samples-{batch}", work / f"animated-{batch}"
        label = "Drawing the movement" if not guidance else "Drawing again, following the sentence"
        if params.tries > 1:
            label += f" ({params.tries} tries)"
        job.progress("animating", label, fraction=at(0.0))
        tool.run(
            tool.sample_command(
                files.run, asset, params.prompt, params.tries, seed, samples, guidance
            ),
            run_folder,
            job.check,
        )
        job.progress("baking", "Applying the movement to the model", fraction=at(0.55))
        tool.run(tool.bake_command(samples, animated), run_folder, job.check, name="Blender")
        files_drawn = sorted(animated.rglob("*.glb"))
        if not files_drawn:
            raise RuntimeError("UniMate ended without writing a clip")
        drawn = []
        for number, path in enumerate(files_drawn):
            job.progress(
                "measuring",
                "Retouching and measuring the clip",
                step=number,
                total=len(files_drawn),
                fraction=at(0.80 + 0.20 * number / len(files_drawn)),
            )
            drawn.append(clips.finished(path, params.prompt, params.loop))
        return drawn


def _check_fits(asset: Path) -> None:
    """Refuse a skeleton UniMate says it cannot animate, with its own figures."""
    try:
        summary = json.loads((asset / "summary.json").read_text())
    except (OSError, ValueError):
        return  # no verdict to read: UniMate itself will say if something is wrong
    limit = summary.get("model_joint_limit") or {}
    if limit.get("fits") is False:
        raise RuntimeError(
            f"This skeleton has {summary.get('n_joints')} joints after preparation and UniMate "
            f"accepts {limit.get('max_joints')} at most."
        )


def _seed_of(job_id: str) -> int:
    """A seed for a job that asked for none: the same for a job, different between jobs."""
    return sum(ord(c) * 31**i for i, c in enumerate(job_id)) % (MAX_SEED + 1)
