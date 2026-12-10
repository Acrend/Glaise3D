"""The command line the control plane runs:

    python -m glaise_engines install <worker> --engines DIR --workers DIR --version V
        [--uv PATH] [--parts SOURCE]
    python -m glaise_engines remove <worker> --engines DIR [--uv PATH]
    python -m glaise_engines state --engines DIR --workers DIR

`install` tells its progress as lines of JSON on the standard output (see install.py) and the
output of uv on the standard error. `state` prints one JSON object: worker name to state.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .install import InstallError, install, remove, state
from .recipes import RECIPES


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="glaise_engines")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "remove", "state"):
        command = commands.add_parser(name)
        if name != "state":
            command.add_argument("worker", choices=sorted(RECIPES))
        command.add_argument("--engines", type=Path, required=True)
        if name != "remove":
            command.add_argument("--workers", type=Path, required=True)
        if name != "state":
            command.add_argument("--uv", default=os.environ.get("GLAISE_UV") or "uv")
        if name == "install":
            command.add_argument("--version", required=True)
            command.add_argument("--parts", default=os.environ.get("GLAISE_ENGINE_PARTS"))
    args = parser.parse_args(argv)
    if args.command == "state":
        states = {worker: state(args.engines, args.workers, worker) for worker in RECIPES}
        print(json.dumps(states))
        return 0
    if args.command == "remove":
        remove(args.worker, args.engines, uv=args.uv)
        return 0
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
