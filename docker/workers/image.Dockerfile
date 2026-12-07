# syntax=docker/dockerfile:1
# The image worker: FLUX and Qwen on the Python worker SDK. Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# PyTorch's wheels bring their own CUDA libraries, so no CUDA base image is needed: the host only
# needs the NVIDIA driver and the NVIDIA container runtime. Two stages, so that the package
# installer and its cache never reach the image that runs.

# ── Build: the virtual environment, exactly as locked ───────────────────────
FROM python:3.12.16-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /src
# The SDK is a path dependency of the worker, so both are needed (but no tests, no other worker).
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/image/pyproject.toml workers/image/uv.lock workers/image/
COPY workers/image/src workers/image/src
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
# `--no-editable` copies the packages into the environment: the sources are not needed to run.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project workers/image --frozen --no-dev --no-editable

# ── What runs ───────────────────────────────────────────────────────────────
FROM python:3.12.16-slim-trixie
# A C compiler stays in the image on purpose: the text encoders run Triton kernels, and Triton
# compiles a small helper module with it the first time a kernel runs in a process.
RUN apt-get update \
 && apt-get install --yes --no-install-recommends gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
COPY --from=build /opt/venv /opt/venv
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
