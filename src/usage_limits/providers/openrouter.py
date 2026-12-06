"""OpenRouter free-model daily policy usage from authenticated key metadata."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import TypedDict, cast

import requests

from usage_limits.base import ProviderAccount
from usage_limits.config import get_settings
from usage_limits.table import ModelAvailability, UsageRow


class FreeModelDailyRequests(TypedDict):
    used: int
    limit: int
    remaining: int


class OpenRouterKeyData(TypedDict):
    free_model_daily_requests: FreeModelDailyRequests


class OpenRouterKeyResponse(TypedDict):
    data: OpenRouterKeyData


class OpenRouterRaw(FreeModelDailyRequests):
    reset_at: str


class OpenRouterProvider(ProviderAccount):
    """Track the provider's UTC-day counter, not locally observed requests."""

    slug = "openrouter"
    name = "OpenRouter"
    state_dir = "openrouter_usage"

    def provider_name(self) -> str:
        return "OpenRouter"

    @staticmethod
    def parse_key_response(
        payload: OpenRouterKeyResponse, captured_at: datetime
    ) -> OpenRouterRaw:
        quota = payload["data"]["free_model_daily_requests"]
        used = quota["used"]
        limit = quota["limit"]
        remaining = quota["remaining"]
        if isinstance(used, bool) or not isinstance(used, int):
            raise TypeError(f"Invalid OpenRouter used counter: {used!r}")
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise TypeError(f"Invalid OpenRouter daily limit: {limit!r}")
        if isinstance(remaining, bool) or not isinstance(remaining, int):
            raise TypeError(f"Invalid OpenRouter remaining counter: {remaining!r}")
        if used < 0:
            raise AssertionError(f"Invalid OpenRouter used counter: {used!r}")
        if limit <= 0:
            raise AssertionError(f"Invalid OpenRouter daily limit: {limit!r}")
        if (remaining <= 0) != (used >= limit) or (
            used < limit and remaining != limit - used
        ):
            raise AssertionError(f"Inconsistent OpenRouter daily quota: {quota!r}")
        if captured_at.tzinfo is None:
            raise AssertionError("OpenRouter capture timestamp must be timezone-aware")
        tomorrow = (captured_at.astimezone(UTC) + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return {
            "used": used,
            "limit": limit,
            "remaining": remaining,
            "reset_at": tomorrow.isoformat(),
        }

    def fetch_raw(self) -> OpenRouterRaw:
        key = os.environ["OPENROUTER_API_KEY"]
        before = datetime.now(UTC)
        response = requests.get(
            get_settings().openrouter.key_endpoint,
            headers={"Authorization": f"Bearer {key}"},
            timeout=30,
        )
        response.raise_for_status()
        captured_at = datetime.now(UTC)
        if before.date() != captured_at.date():
            raise AssertionError("Request crossed the UTC reset")
        return self.parse_key_response(
            cast(OpenRouterKeyResponse, response.json()), captured_at
        )

    def to_rows(self, raw: OpenRouterRaw) -> list[UsageRow]:
        used, limit, remaining = raw["used"], raw["limit"], raw["remaining"]
        if limit <= 0 or used < 0:
            raise AssertionError(f"Invalid OpenRouter daily quota: {raw!r}")
        if used == 0:
            pct_used = 0
        elif used >= limit:
            pct_used = 100
        else:
            pct_used = max(1, min(99, round(100 * used / limit)))
        return [
            UsageRow(
                identifier=f"OpenRouter free-model daily policy ({used}/{limit}; {remaining} left)",
                pct_used=pct_used,
                reset_at=datetime.fromisoformat(raw["reset_at"]),
            )
        ]

    def metadata(
        self, raw: OpenRouterRaw, rows: list[UsageRow]
    ) -> dict[str, int | str]:
        return {
            "used": raw["used"],
            "limit": raw["limit"],
            "remaining": raw["remaining"],
            "scope": "free-model daily policy; enforcement exemptions not reported",
        }

    def availability(self, rows: list[UsageRow]) -> list[ModelAvailability]:
        """The policy counter cannot determine account or model availability."""
        return []

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        return False

    def notify_always(self, rows: list[UsageRow]) -> None:
        (daily_row,) = rows
        if daily_row.pct_used == 0:
            self.send_ntfy(
                "OpenRouter Free-Model Daily Policy Reset",
                daily_row.identifier,
                tags="white_check_mark,rocket",
            )

    def _handle_notifications(self, rows: list[UsageRow]) -> None:
        (daily_row,) = rows
        if not daily_row.is_exhausted or daily_row.reset_at is None:
            return
        notif_id = f"openrouter-daily-{int(daily_row.reset_at.timestamp())}"
        if self._notification_scheduled(notif_id):
            print("i  Notification already scheduled")
            return
        success, msg = self._schedule_notification(
            reset_dt=daily_row.reset_at,
            summary=f"UTC daily policy resets where applicable ({daily_row.identifier})",
            notif_id=notif_id,
            title="OpenRouter Free-Model Daily Policy Reset",
        )
        if success:
            print(f"🔔 Notification scheduled for {msg}")
        else:
            print(f"✗ Failed to schedule: {msg}")
