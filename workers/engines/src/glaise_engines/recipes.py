"""What each worker's engine is made of, and how its worker is started from it.

An engine is everything a worker needs to run that is not the worker's own code: Python, the
locked packages (PyTorch, the CUDA libraries), the files compiled for it, and programs it starts
(llama.cpp's server). Each worker's image is the recipe written for Docker; this is the same
recipe for a plain folder of the user's machine (ADR 0063). A change to one of the worker
Dockerfiles that adds a file or a variable has to be made here too.

Paths in `Launch` are written with three placeholders, replaced by the control plane when it
starts the worker, because two of them change from one start to the next (an AppImage is
mounted at a new path each time):

    {engine}   the folder of this engine
    {workers}  the folder that holds the code of the workers, shipped with the application
    {models}   the folder of the model files
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class File:
    """A file published by its authors, pinned by its SHA-256 (the one GitHub shows for it)."""

    url: str
    sha256: str


@dataclass(frozen=True)
class Environment:
    """A Python environment of the engine, installed by uv exactly as a lock file says."""

    folder: str  # inside the engine
    project: str  # inside the workers folder: where pyproject.toml and uv.lock are
    python: str
    extras: tuple[str, ...] = ()
    # Packages of this repository: the control plane puts their code on the path instead, so
    # that a new version of the application never needs a new engine.
    ours: tuple[str, ...] = ()
    wheels: tuple[File, ...] = ()  # installed on top, without their dependencies


@dataclass(frozen=True)
class Archive:
    """A tar archive unpacked into a folder of the engine, keeping only some of its files."""

    file: File
    folder: str
    strip: int = 0  # leading path components to drop
    keep: tuple[str, ...] = ()  # glob patterns of the names kept; all when empty


@dataclass(frozen=True)
class Launch:
    """How the control plane starts the worker from its engine."""

    module: str
    python: str  # the environment the worker runs in
    python_path: tuple[str, ...]
    path: tuple[str, ...] = ()  # put before the PATH of the control plane
    library_path: tuple[str, ...] = ()  # LD_LIBRARY_PATH
    env: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Recipe:
    worker: str
    environments: tuple[Environment, ...]
    launch: Launch
    archives: tuple[Archive, ...] = ()
    # Built for Glaise3D and published with each release: compiled wheels and prepared code
    # (see `parts` in install.py).
    parts: bool = False
    # Small programs written into the engine: name inside the engine, then content.
    scripts: tuple[tuple[str, str], ...] = ()
    # Symbolic links made in the engine: name inside the engine, then what it points to.
    links: tuple[tuple[str, str], ...] = ()


# What every worker reads from its environment, as each image sets it.
COMMON = {
    "PYTHONUNBUFFERED": "1",
    "HF_HOME": "{models}/huggingface",
    "HF_HUB_DISABLE_TELEMETRY": "1",
}
# PyTorch's allocator, as in the images of the workers that run PyTorch.
TORCH = {"PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}


def _code(worker: str, *more: str) -> tuple[str, ...]:
    """The path of the SDK and of the worker's own code, in the application's folder."""
    return ("{workers}/sdk/src", *(f"{{workers}}/{name}/src" for name in (*more, worker)))


def _site(environment: str, python: str) -> str:
    return f"{{engine}}/{environment}/lib/python{python}/site-packages"


# ── llama.cpp, the judge's server (docker/workers/judge.Dockerfile) ─────────────────────────────
LLAMA = Archive(
    File(
        "https://github.com/ggml-org/llama.cpp/releases/download/b12722/"
        "llama-b12722-bin-ubuntu-cuda-12.8-x64.tar.gz",
        "98bd142911d8efa1da39819e74bc9443d99c8e0d7125fde435b75e26c253fee3",
    ),
    folder="llama",
    strip=1,
    keep=("llama-server", "lib*.so*", "LICENSE"),
)

# ── Wheels their authors publish (docker/workers/shape.Dockerfile, rig.Dockerfile) ─────────────
NATTEN = File(
    "https://github.com/SHI-Labs/NATTEN/releases/download/v0.21.6/"
    "natten-0.21.6%2Btorch2110cu128-cp312-cp312-linux_x86_64.whl",
    "b68ed41344b1f55e2b52fd54fc6a5849604f1ab929e221935051bce5351f24f4",
)
FLASH_ATTN = File(
    "https://github.com/Dao-AILab/flash-attention/releases/download/v2.8.3/"
    "flash_attn-2.8.3%2Bcu12torch2.7cxx11abiTRUE-cp311-cp311-linux_x86_64.whl",
    "cd1a45ebfc1731a13e55ad68e0c9ad92390ddfffba306f9222be67c6d5a805af",
)

# spconv, in UniRig, compiles kernels for the RTX 50 series at run time. It finds the CUDA
# headers through `which nvcc`, two folders up, or else in /usr/local/cuda, which the image has.
# The engine has the headers (from the rig parts) and the CUDA runtime (from PyTorch's wheels),
# but no compiler: this stands for `nvcc` so that the lookup finds them. It is never run.
NVCC_STAND_IN = """#!/bin/sh
echo "this engine has no CUDA compiler: only the CUDA headers, for spconv's run-time kernels" >&2
exit 1
"""

# UniMate runs `blender -b -P script.py -- arguments`; the engine has Blender as a module (bpy),
# not as a program. Same script as docker/workers/blender-as-module.sh (a test compares them).
BLENDER_AS_MODULE = """#!/bin/sh
# UniMate applies a movement to a model by running `blender -b -P script.py -- arguments`.
# The image has Blender as a Python module (bpy), not as a program: this stands for the
# program, and runs the same script with the Python that has the module: the image's, or the
# one an engine installed without Docker names (ADR 0063).
script=""
while [ $# -gt 0 ]; do
  case "$1" in
    -b | --background) shift ;;
    --python-exit-code) shift 2 ;;
    -P | --python)
      script="$2"
      shift 2
      ;;
    --) break ;;
    *) shift ;;
  esac
