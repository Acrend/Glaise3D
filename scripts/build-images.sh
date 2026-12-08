#!/bin/sh
# Builds the images of the application as the memory of the machine allows, for `task up:gpu`.
# Usage: scripts/build-images.sh docker compose -f compose.yaml -f ...   (the compose command)
#        scripts/build-images.sh --shape-jobs   (prints the files compiled at once in the shape
#        image, and builds nothing: `task build:nvdiffrast-wheel` reuses the same layers)
#
# One image compiles CUDA code: TRELLIS.2's extensions in the shape image, and a compiler process
# takes up to about 4 GB (measured: docs/src/content/docs/architecture/images-and-builds.md).
# Left to itself, the build starts two more processes than there are processors, and `docker
# compose build` builds every image at once: a 16 GB machine ran out of memory. This script
# decides both from the memory Docker has (`docker info`: on Docker Desktop that is its virtual
# machine, not the whole computer):
#
#   memory        images              files compiled at once in the shape image
#   under 7 GB    refused (set GLAISE_BUILD_MEMORY to try anyway)
#   7 to 59 GB    one after another   one per 8 GB
#   60 GB, more   all at once         one per 8 GB of half the memory, the others install beside it
#
# so 1 on a machine of 8 GB, 2 on 16 GB, and never more than there are processors.
# A machine sold with 16 GB reports a little less, hence the rounding. GLAISE_BUILD_MEMORY=8
# builds as if the machine had 8 GB (in GB, a whole number): the hosted runners of the release
# use that small profile (.github/workflows/images.yml).
set -eu

if [ "$#" -eq 0 ]; then
  echo "usage: $0 docker compose -f compose.yaml [-f ...]" >&2
  exit 2
fi

# The memory in MiB and the processors, as Docker sees them, unless the person said otherwise.
cpus=$(docker info --format '{{.NCPU}}')
if [ -n "${GLAISE_BUILD_MEMORY:-}" ]; then
  case "$GLAISE_BUILD_MEMORY" in
    *[!0-9]*) echo "GLAISE_BUILD_MEMORY must be a whole number of GB, such as 8 or 16" >&2; exit 2 ;;
  esac
  mib=$((GLAISE_BUILD_MEMORY * 1024))
  seen="GLAISE_BUILD_MEMORY=$GLAISE_BUILD_MEMORY"
else
  mib=$(($(docker info --format '{{.MemTotal}}') / 1048576))
  seen="$((mib / 1024)) GB seen by Docker"
fi

if [ "$mib" -lt 7168 ]; then
  echo "Building the GPU images needs at least 8 GB of memory ($seen)." >&2
  echo "Use the released images instead (task up:release:gpu), or try anyway with GLAISE_BUILD_MEMORY=8." >&2
  exit 1
fi

# Built at once, the other images install their environments while the shape image compiles: it
# gets half.
if [ "$mib" -lt 61440 ]; then
  together=no
  share=$mib
else
  together=yes
  share=$((mib / 2))
fi

# One file per 8 GB, between 1 and the number of processors. +1 GB: what a machine of 8 or 16 GB
# reports is a little under that. compose.gpu.build.yaml hands it to the shape image as its
# BUILD_JOBS argument.
GLAISE_SHAPE_BUILD_JOBS=$(((share + 1024) / 8192))
if [ "$GLAISE_SHAPE_BUILD_JOBS" -lt 1 ]; then GLAISE_SHAPE_BUILD_JOBS=1; fi
if [ "$GLAISE_SHAPE_BUILD_JOBS" -gt "$cpus" ]; then GLAISE_SHAPE_BUILD_JOBS=$cpus; fi
export GLAISE_SHAPE_BUILD_JOBS
if [ "$1" = "--shape-jobs" ]; then
  echo "$GLAISE_SHAPE_BUILD_JOBS"
  exit 0
fi

files="$GLAISE_SHAPE_BUILD_JOBS file(s) compiled at once for shape"
if [ "$together" = yes ]; then
  echo "Build: $seen, $cpus processors: every image at once, $files"
  "$@" build
else
  echo "Build: $seen, $cpus processors: one image after another, $files"
  # Listed before the loop: a compose command that fails stops the script here. Written in the
  # `for` itself, its failure went unseen: the loop ran on whatever was printed, often nothing,
  # and the script ended as a success.
  services=$("$@" config --services)
  for service in $services; do
    echo "Build: $service"
    "$@" build "$service"
  done
fi
