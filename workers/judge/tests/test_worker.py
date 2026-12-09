"""The worker with a fake server: parameters, the review, memory operations, cancellation."""

from __future__ import annotations

import threading
import time

import pytest
from conftest import GOOD_ANSWER, GOOD_MODEL_ANSWER, FakeServer, make_job

from glaise_judge.worker import MODEL_ID, JudgeWorker, ModelReviewParams, ReviewParams
from glaise_worker import Cancelled, InvalidParams
from glaise_worker.engine import Engine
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


def test_both_tasks_offer_the_three_models_with_qwen_9b_first(worker):
    choices = (MODEL_ID, "gemma-4-12b", "qwen3.8-27b")
    assert [spec.name for spec in worker.tasks()] == ["image.review", "model.review"]
    for spec in worker.tasks():
        assert (spec.model_ids, spec.model, spec.lane) == (choices, MODEL_ID, "gpu")
        selector = spec.schema()["properties"]["model"]
        assert selector["enum"] == list(choices)
        assert selector["default"] == MODEL_ID
    assert [model.id for model in worker.models] == list(choices)
    for model in worker.models:
        assert (model.licence.name, model.licence.commercial_use) == ("Apache-2.0", "allowed")
        assert model.role == "judge"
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
    # Greedy: with sampling, the same picture got 35 in one review and 100 in the next.
    assert body["temperature"] == 0.0
    # The marking examples follow the criteria asked about: here with fidelity.
    assert "fidelity 0-2" in system["content"]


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
    assert "fidelity" not in body["messages"][0]["content"]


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


class StoppingServer(FakeServer):
    """Like `LlamaServer.chat`: a cancellation while the model writes stops the process.

    Each answer waits for `answer_now`, so that a test can look at the job while the model writes.
    """

    def __init__(self, answer=None) -> None:
        super().__init__(answer)
        self.writing = threading.Event()
        self.answer_now = threading.Event()

    def chat(self, body, check):
        if not self.alive:
            raise ConnectionRefusedError("llama-server is not running")
        self.writing.set()
        while not self.answer_now.is_set():
            try:
                check()
            except Cancelled:
                self.stop()
                raise
            time.sleep(0.01)
        return super().chat(body, check)


def engine_with_stopping_server(tmp_path, answer=None):
    server = StoppingServer(answer)

    # One pair of files per model, so that a test can tell which judge was started.
    def find_weights(job):
        return (tmp_path / f"{job.model.id}.gguf", tmp_path / f"{job.model.id}-mmproj.gguf")

    return Engine(JudgeWorker(server=server, find_weights=find_weights), tmp_path), server


def cancel_while_writing(engine, server, request):
    engine.run({**request, "job_id": "first", "output_dir": "jobs/first"})
    assert server.writing.wait(5)
    engine.cancel()
    engine._thread.join(5)
    assert engine.status().job.state == "cancelled"
    assert not server.alive
    server.writing.clear()


@pytest.mark.parametrize("model", ["gemma-4-12b", MODEL_ID])
@pytest.mark.parametrize("task", ["image.review", "model.review"])
def test_a_review_after_a_cancelled_one_starts_the_same_judge_again(
    tmp_path, teapot, board, task, model
):
    # The cancellation stopped llama-server while the SDK still counted the model as loaded:
    # the next review must load that model again, in the loading stage of the job.
    params = {"image": teapot} if task == "image.review" else {"board": board}
    answer = GOOD_ANSWER if task == "image.review" else GOOD_MODEL_ANSWER
    engine, server = engine_with_stopping_server(tmp_path, answer)
    request = {"task": task, "model": model, "params": params}
    cancel_while_writing(engine, server, request)
    assert engine.status().model.placement == "none"

    engine.run({**request, "job_id": "second", "output_dir": "jobs/second"})
    assert server.writing.wait(5)
    status = engine.status()
    assert status.job.progress.fraction < 1.0  # the model writes: the job is not done
    assert status.model.placement == "gpu"
    server.answer_now.set()
    engine._thread.join(5)
    status = engine.status()
    assert status.job.state == "succeeded", status.job.error
    weights = tmp_path / f"{model}.gguf"
    assert [started for started, _ in server.started] == [weights, weights]
    assert server.alive


def test_a_load_after_a_cancelled_review_starts_the_server_again(tmp_path, teapot):
    engine, server = engine_with_stopping_server(tmp_path)
    cancel_while_writing(engine, server, {"task": "image.review", "params": {"image": teapot}})

    engine.load({"job_id": "load", "model": MODEL_ID})
    engine._thread.join(5)
    status = engine.status()
    assert status.job.state == "succeeded", status.job.error
    assert (status.model.placement, status.model.id) == ("gpu", MODEL_ID)
    assert len(server.started) == 2
    assert server.alive


