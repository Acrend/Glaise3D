"""The HTTP side: HTTP operations, JSON in and out, errors as a status and an `ErrorInfo` body."""

from __future__ import annotations

import json
import logging
import math
import os
import signal
import threading
from dataclasses import asdict
from email.message import Message
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .engine import ApiError, Engine
from .worker import Worker

log = logging.getLogger(__name__)

# This machine only: a worker has no access control. The worker images set
# GLAISE_WORKER_LISTEN=0.0.0.0:8000, since the control plane reaches them over the Compose network.
DEFAULT_LISTEN = "127.0.0.1:8000"
# A request is a few lines of JSON: files travel through the shared data directory, not over HTTP.
MAX_BODY_BYTES = 8 * 1024 * 1024


class WorkerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True  # a stuck connection must not keep the process alive
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], engine: Engine) -> None:
        super().__init__(address, _Handler)
        self.engine = engine

    def close(self) -> None:
        """Stop the running job, then release the port."""
        self.engine.shutdown()
        self.server_close()


def refuse_web_pages(method: str, headers: Message, body: bytes) -> None:
    """Raise unless the request could only come from the control plane, never from a web page.

    A browser adds `Origin` to every write a page sends to another site, and the control plane
    never sends one. A page may also send a body without asking first only as `text/plain`, a form
    or a file upload, so a body must say `application/json`: a page that tries that is stopped by
    the browser's own preflight check, which a worker never answers. A body sent in chunks counts
    as a body, even though the worker does not read it.
    """
    if headers.get("Origin") is not None:
        raise ApiError(403, "forbidden", "a worker answers the control plane, not a web page")
    if method != "POST":
        return
    content_type = headers.get("Content-Type")
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    has_body = bool(body) or headers.get("Transfer-Encoding") is not None
    if (content_type is not None or has_body) and media_type != "application/json":
        raise ApiError(415, "invalid_params", "the body of a request must be application/json")


