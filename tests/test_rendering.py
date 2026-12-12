"""Captured observations in the terminal and JSON consumers."""

import json
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from usage_limits.base import _snapshot
from usage_limits.config import settings
from usage_limits.contracts import AvailabilitySnapshot, ProviderSnapshot
from usage_limits.providers.chatgpt_pro import ChatGPTProProvider, Ledger, ProFinal
from usage_limits.providers.claude import ClaudeProvider
from usage_limits.providers.claude_console import ClaudeConsoleProvider
from usage_limits.providers.deepseek import DeepseekProvider
from usage_limits.providers.opencode import OpenCodeZenProvider
from usage_limits.rendering import render_provider_snapshot
from tests.test_claude_console import OVERDRAWN, captured_raw


def _render(snapshot: ProviderSnapshot) -> str:
    buf = StringIO()
    render_provider_snapshot(snapshot, console=Console(file=buf, width=120))
    return buf.getvalue()


def test_render_provider_snapshot_includes_account_in_title() -> None:
    provider = ClaudeProvider()
    provider.account_id = "user@example.com"
    fixture = Path(__file__).parent / "fixtures/claude_response.json"
    raw = json.loads(fixture.read_text())
    raw["cedar_ember"] = {
        "eligible": False, "ineligible_reason": "no_grant", "grants": []
    }
    report = _snapshot(provider, raw, provider.to_rows(raw), datetime.now(UTC))
    text = _render(report)
    assert "Claude Code (user@example.com)" in text
    assert "Claude (Fable)" in text
    assert "77%" in text


def test_signed_balance_without_grants() -> None:
    reader = ClaudeConsoleProvider()
    raw = captured_raw(OVERDRAWN)
    report = _snapshot(reader, raw, reader.to_rows(raw), datetime.now(UTC))
    assert "Claude Console credits: -$3.04 left" in _render(report)
    assert report.rows == []


def test_currency_balances_and_sufficiency() -> None:
    reader = DeepseekProvider()
    raw = {
        "is_available": False,
        "balance_infos": [
            {"currency": "CNY", "total_balance": "110.00", "granted_balance": "10.00", "topped_up_balance": "100.00"},
            {"currency": "USD", "total_balance": "-0.01", "granted_balance": "0.00", "topped_up_balance": "-0.01"},
        ],
    }
    report = _snapshot(reader, raw, reader.to_rows(raw), datetime.now(UTC))
    parsed = ProviderSnapshot.model_validate_json(report.model_dump_json())
    assert parsed.metadata["balance_infos"] == raw["balance_infos"]
    assert parsed.rows == []
    view = AvailabilitySnapshot.from_provider_snapshot(parsed)
    assert view.account == "default"
    (credit,) = view.availability
    assert credit.name == "DeepSeek balance"
    assert credit.available_now is False
    text = _render(parsed)
    assert "CNY 110.00 left (granted 10.00, topped up 100.00)" in text
    assert "USD -0.01 left (granted 0.00, topped up -0.01)" in text
    assert "Insufficient balance" in text


@pytest.mark.parametrize("accepted, outcome", [(True, "accepted"), (False, "rate limited")])
def test_model_probe(accepted: bool, outcome: str) -> None:
    reader = OpenCodeZenProvider()
    raw = {"available": accepted}
    report = _snapshot(reader, raw, reader.to_rows(raw), datetime.now(UTC))
    parsed = ProviderSnapshot.model_validate_json(report.model_dump_json())
    assert parsed.rows == []
    (probe,) = AvailabilitySnapshot.from_provider_snapshot(parsed).availability
    assert probe.available_now is accepted
    assert f"{settings.opencode.zen_probe_model} probe {outcome}" in _render(parsed)


def test_estimate_is_a_message_range() -> None:
    at = datetime(2026, 10, 24, tzinfo=UTC)
    ledger = Ledger(
        account="account",
        salt="salt",
        observed_at=at,
        finals={
            str(i): ProFinal(timestamp=at.timestamp() - 1, model="gpt-6-pro", group="turn")
            for i in range(3)
        },
    )
    reader = ChatGPTProProvider.__new__(ChatGPTProProvider)
    reader.account_id = ledger.account
    raw = reader.summarize(ledger, at, limit=50)
    report = _snapshot(reader, raw, reader.to_rows(raw), at)
    assert "Estimated weekly messages: 1–3 / 50 (assumed cap)" in _render(report)
    assert report.rows == []
    assert report.availability == []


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
