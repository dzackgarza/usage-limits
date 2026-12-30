"""GitHub Copilot usage limits provider."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from math import isfinite
from typing import TypedDict, cast

import requests

from usage_limits.base import ProviderAccount
from usage_limits.table import UsageRow, reported_percent


class CopilotQuotaSnapshot(TypedDict):
    overage_count: int
    overage_permitted: bool
    percent_remaining: float
    quota_id: str
    quota_remaining: float
    unlimited: bool
    timestamp_utc: str
    has_quota: bool
    quota_reset_at: int
    token_based_billing: bool
    remaining: int
    entitlement: float


class CopilotEndpoints(TypedDict):
    api: str
    origin_tracker: str
    proxy: str
    telemetry: str


class CopilotUserResponse(TypedDict):
    login: str
    copilot_plan: str
    access_type_sku: str
    quota_reset_date: str
    quota_reset_date_utc: str
    quota_snapshots: dict[str, CopilotQuotaSnapshot]
    endpoints: CopilotEndpoints


class CopilotProvider(ProviderAccount[CopilotUserResponse]):
    """GitHub Copilot monthly included AI credits or legacy premium requests."""

    slug = "copilot"
    name = "GitHub Copilot"
    state_dir = "copilot_usage"

    def provider_name(self) -> str:
        return "GitHub Copilot"

    def get_token(self) -> str:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        result.check_returncode()
        return result.stdout.strip()

    def fetch_raw(self) -> CopilotUserResponse:
        from usage_limits.config import settings as _cfg

        token = self.get_token()
        resp = requests.get(
            _cfg.copilot.api_url,
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/json",
                "Editor-Version": _cfg.copilot.editor_version,
                "Editor-Plugin-Version": _cfg.copilot.editor_plugin_version,
            },
            timeout=30,
        )
        resp.raise_for_status()
        return cast(CopilotUserResponse, resp.json())

    def to_rows(self, raw: CopilotUserResponse) -> list[UsageRow]:
        snapshots = raw["quota_snapshots"]
        premium = snapshots["premium_interactions"]

        if (
            premium["unlimited"]
            or not isfinite(premium["entitlement"])
            or premium["entitlement"] <= 0
        ):
            raise ValueError("Copilot does not report a finite monthly allowance")
        unit = "AI credits" if premium["token_based_billing"] else "premium requests"
        pct_used = reported_percent(100.0 - premium["percent_remaining"])
        quota_reset_dt = datetime.fromisoformat(raw["quota_reset_date_utc"])
        if quota_reset_dt.utcoffset() is None:
            raise ValueError("Copilot quota reset timestamp must be timezone-aware")
        quota_reset_dt = quota_reset_dt.astimezone(UTC)

        return [
            UsageRow(
                identifier=f"Copilot {unit} (monthly)",
                pct_used=pct_used,
                reset_at=quota_reset_dt,
            )
        ]
