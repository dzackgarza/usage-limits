"""Claude Code usage limits provider."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, cast

import requests

from usage_limits import measurements
from usage_limits.base import ProviderAccount
from usage_limits.auth.claude import claude_oauth_flow
from usage_limits.auth.store import CredentialStore, StoredCredential
from usage_limits.config import settings
from usage_limits.contracts import SavedResets
from usage_limits.table import UsageRow


CLAUDE_USAGE_USER_AGENT = "claude-cli/2.1.318 (external, cli)"


class ClaudeLimitScope(TypedDict):
    model: dict[str, str | None]
    surface: str | None


class ClaudeLimitEntry(TypedDict):
    kind: str
    group: str
    percent: int
    severity: str
    resets_at: str | None
    scope: ClaudeLimitScope | None
    is_active: bool


class ClaudeSpendLimitWindow(TypedDict):
    utilization: float
    resets_at: str | None
    limit_dollars: float | int | None
    used_dollars: float | int | None
    remaining_dollars: float | int | None
    locked_reason: str | None


class ClaudeResetGrant(TypedDict):
    resets_left: int
    starts_at: str
    ends_at: str
    paused: bool
    usable_now: bool


class ClaudeResetInventory(TypedDict):
    eligible: bool
    ineligible_reason: str | None
    grants: list[ClaudeResetGrant]


class ClaudeUsageResponse(TypedDict):
    limits: list[ClaudeLimitEntry]
    iguana_necktie: ClaudeSpendLimitWindow | None
    cedar_ember: ClaudeResetInventory | None


class ClaudeProvider(ProviderAccount[ClaudeUsageResponse]):
    """Claude Code usage checker via OAuth-gated limits API."""

    slug = "claude"
    name = "Claude Code"
    state_dir = "claude_usage"
    cache_ttl_seconds = 300
    cache_retry_after = True

    def __init__(self) -> None:
        super().__init__()
        self.store = CredentialStore()
        self.cli_credentials = Path.home() / ".claude" / ".credentials.json"

    def provider_name(self) -> str:
        return "Claude"

    def get_credentials(self) -> StoredCredential:
        return self.store.get("claude", self.account_id)

    def _get_claude_bin(self) -> str:
        """Find the claude executable."""
        return shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")

    def _initialize_cli(self) -> None:
        """Let Claude Code refresh its own login without submitting a prompt."""
        initialize = {
            "type": "control_request",
            "request_id": "usage-login",
            "request": {"subtype": "initialize"},
        }
        with tempfile.TemporaryDirectory() as cwd:
            subprocess.run(
                [
                    self._get_claude_bin(), "--safe-mode", "--tools", "",
                    "--no-session-persistence", "--verbose",
                    "--input-format", "stream-json", "--output-format", "stream-json", "-p",
                ],
                cwd=cwd,
                env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.cli_credentials.parent)},
                input=json.dumps(initialize) + "\n",
                text=True,
                capture_output=True,
                check=True,
                timeout=30,
            )

    def _cli_access_token(self) -> str:
        login = json.loads(self.cli_credentials.read_text())["claudeAiOauth"]
        if "expiresAt" in login and login["expiresAt"] <= time.time() * 1000:
            if not login.get("refreshToken"):
                raise PermissionError("Claude Code login expired. Sign in with claude auth login.")
            self._initialize_cli()
            login = json.loads(self.cli_credentials.read_text())["claudeAiOauth"]
            if login["expiresAt"] <= time.time() * 1000:
                raise PermissionError("Claude Code could not refresh its expired login.")
        return login["accessToken"]

    def _refresh(self, old_token: str) -> str:
        with self.store.lock("claude", self.account_id):
            credential = self.get_credentials()
            if credential["access_token"] != old_token:
                return credential["access_token"]
            refresh_token = credential["refresh_token"]
            assert refresh_token is not None
            result = claude_oauth_flow().refresh(refresh_token)
            credential["access_token"] = result["access_token"]
            credential["expires_at"] = result["expires_at"]
            if result["new_refresh_token"] is not None:
                credential["refresh_token"] = result["new_refresh_token"]
            self.store.save("claude", self.account_id, credential)
            return credential["access_token"]

    def _fetch_with_cache(self, *, force: bool = False) -> tuple[ClaudeUsageResponse, datetime]:
        """Serialize the board and phone collectors through the same account cache."""
        with self._get_cache_path().with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return super()._fetch_with_cache(force=force)

    def fetch_raw(self) -> ClaudeUsageResponse:
        def _call(access_token: str) -> requests.Response:
            return requests.get(
                settings.claude.api_url,
                params={"cedar_ember": "1"},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "anthropic-beta": settings.claude.beta_header,
                    "User-Agent": CLAUDE_USAGE_USER_AGENT,
                },
                timeout=30,
            )

        if not self.store.has_credential("claude", self.account_id):
            resp = _call(self._cli_access_token())
            resp.raise_for_status()
            return cast(ClaudeUsageResponse, resp.json())

        creds = self.get_credentials()
        access_token = creds["access_token"]
        expires_at = creds["expires_at"]
        assert expires_at is not None
        if datetime.fromisoformat(expires_at) <= datetime.now(UTC):
            access_token = self._refresh(access_token)
        resp = _call(access_token)
        if resp.status_code == 401:
            resp = _call(self._refresh(access_token))
        resp.raise_for_status()
        return cast(ClaudeUsageResponse, resp.json())

    def saved_resets(self, raw: ClaudeUsageResponse, *, at: datetime) -> SavedResets:
        return measurements.saved_resets(raw, at=at)

    def to_rows(self, raw: ClaudeUsageResponse) -> list[UsageRow]:
        return measurements.to_rows(raw)

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        if any(r.is_exhausted for r in rows):
            return False
        return any(r.pct_used == 0 and r.reset_at is None for r in rows)

    def notify_always(self, rows: list[UsageRow]) -> None:
        if self.should_anchor(rows):
            self.send_ntfy(
                "Claude quota",
                "A Claude window reports 0% usage.",
                tags="white_check_mark,rocket",
            )

    def anchor_command(self) -> list[str]:
        claude_bin = self._get_claude_bin()
        return [
            claude_bin,
            "--safe-mode",
            "--tools",
            "",
            "--no-session-persistence",
            "--system-prompt",
            "You are a minimal token refresher. Reply only with 'ok'.",
            "-p",
            "ok",
        ]
