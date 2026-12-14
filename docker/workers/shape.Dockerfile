# syntax=docker/dockerfile:1
# The shape worker: TRELLIS.2 on the Python worker SDK. Build context: the repository root.
#
#   docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
#     -f compose.gpu.build.yaml up --build                    (or: task up:gpu)
#
# TRELLIS.2 needs three CUDA extensions that no package index distributes. They are compiled here
# once, as wheels, for the three GPU generations Glaise3D targets, then installed like any other
# package (ADR 0010). Five stages:
#
#   extensions   the CUDA toolkit and a compiler: builds the wheels, fetches TRELLIS.2's code
#   natten       natten's published wheel
#   deps         a slim Python: the locked environment without the worker and the SDK, plus the
#                wheels and the code; decided by the lock file and the extensions alone, so a
#                change of our code does not reinstall it (about 11 GB)
#   ours         the worker and the SDK as two wheels
#   (last)       what runs: the environment, the small C compiler Triton asks for, then our two
#                packages in a layer of their own
#
# One more stage is never part of the image: `nvdiffrast-wheel`, the nvdiffrast wheel alone.
#
# Everything in the image is under a licence that allows commercial use and redistribution
# (PyTorch: BSD; TRELLIS.2, FlexGEMM, CuMesh, o-voxel, UltraTex's code: MIT; MV-Adapter's code and
# diffusers: Apache-2.0). The weights UltraTex runs on forbid commercial use: they are not in the
# image, and are downloaded only when the user accepts their licence in the Models window (ADR
# 0049). MV-Adapter's weights (SDXL, CreativeML Open RAIL++-M) are not in the image either. TRELLIS.2's own export step needs
# nvdiffrast, which does not; the worker bakes textures with its own rasteriser instead, and
# o-voxel is installed without that step (ADR 0017).
#
# One exception, off by default and never used for a published image: `WITH_NVDIFFRAST=1`
# (GLAISE_NVDIFFRAST=1 for `task up:gpu`) adds nvdiffrast, which the worker then offers as a
# second rasteriser. Its licence allows research and evaluation only (ADR 0039). A worker built
# without it downloads the same wheel when the user accepts that licence (ADR 0057).

# ── Extensions: compiled once, for RTX 30, 40 and 50 ────────────────────────
# Ubuntu 24.04 ships Python 3.12, the version of the run stage: the wheels carry its ABI tag.
FROM nvidia/cuda:12.8.2-devel-ubuntu24.04 AS extensions
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends python3.12 python3.12-dev git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# The extensions link against PyTorch, so they are compiled against the very version the worker
# runs: the environment is the worker's own, from its lock file. Only the lock file is copied,
# not the sources of the worker or of the SDK (which is left out of this environment): editing
# Python code must not compile the extensions again.
WORKDIR /src
COPY workers/shape/pyproject.toml workers/shape/uv.lock workers/shape/
ENV UV_PROJECT_ENVIRONMENT=/opt/build-venv \
    UV_PYTHON=/usr/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
# setuptools, wheel and ninja are build tools only (ninja compiles the files of an extension in
# parallel): they stay in this stage.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project workers/shape --frozen --no-dev --extra gpu \
      --no-install-project --no-install-package glaise-worker \
 && uv pip install --python /opt/build-venv/bin/python setuptools wheel ninja

# One kernel per GPU architecture in each binary: 8.6 is the RTX 30 series, 8.9 the RTX 40 series,
# 12.0 the RTX 50 series. Nothing here may depend on the machine that builds (no `-march=native`).
# BUILD_JOBS is how many files the compiler works on at once (MAX_JOBS, read by PyTorch's builder
# of extensions); each takes up to about 4 GB. scripts/build-images.sh sets it from the memory of
# the machine; without it, one at a time, which fits a machine of 8 GB.
ARG BUILD_JOBS=1
ENV TORCH_CUDA_ARCH_LIST="8.6;8.9;12.0" \
    MAX_JOBS=$BUILD_JOBS \
    CUDA_HOME=/usr/local/cuda \
    PATH=/opt/build-venv/bin:$PATH

