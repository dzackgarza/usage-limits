"""Claude Console prepaid credit balance provider."""

from __future__ import annotations

from datetime import datetime
from typing import TypedDict, cast

import requests
from pydantic import JsonValue

from usage_limits.base import ProviderAccount
from usage_limits.table import ModelAvailability, UsageRow, measured_percent

CONSOLE_COOKIE_DOMAIN = "platform.claude.com"
CONSOLE_ORGANIZATIONS_URL = "https://platform.claude.com/api/organizations"
CONSOLE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
    "Accept": "application/json",
}


class ConsoleOrganization(TypedDict):
    uuid: str
    name: str
    capabilities: list[str]


class ConsoleOrganizationRef(TypedDict):
    uuid: str
    name: str


class ConsoleCreditAmount(TypedDict):
    amount_minor: int
    exponent: int


class ConsoleBalance(TypedDict):
    credits: ConsoleCreditAmount


class ConsoleGrant(TypedDict):
    name: str
    granted_amount_minor_units: int
    remaining_amount_minor_units: int
    expires_at: str | None


class ConsoleCredits(TypedDict):
    amount: int
    currency: str
    balance: ConsoleBalance
    promo_tranches: list[ConsoleGrant]
    tranches: list[ConsoleGrant]


class ClaudeConsoleRaw(TypedDict):
    organization: ConsoleOrganizationRef
    credits: ConsoleCredits


def _money(minor: int, exponent: int) -> str:
    sign = "-" if minor < 0 else ""
    return f"{sign}${abs(minor) / 10**exponent:.{exponent}f}"


def _grants(credits: ConsoleCredits) -> list[ConsoleGrant]:
    return credits["promo_tranches"] + credits["tranches"]


def _pct_used(granted: int, remaining: int) -> int:
    return measured_percent(granted - remaining, granted)


class ClaudeConsoleProvider(ProviderAccount[ClaudeConsoleRaw]):
    """Claude Console prepaid API credit balance via the platform.claude.com session."""

    slug = "claude-console"
    name = "Claude Console"
    state_dir = "claude_console_usage"

    def provider_name(self) -> str:
        return self.name

    def _cookies(self) -> dict[str, str]:
        from browser_cookie3 import chromium

        cookies: dict[str, str] = {}
        for cookie in chromium(domain_name=CONSOLE_COOKIE_DOMAIN):
            assert cookie.value is not None
            cookies[cookie.name] = cookie.value
        return cookies

    def fetch_raw(self) -> ClaudeConsoleRaw:
        cookies = self._cookies()
        response = requests.get(
            CONSOLE_ORGANIZATIONS_URL,
            cookies=cookies,
            headers=CONSOLE_HEADERS,
            timeout=30,
        )
        response.raise_for_status()
        organizations = cast(list[ConsoleOrganization], response.json())
        (org,) = [o for o in organizations if "api" in o["capabilities"]]
        credits = requests.get(
            f"{CONSOLE_ORGANIZATIONS_URL}/{org['uuid']}/prepaid/credits",
            cookies=cookies,
            headers=CONSOLE_HEADERS,
            timeout=30,
        )
        credits.raise_for_status()
        return {
            "organization": {"uuid": org["uuid"], "name": org["name"]},
            "credits": cast(ConsoleCredits, credits.json()),
        }

    def to_rows(self, raw: ClaudeConsoleRaw) -> list[UsageRow]:
        credits = raw["credits"]
        assert credits["currency"] == "USD"
        exponent = credits["balance"]["credits"]["exponent"]
        amount = credits["amount"]
        grants = _grants(credits)
        if not grants:
            return []
        total_pct = _pct_used(
            sum(g["granted_amount_minor_units"] for g in grants),
            sum(g["remaining_amount_minor_units"] for g in grants),
        )
        rows = [
            UsageRow(
                identifier=(
                    f"Claude Console credits: {_money(amount, exponent)} left"
                ),
                pct_used=total_pct,
                reset_at=None,
            )
        ]
        for grant in grants:
            granted = grant["granted_amount_minor_units"]
            remaining = grant["remaining_amount_minor_units"]
            identifier = (
                f"Claude Console {grant['name']}: "
                f"{_money(remaining, exponent)} of "
                f"{_money(granted, exponent)} left"
            )
            expires_at = grant["expires_at"]
            if expires_at is not None:
                expiry = datetime.fromisoformat(expires_at).date().isoformat()
                identifier = f"{identifier}, expires {expiry}"
            rows.append(
                UsageRow(
                    identifier=identifier,
                    pct_used=_pct_used(granted, remaining),
                    reset_at=None,
                )
            )
        return rows

    def availability(
        self, raw: ClaudeConsoleRaw, rows: list[UsageRow]
    ) -> list[ModelAvailability]:
        return [
            ModelAvailability(
                name=self.provider_name(),
                available_now=raw["credits"]["amount"] > 0,
                available_when=None,
            )
        ]

    def metadata(
        self, raw: ClaudeConsoleRaw, rows: list[UsageRow]
    ) -> dict[str, JsonValue]:
        credits = raw["credits"]
        scale = 10 ** credits["balance"]["credits"]["exponent"]
        grants: list[JsonValue] = [
            {
                "name": grant["name"],
                "granted": grant["granted_amount_minor_units"] / scale,
                "remaining": grant["remaining_amount_minor_units"] / scale,
                "expires_at": grant["expires_at"],
            }
            for grant in _grants(credits)
        ]
        return {
            "organization_uuid": raw["organization"]["uuid"],
            "organization_name": raw["organization"]["name"],
            "currency": credits["currency"],
            "balance": credits["amount"] / scale,
            "grants": grants,
        }

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        return False

    def notify_always(self, rows: list[UsageRow]) -> None:
        pass
