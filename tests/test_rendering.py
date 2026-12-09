"""Rendering tests for provider snapshots with account fields."""

from io import StringIO

from rich.console import Console

from usage_limits.contracts import CreditBalance, ProviderSnapshot
from usage_limits.rendering import render_provider_snapshot
from usage_limits.table import UsageRow


def test_render_provider_snapshot_includes_account_in_title() -> None:
    """Rendering shows account identifier for multi-account providers."""
    snap = ProviderSnapshot(
        provider="antigravity",
        display_name="Antigravity",
        status="ok",
        account="user@example.com",
        rows=[
            UsageRow(
                identifier="Gemini 3.5 Flash (High)",
                pct_used=40,
                reset_at=None,
            )
        ],
    )
    buf = StringIO()
    console = Console(file=buf, force_terminal=False)
    render_provider_snapshot(snap, console=console)
    output = buf.getvalue()
    assert "user@example.com" in output


def test_render_provider_snapshot_omits_default_account() -> None:
    """Rendering does NOT show 'default' account identifier for single-account providers."""
    snap = ProviderSnapshot(
        provider="claude",
        display_name="Claude Code",
        status="ok",
        account="default",
        rows=[
            UsageRow(
                identifier="Claude (5h)",
                pct_used=50,
                reset_at=None,
            )
        ],
    )
    buf = StringIO()
    console = Console(file=buf, force_terminal=False)
    render_provider_snapshot(snap, console=console)
    output = buf.getvalue()
    assert "default" not in output


def test_render_provider_snapshot_without_account_shows_no_account() -> None:
    """Rendering works when account is None (backward compat)."""
    snap = ProviderSnapshot(
        provider="test",
        display_name="Test",
        status="ok",
        account=None,
        rows=[
            UsageRow(
                identifier="Test (24h)",
                pct_used=0,
                reset_at=None,
            )
        ],
    )
    buf = StringIO()
    console = Console(file=buf, force_terminal=False)
    render_provider_snapshot(snap, console=console)
    output = buf.getvalue()
    assert "Test" in output


CODEX_USAGE_URL = "https://chatgpt.com/settings/usage"


def _render_saved_resets(available: int, applicable: int) -> str:
    snap = ProviderSnapshot(
        provider="codex",
        display_name="Codex",
        status="ok",
        saved_resets={
            "available_count": available,
            "applicable_now_count": applicable,
            "usage_url": CODEX_USAGE_URL,
        },
    )
    buf = StringIO()
    render_provider_snapshot(snap, console=Console(file=buf, force_terminal=False))
    return buf.getvalue()


def test_render_saved_resets_shows_only_banked_count_when_none_applies() -> None:
    output = _render_saved_resets(available=1, applicable=0)

    assert "Saved resets: 1\n" in output
    assert CODEX_USAGE_URL not in output


def test_render_saved_resets_links_usage_page_when_one_applies() -> None:
    output = _render_saved_resets(available=1, applicable=1)

    assert f"Saved resets: 1  {CODEX_USAGE_URL}\n" in output


def test_render_credit_balance_line_before_saved_resets() -> None:
    snap = ProviderSnapshot(
        provider="antigravity",
        display_name="Antigravity",
        status="ok",
        credit_balance=CreditBalance(label="AI credits", amount=0, minimum_for_use=50),
        saved_resets={
            "available_count": 1,
            "applicable_now_count": 0,
            "usage_url": CODEX_USAGE_URL,
        },
    )
    buf = StringIO()
    render_provider_snapshot(snap, console=Console(file=buf, force_terminal=False))
    output = buf.getvalue()

    credit = output.index("AI credits: 0 left (50 needed to use)\n")
    assert credit < output.index("Saved resets: 1\n")
