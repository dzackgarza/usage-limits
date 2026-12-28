"""Claude Duet promotional credit parsing, availability, and failure tests."""

from __future__ import annotations

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from typing import cast

import pytest

from usage_limits.providers.claude_duet import (
    ClaudeDuetProvider,
    ClaudeDuetRaw,
    MapleSundial,
)
from usage_limits.registry import list_providers

FIXTURE = Path(__file__).parent / "fixtures" / "claude-duet-usage.json"
ORGANIZATION = {"uuid": "00000000-0000-4000-8000-000000000002", "name": "Chat Org"}


def captured_raw() -> ClaudeDuetRaw:
    maple = cast(MapleSundial, json.loads(FIXTURE.read_text()))
    return {"organization": {**ORGANIZATION}, "maple_sundial": maple}


def test_overlapping_duet_cache_writes(tmp_path: Path) -> None:
    """A board refresh and a phone refresh can finish at the same time."""
    start = Barrier(2)
    raw = captured_raw()

    def refresh() -> None:
        provider = ClaudeDuetProvider()
        provider._state_path = tmp_path
        start.wait(timeout=5)
        for _ in range(10):
            provider._write_cache(raw)

    with ThreadPoolExecutor(max_workers=2) as pool:
        board = pool.submit(refresh)
        phone = pool.submit(refresh)
        board.result()
        phone.result()

    reader = ClaudeDuetProvider()
    reader._state_path = tmp_path
    cached = reader._read_cache()
    assert cached is not None
    assert cached[0] == raw
    assert [row.pct_used for row in reader.to_rows(cached[0])] == [13, 16]
    path = reader._get_cache_path()
    assert list(path.parent.iterdir()) == [path]


def test_rows_show_weekly_and_promo_total() -> None:
    rows = ClaudeDuetProvider().to_rows(captured_raw())

    assert [(r.identifier, r.pct_used, r.reset_at) for r in rows] == [
        (
            "Claude Duet (Weekly): $433.09 of $500.00 left",
            13,
            datetime(2026, 12, 23, 5, 0, tzinfo=UTC),
        ),
        (
            "Claude Duet (Promo Total): $2933.08 of $3500.00 left",
            16,
            datetime(2027, 1, 9, 7, 59, 59, tzinfo=UTC),
        ),
    ]


def test_rows_include_daily_window_when_reported() -> None:
    raw = captured_raw()
    maple = copy.deepcopy(raw["maple_sundial"])
    maple["daily_limit_dollars"] = 100
    maple["daily_remaining_dollars"] = 25
    maple["daily_resets_at"] = "2026-12-17T05:00:00+00:00"
    raw["maple_sundial"] = maple

    rows = ClaudeDuetProvider().to_rows(raw)

    assert len(rows) == 3
    assert rows[1].identifier == "Claude Duet (Daily): $25.00 of $100.00 left"
    assert rows[1].pct_used == 75
    assert rows[1].reset_at == datetime(2026, 12, 17, 5, 0, tzinfo=UTC)


def test_availability_and_metadata_report_live_balance() -> None:
    provider = ClaudeDuetProvider()
    raw = captured_raw()
    rows = provider.to_rows(raw)

    (availability,) = provider.availability(raw, rows)
    assert availability.name == "Claude Duet"
    assert availability.available_now is True
    assert availability.available_when is None

    metadata = provider.metadata(raw, rows)
    assert metadata["organization_uuid"] == ORGANIZATION["uuid"]
    assert metadata["currency"] == "USD"
    assert metadata["balance"] == pytest.approx(433.094707)
    assert metadata["limit_dollars"] == 500.0
    assert metadata["total_limit_dollars"] == 3500.0
    assert metadata["state"] == "available"


def test_exhausted_or_locked_window_reports_unavailable_with_return_time() -> None:
    provider = ClaudeDuetProvider()
    raw = captured_raw()
    maple = copy.deepcopy(raw["maple_sundial"])
    maple["state"] = "exhausted"
    maple["used_dollars"] = 500
    maple["remaining_dollars"] = 0
    maple["available_again_at"] = "2026-12-23T05:00:00+00:00"
    raw["maple_sundial"] = maple

    rows = provider.to_rows(raw)
    (availability,) = provider.availability(raw, rows)

    assert rows[0].pct_used == 100
    assert rows[0].is_exhausted is True
    assert availability.available_now is False
    assert availability.available_when == datetime(2026, 12, 23, 5, 0, tzinfo=UTC)


def test_provider_is_registered_and_active() -> None:
    (entry,) = [p for p in list_providers() if p.provider == "claude-duet"]

    assert entry.display_name == "Claude Duet"
    assert entry.active is True


def test_missing_limit_dollars_raises_key_error() -> None:
    maple = json.loads(FIXTURE.read_text())
    del maple["limit_dollars"]
    raw: ClaudeDuetRaw = {
        "organization": {**ORGANIZATION},
        "maple_sundial": cast(MapleSundial, maple),
    }

    with pytest.raises(KeyError):
        ClaudeDuetProvider().to_rows(raw)


@pytest.mark.live
def test_live_duet_usage() -> None:
    provider = ClaudeDuetProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    assert len(rows) >= 1
    assert provider.metadata(raw, rows)["balance"] == float(
        raw["maple_sundial"]["remaining_dollars"]
    )
