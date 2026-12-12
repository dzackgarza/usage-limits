"""Provider normalization tests for OpenCode."""

from __future__ import annotations

from pathlib import Path

from usage_limits.providers.opencode import OpenCodeGoProvider, OpenCodeZenProvider

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def test_opencode_go_to_rows_extracts_usage_windows() -> None:
    provider = OpenCodeGoProvider()
    html = (FIXTURE_DIR / "opencode-go.html").read_text()
    rows = provider.to_rows({"html": html})

    assert len(rows) == 3

    five_hour = next(r for r in rows if "5h" in r.identifier)
    assert five_hour.pct_used == 0.0
    assert five_hour.reset_at is not None

    seven_day = next(r for r in rows if "7d" in r.identifier)
    assert seven_day.pct_used == 0.0
    assert seven_day.reset_at is not None

    thirty_day = next(r for r in rows if "30d" in r.identifier)
    assert thirty_day.pct_used == 100.0
    assert thirty_day.is_exhausted is True
    assert thirty_day.reset_at is not None


def test_opencode_go_to_rows_promo_page_fails_loudly() -> None:
    provider = OpenCodeGoProvider()
    html = (FIXTURE_DIR / "opencode-go-promo.html").read_text()
    import pytest

    with pytest.raises(RuntimeError, match="subscription required"):
        provider.to_rows({"html": html})


def test_opencode_go_to_rows_empty_page_fails_loudly() -> None:
    provider = OpenCodeGoProvider()
    html = "<html><body><div>Some other format</div></body></html>"
    import pytest

    with pytest.raises(ValueError, match="Could not find any usage items"):
        provider.to_rows({"html": html})


def test_opencode_zen_model_observations() -> None:
    from usage_limits.config import settings

    provider = OpenCodeZenProvider()
    for accepted in (True, False):
        raw = {"available": accepted}
        rows = provider.to_rows(raw)
        assert rows == []
        (probe,) = provider.availability(raw, rows)
        assert probe.name == settings.opencode.zen_probe_model
        assert probe.available_now is accepted
        assert probe.available_when is None
