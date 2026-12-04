"""Copilot quota contracts through the actual CLI and HTTP boundaries."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
import requests

from tests.http_replay import Exchange, replay
from usage_limits.providers.copilot import CopilotProvider

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _assert_captured_quota() -> None:
    provider = CopilotProvider()
    assert provider.get_token() == "local-test-token"
    rows = provider.to_rows(provider.fetch_raw())
    assert len(rows) == 1
    premium = rows[0]
    assert premium.identifier == "Copilot premium requests (monthly)"
    assert premium.pct_used == 100.0
    assert premium.is_exhausted is True
    assert premium.reset_at == datetime(2026, 6, 22, 0, 0, tzinfo=UTC)


def _assert_auth_failure() -> None:
    with pytest.raises(requests.HTTPError) as error:
        CopilotProvider().fetch_raw()
    assert error.value.response is not None
    assert error.value.response.status_code == 401


def _assert_missing_cli_credential() -> None:
    with pytest.raises(subprocess.CalledProcessError):
        CopilotProvider().fetch_raw()


def _run_copilot(home: Path, function: str, token: bool) -> None:
    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "GH_CONFIG_DIR": str(home / ".config/gh"),
    }
    if token:
        env["GH_TOKEN"] = "local-test-token"
    subprocess.run(
        [
            sys.executable,
            "-c",
            f"from tests.test_copilot import {function}; {function}()",
        ],
        env=env,
        check=True,
        timeout=20,
    )


def _configure(home: Path, origin: str) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(f'[copilot]\napi_url = "{origin}/user"\n')


def test_copilot_fetches_and_normalizes_captured_legacy_quota(tmp_path: Path) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-usage.json").read_text())
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, received):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_captured_quota", True)
        assert received[0].headers["Authorization"] == "token local-test-token"


def test_copilot_propagates_http_authentication_failure(tmp_path: Path) -> None:
    with replay(Exchange("GET", "/user", 401, {})) as (origin, received):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_auth_failure", True)
        assert received[0].headers["Authorization"] == "token local-test-token"


def test_copilot_requires_cli_credentials_before_http(tmp_path: Path) -> None:
    with replay() as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_missing_cli_credential", False)


def _assert_captured_ai_credits() -> None:
    provider = CopilotProvider()
    rows = provider.to_rows(provider.fetch_raw())
    assert [(row.identifier, row.pct_used, row.reset_at) for row in rows] == [
        ("Copilot AI credits (monthly)", 64, datetime(2027, 1, 1, tzinfo=UTC))
    ]


def test_copilot_fetches_and_normalizes_captured_ai_credits(tmp_path: Path) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, received):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_captured_ai_credits", True)
        assert received[0].headers["Authorization"] == "token local-test-token"


def _assert_missing_billing_mode() -> None:
    provider = CopilotProvider()
    with pytest.raises(KeyError):
        provider.to_rows(provider.fetch_raw())


def test_copilot_missing_billing_mode_fails(tmp_path: Path) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    del raw["quota_snapshots"]["premium_interactions"]["token_based_billing"]
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_missing_billing_mode", True)


def _assert_no_finite_allowance() -> None:
    provider = CopilotProvider()
    with pytest.raises(ValueError):
        provider.to_rows(provider.fetch_raw())


@pytest.mark.parametrize("field,value", [("has_quota", False), ("unlimited", True)])
def test_copilot_requires_finite_allowance(
    tmp_path: Path, field: str, value: bool
) -> None:
    raw = json.loads((FIXTURE_DIR / "copilot-ai-credits.json").read_text())
    raw["quota_snapshots"]["premium_interactions"][field] = value
    with replay(Exchange("GET", "/user", 200, raw)) as (origin, _):
        _configure(tmp_path, origin)
        _run_copilot(tmp_path, "_assert_no_finite_allowance", True)
