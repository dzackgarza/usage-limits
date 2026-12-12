"""DeepSeek prepaid account balances."""

from __future__ import annotations

import os
from typing import TypedDict, cast

import requests
from pydantic import JsonValue, TypeAdapter

from usage_limits.base import ProviderAccount
from usage_limits.table import ModelAvailability, UsageRow


class BalanceInfo(TypedDict):
    currency: str
    total_balance: str
    granted_balance: str
    topped_up_balance: str


class DeepseekBalance(TypedDict):
    is_available: bool
    balance_infos: list[BalanceInfo]


class DeepseekProvider(ProviderAccount[DeepseekBalance]):
    """DeepSeek API usage checker (prepaid balance via /user/balance)."""

    slug = "deepseek"
    name = "DeepSeek"
    state_dir = "deepseek_usage"

    def provider_name(self) -> str:
        return "DeepSeek"

    def fetch_raw(self) -> DeepseekBalance:
        api_key = os.environ["DEEPSEEK_API_KEY"]

        from usage_limits.config import settings as _cfg

        url = _cfg.deepseek.api_base.rstrip("/") + _cfg.deepseek.balance_endpoint
        resp = requests.get(
            url, headers={"Authorization": f"Bearer {api_key}"}, timeout=30
        )
        resp.raise_for_status()
        return cast(DeepseekBalance, resp.json())

    def to_rows(self, raw: DeepseekBalance) -> list[UsageRow]:
        if not raw["balance_infos"]:
            raise ValueError("DeepSeek returned no currency balances")
        return []

    def availability(
        self, raw: DeepseekBalance, rows: list[UsageRow]
    ) -> list[ModelAvailability]:
        return [
            ModelAvailability(name="DeepSeek balance", available_now=raw["is_available"])
        ]

    def metadata(self, raw: DeepseekBalance, rows: list[UsageRow]) -> dict[str, JsonValue]:
        balances = TypeAdapter(list[BalanceInfo]).validate_python(raw["balance_infos"], strict=True)
        return {
            "available": raw["is_available"],
            "balance_infos": [
                {
                    "currency": info["currency"],
                    "total_balance": info["total_balance"],
                    "granted_balance": info["granted_balance"],
                    "topped_up_balance": info["topped_up_balance"],
                }
                for info in balances
            ],
        }

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        return False

    def notify_always(self, rows: list[UsageRow]) -> None:
        pass
