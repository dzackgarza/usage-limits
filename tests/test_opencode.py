"""Provider normalization tests for OpenCode."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from usage_limits.providers.opencode import OpenCodeGoProvider, OpenCodeZenProvider

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def test_opencode_go_to_rows_extracts_usage_windows() -> None:
    """Replay the May 21, 2026 capture (fc575bb), excluding hydration markers."""
    provider = OpenCodeGoProvider()
    html = (FIXTURE_DIR / "opencode-go.html").read_text()
    before = datetime.now(UTC)
    rows = provider.to_rows({"html": html})
    after = datetime.now(UTC)

    assert [(r.identifier, r.pct_used, r.is_exhausted) for r in rows] == [
        ("OpenCode Go (5h)", 0, False),
        ("OpenCode Go (7d)", 0, False),
        ("OpenCode Go (30d)", 100, True),
    ]
    durations = [
        timedelta(hours=5),
        timedelta(days=3, hours=8),
        timedelta(days=15, hours=22),
    ]
    for row, duration in zip(rows, durations, strict=True):
        assert row.reset_at is not None
        assert before + duration <= row.reset_at <= after + duration


def test_opencode_go_rejects_incomplete_usage_item() -> None:
    html = (FIXTURE_DIR / "opencode-go.html").read_text()
    soup = BeautifulSoup(html, "html.parser")
    value = soup.find(attrs={"data-slot": "usage-value"})
    assert value is not None
    value.decompose()
    with pytest.raises(ValueError):
        OpenCodeGoProvider().to_rows({"html": str(soup)})


def test_opencode_go_to_rows_promo_page_fails_loudly() -> None:
    """Replay the actual subscription button, without unrelated account markup."""
    provider = OpenCodeGoProvider()
    html = (FIXTURE_DIR / "opencode-go-promo.html").read_text()
    with pytest.raises(RuntimeError):
        provider.to_rows({"html": html})


def test_opencode_go_to_rows_empty_page_fails_loudly() -> None:
    provider = OpenCodeGoProvider()
    html = "<html><body><div>Some other format</div></body></html>"
    with pytest.raises(ValueError):
        provider.to_rows({"html": html})


def test_opencode_zen_to_rows() -> None:
    """A successful probe yields 0% (nothing consumed)."""
    provider = OpenCodeZenProvider()
    rows = provider.to_rows({"available": True})

    assert len(rows) == 1
    row = rows[0]
    assert row.identifier == "OpenCode Zen"
    assert row.pct_used == 0.0
    assert row.is_exhausted is False
    assert row.reset_at is None


def test_opencode_zen_to_rows_rate_limited() -> None:
    """A rate limited probe (429) yields 100% used."""
    provider = OpenCodeZenProvider()
    rows = provider.to_rows({"available": False})

    assert len(rows) == 1
    row = rows[0]
    assert row.identifier == "OpenCode Zen"
    assert row.pct_used == 100.0
    assert row.is_exhausted is True
    assert row.reset_at is None


@pytest.mark.live
def test_opencode_zen_live_probe_normalizes_availability() -> None:
    provider = OpenCodeZenProvider()
    raw = provider.fetch_raw()
    (row,) = provider.to_rows(raw)
    expected = (0, False) if raw["available"] else (100, True)
    assert (row.pct_used, row.is_exhausted) == expected
    assert (row.identifier, row.reset_at) == ("OpenCode Zen", None)
