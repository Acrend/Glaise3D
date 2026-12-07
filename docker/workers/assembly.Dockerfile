# syntax=docker/dockerfile:1
# The assembly worker: places the pieces of a character and merges them into one model, on the
# Python worker SDK. Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# No model and no GPU: numpy, trimesh and Pillow on the CPU. Three stages:
#
#   deps     the locked Python environment, without the worker and the SDK: decided by the lock
#            file alone, so a change of our code does not reinstall it
#   ours     the worker and the SDK as two wheels
#   (last)   what runs: Python, the environment, then our two packages in a layer of their own

# ── Dependencies: the virtual environment, exactly as locked ───────────────
FROM python:3.12.16-slim-trixie AS deps
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /src
COPY workers/assembly/pyproject.toml workers/assembly/uv.lock workers/assembly/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project workers/assembly --frozen --no-dev \
      --no-install-project --no-install-package glaise-worker

# ── Ours: the worker and the SDK, its path dependency, as wheels ───────────
FROM deps AS ours
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/assembly/src workers/assembly/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv build --wheel --out-dir /wheels workers/sdk \
 && uv build --wheel --out-dir /wheels workers/assembly

# ── What runs ───────────────────────────────────────────────────────────────
# Same base as the deps stage, so that the environment finds its Python at the same path.
FROM python:3.12.16-slim-trixie
# Same unprivileged user as the application image; the directory it owns is what a fresh volume
# mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data
COPY --from=deps /opt/venv /opt/venv
# The lock file already holds their dependencies, hence `--no-deps`.
RUN --mount=type=bind,from=deps,source=/usr/local/bin/uv,target=/usr/local/bin/uv \
    --mount=type=bind,from=ours,source=/wheels,target=/wheels \
    uv pip install --python /opt/venv/bin/python --no-deps --no-cache /wheels/*.whl
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GLAISE_WORKER_LISTEN=0.0.0.0:8000 \
    GLAISE_DATA_DIR=/data
USER glaise
VOLUME ["/data"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_assembly"]
