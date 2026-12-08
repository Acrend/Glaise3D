#!/bin/sh
# Checks the nvdiffrast wheel that `task build:nvdiffrast-wheel` wrote, puts its licence beside it
# and prints what workers/shape/src/glaise_shape/nvdiff.py pins: the file's name, size and
# SHA-256 (ADR 0057). Runs in the `python` tool container.
# Usage: scripts/nvdiffrast-wheel-facts.sh data/dist/nvdiffrast
set -eu

dir=$1
set -- "$dir"/nvdiffrast-*.whl
if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
  echo "Expected one nvdiffrast wheel in $dir: was it built with WITH_NVDIFFRAST=1?" >&2
  exit 1
fi
wheel=$1

# The licence asks for a complete copy of itself with every distribution (its section 3.1): the
# wheel holds one, and the same file goes beside it wherever the wheel is published.
python3 -I - "$wheel" "$dir/LICENSE.txt" <<'EOF'
import sys
import zipfile

wheel, target = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(wheel) as archive:
    names = [n for n in archive.namelist() if n.endswith(".dist-info/licenses/LICENSE.txt")]
    if len(names) != 1:
        sys.exit(f"{wheel} holds no licence file, or several: {names}")
    licence = archive.read(names[0])
    if b"Nvidia Source Code License" not in licence:
        sys.exit(f"{names[0]} is not the NVIDIA Source Code License")
with open(target, "wb") as out:
    out.write(licence)
EOF

echo "Wheel:   $(basename "$wheel")"
echo "Bytes:   $(wc -c < "$wheel" | tr -d ' ')"
echo "SHA-256: $(sha256sum "$wheel" | cut -d ' ' -f 1)"
echo "Licence: $dir/LICENSE.txt"
