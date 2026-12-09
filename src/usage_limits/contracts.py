"""Canonical contracts for usage_limits collection and discovery."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from usage_limits.table import ModelAvailability, UsageRow

__all__ = [
    "AvailabilityCollection",
    "AvailabilitySnapshot",
    "CreditBalance",
    "ProviderError",
    "ProviderSnapshot",
    "RegisteredProvider",
    "SavedResets",
    "UsageCollection",
    "credit_balance_text",
]


class ProviderError(BaseModel):
    """Normalized provider failure description."""

    type: str
    message: str

    model_config = ConfigDict(frozen=True)


class SavedResets(BaseModel):
    """Saved usage-limit resets held by an account.

    ``applicable_now_count`` is the service's count of resets that would restore a
    usage window at collection time; ``usage_url`` is the page that redeems them.
    """

    available_count: int = Field(ge=0)
    applicable_now_count: int = Field(ge=0)
    usage_url: str

    model_config = ConfigDict(frozen=True)


class CreditBalance(BaseModel):
    """Credits an account can spend, with the smallest balance that can be used."""

    label: str
    amount: int
    minimum_for_use: int

    model_config = ConfigDict(frozen=True)


def credit_balance_text(balance: CreditBalance) -> str:
    return (
        f"{balance.label}: {balance.amount} left "
        f"({balance.minimum_for_use} needed to use)"
    )


class ProviderSnapshot(BaseModel):
    """Normalized usage snapshot for a single provider."""

    provider: str
    display_name: str
    status: Literal["ok", "error", "rate_limited"]
    rows: list[UsageRow] = Field(default_factory=list)
    availability: list[ModelAvailability] = Field(default_factory=list)
    account: str | None = None
    saved_resets: SavedResets | None = None
    credit_balance: CreditBalance | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    errors: list[ProviderError] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True)


class UsageCollection(BaseModel):
    """Top-level payload for structured usage collection."""

    version: str = "1"
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    providers: list[ProviderSnapshot]

    model_config = ConfigDict(frozen=True)


class AvailabilitySnapshot(BaseModel):
    """Availability-focused view of a provider snapshot."""

    provider: str
    display_name: str
    status: Literal["ok", "error", "rate_limited"]
    availability: list[ModelAvailability] = Field(default_factory=list)
    saved_resets: SavedResets | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    errors: list[ProviderError] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True)

    @classmethod
    def from_provider_snapshot(cls, snapshot: ProviderSnapshot) -> AvailabilitySnapshot:
        """Drop usage rows and keep the availability contract only."""
        return cls(
            provider=snapshot.provider,
            display_name=snapshot.display_name,
            status=snapshot.status,
            availability=snapshot.availability,
            saved_resets=snapshot.saved_resets,
            metadata=snapshot.metadata,
            errors=snapshot.errors,
        )


class AvailabilityCollection(BaseModel):
    """Top-level payload for availability-only collection."""

    version: str = "1"
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    providers: list[AvailabilitySnapshot]

    model_config = ConfigDict(frozen=True)

    @classmethod
    def from_usage_collection(
        cls, collection: UsageCollection
    ) -> AvailabilityCollection:
        """Project a usage collection into an availability collection."""
        return cls(
            version=collection.version,
            captured_at=collection.captured_at,
            providers=[
                AvailabilitySnapshot.from_provider_snapshot(snapshot)
                for snapshot in collection.providers
            ],
        )


class RegisteredProvider(BaseModel):
    """Structured provider listing entry."""

    provider: str
    display_name: str
    module: str
    source: Literal["builtin", "entry_point"] = "builtin"
    active: bool = True

    model_config = ConfigDict(frozen=True)
