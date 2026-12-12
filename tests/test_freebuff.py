"""Provider normalization tests for Freebuff.

Uses captured real API responses to exercise the fetch_raw → to_rows pipeline.
"""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from usage_limits.providers.freebuff import FreebuffProvider, FreebuffRawPayload

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "freebuff"


def test_freebuff_to_rows_active() -> None:
    provider = FreebuffProvider()
    session_raw = json.loads((FIXTURE_DIR / "session_active.json").read_text())
    usage_raw = json.loads((FIXTURE_DIR / "usage.json").read_text())

    raw: FreebuffRawPayload = {"session": session_raw, "usage": usage_raw}
    rows = provider.to_rows(raw)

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
    session = json.loads((FIXTURE_DIR / "session_active.json").read_text())
    session["admittedAt"] = "2026-07-07T08:11:23.977Z"
    session["remainingMs"] = 1800000
    usage = json.loads((FIXTURE_DIR / "usage.json").read_text())
    lease, daily = FreebuffProvider().to_rows({"session": session, "usage": usage})
    assert lease.pct_used == 75
    assert daily.pct_used == 60


def test_freebuff_to_rows_compact_session_with_model_limits() -> None:
    provider = FreebuffProvider()
    session_raw = json.loads((FIXTURE_DIR / "session_active.json").read_text())
    session_raw.pop("rateLimit")
    usage_raw = json.loads((FIXTURE_DIR / "usage.json").read_text())

    raw: FreebuffRawPayload = {"session": session_raw, "usage": usage_raw}
    rows = provider.to_rows(raw)

    assert rows[1].identifier == "Freebuff (Daily Freebucks)"
    assert rows[1].pct_used == 60
    assert rows[1].reset_at == datetime(2026, 7, 8, 7, 0, 0, tzinfo=UTC)


def test_freebuff_to_rows_none() -> None:
    provider = FreebuffProvider()
    session_raw = json.loads((FIXTURE_DIR / "session_none.json").read_text())
    usage_raw = json.loads((FIXTURE_DIR / "usage.json").read_text())

    raw: FreebuffRawPayload = {"session": session_raw, "usage": usage_raw}
    rows = provider.to_rows(raw)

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
