"""ChatGPT Pro refresh regression coverage through real local HTTP."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import TracebackType

from pydantic import JsonValue

from tests.fixtures.chatgpt_pro_history import CAPTURED_NODES
from usage_limits.contracts import UsageCollection
from usage_limits.providers.chatgpt_pro import (
    Author,
    ChatGPTClient,
    Conversation,
    Ledger,
    Message,
    MessageMetadata,
    Node,
)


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


def _write_config(
    home: Path,
    origin: str,
    auth_path: Path,
    refresh_deadline_seconds: float | None = None,
) -> None:
    path = home / ".config" / "usage-limits" / "config.toml"
    path.parent.mkdir(parents=True)
    deadline = (
        f"refresh_deadline_seconds = {refresh_deadline_seconds}\n"
        if refresh_deadline_seconds is not None
        else ""
    )
    path.write_text(
        "[chatgpt_pro]\n"
        f'base_url = "{origin}"\n'
        f'auth_file = "{auth_path}"\n'
        "weekly_limit = 50\n" + deadline
    )


def _run_cli(home: Path) -> UsageCollection:
    proxy_names = {
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    }
    env = {key: value for key, value in os.environ.items() if key not in proxy_names}
    env.update(
        {
            "HOME": str(home),
            "CODEX_HOME": str(home / ".codex"),
            "NO_PROXY": "127.0.0.1,localhost",
        }
    )
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "--json", "--provider", "chatgpt-pro"],
        cwd=Path(__file__).parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return UsageCollection.model_validate_json(result.stdout)


def _conversation_payload() -> JsonValue:
    offset = datetime.now(UTC).timestamp() - max(node[3] for node in CAPTURED_NODES)
    nodes = {
        str(key): Node(
            parent=str(parent) if parent is not None else None,
            children=[
                str(child)
                for child, child_parent, *_ in CAPTURED_NODES
                if child_parent == key
            ],
            message=Message(
                id=str(key),
                author=Author(role=role),
                create_time=timestamp + offset,
                status="finished_successfully",
                end_turn=end_turn,
                recipient=recipient,
                metadata=MessageMetadata(
                    model_slug="gpt-6-pro", turn_exchange_id=f"exchange-{key < 30}"
                ),
            ),
        )
        for key, parent, role, timestamp, end_turn, recipient in CAPTURED_NODES
    }
    return Conversation(mapping=nodes, current_node="35").model_dump(mode="json")


def _history_routes(
    second_detail: CapturedResponse,
) -> dict[str, CapturedResponse]:
    now = datetime.now(UTC).isoformat()
    return {
        "/backend-api/conversation/init": CapturedResponse({"model_limits": []}),
        "/backend-api/conversations?offset=0&limit=100&order=updated&is_archived=false": CapturedResponse(
            {
                "items": [
                    {"id": "conversation-a", "update_time": now},
                    {"id": "conversation-b", "update_time": now},
                ],
                "total": 2,
            }
        ),
        "/backend-api/conversations?offset=0&limit=100&order=updated&is_archived=true": CapturedResponse(
            {"items": [], "total": 0}
        ),
        "/backend-api/gizmos/snorlax/sidebar?owned_only=true&conversations_per_gizmo=5": CapturedResponse(
            {"items": [], "cursor": None}
        ),
        "/backend-api/conversation/conversation-a": CapturedResponse(
            _conversation_payload()
        ),
        "/backend-api/conversation/conversation-b": second_detail,
    }


def _ledger(home: Path) -> Ledger:
    paths = list(
        (home / ".local" / "state" / "chatgpt_pro_usage").glob("*/ledger.json")
    )
    assert len(paths) == 1
    return Ledger.model_validate_json(paths[0].read_text())


def _write_ledger(home: Path, ledger: Ledger) -> None:
    paths = list(
        (home / ".local" / "state" / "chatgpt_pro_usage").glob("*/ledger.json")
    )
    assert len(paths) == 1
    paths[0].write_text(ledger.model_dump_json())


def test_rate_limit_saves_progress_and_honors_retry_after(tmp_path: Path) -> None:
    routes = _history_routes(
        CapturedResponse(
            {"error": "rate_limited"},
            status=429,
            headers={"Retry-After": "300"},
        )
    )
    with LocalChatGPT(routes) as server:
        auth_path = _write_auth(tmp_path)
        _write_config(tmp_path, server.origin, auth_path)
        first = _run_cli(tmp_path)
        snapshot = first.providers[0]
        assert snapshot.status == "rate_limited"
        assert snapshot.rows == []
        assert snapshot.errors[0].type == "httperror"
        ledger = _ledger(tmp_path)
        assert ledger.partial
        assert len(ledger.conversations) == 1
        assert len(ledger.finals) == 2
        assert ledger.cooldown_until is not None
        request_count = len(server.requests)
        second = _run_cli(tmp_path)
        assert second.providers[0].status == "rate_limited"
        assert second.providers[0].rows == []
        assert len(server.requests) == request_count


def test_resume_finishes_without_recrawling_saved_conversations(tmp_path: Path) -> None:
    routes = _history_routes(
        CapturedResponse(
            {"error": "rate_limited"},
            status=429,
            headers={"Retry-After": "300"},
        )
    )
    with LocalChatGPT(routes) as server:
        auth_path = _write_auth(tmp_path)
        _write_config(tmp_path, server.origin, auth_path)
        _run_cli(tmp_path)
        ledger = _ledger(tmp_path)
        ledger.cooldown_until = datetime.now(UTC) - timedelta(seconds=1)
        _write_ledger(tmp_path, ledger)
        server.routes["/backend-api/conversation/conversation-b"] = CapturedResponse(
            _conversation_payload()
        )
        resumed = _run_cli(tmp_path)
        snapshot = resumed.providers[0]
        assert snapshot.status == "ok"
        assert snapshot.rows == []
        assert snapshot.metadata["accounting"]["interactions"] == 4
        assert snapshot.metadata["accounting"]["raw_finals"] == 4
        completed = _ledger(tmp_path)
        assert not completed.partial
        assert len(completed.conversations) == 2
        assert len(completed.finals) == 4
        detail_paths = [
            path
            for path in server.requests
            if path.startswith("/backend-api/conversation/conversation-")
        ]
        assert detail_paths.count("/backend-api/conversation/conversation-a") == 1
        assert detail_paths.count("/backend-api/conversation/conversation-b") == 2


def test_refresh_deadline_preserves_partial_progress(tmp_path: Path) -> None:
    routes = _history_routes(CapturedResponse(_conversation_payload()))
    with LocalChatGPT(routes) as server:
        auth_path = _write_auth(tmp_path)
        _write_config(tmp_path, server.origin, auth_path, refresh_deadline_seconds=4.5)
        collection = _run_cli(tmp_path)
        snapshot = collection.providers[0]
        assert snapshot.status == "error"
        assert snapshot.rows == []
        assert snapshot.errors[0].type == "timeouterror"
        ledger = _ledger(tmp_path)
        assert ledger.partial
        assert len(ledger.conversations) < 2


def test_repeated_project_cursor_stops_before_another_request(tmp_path: Path) -> None:
    now = datetime.now(UTC).isoformat()
    project_page = CapturedResponse(
        {
            "items": [{"id": "project-conversation", "update_time": now}],
            "cursor": "repeat",
        }
    )
    routes = {
        "/backend-api/conversation/init": CapturedResponse({"model_limits": []}),
        "/backend-api/conversations?offset=0&limit=100&order=updated&is_archived=false": CapturedResponse(
            {"items": [], "total": 0}
        ),
        "/backend-api/conversations?offset=0&limit=100&order=updated&is_archived=true": CapturedResponse(
            {"items": [], "total": 0}
        ),
        "/backend-api/gizmos/snorlax/sidebar?owned_only=true&conversations_per_gizmo=5": CapturedResponse(
            {
                "items": [
                    {
                        "gizmo": {"gizmo": {"id": "project"}},
                        "conversations": project_page.payload,
                    }
                ],
                "cursor": None,
            }
        ),
        "/backend-api/gizmos/project/conversations?cursor=0": project_page,
        "/backend-api/gizmos/project/conversations?cursor=repeat": project_page,
    }
    with LocalChatGPT(routes) as server:
        auth_path = _write_auth(tmp_path)
        _write_config(tmp_path, server.origin, auth_path)
        collection = _run_cli(tmp_path)
        snapshot = collection.providers[0]
        assert snapshot.status == "error"
        assert snapshot.rows == []
        assert snapshot.errors[0].type == "valueerror"
        project_requests = [
            path
            for path in server.requests
            if path.startswith("/backend-api/gizmos/project/")
        ]
        assert len(project_requests) == 2
