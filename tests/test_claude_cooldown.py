"""Exercise Claude's request and login boundaries across independent CLI runs."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from usage_limits.contracts import ProviderSnapshot, UsageCollection


def collect(home: Path, **env: str) -> ProviderSnapshot:
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "--provider", "claude", "--json"],
        env={**os.environ, "HOME": str(home), **env},
        capture_output=True,
        text=True,
        check=True,
    )
    (snapshot,) = UsageCollection.model_validate_json(result.stdout).providers
    return snapshot


def test_expired_cli_login_requires_claude_before_usage_request(tmp_path: Path) -> None:
    config = tmp_path / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    login = tmp_path / ".claude/.credentials.json"
    login.parent.mkdir()
    login.write_text(json.dumps({"claudeAiOauth": {
        "accessToken": "expired", "refreshToken": "local-test", "expiresAt": 1798199027172,
    }}))
    original = login.read_bytes()
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            paths.append(self.path)
            self.send_error(401)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        config.write_text(f'[claude]\napi_url = "http://127.0.0.1:{server.server_port}/api/oauth/usage"\n')
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            snapshot = collect(tmp_path, PATH=str(tmp_path))
            assert paths == []
            assert snapshot.errors[0].type == "filenotfounderror"
            assert "claude" in snapshot.errors[0].message
            assert login.read_bytes() == original
        finally:
            server.shutdown()


@pytest.mark.parametrize("http_date", [False, True])
def test_claude_honors_retry_after_across_processes(tmp_path: Path, http_date: bool) -> None:
    deadline = datetime.now(UTC) + timedelta(seconds=2645)
    retry_after = format_datetime(deadline, usegmt=True) if http_date else "2645"
    raw = json.loads((Path(__file__).parent / "fixtures/claude_response.json").read_text())
    raw["cedar_ember"] = {"eligible": False, "ineligible_reason": "no_grant", "grants": []}
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            paths.append(self.path)
            if len(paths) == 1:
                self.send_response(429)
                self.send_header("Retry-After", retry_after)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(raw).encode())

    config = tmp_path / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    login = tmp_path / ".claude/.credentials.json"
    login.parent.mkdir()
    login.write_text(json.dumps({"claudeAiOauth": {"accessToken": "local-test"}}))
    cache = tmp_path / ".local/state/claude_usage/default/_fetch_cache.json"
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        config.write_text(f'[claude]\napi_url = "http://127.0.0.1:{server.server_port}/api/oauth/usage"\n')
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            first = collect(tmp_path)
            assert first.status == "rate_limited"
            original = cache.read_bytes()
            second = collect(tmp_path)
            assert second.status == "rate_limited"
            assert second.errors == first.errors
            assert second.rows == []
            assert paths == ["/api/oauth/usage?cedar_ember=1"]
            assert cache.read_bytes() == original
            entry = json.loads(original)
            assert entry["raw"] is None
            assert abs((datetime.fromisoformat(entry["retry_at"]) - deadline).total_seconds()) < 15
            entry["retry_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
            cache.write_text(json.dumps(entry))
            recovered = collect(tmp_path)
            assert recovered.status == "ok"
            assert [row.pct_used for row in recovered.rows] == [100, 77, 99]
            assert len(paths) == 2
        finally:
            server.shutdown()
