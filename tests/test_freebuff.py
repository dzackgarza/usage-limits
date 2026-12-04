"""Provider normalization tests for Freebuff.

Uses captured real API responses to exercise the fetch_raw → to_rows pipeline.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.http_replay import Exchange, replay
from usage_limits.providers.freebuff import FreebuffProvider

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "freebuff"


def _assert_captured_rows(status: str) -> None:
    provider = FreebuffProvider()
    rows = provider.to_rows(provider.fetch_raw())
    expected = []
    if status == "active":
        expected.append(
            (
                "Freebuff (Session Lease)",
                8,
                datetime(2026, 7, 7, 10, 11, 23, 977000, tzinfo=UTC),
            )
        )
    expected.append(
        (
            "Freebuff (Daily Freebucks)",
            60 if status == "active" else 0,
            datetime(2026, 7, 8, 7, tzinfo=UTC),
        )
    )
    assert [(r.identifier, r.pct_used, r.reset_at) for r in rows] == expected


def _configure_replay(home: Path, origin: str, token: str) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(
        f'[freebuff]\napi_url = "{origin}/session"\nusage_url = "{origin}/usage"\n'
    )
    credentials = home / ".config/manicode/credentials.json"
    credentials.parent.mkdir(parents=True)
    credentials.write_text(
        json.dumps(
            {
                "default": {
                    "id": "account",
                    "name": "User",
                    "email": "account@example.test",
                    "fingerprintId": "fingerprint",
                    "fingerprintHash": "hash",
                    "authToken": token,
                }
            }
        )
    )


@pytest.mark.parametrize("status", ["active", "none"])
def test_freebuff_captured_response_through_fetch(tmp_path: Path, status: str) -> None:
    """Replay the historical captures introduced in 2854fa4 and 6457593."""
    session = json.loads((FIXTURE_DIR / f"session_{status}.json").read_text())
    usage = json.loads((FIXTURE_DIR / "usage.json").read_text())
    token = secrets.token_hex(16)
    with replay(
        Exchange("POST", "/usage", 200, usage),
        Exchange("GET", "/session", 200, session),
    ) as (origin, received):
        _configure_replay(tmp_path, origin, token)
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from tests.test_freebuff import _assert_captured_rows; _assert_captured_rows(sys.argv[1])",
                status,
            ],
            env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]},
            check=True,
            timeout=20,
        )
        assert [request.headers["Authorization"] for request in received] == [
            f"Bearer {token}"
        ] * 2
        assert json.loads(received[0].body) == {"fingerprintId": "fingerprint"}
        assert received[1].headers["x-freebuff-include-unused-rate-limits"] == "1"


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


def test_freebuff_missing_session_status_fails() -> None:
    session = json.loads((FIXTURE_DIR / "session_active.json").read_text())
    del session["status"]
    usage = json.loads((FIXTURE_DIR / "usage.json").read_text())
    with pytest.raises(KeyError):
        FreebuffProvider().to_rows({"session": session, "usage": usage})
