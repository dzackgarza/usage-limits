"""Cursor normalization with a verified Ultra capture and credential failures.

Zero limits provide no measured share.
"""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import cast

import pytest
import requests

from tests.http_replay import Exchange, replay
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


def _cursor_with_local_credential(home: Path) -> tuple[CursorProvider, str]:
    payload = (
        base64.urlsafe_b64encode(b'{"sub":"user|cursor-user","name":"??"}')
        .decode()
        .rstrip("=")
    )
    assert "_" in payload
    token = f"eyJhbGciOiJub25lIn0.{payload}."
    provider = CursorProvider()
    provider.state_db_abs = home / "state.vscdb"
    conn = sqlite3.connect(provider.state_db_abs)
    with closing(conn), conn:
        conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute(
            "INSERT INTO ItemTable VALUES (?, ?)", ("cursorAuth/accessToken", token)
        )
    return provider, token


def test_cursor_reads_a_base64url_credential_and_fetches_usage(tmp_path: Path) -> None:
    """A JWT payload is base64url (RFC 7519) and can hold '-' and '_'."""
    raw = json.loads(
        (Path(__file__).parent / "fixtures/cursor-usage-summary.json").read_text()
    )
    provider, token = _cursor_with_local_credential(tmp_path)
    with replay(Exchange("GET", "/api/usage-summary", 200, raw)) as (origin, received):
        provider.usage_url = f"{origin}/api/usage-summary"
        assert provider.fetch_raw() == raw
        assert (
            received[0].headers["Cookie"]
            == f"WorkosCursorSessionToken=cursor-user%3A%3A{token}"
        )


def test_cursor_propagates_captured_http_401(tmp_path: Path) -> None:
    """Unauthenticated GET /api/usage-summary captured December 6, 2026."""
    raw = {
        "error": "not_authenticated",
        "description": "The user does not have an active session or is not authenticated",
    }
    provider, token = _cursor_with_local_credential(tmp_path)
    with replay(Exchange("GET", "/api/usage-summary", 401, raw)) as (origin, received):
        provider.usage_url = f"{origin}/api/usage-summary"
        with pytest.raises(requests.HTTPError) as error:
            provider.fetch_raw()
        assert error.value.response is not None
        assert error.value.response.status_code == 401
        assert error.value.response.json() == raw
        assert (
            received[0].headers["Cookie"]
            == f"WorkosCursorSessionToken=cursor-user%3A%3A{token}"
        )
