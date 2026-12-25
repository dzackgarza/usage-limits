from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from usage_limits.auth.store import CredentialStore
from usage_limits.registry import collect_all


@pytest.mark.live
def test_codex_collects_from_codex_cli_login_without_app_login() -> None:
    assert CredentialStore().list_accounts("codex") == []
    auth = Path.home() / ".codex" / "auth.json"
    assert auth.is_file()

    collection = collect_all(providers=["codex"])

    [snapshot] = collection.providers
    assert snapshot.status == "ok", snapshot.errors
    identifiers = {row.identifier for row in snapshot.rows}
    assert identifiers & {"Codex (5h)", "Codex (7d)"}
    id_token = json.loads(auth.read_text())["tokens"]["id_token"]
    payload = id_token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert snapshot.account == claims["email"]


@pytest.mark.live
def test_claude_collects_from_claude_code_login_without_app_login() -> None:
    assert CredentialStore().list_accounts("claude") == []
    assert (Path.home() / ".claude" / ".credentials.json").is_file()

    collection = collect_all(providers=["claude"])

    [snapshot] = collection.providers
    assert snapshot.status == "ok", snapshot.errors
    assert snapshot.rows


@pytest.mark.live
def test_antigravity_collects_from_agy_login_without_app_login() -> None:
    assert CredentialStore().list_accounts("antigravity") == []
    login_file = Path.home() / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"
    login_before = login_file.read_text()

    collection = collect_all(providers=["antigravity"])

    [snapshot] = collection.providers
    assert snapshot.status == "ok", snapshot.errors
    assert snapshot.rows
    assert snapshot.account == json.loads(login_before)["id_token_email"]
    assert login_file.read_text() == login_before
