"""Provider registry and orchestration helpers."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from importlib.metadata import entry_points
from typing import Literal

import requests

from usage_limits.auth.session import configure_session_bus
from usage_limits.base import ProviderAccount, UsageProvider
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
    ClaudeProvider,
    CodexProvider,
    CopilotProvider,
    CursorProvider,
    DeepseekProvider,
    FreebuffProvider,
    KiroProvider,
    OllamaProvider,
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


FIRST_PARTY_PROVIDER_CLASSES: tuple[type[UsageProvider], ...] = (
    AgySecretPoolAccount,
    AntigravityAccount,
    ClaudeProvider,
    ClaudeConsoleProvider,
    ChatGPTProProvider,
    CodexProvider,
    CopilotProvider,
    CursorProvider,
    DeepseekProvider,
    KiroProvider,
    OllamaProvider,
    OpenCodeGoProvider,
    OpenCodeZenProvider,
    OpenMathProvider,
    OpenRouterProvider,
    TraeProvider,
    FreebuffProvider,
)

FIRST_PARTY_PROVIDERS: dict[str, type[UsageProvider]] = {
    provider_class.slug: provider_class
    for provider_class in FIRST_PARTY_PROVIDER_CLASSES
}


def _load_entry_point_providers() -> dict[str, type[UsageProvider]]:
    """Load external providers registered via Python entry points."""
    external: dict[str, type[UsageProvider]] = {}
    for entry_point in entry_points(group="usage_limits.providers"):
        loaded = entry_point.load()
        if not isinstance(loaded, type) or not issubclass(loaded, UsageProvider):
            continue
        slug = getattr(loaded, "slug", entry_point.name)
        if slug in FIRST_PARTY_PROVIDERS:
            continue
        external[slug] = loaded
    return external


def _provider_classes() -> dict[str, type[UsageProvider]]:
    """Return the complete provider registry."""
    providers = dict(FIRST_PARTY_PROVIDERS)
    for slug, provider_class in _load_entry_point_providers().items():
        providers.setdefault(slug, provider_class)
    return providers


INACTIVE_PROVIDERS: frozenset[str] = frozenset(
    {
        "agy-secret-pool",
        "cursor",
        "deepseek",
        "opencode-go",
        "opencode-zen",
        "openrouter",
        "trae",
    }
)


def list_providers() -> list[RegisteredProvider]:
    """List builtin and external providers."""
    providers = [
        RegisteredProvider(
            provider=provider_class.slug,
            display_name=provider_class.name,
            module=provider_class.__module__,
            source="builtin",
            active=provider_class.slug not in INACTIVE_PROVIDERS,
        )
        for provider_class in FIRST_PARTY_PROVIDER_CLASSES
    ]

    for slug, provider_class in sorted(_load_entry_point_providers().items()):
        providers.append(
            RegisteredProvider(
                provider=slug,
                display_name=provider_class.name,
                module=provider_class.__module__,
                source="entry_point",
            )
        )

    return providers


def get_provider_class(provider: str) -> type[UsageProvider]:
    """Resolve a provider slug to its implementation class."""
    providers = _provider_classes()
    if provider not in providers:
        available = ", ".join(sorted(providers))
        raise ValueError(
            f"Unknown provider {provider!r}. Available providers: {available}"
        )
    return providers[provider]


def _collect_single(
    provider_class: type[UsageProvider],
    *,
    notify: bool = False,
    anchor: bool = False,
) -> ProviderSnapshot:
    """Collect a snapshot from a single provider instance."""
    if issubclass(provider_class, ProviderAccount):
        instances = provider_class.resolve_accounts()
        if not instances:
            raise RuntimeError(
                f"{provider_class.__name__}.resolve_accounts() returned empty list"
            )
        return instances[0].collect_snapshot(notify=notify, anchor=anchor)
    return provider_class().collect_snapshot(notify=notify, anchor=anchor)


def collect_provider(
    provider: str,
    *,
    notify: bool = False,
    anchor: bool = False,
) -> ProviderSnapshot:
    """Collect a normalized snapshot for one provider.

    For multi-account ``ProviderAccount`` subclasses this returns the
    snapshot for the first resolved account. Use ``collect_all`` to get
    all accounts.
    """
    configure_session_bus()
    provider_class = get_provider_class(provider)
    return _collect_single(provider_class, notify=notify, anchor=anchor)


def _resolve_instances(slug: str) -> list[UsageProvider]:
    """Return provider instances for a slug, fanning out per account for multi-account."""
    provider_class = get_provider_class(slug)
    if issubclass(provider_class, ProviderAccount):
        return list(provider_class.resolve_accounts())
    return [provider_class()]


def _collect_instance(
    instance: UsageProvider,
    *,
    notify: bool = False,
    anchor: bool = False,
) -> ProviderSnapshot:
    """Collect a snapshot from a single provider instance."""
    return instance.collect_snapshot(notify=notify, anchor=anchor)


def _completed_snapshot(
    instance: UsageProvider, future: Future[ProviderSnapshot]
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
        account=instance.account_id if isinstance(instance, ProviderAccount) else None,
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
    selected = providers or [
        provider.provider for provider in list_providers() if provider.active
    ]

    instances: list[UsageProvider] = []
    for slug in selected:
        instances.extend(_resolve_instances(slug))

    snapshots: list[ProviderSnapshot] = []
    with ThreadPoolExecutor(max_workers=len(instances)) as pool:
        futures = {
            pool.submit(
                _collect_instance, instance, notify=notify, anchor=anchor
            ): instance
            for instance in instances
        }
        for future in as_completed(futures):
            snapshots.append(_completed_snapshot(futures[future], future))
    snapshots.sort(key=lambda s: s.display_name)
    return UsageCollection(providers=snapshots)
