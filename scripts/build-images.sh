#!/bin/sh
# Builds the images of the application as the memory of the machine allows, for `task up:gpu`.
# Usage: scripts/build-images.sh docker compose -f compose.yaml -f ...   (the compose command)
#
# Two images compile CUDA code, and a compiler process takes memory: up to about 4 GB for
# TRELLIS.2's extensions in the shape image, under 1 GB for llama.cpp in the judge image
# (measured: docs/src/content/docs/architecture/images-and-builds.md). Left to themselves, the
# builds start one process per core and `docker compose build` builds every image at once: a
# 16 GB machine ran out of memory. This script decides both from the memory Docker has
# (`docker info`: on Docker Desktop that is its virtual machine, not the whole computer):
#
#   memory        images              files compiled at once
#   under 7 GB    refused (set GLAISE_BUILD_MEMORY to try anyway)
#   7 to 59 GB    one after another   shape: one per 8 GB, judge: one per 2 GB
#   60 GB, more   all at once         the same, from half the memory each
#
# so 1 and 4 on a machine of 8 GB, 2 and 8 on 16 GB, and never more than there are processors.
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

# Built at once, the shape and judge images compile at the same time: each gets half.
if [ "$mib" -lt 61440 ]; then
  together=no
  share=$mib
else
  together=yes
  share=$((mib / 2))
fi

# Files compiled at once for a share of memory and a cost per file, in MiB, between 1 and the
# number of processors. +1 GB: what a machine of 8 or 16 GB reports is a little under that.
jobs() {
  n=$(((share + 1024) / $1))
  if [ "$n" -lt 1 ]; then n=1; fi
  if [ "$n" -gt "$cpus" ]; then n=$cpus; fi
  echo "$n"
}
# compose.gpu.build.yaml hands these to the Dockerfiles as their BUILD_JOBS argument.
GLAISE_SHAPE_BUILD_JOBS=$(jobs 8192)
GLAISE_JUDGE_BUILD_JOBS=$(jobs 2048)
export GLAISE_SHAPE_BUILD_JOBS GLAISE_JUDGE_BUILD_JOBS

files="$GLAISE_SHAPE_BUILD_JOBS file(s) at once for shape, $GLAISE_JUDGE_BUILD_JOBS for judge"
if [ "$together" = yes ]; then
  echo "Build: $seen, $cpus processors: every image at once, $files"
  "$@" build
else
  echo "Build: $seen, $cpus processors: one image after another, $files"
  for service in $("$@" config --services); do
    echo "Build: $service"
    "$@" build "$service"
  done
fi
