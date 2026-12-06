"""What the tests of the animation worker share: a fake UniMate, a job, a worker.

The fake stands for `glaise_animation.unimate`: same functions, and a `run` that writes what
the real commands write (an annotation, a verdict, clips, an FBX) without any model.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from rigs import write_rig

from glaise_animation.weights import Weights
from glaise_animation.worker import AnimationWorker
from glaise_worker import Job
from glaise_worker.protocol import Progress

FBX_HEADER = b"Kaydara FBX Binary  \x00"


class FakeTool:
    """UniMate without UniMate.

    `clips` says what each batch draws: a list of batches, each a list of `write_rig` options
    (one clip per entry, whatever the number of tries asked for). The last batch is drawn again
    when more batches are asked for than listed. Every command run is recorded in `commands`.
    """

    CHARACTER = "character"

    def __init__(
        self,
        clips: list[list[dict[str, Any]]] | None = None,
        fits: bool = True,
        bones: int = 3,
    ) -> None:
        self.clips = clips or [[{"sway": 0.6}]]
        self.fits = fits
        self.bones = bones
        self.commands: list[list[str]] = []
        self.names: list[str] = []
        self.batches = 0
        # Set by a test to do something in the middle of a command (cancel the job, say).
        self.during: Any = None

    def run_folder(self, work: Path, weights: Weights) -> Path:
        folder = work / "unimate"
        folder.mkdir()
        return folder

    def prepare_command(self, rig: Path, asset: Path, run: Path, annotation: Path | None) -> list:
        return ["prepare", str(rig), str(asset), str(run), str(annotation or "")]

    def sample_command(
        self,
        run: Path,
        asset: Path,
        prompt: str,
        tries: int,
        seed: int,
        samples: Path,
        guidance: float | None = None,
    ) -> list:
        return ["sample", str(run), str(asset), prompt, str(tries), str(seed), str(samples),
                str(guidance or "")]  # fmt: skip

    def bake_command(self, samples: Path, animated: Path) -> list:
        return ["bake", str(samples), str(animated)]

    def fbx_command(self, source: Path, target: Path) -> list:
        return ["fbx", str(source), str(target)]

    def run(
        self,
        command: list[str],
        cwd: Path,
        check: Any,
        on_line: Any = None,
        name: str = "UniMate",
    ) -> None:
        self.commands.append(command)
        self.names.append(name)
        if self.during:
            self.during(command)
        check()
        step = command[0]
        if step == "prepare":
            asset = Path(command[2])
            asset.mkdir(exist_ok=True)
            if not command[4]:
                joints = [
                    {"index": i, "raw": f"bone{i}", "label": "Bone"} for i in range(self.bones)
                ]
                (asset / "annotation.json").write_text(json.dumps({"joints": joints}))
            else:
                verdict = {"fits": self.fits, "max_joints": 70}
                summary = {"n_joints": self.bones + 2, "model_joint_limit": verdict}
                (asset / "summary.json").write_text(json.dumps(summary))
        elif step == "sample":
            Path(command[6]).mkdir()
        elif step == "bake":
            animated = Path(command[2])
            animated.mkdir()
            batch = self.clips[min(self.batches, len(self.clips) - 1)]
            self.batches += 1
            for number, options in enumerate(batch):
                write_rig(animated / f"clip_{number}.glb", bones=self.bones, **options)
        elif step == "fbx":
            Path(command[2]).write_bytes(FBX_HEADER)

    def steps(self) -> list[str]:
        """The first word of each command run, in order."""
        return [command[0] for command in self.commands]


def make_job(
    tmp_path: Path, cancel: threading.Event | None = None, job_id: str = "j"
) -> tuple[Job, list[Progress]]:
    """A job whose data directory is `tmp_path`, and the progress it reports."""
    seen: list[Progress] = []
    output = tmp_path / "jobs" / job_id
    output.mkdir(parents=True, exist_ok=True)
    return Job(job_id, tmp_path, output, cancel or threading.Event(), seen.append), seen


def make_worker(tool: FakeTool, find_weights: Any = None) -> AnimationWorker:
    """A worker on the fake tool, whose weights are found without any download."""
    found = find_weights or (lambda job, download: Weights(Path("/models/run"), Path("/models/t5")))
    return AnimationWorker(tool=tool, find_weights=found)


@pytest.fixture
def tool() -> FakeTool:
    return FakeTool()


@pytest.fixture
def worker(tool: FakeTool) -> AnimationWorker:
    return make_worker(tool)


@pytest.fixture
def rig(tmp_path: Path) -> str:
    """A rigged model in the data directory; the value is its path relative to it."""
    write_rig(tmp_path / "jobs" / "source" / "rig.glb")
    return "jobs/source/rig.glb"