# ─── The review of a 3D model ────────────────────────────────────────────────────────────────────


def review_model(tmp_path, board, **params):
    server = FakeServer(GOOD_MODEL_ANSWER)
    files = (tmp_path / "model.gguf", tmp_path / "mmproj.gguf")
    worker = JudgeWorker(server=server, find_weights=lambda _job: files)
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    values = parse(ModelReviewParams, {"board": board, **params})
    return worker.review_model(values, job), server


def test_the_board_comes_first_among_the_names_of_the_parameters():
    # The control plane hangs a job under the first of its parameters, in the order of their
    # names, that names a file of a job: the review of a model must hang under the model.
    schema = json_schema(ModelReviewParams)
    assert schema["required"] == ["board"]
    paths = [name for name in sorted(schema["properties"]) if name in ("board", "reference")]
    assert paths == ["board", "reference"]


def test_a_model_is_judged_on_its_board_beside_its_reference_picture(tmp_path, board, teapot):
    result, server = review_model(tmp_path, board, reference=teapot, request="a blue teapot")
    assert result.artefacts == []
    assert result.metadata["source_board"] == board
    assert result.metadata["source_image"] == teapot
    opinion = result.metadata["review"]
    assert [c["key"] for c in opinion["criteria"]] == [
        "geometry",
        "all_sides",
        "anatomy",
        "fidelity",
        "textures",
    ]
    # (8*3 + 9*3 + 9*2 + 7*2) / 10 = 8.3
    assert opinion["score"] == 83
    [body] = server.bodies
    reference_part, board_part, text_part = body["messages"][1]["content"]
    assert reference_part["type"] == board_part["type"] == "image_url"
    assert "The first picture is the reference" in text_part["text"]
    assert 'Description of the object: "a blue teapot"' in text_part["text"]
    form = body["response_format"]["json_schema"]["schema"]["properties"]["criteria"]
    assert form["required"] == ["geometry", "all_sides", "anatomy", "fidelity", "textures"]


def test_a_model_without_its_picture_is_not_asked_about_fidelity(tmp_path, board):
    result, server = review_model(tmp_path, board)
    [body] = server.bodies
    board_part, text_part = body["messages"][1]["content"]
    assert board_part["type"] == "image_url"
    assert "reference" not in text_part["text"]
    form = body["response_format"]["json_schema"]["schema"]["properties"]["criteria"]
    assert "fidelity" not in form["required"]
    opinion = result.metadata["review"]
    assert [c["mark"] for c in opinion["criteria"]] == [8, 9, None, None, 7]
    assert "source_image" not in result.metadata


def test_a_board_that_is_not_a_picture_is_refused_by_its_name(tmp_path, board):
    (tmp_path / board).write_text("not a picture")
    with pytest.raises(InvalidParams, match="`board`"):
        review_model(tmp_path, board)


def test_the_vram_of_the_model_process_is_reported_while_it_runs(tmp_path, teapot):
    server = FakeServer()
    free = iter([20000, 8000])
    worker = JudgeWorker(
        server=server,
        find_weights=lambda _job: (tmp_path, tmp_path),
        free_vram_mb=lambda: next(free),
    )
    assert worker.vram_used_mb() == 0
    review(worker, tmp_path, teapot)
    assert worker.vram_used_mb() == 12000
    worker.unload()
    assert worker.vram_used_mb() == 0


@pytest.mark.parametrize(
    ("readings", "held"),
    [
        ([20000, 8000], 12000),  # measured: what the card lost
        ([20000, 14000], 6000),  # measured, and not the declared figure
        ([20000, 0], 20000),  # measured: a card read as full is a reading
        ([None, 8000], 12000),  # declared: nothing to subtract from
        ([20000, None], 12000),  # declared: a missing reading is not a card read as full
        ([None, None], 12000),  # declared: no card could be read
    ],
)
def test_a_card_that_cannot_be_read_counts_the_declared_memory(tmp_path, readings, held):
    free = iter(readings)
    worker = JudgeWorker(
        server=FakeServer(),
        find_weights=lambda _job: (tmp_path, tmp_path),
        free_vram_mb=lambda: next(free),
    )
    model = worker.models[0]
    assert model.vram_mb == 12000
    job, _ = make_job(tmp_path)
    worker.load(model, job)
    assert worker.vram_used_mb() == held
