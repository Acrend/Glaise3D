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

    pid = 4242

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
    status: int | None = 200  # None: close the connection without an answer
    seen: list[dict] = []

    def log_message(self, *_args) -> None:
        pass

    def do_GET(self) -> None:
        self._send(200, {"status": "ok"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        Handler.seen.append(body)
        Handler.release.wait(timeout=10)
        if Handler.status is None:
            self.close_connection = True  # no answer at all: what a client sees of a dead server
        elif Handler.status == 200:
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


@pytest.fixture(autouse=True)
def kept(monkeypatch):
    """The groups given to the keeper: a fake process must never reach the real one."""
    groups: list[str] = []
    monkeypatch.setattr(llama.keeper, "watch", lambda group: groups.append(f"+{group}"))
    monkeypatch.setattr(llama.keeper, "forget", lambda group: groups.append(f"-{group}"))
    return groups


@pytest.fixture
def port(monkeypatch):
    monkeypatch.setattr(llama, "POLL_S", 0.01)
    monkeypatch.setattr(llama, "ENDING_S", 0.05)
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


def test_start_waits_until_the_server_answers_and_stop_ends_it(port, kept):
    server, process = started(port)
    assert server.alive
    assert kept == ["+4242"]  # killed with the worker if the worker is killed first
    server.stop()
    assert process.terminated and not server.alive
    assert kept == ["+4242", "-4242"]
    server.stop()  # harmless when it is not running


def test_without_a_port_each_start_takes_a_free_one():
    seen: list[list[str]] = []

    def popen(command, **_kwargs):
        seen.append(command)
        return FakeProcess(ended=True)

    server = LlamaServer(popen=popen)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            server.start(Path("model.gguf"), Path("mmproj.gguf"), lambda: None)
    ports = [int(command[command.index("--port") + 1]) for command in seen]
    assert all(port > 0 for port in ports)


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


def test_a_server_that_dies_while_answering_is_an_error_with_its_last_words(port):
    server, process = started(port, FakeProcess("slot processing\nterminate called\n"))
    Handler.status = None
    process.ended = True
    with pytest.raises(RuntimeError, match=r"stopped while the model was answering.*terminate"):
        server.chat({"messages": []}, lambda: None)


def test_a_server_that_dies_for_lack_of_memory_while_answering_is_an_out_of_memory_error(port):
    server, process = started(port, FakeProcess("CUDA error: out of memory\n"))
    Handler.status = None
    process.ended = True
    with pytest.raises(MemoryError, match="while the model was answering"):
        server.chat({"messages": []}, lambda: None)


def test_a_server_seen_as_ended_a_moment_after_its_connection_broke_is_still_that_error(
    port, monkeypatch
):
    # A killed server closes its connections first and is only then seen as ended.
    monkeypatch.setattr(llama, "ENDING_S", 5)
    server, process = started(port, FakeProcess("terminate called\n"))
    Handler.status = None
    threading.Timer(0.1, lambda: setattr(process, "ended", True)).start()
    with pytest.raises(RuntimeError, match="stopped while the model was answering"):
        server.chat({"messages": []}, lambda: None)


def test_a_broken_connection_to_a_living_server_stays_what_it_is(port):
    server, _ = started(port)
    Handler.status = None
    with pytest.raises(OSError, match="closed connection"):
        server.chat({"messages": []}, lambda: None)


def test_a_cancellation_while_the_model_writes_stops_the_server(port):
    server, process = started(port)
    Handler.release.clear()  # the answer is held back, as while a model writes

    def cancel() -> None:
        raise Cancelled

    with pytest.raises(Cancelled):
        server.chat({"messages": []}, cancel)
    assert process.terminated and not server.alive
