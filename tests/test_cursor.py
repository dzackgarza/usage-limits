"""Provider normalization test for Cursor.

Exercises the fetch_raw -> to_rows pipeline against the live API.
The Cursor provider reads an access token from SQLite state.vscdb,
calls the usage-summary endpoint, and parses aggregate usage data.

Free plans have limit=0 — the provider treats this as exhausted (100%).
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

    assert len(rows) >= 1

    plan_row = rows[0]
    assert plan_row.identifier is not None
    assert plan_row.pct_used >= 0
    assert isinstance(plan_row.is_exhausted, bool)

    limit = raw["individualUsage"]["plan"]["limit"]
    if isinstance(limit, int) and limit == 0:
        assert plan_row.pct_used == 100.0
        assert plan_row.is_exhausted is True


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
