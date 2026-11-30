"""ChatGPT Pro refresh regression coverage through real local HTTP."""

from __future__ import annotations

import base64
import json
import threading
import time
from contextlib import closing
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import TracebackType

from pydantic import JsonValue

from usage_limits.providers.chatgpt_pro import ChatGPTClient


@dataclass(frozen=True)
class CapturedResponse:
    payload: JsonValue
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    delay_seconds: float = 0.0


class LocalChatGPT:
    def __init__(self, routes: dict[str, CapturedResponse]) -> None:
        self.routes = routes
        self.requests: list[str] = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def origin(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        routes = self.routes
        requests = self.requests

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self._respond()

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                self._respond()

            def _respond(self) -> None:
                requests.append(self.path)
                captured = routes[self.path]
                if captured.delay_seconds:
                    time.sleep(captured.delay_seconds)
                body = json.dumps(captured.payload).encode()
                self.send_response(captured.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for name, value in captured.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: str) -> None:
                return

        return Handler

    def __enter__(self) -> LocalChatGPT:
        self.thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def _jwt(account_id: str) -> str:
    def encode(payload: dict[str, JsonValue]) -> str:
        raw = json.dumps(payload, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return ".".join(
        [
            encode({"alg": "none", "typ": "JWT"}),
            encode({"https://api.openai.com/auth": {"chatgpt_account_id": account_id}}),
            "test-signature",
        ]
    )


def _write_auth(home: Path, account_id: str = "test-account") -> Path:
    path = home / ".codex" / "auth.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "auth_mode": "chatgpt",
                "tokens": {"access_token": _jwt(account_id), "account_id": account_id},
            }
        )
    )
    return path


def test_explicit_origin_is_used_for_requests(tmp_path: Path) -> None:
    auth_path = _write_auth(tmp_path)
    routes = {"/backend-api/conversation/init": CapturedResponse({"model_limits": []})}
    with LocalChatGPT(routes) as server:
        with closing(ChatGPTClient(auth_path, origin=server.origin)) as client:
            response = client.request("/backend-api/conversation/init", initialize=True)
        assert response == {"model_limits": []}
        assert server.requests == ["/backend-api/conversation/init"]
