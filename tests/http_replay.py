"""Replay explicit HTTP exchanges through a real loopback TCP listener."""

import json
import os
import subprocess
import sys
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from pydantic import JsonValue


def run_in_home(
    home: Path,
    module: str,
    function: str,
    *args: str,
    environment: dict[str, str] | None = None,
) -> None:
    """Execute a test assertion with fresh settings and no ambient credentials."""
    root = Path(__file__).resolve().parents[1]
    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(root / "src"),
    }
    if environment is not None:
        env.update(environment)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import importlib, sys; getattr(importlib.import_module(sys.argv[1]), sys.argv[2])(*sys.argv[3:])",
            module,
            function,
            *args,
        ],
        cwd=root,
        env=env,
        check=True,
        timeout=20,
    )


@dataclass(frozen=True)
class Exchange:
    method: str
    path: str
    status: int
    payload: JsonValue
    before_response: Callable[[], None] | None = None


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: dict[str, str]
    body: bytes


@contextmanager
def replay(*exchanges: Exchange) -> Iterator[tuple[str, list[Request]]]:
    pending = deque(exchanges)
    received: list[Request] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.respond()

        def do_POST(self) -> None:
            self.respond()

        def respond(self) -> None:
            body = (
                self.rfile.read(int(self.headers["Content-Length"]))
                if "Content-Length" in self.headers
                else b""
            )
            received.append(
                Request(self.command, self.path, dict(self.headers.items()), body)
            )
            if not pending or (self.command, self.path) != (
                pending[0].method,
                pending[0].path,
            ):
                self.send_error(500, "Unexpected HTTP request")
                return
            exchange = pending.popleft()
            if exchange.before_response is not None:
                exchange.before_response()
            payload = json.dumps(exchange.payload).encode()
            self.send_response(exchange.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", received
            if pending:
                raise AssertionError(f"Missing HTTP exchanges: {pending}")
            if len(received) != len(exchanges):
                raise AssertionError("Unexpected HTTP exchanges")
        finally:
            server.shutdown()
            thread.join()
