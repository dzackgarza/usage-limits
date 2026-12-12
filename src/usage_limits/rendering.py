"""Rich renderers for normalized usage_limits contracts."""

from __future__ import annotations

from pydantic import TypeAdapter
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from usage_limits.contracts import ProviderSnapshot, UsageCollection
from usage_limits.providers.chatgpt_pro import ProUsage
from usage_limits.providers.deepseek import BalanceInfo
from usage_limits.table import UsageTable

__all__ = ["render_collection", "render_provider_snapshot"]


def _display_title(snapshot: ProviderSnapshot) -> str:
    """Return the display title, appending account identifier when relevant."""
    base = snapshot.display_name
    if snapshot.account and snapshot.account != "default":
        return f"{base} ({snapshot.account})"
    return base


def _observations(snapshot: ProviderSnapshot) -> str:
    match snapshot.provider:
        case "deepseek":
            balances = TypeAdapter(list[BalanceInfo]).validate_python(
                snapshot.metadata["balance_infos"]
            )
            lines = [
                f"{item['currency']} {item['total_balance']} left "
                f"(granted {item['granted_balance']}, topped up {item['topped_up_balance']})"
                for item in balances
            ]
            (credit,) = snapshot.availability
            lines.append("Sufficient balance" if credit.available_now else "Insufficient balance")
            return "\n".join(lines)
        case "opencode-zen":
            (probe,) = snapshot.availability
            outcome = "accepted" if probe.available_now else "rate limited"
            return f"{probe.name} probe {outcome}"
        case "claude-console":
            balance = snapshot.metadata["balance"]
            assert isinstance(balance, (int, float))
            sign = "-" if balance < 0 else ""
            return f"Claude Console credits: {sign}${abs(balance):.2f} left"
        case "chatgpt-pro":
            usage = TypeAdapter(ProUsage).validate_python(snapshot.metadata["accounting"])
            count = str(usage["interactions"])
            if usage["interactions"] != usage["raw_finals"]:
                count += f"–{usage['raw_finals']}"
            text = f"Estimated weekly messages: {count} / {usage['limit']} (assumed cap)"
            if usage["blocked"]:
                text += f"\nServer blocked until {usage['server_reset']}"
            return text
        case _:
            raise ValueError(f"{snapshot.provider} reported no usage windows")


def render_provider_snapshot(
    snapshot: ProviderSnapshot,
    *,
    console: Console | None = None,
) -> None:
    """Render one provider snapshot."""
    active_console = console or Console()
    title = _display_title(snapshot)
    if snapshot.status == "error":
        message = (
            "\n".join(error.message for error in snapshot.errors)
            or "Unknown provider error."
        )
        active_console.print(
            Panel(
                message,
                title=f"{title} ({snapshot.provider})",
                border_style="red",
            )
        )
        active_console.print()
        return

    if snapshot.status == "rate_limited":
        message = (
            "\n".join(error.message for error in snapshot.errors) or "Rate limited."
        )
        active_console.print(
            Panel(
                message,
                title=f"{title} ({snapshot.provider})",
                border_style="yellow",
            )
        )
        active_console.print()
        return

    if snapshot.rows:
        UsageTable(console=active_console).render(snapshot.rows, title=title)
    elif snapshot.saved_resets is None:
        active_console.print(Panel(Text(_observations(snapshot)), title=title))
    if snapshot.saved_resets is not None:
        resets = snapshot.saved_resets
        line = f"Saved resets: {resets.available_count}"
        if resets.applicable_now_count > 0:
            line += f"  {resets.usage_url}"
        active_console.print(line)


def render_collection(
    collection: UsageCollection, *, console: Console | None = None
) -> None:
    """Render all provider snapshots in sequence."""
    active_console = console or Console()
    for snapshot in collection.providers:
        render_provider_snapshot(snapshot, console=active_console)
