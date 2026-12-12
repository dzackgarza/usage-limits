"""Provider normalization test for Cursor.

Exercises the fetch_raw -> to_rows pipeline against the live API.
The Cursor provider reads an access token from SQLite state.vscdb,
calls the usage-summary endpoint, and parses aggregate usage data.

Zero limits provide no measured share.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from usage_limits.providers.cursor import CursorProvider
from usage_limits.registry import list_providers


@pytest.mark.live
def test_cursor_live_api() -> None:
    """Cursor fetch_raw + to_rows against live API must produce valid rows."""
    provider = CursorProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    assert raw["membershipType"] is not None

    assert "plan" in raw["individualUsage"]
    assert "onDemand" in raw["individualUsage"]

    plan = raw["individualUsage"]["plan"]
    assert any(row.identifier == "Cursor (30d)" for row in rows) == (plan["limit"] > 0)


def test_disabled_plan_leaves_only_enabled_on_demand_usage() -> None:
    raw = {
        "membershipType": "free",
        "individualUsage": {
            "plan": {"used": 0, "limit": 0},
            "onDemand": {"enabled": True, "used": 150, "limit": 600},
        },
    }
    (row,) = CursorProvider().to_rows(raw)
    assert row.identifier == "Cursor (free - On Demand)"
    assert row.pct_used == 25
    assert row.reset_at is None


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
