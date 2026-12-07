"""Ollama usage limits provider."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from math import isfinite
from typing import TypedDict, cast

import requests
from bs4 import BeautifulSoup

from usage_limits.base import ProviderAccount
from usage_limits.table import UsageRow


class OllamaHtml(TypedDict):
    html: str


class BalancePeriod(TypedDict):
    until: str


class MonthlyCredits(TypedDict):
    balance_usd: float | str
    allowance_usd: float | str
    period: BalancePeriod


class LegacyWindow(TypedDict):
    remaining_percent: float
    resets_at: str


class LegacyLimits(TypedDict):
    session: LegacyWindow
    weekly: LegacyWindow


class PurchasedCredits(TypedDict):
    balance_usd: float | str


class BalanceResponse(TypedDict):
    included: MonthlyCredits | LegacyLimits
    purchased: PurchasedCredits


class OllamaBalance(TypedDict):
    balance: BalanceResponse


OllamaRaw = OllamaHtml | OllamaBalance


def _utc_reset(value: str) -> datetime:
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Ollama reset timestamp must be timezone-aware")
    return result.astimezone(UTC)


def _legacy_row(window: str, quota: LegacyWindow) -> UsageRow:
    remaining = quota["remaining_percent"]
    if not 0 <= remaining <= 100:
        raise ValueError("Invalid Ollama remaining percentage")
    return UsageRow(
        identifier=f"Ollama ({window})",
        pct_used=round(100 - remaining),
        reset_at=_utc_reset(quota["resets_at"]),
    )


def _monthly_row(included: MonthlyCredits) -> UsageRow:
    allowance = float(included["allowance_usd"])
    balance = float(included["balance_usd"])
    if not isfinite(allowance) or not 0 <= balance <= allowance or allowance <= 0:
        raise ValueError("Invalid or absent finite Ollama included credit allowance")
    return UsageRow(
        identifier="Ollama (monthly credits)",
        pct_used=round(100 * (allowance - balance) / allowance),
        reset_at=_utc_reset(included["period"]["until"]),
    )


def _balance_rows(raw: BalanceResponse) -> list[UsageRow]:
    included = raw["included"]
    if "allowance_usd" in included:
        return [_monthly_row(cast(MonthlyCredits, included))]
    legacy = cast(LegacyLimits, included)
    return [_legacy_row("5h", legacy["session"]), _legacy_row("7d", legacy["weekly"])]


class OllamaProvider(ProviderAccount):
    """Ollama Cloud usage checker for included credits or legacy windows."""

    slug = "ollama"
    name = "Ollama Cloud"
    state_dir = "ollama_usage"

    def __init__(self) -> None:
        super().__init__()

    def provider_name(self) -> str:
        return "Ollama"

    def _chrome_cookies(self) -> str:
        from browser_cookie3 import chromium

        cookies = list(chromium(domain_name="ollama.com"))
        return "; ".join(f"{c.name}={c.value}" for c in cookies)

    def get_session_cookie(self) -> str:
        return self._chrome_cookies()

    def parse_cookie_string(self, cookie_str: str) -> dict[str, str]:
        cookies: dict[str, str] = {}
        for part in cookie_str.split(";"):
            part = part.strip()
            if "=" in part:
                key, value = part.split("=", 1)
                cookies[key.strip()] = value.strip()
        return cookies

    def fetch_raw(self) -> OllamaRaw:
        from usage_limits.config import settings as _cfg

        if _cfg.ollama.source == "api":
            response = requests.get(
                _cfg.ollama.balance_url,
                headers={"Authorization": f"Bearer {os.environ['OLLAMA_API_KEY']}"},
                timeout=30,
                allow_redirects=False,
            )
            response.raise_for_status()
            return {"balance": cast(BalanceResponse, response.json())}

        cookie_str = self.get_session_cookie()
        cookies = self.parse_cookie_string(cookie_str)

        response = requests.get(
            _cfg.ollama.settings_url,
            cookies=cookies,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "text/html,application/xhtml+xml",
            },
            timeout=30,
            allow_redirects=False,
        )
        response.raise_for_status()
        return {"html": response.text}

    def to_rows(self, raw: OllamaRaw) -> list[UsageRow]:
        if "balance" in raw:
            return _balance_rows(cast(OllamaBalance, raw)["balance"])
        return self._html_rows(cast(OllamaHtml, raw)["html"])

    def metadata(self, raw: OllamaRaw, rows: list[UsageRow]) -> dict[str, float]:
        if "balance" not in raw:
            return {}
        purchased = float(
            cast(OllamaBalance, raw)["balance"]["purchased"]["balance_usd"]
        )
        if not isfinite(purchased) or purchased < 0:
            raise ValueError("Invalid Ollama purchased credit balance")
        return {"purchased_balance_usd": purchased}

    def _html_rows(self, html: str) -> list[UsageRow]:
        soup = BeautifulSoup(html, "html.parser")
        rows: list[UsageRow] = []

        for track in soup.find_all("div", attrs={"aria-label": True}):
            aria = str(track["aria-label"])
            if not aria.startswith(("Session usage ", "Weekly usage ")):
                continue

            parts = aria.split()
            name = parts[0]
            percentage = float(parts[2].rstrip("%"))
            if not 0 <= percentage <= 100:
                raise ValueError(f"Invalid Ollama usage percentage: {percentage}")

            meter_div = track.parent
            assert meter_div is not None
            wrapper = meter_div.parent
            assert wrapper is not None
            reset_div = wrapper.find("div", attrs={"data-time": True})
            reset_at: datetime | None = None
            if reset_div is not None:
                data_time = str(reset_div["data-time"])
                reset_at = _utc_reset(data_time)

            window = "5h" if name.lower() == "session" else "7d"
            rows.append(
                UsageRow(
                    identifier=f"Ollama ({window})",
                    pct_used=round(percentage),
                    reset_at=reset_at,
                )
            )

        if len(rows) != 2 or {row.identifier for row in rows} != {
            "Ollama (5h)",
            "Ollama (7d)",
        }:
            raise ValueError(
                "Ollama settings page must contain both legacy usage meters"
            )
        return rows

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        five_hour = next((r for r in rows if "5h" in r.identifier), None)
        if not five_hour or five_hour.is_exhausted:
            return False
        return five_hour.reset_at is None or any(r.reset_at is None for r in rows)

    def notify_always(self, rows: list[UsageRow]) -> None:
        for row in (r for r in rows if "5h" in r.identifier):
            if row.pct_used < 50:
                self.send_ntfy(
                    "Ollama Window Open",
                    "Ollama Cloud 5h window open!\n\nFresh session available for work.",
                    tags="white_check_mark,rocket",
                )
                return

    def anchor_command(self) -> list[str]:
        return ["ollama", "run", "glm-4.6:cloud", "hi"]
