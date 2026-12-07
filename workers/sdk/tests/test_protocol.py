"""The behaviours the Rust simulated worker's tests cover, over real HTTP against the demo worker.

Each answer is also checked against the protocol document by the client (see conftest.py).
"""

from __future__ import annotations

import http.client
import json
import socket
import urllib.parse
import urllib.request

import pytest
from jsonschema import Draft202012Validator

from glaise_worker.server import DEFAULT_LISTEN


def test_manifest_speaks_protocol_one(fast):
    status, manifest = fast.get("/v1/manifest")
    assert status == 200
    assert manifest["protocol"] == {"major": 1, "minor": 4}
    assert manifest["name"] == "demo" and manifest["simulated"] is True
    task = manifest["tasks"][0]
    assert (task["name"], task["lane"], task["model"]) == ("demo.generate", "gpu", "demo-model")
    assert task["models"] == ["demo-model", "demo-model-small"]
    model = manifest["models"][0]
    assert model["memory"] == {"vram_mb": 1000, "ram_mb": 2000}
    assert model["parked_ram_mb"] == 500
    assert model["licence"]["commercial_use"] == "allowed"
    variant = manifest["models"][1]
    assert (variant["role"], variant["variant_of"], variant["variant"]) == (
        "image",
        "demo-model",
        "small",
    )
    assert variant["summary"]


def test_params_schema_is_json_schema_and_agrees_with_the_checks(fast):
    schema = fast.get("/v1/manifest")[1]["tasks"][0]["params_schema"]
    Draft202012Validator.check_schema(schema)
    check = Draft202012Validator(schema)
    assert schema["required"] == ["prompt"] and schema["additionalProperties"] is False
    choice = schema["properties"]["model"]
    assert choice["default"] == "demo-model"
    assert choice["enum"] == ["demo-model", "demo-model-small"]
    assert choice["description"]
    assert check.is_valid({"prompt": "a", "model": "demo-model-small"})
    assert check.is_valid({"prompt": "a", "width": 256, "seed": None})
    for bad in [{}, {"prompt": ""}, {"prompt": "a", "width": 10}, {"prompt": "a", "x": 1}]:
        assert not check.is_valid(bad), bad
        assert fast.run("j", params=bad)[0] == 400, bad


def test_run_succeeds_and_keeps_the_model_on_the_gpu(stepped):
    assert stepped.status()["model"]["placement"] == "none"
    assert stepped.run("j1")[0] == 200
    job, seen = stepped.wait()

    assert job["state"] == "succeeded"
    fractions = [fraction for _, fraction in seen]
    assert fractions == sorted(fractions), f"the fraction went down: {seen}"
    assert job["progress"]["fraction"] == 1.0
    assert seen[0][0] == "loading"  # the first run paid for loading

    artefact = job["result"]["artefacts"][0]
    assert artefact["path"] == "jobs/j1/demo.svg" and artefact["media_type"] == "image/svg+xml"
    file = stepped.data_dir / artefact["path"]
    assert file.stat().st_size == artefact["bytes"]
    assert "a red &lt;fox&gt;" in file.read_text()
    assert job["result"]["metadata"]["prompt"] == "a red <fox>"
    measure = job["result"]["measure"]
    assert measure["duration_ms"] > 0 and measure["ram_peak_mb"] >= 0

    status = stepped.status()
    assert status["busy"] is False
    assert status["model"] == {"id": "demo-model", "placement": "gpu"}


def test_a_busy_worker_refuses_everything_that_would_change_its_job(slow):
    assert slow.run("j1")[0] == 200
    status, error = slow.run("j2")
    assert (status, error["code"]) == (409, "conflict")
    assert slow.status()["busy"] is True
    for path, body in [("/v1/load", {"job_id": "l"}), ("/v1/park", {}), ("/v1/unload", {})]:
        assert slow.post(path, body)[0] == 409, path
    assert slow.post("/v1/cancel")[0] == 200
    slow.wait()


def test_cancel_ends_the_job_as_cancelled_and_is_harmless_when_idle(slow):
    assert slow.post("/v1/cancel")[0] == 200  # nothing runs: still acknowledged
    slow.run("j1")
    assert slow.post("/v1/cancel") == (200, {})
    job, _ = slow.wait()
    assert job["state"] == "cancelled" and job["result"] is None and job["error"] is None
    assert slow.status()["busy"] is False


def test_a_cancel_sent_while_idle_does_not_leak_into_the_next_job(start):
    client = start(speed=0.02)
    client.post("/v1/cancel")
    client.run("j1")
    assert client.wait()[0]["state"] == "succeeded"


def test_simulated_out_of_memory_fails_with_that_code_and_loses_the_model(fast):
    fast.run("j1", params={"prompt": "a", "simulate_failure": "out_of_memory"})
    job, _ = fast.wait()
    assert job["state"] == "failed" and job["error"]["code"] == "out_of_memory"
    assert fast.status()["model"] == {"id": None, "placement": "none"}


