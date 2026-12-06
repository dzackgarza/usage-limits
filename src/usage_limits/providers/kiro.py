"""Kiro usage limits provider."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import NotRequired, TypedDict, cast

import requests

from usage_limits.base import ProviderAccount
from usage_limits.config import resolve_path
from usage_limits.table import UsageRow


class KiroCredentials(TypedDict):
    access_token: str
    refresh_token: str
    profile_arn: str


class KiroStoredToken(TypedDict):
    access_token: str
    refresh_token: str
    expires_at: str
    provider: NotRequired[str]
    region: NotRequired[str]
    profile_arn: NotRequired[str | None]


class KiroRefreshResponse(TypedDict):
    accessToken: str
    refreshToken: str
    expiresIn: int
    profileArn: str


class KiroProfile(TypedDict):
    arn: str
    profileName: NotRequired[str]


class KiroUsageBreakdown(TypedDict):
    currency: str
    currentUsage: float
    currentUsageWithPrecision: float
    displayName: str
    displayNamePlural: str
    freeTrialInfo: FreeTrialInfo | None
    nextDateReset: float
    resourceType: str
    unit: str
    usageLimit: float
    usageLimitWithPrecision: float


class FreeTrialInfo(TypedDict):
    currentUsage: float
    currentUsageWithPrecision: float
    freeTrialExpiry: float
    freeTrialStatus: str
    usageLimit: float
    usageLimitWithPrecision: float


class KiroUsageResponse(TypedDict):
    usageBreakdownList: list[KiroUsageBreakdown]
    subscriptionInfo: SubscriptionInfo


class SubscriptionInfo(TypedDict):
    subscriptionTitle: str
    type: str


class KiroProvider(ProviderAccount):
    """Kiro usage checker (credits and bonus/free trial)."""

    slug = "kiro"
    name = "Kiro"
    state_dir = "kiro_usage"

    def __init__(self) -> None:
        super().__init__()
        from usage_limits.config import settings as _cfg

        self.db_path = resolve_path(_cfg.paths.kiro_db)

    def provider_name(self) -> str:
        return "Kiro"

    def _read_db(self) -> KiroStoredToken:
        """Read raw token data from the kiro-cli SQLite database."""
        with closing(
            sqlite3.connect(self.db_path.as_uri() + "?mode=ro", uri=True)
        ) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT value FROM auth_kv WHERE key = 'kirocli:social:token'"
            )
            row = cursor.fetchone()

        if row is None:
            raise FileNotFoundError(f"No credentials found in {self.db_path}")

        return cast(KiroStoredToken, json.loads(row[0]))

    def _get_profile_arn(self) -> str:
        """Get profileArn from the state table in the kiro-cli database."""
        with closing(
            sqlite3.connect(self.db_path.as_uri() + "?mode=ro", uri=True)
        ) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT value FROM state WHERE key = 'api.codewhisperer.profile'"
            )
            row = cursor.fetchone()

        if row is None:
            raise FileNotFoundError("No profile found in kiro-cli state table")

        profile = cast(KiroProfile, json.loads(row[0]))
        arn: str = profile["arn"]
        return arn

    def _refresh_token(self, refresh_token: str) -> KiroRefreshResponse:
        """Refresh the access token using the refresh_token endpoint."""
        from usage_limits.config import settings as _cfg

        resp = requests.post(
            _cfg.kiro.refresh_endpoint,
            json={"refreshToken": refresh_token},
            timeout=30,
        )
        resp.raise_for_status()
        return cast(KiroRefreshResponse, resp.json())

    def _persist_refreshed_token(
        self,
        stored: KiroStoredToken,
        refreshed: KiroRefreshResponse,
    ) -> None:
        updated = stored.copy()
        updated["access_token"] = refreshed["accessToken"]
        updated["refresh_token"] = refreshed["refreshToken"]
        expires_at = datetime.now(tz=UTC) + timedelta(seconds=refreshed["expiresIn"])
        updated["expires_at"] = expires_at.isoformat().replace("+00:00", "Z")

        with closing(
            sqlite3.connect(self.db_path.as_uri() + "?mode=rw", uri=True)
        ) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT value FROM auth_kv WHERE key = 'kirocli:social:token'"
                ).fetchone()
                if row is None:
                    raise FileNotFoundError(f"No credentials found in {self.db_path}")
                current = cast(KiroStoredToken, json.loads(row[0]))
                if current != stored:
                    raise RuntimeError("Kiro credentials changed during refresh")
                cursor = conn.execute(
                    "UPDATE auth_kv SET value = ? WHERE key = 'kirocli:social:token'",
                    [json.dumps(updated)],
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("Expected exactly one Kiro credential record")

    def get_credentials(self) -> KiroCredentials:
        data = self._read_db()

        access_token = data["access_token"]
        refresh_token = data["refresh_token"]

        expires_at = datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
        now = datetime.now(tz=UTC)
        if now >= expires_at:
            new_token_data = self._refresh_token(refresh_token)
            self._persist_refreshed_token(data, new_token_data)
            access_token = new_token_data["accessToken"]
            refresh_token = new_token_data["refreshToken"]

        profile_arn = self._get_profile_arn()

        return cast(
            KiroCredentials,
            {
                "access_token": access_token,
                "refresh_token": refresh_token,
                "profile_arn": profile_arn,
            },
        )

    def fetch_raw(self) -> KiroUsageResponse:
        from usage_limits.config import settings as _cfg

        creds = self.get_credentials()
        resp = requests.get(
            _cfg.kiro.usage_endpoint,
            params={
                "origin": "AI_EDITOR",
                "profileArn": creds["profile_arn"],
                "resourceType": "AGENTIC_REQUEST",
            },
            headers={"Authorization": f"Bearer {creds['access_token']}"},
            timeout=30,
        )
        resp.raise_for_status()
        return cast(KiroUsageResponse, resp.json())

    def to_rows(self, raw: KiroUsageResponse) -> list[UsageRow]:
        breakdown_list = raw["usageBreakdownList"]
        rows: list[UsageRow] = []
        for breakdown in breakdown_list:
            if breakdown["resourceType"] != "CREDIT":
                continue

            total = breakdown["usageLimit"]
            used = breakdown["currentUsage"]
            if total <= 0:
                raise ValueError(f"Invalid Kiro credit allowance: {total}")
            pct_used = round(used / total * 100)
            reset_at = datetime.fromtimestamp(breakdown["nextDateReset"], tz=UTC)

            rows.append(
                UsageRow(
                    identifier=f"Kiro ({breakdown['displayName']})",
                    pct_used=pct_used,
                    reset_at=reset_at,
                )
            )

            free_trial = breakdown["freeTrialInfo"]
            if free_trial and free_trial["freeTrialStatus"] != "EXPIRED":
                bonus_total = free_trial["usageLimit"]
                bonus_used = free_trial["currentUsage"]
                if bonus_total <= 0:
                    raise ValueError(f"Invalid Kiro bonus allowance: {bonus_total}")
                bonus_pct = round(bonus_used / bonus_total * 100)
                bonus_reset = datetime.fromtimestamp(
                    free_trial["freeTrialExpiry"], tz=UTC
                )

                rows.append(
                    UsageRow(
                        identifier=f"Kiro Bonus ({breakdown['displayName']})",
                        pct_used=bonus_pct,
                        reset_at=bonus_reset,
                    )
                )

        if not rows:
            raise ValueError("Kiro response has no credit meter")
        return rows

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        if any(r.is_exhausted for r in rows):
            return False
        return any(r.reset_at is None for r in rows)

    def notify_always(self, rows: list[UsageRow]) -> None:
        if self.should_anchor(rows):
            self.send_ntfy(
                "Kiro Window Open",
                "Kiro credits available!\n\nFresh session available for work.",
                tags="white_check_mark,rocket",
            )

    def anchor_command(self) -> list[str] | None:
        return None
