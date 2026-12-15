"""ChatGPT Pro accounting uses conversation graph structure, never message text."""

import base64
import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tests.fixtures.chatgpt_pro_history import CAPTURED_NODES
from usage_limits.providers.chatgpt_pro import (
    Author,
    ChatGPTClient,
    ChatGPTProProvider,
    Conversation,
    Ledger,
    Message,
    MessageMetadata,
    Node,
    ProFinal,
    ProjectPage,
    extract_finals,
)
from usage_limits.registry import get_provider_class, list_providers


def test_project_pagination_covers_only_updated_history() -> None:
    page = ProjectPage.model_validate(
        {
            "items": [
                {"id": "recent", "update_time": "2026-10-24T12:00:00Z"},
                {"id": "previous", "update_time": "2026-10-23T12:00:00Z"},
            ],
            "cursor": "next",
        }
    )
    assert page.needs_next_page(datetime(2026, 10, 22, tzinfo=UTC))
    assert not page.needs_next_page(datetime(2026, 10, 24, tzinfo=UTC))
    page.items.reverse()
    with pytest.raises(ValueError):
        page.needs_next_page(datetime(2026, 10, 24, tzinfo=UTC))


def test_captured_history_counts_completed_pro_messages() -> None:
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
                create_time=timestamp,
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
    finals = extract_finals(
        Conversation(mapping=nodes, current_node="35"), "conversation", "salt"
    )
    assert len(finals) == 2
    assert len({final.group for final in finals.values()}) == 2
    assert sorted(final.timestamp for final in finals.values()) == [
        1792827339.529985,
        1792827630.855292,
    ]


def test_serial_tool_continuations_share_interaction() -> None:
    def message(key: str, role: str, *, final: bool) -> Message:
        return Message(
            id=key,
            author=Author(role=role),
            create_time=100,
            status="finished_successfully",
            end_turn=final,
            recipient="all",
            metadata=MessageMetadata(
                model_slug="gpt-6-pro", turn_exchange_id="exchange"
            ),
        )

    nodes = {
        "user": Node(
            parent=None,
            children=["first"],
            message=message("user", "user", final=False),
        ),
        "first": Node(
            parent="user",
            children=["tool"],
            message=message("first", "assistant", final=True),
        ),
        "tool": Node(
            parent="first",
            children=["last"],
            message=message("tool", "tool", final=False),
        ),
        "last": Node(
            parent="tool", children=[], message=message("last", "assistant", final=True)
        ),
    }
    graph = Conversation(mapping=nodes, current_node="last")
    finals = extract_finals(graph, "conversation", "salt")
    assert len(finals) == 2
    assert len({final.group for final in finals.values()}) == 1

    nodes["user"].children.append("alternate")
    graph.mapping["alternate"] = Node(
        parent="user",
        children=[],
        message=message("alternate", "assistant", final=True),
    )
    finals = extract_finals(graph, "conversation", "salt")
    assert len(finals) == 3
    assert len({final.group for final in finals.values()}) == 3


def test_history_range_does_not_assert_exhaustion() -> None:
    now = datetime(2026, 10, 24, tzinfo=UTC)
    ledger = Ledger(
        account="account",
        salt="salt",
        observed_at=now,
        finals={
            str(i): ProFinal(
                timestamp=now.timestamp() - 1, model="gpt-6-pro", group="interaction"
            )
            for i in range(12)
        },
    )
    provider = ChatGPTProProvider.__new__(ChatGPTProProvider)
    raw = provider.summarize(ledger, now, limit=10)
    assert raw["interactions"] == 1
    assert raw["raw_finals"] == 12
    assert raw["remaining_min"] == 0
    assert raw["remaining_max"] == 9
    assert provider.to_rows(raw) == []
    assert provider.availability(raw, []) == []

    ledger.finals = {
        key: final.model_copy(update={"group": key})
        for key, final in ledger.finals.items()
    }
    over_cap = provider.summarize(ledger, now, limit=10)
    assert over_cap["interactions"] == 12
    assert provider.availability(over_cap, provider.to_rows(over_cap)) == []


