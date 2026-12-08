#!/bin/sh
# Generates the Python shapes of the worker protocol (standard-library dataclasses) from the
# committed OpenAPI document. Runs inside the `python` tool container, from the repository root:
#
#   scripts/generate-protocol-py.sh workers/sdk/src/glaise_worker/protocol.py
#
# Used by `task protocol:generate` (writes the committed file) and `task lint:python` (writes a
# copy and compares). The Python version is pinned so that the output does not depend on the image.
set -eu

output="${1:?usage: generate-protocol-py.sh <output file>}"

export UV_PROJECT_ENVIRONMENT=/repo/data/cache/venv-codegen
# The generator warns that black will become an optional extra; it is declared as one already.
export PYTHONWARNINGS=ignore::FutureWarning
# SC2016: the backquotes in the file header below are Markdown, written as they are.
# shellcheck disable=SC2016
exec uv run --quiet --project workers/sdk --locked --python 3.12 --no-default-groups --group codegen \
  datamodel-codegen \
  --input protocol/worker-v1.openapi.json \
  --input-file-type openapi \
  --output "$output" \
  --output-model-type dataclasses.dataclass \
  --target-python-version 3.10 \
  --use-union-operator \
  --use-standard-collections \
  --enum-field-as-literal all \
  --disable-timestamp \
  --formatters black \
  --custom-file-header '# GENERATED FILE. Do not edit.
# Source: protocol/worker-v1.openapi.json, itself generated from crates/glaise-protocol.
# Regenerate with `task protocol:generate`; `task lint:python` fails when this file is stale.
# Generator: datamodel-code-generator, producing standard-library dataclasses only.'
