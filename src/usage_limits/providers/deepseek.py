"""DeepSeek prepaid account balances."""

from __future__ import annotations

import os
from typing import TypedDict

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


_BALANCE_ADAPTER: TypeAdapter[DeepseekBalance] = TypeAdapter(DeepseekBalance)


def _validated_balance(raw: DeepseekBalance) -> DeepseekBalance:
    return _BALANCE_ADAPTER.validate_python(raw, strict=True)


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
        return _BALANCE_ADAPTER.validate_python(resp.json(), strict=True)

    def to_rows(self, raw: DeepseekBalance) -> list[UsageRow]:
        validated = _validated_balance(raw)
        if not validated["balance_infos"]:
            raise ValueError("DeepSeek returned no currency balances")
        return []

    def availability(
        self, raw: DeepseekBalance, rows: list[UsageRow]
    ) -> list[ModelAvailability]:
        validated = _validated_balance(raw)
        return [
            ModelAvailability(
                name="DeepSeek balance",
                available_now=validated["is_available"],
            )
        ]

    def metadata(
        self, raw: DeepseekBalance, rows: list[UsageRow]
    ) -> dict[str, JsonValue]:
        validated = _validated_balance(raw)
        return {
            "available": validated["is_available"],
            "balance_infos": [
                {
                    "currency": info["currency"],
                    "total_balance": info["total_balance"],
                    "granted_balance": info["granted_balance"],
                    "topped_up_balance": info["topped_up_balance"],
                }
                for info in validated["balance_infos"]
            ],
        }

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        return False

    def notify_always(self, rows: list[UsageRow]) -> None:
        pass
