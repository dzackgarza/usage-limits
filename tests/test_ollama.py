"""Provider normalization tests for Ollama.

The fixture retains only quota attributes and parent relationships from the
anonymized real settings capture published by ollama-usage contributors on
2026-08-04, commit 4ea4c7095a3771b78e751c76f90c76dd07753f25:
https://github.com/ontech7/ollama-usage/blob/4ea4c7095a3771b78e751c76f90c76dd07753f25/tests/fixtures/settings.html
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path

import pytest
import requests
from bs4 import BeautifulSoup
from pydantic import JsonValue

from tests.http_replay import Exchange, replay, run_in_home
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


def test_ollama_rejects_meter_with_unknown_usage_semantics() -> None:
    html = (FIXTURE_DIR / "ollama-settings.html").read_text()
    original = "Session usage 2.2% used"
    assert original in html
    html = html.replace(original, "Session usage 2.2% remaining")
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
def test_ollama_balance_contract(
    tmp_path: Path, raw: JsonValue, expected: list[tuple[str, int, str]]
) -> None:
    """Official examples (not account captures): https://docs.ollama.com/api/balance."""
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/api/balance", 200, raw)) as (origin, received):
        _run_balance(tmp_path, origin, "_assert_balance", token, json.dumps(expected))
        assert received[0].headers["Authorization"] == f"Bearer {token}"


def _run_balance(
    home: Path, origin: str, check: str, token: str | None, *args: str
) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(f'[ollama]\nbalance_url = "{origin}/api/balance"\n')
    env = {} if token is None else {"OLLAMA_API_KEY": token}
    run_in_home(home, __name__, check, *args, environment=env)


def _assert_balance(expected: str) -> None:
    provider = OllamaProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)
    assert [
        [r.identifier, r.pct_used, r.reset_at.isoformat() if r.reset_at else None]
        for r in rows
    ] == json.loads(expected)
    assert provider.metadata(raw, rows)["purchased_balance_usd"] == 25


def _assert_missing_key() -> None:
    with pytest.raises(KeyError):
        OllamaProvider().fetch_raw()


def test_ollama_missing_key(tmp_path: Path) -> None:
    with replay() as (origin, _):
        _run_balance(tmp_path, origin, "_assert_missing_key", None)


def _assert_unauthorized() -> None:
    with pytest.raises(requests.HTTPError) as error:
        OllamaProvider().fetch_raw()
    assert error.value.response is not None
    assert error.value.response.status_code == 401


def test_ollama_unauthorized(tmp_path: Path) -> None:
    """Unauthenticated live response captured December 7, 2026."""
    token = secrets.token_hex(16)
    with replay(
        Exchange("GET", "/api/balance", 401, {"error": "invalid credentials"})
    ) as (origin, received):
        _run_balance(tmp_path, origin, "_assert_unauthorized", token)
        assert received[0].headers["Authorization"] == f"Bearer {token}"


@pytest.mark.live
def test_ollama_live_balance() -> None:
    """Verify the actual configured API credential and current plan's quota."""
    provider = OllamaProvider()
    raw = provider.fetch_raw()
    assert "balance" in raw
    balance = raw["balance"]
    included = balance["included"]
    rows = provider.to_rows(raw)
    if "allowance_usd" in included:
        (row,) = rows
        allowance = float(included["allowance_usd"])
        remaining = float(included["balance_usd"])
        assert row.identifier == "Ollama (monthly credits)"
        assert row.pct_used == round(100 * (1 - remaining / allowance))
        assert row.reset_at == datetime.fromisoformat(included["period"]["until"])
    else:
        assert [r.identifier for r in rows] == ["Ollama (5h)", "Ollama (7d)"]
        for row, window in zip(
            rows, (included["session"], included["weekly"]), strict=True
        ):
            assert row.pct_used == round(100 - window["remaining_percent"])
            assert row.reset_at == datetime.fromisoformat(window["resets_at"])
    assert provider.metadata(raw, rows) == {
        "purchased_balance_usd": float(balance["purchased"]["balance_usd"])
    }
