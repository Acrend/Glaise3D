# syntax=docker/dockerfile:1
# The judge worker: a local vision model that reviews results, on the Python worker SDK.
# Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# The model runs in llama.cpp's own server, which the worker starts when the model is loaded and
# stops when it is unloaded (ADR 0019). llama.cpp publishes no binary for the three GPU
# generations Glaise3D targets at once, so it is compiled here, once (ADR 0010). Four stages:
#
#   llama    the CUDA toolkit and a compiler: builds `llama-server`
#   deps     the locked Python environment, without the worker and the SDK: decided by the lock
#            file alone, so a change of our code does not reinstall it
#   ours     the worker and the SDK as two wheels
#   (last)   what runs: the CUDA runtime libraries, `llama-server`, the environment, then our two
#            packages in a layer of their own
#
# llama.cpp is under the MIT licence. The base image brings NVIDIA's CUDA runtime libraries, under
# NVIDIA's own licence: the other workers get the same libraries from PyTorch's wheels.

# ── llama.cpp: compiled once, for RTX 30, 40 and 50 ─────────────────────────
FROM nvidia/cuda:12.8.1-devel-ubuntu24.04 AS llama
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      ca-certificates cmake git libcurl4-openssl-dev libssl-dev ninja-build \
 && rm -rf /var/lib/apt/lists/*

# Pinned commit: release b12722, the one the prototype ran its judge on for weeks. Moving it is a
# change to test on a GPU.
ARG LLAMA_CPP_REF=e6443bd7eb970d940b0669cd9ea0d82d91d620a1
RUN git init --quiet /src \
 && git -C /src remote add origin https://github.com/ggml-org/llama.cpp \
 && git -C /src fetch --quiet --depth 1 origin "$LLAMA_CPP_REF" \
 && git -C /src checkout --quiet FETCH_HEAD

# The build stage has no GPU driver: link against the toolkit's stub of it.
RUN ln -s /usr/local/cuda/lib64/stubs/libcuda.so /usr/local/cuda/lib64/libcuda.so.1

# One kernel per GPU architecture: 86 is the RTX 30 series, 89 the RTX 40 series, 120 the RTX 50
# series. Nothing may depend on the machine that builds (`GGML_NATIVE=OFF`: no `-march=native`).
# BUILD_JOBS is how many files the compiler works on at once; each takes under 1 GB.
# scripts/build-images.sh sets it from the memory of the machine; without it, four, which fits a
# machine of 8 GB.
ARG BUILD_JOBS=4
RUN cmake -S /src -B /build -G Ninja \
      -DCMAKE_BUILD_TYPE=Release \
      -DBUILD_SHARED_LIBS=OFF \
      -DGGML_CUDA=ON \
      -DCMAKE_CUDA_ARCHITECTURES="86;89;120" \
      -DGGML_NATIVE=OFF \
      -DLLAMA_BUILD_TESTS=OFF \
 && cmake --build /build --parallel "$BUILD_JOBS" --target llama-server

# ── Dependencies: the virtual environment, exactly as locked ───────────────
# Same distribution as the run stage, so that the environment finds its Python there.
FROM nvidia/cuda:12.8.1-runtime-ubuntu24.04 AS deps
ARG DEBIAN_FRONTEND=noninteractive
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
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
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      python3.12 ca-certificates libcurl4t64 libgomp1 libssl3t64 \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
COPY --from=llama /build/bin/llama-server /usr/local/bin/llama-server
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
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER glaise
VOLUME ["/data", "/models"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_judge"]