# Pinned commits: the ones the prototype ran for weeks. Moving one is a change to test on a GPU.
ARG FLEXGEMM_REF=6dd94a859c26ee8246888502eada3dd8ad85532e
ARG CUMESH_REF=12289e1062f0603f2f0d0771b02e1395d247f26f
ARG TRELLIS2_REF=75fbf0183001ed9876c8dbb35de6b68552ee08bd

# `git fetch <commit>` instead of `git clone`: only that commit is downloaded.
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/FlexGEMM && cd /ext/FlexGEMM \
 && git fetch --quiet --depth 1 https://github.com/JeffreyXiang/FlexGEMM.git "$FLEXGEMM_REF" \
 && git checkout --quiet FETCH_HEAD && git submodule update --quiet --init --recursive --depth 1 \
 && uv build --wheel --no-build-isolation --python /opt/build-venv/bin/python --out-dir /wheels .

# CuMesh is patched so that the same mesh gives the same result on every run: the patch says why.
COPY docker/workers/patches/cumesh-same-result-every-run.patch /ext/
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/CuMesh && cd /ext/CuMesh \
 && git fetch --quiet --depth 1 https://github.com/JeffreyXiang/CuMesh.git "$CUMESH_REF" \
 && git checkout --quiet FETCH_HEAD && git submodule update --quiet --init --recursive --depth 1 \
 && git apply /ext/cumesh-same-result-every-run.patch \
 && uv build --wheel --no-build-isolation --python /opt/build-venv/bin/python --out-dir /wheels .

# TRELLIS.2: its Python package is copied as it is (it has no installer), and its o-voxel
# library is compiled. o-voxel's `postprocess` module is TRELLIS.2's own GLB export; it imports
# nvdiffrast, which Glaise3D does not ship, and the worker has its own export. The module and its
# import are removed, and the build fails if upstream ever moves them.
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/TRELLIS.2 && cd /ext/TRELLIS.2 \
 && git fetch --quiet --depth 1 https://github.com/microsoft/TRELLIS.2.git "$TRELLIS2_REF" \
 && git checkout --quiet FETCH_HEAD && git submodule update --quiet --init --recursive --depth 1 \
 && cd o-voxel \
 && grep -q '^    postprocess,$' o_voxel/__init__.py \
 && sed -i '/^    postprocess,$/d' o_voxel/__init__.py \
 && rm o_voxel/postprocess.py \
 && sed -i '/^    "cumesh @ /d; /^    "flex_gemm @ /d' pyproject.toml \
 && ! grep -q 'git+https' pyproject.toml \
 && uv build --wheel --no-build-isolation --python /opt/build-venv/bin/python --out-dir /wheels . \
 && mkdir /code && cp -r /ext/TRELLIS.2/trellis2 /code/trellis2 \
 && cp /ext/TRELLIS.2/LICENSE /code/trellis2/LICENSE

