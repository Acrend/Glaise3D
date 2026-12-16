# syntax=docker/dockerfile:1
# The rig worker: SkinTokens and UniRig behind the Python worker SDK. Build from the repo root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# The image holds three Python environments:
#
#   /opt/venv   the worker: the SDK, numpy and scipy. It serves the protocol and measures rigs.
#   /opt/tool   SkinTokens' own: PyTorch, Blender as a module, and the rest of what it imports.
#   /opt/unirig-tool   UniRig's environment, with its CUDA skinning dependencies.
# The worker starts the selected tool as a child process for the time of a job.
#
# Both tools need flash-attn. Its authors publish wheels with each release, and the one for
# PyTorch 2.7, Python 3.11 and the C++11 ABI is exactly what both tools run: it is downloaded,
# not compiled (ADR 0010 takes upstream wheels where they exist). Three stages, plus that file:
#
#   code     the tools' code, fetched at pinned commits, and the CUDA headers spconv needs
#   build    a slim Python: the locked environments, plus the flash-attn wheel
#   (last)   the environments, the tools' code and the libraries Blender and UniRig need
#
# Everything in the image is under a licence that allows commercial use and redistribution
# (PyTorch and flash-attn: BSD; SkinTokens and UniRig: MIT; Blender as a module: GPL, used as a separate
# program, never linked into the worker).

# ── flash-attn: the wheel of release v2.8.3, as its authors built it ──────────
# Built with CUDA 12.9 for sm_80, sm_90, sm_100 and sm_120: the 8.0 code runs on the RTX 30 and 40
# series (8.6 and 8.9), 12.0 is the RTX 50 series. Compiling it here took hours on a hosted
# runner and more memory than a 16 GB machine has. The checksum is the one GitHub publishes for
# the file: the build fails if it ever changes. The tools' PyTorch must stay 2.7 with the C++11
# ABI (both lock files): another version needs another wheel.
FROM scratch AS flash
ADD --checksum=sha256:cd1a45ebfc1731a13e55ad68e0c9ad92390ddfffba306f9222be67c6d5a805af \
    https://github.com/Dao-AILab/flash-attention/releases/download/v2.8.3/flash_attn-2.8.3%2Bcu12torch2.7cxx11abiTRUE-cp311-cp311-linux_x86_64.whl \
    /wheels/flash_attn-2.8.3+cu12torch2.7cxx11abiTRUE-cp311-cp311-linux_x86_64.whl

# ── Both tools' code ─────────────────────────────────────────────────────────
# The CUDA development image, for its headers: spconv compiles kernels with NVRTC at run time.
FROM nvidia/cuda:12.8.2-devel-ubuntu24.04 AS code
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Pinned commits: the ones the prototype ran. Moving one is a change to test on a GPU.
# `git fetch <commit>` instead of `git clone`: only that commit is downloaded. DL3064 reads
# "TOKEN" in the name of SkinTokens as a secret: it is a commit.
# hadolint ignore=DL3064
ARG SKINTOKENS_REF=273b691d35989d71cd17ff2895fdc735097b92d1
ARG UNIRIG_REF=6793c6640ff01c8fb389f3993434124bb43d2933

# SkinTokens has no installer: its files are copied as they are. Its helper that talks to
# Blender is a small HTTP server which listens on every network interface and reads Python
# objects from whoever connects; here it only ever talks to its parent, so it is bound to the
# loopback address. The build fails if upstream ever moves that line.
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/SkinTokens && cd /ext/SkinTokens \
 && git fetch --quiet --depth 1 https://github.com/VAST-AI-Research/SkinTokens.git "$SKINTOKENS_REF" \
 && git checkout --quiet FETCH_HEAD \
 && grep -q "host='0.0.0.0'" src/server/bpy_server.py \
 && sed -i "s/host='0.0.0.0'/host='127.0.0.1'/" src/server/bpy_server.py \
 && ! grep -rq "0\.0\.0\.0" src demo.py bpy_server.py \
 && mkdir /code && cp -r demo.py bpy_server.py src configs LICENSE /code/

