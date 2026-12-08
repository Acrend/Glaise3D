# syntax=docker/dockerfile:1
# The judge worker: a local vision model that reviews results, on the Python worker SDK.
# Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# The model runs in llama.cpp's own server, which the worker starts when the model is loaded and
# stops when it is unloaded (ADR 0019). It is the Linux build llama.cpp publishes for CUDA 12.8,
# which covers the three GPU generations Glaise3D targets: nothing is compiled (ADR 0010, ADR
# 0053). Four stages:
#
#   llama    the published build, unpacked: `llama-server` and the libraries beside it
#   deps     the locked Python environment, without the worker and the SDK: decided by the lock
#            file alone, so a change of our code does not reinstall it
#   ours     the worker and the SDK as two wheels
#   (last)   what runs: the CUDA runtime libraries, `llama-server`, the environment, then our two
#            packages in a layer of their own
#
# llama.cpp is under the MIT licence. The base image brings NVIDIA's CUDA runtime libraries, under
# NVIDIA's own licence: the other workers get the same libraries from PyTorch's wheels.

# ── llama.cpp: the build its authors publish, for RTX 30, 40 and 50 ─────────
# Release b12722, the one the prototype ran its judge on for weeks. Moving it is a change to test
# on a GPU. Upstream builds it with CUDA 12.8 and ships device code for, among others, 8.6 (the
# RTX 30 series), 8.9 (the RTX 40 series) and 12.0 (the RTX 50 series); what it links against
# (cuBLAS, the CUDA runtime, OpenSSL, OpenMP) is in the run stage. The checksum is the one GitHub
# publishes for the file: the build fails if it ever changes. Only `llama-server`, its libraries
# and the licence are kept, not the other programs of the release.
FROM nvidia/cuda:12.8.1-runtime-ubuntu24.04 AS llama
ADD --checksum=sha256:98bd142911d8efa1da39819e74bc9443d99c8e0d7125fde435b75e26c253fee3 \
    https://github.com/ggml-org/llama.cpp/releases/download/b12722/llama-b12722-bin-ubuntu-cuda-12.8-x64.tar.gz \
    /tmp/llama.tar.gz
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN mkdir /tmp/llama /opt/llama \
 && tar -xzf /tmp/llama.tar.gz -C /tmp/llama --strip-components=1 \
 && cd /tmp/llama && cp -a llama-server lib*.so* LICENSE /opt/llama/

# ── Dependencies: the virtual environment, exactly as locked ───────────────
# Same distribution as the run stage, so that the environment finds its Python there.
FROM nvidia/cuda:12.8.1-runtime-ubuntu24.04 AS deps
ARG DEBIAN_FRONTEND=noninteractive
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends python3.12 ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY workers/judge/pyproject.toml workers/judge/uv.lock workers/judge/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project workers/judge --frozen --no-dev \
      --no-install-project --no-install-package glaise-worker

# ── Ours: the worker and the SDK, its path dependency, as wheels ───────────
FROM deps AS ours
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/judge/src workers/judge/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv build --wheel --out-dir /wheels workers/sdk \
 && uv build --wheel --out-dir /wheels workers/judge

# ── What runs ───────────────────────────────────────────────────────────────
# The CUDA runtime image brings the libraries `llama-server` links against (cuBLAS, the runtime).
FROM nvidia/cuda:12.8.1-runtime-ubuntu24.04
ARG DEBIAN_FRONTEND=noninteractive
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      python3.12 ca-certificates libgomp1 libssl3t64 \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
# `llama-server` finds its libraries beside it, and loads its CUDA and CPU backends from there.
COPY --from=llama /opt/llama /opt/llama
COPY --from=deps /opt/venv /opt/venv
# The lock file already holds their dependencies, hence `--no-deps`.
RUN --mount=type=bind,from=deps,source=/usr/local/bin/uv,target=/usr/local/bin/uv \
    --mount=type=bind,from=ours,source=/wheels,target=/wheels \
    uv pip install --python /opt/venv/bin/python --no-deps --no-cache /wheels/*.whl
ENV PATH=/opt/venv/bin:/opt/llama:$PATH \
    PYTHONUNBUFFERED=1 \
    GLAISE_WORKER_LISTEN=0.0.0.0:8000 \
    GLAISE_DATA_DIR=/data \
    HF_HOME=/models/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1 \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER glaise
VOLUME ["/data", "/models"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_judge"]
