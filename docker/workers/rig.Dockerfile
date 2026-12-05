# syntax=docker/dockerfile:1
# The rig worker: SkinTokens behind the Python worker SDK. Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.gpu.yaml up     builds it on first use
#
# The image holds two Python environments (ADR 0021):
#
#   /opt/venv   the worker: the SDK, numpy and scipy. It serves the protocol and measures rigs.
#   /opt/tool   SkinTokens' own: PyTorch, Blender as a module, and the rest of what it imports.
#               The worker starts it as a child process for the time of a job.
#
# SkinTokens needs flash-attn, and no published wheel of it covers the RTX 30, 40 and 50 series
# at once: it is compiled here, once. Three stages:
#
#   flash    the CUDA toolkit and a compiler: builds the flash-attn wheel, fetches SkinTokens
#   build    a slim Python: the two locked environments, plus the wheel
#   (last)   what runs: the environments, SkinTokens' code and the libraries Blender asks for
#
# Everything in the image is under a licence that allows commercial use and redistribution
# (PyTorch and flash-attn: BSD; SkinTokens: MIT; Blender as a module: GPL, used as a separate
# program, never linked into the worker).

# ── flash-attn, compiled once for RTX 30, 40 and 50; SkinTokens' code ───────
FROM nvidia/cuda:12.8.1-devel-ubuntu24.04 AS flash
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
RUN apt-get update \
 && apt-get install --yes --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# flash-attn links against PyTorch, so it is compiled against the very version SkinTokens runs:
# the environment is the tool's own, from its lock file. Ubuntu has no Python 3.11 (the only
# one Blender 4.2 exists for): uv brings one, for this stage only.
WORKDIR /src
COPY workers/rig/tool/pyproject.toml workers/rig/tool/uv.lock workers/rig/tool/
ENV UV_PROJECT_ENVIRONMENT=/opt/build-venv \
    UV_PYTHON=3.11 \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_LINK_MODE=copy
# setuptools, wheel, ninja, packaging and psutil are what flash-attn's build script imports.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project workers/rig/tool --frozen --no-dev \
 && uv pip install --python /opt/build-venv/bin/python setuptools wheel ninja packaging psutil

# One kernel per GPU architecture: 8.0 code runs on the RTX 30 and 40 series (8.6 and 8.9), and
# 12.0 is the RTX 50 series. Without FORCE_BUILD the build script downloads a wheel instead.
ENV FLASH_ATTENTION_FORCE_BUILD=TRUE \
    FLASH_ATTN_CUDA_ARCHS="80;120" \
    CUDA_HOME=/usr/local/cuda \
    PATH=/opt/build-venv/bin:$PATH

# Pinned commits. flash-attn: the tag v2.8.3. SkinTokens: the commit the prototype ran.
# Moving one is a change to test on a GPU.
ARG FLASH_ATTN_REF=060c9188beec3a8b62b33a3bfa6d5d2d44975fab
ARG SKINTOKENS_REF=273b691d35989d71cd17ff2895fdc735097b92d1

# `git fetch <commit>` instead of `git clone`: only that commit is downloaded.
RUN git init --quiet /ext/flash-attention && cd /ext/flash-attention \
 && git fetch --quiet --depth 1 https://github.com/Dao-AILab/flash-attention.git "$FLASH_ATTN_REF" \
 && git checkout --quiet FETCH_HEAD && git submodule update --quiet --init --recursive --depth 1 \
 && uv build --wheel --no-build-isolation --python /opt/build-venv/bin/python --out-dir /wheels .

# SkinTokens has no installer: its files are copied as they are. Its helper that talks to
# Blender is a small HTTP server which listens on every network interface and reads Python
# objects from whoever connects; here it only ever talks to its parent, so it is bound to the
# loopback address. The build fails if upstream ever moves that line.
RUN git init --quiet /ext/SkinTokens && cd /ext/SkinTokens \
 && git fetch --quiet --depth 1 https://github.com/VAST-AI-Research/SkinTokens.git "$SKINTOKENS_REF" \
 && git checkout --quiet FETCH_HEAD \
 && grep -q "host='0.0.0.0'" src/server/bpy_server.py \
 && sed -i "s/host='0.0.0.0'/host='127.0.0.1'/" src/server/bpy_server.py \
 && ! grep -rq "0\.0\.0\.0" src demo.py bpy_server.py \
 && mkdir /code && cp -r demo.py bpy_server.py src configs LICENSE /code/

# ── Build: the two virtual environments, exactly as locked ──────────────────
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
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      libgl1 libegl1 libgles2 libglib2.0-0t64 libgomp1 libsm6 libice6 libx11-6 libxext6 \
      libxrender1 libxi6 libxfixes3 libxxf86vm1 libxkbcommon0 \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
COPY --from=build /opt/tool /opt/tool
COPY --from=build /opt/venv /opt/venv
COPY --from=flash /code /opt/skintokens
# Blender and a few libraries keep settings and caches under the home folder: it is /tmp, the
# only writable place besides the two volumes.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GLAISE_DATA_DIR=/data \
    HF_HOME=/models/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp/matplotlib \
    GRADIO_ANALYTICS_ENABLED=False \
    PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER glaise
VOLUME ["/data", "/models"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_rig"]
