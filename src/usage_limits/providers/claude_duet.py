"""Claude Duet promotional credit usage provider."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TypedDict, cast

from curl_cffi import requests as browser_requests
from pydantic import JsonValue

from usage_limits.auth.session import configure_session_bus
from usage_limits.base import ProviderAccount
from usage_limits.config import settings
from usage_limits.table import ModelAvailability, UsageRow, measured_percent

DUET_COOKIE_DOMAIN = "claude.ai"


class DuetOrganization(TypedDict):
    uuid: str
    name: str
    capabilities: list[str]


class DuetOrganizationRef(TypedDict):
    uuid: str
    name: str


class MapleSundial(TypedDict):
    utilization: float
    resets_at: str | None
    limit_dollars: float | int
    used_dollars: float | int
    remaining_dollars: float | int
    locked_reason: str | None
    state: str
    available_again_at: str | None
    ends_at: str | None
    started: bool
    total_used_dollars: float | int | None
    total_limit_dollars: float | int | None
    daily_limit_dollars: float | int | None
    daily_remaining_dollars: float | int | None
    daily_resets_at: str | None
    terms_url: str | None


class ClaudeWebUsagePayload(TypedDict):
    maple_sundial: MapleSundial | None


class ClaudeDuetRaw(TypedDict):
    organization: DuetOrganizationRef
    maple_sundial: MapleSundial


def _dollars(amount: float | int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):.2f}"


def _parse_dt(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC)


class ClaudeDuetProvider(ProviderAccount[ClaudeDuetRaw]):
    """Claude Duet promotional credit usage via the claude.ai web session."""

    slug = "claude-duet"
    name = "Claude Duet"
    state_dir = "claude_duet_usage"
    cache_ttl_seconds = 300

    def provider_name(self) -> str:
        return self.name

    def _cookies(self) -> dict[str, str]:
        from browser_cookie3 import chromium

        configure_session_bus()
        cookies: dict[str, str] = {}
        for cookie in chromium(domain_name=DUET_COOKIE_DOMAIN):
            assert cookie.value is not None
            cookies[cookie.name] = cookie.value
        assert "sessionKey" in cookies, (
            "No claude.ai sessionKey cookie found in Chromium"
        )
        return cookies

    def fetch_raw(self) -> ClaudeDuetRaw:
        cookies = self._cookies()
        base_url = settings.claude_duet.base_url.rstrip("/")
        with browser_requests.Session(impersonate="chrome") as session:
            orgs_resp = session.get(
                f"{base_url}/api/organizations",
                cookies=cookies,
                timeout=30,
            )
            orgs_resp.raise_for_status()
            organizations = cast(list[DuetOrganization], orgs_resp.json())
            (org,) = [o for o in organizations if "chat" in o["capabilities"]]

            usage_resp = session.get(
                f"{base_url}/api/organizations/{org['uuid']}/usage",
                cookies=cookies,
                timeout=30,
            )
            usage_resp.raise_for_status()
            payload = cast(ClaudeWebUsagePayload, usage_resp.json())

        maple = payload["maple_sundial"]
        assert maple is not None, (
            "Claude Duet promotional credit (maple_sundial) is not present on this account"
        )
        return {
            "organization": {"uuid": org["uuid"], "name": org["name"]},
            "maple_sundial": maple,
        }

    def to_rows(self, raw: ClaudeDuetRaw) -> list[UsageRow]:
        maple = raw["maple_sundial"]
        limit = float(maple["limit_dollars"])
        used = float(maple["used_dollars"])
        remaining = float(maple["remaining_dollars"])

        rows = [
            UsageRow(
                identifier=(
                    f"Claude Duet (Weekly): {_dollars(remaining)} of "
                    f"{_dollars(limit)} left"
                ),
                pct_used=measured_percent(used, limit),
                reset_at=_parse_dt(maple["resets_at"]),
            )
        ]

        daily_limit = maple["daily_limit_dollars"]
        if daily_limit is not None and daily_limit > 0:
            daily_remaining = maple["daily_remaining_dollars"]
            assert daily_remaining is not None
            daily_used = max(0.0, float(daily_limit) - float(daily_remaining))
            rows.append(
                UsageRow(
                    identifier=(
                        f"Claude Duet (Daily): {_dollars(daily_remaining)} of "
                        f"{_dollars(daily_limit)} left"
                    ),
                    pct_used=measured_percent(daily_used, float(daily_limit)),
                    reset_at=_parse_dt(maple["daily_resets_at"]),
                )
            )

        total_limit = maple["total_limit_dollars"]
        if total_limit is not None and total_limit > 0:
            total_used = maple["total_used_dollars"]
            assert total_used is not None
            total_remaining = max(0.0, float(total_limit) - float(total_used))
            rows.append(
                UsageRow(
                    identifier=(
                        f"Claude Duet (Promo Total): {_dollars(total_remaining)} of "
                        f"{_dollars(total_limit)} left"
                    ),
                    pct_used=measured_percent(float(total_used), float(total_limit)),
                    reset_at=_parse_dt(maple["ends_at"]),
                )
            )

        return rows

    def availability(
        self, raw: ClaudeDuetRaw, rows: list[UsageRow]
    ) -> list[ModelAvailability]:
        maple = raw["maple_sundial"]
        available_now = (
            maple["state"] == "available"
            and float(maple["remaining_dollars"]) > 0
            and maple["locked_reason"] is None
        )
        available_when = (
            None
            if available_now
            else (
                _parse_dt(maple["available_again_at"]) or _parse_dt(maple["resets_at"])
            )
        )
        return [
            ModelAvailability(
                name=self.provider_name(),
                available_now=available_now,
                available_when=available_when,
            )
        ]

    def metadata(
        self, raw: ClaudeDuetRaw, rows: list[UsageRow]
    ) -> dict[str, JsonValue]:
        maple = raw["maple_sundial"]
        return {
            "organization_uuid": raw["organization"]["uuid"],
            "organization_name": raw["organization"]["name"],
            "currency": "USD",
            "balance": float(maple["remaining_dollars"]),
            "used_dollars": float(maple["used_dollars"]),
            "limit_dollars": float(maple["limit_dollars"]),
            "remaining_dollars": float(maple["remaining_dollars"]),
            "total_used_dollars": (
                None
                if maple["total_used_dollars"] is None
                else float(maple["total_used_dollars"])
            ),
            "total_limit_dollars": (
                None
                if maple["total_limit_dollars"] is None
                else float(maple["total_limit_dollars"])
            ),
            "state": maple["state"],
            "locked_reason": maple["locked_reason"],
            "ends_at": maple["ends_at"],
            "terms_url": maple["terms_url"],
        }

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        return False

    def notify_always(self, rows: list[UsageRow]) -> None:
        pass
