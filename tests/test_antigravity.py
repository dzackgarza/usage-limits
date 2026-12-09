"""Provider normalization tests for Antigravity.

Uses captured real project-scoped ``retrieveUserQuotaSummary`` responses to exercise the
``fetch_raw`` -> ``to_rows`` -> ``availability`` pipeline.

The enforced quota source is ``loadCodeAssist`` followed by
``retrieveUserQuotaSummary`` with the returned project string. An empty summary
request returns a misleading per-model/all-available view for exhausted accounts.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from usage_limits.auth.store import CredentialStore
from usage_limits.base import ProviderAccount
from usage_limits.contracts import CreditBalance
from usage_limits.providers.antigravity import (
    AntigravityAccount,
    AntigravityRaw,
    LoadCodeAssistResponse,
    antigravity_raw,
)
from usage_limits.registry import collect_all

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def captured_load_code_assist() -> LoadCodeAssistResponse:
    return cast(
        LoadCodeAssistResponse,
        json.loads((FIXTURE_DIR / "antigravity-load-code-assist.json").read_text()),
    )


def captured_raw(summary_fixture: str) -> AntigravityRaw:
    summary = json.loads((FIXTURE_DIR / summary_fixture).read_text())
    return antigravity_raw(captured_load_code_assist(), summary)


def test_antigravity_pooled_surfaces_exhausted_weekly_pool() -> None:
    """Real pooled-quota response: an exhausted weekly pool renders as 100% used.

    Regression: the provider previously posted an empty
    ``retrieveUserQuotaSummary`` request, which reported every model as
    available while agy's project-scoped quota summary reported the exhausted
    Claude/GPT pool. The disabled 5h window inherits the binding weekly
    limit rather than its own raw remainingFraction.
    """
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-pooled.json")
    rows = provider.to_rows(raw)
    by_id = {r.identifier: r for r in rows}

    assert set(by_id) == {
        "Gemini Models (Weekly)",
        "Gemini Models (5h)",
        "Claude and GPT models (Weekly)",
        "Claude and GPT models (5h)",
    }

    assert by_id["Gemini Models (Weekly)"].pct_used == 0
    assert by_id["Gemini Models (5h)"].pct_used == 0

    claude_weekly = by_id["Claude and GPT models (Weekly)"]
    assert claude_weekly.pct_used == 100
    assert claude_weekly.is_exhausted is True
    assert claude_weekly.reset_at == datetime(2026, 6, 28, 23, 55, 58, tzinfo=UTC)

    claude_5h = by_id["Claude and GPT models (5h)"]
    assert claude_5h.pct_used == 100
    assert claude_5h.reset_at == datetime(2026, 6, 28, 23, 55, 58, tzinfo=UTC)


def test_antigravity_permodel_shape() -> None:
    """Older per-model plans render one row per model label, all available here."""
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-permodel.json")
    rows = provider.to_rows(raw)
    ids = {r.identifier for r in rows}

    assert "Gemini 3.5 Flash (High)" in ids
    assert "Claude Sonnet 4.6 (Thinking)" in ids
    assert "GPT-OSS 120B (Medium)" in ids
    assert all(r.pct_used == 0 for r in rows)


def test_antigravity_quota_summary_request_uses_load_code_assist_project() -> None:
    """The quota summary request is scoped by the project returned from loadCodeAssist."""
    load = captured_load_code_assist()
    load["cloudaicompanionProject"] = "speedy-ally-1jts2"
    assert AntigravityAccount._quota_summary_request(load) == {
        "project": "speedy-ally-1jts2"
    }


@pytest.mark.live
def test_antigravity_load_code_assist_returns_project() -> None:
    """Every configured live account exposes the project needed for quota scoping."""
    accounts = AntigravityAccount.resolve_accounts()
    assert accounts, "Configure Antigravity accounts for live acceptance"
    for provider in accounts:
        raw = provider._load_code_assist(provider._request_headers())
        assert raw["cloudaicompanionProject"] != ""


def test_antigravity_availability_reflects_exhausted_pool() -> None:
    """availability() marks the exhausted Claude/GPT family unavailable, Gemini available."""
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-pooled.json")
    rows = provider.to_rows(raw)
    avail = {a.name: a for a in provider.availability(raw, rows)}

    assert avail["Antigravity: Gemini"].available_now is True
    assert avail["Antigravity: Claude/GPT"].available_now is False
    assert avail["Antigravity: Claude/GPT"].available_when == datetime(
        2026, 6, 28, 23, 55, 58, tzinfo=UTC
    )


@pytest.mark.live
def test_antigravity_fetch_raw_returns_data() -> None:
    """Live API test: fetch_raw must return the quota-summary groups, not raise."""
    accounts = AntigravityAccount.resolve_accounts()
    assert len(accounts) >= 1
    provider = accounts[0]
    raw = provider.fetch_raw()

    assert "groups" in raw
    assert len(raw["groups"]) >= 1
    for group in raw["groups"]:
        assert "buckets" in group
        for bucket in group["buckets"]:
            assert "remainingFraction" in bucket

    rows = provider.to_rows(raw)
    assert len(rows) >= 1
    for row in rows:
        assert not row.identifier.startswith("Antigravity")
        assert 0 <= row.pct_used <= 100


@pytest.mark.live
def test_antigravity_has_resolve_accounts_classmethod() -> None:
    """AntigravityAccount must expose a resolve_accounts classmethod."""
    assert hasattr(AntigravityAccount, "resolve_accounts")
    accounts = AntigravityAccount.resolve_accounts()
    assert len(accounts) >= 1
    for acc in accounts:
        assert isinstance(acc, ProviderAccount)
        assert acc.account_id != ""
        assert "@" in acc.account_id


@pytest.mark.live
def test_antigravity_produces_per_account_snapshots() -> None:
    """collect_all produces one snapshot per Antigravity account."""
    expected = set(CredentialStore().list_accounts("antigravity"))
    assert expected
    collection = collect_all(providers=["antigravity"])
    antigravity_snaps = [s for s in collection.providers if s.provider == "antigravity"]
    assert len(antigravity_snaps) == len(expected)
    assert {snap.account for snap in antigravity_snaps} == expected
    assert any(snap.status == "ok" and snap.rows for snap in antigravity_snaps)
    for snap in antigravity_snaps:
        assert snap.account is not None
        assert "@" in snap.account


def test_antigravity_credit_balance_from_captured_load_code_assist() -> None:
    """The captured response omits creditAmount (proto3 zero), so the balance is 0."""
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-pooled.json")

    assert provider.credit_balance(raw) == CreditBalance(
        label="AI credits", amount=0, minimum_for_use=50
    )


def test_antigravity_credit_balance_reads_present_amount() -> None:
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-pooled.json")
    raw["paid_tier"]["availableCredits"][0]["creditAmount"] = "1000"

    assert provider.credit_balance(raw).amount == 1000


def test_antigravity_raw_without_paid_tier_raises_key_error() -> None:
    load = json.loads((FIXTURE_DIR / "antigravity-load-code-assist.json").read_text())
    del load["paidTier"]
    summary = json.loads(
        (FIXTURE_DIR / "antigravity-quota-summary-pooled.json").read_text()
    )

    with pytest.raises(KeyError):
        antigravity_raw(load, summary)


def test_antigravity_credit_balance_without_google_one_entry_raises() -> None:
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-pooled.json")
    raw["paid_tier"]["availableCredits"][0]["creditType"] = "OTHER"

    with pytest.raises(ValueError):
        provider.credit_balance(raw)


def test_antigravity_credit_balance_without_minimum_raises_key_error() -> None:
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-pooled.json")
    entry = cast(dict[str, str], raw["paid_tier"]["availableCredits"][0])
    del entry["minimumCreditAmountForUsage"]

    with pytest.raises(KeyError):
        provider.credit_balance(raw)


def test_antigravity_credit_balance_with_renamed_amount_raises() -> None:
    provider = AntigravityAccount(account_id="test@example.com")
    raw = captured_raw("antigravity-quota-summary-pooled.json")
    entry = cast(dict[str, str], raw["paid_tier"]["availableCredits"][0])
    entry["balanceAmount"] = "1000"

    with pytest.raises(ValueError):
        provider.credit_balance(raw)


@pytest.mark.live
def test_antigravity_live_credit_balance_matches_load_code_assist() -> None:
    """SC-001: the snapshot balance equals the live loadCodeAssist entry."""
    (provider,) = AntigravityAccount.resolve_accounts()
    load = provider._load_code_assist(provider._request_headers())
    (entry,) = [
        c for c in load["paidTier"]["availableCredits"] if c["creditType"] == "GOOGLE_ONE_AI"
    ]
    balance = provider.credit_balance(provider.fetch_raw())

    assert balance.minimum_for_use == int(entry["minimumCreditAmountForUsage"])
    assert balance.amount == (int(entry["creditAmount"]) if "creditAmount" in entry else 0)
