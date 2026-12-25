"""Provider for Google Cloud Code / Antigravity usage metrics.

Reads OAuth refresh tokens from the credential store, then follows the same
quota handshake as agy: ``v1internal:loadCodeAssist`` first, then
``v1internal:retrieveUserQuotaSummary`` with the returned project string.

Why the project-scoped summary request:
An empty ``retrieveUserQuotaSummary`` request returns the stale per-model
"everything available" shape for accounts whose real agy quota is exhausted.
The agy runtime cache for quota summary depends on ``loadCodeAssistResponse``;
passing ``{"project": cloudaicompanionProject}`` returns the enforced quota
pools that match agy's visible limit state.

``fetchAvailableModels`` is still part of agy's startup path, but it is a model
configuration/listing call. It does not by itself provide the enforced quota
summary rendered here.

Response shapes (both are ``groups[].buckets[]``):
  * Pooled plans: one group per model family ("Gemini Models", "Claude and GPT
    models"), each with a ``weekly`` and a ``5h`` bucket carrying a ``window``
    field. Models in a family share the pool.
  * Per-model plans: a single "All Models" group with one bucket per model
    (no ``window`` field; the bucket ``displayName`` is the model label).

Only enabled buckets report applicable measurements.

The OAuth client ID and secret are hardcoded. These are public; the actual
secret is each account's refresh token.
"""

from __future__ import annotations

import json
import platform
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, cast

import requests

from usage_limits.base import ProviderAccount
from usage_limits.table import UsageRow, reported_percent

WINDOW_LABELS: dict[str, str] = {"weekly": "Weekly", "5h": "5h"}
ARCHITECTURE_LABELS = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}
AGY_LOGIN = Path.home() / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"


class AgyToken(TypedDict):
    refresh_token: str


class AgyLogin(TypedDict):
    token: AgyToken
    id_token_email: str


def _agy_login() -> AgyLogin:
    return cast(AgyLogin, json.loads(AGY_LOGIN.read_text()))


class QuotaBucket(TypedDict, total=False):
    bucketId: str
    displayName: str
    window: str
    resetTime: str
    description: str
    disabled: bool
    remainingFraction: float


class QuotaGroup(TypedDict, total=False):
    buckets: list[QuotaBucket]
    displayName: str
    description: str


class AntigravityRaw(TypedDict):
    groups: list[QuotaGroup]


class LoadCodeAssistResponse(TypedDict):
    cloudaicompanionProject: str


class LoadCodeAssistMetadata(TypedDict):
    ideType: str
    platform: str
    pluginType: str


class LoadCodeAssistRequest(TypedDict):
    metadata: LoadCodeAssistMetadata


class RetrieveUserQuotaSummaryRequest(TypedDict):
    project: str


