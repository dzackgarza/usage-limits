"""Tests for the DeepSeek API provider."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import pytest
import requests
from pydantic import ValidationError

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.config import DeepseekSettings, settings
from usage_limits.providers.deepseek import (
    BalanceInfo,
    DeepseekBalance,
    DeepseekProvider,
)


@pytest.fixture(name="deepseek")
def _deepseek() -> DeepseekProvider:
    return DeepseekProvider()


def _run_deepseek(
    home: Path, origin: str, check: str, token: str | None, *args: str
) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'[deepseek]\napi_base = "{origin}"\nmax_amount = 10.0\n')
    env: dict[str, str] = {}
    if token is not None:
        env["DEEPSEEK_API_KEY"] = token
    run_in_home(home, __name__, check, *args, environment=env)


def _assert_missing_key() -> None:
    with pytest.raises(KeyError):
        DeepseekProvider().fetch_raw()


@pytest.mark.parametrize(
    "budget", [0.0, -10.0, float("inf"), float("-inf"), float("nan")]
)
def test_invalid_configured_budget_is_rejected(budget: float) -> None:
    """Invalid denominators cannot represent a prepaid spending budget."""
    with pytest.raises(ValidationError):
        DeepseekSettings(max_amount=budget)


def test_no_api_key_raises_keyerror(tmp_path: Path) -> None:
    with replay() as (origin, _):
        _run_deepseek(tmp_path, origin, "_assert_missing_key", None)


def _assert_http_401() -> None:
    with pytest.raises(requests.HTTPError) as error:
        DeepseekProvider().fetch_raw()
    assert error.value.response is not None
    assert error.value.response.status_code == 401


def test_deepseek_propagates_http_401(tmp_path: Path) -> None:
    """Actual unauthenticated /user/balance response captured December 5, 2026."""
    raw = {
        "error": {
            "message": "Authentication Fails (governor) (request_id: redacted)",
            "type": "authentication_error",
            "param": None,
            "code": "authentication_error",
        }
    }
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user/balance", 401, raw)) as (origin, received):
        _run_deepseek(tmp_path, origin, "_assert_http_401", token)
        assert received[0].headers["Authorization"] == f"Bearer {token}"


def _assert_captured_usd_balance(balance: str, pct: str) -> None:
    provider = DeepseekProvider()
    raw = provider.fetch_raw()
    (row,) = provider.to_rows(raw)
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "DeepSeek ($10.00)",
        int(pct),
        None,
    )
    assert row.is_exhausted == (int(pct) == 100)
    assert provider.metadata(raw, [row]) == {
        "available": True,
        "currency": "USD",
        "total_balance": balance,
        "granted_balance": "0.00",
        "topped_up_balance": balance,
    }


@pytest.mark.parametrize(
    ("fixture", "balance", "pct"),
    [
        ("deepseek-wallets.json", "0.00", "100"),
        ("deepseek-funded-wallet.json", "4.99", "50"),
    ],
)
def test_captured_deepseek_wallet_through_http(
    tmp_path: Path, fixture: str, balance: str, pct: str
) -> None:
    """Replay the reported upstream captures of multi-currency balances.

    https://github.com/QuantumNous/new-api/issues/7916 (October 20, 2026).
    Preserve the redaction: this provider reports the configured USD budget,
    not the account's aggregate purchasing power across currencies. Replay the
    captured wallets in reverse order to verify currency-based selection.
    The funded wallet array is the sanitized response published in
    https://github.com/esengine/DeepSeek-Reasonix/issues/724. The enclosing
    object is reconstructed from the documented API schema; the availability
    flag is not included in that published excerpt. This is a verified wallet
    fixture, not a full authenticated response capture.
    """
    raw = json.loads((Path(__file__).parent / "fixtures" / fixture).read_text())
    raw["balance_infos"].reverse()
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user/balance", 200, raw)) as (origin, received):
        _run_deepseek(
            tmp_path, origin, "_assert_captured_usd_balance", token, balance, pct
        )
        assert received[0].headers["Authorization"] == f"Bearer {token}"


def test_to_rows_full_balance_is_zero_percent(deepseek: DeepseekProvider) -> None:
    """Full balance of $10.00 → ((10 - 10)/10) * 100 = 0% used."""
    raw: DeepseekBalance = {
        "is_available": True,
        "balance_infos": [
            {
                "currency": "USD",
                "total_balance": "10.00",
                "granted_balance": "0.00",
                "topped_up_balance": "10.00",
            }
        ],
    }
    rows = deepseek.to_rows(raw)
    assert len(rows) == 1
    assert rows[0].pct_used == 0.0


def test_to_rows_insufficient_balance_still_returns_row(
    deepseek: DeepseekProvider,
) -> None:
    """Captured response: is_available=false but balance_infos is non-empty.

    API returns is_available=false when balance is insufficient for calls,
    but to_rows must still produce a row from the balance data.
    """
    raw: DeepseekBalance = {
        "is_available": False,
        "balance_infos": [
            {
                "currency": "USD",
                "total_balance": "-0.01",
                "granted_balance": "0.00",
                "topped_up_balance": "-0.01",
            }
        ],
    }
    rows = deepseek.to_rows(raw)
    assert len(rows) == 1
    assert rows[0].pct_used == 100.0


@pytest.mark.parametrize(
    "balances",
    [
        [],
        [
            {
                "currency": "CNY",
                "total_balance": "110.00",
                "granted_balance": "10.00",
                "topped_up_balance": "100.00",
            }
        ],
    ],
)
def test_missing_usd_balance_fails(
    deepseek: DeepseekProvider, balances: list[BalanceInfo]
) -> None:
    """CNY example comes from https://api-docs.deepseek.com/api/get-user-balance/."""
    with pytest.raises(ValueError):
        deepseek.to_rows({"is_available": True, "balance_infos": balances})


@pytest.mark.live
def test_live_api_with_real_key(deepseek: DeepseekProvider) -> None:
    """When DEEPSEEK_API_KEY is set, fetch_raw returns real data from the API."""
    raw = deepseek.fetch_raw()
    (wallet,) = [info for info in raw["balance_infos"] if info["currency"] == "USD"]
    budget = settings.deepseek.max_amount
    expected = max(
        0, min(100, round(100 * (budget - float(wallet["total_balance"])) / budget))
    )
    (row,) = deepseek.to_rows(raw)
    assert (row.identifier, row.pct_used, row.reset_at) == (
        f"DeepSeek (${budget:.2f})",
        expected,
        None,
    )
    assert deepseek.metadata(raw, [row]) == {
        "available": raw["is_available"],
        **{
            key: wallet[key]
            for key in (
                "currency",
                "total_balance",
                "granted_balance",
                "topped_up_balance",
            )
        },
    }
