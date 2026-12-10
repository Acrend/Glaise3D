# syntax=docker/dockerfile:1
# The parts of the engines that a release publishes (ADR 0063): for the shape, rig and animation
# workers, what their images hold beyond what uv installs from the locks. Taken from the worker
# images of the same version, so that an engine runs what the image runs, compiled once. One
# target per worker, which reads only the image of that worker:
#
#   task package:engine-parts     (writes data/dist/glaise3d-engine-<worker>-<version>.tar.gz)
#
# Each archive holds `wheels/<environment>/*.whl`, installed into that environment of the engine,
# and folders put into the engine as they are (`code/`, `cuda/`); a .sha256 beside it. The
# installer reads them from the release of its version, or from GLAISE_ENGINE_PARTS.

ARG SHAPE_IMAGE=glaise3d-worker-shape:local
ARG RIG_IMAGE=glaise3d-worker-rig:local
ARG ANIMATION_IMAGE=glaise3d-worker-animation:local

FROM ${SHAPE_IMAGE} AS shape-image
FROM ${RIG_IMAGE} AS rig-image
FROM ${ANIMATION_IMAGE} AS animation-image

FROM python:3.12.16-slim-trixie AS packer
COPY workers/engines/src /engines
COPY scripts/pack-engine-part.sh /usr/local/bin/pack-engine-part
COPY version.txt /version.txt
ENV PYTHONPATH=/engines
WORKDIR /parts

# Shape: the CUDA extensions compiled for the image and two packages on no index, packed back
# into wheels; the code of TRELLIS.2 (a package of the image's environment), Pixal3D, NAF,
# UltraTex and MV-Adapter.
FROM packer AS shape
RUN --mount=type=bind,from=shape-image,source=/opt,target=/image \
    site=/image/venv/lib/python3.12/site-packages \
 && python -m glaise_engines.repack "$site" wheels/venv cumesh flex_gemm o_voxel moge utils3d \
 && mkdir -p code/trellis2 \
 && cp -r "$site/trellis2" code/trellis2/ \
 && cp -r /image/pixal3d /image/naf /image/ultratex /image/mvadapter code/ \
 && pack-engine-part shape "$(cat /version.txt)" /parts /dist

# Rig: the code of SkinTokens and UniRig, and the CUDA headers that spconv compiles against when
# UniRig first runs (the engine finds them through a stand-in nvcc, see recipes.py).
FROM packer AS rig
RUN --mount=type=bind,from=rig-image,source=/,target=/image \
    mkdir -p code cuda/targets/x86_64-linux \
 && cp -r /image/opt/skintokens code/skintokens \
 && cp -r /image/opt/unirig code/unirig \
 && cp -r /image/usr/local/cuda/include cuda/targets/x86_64-linux/include \
 && pack-engine-part rig "$(cat /version.txt)" /parts /dist

# Animation: the code of UniMate.
FROM packer AS animation
RUN --mount=type=bind,from=animation-image,source=/opt,target=/image \
    mkdir code && cp -r /image/unimate code/unimate \
 && pack-engine-part animation "$(cat /version.txt)" /parts /dist

# Only the archives and their checksums leave the build (`--output`).
FROM scratch AS shape-parts
COPY --from=shape /dist/ /
FROM scratch AS rig-parts
COPY --from=rig /dist/ /
FROM scratch AS animation-parts
COPY --from=animation /dist/ /
