from __future__ import annotations

from datetime import UTC, datetime

import pytest

from usage_limits.providers.antigravity import AntigravityAccount


@pytest.mark.live
def test_versioned_client_identity_returns_all_authoritative_summary_windows() -> None:
    provider = AntigravityAccount.resolve_accounts()[0]

    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)
    by_id = {row.identifier: row for row in rows}

    labels = {"5h": "5h", "weekly": "Weekly"}
    enabled = {
        f"{group['displayName']} ({labels[bucket['window']]})": (group["displayName"], bucket)
        for group in raw["groups"]
        for bucket in group["buckets"]
        if not bucket.get("disabled")
    }
    assert enabled
    assert len(rows) == len(enabled)
    assert by_id.keys() == enabled.keys()
    for identifier, (scope, bucket) in enabled.items():
        row = by_id[identifier]
        assert row.model == scope
        remaining = bucket["remainingFraction"]
        if remaining == 0:
            assert row.pct_used == 100
        elif remaining == 1:
            assert row.pct_used == 0
        else:
            assert row.pct_used == max(1, min(99, round((1 - remaining) * 100)))
        reset = bucket.get("resetTime")
        expected_reset = datetime.fromisoformat(reset).astimezone(UTC) if reset else None
        assert row.reset_at == expected_reset
