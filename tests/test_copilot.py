"""Copilot quota contracts through the actual CLI and HTTP boundaries."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
import requests

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.providers.copilot import CopilotProvider
from usage_limits.table import reported_percent

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _assert_captured_quota() -> None:
    provider = CopilotProvider()
    assert provider.get_token() == os.environ["GH_TOKEN"]
    rows = provider.to_rows(provider.fetch_raw())
    assert len(rows) == 1
    premium = rows[0]
    assert premium.identifier == "Copilot premium requests (monthly)"
    assert premium.pct_used == 11
    assert premium.is_exhausted is False
    assert premium.reset_at == datetime(2026, 2, 1, 0, 0, tzinfo=UTC)


UNAUTHORIZED_RESPONSE = {
    "message": "Requires authentication",
    "documentation_url": "https://docs.github.com/rest",
    "status": "401",
}


def _assert_auth_failure() -> None:
    with pytest.raises(requests.HTTPError) as error:
        CopilotProvider().fetch_raw()
    assert error.value.response is not None
    assert error.value.response.status_code == 401
    assert error.value.response.json() == UNAUTHORIZED_RESPONSE


def _assert_missing_cli_credential() -> None:
    with pytest.raises(subprocess.CalledProcessError):
        CopilotProvider().fetch_raw()


def _run_copilot(home: Path, function: str, token: str | None) -> None:
    env = {
        "GH_CONFIG_DIR": str(home / ".config/gh"),
    }
    if token is not None:
        env["GH_TOKEN"] = token
    run_in_home(home, __name__, function, environment=env)


def _configure(home: Path, origin: str) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(f'[copilot]\napi_url = "{origin}/user"\n')


def test_copilot_fetches_and_normalizes_captured_legacy_quota(tmp_path: Path) -> None:
    """Replay the January 30, 2026 pre-migration capture with the legacy marker.

    https://github.com/zed-industries/zed/discussions/44499#discussioncomment-15654520
    The capture predates AI credits. The explicit false billing marker is a
    documented contract mutation, not part of the historical response. The
    allowance, remaining percentage and reset are unchanged captured values.
    This is not a capture of a current grandfathered annual account.
    """
    raw = json.loads((FIXTURE_DIR / "copilot-usage.json").read_text())
    raw["quota_snapshots"]["premium_interactions"]["token_based_billing"] = False
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, received):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_captured_quota", token)
        assert received[0].headers["Authorization"] == f"token {token}"


def test_copilot_propagates_http_authentication_failure(tmp_path: Path) -> None:
    """Unauthenticated /copilot_internal/user HTTP 401 captured 2026-12-05."""
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 401, UNAUTHORIZED_RESPONSE)) as (
        origin,
        received,
    ):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_auth_failure", token)
        assert received[0].headers["Authorization"] == f"token {token}"


def _assert_exhausted_finite_allowance() -> None:
    provider = CopilotProvider()
    (row,) = provider.to_rows(provider.fetch_raw())
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "Copilot AI credits (monthly)",
        100,
        datetime(2027, 1, 1, tzinfo=UTC),
    )


def test_copilot_exhausted_allowance_still_reported(tmp_path: Path) -> None:
    """Mutate the captured finite allowance to the SDK's documented exhausted state.

    https://pkg.go.dev/github.com/github/copilot-sdk/go/rpc#CopilotUserResponseQuotaSnapshotsPremiumInteractions
    `has_quota: false` means further requests are blocked, not no entitlement.
    """
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    quota = raw["quota_snapshots"]["premium_interactions"]
    quota.update(has_quota=False, percent_remaining=0, entitlement=1500)
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_exhausted_finite_allowance", token)


def test_copilot_requires_cli_credentials_before_http(tmp_path: Path) -> None:
    with replay() as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_missing_cli_credential", None)


def _assert_captured_ai_credits() -> None:
    provider = CopilotProvider()
    rows = provider.to_rows(provider.fetch_raw())
    assert [(row.identifier, row.pct_used, row.reset_at) for row in rows] == [
        ("Copilot AI credits (monthly)", 83, datetime(2027, 1, 1, tzinfo=UTC))
    ]


def test_copilot_fetches_and_normalizes_captured_ai_credits(tmp_path: Path) -> None:
    """Authenticated quota capture, 2026-12-07T03:12:11.111Z, consumed fields only."""
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, received):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_captured_ai_credits", token)
        assert received[0].headers["Authorization"] == f"token {token}"


def _assert_missing_billing_mode() -> None:
    provider = CopilotProvider()
    with pytest.raises(KeyError):
        provider.to_rows(provider.fetch_raw())


def test_copilot_missing_billing_mode_fails(tmp_path: Path) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    del raw["quota_snapshots"]["premium_interactions"]["token_based_billing"]
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_missing_billing_mode", token)


def _assert_invalid_quota() -> None:
    provider = CopilotProvider()
    with pytest.raises(ValueError):
        provider.to_rows(provider.fetch_raw())


@pytest.mark.parametrize(
    "field,value", [("entitlement", 0), ("entitlement", -1), ("unlimited", True)]
)
def test_copilot_requires_finite_allowance(
    tmp_path: Path, field: str, value: bool | int
) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    raw["quota_snapshots"]["premium_interactions"][field] = value
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_invalid_quota", token)


@pytest.mark.parametrize("remaining", [-1, 101])
def test_copilot_rejects_out_of_range_remaining_percentage(
    tmp_path: Path, remaining: int
) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    raw["quota_snapshots"]["premium_interactions"]["percent_remaining"] = remaining
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_invalid_quota", token)


def test_copilot_rejects_reset_without_timezone(tmp_path: Path) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    raw["quota_reset_date_utc"] = "2027-01-01T00:00:00"
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_invalid_quota", token)


def test_missing_premium_measurement_fails() -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    del raw["quota_snapshots"]["premium_interactions"]["percent_remaining"]
    with pytest.raises(KeyError):
        CopilotProvider().to_rows(raw)


@pytest.mark.live
def test_copilot_live_monthly_allowance() -> None:
    """Check the current authorized meter and its provider-reported UTC reset."""
    provider = CopilotProvider()
    raw = provider.fetch_raw()
    quota = raw["quota_snapshots"]["premium_interactions"]
    unit = "AI credits" if quota["token_based_billing"] else "premium requests"
    reset = datetime.fromisoformat(raw["quota_reset_date_utc"]).astimezone(UTC)
    (row,) = provider.to_rows(raw)
    assert (row.identifier, row.pct_used, row.reset_at) == (
        f"Copilot {unit} (monthly)",
        reported_percent(100 - quota["percent_remaining"]),
        reset,
    )
    if quota["token_based_billing"]:
        assert reset == datetime(reset.year, reset.month, 1, tzinfo=UTC)
