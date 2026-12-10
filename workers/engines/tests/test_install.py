"""Installing an engine, with a uv that only writes down what it is asked and a local archive."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

from glaise_engines import install as installer
from glaise_engines.recipes import Archive, Environment, File, Launch, Recipe

FAKE_UV = """#!{python}
import json, os, sys
from pathlib import Path
with open({log!r}, "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1] == "sync":
    environment = Path(os.environ["UV_PROJECT_ENVIRONMENT"])
    (environment / "bin").mkdir(parents=True, exist_ok=True)
    (environment / "bin" / "python").write_text("")
sys.exit(int(os.environ.get("FAKE_UV_FAILS", "0")))
"""


def tar_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """A workers folder with one project, a fake uv, and a recipe that uses both."""
    workers = tmp_path / "workers"
    (workers / "demo").mkdir(parents=True)
    (workers / "demo" / "uv.lock").write_text("version = 1\n")
    log = tmp_path / "uv.log"
    uv = tmp_path / "uv"
    uv.write_text(FAKE_UV.format(python=sys.executable, log=str(log)))
    uv.chmod(0o755)

    server = tar_bytes(
        {"pkg-1.0/server": b"#!/bin/sh\n", "pkg-1.0/libx.so": b"", "pkg-1.0/doc/a": b""}
    )
    archive = tmp_path / "server.tar.gz"
    archive.write_bytes(server)
    wheel = tmp_path / "w-1-py3-none-any.whl"
    wheel.write_bytes(b"a wheel")
    environment = Environment(
        "venv",
        "demo",
        "3.12",
        extras=("native",),
        ours=("glaise-worker",),
        wheels=(File(wheel.as_uri(), hashlib.sha256(b"a wheel").hexdigest()),),
    )
    recipe = Recipe(
        worker="demo",
        environments=(environment,),
        archives=(
            Archive(
                File(archive.as_uri(), hashlib.sha256(server).hexdigest()),
                folder="server",
                strip=1,
                keep=("server", "lib*.so*"),
            ),
        ),
        parts=True,
        scripts=(("bin/tool", "#!/bin/sh\n"),),
        launch=Launch("glaise_demo", "venv", ("{workers}/sdk/src", "{workers}/demo/src")),
    )
    monkeypatch.setitem(installer.RECIPES, "demo", recipe)

    parts = tmp_path / "parts"
    parts.mkdir()
    content = tar_bytes(
        {"code/tool/main.py": b"print()\n", "wheels/venv/x-1-py3-none-any.whl": b""}
    )
    (parts / "glaise3d-engine-demo-1.2.3.tar.gz").write_bytes(content)
    (parts / "glaise3d-engine-demo-1.2.3.tar.gz.sha256").write_text(
        f"{hashlib.sha256(content).hexdigest()}  glaise3d-engine-demo-1.2.3.tar.gz\n"
    )
    return {
        "engines": tmp_path / "engines",
        "workers": workers,
        "uv": str(uv),
        "log": log,
        "parts": str(parts),
        "archive": archive,
    }


def run_install(setup, report=None, version="1.2.3"):
    events: list[dict] = []
    installer.install(
        "demo",
        setup["engines"],
        setup["workers"],
        version=version,
        uv=setup["uv"],
        parts=setup["parts"],
        report=report or events.append,
    )
    return events


def test_an_engine_is_installed_step_by_step_and_marked_complete_last(setup):
    events = run_install(setup)
    labels = [event["label"] for event in events if "label" in event]
    assert labels == [
        "Python packages of demo",
        "w-1-py3-none-any.whl into venv",
        "server.tar.gz",
        "Parts built for Glaise3D 1.2.3",
        "Last touches",
    ]
    assert [event["step"] for event in events if "step" in event] == [1, 2, 3, 4, 5]
    assert events[-1] == {"done": True}

    engine = setup["engines"] / "demo"
    assert json.loads((engine / "installed.json").read_text())["version"] == "1.2.3"
    # Only the files asked for, from the top of the archive.
    assert sorted(path.name for path in (engine / "server").iterdir()) == ["libx.so", "server"]
    assert (engine / "code" / "tool" / "main.py").is_file()
    assert (engine / "bin" / "tool").stat().st_mode & 0o111
    launch = json.loads((engine / "launch.json").read_text())
    assert launch["program"] == "{engine}/venv/bin/python"
    assert launch["args"] == ["-m", "glaise_demo"]


def test_uv_syncs_the_lock_without_our_packages_then_installs_the_parts_wheels(setup):
    run_install(setup)
    calls = [json.loads(line) for line in setup["log"].read_text().splitlines()]
    sync, wheel, wheels = calls
    assert sync[:2] == ["sync", "--project"]
    assert "--frozen" in sync and "--no-install-project" in sync
    assert sync[sync.index("--python") + 1] == "3.12"
    assert sync[sync.index("--extra") + 1] == "native"
    assert sync[sync.index("--no-install-package") + 1] == "glaise-worker"
    # A wheel keeps its own name: uv reads its version there.
    assert Path(wheel[-1]).name == "w-1-py3-none-any.whl" and "--no-deps" in wheel
    assert wheels[:2] == ["pip", "install"] and "--no-deps" in wheels
    assert wheels[-1].endswith("x-1-py3-none-any.whl")


def test_the_state_follows_the_lock_files(setup):
    engines, workers = setup["engines"], setup["workers"]
    assert installer.state(engines, workers, "demo")["state"] == "absent"
    run_install(setup)
    installed = installer.state(engines, workers, "demo")
    assert installed["state"] == "installed" and installed["bytes"] > 0
    # A new version of the application with another lock: the engine must be brought up to date.
    (workers / "demo" / "uv.lock").write_text("version = 2\n")
    assert installer.state(engines, workers, "demo")["state"] == "outdated"


def test_a_file_that_is_not_the_one_pinned_fails_the_installation_and_says_so(setup):
    setup["archive"].write_bytes(b"something else")
    events: list[dict] = []
    with pytest.raises(installer.InstallError, match="SHA-256"):
        run_install(setup, report=events.append)
    assert "SHA-256" in events[-1]["error"]
    state = installer.state(setup["engines"], setup["workers"], "demo")
    assert state["state"] == "failed" and "SHA-256" in state["error"]


def test_parts_missing_from_a_release_are_explained(setup):
    with pytest.raises(installer.InstallError, match="GLAISE_ENGINE_PARTS"):
        run_install(setup, version="9.9.9")


def test_a_failed_uv_fails_the_installation_with_its_last_words(setup, monkeypatch):
    monkeypatch.setenv("FAKE_UV_FAILS", "1")
    with pytest.raises(installer.InstallError, match="uv sync failed"):
        run_install(setup)


def test_removing_the_last_engine_removes_the_shared_cache_too(setup):
    run_install(setup)
    (setup["engines"] / ".uv-cache").mkdir()
    installer.remove("demo", setup["engines"], uv=setup["uv"])
    assert not (setup["engines"] / "demo").exists()
    assert not (setup["engines"] / ".uv-cache").exists()
