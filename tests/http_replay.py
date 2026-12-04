"""Replay explicit HTTP exchanges through a real loopback TCP listener."""

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread

from pydantic import JsonValue


@dataclass(frozen=True)
class Exchange:
    method: str
    path: str
    status: int
    payload: JsonValue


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
            assert not pending, f"Missing HTTP exchanges: {pending}"
            assert len(received) == len(exchanges)
        finally:
            server.shutdown()
            thread.join()
