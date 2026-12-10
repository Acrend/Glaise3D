"""The command line the control plane runs:

    python -m glaise_engines install <worker> --engines DIR --workers DIR --version V
        [--uv PATH] [--parts SOURCE]

It tells its progress as lines of JSON on the standard output (see install.py) and the output
of uv on the standard error. The control plane reads the state of an engine from its folder,
and deletes one, itself: `uv cache prune` cannot run under the `uv run` that starts this.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .install import InstallError, install
from .recipes import RECIPES


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="glaise_engines")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("install")
    command.add_argument("worker", choices=sorted(RECIPES))
    command.add_argument("--engines", type=Path, required=True)
    command.add_argument("--workers", type=Path, required=True)
    command.add_argument("--version", required=True)
    command.add_argument("--uv", default=os.environ.get("GLAISE_UV") or "uv")
    command.add_argument("--parts", default=os.environ.get("GLAISE_ENGINE_PARTS"))
    args = parser.parse_args(argv)
    try:
        install(
            args.worker,
            args.engines,
            args.workers,
            version=args.version,
            uv=args.uv,
            parts=args.parts,
        )
    except InstallError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
