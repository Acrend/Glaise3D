# syntax=docker/dockerfile:1
# The image worker: FLUX and Qwen on the Python worker SDK. Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# PyTorch's wheels bring their own CUDA libraries, so no CUDA base image is needed: the host only
# needs the NVIDIA driver and the NVIDIA container runtime. Three stages, so that the package
# installer and its cache never reach the image that runs:
#
#   deps     the locked environment, without the worker and the SDK: about 11 GB, decided by the
#            lock file alone, so a change of our code neither reinstalls it nor rewrites its layer
#   ours     the worker and the SDK as two wheels
#   (last)   what runs: the environment, then our two packages in a small layer of their own

# ── Dependencies: the virtual environment, exactly as locked ───────────────
FROM python:3.12.16-slim-trixie AS deps
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /src
COPY workers/image/pyproject.toml workers/image/uv.lock workers/image/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project workers/image --frozen --no-dev \
      --no-install-project --no-install-package glaise-worker

# ── Ours: the worker and the SDK, its path dependency, as wheels ───────────
FROM deps AS ours
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/image/src workers/image/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv build --wheel --out-dir /wheels workers/sdk \
 && uv build --wheel --out-dir /wheels workers/image

# ── What runs ───────────────────────────────────────────────────────────────
FROM python:3.12.16-slim-trixie
# A C compiler stays in the image on purpose: the text encoders run Triton kernels, and Triton
# compiles a small helper module with it the first time a kernel runs in a process.
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
COPY --from=deps /opt/venv /opt/venv
# The lock file already holds their dependencies, hence `--no-deps`.
RUN --mount=type=bind,from=deps,source=/usr/local/bin/uv,target=/usr/local/bin/uv \
    --mount=type=bind,from=ours,source=/wheels,target=/wheels \
    uv pip install --python /opt/venv/bin/python --no-deps --no-cache /wheels/*.whl
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GLAISE_WORKER_LISTEN=0.0.0.0:8000 \
    GLAISE_DATA_DIR=/data \
    HF_HOME=/models/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TRITON_CACHE_DIR=/tmp/triton \
    PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER glaise
VOLUME ["/data", "/models"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_image"]
