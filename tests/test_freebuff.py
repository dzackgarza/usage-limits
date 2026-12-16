"""Provider normalization tests for Freebuff.

Uses captured real API responses to exercise the fetch_raw → to_rows pipeline.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from usage_limits.contracts import UsageCollection
from usage_limits.providers.freebuff import FreebuffProvider, FreebuffSessionRaw

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "freebuff"


def test_freebuff_to_rows_active() -> None:
    provider = FreebuffProvider()
    session_raw: FreebuffSessionRaw = json.loads(
        (FIXTURE_DIR / "session_active.json").read_text()
    )

    rows = provider.to_rows(session_raw)

    assert len(rows) == 2

    lease = rows[0]
    assert lease.identifier == "Freebuff (Session Lease)"
    assert lease.pct_used == 8
    assert lease.is_exhausted is False
    assert lease.reset_at == datetime(2026, 7, 7, 10, 11, 23, 977000, tzinfo=UTC)

    quota = rows[1]
    assert quota.identifier == "Freebuff (Daily Freebucks)"
    assert quota.pct_used == 60
    assert quota.is_exhausted is False
    assert quota.reset_at == datetime(2026, 7, 8, 7, 0, 0, tzinfo=UTC)


def test_lease_uses_observed_duration() -> None:
    session: FreebuffSessionRaw = json.loads(
        (FIXTURE_DIR / "session_active.json").read_text()
    )
    session["admittedAt"] = "2026-07-07T08:11:23.977Z"
    session["remainingMs"] = 1800000
    lease, daily = FreebuffProvider().to_rows(session)
    assert lease.pct_used == 75
    assert daily.pct_used == 60


def test_freebuff_to_rows_compact_session_with_model_limits() -> None:
    provider = FreebuffProvider()
    session_raw = json.loads((FIXTURE_DIR / "session_active.json").read_text())
    session_raw.pop("rateLimit")

    rows = provider.to_rows(session_raw)

    assert rows[1].identifier == "Freebuff (Daily Freebucks)"
    assert rows[1].pct_used == 60
    assert rows[1].reset_at == datetime(2026, 7, 8, 7, 0, 0, tzinfo=UTC)


def test_freebuff_to_rows_none() -> None:
    provider = FreebuffProvider()
    session_raw: FreebuffSessionRaw = json.loads(
        (FIXTURE_DIR / "session_none.json").read_text()
    )

    rows = provider.to_rows(session_raw)

    assert len(rows) == 1
    assert rows[0].identifier == "Freebuff (Daily Freebucks)"
    assert rows[0].pct_used == 0
    assert rows[0].reset_at == datetime(2026, 7, 8, 7, 0, 0, tzinfo=UTC)


def test_freebuff_missing_credentials(tmp_path: Path) -> None:
    provider = FreebuffProvider()
    provider.cred_file = tmp_path / "missing.json"

    with pytest.raises(FileNotFoundError):
        provider.fetch_raw()


def test_freebuff_keychain_profile_reads_native_store(tmp_path: Path) -> None:
    """The current CLI profile selects the OS store, whose absent item fails."""
    provider = FreebuffProvider()
    provider.cred_file = tmp_path / "credentials.json"
    provider.cred_file.write_text(
        json.dumps(
            {
                "default": {
                    "id": "account",
                    "name": "User",
                    "email": "account@example.test",
                    "fingerprintId": "fingerprint",
                    "fingerprintHash": "hash",
                    "tokenStore": "keychain",
                }
            }
        )
    )
    with pytest.raises(subprocess.CalledProcessError):
        provider.fetch_raw()


def test_freebuff_fetch_uses_session_endpoint_only(tmp_path: Path) -> None:
    """Freebuff collection must succeed from /api/v1/freebuff/session when /api/v1/usage is 404."""
    session_payload = (FIXTURE_DIR / "session_none.json").read_bytes()
    requests_seen: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests_seen.append(("GET", self.path))
            if (
                self.path == "/api/v1/freebuff/session"
                and self.headers.get("Authorization") == "Bearer test-token"
                and self.headers.get("x-freebuff-include-unused-rate-limits") == "1"
            ):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(session_payload)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            requests_seen.append(("POST", self.path))
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        cred_path = tmp_path / ".config" / "manicode" / "credentials.json"
        cred_path.parent.mkdir(parents=True)
        cred_path.write_text(
            json.dumps(
                {
                    "default": {
                        "id": "account",
                        "name": "User",
                        "email": "account@example.test",
                        "authToken": "test-token",
                        "fingerprintId": "fingerprint",
                        "fingerprintHash": "hash",
                    }
                }
            )
        )
        cfg_path = tmp_path / ".config" / "usage-limits" / "config.toml"
        cfg_path.parent.mkdir(parents=True)
        cfg_path.write_text(
            f'[freebuff]\napi_url = "{base}/api/v1/freebuff/session"\n'
            f'usage_url = "{base}/api/v1/usage"\n'
        )
        result = subprocess.run(
            [sys.executable, "-m", "usage_limits", "--provider", "freebuff", "--json"],
            env={**os.environ, "HOME": str(tmp_path)},
            capture_output=True,
            check=True,
            text=True,
        )
    finally:
        server.shutdown()
        server.server_close()

    collection = UsageCollection.model_validate_json(result.stdout)
    (snapshot,) = collection.providers
    assert snapshot.status == "ok"
    assert snapshot.errors == []
    assert len(snapshot.rows) == 1
    assert snapshot.rows[0].identifier == "Freebuff (Daily Freebucks)"
    assert snapshot.rows[0].pct_used == 0
    assert snapshot.rows[0].reset_at == datetime(2026, 7, 8, 7, 0, 0, tzinfo=UTC)
    assert requests_seen == [("GET", "/api/v1/freebuff/session")]
