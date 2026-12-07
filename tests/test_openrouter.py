"""OpenRouter daily quota parser and policy-window regressions."""

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import pytest
import requests

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.providers.openrouter import (
    OpenRouterKeyResponse,
    OpenRouterProvider,
)

CAPTURED_AT = datetime(2026, 11, 15, 17, 30, tzinfo=UTC)
RESET_AT = datetime(2026, 11, 16, tzinfo=UTC)


def _run_openrouter(home: Path, origin: str, check: str, token: str | None) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'[openrouter]\nkey_endpoint = "{origin}/api/v1/key"\n')
    env: dict[str, str] = {}
    if token is not None:
        env["OPENROUTER_API_KEY"] = token
    run_in_home(home, __name__, check, environment=env)


def _assert_captured_daily_limit() -> None:
    provider = OpenRouterProvider()
    raw = provider.fetch_raw()
    (row,) = provider.to_rows(raw)
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "OpenRouter free-model daily policy (91/1000; 909 left)",
        9,
        tomorrow,
    )
    assert not row.is_exhausted
    assert provider.metadata(raw, [row])["remaining"] == 909
    assert provider.availability([row]) == []


def test_provider_reported_daily_limit(tmp_path: Path) -> None:
    """Authenticated GET /api/v1/key capture, 2026-12-05T17:16:21Z.

    Only the quota object read by the provider is retained; credentials and
    other account metadata are omitted.
    """
    payload = {
        "data": {
            "free_model_daily_requests": {"used": 91, "limit": 1000, "remaining": 909}
        }
    }
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/api/v1/key", 200, payload)) as (origin, received):
        _run_openrouter(tmp_path, origin, "_assert_captured_daily_limit", token)
        assert received[0].headers["Authorization"] == f"Bearer {token}"


def _assert_http_401() -> None:
    with pytest.raises(requests.HTTPError) as error:
        OpenRouterProvider().fetch_raw()
    assert error.value.response is not None
    assert error.value.response.status_code == 401


def test_openrouter_propagates_http_401(tmp_path: Path) -> None:
    """Actual unauthenticated /api/v1/key response captured December 5, 2026."""
    payload = {"error": {"message": "No cookie auth credentials found", "code": 401}}
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/api/v1/key", 401, payload)) as (origin, received):
        _run_openrouter(tmp_path, origin, "_assert_http_401", token)
        assert received[0].headers["Authorization"] == f"Bearer {token}"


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


def _assert_invalid_daily_quota() -> None:
    with pytest.raises(AssertionError):
        OpenRouterProvider().fetch_raw()


def _assert_invalid_counter_type() -> None:
    with pytest.raises(TypeError):
        OpenRouterProvider().fetch_raw()


@pytest.mark.parametrize("field", ["used", "limit", "remaining"])
@pytest.mark.parametrize("value", [True, "91", 91.5])
def test_invalid_counter_type_fails(
    tmp_path: Path, field: str, value: bool | str | float
) -> None:
    """Corrupt the type of one field from the December 5 authenticated capture."""
    quota: dict[str, int | bool | str | float] = {
        "used": 91,
        "limit": 1000,
        "remaining": 909,
    }
    quota[field] = value
    token = secrets.token_hex(16)
    with replay(
        Exchange(
            "GET", "/api/v1/key", 200, {"data": {"free_model_daily_requests": quota}}
        )
    ) as (origin, received):
        _run_openrouter(tmp_path, origin, "_assert_invalid_counter_type", token)
        assert received[0].headers["Authorization"] == f"Bearer {token}"


@pytest.mark.parametrize("optimize", ["0", "1"])
def test_inconsistent_remaining_count_fails(tmp_path: Path, optimize: str) -> None:
    """A corrupt version of the captured counter must fail even under python -O."""
    payload = {
        "data": {
            "free_model_daily_requests": {"used": 91, "limit": 1000, "remaining": 3}
        }
    }
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/api/v1/key", 200, payload)) as (origin, received):
        config = tmp_path / ".config/usage-limits/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'[openrouter]\nkey_endpoint = "{origin}/api/v1/key"\n')
        run_in_home(
            tmp_path,
            __name__,
            "_assert_invalid_daily_quota",
            environment={
                "OPENROUTER_API_KEY": token,
                "PYTHONOPTIMIZE": optimize,
            },
        )
        assert received[0].headers["Authorization"] == f"Bearer {token}"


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


def _assert_missing_credentials() -> None:
    with pytest.raises(KeyError):
        OpenRouterProvider().fetch_raw()


def test_missing_credentials_fails(tmp_path: Path) -> None:
    with replay() as (origin, _):
        _run_openrouter(tmp_path, origin, "_assert_missing_credentials", None)


@pytest.mark.live
def test_live_key_metadata() -> None:
    provider = OpenRouterProvider()
    raw = provider.fetch_raw()
    (row,) = provider.to_rows(raw)
    assert row.reset_at == datetime.fromisoformat(raw["reset_at"])
    assert row.is_exhausted == (raw["remaining"] <= 0)
    assert provider.metadata(raw, [row])["limit"] == raw["limit"]
