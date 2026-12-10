"""UniMate as child processes: read a skeleton, draw movements for it, apply them to the model.

UniMate is a set of command lines with its own Python environment (`/opt/tool`, see
docker/workers/animation.Dockerfile). They live for the time of one job: their memory is
certainly free afterwards, and nothing of their code is imported here (ADR 0021).

Three steps, each a command:

  prepare   reads the rig and writes an "asset": the skeleton with a name for each bone, and
            the model in the frame UniMate works in. It is run twice: once to name the bones,
            once to build the asset from the names this worker corrected (`skeleton.py`).
  sample    draws one movement per try from the sentence, for that skeleton.
  bake      applies each movement to the model with Blender and writes a GLB and an FBX.

The code is read-only in the image and UniMate writes beside it, so each job gets a folder of
links to the code and to the text encoder, and runs there.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from glaise_rig import skintokens
from glaise_worker import child

from .weights import TEXT_ENCODER, Weights

# Where the image puts them; an engine installed without Docker says where it put them (ADR 0063).
TOOL_PYTHON = Path(os.environ.get("GLAISE_UNIMATE_PYTHON") or "/opt/tool/bin/python")
CODE = Path(os.environ.get("GLAISE_UNIMATE_CODE") or "/opt/unimate")
# What UniMate reads from its own folder.
CODE_ENTRIES = ("assets", "configs", "data_process", "scripts", "unimate")
# Drawing four movements takes about 35 s, weights read included, and Blender 3 to 4 s per
# clip. Beyond this the process is stuck, not slow.
TIMEOUT_S = 1800
# The name UniMate gives to what it writes for one character.
CHARACTER = "character"


def run_folder(work: Path, weights: Weights, code: Path = CODE) -> Path:
    """A folder that looks like UniMate's own, where it can write, with the text encoder."""
    folder = work / "unimate"
    folder.mkdir()
    for entry in CODE_ENTRIES:
        (folder / entry).symlink_to(code / entry)
    # UniMate asks for its text encoder by its name on the Hub, which only resolves offline
    # for a download that was not pinned to a revision. A folder of that name is read first.
    encoder = folder / TEXT_ENCODER.id
    encoder.parent.mkdir()
    encoder.symlink_to(weights.text_encoder)
    return folder


def prepare_command(
    rig: Path, asset: Path, run: Path, annotation: Path | None, python: Path = TOOL_PYTHON
) -> list[str]:
    """Name the bones of `rig` (no `annotation`), or build the asset from a corrected one."""
    command = [
        str(python), "-m", "data_process.rig_preprocess", "run",
        "--input", str(rig),
        "--output_dir", str(asset),
        "--name", CHARACTER,
        "--exp_dir", str(run),
    ]  # fmt: skip
    if annotation is None:
        # Its own rules, then stop: the names are checked here before anything is built.
        return [*command, "--annotate", "rule", "--review", "--no_preview"]
    return [*command, "--annotation", str(annotation)]


def sample_command(
    run: Path,
    asset: Path,
    prompt: str,
    tries: int,
    seed: int,
    samples: Path,
    guidance: float | None = None,
    python: Path = TOOL_PYTHON,
) -> list[str]:
    """Draw `tries` movements for the sentence. `guidance` is how hard the sentence is followed."""
    command = [
        str(python), "-m", "unimate.inference.sample",
        "--exp_dir", str(run),
        "--asset", str(asset),
        "--prompt", prompt,
        "--num_repetitions", str(tries),
        "--seed", str(seed),
        "--output_dir", str(samples),
        # The movement alone: no preview video.
        "--only_save_motion",
    ]  # fmt: skip
    if guidance is not None:
        command += ["--cfg_scale", str(guidance)]
    return command


def bake_command(samples: Path, animated: Path) -> list[str]:
    """Apply every movement of `samples` to the model; one GLB and one FBX each in `animated`."""
    return ["bash", "scripts/run_animate_motion.sh", str(samples), str(animated)]


def fbx_command(source: Path, target: Path, python: Path = TOOL_PYTHON) -> list[str]:
    """Write a GLB again as FBX, with the script the rig worker uses."""
    return skintokens.fbx_command(source, target, python)


def run(
    command: list[str],
    cwd: Path,
    check: Callable[[], None],
    on_line: Callable[[str], None] | None = None,
    name: str = "UniMate",
) -> None:
    """Run a command of the tool's environment to its end; `check` may raise to stop it."""
    env = {
        # UniMate's scripts call `python` and `blender` by name: the tool's own Python first.
        # The image has a `blender` that runs a script with Blender as a module.
        # Without a PATH of the worker, or with an empty one, the default: an empty entry is the
        # current folder.
        "PATH": f"{TOOL_PYTHON.parent}{os.pathsep}{os.environ.get('PATH') or os.defpath}",
        # Everything the tool reads is on disk before it starts (`weights.py`): a file it would
        # fetch by itself is a mistake to see, not a download to wait for. This matters more
        # here than elsewhere: the weights may only be fetched when the user agreed.
        "HF_HUB_OFFLINE": "1",
    }
    child.run(command, cwd, check, name=name, on_line=on_line, env=env, timeout_s=TIMEOUT_S)
