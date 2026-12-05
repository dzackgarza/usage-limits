"""Tests for the DeepSeek API provider."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import pytest
import requests

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.config import settings
from usage_limits.providers.deepseek import (
    BalanceInfo,
    DeepseekBalance,
    DeepseekProvider,
)


@pytest.fixture(name="deepseek")
def _deepseek() -> DeepseekProvider:
    return DeepseekProvider()


def _run_deepseek(home: Path, origin: str, check: str, token: str | None) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'[deepseek]\napi_base = "{origin}"\nmax_amount = 10.0\n')
    env: dict[str, str] = {}
    if token is not None:
        env["DEEPSEEK_API_KEY"] = token
    run_in_home(home, __name__, check, environment=env)


def _assert_missing_key() -> None:
    with pytest.raises(KeyError):
        DeepseekProvider().fetch_raw()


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


def test_to_rows_computes_pct_from_balance_and_max_amount(
    deepseek: DeepseekProvider,
) -> None:
    """With default max_amount=10.0, $8.66 balance → ((10.0 - 8.66)/10) * 100 = 13.4%."""
    raw: DeepseekBalance = {
        "is_available": True,
        "balance_infos": [
            {
                "currency": "USD",
                "total_balance": "8.66",
                "granted_balance": "0.00",
                "topped_up_balance": "8.66",
            }
        ],
    }
    rows = deepseek.to_rows(raw)
    assert len(rows) == 1
    row = rows[0]
    assert "DeepSeek" in row.identifier
    assert "$10.00" in row.identifier
    assert row.pct_used == 13
    assert not row.is_exhausted


def _assert_captured_usd_balance() -> None:
    provider = DeepseekProvider()
    raw = provider.fetch_raw()
    (row,) = provider.to_rows(raw)
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "DeepSeek ($10.00)",
        100,
        None,
    )
    assert row.is_exhausted
    assert provider.metadata(raw, [row])["currency"] == "USD"
    assert provider.metadata(raw, [row])["total_balance"] == "0.00"


def test_captured_deepseek_wallet_through_http(tmp_path: Path) -> None:
    """Reported direct upstream capture; the CNY amounts are author-redacted.

    https://github.com/QuantumNous/new-api/issues/7916 (October 20, 2026).
    Preserve the redaction: this provider reports the configured USD budget,
    not the account's aggregate purchasing power across currencies. Replay the
    captured wallets in reverse order to verify currency-based selection.
    """
    raw = json.loads(
        (Path(__file__).parent / "fixtures/deepseek-wallets.json").read_text()
    )
    raw["balance_infos"].reverse()
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user/balance", 200, raw)) as (origin, received):
        _run_deepseek(tmp_path, origin, "_assert_captured_usd_balance", token)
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


def test_usd_balance_is_selected_by_currency(deepseek: DeepseekProvider) -> None:
    """The documented response supports both CNY and USD balances."""
    raw: DeepseekBalance = {
        "is_available": True,
        "balance_infos": [
            {
                "currency": "CNY",
                "total_balance": "110.00",
                "granted_balance": "10.00",
                "topped_up_balance": "100.00",
            },
            {
                "currency": "USD",
                "total_balance": "8.66",
                "granted_balance": "0.00",
                "topped_up_balance": "8.66",
            },
        ],
    }
    (row,) = deepseek.to_rows(raw)
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "DeepSeek ($10.00)",
        13,
        None,
    )
    assert deepseek.metadata(raw, [row])["currency"] == "USD"
    assert deepseek.metadata(raw, [row])["total_balance"] == "8.66"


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
