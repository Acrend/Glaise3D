"""UniRig as child processes: generate a skeleton, skin it, then rig the textured GLB."""

from __future__ import annotations

import logging
import os
import shutil
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from glaise_worker import Job, Licence, Model, child, weights
from glaise_worker.weights import Repo

log = logging.getLogger(__name__)

# Where the image puts them; an engine installed without Docker says where it put them (ADR 0063).
TOOL_BIN = Path(os.environ.get("GLAISE_UNIRIG_BIN") or "/opt/unirig-tool/bin")
CUDA_PACKAGES = TOOL_BIN.parent / "lib/python3.11/site-packages/nvidia"
CODE = Path(os.environ.get("GLAISE_UNIRIG_CODE") or "/opt/unirig")
CODE_ENTRIES = ("run.py", "launch", "src", "configs")

# The checkpoints contain Python objects. Use the exact snapshot the prototype cached.
CHECKPOINTS = Repo(
    "VAST-AI/UniRig",
    files=(
        "skeleton/articulation-xl_quantization_256/model.ckpt",
        "skin/articulation-xl/model.ckpt",
    ),
    revision="36842e2b5947e9e60f89275b83208c8e74071c63",
)
# The skeleton constructs its transformer from this configuration and uses UniRig's weights.
OPT_CONFIG = Repo(
    "facebook/opt-350m",
    files=("config.json",),
    revision="08ab08cc4b72ff5593870b5d527cf4230323703c",
)

MODEL = Model(
    id="unirig",
    title="UniRig",
    licence=Licence(
        name="MIT", commercial_use="allowed", url="https://huggingface.co/VAST-AI/UniRig"
    ),
    # Prototype bench/pics.py, rig-unirig: rig worker peak of 5.18 GiB VRAM and 7.08 GiB RSS.
    # Round up with headroom. The full pipeline's peak includes the preceding closed export.
    vram_mb=6000,
    ram_mb=8000,
    parked_ram_mb=0,
    download_mb=5546,
    repos=(CHECKPOINTS, OPT_CONFIG),
    role="rig",
    summary="Draws the skeleton and skin weights in separate passes.",
)


@dataclass(frozen=True)
class Weights:
    checkpoints: Path
    opt_config: Path


def ensure_weights(job: Job) -> Weights:
    checkpoints, opt_config = weights.ensure(job, MODEL.repos)
    return Weights(checkpoints, opt_config)


def run_folder(folder: Path, files: Weights, code: Path = CODE) -> None:
    """Keep UniRig's scratch files per try and link to its pinned code and model files."""
    (folder / "facebook").mkdir(parents=True)
    for entry in CODE_ENTRIES:
        (folder / entry).symlink_to(code / entry)
    (folder / "experiments").symlink_to(files.checkpoints)
    # AutoConfig recognizes this relative model ID as a local directory.
    (folder / "facebook" / "opt-350m").symlink_to(files.opt_config)


def draw(source: Path, tries: int, seed: int, files: Weights, work: Path, job: Job) -> list[Path]:
    drawn: list[Path] = []
    for attempt in range(tries):
        job.check()
        folder = work / f"unirig-{attempt + 1}"
        run_folder(folder, files)
        shutil.copyfile(source, folder / "model.glb")
        try:
            drawn.append(_draw_once(folder, (seed + attempt) % 2**32, attempt, tries, job))
        except child.ChildFailed as error:
            if not drawn and attempt == tries - 1:
                raise
            log.warning("UniRig try %d failed: %s", attempt + 1, error)
    return drawn


def _draw_once(folder: Path, seed: int, attempt: int, tries: int, job: Job) -> Path:
    # The upstream scripts expand their arguments through Bash. Only fixed relative filenames
    # enter the commands, even when the user's GLB path contains spaces or shell characters.
    mesh, skeleton, skin, rig = "./model.glb", "./skeleton.fbx", "./skin.fbx", "./rig.glb"
    tag = f" (try {attempt + 1} of {tries})" if tries > 1 else ""
    for script, stage, label, fraction, args, output in (
        ("generate_skeleton", "skeleton", "Finding the skeleton", 0.10,
         ["--input", mesh, "--output", skeleton, "--seed", str(seed)], skeleton),
        ("generate_skin", "skin", "Finding the skin weights", 0.50,
         ["--input", skeleton, "--output", skin, "--seed", str(seed)], skin),
        ("merge", "merge", "Transferring the rig to the textured GLB", 0.85,
         ["--source", skin, "--target", mesh, "--output", rig], rig),
    ):  # fmt: skip
        job.progress(
            stage,
            label + tag,
            step=attempt,
            total=tries,
            fraction=0.75 * (attempt + fraction) / tries,
        )
        _run(["bash", f"launch/inference/{script}.sh", *args], folder, output, label, job)
    return folder / rig


def _run(command: list[str], folder: Path, output: str, label: str, job: Job) -> None:
    tail: deque[str] = deque(maxlen=3)

    def record(line: str) -> None:
        if line.strip() != "done":
            tail.append(line)

    child.run(
        command,
        folder,
        job.check,
        name=f"UniRig: {label}",
        on_line=record,
        env={
            "PATH": f"{TOOL_BIN}{os.pathsep}{os.environ.get('PATH', os.defpath)}",
            # spconv can compile kernels during inference. Expose the CUDA 12.8 libraries
            # from PyTorch's wheels so NVRTC can compile for Blackwell.
            "CUMM_CUDA_VERSION": "12.8",
            "LD_LIBRARY_PATH": os.pathsep.join(
                filter(
                    None,
                    (
                        str(CUDA_PACKAGES / "cuda_runtime/lib"),
                        str(CUDA_PACKAGES / "cuda_nvrtc/lib"),
                        os.environ.get("LD_LIBRARY_PATH"),
                    ),
                )
            ),
            # PyTorch 2.6 and later reject the Python Box objects in these pinned checkpoints
            # by default. UniRig needs them to restore the model configuration.
            "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD": "1",
            "HF_HUB_OFFLINE": "1",
        },
    )
    job.check()
    # Upstream's shell scripts can exit successfully after an inference or export error.
    if not (folder / output).is_file():
        detail = " / ".join(tail)[-500:]
        raise child.ChildFailed(
            f"UniRig: {label} produced no {Path(output).name}. {detail}".rstrip()
        )