def test_simulated_internal_failure_is_internal(fast):
    fast.run("j1", params={"prompt": "a", "simulate_failure": "internal"})
    job, _ = fast.wait()
    assert job["error"] == {"code": "internal", "message": "simulated failure"}
    assert fast.status()["model"]["placement"] == "gpu"  # only an out-of-memory loses the model


def test_park_and_unload_move_the_model_and_the_next_run_loads_it_again(stepped):
    stepped.run("j1")
    stepped.wait()

    assert stepped.post("/v1/park")[0] == 200
    status = stepped.status()
    assert status["model"] == {"id": "demo-model", "placement": "ram"}
    assert status["memory"]["vram_used_mb"] == 0

    assert stepped.post("/v1/unload")[0] == 200
    assert stepped.status()["model"] == {"id": None, "placement": "none"}

    stepped.run("j2")
    job, seen = stepped.wait()
    assert job["state"] == "succeeded"
    assert seen[0][0] == "loading" and any(stage == "sampling" for stage, _ in seen)
    assert stepped.status()["model"]["placement"] == "gpu"


def test_a_run_from_ram_goes_through_loading_too(stepped):
    stepped.run("j1")
    assert stepped.wait()[0]["state"] == "succeeded"
    assert stepped.post("/v1/park")[0] == 200
    # Still in memory, only off the GPU: the next run reloads from RAM, not from nothing.
    assert stepped.status()["model"] == {"id": "demo-model", "placement": "ram"}
    stepped.run("j2")
    job, seen = stepped.wait()
    assert job["state"] == "succeeded"
    assert seen[0][0] == "loading"
    assert stepped.status()["model"] == {"id": "demo-model", "placement": "gpu"}


def test_load_is_a_job_that_puts_the_model_on_the_gpu_and_config_is_stored(fast):
    assert fast.post("/v1/load", {"job_id": "l1"})[0] == 200
    job, _ = fast.wait()
    assert job["kind"] == "load" and job["state"] == "succeeded"
    assert job["result"]["artefacts"] == []
    assert fast.status()["model"]["placement"] == "gpu"
    assert fast.post("/v1/config", {"vram_budget_mb": 12000, "ram_budget_mb": 40000})[0] == 200
    assert fast.post("/v1/config", {})[0] == 200
    assert fast.post("/v1/config", {"vram_budget_mb": "lots"})[0] == 400


def test_config_remembers_the_hugging_face_token_until_a_config_without_it(fast):
    from glaise_worker import weights

    try:
        assert fast.post("/v1/config", {"hugging_face_token": "hf_secret"})[0] == 200
        assert weights.current_token() == "hf_secret"
        assert fast.post("/v1/config", {"hugging_face_token": 7})[0] == 400
        assert weights.current_token() == "hf_secret"
        assert fast.post("/v1/config", {"vram_budget_mb": 1000})[0] == 200
        assert weights.current_token() is None  # absent: back to the environment
    finally:
        weights.set_token(None)


def test_load_of_an_unknown_model_is_refused(fast):
    status, error = fast.post("/v1/load", {"job_id": "l1", "model": "nope"})
    assert (status, error["code"]) == (400, "invalid_params")
    assert fast.status()["busy"] is False


def test_unsafe_output_dirs_are_refused_before_anything_starts(fast):
    for bad in ["../escape", "/etc", "a/../../b", "", ".", "a/./b"]:
        status, error = fast.run("j", output_dir=bad)
        assert (status, error["code"]) == (400, "invalid_params"), bad
        assert "output_dir" in error["message"]
    assert fast.status()["busy"] is False and fast.status()["job"] is None
    assert not (fast.data_dir.parent / "escape").exists()


def test_unknown_task_and_bad_parameters_name_the_problem(fast):
    status, error = fast.run("j", task="nope.nothing")
    assert status == 400 and "nope.nothing" in error["message"]
    for params, field in [
        ({}, "prompt"),
        ({"prompt": ""}, "prompt"),
        ({"prompt": "a", "oops": 1}, "oops"),
        ({"prompt": "a", "width": 10}, "width"),
        ({"prompt": "a", "width": True}, "width"),
        ({"prompt": "a", "seed": -1}, "seed"),
        ({"prompt": "a", "simulate_failure": "boom"}, "simulate_failure"),
        ("not an object", "params"),
    ]:
        status, error = fast.run("j", params=params)
        assert (status, error["code"]) == (400, "invalid_params"), params
        assert f"`{field}`" in error["message"], error
    assert fast.status()["busy"] is False


