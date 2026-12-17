from __future__ import annotations

from pathlib import Path

import pytest

from usage_limits.auth.store import CredentialStore
from usage_limits.registry import collect_all


@pytest.mark.live
def test_codex_collects_from_codex_cli_login_without_app_login() -> None:
    assert CredentialStore().list_accounts("codex") == []
    assert (Path.home() / ".codex" / "auth.json").is_file()

    collection = collect_all(providers=["codex"])

    [snapshot] = collection.providers
    assert snapshot.status == "ok", snapshot.errors
    identifiers = {row.identifier for row in snapshot.rows}
    assert identifiers & {"Codex (5h)", "Codex (7d)"}


@pytest.mark.live
def test_claude_collects_from_claude_code_login_without_app_login() -> None:
    assert CredentialStore().list_accounts("claude") == []
    assert (Path.home() / ".claude" / ".credentials.json").is_file()

    collection = collect_all(providers=["claude"])

    [snapshot] = collection.providers
    assert snapshot.status == "ok", snapshot.errors
    assert snapshot.rows