class AntigravityAccount(ProviderAccount[AntigravityRaw]):
    """Antigravity usage checker for a single account.

    One instance per credential email. Use ``resolve_accounts()`` to
    discover all accounts from the credential store
    (``accounts.json`` + ``accounts/<uuid>.json``).
    """

    slug = "antigravity"
    name = "Antigravity"
    state_dir = "antigravity_usage"
    ntfy_topic = "usage-updates"
    ntfy_server = "http://localhost"

    def __init__(self, account_id: str) -> None:
        super().__init__(account_id=account_id)

    def provider_name(self) -> str:
        return "Antigravity"

    def _get_access_token(self) -> str:
        """Get a fresh access token for ``self.account_id``."""
        from usage_limits.auth.oauth import LocalhostBrowserFlow
        from usage_limits.auth.store import CredentialStore
        from usage_limits.config import settings as _cfg

        cfg = _cfg.antigravity
        flow = LocalhostBrowserFlow(
            client_id=cfg.client_id,
            client_secret=cfg.client_secret,
            scopes=[],
            auth_url="",
            token_url=cfg.oauth_token_endpoint,
            use_pkce=False,
        )

        store = CredentialStore()
        if self.account_id not in store.list_accounts("antigravity"):
            return flow.refresh(_agy_login()["token"]["refresh_token"])["access_token"]

        cred = store.get("antigravity", self.account_id)
        refresh_token = cred.get("refresh_token")
        if not refresh_token:
            raise RuntimeError(f"No refresh token for account {self.account_id}")

        result = flow.refresh(refresh_token)
        cred["access_token"] = result["access_token"]
        if result["expires_at"]:
            cred["expires_at"] = result["expires_at"]
        if result["new_refresh_token"] is not None:
            cred["refresh_token"] = result["new_refresh_token"]
        store.save("antigravity", self.account_id, cred)

        return result["access_token"]

    def _base_url(self) -> str:
        """Cloud Code host to query. Overridable by subclasses (e.g. the secret pool)."""
        from usage_limits.config import settings as _cfg

        return _cfg.antigravity.cloudcode_base_url

    def _request_headers(self) -> dict[str, str]:
        token = self._get_access_token()
        architecture = ARCHITECTURE_LABELS[platform.machine().lower()]
        user_agent = (
            "antigravity/cli/1.5.14 "
            f"(aidev_client; os_type={sys.platform}; arch={architecture}; "
            "cl=1004422050; auth_method=consumer)"
        )
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": user_agent,
        }

    @staticmethod
    def _load_code_assist_request() -> LoadCodeAssistRequest:
        return {
            "metadata": {
                "ideType": "ANTIGRAVITY",
                "platform": "PLATFORM_UNSPECIFIED",
                "pluginType": "GEMINI",
            }
        }

    def _load_code_assist(self, headers: dict[str, str]) -> LoadCodeAssistResponse:
        load_resp = requests.post(
            f"{self._base_url()}/v1internal:loadCodeAssist",
            headers=headers,
            json=self._load_code_assist_request(),
        )
        load_resp.raise_for_status()
        return cast(LoadCodeAssistResponse, load_resp.json())

    def _retrieve_user_quota_summary(
        self,
        headers: dict[str, str],
        summary_request: RetrieveUserQuotaSummaryRequest,
    ) -> AntigravityRaw:
        resp = requests.post(
            f"{self._base_url()}/v1internal:retrieveUserQuotaSummary",
            headers=headers,
            json=summary_request,
        )
        resp.raise_for_status()
        return cast(AntigravityRaw, resp.json())

    def fetch_raw(self) -> AntigravityRaw:
        headers = self._request_headers()
        load_raw = self._load_code_assist(headers)
        summary_request = self._quota_summary_request(load_raw)
        return self._retrieve_user_quota_summary(headers, summary_request)

    @staticmethod
    def _quota_summary_request(
        load_raw: LoadCodeAssistResponse,
    ) -> RetrieveUserQuotaSummaryRequest:
        return {"project": load_raw["cloudaicompanionProject"]}

    @staticmethod
    def _model_sort_key(identifier: str) -> tuple[int, str]:
        """Sort key: Gemini families first, then Claude/GPT, then anything else."""
        label = identifier.lower()
        if "gemini" in label:
            return 0, label
        if "claude" in label or "gpt" in label:
            return 1, label
        return 2, label

    @staticmethod
    def _parse_reset(reset_time: str | None) -> datetime | None:
        if not reset_time:
            return None
        return datetime.fromisoformat(reset_time.replace("Z", "+00:00")).astimezone(UTC)

    def to_rows(self, raw: AntigravityRaw) -> list[UsageRow]:
        rows: list[UsageRow] = []

        for group in raw["groups"]:
            buckets = group["buckets"]
            group_name = group["displayName"]
            for bucket in buckets:
                if bucket.get("disabled"):
                    continue
                remaining = bucket["remainingFraction"]
                pct_used = (1.0 - remaining) * 100.0
                reset_at = self._parse_reset(bucket.get("resetTime"))

                window = bucket.get("window")
                if window:
                    identifier = f"{group_name} ({WINDOW_LABELS.get(window, window)})"
                else:
                    identifier = bucket["displayName"]

                rows.append(
                    UsageRow(
                        identifier=identifier,
                        pct_used=reported_percent(pct_used),
                        model=group_name if window else identifier,
                        reset_at=reset_at,
                    )
                )

        rows.sort(key=lambda r: self._model_sort_key(r.identifier))
        return rows

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        return False

    def notify_always(self, rows: list[UsageRow]) -> None:
        if rows and all(row.pct_used < 1.0 for row in rows):
            self.send_ntfy(
                f"{self.name} quota",
                "All reported windows show 0% usage.",
                tags="white_check_mark,rocket",
            )

    @classmethod
    def resolve_accounts(cls) -> Sequence[AntigravityAccount]:
        """Return one ``AntigravityAccount`` per credential email.

        Reads from the CredentialStore, else from the agy login of this host.
        """
        from usage_limits.auth.store import CredentialStore

        store = CredentialStore()
        accounts = store.list_accounts("antigravity")
        if not accounts and AGY_LOGIN.is_file():
            return [cls(_agy_login()["id_token_email"])]
        return [cls(acct) for acct in accounts]
