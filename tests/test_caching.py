"""Caching behavior proofs for UsageProvider.

These tests verify persistence, freshness, account isolation, and that
failed fetches cannot serve stale successful data.

Credential-independent cache tests use captured response structures and
isolated disk state. Live Antigravity fetch proofs are separately marked.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import pytest
import requests
from pydantic import JsonValue

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.auth.store import CredentialStore
from usage_limits.providers.antigravity import AntigravityAccount
from usage_limits.providers.claude import ClaudeProvider

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.live
def test_cache_file_is_created_after_successful_fetch(tmp_path: Path) -> None:
    """After a successful ``collect_snapshot`` a cache file must exist.

    This must hold even for a provider with zero TTL.
    """
    accounts = AntigravityAccount.resolve_accounts()
    assert len(accounts) >= 1
    provider = accounts[0]
    provider._state_path = tmp_path
    cache_path = provider._get_cache_path()

    cache_path.unlink(missing_ok=True)

    snap = provider.collect_snapshot()
    assert snap.status == "ok"

    assert cache_path.exists(), f"Cache file missing at {cache_path}"


def _collect_antigravity_accounts(first_id: str, second_id: str) -> None:
    store = CredentialStore()
    for account in (first_id, second_id):
        store.save(
            "antigravity",
            account,
            {
                "access_token": secrets.token_hex(16),
                "refresh_token": secrets.token_hex(16),
                "expires_at": None,
                "email": account,
            },
        )
    first, second = AntigravityAccount(first_id), AntigravityAccount(second_id)
    first_snap, second_snap = first.collect_snapshot(), second.collect_snapshot()
    first_cache = (
        Path.home()
        / ".local/state/antigravity_usage"
        / quote(first_id, safe="")
        / "_fetch_cache.json"
    )
    assert json.loads(first_cache.read_text())["raw"] == json.loads(
        (FIXTURES / "antigravity-quota-summary-pooled.json").read_text()
    )
    assert first_snap.account == first_id and second_snap.account == second_id
    assert {row.identifier: row.pct_used for row in first_snap.rows} == {
        "Gemini Models (Weekly)": 0,
        "Gemini Models (5h)": 0,
        "Claude and GPT models (Weekly)": 100,
        "Claude and GPT models (5h)": 100,
    }
    assert {row.identifier: row.pct_used for row in second_snap.rows} == {
        "Gemini 3.5 Flash (Medium)": 0,
        "Gemini 3.5 Flash (High)": 0,
        "Gemini 3.5 Flash (Low)": 0,
        "Gemini 3.1 Pro (Low)": 0,
        "Gemini 3.1 Pro (High)": 0,
        "Claude Sonnet 4.6 (Thinking)": 0,
        "Claude Opus 4.6 (Thinking)": 0,
        "GPT-OSS 120B (Medium)": 0,
    }
    with pytest.raises(requests.HTTPError) as exc:
        first.collect_snapshot()
    assert exc.value.response.status_code == 401
    assert json.loads(first_cache.read_text())["error_message"] == str(exc.value)


def _antigravity_exchanges(
    project: str, token: str, status: int, payload: JsonValue
) -> tuple[Exchange, ...]:
    return (
        Exchange("POST", "/token", 200, {"access_token": token, "expires_in": 3600}),
        Exchange(
            "POST",
            "/v1internal:loadCodeAssist",
            200,
            {"cloudaicompanionProject": project},
        ),
        Exchange("POST", "/v1internal:retrieveUserQuotaSummary", status, payload),
    )


def test_account_providers_do_not_share_fetch_cache_files(tmp_path: Path) -> None:
    """Real credential, quota and cache paths isolate even a failed account fetch."""
    first_id, second_id = "first@example.test", "second@example.test"
    pooled = json.loads(
        (FIXTURES / "antigravity-quota-summary-pooled.json").read_text()
    )
    permodel = json.loads(
        (FIXTURES / "antigravity-quota-summary-permodel.json").read_text()
    )
    first_token, second_token = secrets.token_hex(16), secrets.token_hex(16)
    with replay(
        *_antigravity_exchanges("first-project", first_token, 200, pooled),
        *_antigravity_exchanges("second-project", second_token, 200, permodel),
        *_antigravity_exchanges("first-project", first_token, 401, {}),
    ) as (origin, received):
        config = tmp_path / ".config/usage-limits/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(
            f'[antigravity]\ncloudcode_base_url = "{origin}"\noauth_token_endpoint = "{origin}/token"\n'
        )
        run_in_home(
            tmp_path, __name__, "_collect_antigravity_accounts", first_id, second_id
        )
        assert [json.loads(received[i].body) for i in (2, 5, 8)] == [
            {"project": "first-project"},
            {"project": "second-project"},
            {"project": "first-project"},
        ]
        assert [received[i].headers["Authorization"] for i in (2, 5, 8)] == [
            f"Bearer {first_token}",
            f"Bearer {second_token}",
            f"Bearer {first_token}",
        ]
    cache_dir = tmp_path / ".local/state/antigravity_usage"
    first = json.loads(
        (cache_dir / quote(first_id, safe="") / "_fetch_cache.json").read_text()
    )
    second = json.loads(
        (cache_dir / quote(second_id, safe="") / "_fetch_cache.json").read_text()
    )
    assert first["raw"] is None and first["error_type"] == "HTTPError"
    assert first["error_status_code"] == 401
    assert second["raw"] == permodel
    assert "error_type" not in second


@pytest.mark.live
def test_ttl_zero_re_fetches_each_time(tmp_path: Path) -> None:
    """Providers with ``cache_ttl_seconds == 0`` must re-fetch on every call.

    Even though the cache is always written, TTL=0 means every call
    considers it stale and performs a live fetch.  Consecutive calls
    must produce different ``last_updated`` timestamps.
    """
    accounts = AntigravityAccount.resolve_accounts()
    assert accounts
    provider = accounts[0]
    provider._state_path = tmp_path
    assert provider.cache_ttl_seconds == 0
    first = provider.collect_snapshot()
    time.sleep(0.1)
    second = provider.collect_snapshot()
    assert first.status == second.status == "ok"

    assert first.metadata["last_updated"] != second.metadata["last_updated"]


def test_read_cache_returns_fresh_data(tmp_path: Path) -> None:
    """``_read_cache`` returns data when it exists and is within TTL."""
    provider = ClaudeProvider()
    provider._state_path = tmp_path
    cache_path = provider._get_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    fixture = json.loads(FIXTURES.joinpath("claude_response.json").read_text())
    cached_dt = datetime.now(UTC) - timedelta(seconds=60)
    cache_path.write_text(
        json.dumps({"raw": fixture, "last_updated": cached_dt.isoformat()})
    )

    result = provider._read_cache()
    assert result is not None, "Expected fresh cache hit, got None"
    raw, ts = result
    assert ts == cached_dt
    assert raw == fixture


def test_read_cache_returns_none_on_truncated_file(tmp_path: Path) -> None:
    """A zero-byte/corrupt cache file is a miss, not a JSONDecodeError."""
    provider = ClaudeProvider()
    provider._state_path = tmp_path
    cache_path = provider._get_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text("")

    assert provider._read_cache() is None
    assert provider._read_cache(ignore_ttl=True) is None


def test_read_cache_returns_none_on_stale(tmp_path: Path) -> None:
    """``_read_cache`` returns None when data exists but is outside TTL."""
    provider = ClaudeProvider()
    provider._state_path = tmp_path
    cache_path = provider._get_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    fixture = json.loads(FIXTURES.joinpath("claude_response.json").read_text())
    cached_dt = datetime.now(UTC) - timedelta(minutes=10)
    cache_path.write_text(
        json.dumps({"raw": fixture, "last_updated": cached_dt.isoformat()})
    )

    result = provider._read_cache()
    assert result is None, "Expected stale cache to return None"


def test_read_cache_ignore_ttl_returns_stale(tmp_path: Path) -> None:
    """``_read_cache(ignore_ttl=True)`` returns data even when outside TTL."""
    provider = ClaudeProvider()
    provider._state_path = tmp_path
    cache_path = provider._get_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    fixture = json.loads(FIXTURES.joinpath("claude_response.json").read_text())
    cached_dt = datetime.now(UTC) - timedelta(minutes=10)
    cache_path.write_text(
        json.dumps({"raw": fixture, "last_updated": cached_dt.isoformat()})
    )

    result = provider._read_cache(ignore_ttl=True)
    assert result is not None, (
        "Expected stale cache to be returned with ignore_ttl=True"
    )
    _, ts = result
    assert ts == cached_dt


def test_fresh_cache_hit_within_ttl(tmp_path: Path) -> None:
    """The real CLI consumes a fresh cache without attempting a credentialed fetch.

    The captured usage windows are combined with the no-grant reset-inventory
    shape independently verified by test_claude_saved_resets_no_grant.
    """
    cache_path = tmp_path / ".local/state/claude_usage/default/_fetch_cache.json"
    cache_path.parent.mkdir(parents=True)
    fixture = json.loads(FIXTURES.joinpath("claude_response.json").read_text())
    fixture["cedar_ember"] = {
        "eligible": False,
        "ineligible_reason": "no_grant",
        "grants": [],
    }
    cached_dt = datetime.now(UTC) - timedelta(seconds=60)
    cache_path.write_text(
        json.dumps({"raw": fixture, "last_updated": cached_dt.isoformat()})
    )
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "--provider", "claude", "--json"],
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        check=True,
    )
    (snap,) = json.loads(result.stdout)["providers"]
    assert snap["status"] == "ok"
    assert snap["errors"] == []
    assert snap["metadata"]["last_updated"] == cached_dt.isoformat()
    assert [(row["identifier"], row["pct_used"]) for row in snap["rows"]] == [
        ("Claude (weekly)", 100),
        ("Claude (Fable)", 77),
        ("Claude (API Spend $250)", 100),
    ]
    assert snap["saved_resets"]["available_count"] == 0
