#!/bin/sh
# Packs the parts of one engine, gathered in a folder, into the archive a release publishes:
# glaise3d-engine-<worker>-<version>.tar.gz and its .sha256 (docker/engine-parts.Dockerfile).
# Owned by nobody in particular, in a stable order and dated 1970: the same parts give the same
# archive.
#
#   scripts/pack-engine-part.sh <worker> <version> <folder of the parts> <output folder>
set -eu

worker=$1 version=$2 parts=$3 out=$4
name="glaise3d-engine-$worker-$version.tar.gz"
find "$parts" -name __pycache__ -type d -prune -exec rm -rf {} +
mkdir -p "$out"
tar --create --gzip --owner=0 --group=0 --numeric-owner --sort=name --mtime=@0 \
    --file "$out/$name" --directory "$parts" .
cd "$out" && sha256sum "$name" > "$name.sha256"
