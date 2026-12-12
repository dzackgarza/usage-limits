"""Provider normalization tests for Ollama."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from usage_limits.providers.ollama import OllamaProvider

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def test_ollama_availability_requires_usage_windows() -> None:
    provider = OllamaProvider()
    raw = {"html": "<main><h1>Usage</h1><h2>Usage credits</h2></main>"}
    with pytest.raises(ValueError):
        provider.availability(raw, provider.to_rows(raw))


def test_ollama_to_rows_extracts_session_and_weekly_windows() -> None:
    provider = OllamaProvider()
    html = (FIXTURE_DIR / "ollama-settings.html").read_text()
    rows = provider.to_rows({"html": html})

    assert len(rows) == 2

    five_hour = next(r for r in rows if "5h" in r.identifier)
    assert five_hour.pct_used == 42.0
    assert five_hour.is_exhausted is False
    assert five_hour.reset_at == datetime.fromisoformat("2030-01-15T12:00:00+00:00")

    seven_day = next(r for r in rows if "7d" in r.identifier)
    assert seven_day.pct_used == 100.0
    assert seven_day.is_exhausted is True
    assert seven_day.reset_at == datetime.fromisoformat("2030-01-15T12:00:00+00:00")


@pytest.mark.parametrize(
    "session,weekly,reset,idle,expected",
    [
        ("0", "47", False, True, 0),
        ("0", "47", True, False, 0),
        ("0", "100", False, False, 0),
        ("0.01", "47", False, False, 1),
        ("99.99", "47", False, False, 99),
    ],
)
def test_observed_session_and_idle_anchor(
    session: str, weekly: str, reset: bool, idle: bool, expected: int
) -> None:
    page = BeautifulSoup((FIXTURE_DIR / "ollama-settings.html").read_text(), "html.parser")
    first, second = page.select("[data-usage-track]")
    first["aria-label"] = f"Session usage {session}% used"
    second["aria-label"] = f"Weekly usage {weekly}% used"
    if not reset:
        page.select("[data-time]")[0].decompose()
    provider = OllamaProvider()
    raw = {"html": str(page)}
    rows = provider.to_rows(raw)
    assert rows[0].pct_used == expected
    assert rows[1].pct_used == int(weekly)
    assert provider.should_anchor(rows) is idle
    assert provider.availability(raw, rows) == []


@pytest.mark.parametrize("meter", ["Other", "Weekly usage 42", "Weekly usage 120% used"])
def test_incomplete_or_invalid_meters_fail(meter: str) -> None:
    page = BeautifulSoup((FIXTURE_DIR / "ollama-settings.html").read_text(), "html.parser")
    page.select("[data-usage-track]")[1]["aria-label"] = meter
    with pytest.raises(ValueError):
        OllamaProvider().to_rows({"html": str(page)})
