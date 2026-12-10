#!/bin/sh
# UniMate applies a movement to a model by running `blender -b -P script.py -- arguments`.
# The image has Blender as a Python module (bpy), not as a program: this stands for the
# program, and runs the same script with the Python that has the module: the image's, or the
# one an engine installed without Docker names (ADR 0063).
script=""
while [ $# -gt 0 ]; do
  case "$1" in
    -b | --background) shift ;;
    --python-exit-code) shift 2 ;;
    -P | --python)
      script="$2"
      shift 2
      ;;
    --) break ;;
    *) shift ;;
  esac
done
if [ -z "$script" ]; then
  echo "blender (as a module): no script given with -P" >&2
  exit 2
fi
exec "${GLAISE_UNIMATE_PYTHON:-/opt/tool/bin/python}" "$script" "$@"
