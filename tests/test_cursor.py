"""Cursor normalization with a verified Ultra capture and credential failures.

Zero limits provide no measured share.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import cast

import pytest

from usage_limits.providers.cursor import CursorProvider, CursorUsageResponse
from usage_limits.registry import list_providers


def test_captured_cursor_usage_has_exact_plan_and_on_demand_measurements() -> None:
    """Verify normalization without inventing a local service response.

    Published live-Ultra capture: akitaonrails/ai-usagebar commit
    39689bf553a02e5c01f06d0d0bdd2f41d6447198, src/cursor/types.rs SAMPLE.
    Its shape is confirmed against the dashboard and recorded usage bars.
    """
    fixture = Path(__file__).parent / "fixtures/cursor-usage-summary.json"
    raw = cast(CursorUsageResponse, json.loads(fixture.read_text()))

    rows = CursorProvider().to_rows(raw)

    assert [(row.identifier, row.pct_used, row.reset_at) for row in rows] == [
        ("Cursor (30d)", 100, datetime.fromisoformat(raw["billingCycleEnd"])),
        ("Cursor (ultra - On Demand)", 5, None),
    ]


def test_disabled_plan_leaves_only_enabled_on_demand_usage() -> None:
    """Test a unit input for zero-limit plan gating, not a captured response."""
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
