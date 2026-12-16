"""Provider registry and orchestration helpers."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from importlib.metadata import entry_points
from types import MappingProxyType
from typing import Literal

import requests

from usage_limits.auth.session import configure_session_bus
from usage_limits.base import ProviderAccount, collect_account
from usage_limits.contracts import (
    ProviderError,
    ProviderSnapshot,
    RegisteredProvider,
    UsageCollection,
)
from usage_limits.providers import (
    AgySecretPoolAccount,
    AntigravityAccount,
    ChatGPTProProvider,
    ClaudeConsoleProvider,
    ClaudeDuetProvider,
    ClaudeProvider,
    CodexProvider,
    CopilotProvider,
    CursorProvider,
    DeepseekProvider,
    FreebuffProvider,
    KiroProvider,
    OpenCodeGoProvider,
    OpenCodeZenProvider,
    OpenMathProvider,
    OpenRouterProvider,
    TraeProvider,
)

__all__ = [
    "collect_all",
    "collect_provider",
    "get_provider_class",
    "list_providers",
]


FIRST_PARTY_PROVIDER_CLASSES: tuple[type[ProviderAccount], ...] = (
    AgySecretPoolAccount,
    AntigravityAccount,
    ClaudeProvider,
    ClaudeConsoleProvider,
    ClaudeDuetProvider,
    ChatGPTProProvider,
    CodexProvider,
    CopilotProvider,
    CursorProvider,
    DeepseekProvider,
    KiroProvider,
    OpenCodeGoProvider,
    OpenCodeZenProvider,
    OpenMathProvider,
    OpenRouterProvider,
    TraeProvider,
    FreebuffProvider,
)

FIRST_PARTY_PROVIDERS = MappingProxyType(
    {reader.slug: reader for reader in FIRST_PARTY_PROVIDER_CLASSES}
)


INACTIVE_PROVIDERS: frozenset[str] = frozenset(
    {
        "agy-secret-pool",
        "chatgpt-pro",
        "cursor",
        "deepseek",
        "opencode-go",
        "opencode-zen",
        "openrouter",
        "trae",
    }
)


def _provider_classes() -> dict[str, type[ProviderAccount]]:
    providers = dict(FIRST_PARTY_PROVIDERS)
    approved = {
        f"{reader.__module__}:{reader.__name__}": reader
        for reader in FIRST_PARTY_PROVIDER_CLASSES
    }
    for declaration in sorted(
        entry_points(group="usage_limits.providers"), key=lambda ep: ep.name
    ):
        if declaration.name in providers or declaration.value not in approved:
            raise ValueError(f"Invalid provider declaration: {declaration}")
        providers[declaration.name] = approved[declaration.value]
    return providers


def list_providers() -> list[RegisteredProvider]:
    return [
        RegisteredProvider(
            provider=selection,
            display_name=reader.name,
            module=reader.__module__,
            source="builtin" if selection == reader.slug else "entry_point",
            active=reader.slug not in INACTIVE_PROVIDERS,
        )
        for selection, reader in _provider_classes().items()
    ]


def _resolve(
    provider: str, readers: dict[str, type[ProviderAccount]]
) -> type[ProviderAccount]:
    if provider not in readers:
        available = ", ".join(sorted(readers))
        raise ValueError(
            f"Unknown provider {provider!r}. Available providers: {available}"
        )
    return readers[provider]


def get_provider_class(provider: str) -> type[ProviderAccount]:
    return _resolve(provider, _provider_classes())


def collect_provider(
    provider: str,
    *,
    notify: bool = False,
    anchor: bool = False,
) -> ProviderSnapshot:
    """Collect the first account of a selected source."""
    configure_session_bus()
    reader = get_provider_class(provider)
    accounts = reader.resolve_accounts()
    if not accounts:
        raise RuntimeError(f"{reader.__name__}.resolve_accounts() returned empty list")
    return collect_account(accounts[0], notify=notify, anchor=anchor)


def _completed_snapshot(
    instance: ProviderAccount, future: Future[ProviderSnapshot]
) -> ProviderSnapshot:
    """Publish each worker's outcome without discarding other providers."""
    error = future.exception()
    if error is None:
        return future.result()
    status: Literal["error", "rate_limited"] = "error"
    if (
        isinstance(error, requests.HTTPError)
        and error.response is not None
        and error.response.status_code == 429
    ):
        status = "rate_limited"
    return ProviderSnapshot(
        provider=instance.slug,
        display_name=instance.name,
        status=status,
        account=instance.account_id,
        errors=[ProviderError(type=type(error).__name__.lower(), message=str(error))],
    )


def collect_all(
    providers: list[str] | None = None,
    *,
    notify: bool = False,
    anchor: bool = False,
) -> UsageCollection:
    """Collect a normalized snapshot for one or more providers."""
    configure_session_bus()
    readers = _provider_classes()
    selected = (
        dict.fromkeys(_resolve(name, readers) for name in providers)
        if providers
        else {
            reader: None
            for reader in FIRST_PARTY_PROVIDER_CLASSES
            if reader.slug not in INACTIVE_PROVIDERS
        }
    )
    instances = [
        account for reader in selected for account in reader.resolve_accounts()
    ]

    snapshots: list[ProviderSnapshot] = []
    with ThreadPoolExecutor(max_workers=len(instances)) as pool:
        futures = {
            pool.submit(
                collect_account, instance, notify=notify, anchor=anchor
            ): instance
            for instance in instances
        }
        for future in as_completed(futures):
            snapshots.append(_completed_snapshot(futures[future], future))
    snapshots.sort(key=lambda s: s.display_name)
    return UsageCollection(providers=snapshots)
