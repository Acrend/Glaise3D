"""The worker with a fake server: parameters, the review, memory operations, cancellation."""

from __future__ import annotations

import threading

import pytest
from conftest import GOOD_ANSWER, FakeServer, make_job

from glaise_judge.worker import MODEL_ID, JudgeWorker, ReviewParams
from glaise_worker import Cancelled, InvalidParams
from glaise_worker.params import json_schema, parse


def review(worker, tmp_path, image, cancel=None, **params):
    job, seen = make_job(tmp_path, cancel)
    values = parse(ReviewParams, {"image": image, **params})
    worker.load(worker.models[0], job)
    return worker.review(values, job), seen


def test_the_schema_asks_only_for_the_picture():
    schema = json_schema(ReviewParams)
    assert schema["required"] == ["image"]
    assert schema["properties"]["language"]["enum"] == ["en", "fr"]
    with pytest.raises(InvalidParams):
        parse(ReviewParams, {"image": "jobs/x/image.png", "language": "de"})


def test_the_worker_offers_one_task_on_one_model_that_allows_commercial_use(worker):
    [spec] = worker.tasks()
    assert (spec.name, spec.model, spec.lane) == ("image.review", MODEL_ID, "gpu")
    [model] = worker.models
    assert (model.licence.name, model.licence.commercial_use) == ("Apache-2.0", "allowed")
    assert model.parked_ram_mb == 0  # nothing is kept when the model leaves the GPU


def test_a_review_is_the_whole_result_and_writes_no_file(worker, tmp_path, teapot):
    result, seen = review(worker, tmp_path, teapot, request="a blue teapot", language="fr")
    assert result.artefacts == []
    assert result.metadata["source_image"] == teapot
    opinion = result.metadata["review"]
    assert opinion["score"] == 88 and opinion["language"] == "fr"
    assert opinion["criteria"][0] == {
        "key": "anatomy",
        "weight": 3,
        "mark": None,
        "finding": "No living being.",
    }
    assert opinion["summary"] == GOOD_ANSWER["summary"]
    assert seen[-1].fraction == 1.0


def test_the_model_gets_the_picture_the_request_the_form_and_the_language(
    worker, server, tmp_path, teapot
):
    review(worker, tmp_path, teapot, request="  a blue teapot ", language="fr")
    [body] = server.bodies
    system, user = body["messages"]
    assert system["content"].endswith("in French.")
    picture_part, text_part = user["content"]
    assert picture_part["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert 'asked for: "a blue teapot"' in text_part["text"]
    assert body["response_format"]["json_schema"]["schema"]["required"][0] == "description"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_a_picture_brought_without_a_request_is_judged_without_one(
    worker, server, tmp_path, teapot
):
    result, _ = review(worker, tmp_path, teapot)
    [body] = server.bodies
    assert "No description was given" in body["messages"][1]["content"][1]["text"]
    form = body["response_format"]["json_schema"]["schema"]["properties"]["criteria"]
    assert "fidelity" not in form["required"]
    # The criterion stays in the review, without a mark: it did not apply.
    opinion = result.metadata["review"]
    assert [c["mark"] for c in opinion["criteria"]] == [None, 9, 9, None, 9]
    assert opinion["score"] == 90
    assert body["messages"][0]["content"].endswith("in English.")


def test_the_model_is_started_once_and_stopped_by_park_and_by_unload(worker, server, tmp_path):
    job, seen = make_job(tmp_path)
    worker.load(worker.models[0], job)
    worker.load(worker.models[0], job)
    assert server.started == [(tmp_path / "model.gguf", tmp_path / "mmproj.gguf")]
    assert [p.label for p in seen][-1] == "Model ready"

    worker.park()
    assert not server.alive
    worker.load(worker.models[0], job)
    assert len(server.started) == 2  # parked means gone: the next load starts it again
    worker.unload()
    assert not server.alive
    worker.unload()  # harmless when nothing is loaded


def test_a_path_outside_the_data_directory_is_refused(worker, tmp_path):
    with pytest.raises(InvalidParams, match="inside the data directory"):
        review(worker, tmp_path, "../secret.png")
    with pytest.raises(InvalidParams, match="no file"):
        review(worker, tmp_path, "jobs/none/image.png")


def test_an_answer_that_is_not_the_form_is_an_error_that_quotes_it(tmp_path, teapot):
    server = FakeServer()
    server.text = "I cannot look at pictures."
    worker = JudgeWorker(server=server, find_weights=lambda _job: (tmp_path, tmp_path))
    with pytest.raises(RuntimeError, match=r"did not answer with the form.*I cannot look"):
        review(worker, tmp_path, teapot)


def test_text_around_the_form_is_ignored(tmp_path, teapot):
    server = FakeServer()
    server.text = "Here it is:\n" + server.text + "\nDone."
    worker = JudgeWorker(server=server, find_weights=lambda _job: (tmp_path, tmp_path))
    result, _ = review(worker, tmp_path, teapot, request="a blue teapot")
    assert result.metadata["review"]["score"] == 88


def test_a_cancellation_while_the_model_writes_stops_the_job(worker, server, tmp_path, teapot):
    cancel = threading.Event()
    job, _ = make_job(tmp_path, cancel)
    worker.load(worker.models[0], job)
    cancel.set()
    with pytest.raises(Cancelled):
        worker.review(parse(ReviewParams, {"image": teapot}), job)
