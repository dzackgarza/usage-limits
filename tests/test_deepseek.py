"""Tests for the DeepSeek API provider."""

from __future__ import annotations

import os

import pytest

from usage_limits.providers.deepseek import (
    BalanceInfo,
    DeepseekBalance,
    DeepseekProvider,
)


@pytest.fixture
def provider() -> DeepseekProvider:
    return DeepseekProvider()


def test_no_api_key_raises_keyerror(provider: DeepseekProvider) -> None:
    """When DEEPSEEK_API_KEY is unset, fetch_raw raises KeyError."""
    key = os.environ.pop("DEEPSEEK_API_KEY", None)
    try:
        with pytest.raises(KeyError):
            provider.fetch_raw()
    finally:
        if key is not None:
            os.environ["DEEPSEEK_API_KEY"] = key


def test_to_rows_computes_pct_from_balance_and_max_amount(
    provider: DeepseekProvider,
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
    rows = provider.to_rows(raw)
    assert len(rows) == 1
    row = rows[0]
    assert "DeepSeek" in row.identifier
    assert "$10.00" in row.identifier
    assert row.pct_used == 13
    assert not row.is_exhausted


def test_to_rows_zero_balance_is_one_hundred_percent(
    provider: DeepseekProvider,
) -> None:
    """Zero balance → ((10 - 0)/10) * 100 = 100% used."""
    raw: DeepseekBalance = {
        "is_available": True,
        "balance_infos": [
            {
                "currency": "USD",
                "total_balance": "0.00",
                "granted_balance": "0.00",
                "topped_up_balance": "0.00",
            }
        ],
    }
    rows = provider.to_rows(raw)
    assert len(rows) == 1
    assert rows[0].pct_used == 100.0


def test_to_rows_full_balance_is_zero_percent(provider: DeepseekProvider) -> None:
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
    rows = provider.to_rows(raw)
    assert len(rows) == 1
    assert rows[0].pct_used == 0.0


def test_to_rows_insufficient_balance_still_returns_row(
    provider: DeepseekProvider,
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
    rows = provider.to_rows(raw)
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
    provider: DeepseekProvider, balances: list[BalanceInfo]
) -> None:
    """CNY example comes from https://api-docs.deepseek.com/api/get-user-balance/."""
    with pytest.raises(ValueError):
        provider.to_rows({"is_available": True, "balance_infos": balances})


def test_usd_balance_is_selected_by_currency(provider: DeepseekProvider) -> None:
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
    (row,) = provider.to_rows(raw)
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "DeepSeek ($10.00)",
        13,
        None,
    )
    assert provider.metadata(raw, [row])["currency"] == "USD"
    assert provider.metadata(raw, [row])["total_balance"] == "8.66"


@pytest.mark.live
def test_live_api_with_real_key(provider: DeepseekProvider) -> None:
    """When DEEPSEEK_API_KEY is set, fetch_raw returns real data from the API."""
    raw = provider.fetch_raw()
    assert isinstance(raw, dict)
    assert "is_available" in raw
    assert "balance_infos" in raw
    rows = provider.to_rows(raw)
    assert isinstance(rows, list)
