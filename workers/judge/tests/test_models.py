"""Model selection through the SDK with the judge's fake llama.cpp server."""

from __future__ import annotations

import json
import time

import pytest
from conftest import GOOD_ANSWER, GOOD_MODEL_ANSWER

from glaise_judge.worker import MODEL_ID, JudgeWorker
from glaise_worker import weights
from glaise_worker.engine import ApiError, Engine


@pytest.mark.parametrize("task", ["image.review", "model.review"])
def test_each_review_loads_the_chosen_snapshot_and_releases_the_previous_one(
    task, tmp_path, teapot, board, server, monkeypatch
):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "cache"))
    requested_repos = []

    def ensure(job, repos):
        assert not server.alive
        [repo] = repos
        assert repos == job.model.repos
        requested_repos.append(repo.id)
        return [tmp_path / repo.id]

    monkeypatch.setattr(weights, "ensure", ensure)
    engine = Engine(JudgeWorker(server=server), tmp_path)
    if task == "model.review":
        inputs = {"board": board, "reference": teapot}
        server.text = json.dumps(GOOD_MODEL_ANSWER)
    else:
        inputs = {"image": teapot}
        server.text = json.dumps(GOOD_ANSWER)

    for index, choice in enumerate((None, "gemma-4-12b", "gemma-4-12b", "qwen3.8-27b", None)):
        params = dict(inputs) if choice is None else {**inputs, "model": choice}
        engine.run(
            {"job_id": str(index), "task": task, "output_dir": f"jobs/{index}", "params": params}
        )
        deadline = time.monotonic() + 5.0
        status = engine.status()
        while status.busy and time.monotonic() < deadline:
            time.sleep(0.005)
            status = engine.status()
        assert status.job.state == "succeeded", status.job.error
        assert status.model.id == status.job.model == (choice or MODEL_ID)
        body = server.bodies[-1]
        if choice == "gemma-4-12b":
            assert "chat_template_kwargs" not in body
        else:
            assert body["chat_template_kwargs"] == {"enable_thinking": False}

    expected = [
        ("unsloth/Qwen3.5-9B-GGUF", "Qwen3.5-9B-Q8_0.gguf"),
        ("unsloth/gemma-4-12b-it-GGUF", "gemma-4-12b-it-Q8_0.gguf"),
        ("unsloth/Qwen3.8-27B-GGUF", "Qwen3.8-27B-UD-Q5_K_M.gguf"),
        ("unsloth/Qwen3.5-9B-GGUF", "Qwen3.5-9B-Q8_0.gguf"),
    ]
    assert requested_repos == [repo for repo, _ in expected]
    assert server.started == [
        (tmp_path / repo / model, tmp_path / repo / "mmproj-F16.gguf") for repo, model in expected
    ]
    assert server.contexts == [16384] * len(expected)
    assert server.stopped == 3

    with pytest.raises(ApiError, match="unknown model 'unknown-variant'") as error:
        engine.run(
            {
                "job_id": "unknown",
                "task": task,
                "output_dir": "jobs/unknown",
                "params": {**inputs, "model": "unknown-variant"},
            }
        )
    assert (error.value.status, error.value.info.code) == (400, "invalid_params")
    assert engine.status().model.id == MODEL_ID
    assert server.stopped == 3