def test_server_reset_anchors_window_and_blocked_access() -> None:
    now = datetime(2026, 10, 24, tzinfo=UTC)
    reset = now + timedelta(hours=1)
    ledger = Ledger(
        account="account",
        salt="salt",
        observed_at=now,
        server_reset=reset,
        last_blocked_at=now,
        finals={
            "old": ProFinal(
                timestamp=(reset - timedelta(days=7, seconds=1)).timestamp(),
                model="gpt-6-pro",
                group="old",
            )
        },
    )
    provider = ChatGPTProProvider.__new__(ChatGPTProProvider)
    raw = provider.summarize(ledger, now, limit=50)
    assert raw["raw_finals"] == 0
    assert raw["window_start"] == (reset - timedelta(days=7)).isoformat()
    assert raw["window_basis"] == "server-reset-minus-seven-days"
    assert raw["remaining_max"] == 0
    (availability,) = provider.availability(raw, provider.to_rows(raw))
    assert availability.name == "ChatGPT Pro"
    assert not availability.available_now
    assert availability.available_when == reset

    after = reset + timedelta(seconds=1)
    raw = provider.summarize(ledger, after, limit=50)
    assert not raw["blocked"]
    assert raw["server_reset"] is None
    assert raw["window_basis"] == "provisional-rolling-seven-days"


def test_chatgpt_pro_is_inactive_in_default_collection() -> None:
    assert get_provider_class("chatgpt-pro") is ChatGPTProProvider
    (registered,) = [
        provider for provider in list_providers() if provider.provider == "chatgpt-pro"
    ]
    assert not registered.active


def test_missing_login_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        ChatGPTClient(tmp_path / "auth.json")


def test_missing_current_node_fails_instead_of_returning_zero() -> None:
    conversation = Conversation.model_validate(
        {"mapping": {}, "current_node": "missing"}
    )
    with pytest.raises(KeyError):
        extract_finals(conversation, "conversation", "salt")


def test_sidebar_skips_stale_project_pagination(tmp_path: Path) -> None:
    requested_paths: list[str] = []
    cutoff = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requested_paths.append(self.path)
            if self.path.startswith("/backend-api/conversations?"):
                body = {"items": [], "total": 0}
            elif self.path.startswith("/backend-api/gizmos/snorlax/sidebar?"):
                body = {
                    "items": [
                        {
                            "gizmo": {"gizmo": {"id": "proj-stale"}},
                            "conversations": {
                                "items": [
                                    {
                                        "id": "old-conv",
                                        "update_time": "2026-12-01T00:00:00Z",
                                    }
                                ],
                                "cursor": "stale-next",
                            },
                        },
                        {
                            "gizmo": {"gizmo": {"id": "proj-active"}},
                            "conversations": {
                                "items": [
                                    {
                                        "id": "recent-1",
                                        "update_time": "2026-12-12T00:00:00Z",
                                    }
                                ],
                                "cursor": "active-p2",
                            },
                        },
                    ],
                    "cursor": None,
                }
            elif self.path == "/backend-api/gizmos/proj-active/conversations?cursor=0":
                body = {
                    "items": [
                        {
                            "id": "recent-1",
                            "update_time": "2026-12-12T00:00:00Z",
                        },
                        {
                            "id": "recent-2",
                            "update_time": "2026-12-11T00:00:00Z",
                        },
                    ],
                    "cursor": None,
                }
            else:
                self.send_response(404)
                self.end_headers()
                return
            payload = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    payload = (
        base64.urlsafe_b64encode(
            json.dumps(
                {"https://api.openai.com/auth": {"chatgpt_account_id": "acct"}}
            ).encode()
        )
        .rstrip(b"=")
        .decode()
    )
    auth_file = tmp_path / "auth.json"
    auth_file.write_text(
        json.dumps(
            {
                "auth_mode": "chatgpt",
                "tokens": {
                    "access_token": f"hdr.{payload}.sig",
                    "account_id": "acct",
                },
            }
        )
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = ChatGPTClient(
        auth_file,
        origin=f"http://127.0.0.1:{server.server_port}",
        refresh_deadline_seconds=15.0,
    )
    try:
        conversations = client.history(cutoff)
    finally:
        client.close()
        server.shutdown()
        server.server_close()
        thread.join()

    assert set(conversations) == {"recent-1", "recent-2"}
    assert not any("proj-stale" in path for path in requested_paths)
    assert any("conversations_per_gizmo=5" in path for path in requested_paths)
