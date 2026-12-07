"""The talking to llama.cpp's server, against a small HTTP server of the standard library."""

from __future__ import annotations

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from glaise_judge import llama
from glaise_judge.llama import LlamaServer
from glaise_worker import Cancelled


class FakeProcess:
    """A child process that runs until it is terminated, or that has already ended."""

    def __init__(self, output: str = "", ended: bool = False) -> None:
        self.stdout = io.StringIO(output)
        self.ended = ended
        self.terminated = False

    def poll(self) -> int | None:
        return 1 if self.ended else None

    def terminate(self) -> None:
        self.terminated = self.ended = True

    def wait(self, timeout: float | None = None) -> int:
        return 0


class Handler(BaseHTTPRequestHandler):
    """Answers like llama.cpp: `/health`, and a chat completion the test chooses."""

    release = threading.Event()  # set: answer at once; cleared: hold the answer back
    status = 200
    seen: list[dict] = []

    def log_message(self, *_args) -> None:
        pass

    def do_GET(self) -> None:
        self._send(200, {"status": "ok"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        Handler.seen.append(body)
        Handler.release.wait(timeout=10)
        if Handler.status == 200:
            self._send(200, {"choices": [{"message": {"content": "{}"}}]})
        else:
            self._send(Handler.status, {"error": {"message": "the picture is too large"}})

    def _send(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def port(monkeypatch):
    monkeypatch.setattr(llama, "POLL_S", 0.01)
    Handler.release.set()
    Handler.status = 200
    Handler.seen = []
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield http.server_address[1]
    Handler.release.set()
    http.shutdown()
    http.server_close()


def started(port: int, process: FakeProcess | None = None) -> tuple[LlamaServer, FakeProcess]:
    process = process or FakeProcess()
    server = LlamaServer(port=port, popen=lambda *_args, **_kwargs: process)
    server.start(Path("model.gguf"), Path("mmproj.gguf"), lambda: None)
    return server, process


def test_the_command_names_both_files_and_keeps_the_server_local():
    command = LlamaServer(port=9000).command(Path("/m/model.gguf"), Path("/m/mmproj.gguf"))
    assert command[0] == "llama-server"
    assert command[command.index("--model") + 1] == "/m/model.gguf"
    assert command[command.index("--mmproj") + 1] == "/m/mmproj.gguf"
    assert command[command.index("--host") + 1] == "127.0.0.1"
    assert command[command.index("--port") + 1] == "9000"
    assert command[command.index("--temp") + 1] == "0"  # the same picture, the same review


def test_start_waits_until_the_server_answers_and_stop_ends_it(port):
    server, process = started(port)
    assert server.alive
    server.stop()
    assert process.terminated and not server.alive
    server.stop()  # harmless when it is not running


def test_a_server_that_dies_while_loading_is_an_error_with_its_last_words(port):
    process = FakeProcess("loading model\nerror: unsupported file\n", ended=True)
    with pytest.raises(RuntimeError, match=r"stopped while it was loading.*unsupported file"):
        started(port, process)


def test_a_server_that_dies_for_lack_of_memory_is_an_out_of_memory_error(port):
    process = FakeProcess("ggml_backend_cuda: CUDA error: out of memory\n", ended=True)
    with pytest.raises(MemoryError, match="out of memory"):
        started(port, process)


def test_a_cancellation_while_loading_stops_the_server(port):
    process = FakeProcess()
    server = LlamaServer(port=1, popen=lambda *_args, **_kwargs: process)  # nothing listens there

    def cancel() -> None:
        raise Cancelled

    with pytest.raises(Cancelled):
        server.start(Path("model.gguf"), Path("mmproj.gguf"), cancel)
    assert process.terminated


def test_a_server_that_never_answers_is_given_up_on(port):
    process = FakeProcess()
    server = LlamaServer(port=1, popen=lambda *_args, **_kwargs: process)
    with pytest.raises(RuntimeError, match="did not answer within"):
        server.start(Path("model.gguf"), Path("mmproj.gguf"), lambda: None, timeout_s=0.05)
    assert process.terminated


def test_chat_sends_the_body_and_returns_the_answer(port):
    server, _ = started(port)
    answer = server.chat({"messages": []}, lambda: None)
    assert answer == {"choices": [{"message": {"content": "{}"}}]}
    assert Handler.seen == [{"messages": []}]


def test_a_refusal_of_the_server_is_explained_with_what_it_said(port):
    server, _ = started(port)
    Handler.status = 400
    with pytest.raises(RuntimeError, match=r"answered 400.*the picture is too large"):
        server.chat({"messages": []}, lambda: None)


def test_a_cancellation_while_the_model_writes_stops_the_server(port):
    server, process = started(port)
    Handler.release.clear()  # the answer is held back, as while a model writes

    def cancel() -> None:
        raise Cancelled

    with pytest.raises(Cancelled):
        server.chat({"messages": []}, cancel)
    assert process.terminated and not server.alive
