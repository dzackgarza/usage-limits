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


def _assert_captured_usage(
    token: str, expected_rows: str, captured_at: str, expected_resets: str
) -> None:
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
    assert [
        [
            row.identifier,
            row.pct_used,
            row.is_exhausted,
            row.reset_at.isoformat() if row.reset_at else None,
            row.model,
        ]
        for row in provider.to_rows(raw)
    ] == json.loads(expected_rows)
    at = datetime.fromisoformat(captured_at)
    if expected_resets == "null":
        with pytest.raises(AssertionError):
            provider.saved_resets(raw, at=at)
    else:
        resets = provider.saved_resets(raw, at=at)
        assert [resets.available_count, resets.applicable_now_count] == json.loads(
            expected_resets
        )
        assert resets.usage_url == "https://claude.ai/settings/usage"


@pytest.mark.parametrize(
    ("fixture", "captured_at", "expected_rows", "expected_resets"),
    [
        (
            "claude_response.json",
            "2026-11-03T19:24:34.236959+00:00",
            [
                (
                    "Claude (weekly)",
                    100,
                    True,
                    "2026-11-04T05:00:00.206173+00:00",
                    None,
                ),
                (
                    "Claude (Fable)",
                    77,
                    False,
                    "2026-11-04T05:00:00.206332+00:00",
                    "Fable",
                ),
                (
                    "Claude (API Spend $250)",
                    100,
                    True,
                    "2026-11-05T07:59:00+00:00",
                    None,
                ),
            ],
            None,
        ),
        (
            "claude-reset-inventory-20261205.json",
            "2026-12-05T06:15:34.332708+00:00",
            [
                (
                    "Claude (weekly)",
                    88,
                    False,
                    "2026-12-09T05:00:00.017782+00:00",
                    None,
                ),
                (
                    "Claude (Fable)",
                    100,
                    True,
                    "2026-12-09T05:00:00.017977+00:00",
                    "Fable",
                ),
            ],
            (0, 0),
        ),
    ],
    ids=["historical-spend", "current-exhausted-grants"],
)
def test_claude_captured_usage_through_http(
    tmp_path: Path,
    fixture: str,
    captured_at: str,
    expected_rows: list[tuple[str, int, bool, str, str | None]],
    expected_resets: tuple[int, int] | None,
) -> None:
    """Replay actual OAuth usage captures; December 5 capture retains only consumed fields."""
    payload = json.loads((FIXTURE_DIR / fixture).read_text())
    token = secrets.token_hex(16)
    with replay(Exchange("GET", "/usage?cedar_ember=1", 200, payload)) as (
        origin,
        received,
    ):
        config = tmp_path / ".config/usage-limits/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'[claude]\napi_url = "{origin}/usage"\n')
        run_in_home(
            tmp_path,
            __name__,
            "_assert_captured_usage",
            token,
            json.dumps(expected_rows),
            captured_at,
            json.dumps(expected_resets),
        )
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
