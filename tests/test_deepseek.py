"""Tests for the DeepSeek API provider."""

from __future__ import annotations

import os

import pytest

from usage_limits.providers.deepseek import DeepseekBalance, DeepseekProvider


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


def test_empty_balance_list_fails(provider: DeepseekProvider) -> None:
    with pytest.raises(ValueError):
        provider.to_rows({"is_available": False, "balance_infos": []})


def test_missing_balance_component_fails(provider: DeepseekProvider) -> None:
    from pydantic import ValidationError

    raw = {"is_available": True, "balance_infos": [{"currency": "USD"}]}
    with pytest.raises(ValidationError):
        provider.metadata(raw, provider.to_rows(raw))


@pytest.mark.live
def test_live_api_with_real_key(provider: DeepseekProvider) -> None:
    raw: DeepseekBalance = provider.fetch_raw()
    rows = provider.to_rows(raw)
    assert provider.metadata(raw, rows)["balance_infos"] == raw["balance_infos"]
    (credit,) = provider.availability(raw, rows)
    assert credit.available_now is raw["is_available"]
