"""Cursor usage limits provider."""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from typing import TypedDict, cast

import requests
from pydantic import JsonValue

from usage_limits.base import ProviderAccount
from usage_limits.config import resolve_path
from usage_limits.table import UsageRow, measured_percent


class CursorPlanUsage(TypedDict):
    enabled: bool
    used: int
    limit: int
    remaining: int
    breakdown: CursorPlanBreakdown
    autoPercentUsed: int
    apiPercentUsed: int
    totalPercentUsed: int


class CursorPlanBreakdown(TypedDict):
    included: int
    bonus: int
    total: int


class CursorOnDemandUsage(TypedDict):
    enabled: bool
    used: int
    limit: int | None
    remaining: int | None


class CursorIndividualUsage(TypedDict):
    plan: CursorPlanUsage
    onDemand: CursorOnDemandUsage


class CursorUsageResponse(TypedDict):
    billingCycleStart: str
    billingCycleEnd: str
    membershipType: str
    limitType: str
    isUnlimited: bool
    autoModelSelectedDisplayMessage: str
    namedModelSelectedDisplayMessage: str
    individualUsage: CursorIndividualUsage
    teamUsage: dict[str, JsonValue]


class CursorProvider(ProviderAccount[CursorUsageResponse]):
    """Cursor usage checker (aggregate plan usage)."""

    slug = "cursor"
    name = "Cursor"
    state_dir = "cursor_usage"

    def __init__(self) -> None:
        super().__init__()
        from usage_limits.config import settings as _cfg

        self.state_db = _cfg.paths.cursor_state_db
        self.state_db_abs = resolve_path(self.state_db)
        self.usage_url: str = _cfg.cursor.api_url

    def provider_name(self) -> str:
        return "Cursor"

    def get_access_token(self) -> str:
        with closing(
            sqlite3.connect(self.state_db_abs.as_uri() + "?mode=ro", uri=True)
        ) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT value FROM ItemTable WHERE key = 'cursorAuth/accessToken'"
            )
            row = cursor.fetchone()
        token: str = row[0]
        return token

    def fetch_raw(self) -> CursorUsageResponse:
        access_token = self.get_access_token()

        jwt_payload = access_token.split(".")[1]
        jwt_payload += "=" * (-len(jwt_payload) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(jwt_payload))
        sub = decoded["sub"]
        user_id = sub.split("|")[-1] if "|" in sub else sub

        cookie = f"WorkosCursorSessionToken={user_id}%3A%3A{access_token}"

        resp = requests.get(
            self.usage_url,
            headers={
                "Accept": "application/json",
                "Cookie": cookie,
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            },
            timeout=30,
        )
        resp.raise_for_status()
        return cast(CursorUsageResponse, resp.json())

    def to_rows(self, raw: CursorUsageResponse) -> list[UsageRow]:
        membership = raw["membershipType"]
        usage = raw["individualUsage"]
        rows: list[UsageRow] = []

        plan = usage["plan"]

        if plan["limit"] != 0:
            billing_end = raw["billingCycleEnd"]
            rows.append(
                UsageRow(
                    identifier="Cursor (30d)",
                    pct_used=measured_percent(plan["used"], plan["limit"]),
                    reset_at=datetime.fromisoformat(billing_end) if billing_end else None,
                )
            )
        on_demand = usage.get("onDemand")
        if on_demand is not None and on_demand["enabled"]:
            limit = on_demand["limit"]
            if limit is not None and limit != 0:
                rows.append(
                    UsageRow(
                        identifier=f"Cursor ({membership} - On Demand)",
                        pct_used=measured_percent(on_demand["used"], limit),
                    )
                )

        return rows
