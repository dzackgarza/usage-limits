"""Provider normalization test for Kiro.

Exercises the fetch_raw -> to_rows pipeline. Kiro reads credentials from
~/.local/share/kiro-cli/data.sqlite3, refreshes the access token if needed,
and calls the AWS CodeWhisperer getUsageLimits API.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from urllib.parse import urlencode

import pytest
import requests

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.providers.kiro import (
    KiroProvider,
    KiroStoredToken,
    KiroUsageResponse,
)


def _assert_kiro_captured_credits(
    access_token: str, refresh_token: str, arn: str, percent: str, reset: str
) -> None:
    provider = KiroProvider()
    assert provider.get_credentials() == {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "profile_arn": arn,
    }
    (row,) = provider.to_rows(provider.fetch_raw())
    assert row.identifier == "Kiro (Credit)"
    assert row.pct_used == int(percent)
    assert row.reset_at == datetime.fromisoformat(reset)
    assert row.is_exhausted == (int(percent) == 100)


@pytest.mark.parametrize("limit", [0, -1])
def test_kiro_rejects_nonpositive_credit_allowance(limit: int) -> None:
    raw = json.loads((Path(__file__).parent / "fixtures/kiro-usage.json").read_text())
    raw["usageBreakdownList"][0]["usageLimit"] = limit
    with pytest.raises(ValueError):
        KiroProvider().to_rows(cast(KiroUsageResponse, raw))


@pytest.mark.parametrize("limit", [0, -1])
def test_kiro_rejects_nonpositive_active_bonus_allowance(limit: int) -> None:
    raw = json.loads((Path(__file__).parent / "fixtures/kiro-usage.json").read_text())
    trial = raw["usageBreakdownList"][0]["freeTrialInfo"]
    trial["freeTrialStatus"] = "ACTIVE"
    trial["usageLimit"] = limit
    with pytest.raises(ValueError):
        KiroProvider().to_rows(cast(KiroUsageResponse, raw))


@pytest.mark.parametrize("missing", ["empty", "noncredit"])
def test_kiro_rejects_missing_credit_meter(missing: str) -> None:
    raw = json.loads((Path(__file__).parent / "fixtures/kiro-usage.json").read_text())
    if missing == "empty":
        raw["usageBreakdownList"] = []
    else:
        raw["usageBreakdownList"][0]["resourceType"] = "UNKNOWN"
    with pytest.raises(ValueError):
        KiroProvider().to_rows(cast(KiroUsageResponse, raw))


@pytest.mark.live
def test_kiro_live_api() -> None:
    """Kiro fetch_raw + to_rows against live API must produce valid rows."""
    provider = KiroProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    expected = []
    for meter in raw["usageBreakdownList"]:
        if meter["resourceType"] != "CREDIT":
            continue
        expected.append(
            (
                f"Kiro ({meter['displayName']})",
                max(
                    0,
                    min(100, round(100 * meter["currentUsage"] / meter["usageLimit"])),
                ),
                datetime.fromtimestamp(meter["nextDateReset"], tz=UTC),
            )
        )
        trial = meter["freeTrialInfo"]
        if trial and trial["freeTrialStatus"] != "EXPIRED":
            expected.append(
                (
                    f"Kiro Bonus ({meter['displayName']})",
                    max(
                        0,
                        min(
                            100,
                            round(100 * trial["currentUsage"] / trial["usageLimit"]),
                        ),
                    ),
                    datetime.fromtimestamp(trial["freeTrialExpiry"], tz=UTC),
                )
            )
    assert expected
    assert [(row.identifier, row.pct_used, row.reset_at) for row in rows] == expected


def _write_current_social_token_schema(db_path: Path, token: KiroStoredToken) -> str:
    """Create the current Kiro CLI schema captured from rack SQLite.

    The token and profile field names are real; secrets and account identifiers
    are replaced. The regression exercises the actual SQLite reader.
    """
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

    return profile["arn"]


@pytest.mark.parametrize(
    ("fixture", "percent", "reset"),
    [
        ("kiro-usage.json", 100, "2026-06-01T00:00:00+00:00"),
        ("kiro-usage-20261206.json", 0, "2027-01-01T00:00:00+00:00"),
    ],
)
def test_kiro_captured_credits(
    tmp_path: Path, fixture: str, percent: int, reset: str
) -> None:
    """Replay historical and current quota values through SQLite and HTTP.

    The current fixture is an authenticated getUsageLimits response excerpt
    captured on 2026-12-06T11:09:55Z, with only usage and subscription fields
    retained. The older exhausted fixture was introduced in c2af6c9.
    """
    db_path = tmp_path / "data.sqlite3"
    token: KiroStoredToken = {
        "access_token": "redacted-access-token",
        "refresh_token": "redacted-refresh-token",
        "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "region": "us-east-1",
    }
    arn = _write_current_social_token_schema(db_path, token)
    raw = json.loads((Path(__file__).parent / "fixtures" / fixture).read_text())
    query = urlencode(
        {"origin": "AI_EDITOR", "profileArn": arn, "resourceType": "AGENTIC_REQUEST"}
    )
    config = tmp_path / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    with replay(Exchange("GET", f"/getUsageLimits?{query}", 200, raw)) as (
        origin,
        received,
    ):
        config.write_text(
            f'[paths]\nkiro_db = "{db_path}"\n[kiro]\nusage_endpoint = "{origin}/getUsageLimits"\n'
        )
        run_in_home(
            tmp_path,
            __name__,
            "_assert_kiro_captured_credits",
            token["access_token"],
            token["refresh_token"],
            arn,
            str(percent),
            reset,
        )
        assert received[0].headers["Authorization"] == f"Bearer {token['access_token']}"


def test_missing_kiro_database_is_not_created(tmp_path: Path) -> None:
    provider = KiroProvider()
    provider.db_path = tmp_path / "data.sqlite3"

    with pytest.raises(sqlite3.OperationalError):
        provider.get_credentials()

    assert not provider.db_path.exists()


def _assert_kiro_refresh_through_http(
    status: str, arn: str, access: str, refresh: str
) -> None:
    provider = KiroProvider()
    if status == "401":
        with pytest.raises(requests.HTTPError) as failure:
            provider.get_credentials()
        assert failure.value.response is not None
        assert failure.value.response.status_code == 401
        assert failure.value.response.json() == {"message": "Bad credentials"}
        return
    expected = {
        "access_token": access,
        "refresh_token": refresh,
        "profile_arn": arn,
    }
    assert provider.get_credentials() == expected
    assert KiroProvider().get_credentials() == expected


@pytest.mark.parametrize("status", [200, 401])
def test_kiro_refresh_persists_rotated_refresh_token(
    tmp_path: Path, status: int
) -> None:
    """Exercise refresh through the real credential reader and HTTP boundary.

    The 401 body was captured from the actual endpoint on 2026-12-05.
    Success uses the reported response schema with replacement credentials:
    https://github.com/1070920013wh/kiro-gateway/blob/ecd840851900973175063e7adfc770704abd7b10/docs/token-refresh-format-update.md
    """
    db_path = tmp_path / "data.sqlite3"
    original = KiroStoredToken(
        access_token=secrets.token_hex(16),
        refresh_token=secrets.token_hex(16),
        provider="Google",
        expires_at="2026-10-26T00:00:00Z",
    )
    arn = _write_current_social_token_schema(db_path, original)
    access, refresh = secrets.token_hex(16), secrets.token_hex(16)
    payload = (
        {
            "accessToken": access,
            "refreshToken": refresh,
            "expiresIn": 3600,
            "profileArn": arn,
        }
        if status == 200
        else {"message": "Bad credentials"}
    )
    config = tmp_path / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    before = datetime.now(UTC)
    with replay(Exchange("POST", "/refreshToken", status, payload)) as (
        origin,
        received,
    ):
        config.write_text(
            f'[paths]\nkiro_db = "{db_path}"\n[kiro]\nrefresh_endpoint = "{origin}/refreshToken"\n'
        )
        run_in_home(
            tmp_path,
            __name__,
            "_assert_kiro_refresh_through_http",
            str(status),
            arn,
            access,
            refresh,
        )
        assert json.loads(received[0].body) == {
            "refreshToken": original["refresh_token"]
        }

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT value FROM auth_kv WHERE key = 'kirocli:social:token'"
        ).fetchone()
    assert row is not None
    stored = cast(KiroStoredToken, json.loads(row[0]))
    if status == 401:
        assert stored == original
    else:
        expires_at = datetime.fromisoformat(stored["expires_at"])
        assert (
            before + timedelta(hours=1)
            <= expires_at
            <= datetime.now(UTC) + timedelta(hours=1)
        )
        assert stored == {
            **original,
            "access_token": access,
            "refresh_token": refresh,
            "expires_at": stored["expires_at"],
        }


def _assert_kiro_refresh_conflict(change: str) -> None:
    expected = {
        "database_removed": sqlite3.OperationalError,
        "credential_removed": FileNotFoundError,
        "new_login": RuntimeError,
    }[change]
    with pytest.raises(expected):
        KiroProvider().get_credentials()


@pytest.mark.parametrize(
    "change", ["database_removed", "credential_removed", "new_login"]
)
def test_kiro_refresh_preserves_concurrent_credential_changes(
    tmp_path: Path, change: str
) -> None:
    db_path = tmp_path / "data.sqlite3"
    original = KiroStoredToken(
        access_token=secrets.token_hex(16),
        refresh_token=secrets.token_hex(16),
        expires_at="2026-10-26T00:00:00Z",
    )
    newer = KiroStoredToken(
        access_token=secrets.token_hex(16),
        refresh_token=secrets.token_hex(16),
        expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
    )
    arn = _write_current_social_token_schema(db_path, original)

    def change_credentials() -> None:
        if change == "database_removed":
            db_path.unlink()
            return
        with sqlite3.connect(db_path) as conn:
            if change == "credential_removed":
                conn.execute("DELETE FROM auth_kv")
            else:
                conn.execute("UPDATE auth_kv SET value = ?", (json.dumps(newer),))

    payload = {
        "accessToken": secrets.token_hex(16),
        "refreshToken": secrets.token_hex(16),
        "expiresIn": 3600,
        "profileArn": arn,
    }
    config = tmp_path / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    with replay(
        Exchange("POST", "/refreshToken", 200, payload, change_credentials)
    ) as (origin, received):
        config.write_text(
            f'[paths]\nkiro_db = "{db_path}"\n[kiro]\nrefresh_endpoint = "{origin}/refreshToken"\n'
        )
        run_in_home(tmp_path, __name__, "_assert_kiro_refresh_conflict", change)
        assert json.loads(received[0].body) == {
            "refreshToken": original["refresh_token"]
        }

    if change == "database_removed":
        assert not db_path.exists()
    else:
        with sqlite3.connect(db_path) as conn:
            rows = conn.execute("SELECT value FROM auth_kv").fetchall()
        assert [json.loads(row[0]) for row in rows] == (
            [newer] if change == "new_login" else []
        )
