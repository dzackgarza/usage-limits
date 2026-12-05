"""Provider normalization test for Cursor.

Exercises the fetch_raw -> to_rows pipeline against the live API.
The Cursor provider reads an access token from SQLite state.vscdb,
calls the usage-summary endpoint, and parses aggregate usage data.

Free plans have limit=0 — the provider treats this as exhausted (100%).
"""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.http_replay import Exchange, replay
from usage_limits.providers.cursor import CursorProvider
from usage_limits.registry import list_providers


@pytest.mark.live
def test_cursor_live_api() -> None:
    """Cursor fetch_raw + to_rows against live API must produce valid rows."""
    provider = CursorProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    plan = raw["individualUsage"]["plan"]
    on_demand = raw["individualUsage"]["onDemand"]
    expected = [
        (
            "Cursor (30d)",
            100
            if plan["limit"] == 0
            else max(0, min(100, round(100 * plan["used"] / plan["limit"]))),
            datetime.fromisoformat(raw["billingCycleEnd"])
            if raw["billingCycleEnd"]
            else None,
        )
    ]
    if on_demand["limit"] is not None and on_demand["limit"] > 0:
        expected.append(
            (
                f"Cursor ({raw['membershipType']} - On Demand)",
                max(0, min(100, round(100 * on_demand["used"] / on_demand["limit"]))),
                None,
            )
        )
    assert [(row.identifier, row.pct_used, row.reset_at) for row in rows] == expected


def test_cursor_is_not_in_default_collection() -> None:
    """Cursor is disabled: the default `usage-limits` run must not collect it."""
    (registered,) = [
        provider for provider in list_providers() if provider.provider == "cursor"
    ]
    assert not registered.active


def test_missing_cursor_database_is_not_created(tmp_path: Path) -> None:
    provider = CursorProvider()
    provider.state_db_abs = tmp_path / "state.vscdb"

    with pytest.raises(sqlite3.OperationalError):
        provider.get_access_token()

    assert not provider.state_db_abs.exists()


def test_cursor_captured_usage_summary_reports_included_spend(tmp_path: Path) -> None:
    """Minimal public September 2, 2026 network capture; aggregate included spend.

    https://forum.cursor.com/t/cursor-usages-is-not-showing-correct-information/170210/16
    The same report shows 76% included usage in get-current-period-usage.
    The separate model-pool percentages are not the existing spend-based row.
    The local credential exercises RFC 7519 base64url decoding, not live authentication.
    """
    raw = json.loads(
        (Path(__file__).parent / "fixtures/cursor-usage-summary.json").read_text()
    )
    payload = (
        base64.urlsafe_b64encode(b'{"sub":"user|cursor-user","name":"??"}')
        .decode()
        .rstrip("=")
    )
    assert "_" in payload
    token = f"eyJhbGciOiJub25lIn0.{payload}."
    provider = CursorProvider()
    provider.state_db_abs = tmp_path / "state.vscdb"
    with closing(sqlite3.connect(provider.state_db_abs)) as conn, conn:
        conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute(
            "INSERT INTO ItemTable VALUES (?, ?)", ("cursorAuth/accessToken", token)
        )
    with replay(Exchange("GET", "/api/usage-summary", 200, raw)) as (origin, received):
        provider.usage_url = f"{origin}/api/usage-summary"
        (row,) = provider.to_rows(provider.fetch_raw())
        assert (
            received[0].headers["Cookie"]
            == f"WorkosCursorSessionToken=cursor-user%3A%3A{token}"
        )
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "Cursor (30d)",
        76,
        datetime(2026, 9, 18, 8, 9, 13, tzinfo=UTC),
    )
