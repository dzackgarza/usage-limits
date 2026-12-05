"""Provider normalization tests for Claude.

Uses a captured real API response to exercise the
``fetch_raw`` → ``to_rows`` pipeline.
"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.auth.store import CredentialStore
from usage_limits.providers.claude import ClaudeProvider, ClaudeUsageResponse

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _assert_captured_usage(token: str) -> None:
    CredentialStore().save(
        "claude",
        "default",
        {
            "access_token": token,
            "refresh_token": secrets.token_hex(16),
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "email": "default",
        },
    )
    provider = ClaudeProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    assert len(rows) == 3

    weekly_all = rows[0]
    assert weekly_all.identifier == "Claude (weekly)"
    assert weekly_all.pct_used == 100
    assert weekly_all.is_exhausted is True
    assert weekly_all.reset_at == datetime(2026, 11, 4, 5, 0, 0, 206173, tzinfo=UTC)
    assert weekly_all.model is None

    weekly_scoped = rows[1]
    assert weekly_scoped.identifier == "Claude (Fable)"
    assert weekly_scoped.pct_used == 77
    assert weekly_scoped.is_exhausted is False
    assert weekly_scoped.reset_at == datetime(2026, 11, 4, 5, 0, 0, 206332, tzinfo=UTC)
    assert weekly_scoped.model == "Fable"

    spend = rows[2]
    assert spend.identifier == "Claude (API Spend $250)"
    assert spend.pct_used == 100
    assert spend.is_exhausted is True
    assert spend.reset_at == datetime(2026, 11, 5, 7, 59, 0, tzinfo=UTC)


def test_claude_captured_usage_through_http(tmp_path: Path) -> None:
    payload = json.loads((FIXTURE_DIR / "claude_response.json").read_text())
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/usage?cedar_ember=1", 200, payload)) as (
        origin,
        received,
    ):
        config = tmp_path / ".config/usage-limits/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'[claude]\napi_url = "{origin}/usage"\n')
        run_in_home(tmp_path, __name__, "_assert_captured_usage", token)
        assert received[0].headers["Authorization"] == f"Bearer {token}"
        assert received[0].headers["anthropic-beta"] == "oauth-2025-04-20"


def test_claude_to_rows_empty_limits() -> None:
    """An API response with empty limits and no spend window produces no rows."""
    provider = ClaudeProvider()
    raw: ClaudeUsageResponse = {
        "limits": [],
        "iguana_necktie": None,
        "cedar_ember": None,
    }
    rows = provider.to_rows(raw)
    assert rows == []


def test_claude_saved_resets_from_grant_response() -> None:
    provider = ClaudeProvider()
    raw: ClaudeUsageResponse = {
        "limits": [],
        "iguana_necktie": None,
        "cedar_ember": {
            "eligible": True,
            "ineligible_reason": None,
            "grants": [
                {
                    "resets_left": 1,
                    "starts_at": "2026-09-22T16:00:00+00:00",
                    "ends_at": "2026-10-22T16:00:00+00:00",
                    "paused": False,
                    "usable_now": True,
                }
            ],
        },
    }

    resets = provider.saved_resets(raw, at=datetime(2026, 9, 26, tzinfo=UTC))

    assert resets.available_count == 1
    assert resets.applicable_now_count == 1
    assert resets.usage_url == "https://claude.ai/settings/usage"


def test_claude_saved_resets_no_grant() -> None:
    provider = ClaudeProvider()
    raw: ClaudeUsageResponse = {
        "limits": [],
        "iguana_necktie": None,
        "cedar_ember": {
            "eligible": False,
            "ineligible_reason": "no_grant",
            "grants": [],
        },
    }

    resets = provider.saved_resets(raw, at=datetime(2026, 11, 4, tzinfo=UTC))

    assert resets.available_count == 0
    assert resets.applicable_now_count == 0


@pytest.mark.live
def test_claude_live_usage_includes_reset_inventory() -> None:
    raw = ClaudeProvider().fetch_raw()

    assert raw["cedar_ember"] is not None


def test_claude_missing_credentials(tmp_path: Path) -> None:
    provider = ClaudeProvider()
    provider.store = CredentialStore(tmp_path)

    with pytest.raises(FileNotFoundError):
        provider.fetch_raw()
