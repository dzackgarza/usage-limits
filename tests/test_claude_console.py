"""Claude Console prepaid credit balance parsing, availability and failures."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import cast

import pytest

from usage_limits.providers.claude_console import (
    ClaudeConsoleProvider,
    ClaudeConsoleRaw,
    ConsoleCredits,
)
from usage_limits.registry import list_providers

FIXTURES = Path(__file__).parent / "fixtures"
WITH_GRANT = FIXTURES / "claude-console-prepaid-credits.json"
OVERDRAWN = FIXTURES / "claude-console-prepaid-credits-overdrawn.json"
ORGANIZATION = {"uuid": "00000000-0000-4000-8000-000000000001", "name": "Console Org"}


def captured_raw(fixture: Path = WITH_GRANT) -> ClaudeConsoleRaw:
    credits = cast(ConsoleCredits, json.loads(fixture.read_text()))
    return {"organization": {**ORGANIZATION}, "credits": credits}


def test_rows_show_total_balance_then_each_grant() -> None:
    rows = ClaudeConsoleProvider().to_rows(captured_raw())

    assert [(r.identifier, r.pct_used, r.reset_at) for r in rows] == [
        ("Claude Console credits: $144.57 left", 28, None),
        (
            "Claude Console API credit (Ultra): $144.56 of $200.00 left, "
            "expires 2026-12-19",
            28,
            None,
        ),
    ]


def test_overdrawn_balance_has_no_grant_denominator() -> None:
    provider = ClaudeConsoleProvider()
    raw = captured_raw(OVERDRAWN)
    rows = provider.to_rows(raw)
    assert rows == []
    assert provider.metadata(raw, rows) == {
        "organization_uuid": ORGANIZATION["uuid"],
        "organization_name": "Console Org",
        "currency": "USD",
        "balance": -3.04,
        "grants": [],
    }


def test_metadata_reports_selected_organization_and_balance() -> None:
    provider = ClaudeConsoleProvider()
    raw = captured_raw()

    assert provider.metadata(raw, provider.to_rows(raw)) == {
        "organization_uuid": ORGANIZATION["uuid"],
        "organization_name": "Console Org",
        "currency": "USD",
        "balance": 144.57,
        "grants": [
            {
                "name": "API credit (Ultra)",
                "granted": 200.0,
                "remaining": 144.56,
                "expires_at": "2026-12-19T00:00:00Z",
            }
        ],
    }


def test_provider_is_registered_and_active() -> None:
    (entry,) = [p for p in list_providers() if p.provider == "claude-console"]

    assert entry.display_name == "Claude Console"
    assert entry.active


def test_spent_grant_with_purchased_credit_left_is_available() -> None:
    provider = ClaudeConsoleProvider()
    raw = captured_raw()
    credits = raw["credits"]
    (grant,) = credits["promo_tranches"]
    grant["remaining_amount_minor_units"] = 0
    purchased = copy.deepcopy(grant)
    purchased.update(
        name="Purchased credit",
        granted_amount_minor_units=5000,
        remaining_amount_minor_units=5000,
        expires_at=None,
    )
    credits["tranches"] = [purchased]
    credits["amount"] = 5000

    rows = provider.to_rows(raw)
    (availability,) = provider.availability(raw, rows)

    assert [r.identifier for r in rows[1:]] == [
        "Claude Console API credit (Ultra): $0.00 of $200.00 left, expires 2026-12-19",
        "Claude Console Purchased credit: $50.00 of $50.00 left",
    ]
    assert rows[1].is_exhausted
    assert availability.name == "Claude Console"
    assert availability.available_now
    assert availability.available_when is None


def test_overdrawn_balance_is_unavailable_without_return_time() -> None:
    provider = ClaudeConsoleProvider()
    raw = captured_raw(OVERDRAWN)

    (availability,) = provider.availability(raw, provider.to_rows(raw))

    assert availability.name == "Claude Console"
    assert not availability.available_now
    assert availability.available_when is None


def test_missing_amount_raises_key_error() -> None:
    credits = json.loads(WITH_GRANT.read_text())
    del credits["amount"]
    raw: ClaudeConsoleRaw = {
        "organization": {**ORGANIZATION},
        "credits": cast(ConsoleCredits, credits),
    }

    with pytest.raises(KeyError):
        ClaudeConsoleProvider().to_rows(raw)


@pytest.mark.live
def test_live_console_balance() -> None:
    provider = ClaudeConsoleProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    assert provider.metadata(raw, rows)["balance"] == raw["credits"]["amount"] / 100