# UniRig's task configs already name the local checkpoints. The worker supplies them and
# installs psutil in advance, so remove the upstream download and install from inference.
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/UniRig && cd /ext/UniRig \
 && git fetch --quiet --depth 1 https://github.com/VAST-AI-Research/UniRig.git "$UNIRIG_REF" \
 && git checkout --quiet FETCH_HEAD \
 && grep -q '^    resume_from_checkpoint = download(resume_from_checkpoint)$' run.py \
 && sed -i '/^from src.inference.download import download$/d; /^    resume_from_checkpoint = download(resume_from_checkpoint)$/d' run.py \
 && grep -q '^pip install psutil --quiet$' launch/inference/extract.sh \
 && sed -i '/^# ensure psutil is installed/,/^fi$/d' launch/inference/extract.sh \
 && mkdir /unirig-code && cp -r run.py launch src configs LICENSE /unirig-code/

# ── Build: the virtual environments, exactly as locked ─────────────────────
FROM python:3.11.18-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /src
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
# The tool's environment first: it is large and changes rarely. flash-attn's own dependencies
# are already in the lock file, hence `--no-deps`.
COPY workers/rig/tool/pyproject.toml workers/rig/tool/uv.lock workers/rig/tool/
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,from=flash,source=/wheels,target=/wheels \
    UV_PROJECT_ENVIRONMENT=/opt/tool uv sync --project workers/rig/tool --frozen --no-dev \
 && uv pip install --python /opt/tool/bin/python --no-deps /wheels/*.whl
COPY workers/rig/unirig-tool/pyproject.toml workers/rig/unirig-tool/uv.lock workers/rig/unirig-tool/
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,from=flash,source=/wheels,target=/wheels \
    UV_PROJECT_ENVIRONMENT=/opt/unirig-tool uv sync --project workers/rig/unirig-tool --locked --no-dev \
 && uv pip install --python /opt/unirig-tool/bin/python --no-deps /wheels/*.whl
# `--no-editable` copies the packages into the environment: the sources are not needed to run.
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/rig/pyproject.toml workers/rig/uv.lock workers/rig/
COPY workers/rig/src workers/rig/src
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_PROJECT_ENVIRONMENT=/opt/venv uv sync --project workers/rig --frozen --no-dev --no-editable

# ── What runs ───────────────────────────────────────────────────────────────
FROM python:3.11.18-slim-trixie
# What Blender as a module loads even without a screen (OpenGL, X11 and their friends), and
# OpenMP. PyTorch's wheels bring every CUDA library they need.
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      libgl1 libegl1 libgles2 libglib2.0-0t64 libgomp1 libsm6 libice6 libx11-6 libxext6 \
      libxrender1 libxi6 libxfixes3 libxxf86vm1 libxkbcommon0 libusb-1.0-0 libidn2-0 \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
COPY --from=build /opt/tool /opt/tool
COPY --from=build /opt/unirig-tool /opt/unirig-tool
COPY --from=build /opt/venv /opt/venv
COPY --from=code /code /opt/skintokens
COPY --from=code /unirig-code /opt/unirig
# spconv uses NVRTC for GPUs outside its prebuilt kernels, including Blackwell.
COPY --from=code /usr/local/cuda-12.8/targets/x86_64-linux/include /usr/local/cuda/include
# Blender and a few libraries keep settings and caches under the home folder: it is /tmp, the
# only writable place besides the two volumes.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GLAISE_WORKER_LISTEN=0.0.0.0:8000 \
    GLAISE_DATA_DIR=/data \
    HF_HOME=/models/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp/matplotlib \
    GRADIO_ANALYTICS_ENABLED=False \
    PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics
USER 10001
VOLUME ["/data", "/models"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_rig"]
