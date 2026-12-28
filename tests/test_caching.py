"""Caching behavior proofs for UsageProvider.

These tests verify persistence, freshness, account isolation, and that
failed fetches cannot serve stale successful data.

Credential-independent cache tests use captured response structures and
isolated disk state. Live Antigravity fetch proofs are separately marked.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests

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


def test_account_providers_do_not_share_fetch_cache_files(tmp_path: Path) -> None:
    """Separate accounts must not overwrite or corrupt each other's fetch cache."""
    first = AntigravityAccount(account_id="first@example.com")
    second = AntigravityAccount(account_id="second@example.com")
    first._state_path = second._state_path = tmp_path
    pooled = json.loads(
        (FIXTURES / "antigravity-quota-summary-pooled.json").read_text()
    )
    per_model = json.loads(
        (FIXTURES / "antigravity-quota-summary-permodel.json").read_text()
    )

    first._write_cache(pooled)
    second._write_cache(per_model)

    assert json.loads(first._get_cache_path().read_text())["raw"] == pooled
    assert json.loads(second._get_cache_path().read_text())["raw"] == per_model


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
        ("Claude (API Spend $250)", 99),
    ]
    assert snap["saved_resets"]["available_count"] == 0


def test_write_cache_error_persists_error_type(tmp_path: Path) -> None:
    """``_write_cache_error`` must write a cache entry with error metadata."""
    provider = ClaudeProvider()
    provider._state_path = tmp_path
    cache_path = provider._get_cache_path()
    cache_path.unlink(missing_ok=True)

    error = requests.HTTPError("test fetch failure")
    provider._write_cache_error(error)

    assert cache_path.exists(), f"No error cache written at {cache_path}"
    data = json.loads(cache_path.read_text())
    assert data["error_type"] == "HTTPError"
    assert data["error_message"] == "test fetch failure"


def test_write_cache_error_wipes_raw_data(tmp_path: Path) -> None:
    """``_write_cache_error`` must overwrite existing raw data with null.

    A prior successful fetch left raw data in the cache.  An error write
    must discard it so the cache only contains an error — no stale data
    to accidentally serve.
    """
    provider = ClaudeProvider()
    provider._state_path = tmp_path
    cache_path = provider._get_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    fixture = json.loads(FIXTURES.joinpath("claude_response.json").read_text())
    cached_dt = datetime.now(UTC) - timedelta(minutes=10)
    cache_path.write_text(
        json.dumps({"raw": fixture, "last_updated": cached_dt.isoformat()})
    )

    error = requests.HTTPError("test fetch failure")
    provider._write_cache_error(error)

    data = json.loads(cache_path.read_text())
    assert data["raw"] is None, "raw data should be wiped by error write"
    assert data["error_type"] == "HTTPError"
