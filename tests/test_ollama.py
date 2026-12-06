"""Provider normalization tests for Ollama.

The fixture retains only quota attributes and parent relationships from the
anonymized real settings capture published by ollama-usage contributors on
2026-08-04, commit 4ea4c7095a3771b78e751c76f90c76dd07753f25:
https://github.com/ontech7/ollama-usage/blob/4ea4c7095a3771b78e751c76f90c76dd07753f25/tests/fixtures/settings.html
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from usage_limits.providers.ollama import OllamaProvider

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def test_ollama_to_rows_extracts_session_and_weekly_windows() -> None:
    provider = OllamaProvider()
    html = (FIXTURE_DIR / "ollama-settings.html").read_text()
    rows = provider.to_rows({"html": html})

    assert len(rows) == 2

    five_hour = next(r for r in rows if r.identifier == "Ollama (5h)")
    assert five_hour.pct_used == 2
    assert five_hour.is_exhausted is False
    assert five_hour.reset_at == datetime.fromisoformat("2026-08-04T09:00:00+00:00")

    seven_day = next(r for r in rows if r.identifier == "Ollama (7d)")
    assert seven_day.pct_used == 1
    assert seven_day.is_exhausted is False
    assert seven_day.reset_at == datetime.fromisoformat("2026-08-10T00:00:00+00:00")


def test_ollama_rejects_page_without_usage_meters() -> None:
    with pytest.raises(ValueError):
        OllamaProvider().to_rows({"html": "<html></html>"})


@pytest.mark.parametrize("window", ["Session", "Weekly"])
def test_ollama_rejects_incomplete_legacy_usage_capture(window: str) -> None:
    html = (FIXTURE_DIR / "ollama-settings.html").read_text()
    soup = BeautifulSoup(html, "html.parser")
    track = soup.select_one(f'div[aria-label^="{window} usage "]')
    assert track is not None
    track.decompose()
    with pytest.raises(ValueError):
        OllamaProvider().to_rows({"html": str(soup)})


@pytest.mark.parametrize("percentage", ["-1", "101", "nan", "inf"])
def test_ollama_rejects_invalid_usage_percentage(percentage: str) -> None:
    html = (FIXTURE_DIR / "ollama-settings.html").read_text()
    html = html.replace("Session usage 2.2% used", f"Session usage {percentage}% used")
    with pytest.raises(ValueError):
        OllamaProvider().to_rows({"html": html})


def test_ollama_rejects_naive_reset_timestamp() -> None:
    html = (FIXTURE_DIR / "ollama-settings.html").read_text()
    html = html.replace("2026-08-04T09:00:00Z", "2026-08-04T09:00:00")
    with pytest.raises(ValueError):
        OllamaProvider().to_rows({"html": html})


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            {
                "included": {
                    "balance_usd": 72.5,
                    "allowance_usd": 100,
                    "period": {
                        "from": "2026-09-15T09:30:00Z",
                        "until": "2026-10-15T09:30:00Z",
                    },
                },
                "purchased": {"balance_usd": 25},
            },
            [("Ollama (monthly credits)", 28, "2026-10-15T09:30:00+00:00")],
        ),
        (
            {
                "included": {
                    "session": {
                        "remaining_percent": 75,
                        "resets_at": "2026-10-01T07:00:00Z",
                    },
                    "weekly": {
                        "remaining_percent": 40,
                        "resets_at": "2026-10-05T00:00:00Z",
                    },
                },
                "purchased": {"balance_usd": 25},
            },
            [
                ("Ollama (5h)", 25, "2026-10-01T07:00:00+00:00"),
                ("Ollama (7d)", 60, "2026-10-05T00:00:00+00:00"),
            ],
        ),
    ],
)
def test_ollama_balance_contract(raw: dict, expected: list) -> None:
    """Official examples (not account captures): https://docs.ollama.com/api/balance."""
    provider = OllamaProvider()
    rows = provider.to_rows({"balance": raw})
    assert [
        (r.identifier, r.pct_used, r.reset_at.isoformat()) for r in rows
    ] == expected
    assert provider.metadata({"balance": raw}, rows)["purchased_balance_usd"] == 25