def test_malformed_requests_and_unknown_paths(fast):
    assert fast.call("POST", "/v1/run", raw=b"{not json")[0] == 400
    assert fast.call("POST", "/v1/run", raw=b"")[0] == 400
    assert fast.call("POST", "/v1/run", raw=b'{"x": NaN}')[0] == 400
    assert fast.call("POST", "/v1/run", body=[1, 2])[0] == 400
    assert (
        fast.post(
            "/v1/run", {"job_id": "", "task": "demo.generate", "params": {}, "output_dir": "x"}
        )[0]
        == 400
    )
    status, error = fast.get("/v1/nothing")
    assert (status, error["code"]) == (404, "not_found")
    assert fast.call("GET", "/v1/run")[0] == 404
    assert fast.post("/v1/manifest")[0] == 404


def test_a_request_a_web_page_could_send_is_refused(fast):
    # What a page of any site can send with fetch(..., {mode: "no-cors"}), with no preflight.
    token = b'{"hugging_face_token": "hf_from_a_web_page"}'
    for content_type in ["text/plain;charset=UTF-8", "application/x-www-form-urlencoded"]:
        status, error = fast.call(
            "POST", "/v1/config", raw=token, headers={"Content-Type": content_type}
        )
        assert (status, error["code"]) == (415, "invalid_params"), content_type
    status, error = fast.call("POST", "/v1/cancel", raw=b"", headers={"Content-Type": "text/plain"})
    assert (status, error["code"]) == (415, "invalid_params")
    # A Blob without a type goes out with no Content-Type at all, in one piece or in chunks.
    address = urllib.parse.urlsplit(fast.base)
    for chunked in [False, True]:
        connection = http.client.HTTPConnection(address.hostname, address.port, timeout=10)
        connection.request(
            "POST",
            "/v1/cancel" if chunked else "/v1/config",
            body=iter([token]) if chunked else token,
            encode_chunked=chunked,
        )
        assert connection.getresponse().status == 415, chunked
        connection.close()

    # A browser adds Origin to every write a page sends to another site, even without a body.
    run = {
        "job_id": "j",
        "task": "demo.generate",
        "params": {"prompt": "a fox"},
        "output_dir": "jobs/j",
    }
    for method, path, body in [
        ("POST", "/v1/cancel", None),
        ("POST", "/v1/run", run),
        ("GET", "/v1/status", None),
    ]:
        status, error = fast.call(method, path, body, headers={"Origin": "http://evil.example"})
        assert (status, error["code"]) == (403, "forbidden"), path
    assert fast.status()["job"] is None, "nothing was run"
    # The very same run, sent by the control plane, is accepted.
    assert fast.post("/v1/run", run)[0] == 200


def test_a_body_sent_in_chunks_is_read_to_its_end_before_the_answer(fast):
    # Answering before the last chunk, then closing, would reset the connection under a client
    # that is still writing: it would see a broken pipe instead of the refusal.
    address = urllib.parse.urlsplit(fast.base)
    with socket.create_connection((address.hostname, address.port), timeout=10) as client:
        client.sendall(
            b"POST /v1/cancel HTTP/1.1\r\nHost: worker\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"5\r\nhello\r\n"
        )
        client.settimeout(0.3)
        with pytest.raises(TimeoutError):
            client.recv(1)  # no answer while the body goes on
        client.settimeout(10)
        client.sendall(b"6\r\n world\r\n0\r\n\r\n")
        answer = client.makefile("rb").read()
    assert answer.startswith(b"HTTP/1.0 415 "), answer[:40]
    assert b'"invalid_params"' in answer

    # A body sent in chunks with the right type is read like any other.
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=10)
    connection.request(
        "POST",
        "/v1/config",
        body=iter([b'{"vram_budget_mb": ', b"8000}"]),
        headers={"Content-Type": "application/json"},
        encode_chunked=True,
    )
    assert connection.getresponse().status == 200
    connection.close()


def test_the_control_plane_may_post_without_a_body_or_a_content_type(fast):
    # Its cancel, park and unload carry no body: nothing to label.
    request = urllib.request.Request(fast.base + "/v1/cancel", method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
    assert (
        fast.call(
            "POST", "/v1/cancel", headers={"Content-Type": "Application/JSON; charset=utf-8"}
        )[0]
        == 200
    )


def test_a_worker_listens_on_this_machine_only_by_default():
    assert DEFAULT_LISTEN == "127.0.0.1:8000"


def test_status_reports_the_last_job_until_another_replaces_it(fast):
    fast.run("j1")
    fast.wait()
    assert fast.status()["job"]["id"] == "j1"
    fast.run("j2")
    fast.wait()
    assert fast.status()["job"]["id"] == "j2"


def test_answers_are_json(fast):
    with urllib.request.urlopen(fast.base + "/v1/manifest") as response:
        assert response.headers["Content-Type"] == "application/json"
        assert json.loads(response.read())["name"] == "demo"