# Pixal3D, the second 3D engine (ADR 0030), and what it adds to the three above. Layers placed
# after the TRELLIS.2 ones so that moving a commit here compiles nothing before it. Same pinned
# commits as the prototype's image (docker/trellis/Dockerfile). Pixal3D's code is copied as it is,
# without its training dependencies; NAF (Apache-2.0) sharpens the image features and is loaded
# from its folder; natten (MIT) is the wheel its authors publish (stage below); MoGe-2 (MIT) estimates
# the camera and needs utils3d (MIT), which is built here from the commit the prototype pinned.
# Built and run on the reference machine since the ADR was written: see its note of 2026-12-06.
ARG PIXAL3D_REF=f7cf38429b0bd264f1995f0f8743a88b1c728b94
ARG NAF_REF=37f2dfc180f2de53d98bd601109c0da0dd6b0f43
ARG MOGE_REF=74fbce054ebed49800de42d0ad0e83495065719a
ARG UTILS3D_REF=9a4eb15e4021b67b12c460c7057d642626897ec8
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/Pixal3D && cd /ext/Pixal3D \
 && git fetch --quiet --depth 1 https://github.com/TencentARC/Pixal3D.git "$PIXAL3D_REF" \
 && git checkout --quiet FETCH_HEAD \
 && mkdir -p /code/pixal3d && cp -r /ext/Pixal3D/pixal3d /ext/Pixal3D/LICENSE /code/pixal3d/ \
 && git init --quiet /ext/NAF && cd /ext/NAF \
 && git fetch --quiet --depth 1 https://github.com/valeoai/NAF.git "$NAF_REF" \
 && git checkout --quiet FETCH_HEAD && rm -rf .git && cp -r /ext/NAF /code/naf
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN for repo in microsoft/MoGe:$MOGE_REF EasternJournalist/utils3d:$UTILS3D_REF; do \
      name="${repo%%:*}"; ref="${repo##*:}"; dir="/ext/$(basename "$name")"; \
      git init --quiet "$dir" && cd "$dir" \
      && git fetch --quiet --depth 1 "https://github.com/$name.git" "$ref" \
      && git checkout --quiet FETCH_HEAD \
      && uv build --wheel --no-build-isolation --python /opt/build-venv/bin/python --out-dir /wheels . \
      || exit 1; \
    done

# UltraTex's code (MIT), for the repaint (ADR 0049): its FLUX.2 model, autoencoder, token layout
# and sparse attention are imported from its package, which has no installer and is copied as it
# is. Its training and inference scripts are left out: the worker has its own inference.
ARG ULTRATEX_REF=a726678f3f3631fe2c5e3d1fb4597114784c7a8b
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/UltraTex && cd /ext/UltraTex \
 && git fetch --quiet --depth 1 https://github.com/yiboz2001/UltraTex.git "$ULTRATEX_REF" \
 && git checkout --quiet FETCH_HEAD \
 && mkdir -p /code/ultratex && cp -r /ext/UltraTex/ultratex /ext/UltraTex/LICENSE /code/ultratex/
# MV-Adapter's code (Apache-2.0), for the other repaint model (ADR 0054): its SDXL pipeline,
# adapter loader, multi-view attention and scheduler are imported from its package, copied as it
# is like UltraTex's. Its scripts, training code and texture pipeline (nvdiffrast, CV-CUDA) are
# left out of the import path: the worker draws and bakes the views itself.
ARG MVADAPTER_REF=4277e0018232bac82bb2c103caf0893cedb711be
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN git init --quiet /ext/MV-Adapter && cd /ext/MV-Adapter \
 && git fetch --quiet --depth 1 https://github.com/huanngzh/MV-Adapter.git "$MVADAPTER_REF" \
 && git checkout --quiet FETCH_HEAD \
 && mkdir -p /code/mvadapter && cp -r /ext/MV-Adapter/mvadapter /ext/MV-Adapter/LICENSE /code/mvadapter/
# nvdiffrast, only when the person who builds asks for it (ADR 0039). Its wheel goes to a folder
# of its own, empty otherwise, so that asking for it compiles nothing above again. The pinned
# commit is release 0.4.0, the one the prototype ran: it compiles its CUDA code when the wheel
# is built, so the run stage needs no compiler for it. The same wheel, alone, is what a worker
# downloads when the user agrees to its licence (stage `nvdiffrast-wheel` below, ADR 0057).
ARG WITH_NVDIFFRAST=0
ARG NVDIFFRAST_REF=253ac4fcea7de5f396371124af597e6cc957bfae
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN mkdir /wheels-optional \
 && if [ "$WITH_NVDIFFRAST" = "1" ]; then \
      git init --quiet /ext/nvdiffrast && cd /ext/nvdiffrast \
      && git fetch --quiet --depth 1 https://github.com/NVlabs/nvdiffrast.git "$NVDIFFRAST_REF" \
      && git checkout --quiet FETCH_HEAD \
      && uv build --wheel --no-build-isolation --python /opt/build-venv/bin/python \
           --out-dir /wheels-optional . ; \
    fi

