"""CLI tests for usage_limits."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from usage_limits.config import settings
from usage_limits.contracts import RegisteredProvider, UsageCollection
from usage_limits.providers.claude import ClaudeProvider
from usage_limits.providers.codex import CodexProvider
from usage_limits.registry import get_provider_class


@pytest.mark.live
def test_cli_runs_full_collection_pipeline(
    record_testsuite_property: Callable[[str, str], None],
) -> None:
    """Collect every default-active provider account through the real CLI."""
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "--json"],
        capture_output=True,
        check=True,
        text=True,
    )
    collection = UsageCollection.model_validate_json(result.stdout)
    record_testsuite_property("collection", result.stdout)
    inventory = subprocess.run(
        [sys.executable, "-m", "usage_limits", "providers", "list", "--json"],
        capture_output=True,
        check=True,
        text=True,
    )
    entries = TypeAdapter(list[RegisteredProvider]).validate_json(inventory.stdout)
    readers = {get_provider_class(entry.provider) for entry in entries if entry.active}
    expected = Counter(
        (account.slug, account.account_id)
        for reader in readers
        for account in reader.resolve_accounts()
    )
    observed = Counter(
        (snapshot.provider, snapshot.account) for snapshot in collection.providers
    )
    assert observed == expected

    for snapshot in collection.providers:
        if snapshot.status == "ok":
            assert snapshot.errors == [], snapshot
            continue
        assert snapshot.rows == [], snapshot
        assert snapshot.availability == [], snapshot
        (error,) = snapshot.errors

    for snapshot in collection.providers:
        if snapshot.provider == "claude" and snapshot.saved_resets is not None:
            reader = ClaudeProvider()
            expected_resets = reader.saved_resets(
                reader.fetch_raw(), at=collection.captured_at
            )
            assert snapshot.saved_resets == expected_resets
        if snapshot.provider == "codex" and snapshot.saved_resets is not None:
            assert snapshot.account is not None
            reader = CodexProvider(account_id=snapshot.account)
            expected_resets = reader.saved_resets(
                reader.fetch_raw(), at=collection.captured_at
            )
            assert snapshot.saved_resets == expected_resets


@pytest.mark.live
def test_cli_selects_inactive_opencode_zen() -> None:
    """Collect an explicitly selected inactive provider through the real CLI."""
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "--provider", "opencode-zen", "--json"],
        capture_output=True,
        check=True,
        text=True,
    )
    (snapshot,) = UsageCollection.model_validate_json(result.stdout).providers
    assert snapshot.provider == "opencode-zen"
    assert snapshot.status == "ok", snapshot.errors
    assert snapshot.errors == []
    assert snapshot.rows == []
    (probe,) = snapshot.availability
    assert probe.name == settings.opencode.zen_probe_model
    assert probe.available_when is None


@pytest.mark.live
def test_cli_preserves_mixed_collection_outcomes(
    tmp_path: Path, record_testsuite_property: Callable[[str, str], None]
) -> None:
    """Keep a real successful observation beside another provider's real failure."""
    reader = ClaudeProvider()
    raw = reader.fetch_raw()
    cache = tmp_path / ".local/state/claude_usage/default/_fetch_cache.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(
        json.dumps({"raw": raw, "last_updated": datetime.now(UTC).isoformat()})
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "usage_limits",
            "--provider",
            "claude",
            "--provider",
            "freebuff",
            "--json",
        ],
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        check=True,
        text=True,
    )
    collection = UsageCollection.model_validate_json(result.stdout)
    record_testsuite_property("mixed_collection", result.stdout)
    snapshots = {snapshot.provider: snapshot for snapshot in collection.providers}
    assert set(snapshots) == {"claude", "freebuff"}

    succeeded = snapshots["claude"]
    assert succeeded.status == "ok"
    assert succeeded.errors == []
    assert succeeded.rows == reader.to_rows(raw)
    assert succeeded.saved_resets == reader.saved_resets(raw, at=collection.captured_at)

    failed = snapshots["freebuff"]
    assert failed.status == "error"
    assert failed.rows == []
    assert failed.availability == []
    (error,) = failed.errors
    assert error.type == "filenotfounderror"
    credential_path = tmp_path / settings.paths.freebuff_credentials.removeprefix("~/")
    assert str(credential_path) in error.message


def test_opencode_zen_uses_configured_endpoint(tmp_path: Path) -> None:
    """An invalid configured scheme must fail through the real HTTP client."""
    config = tmp_path / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text('[opencode]\nzen_api_base = "file:///unusable"\n')
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "--provider", "opencode-zen", "--json"],
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        check=True,
        text=True,
    )
    (snapshot,) = json.loads(result.stdout)["providers"]
    assert snapshot["status"] == "error"
    assert snapshot["rows"] == []
    (error,) = snapshot["errors"]
    assert error["type"] == "invalidschema"
    assert "file:///unusable/chat/completions" in error["message"]


def test_module_cli_lists_registered_providers_as_json() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "usage_limits", "providers", "list", "--json"],
        capture_output=True,
        check=True,
        text=True,
    )
    payload = json.loads(result.stdout)

    assert [entry["provider"] for entry in payload[:3]] == [
        "agy-secret-pool",
        "antigravity",
        "claude",
    ]
    assert payload[0]["display_name"] == "Agy Secret Pool"
    assert payload[0]["active"] is False
    assert "gemini-cli" not in {entry["provider"] for entry in payload}


def test_cli_fetch_failure_replaces_stale_cache_and_is_retried(tmp_path: Path) -> None:
    """An expired snapshot and a fresh error entry both require a real fetch."""
    env = {**os.environ, "HOME": str(tmp_path)}
    cache = tmp_path / ".local/state/claude_usage/default/_fetch_cache.json"
    cache.parent.mkdir(parents=True)
    raw = json.loads(
        (Path(__file__).parent / "fixtures/claude_response.json").read_text()
    )
    stale_at = datetime.now(UTC) - timedelta(minutes=10)
    cache.write_text(json.dumps({"raw": raw, "last_updated": stale_at.isoformat()}))

    command = [sys.executable, "-m", "usage_limits", "--provider", "claude", "--json"]
    first = subprocess.run(command, env=env, capture_output=True, check=True, text=True)
    (snapshot,) = json.loads(first.stdout)["providers"]
    assert snapshot["status"] == "error"
    assert snapshot["rows"] == []
    (error,) = snapshot["errors"]
    assert error["type"] == "filenotfounderror"
    entry = json.loads(cache.read_text())
    assert entry["raw"] is None
    assert entry["error_type"] == "FileNotFoundError"
    assert entry["error_message"] == error["message"]
    first_error_at = datetime.fromisoformat(entry["last_updated"])
    assert stale_at < first_error_at

    credential = tmp_path / ".config/usage-limits/credentials/claude/default.json"
    credential.parent.mkdir(parents=True)
    credential.write_text("{")
    assert datetime.now(UTC) - first_error_at < timedelta(minutes=5)

    second = subprocess.run(
        command, env=env, capture_output=True, check=True, text=True
    )
    (snapshot,) = json.loads(second.stdout)["providers"]
    assert snapshot["status"] == "error"
    assert snapshot["rows"] == []
    (error,) = snapshot["errors"]
    assert error["type"] == "jsondecodeerror"
    entry = json.loads(cache.read_text())
    assert entry["raw"] is None
    assert entry["error_type"] == "JSONDecodeError"
    assert entry["error_message"] == error["message"]
    assert first_error_at < datetime.fromisoformat(entry["last_updated"])
