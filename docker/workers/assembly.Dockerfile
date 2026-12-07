# syntax=docker/dockerfile:1
# The assembly worker: places the pieces of a character and merges them into one model, on the
# Python worker SDK. Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# No model and no GPU: numpy, trimesh and Pillow on the CPU. Two stages:
#
#   build    the locked Python environment of the worker
#   (last)   what runs: Python and the environment

# ── Build: the virtual environment, exactly as locked ───────────────────────
FROM python:3.12.16-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /src
# The SDK is a path dependency of the worker, so both are needed (but no tests, no other worker).
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/assembly/pyproject.toml workers/assembly/uv.lock workers/assembly/
COPY workers/assembly/src workers/assembly/src
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
# `--no-editable` copies the packages into the environment: the sources are not needed to run.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project workers/assembly --frozen --no-dev --no-editable

# ── What runs ───────────────────────────────────────────────────────────────
# Same base as the build stage, so that the environment finds its Python at the same path.
FROM python:3.12.16-slim-trixie
# Same unprivileged user as the application image; the directory it owns is what a fresh volume
# mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GLAISE_WORKER_LISTEN=0.0.0.0:8000 \
    GLAISE_DATA_DIR=/data
USER glaise
VOLUME ["/data"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_assembly"]