class _Handler(BaseHTTPRequestHandler):
    server: WorkerHTTPServer

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def _handle(self, method: str) -> None:
        # Read the body first, whatever happens next: an unread body would be taken for the
        # start of another request on a connection that is reused.
        raw = self._read_body()
        try:
            refuse_web_pages(method, self.headers, raw)
            engine = self.server.engine
            routes = {
                ("GET", "/v1/manifest"): lambda: engine.manifest(),
                ("GET", "/v1/status"): lambda: engine.status(),
                ("POST", "/v1/run"): lambda: engine.run(self._json(raw)),
                ("POST", "/v1/load"): lambda: engine.load(self._json(raw)),
                ("POST", "/v1/fetch"): lambda: engine.fetch(self._json(raw)),
                ("POST", "/v1/files/delete"): lambda: engine.delete_files(self._json(raw)),
                ("POST", "/v1/cancel"): lambda: engine.cancel(),
                ("POST", "/v1/park"): lambda: engine.park(),
                ("POST", "/v1/unload"): lambda: engine.unload(),
                ("POST", "/v1/config"): lambda: engine.config(self._json(raw, empty_ok=True)),
            }
            route = routes.get((method, self.path.split("?", 1)[0]))
            if route is None:
                raise ApiError(404, "not_found", f"no operation {method} {self.path}")
            self._send(HTTPStatus.OK, asdict(route()))
        except ApiError as error:
            if error.status in (403, 415):
                # A refused request may have left a body unread (sent in chunks): the connection
                # must not be read again.
                self.close_connection = True
            self._send(error.status, asdict(error.info))
        except Exception:
            # The traceback stays in the log: a client has no use for it.
            log.exception("unexpected error on %s %s", method, self.path)
            self._send(500, {"code": "internal", "message": "internal error, see the worker log"})

    def _read_body(self) -> bytes:
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            return self._read_chunks()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return self.rfile.read(min(length, MAX_BODY_BYTES)) if length > 0 else b""

    def _read_chunks(self) -> bytes:
        """Read a body sent in chunks, to its end, before any answer.

        Answering first and closing would leave the rest of the body unread: the client, still
        writing, would get a broken pipe or a reset instead of the answer. A body larger than
        `MAX_BODY_BYTES`, or one that is not valid chunked encoding, is read no further and its
        connection closed.
        """
        body = bytearray()
        while True:
            line = self.rfile.readline(1024)
            try:
                size = int(line.split(b";", 1)[0].strip(), 16)
            except ValueError:
                self.close_connection = True
                return bytes(body)
            if size == 0:
                # Trailer fields, if any, end with an empty line.
                while self.rfile.readline(1024).strip():
                    pass
                return bytes(body)
            if len(body) + size > MAX_BODY_BYTES:
                self.close_connection = True
                return bytes(body)
            body += self.rfile.read(size)
            self.rfile.readline(1024)  # the line break after the chunk

    @staticmethod
    def _json(raw: bytes, empty_ok: bool = False) -> Any:
        if not raw.strip():
            if empty_ok:
                return {}
            raise ApiError(400, "invalid_params", "the request needs a JSON body")

        def refuse_constant(name: str) -> Any:
            raise ValueError(f"{name} is not valid JSON")  # NaN and Infinity are Python-only

        try:
            return json.loads(raw, parse_constant=refuse_constant)
        except ValueError as error:
            raise ApiError(400, "invalid_params", f"the body is not valid JSON: {error}") from error

    def _send(self, status: int, body: dict[str, Any]) -> None:
        payload = json.dumps(_finite(body), allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        log.debug("%s %s", self.address_string(), format % args)


def _finite(value: Any) -> Any:
    """The value with every NaN or infinite number replaced by null.

    Python writes them as `NaN` and `Infinity`, which are not JSON: the control plane would fail
    to read the whole answer, and a status that cannot be read makes the worker look dead. A
    measure in a result's metadata can be such a number (a division by a zero length). Such a
    number used as a key becomes the text Python has always written for it, which JSON accepts.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {_finite_key(key): _finite(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(item) for item in value]
    return value


def _finite_key(key: Any) -> Any:
    if isinstance(key, float) and not math.isfinite(key):
        return "NaN" if math.isnan(key) else ("Infinity" if key > 0 else "-Infinity")
    return key


def create_server(
    worker: Worker, host: str = "127.0.0.1", port: int = 0, data_dir: str | Path = "data"
) -> WorkerHTTPServer:
    """Build the server without running it (`port=0` picks a free one): `serve` and tests use it."""
    return WorkerHTTPServer((host, port), Engine(worker, Path(data_dir)))


def listen_address(listen: str) -> tuple[str, int]:
    """The host and the port of a listening address, which must name both: `127.0.0.1:8000`.

    `:8000` and `8000` are refused instead of read as "every interface": a worker has no access
    control, so a host that is left out must not mean all of them.
    """
    host, _, port = listen.rpartition(":")
    try:
        number = int(port) if host else None
    except ValueError:
        number = None
    if number is None:
        raise ValueError(
            f"the listening address {listen!r} must be a host and a port: write 127.0.0.1:8000 "
            "to listen on this machine only, 0.0.0.0:8000 to listen on every interface"
        )
    return host, number


def serve(worker: Worker, listen: str | None = None, data_dir: str | Path | None = None) -> None:
    """Run the worker until SIGTERM or SIGINT.

    `listen` defaults to `GLAISE_WORKER_LISTEN` (else `127.0.0.1:8000`), `data_dir` to
    `GLAISE_DATA_DIR` (else `data`). An address given without a host stops the worker at once.
    """
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    listen = listen or os.environ.get("GLAISE_WORKER_LISTEN") or DEFAULT_LISTEN
    data_dir = data_dir or os.environ.get("GLAISE_DATA_DIR") or "data"
    host, port = listen_address(listen)
    server = create_server(worker, host, port, data_dir)

    # `shutdown()` waits for `serve_forever()`, which runs in this very thread: ask from another.
    def stop(signum: int, _frame: Any) -> None:
        log.info("signal %s received, stopping", signal.Signals(signum).name)
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker %s listening on %s, data in %s", worker.name, listen, data_dir)
    try:
        server.serve_forever()
    finally:
        server.close()
