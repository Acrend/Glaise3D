import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from glaise_engines import repack


def install(site, name="flex_gemm", version="1.0.0", tag="cp312-cp312-linux_x86_64"):
    """A distribution as an installer leaves it: its files, and RECORD and WHEEL beside them."""
    package = site / name
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("VALUE = 1\n")
    (package / "_kernels.so").write_bytes(b"\x7fELF compiled")
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "__init__.cpython-312.pyc").write_bytes(b"cached")
    info = site / f"{name}-{version}.dist-info"
    info.mkdir()
    (info / "WHEEL").write_text(f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {tag}\n")
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")
    (info / "RECORD").write_text(
        f"{name}/__init__.py,,\n{name}/_kernels.so,,\n"
        f"{name}/__pycache__/__init__.cpython-312.pyc,,\n"
        f"{info.name}/WHEEL,,\n{info.name}/METADATA,,\n{info.name}/RECORD,,\n"
        f"../../../bin/{name}-tool,,\n"
    )


def test_an_installed_distribution_becomes_a_wheel_that_installs_again(tmp_path):
    site = tmp_path / "site"
    install(site)
    wheel = repack.repack(site, "flex_gemm", tmp_path / "out")
    assert wheel.name == "flex_gemm-1.0.0-cp312-cp312-linux_x86_64.whl"
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        record = archive.read("flex_gemm-1.0.0.dist-info/RECORD").decode()
    assert names == {
        "flex_gemm/__init__.py",
        "flex_gemm/_kernels.so",
        "flex_gemm-1.0.0.dist-info/WHEEL",
        "flex_gemm-1.0.0.dist-info/METADATA",
        "flex_gemm-1.0.0.dist-info/RECORD",
    }
    assert "flex_gemm/_kernels.so,sha256=" in record
    # The same files give the same wheel: a release can be built twice.
    again = repack.repack(site, "flex_gemm", tmp_path / "again")
    assert again.read_bytes() == wheel.read_bytes()


def test_a_wheel_is_refused_when_a_file_of_its_record_is_missing(tmp_path):
    site = tmp_path / "site"
    install(site)
    (site / "flex_gemm" / "_kernels.so").unlink()
    with pytest.raises(repack.RepackError, match=r"_kernels\.so"):
        repack.repack(site, "flex_gemm", tmp_path / "out")


def test_the_command_says_which_distribution_is_not_installed(tmp_path):
    site = tmp_path / "site"
    install(site)
    result = subprocess.run(
        [sys.executable, "-m", "glaise_engines.repack", str(site), str(tmp_path), "o_voxel"],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(Path(repack.__file__).parents[1])},
    )
    assert result.returncode == 1
    assert "o_voxel: 0 installed distributions" in result.stderr
