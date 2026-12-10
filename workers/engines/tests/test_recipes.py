"""The recipes against the repository: every project and lock they name exists."""

from __future__ import annotations

from pathlib import Path

import pytest
import tomllib

from glaise_engines.install import launch_file
from glaise_engines.recipes import BLENDER_AS_MODULE, RECIPES

REPOSITORY = Path(__file__).resolve().parents[3]
WORKERS = REPOSITORY / "workers"


def test_there_is_a_recipe_for_each_worker_the_control_plane_starts():
    assert sorted(RECIPES) == ["animation", "assembly", "image", "judge", "rig", "shape"]


@pytest.mark.parametrize("worker", sorted(RECIPES))
def test_each_environment_is_a_locked_project_with_the_python_it_asks_for(worker):
    for environment in RECIPES[worker].environments:
        project = WORKERS / environment.project
        assert (project / "uv.lock").is_file(), project
        manifest = tomllib.loads((project / "pyproject.toml").read_text())["project"]
        # `>=3.12,<3.13` accepts 3.12: the version given to uv must be one the project accepts.
        lowest = manifest["requires-python"].split(",")[0].removeprefix(">=")
        assert environment.python.startswith(lowest), (worker, environment.python, lowest)
        extras = manifest.get("optional-dependencies", {})
        assert set(environment.extras) <= set(extras), (worker, environment.extras)


@pytest.mark.parametrize("worker", sorted(RECIPES))
def test_the_worker_runs_from_the_code_of_the_application_not_from_the_engine(worker):
    recipe = RECIPES[worker]
    launch = launch_file(recipe)
    assert launch["program"] == "{engine}/venv/bin/python"
    assert launch["args"] == ["-m", f"glaise_{worker}"]
    assert launch["python_path"][0] == "{workers}/sdk/src"
    assert f"{{workers}}/{worker}/src" in launch["python_path"]
    # The worker's environment never holds the SDK: a new version of the application would
    # otherwise need a new engine.
    assert "glaise-worker" in recipe.environments[0].ours


def test_the_blender_stand_in_is_the_one_of_the_image():
    script = REPOSITORY / "docker" / "workers" / "blender-as-module.sh"
    assert script.read_text() == BLENDER_AS_MODULE
