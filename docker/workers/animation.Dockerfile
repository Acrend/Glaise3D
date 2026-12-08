# syntax=docker/dockerfile:1
# The animation worker: UniMate behind the Python worker SDK. Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# The image holds two Python environments (ADR 0021):
#
#   /opt/venv   the worker (Python 3.11): the SDK and numpy. It serves the protocol, prepares
#               the skeleton, and retouches and measures the clips.
#   /opt/tool   UniMate's own (Python 3.10, which uv brings): PyTorch, Blender as a module and
#               the rest of what it imports. The worker starts it as a child process for the
#               time of a job.
#
# The code in the image allows commercial use and redistribution (PyTorch: BSD; UniMate's code:
# MIT; Blender as a module: GPL, used as a separate program). The WEIGHTS of UniMate do not
# (CC BY-NC 4.0): they are not in the image, and the worker downloads them only when the user
# of the application asked for it.

# ── Build: the two virtual environments, exactly as locked, and UniMate's code ──
FROM python:3.11.18-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /src
ENV UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/opt/python
# The tool's environment first: it is large and changes rarely.
COPY workers/animation/tool/pyproject.toml workers/animation/tool/uv.lock workers/animation/tool/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv python install 3.10 \
 && UV_PROJECT_ENVIRONMENT=/opt/tool uv sync --project workers/animation/tool --frozen --no-dev \
      --python 3.10

# UniMate has no installer: its files are copied as they are, at a pinned commit (the one the
# prototype ran). Moving it is a change to test on a GPU.
ARG UNIMATE_REF=b78c7807df7cf4231d4e67f8d0ece29c5e11025b
ADD https://github.com/Friedrich-M/UniMate/archive/${UNIMATE_REF}.tar.gz /tmp/unimate.tar.gz
RUN mkdir /opt/unimate \
 && tar --extract --gzip --file /tmp/unimate.tar.gz --directory /opt/unimate --strip-components 1 \
 && test -f /opt/unimate/unimate/inference/sample.py \
 && rm /tmp/unimate.tar.gz

# `--no-editable` copies the packages into the environment: the sources are not needed to run.
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/rig/pyproject.toml workers/rig/
COPY workers/rig/src workers/rig/src
COPY workers/animation/pyproject.toml workers/animation/uv.lock workers/animation/
COPY workers/animation/src workers/animation/src
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never \
    uv sync --project workers/animation --frozen --no-dev --no-editable

# ── What runs ───────────────────────────────────────────────────────────────
FROM python:3.11.18-slim-trixie
# What Blender as a module loads even without a screen (OpenGL, X11 and their friends), and
# OpenMP. PyTorch's wheels bring every CUDA library they need.
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      libgl1 libegl1 libgles2 libglib2.0-0t64 libgomp1 libsm6 libice6 libx11-6 libxext6 \
      libxrender1 libxi6 libxfixes3 libxxf86vm1 libxkbcommon0 \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
COPY --from=build /opt/python /opt/python
COPY --from=build /opt/tool /opt/tool
COPY --from=build /opt/venv /opt/venv
COPY --from=build /opt/unimate /opt/unimate
COPY --chmod=755 docker/workers/blender-as-module.sh /usr/local/bin/blender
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
    PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER glaise
VOLUME ["/data", "/models"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_animation"]