done
if [ -z "$script" ]; then
  echo "blender (as a module): no script given with -P" >&2
  exit 2
fi
exec "${GLAISE_UNIMATE_PYTHON:-/opt/tool/bin/python}" "$script" "$@"
"""

RECIPES = {
    recipe.worker: recipe
    for recipe in (
        Recipe(
            worker="assembly",
            environments=(Environment("venv", "assembly", "3.12", ours=("glaise-worker",)),),
            launch=Launch("glaise_assembly", "venv", _code("assembly"), env=dict(COMMON)),
        ),
        Recipe(
            worker="judge",
            environments=(
                # `native`: the CUDA libraries the image takes from its base, for llama.cpp.
                Environment("venv", "judge", "3.12", extras=("native",), ours=("glaise-worker",)),
            ),
            archives=(LLAMA,),
            launch=Launch(
                "glaise_judge",
                "venv",
                _code("judge"),
                path=("{engine}/llama",),
                library_path=(
                    "{engine}/llama",
                    f"{_site('venv', '3.12')}/nvidia/cuda_runtime/lib",
                    f"{_site('venv', '3.12')}/nvidia/cublas/lib",
                ),
                env=dict(COMMON),
            ),
        ),
        Recipe(
            worker="image",
            environments=(Environment("venv", "image", "3.12", ours=("glaise-worker",)),),
            launch=Launch("glaise_image", "venv", _code("image"), env={**COMMON, **TORCH}),
        ),
        Recipe(
            worker="shape",
            environments=(
                Environment(
                    "venv",
                    "shape",
                    "3.12",
                    extras=("gpu",),
                    ours=("glaise-worker",),
                    wheels=(NATTEN,),
                ),
            ),
            parts=True,
            launch=Launch(
                "glaise_shape",
                "venv",
                (
                    *_code("shape"),
                    # Code that has no installer, copied as it is (the image's /opt and
                    # site-packages).
                    "{engine}/code/trellis2",
                    "{engine}/code/pixal3d",
                    "{engine}/code/ultratex",
                    "{engine}/code/mvadapter",
                ),
                env={
                    **COMMON,
                    **TORCH,
                    "ATTN_BACKEND": "sdpa",
                    "NAF_DIR": "{engine}/code/naf",
                    "TORCH_HOME": "{models}/torch",
                    "SPARSE_CONV_BACKEND": "flex_gemm",
                    "FLEX_GEMM_AUTOTUNE_CACHE_PATH": "{engine}/cache/flex_gemm/autotune_cache.json",
                    "CUBLAS_WORKSPACE_CONFIG": ":4096:8",
                },
            ),
        ),
        Recipe(
            worker="rig",
            environments=(
                Environment("venv", "rig", "3.11", ours=("glaise-worker",)),
                Environment("skintokens", "rig/tool", "3.11", wheels=(FLASH_ATTN,)),
                Environment("unirig", "rig/unirig-tool", "3.11", wheels=(FLASH_ATTN,)),
            ),
            parts=True,
            scripts=(("cuda/bin/nvcc", NVCC_STAND_IN),),
            links=(
                (
                    "cuda/lib/libcudart.so",
                    "../../unirig/lib/python3.11/site-packages/nvidia/cuda_runtime/lib/"
                    "libcudart.so.12",
                ),
            ),
            launch=Launch(
                "glaise_rig",
                "venv",
                _code("rig"),
                path=("{engine}/cuda/bin",),
                env={
                    **COMMON,
                    **TORCH,
                    "GLAISE_SKINTOKENS_PYTHON": "{engine}/skintokens/bin/python",
                    "GLAISE_SKINTOKENS_CODE": "{engine}/code/skintokens",
                    "GLAISE_UNIRIG_BIN": "{engine}/unirig/bin",
                    "GLAISE_UNIRIG_CODE": "{engine}/code/unirig",
                    "GRADIO_ANALYTICS_ENABLED": "False",
                },
            ),
        ),
        Recipe(
            worker="animation",
            environments=(
                Environment("venv", "animation", "3.11", ours=("glaise-worker", "glaise-rig")),
                Environment("unimate", "animation/tool", "3.10"),
            ),
            parts=True,
            scripts=(("unimate/bin/blender", BLENDER_AS_MODULE),),
            launch=Launch(
                "glaise_animation",
                "venv",
                _code("animation", "rig"),
                env={
                    **COMMON,
                    **TORCH,
                    "GLAISE_UNIMATE_PYTHON": "{engine}/unimate/bin/python",
                    "GLAISE_UNIMATE_CODE": "{engine}/code/unimate",
                },
            ),
        ),
    )
}