# ── The nvdiffrast wheel alone, for its download (ADR 0057) ─────────────────
# Never part of an image: `task build:nvdiffrast-wheel` writes it to data/dist/nvdiffrast/, with
#   docker build -f docker/workers/shape.Dockerfile --target nvdiffrast-wheel \
#     --build-arg WITH_NVDIFFRAST=1 --build-arg "BUILD_JOBS=$(scripts/build-images.sh --shape-jobs)" \
#     --output type=local,dest=data/dist/nvdiffrast .
# BUILD_JOBS is the number `task up:gpu` built the image with: with another one, the layers of
# the extensions above are not found in the cache and they are compiled again.
# It is compiled against the PyTorch of the lock file above, for Python 3.12: a worker can load it
# only if its own PyTorch is that one (workers/shape/src/glaise_shape/nvdiff.py says which).
FROM scratch AS nvdiffrast-wheel
COPY --from=extensions /wheels-optional/ /

# ── natten: the wheel of release v0.21.6, as its authors built it ─────────────
# natten (MIT) is the neighbourhood attention of NAF, in Pixal3D. Its authors publish wheels for
# each PyTorch and CUDA pair, built for sm_50 to sm_120: 8.6 is the RTX 30 series, 8.9 the RTX 40
# series and 12.0 the RTX 50 series. Compiling it here took 95 minutes on a hosted runner, most of
# the time of this image. The checksum is the one GitHub publishes for the file: the build fails
# if it ever changes. The wheel is for PyTorch 2.11 and CUDA 12.8 (uv.lock): moving PyTorch needs
# another wheel.
FROM scratch AS natten
ADD --checksum=sha256:b68ed41344b1f55e2b52fd54fc6a5849604f1ab929e221935051bce5351f24f4 \
    https://github.com/SHI-Labs/NATTEN/releases/download/v0.21.6/natten-0.21.6%2Btorch2110cu128-cp312-cp312-linux_x86_64.whl \
    /wheels/natten-0.21.6+torch2110cu128-cp312-cp312-linux_x86_64.whl

# ── YuNet: the face detector that finds the eyes of a redrawn head ─────────────
# YuNet (MIT, 230 kB, run by OpenCV's FaceDetectorYN, already in the environment) finds the eyes
# and the tip of the nose on the redrawn picture of a head, so that the eyelids can be smoothed
# before it is laid (ADR 0062). Pinned to a commit of opencv_zoo; the build fails if the file
# ever changes. Readable by every user: ADD leaves it to root alone, and the worker is not root.
FROM scratch AS yunet
ADD --chmod=644 --checksum=sha256:8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 \
    https://github.com/opencv/opencv_zoo/raw/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet/face_detection_yunet_2023mar.onnx \
    /yunet/face_detection_yunet_2023mar.onnx

