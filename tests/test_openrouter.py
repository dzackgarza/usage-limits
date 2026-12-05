"""OpenRouter daily quota parser and policy-window regressions."""

from datetime import UTC, datetime
import os
from typing import cast

import pytest

from usage_limits.providers.openrouter import (
    OpenRouterKeyResponse,
    OpenRouterProvider,
)


CAPTURED_AT = datetime(2026, 11, 15, 17, 30, tzinfo=UTC)
RESET_AT = datetime(2026, 11, 16, tzinfo=UTC)


def test_provider_reported_daily_limit() -> None:
    """Published GET /api/v1/key capture reduced to its quota fields.

    Source: https://www.teamday.ai/blog/openrouter-free-model-limits-2026
    """
    payload: OpenRouterKeyResponse = {
        "data": {
            "free_model_daily_requests": {"used": 20, "limit": 50, "remaining": 30}
        }
    }
    provider = OpenRouterProvider()
    raw = provider.parse_key_response(payload, CAPTURED_AT)
    (row,) = provider.to_rows(raw)
    assert row.identifier == "OpenRouter free-model daily policy (20/50; 30 left)"
    assert row.pct_used == 40
    assert row.reset_at == RESET_AT
    assert not row.is_exhausted
    assert provider.metadata(raw, [row])["remaining"] == 30
    assert provider.availability([row]) == []


@pytest.mark.parametrize(
    ("used", "limit", "remaining", "pct"),
    [
        (0, 1000, 1000, 0),
        (1, 1000, 999, 1),
        (999, 1000, 1, 99),
        (1000, 1000, 0, 100),
        (1004, 1000, 0, 100),
        (49, 50, 1, 98),
        (50, 50, 0, 100),
    ],
)
def test_daily_policy_boundaries(
    used: int, limit: int, remaining: int, pct: int
) -> None:
    """Boundary variants of the documented quota response shape.

    Source: https://openrouter.ai/docs/api_reference/limits#checking-your-limits
    """
    provider = OpenRouterProvider()
    raw = provider.parse_key_response(
        {
            "data": {
                "free_model_daily_requests": {
                    "used": used,
                    "limit": limit,
                    "remaining": remaining,
                }
            }
        },
        CAPTURED_AT,
    )
    (row,) = provider.to_rows(raw)
    assert row.pct_used == pct
    assert row.is_exhausted == (remaining == 0)
    assert row.reset_at == RESET_AT
    assert provider.metadata(raw, [row])["limit"] == limit
    assert provider.availability([row]) == []


def test_inconsistent_remaining_count_fails() -> None:
    """A positive remaining count must agree with used and limit."""
    with pytest.raises(AssertionError):
        OpenRouterProvider.parse_key_response(
            {
                "data": {
                    "free_model_daily_requests": {
                        "used": 16,
                        "limit": 50,
                        "remaining": 3,
                    }
                }
            },
            CAPTURED_AT,
        )


def test_missing_quota_data_fails() -> None:
    with pytest.raises(KeyError):
        OpenRouterProvider.parse_key_response(
            cast(OpenRouterKeyResponse, {"data": {}}), CAPTURED_AT
        )


def test_invalid_limit_fails() -> None:
    with pytest.raises(AssertionError):
        OpenRouterProvider.parse_key_response(
            {
                "data": {
                    "free_model_daily_requests": {"used": 0, "limit": 0, "remaining": 0}
                }
            },
            CAPTURED_AT,
        )


def test_missing_credentials_fails() -> None:
    key = os.environ.pop("OPENROUTER_API_KEY", None)
    try:
        with pytest.raises(KeyError):
            OpenRouterProvider().fetch_raw()
    finally:
        if key is not None:
            os.environ["OPENROUTER_API_KEY"] = key


@pytest.mark.live
def test_live_key_metadata() -> None:
    provider = OpenRouterProvider()
    raw = provider.fetch_raw()
    (row,) = provider.to_rows(raw)
    assert row.reset_at == datetime.fromisoformat(raw["reset_at"])
    assert row.is_exhausted == (raw["remaining"] <= 0)
    assert provider.metadata(raw, [row])["limit"] == raw["limit"]
