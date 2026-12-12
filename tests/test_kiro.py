"""Provider normalization test for Kiro.

Exercises the fetch_raw -> to_rows pipeline. Kiro reads credentials from
~/.local/share/kiro-cli/data.sqlite3, refreshes the access token if needed,
and calls the AWS CodeWhisperer getUsageLimits API.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import pytest

from usage_limits.providers.kiro import (
    KiroProvider,
    KiroRefreshResponse,
    KiroStoredToken,
    KiroUsageResponse,
)
from usage_limits.table import measured_percent


def test_captured_ordinary_credit_measurement_and_reset() -> None:
    fixture = Path(__file__).parent / "fixtures/kiro-usage.json"
    raw = cast(KiroUsageResponse, json.loads(fixture.read_text()))

    (row,) = KiroProvider().to_rows(raw)

    assert (row.identifier, row.pct_used, row.reset_at, row.is_exhausted) == (
        "Kiro (Credit)",
        100,
        datetime.fromtimestamp(1780272000, tz=UTC),
        True,
    )


def test_active_trial_keeps_its_own_denominator() -> None:
    fixture = Path(__file__).parent / "fixtures/kiro-usage.json"
    raw = cast(KiroUsageResponse, json.loads(fixture.read_text()))
    (credit,) = raw["usageBreakdownList"]
    credit["usageLimit"] = 0
    credit["freeTrialInfo"]["freeTrialStatus"] = "ACTIVE"
    (row,) = KiroProvider().to_rows(raw)
    assert row.identifier == "Kiro Bonus (Credit)"
    assert row.pct_used == 100
    assert row.reset_at == datetime.fromtimestamp(1777113649.935, tz=UTC)


@pytest.mark.live
def test_kiro_live_api() -> None:
    """Live ordinary credit observations map to their exact measured rows."""
    provider = KiroProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    for breakdown in raw["usageBreakdownList"]:
        if breakdown["resourceType"] != "CREDIT" or breakdown["usageLimit"] == 0:
            continue
        (row,) = [
            row
            for row in rows
            if row.identifier == f"Kiro ({breakdown['displayName']})"
        ]
        assert row.pct_used == measured_percent(
            breakdown["currentUsage"], breakdown["usageLimit"]
        )
        assert row.reset_at == datetime.fromtimestamp(
            breakdown["nextDateReset"], tz=UTC
        )


def test_kiro_reads_current_social_token_schema(tmp_path: Path) -> None:
    """Read the current Kiro CLI schema captured from rack SQLite.

    The token and profile field names are real; secrets and account identifiers
    are replaced. The regression exercises the actual SQLite reader.
    """
    db_path = tmp_path / "data.sqlite3"
    token = {
        "access_token": "redacted-access-token",
        "refresh_token": "redacted-refresh-token",
        "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "region": "us-east-1",
    }
    profile = {
        "arn": "arn:aws:codewhisperer:us-east-1:123456789012:profile/example",
        "profileName": "example",
    }
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE auth_kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO auth_kv VALUES (?, ?)",
            ("kirocli:social:token", json.dumps(token)),
        )
        conn.execute(
            "INSERT INTO state VALUES (?, ?)",
            ("api.codewhisperer.profile", json.dumps(profile)),
        )

    provider = KiroProvider()
    provider.db_path = db_path
    credentials = provider.get_credentials()
    assert credentials["access_token"] == token["access_token"]
    assert credentials["refresh_token"] == token["refresh_token"]
    assert credentials["profile_arn"] == profile["arn"]
    assert provider._read_db() == token


def test_missing_kiro_database_is_not_created(tmp_path: Path) -> None:
    provider = KiroProvider()
    provider.db_path = tmp_path / "data.sqlite3"

    with pytest.raises(sqlite3.OperationalError):
        provider.get_credentials()

    assert not provider.db_path.exists()


def test_kiro_refresh_persists_rotated_refresh_token(tmp_path) -> None:
    """A refresh must replace both tokens in Kiro CLI's credential record."""
    db_path = tmp_path / "data.sqlite3"
    original = KiroStoredToken(
        access_token="expired-access-token",
        refresh_token="consumed-refresh-token",
        provider="Google",
        expires_at="2026-10-26T00:00:00Z",
    )
    refreshed = KiroRefreshResponse(
        accessToken="new-access-token",
        refreshToken="rotated-refresh-token",
        expiresIn=3600,
        profileArn="arn:aws:codewhisperer:us-east-1:699475941385:profile/example",
    )

    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE auth_kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO auth_kv (key, value) VALUES (?, ?)",
            ("kirocli:social:token", json.dumps(original)),
        )

    provider = KiroProvider()
    provider.db_path = db_path
    provider._persist_refreshed_token(original, refreshed)

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT value FROM auth_kv WHERE key = 'kirocli:social:token'"
        ).fetchone()
    assert row is not None
    stored = cast(KiroStoredToken, json.loads(row[0]))
    assert stored["access_token"] == "new-access-token"
    assert stored["refresh_token"] == "rotated-refresh-token"
    assert stored["provider"] == "Google"


@pytest.mark.parametrize("database_exists", [False, True])
def test_kiro_refresh_rejects_disappeared_credentials(
    tmp_path: Path, database_exists: bool
) -> None:
    provider = KiroProvider()
    provider.db_path = tmp_path / "data.sqlite3"
    if database_exists:
        with sqlite3.connect(provider.db_path) as conn:
            conn.execute(
                "CREATE TABLE auth_kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
    original = KiroStoredToken(
        access_token="expired-access-token",
        refresh_token="consumed-refresh-token",
        expires_at="2026-10-26T00:00:00Z",
    )
    refreshed = KiroRefreshResponse(
        accessToken="new-access-token",
        refreshToken="rotated-refresh-token",
        expiresIn=3600,
        profileArn="arn:aws:codewhisperer:us-east-1:699475941385:profile/example",
    )
    expected = FileNotFoundError if database_exists else sqlite3.OperationalError
    with pytest.raises(expected):
        provider._persist_refreshed_token(original, refreshed)
    assert provider.db_path.exists() == database_exists


def test_kiro_refresh_preserves_newer_login(tmp_path: Path) -> None:
    """A delayed refresh must not overwrite credentials replaced by Kiro CLI."""
    provider = KiroProvider()
    provider.db_path = tmp_path / "data.sqlite3"
    original = KiroStoredToken(
        access_token="expired-access-token",
        refresh_token="consumed-refresh-token",
        expires_at="2026-10-26T00:00:00Z",
    )
    newer = KiroStoredToken(
        access_token="new-login-access-token",
        refresh_token="new-login-refresh-token",
        expires_at="2026-12-02T00:00:00Z",
    )
    refreshed = KiroRefreshResponse(
        accessToken="delayed-access-token",
        refreshToken="delayed-refresh-token",
        expiresIn=3600,
        profileArn="arn:aws:codewhisperer:us-east-1:699475941385:profile/example",
    )
    with sqlite3.connect(provider.db_path) as conn:
        conn.execute("CREATE TABLE auth_kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO auth_kv VALUES (?, ?)",
            ("kirocli:social:token", json.dumps(newer)),
        )

    with pytest.raises(RuntimeError):
        provider._persist_refreshed_token(original, refreshed)
    assert provider._read_db() == newer