# ── Dependencies: the virtual environment, exactly as locked, plus the wheels ─
FROM python:3.12.16-slim-trixie AS deps
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /src
COPY workers/shape/pyproject.toml workers/shape/uv.lock workers/shape/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
# The wheels' own dependencies are already in the lock file, hence `--no-deps`.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,from=extensions,source=/wheels,target=/wheels \
    --mount=type=bind,from=extensions,source=/code,target=/code \
    --mount=type=bind,from=natten,source=/wheels,target=/natten-wheels \
    uv sync --project workers/shape --frozen --no-dev --extra gpu \
      --no-install-project --no-install-package glaise-worker \
 && uv pip install --python /opt/venv/bin/python --no-deps /wheels/*.whl /natten-wheels/*.whl \
 && cp -r /code/trellis2 /opt/venv/lib/python3.12/site-packages/trellis2 \
 && rm -rf /opt/venv/lib/python3.12/site-packages/igl/copyleft \
           /opt/venv/lib/python3.12/site-packages/igl/triangle
# The wheel of libigl (MPL-2.0, ADR 0068) also carries modules under other licences: `copyleft`
# (CGAL and TetGen, GPL-3.0) and `triangle` (Shewchuk's Triangle, whose licence forbids
# distribution in a commercial product). The head topology study imports only the core of
# `igl`, so the image leaves those two out.
# What was asked for on top of the published set: nothing, unless WITH_NVDIFFRAST=1.
RUN --mount=type=bind,from=extensions,source=/wheels-optional,target=/wheels-optional \
    for wheel in /wheels-optional/*.whl; do \
      if [ -e "$wheel" ]; then \
        uv pip install --python /opt/venv/bin/python --no-deps "$wheel" || exit 1; \
      fi; \
    done
# The code of Pixal3D, NAF, UltraTex and MV-Adapter is imported from these folders (PYTHONPATH
# and NAF_DIR below).
RUN --mount=type=bind,from=extensions,source=/code,target=/code \
    cp -r /code/pixal3d /opt/pixal3d && cp -r /code/naf /opt/naf \
 && cp -r /code/ultratex /opt/ultratex && cp -r /code/mvadapter /opt/mvadapter

# ── Ours: the worker and the SDK, its path dependency, as wheels ───────────
FROM deps AS ours
COPY workers/sdk/pyproject.toml workers/sdk/README.md workers/sdk/
COPY workers/sdk/src workers/sdk/src
COPY workers/shape/src workers/shape/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv build --wheel --out-dir /wheels workers/sdk \
 && uv build --wheel --out-dir /wheels workers/shape

# ── What runs ───────────────────────────────────────────────────────────────
FROM python:3.12.16-slim-trixie
# The compiled extensions use OpenMP; PyTorch's wheels bring every CUDA library they need.
# A C compiler stays in the image on purpose: FlexGEMM's convolutions are Triton kernels, and
# Triton compiles a small helper module with it the first time a kernel runs in a process.
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends libgomp1 gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*
# Same unprivileged user as the application image; the directories it owns are what a fresh
# volume mounted there inherits.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data /models
COPY --from=deps /opt/venv /opt/venv
COPY --from=deps /opt/pixal3d /opt/pixal3d
COPY --from=deps /opt/naf /opt/naf
COPY --from=deps /opt/ultratex /opt/ultratex
COPY --from=deps /opt/mvadapter /opt/mvadapter
COPY --from=yunet /yunet /opt/yunet
# The lock file already holds their dependencies, hence `--no-deps`.
RUN --mount=type=bind,from=deps,source=/usr/local/bin/uv,target=/usr/local/bin/uv \
    --mount=type=bind,from=ours,source=/wheels,target=/wheels \
    uv pip install --python /opt/venv/bin/python --no-deps --no-cache /wheels/*.whl
# TRELLIS.2 reads its attention backend from the environment when it is imported: `sdpa` is
# PyTorch's own attention, so neither xformers nor flash-attn is installed (see attention.py in
# the worker). FlexGEMM and Triton keep small caches of tuned and compiled kernels: they go to
# /tmp, the only writable place besides the two volumes. An export runs PyTorch's deterministic
# kernels (export.py, `same_result_every_run`); cuBLAS is deterministic only with a fixed
# workspace, which it reads from the environment when it starts.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GLAISE_WORKER_LISTEN=0.0.0.0:8000 \
    GLAISE_DATA_DIR=/data \
    HF_HOME=/models/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1 \
    ATTN_BACKEND=sdpa \
    PYTHONPATH=/opt/pixal3d:/opt/ultratex:/opt/mvadapter \
    NAF_DIR=/opt/naf \
    TORCH_HOME=/models/torch \
    SPARSE_CONV_BACKEND=flex_gemm \
    FLEX_GEMM_AUTOTUNE_CACHE_PATH=/tmp/flex_gemm/autotune_cache.json \
    TRITON_CACHE_DIR=/tmp/triton \
    PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
    CUBLAS_WORKSPACE_CONFIG=:4096:8 \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER glaise
VOLUME ["/data", "/models"]
EXPOSE 8000
ENTRYPOINT ["python", "-m", "glaise_shape"]
