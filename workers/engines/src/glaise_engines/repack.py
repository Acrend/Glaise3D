"""Packs installed distributions back into wheels: how a release publishes the compiled parts of
an engine (ADR 0063).

Some packages of the shape worker are compiled for it while its image is built (CUDA extensions,
packages that are on no index). The image already holds them installed; packing those files
again gives the same packages to an engine, without compiling them a second time.

    python -m glaise_engines.repack <site-packages> <output folder> <distribution>...

A distribution is named as its `.dist-info` folder is (`flex_gemm`, `o_voxel`). The wheel holds
every file its RECORD lists inside site-packages, with the tag its WHEEL file gives; scripts
installed outside site-packages are left out.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import sys
import zipfile
from pathlib import Path

# The date of every file in a wheel: the same files give the same wheel, whenever it is packed.
EPOCH = (1980, 1, 1, 0, 0, 0)


class RepackError(Exception):
    pass


def _digest(data: bytes) -> str:
    raw = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _dist_info(site: Path, name: str) -> Path:
    found = [
        path
        for path in site.glob("*.dist-info")
        if path.name.removesuffix(".dist-info").rsplit("-", 1)[0].lower() == name.lower()
    ]
    if len(found) != 1:
        raise RepackError(f"{name}: {len(found)} installed distributions of that name in {site}")
    return found[0]


def repack(site: Path, name: str, out: Path) -> Path:
    """Writes the wheel of the installed distribution `name` into `out`, and returns its path."""
    info = _dist_info(site, name)
    tags = [
        line.split(":", 1)[1].strip()
        for line in (info / "WHEEL").read_text().splitlines()
        if line.startswith("Tag:")
    ]
    if not tags:
        raise RepackError(f"{name}: its WHEEL file gives no tag")
    distribution, version = info.name.removesuffix(".dist-info").rsplit("-", 1)
    record_name = f"{info.name}/RECORD"
    files = []
    with (info / "RECORD").open(newline="") as record:
        for row in csv.reader(record):
            if not row:
                continue
            path = row[0]
            # Scripts and data installed outside site-packages, and what Python compiled.
            if path.startswith("..") or path == record_name or "__pycache__/" in path:
                continue
            files.append(path)
    out.mkdir(parents=True, exist_ok=True)
    wheel = out / f"{distribution}-{version}-{tags[0]}.whl"
    rows = []
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            source = site / path
            if not source.is_file():
                raise RepackError(f"{name}: {path} is in its RECORD but not installed")
            data = source.read_bytes()
            archive.writestr(zipfile.ZipInfo(path, date_time=EPOCH), data)
            rows.append((path, _digest(data), str(len(data))))
        text = io.StringIO()
        writer = csv.writer(text, lineterminator="\n")
        writer.writerows(rows)
        writer.writerow((record_name, "", ""))
        archive.writestr(
            zipfile.ZipInfo(record_name, date_time=(1980, 1, 1, 0, 0, 0)), text.getvalue()
        )
    return wheel


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    site, out, names = Path(args[0]), Path(args[1]), args[2:]
    try:
        for name in names:
            print(repack(site, name, out).name)
    except RepackError as error:
        print(f"repack: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
