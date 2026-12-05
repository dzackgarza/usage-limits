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

import pytest

from usage_limits.auth.store import CredentialStore
from usage_limits.base import ProviderAccount
from usage_limits.providers.agy_secret import AgySecretPoolAccount
from usage_limits.providers.antigravity import AntigravityAccount
from usage_limits.registry import collect_all

FIXTURE_DIR = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("account_class", [AntigravityAccount, AgySecretPoolAccount])
@pytest.mark.parametrize("remaining", [-0.01, 1.01, True])
def test_invalid_quota_fraction_is_not_clamped_to_real_usage(
    account_class: type[AntigravityAccount], remaining: float | bool
) -> None:
    raw = json.loads(
        (FIXTURE_DIR / "antigravity-quota-summary-pooled.json").read_text()
    )
    raw["groups"][0]["buckets"][0]["remainingFraction"] = remaining
    with pytest.raises(ValueError):
        account_class("test@example.com").to_rows(raw)


@pytest.mark.parametrize("account_class", [AntigravityAccount, AgySecretPoolAccount])
def test_empty_quota_inventory_is_not_a_successful_report(
    account_class: type[AntigravityAccount],
) -> None:
    with pytest.raises(ValueError):
        account_class("test@example.com").to_rows({"groups": []})


def test_antigravity_pooled_surfaces_exhausted_weekly_pool() -> None:
    """Real pooled-quota response: an exhausted weekly pool renders as 100% used.

    Regression: the provider previously posted an empty
    ``retrieveUserQuotaSummary`` request, which reported every model as
    available while agy's project-scoped quota summary reported the exhausted
    Claude/GPT pool. The disabled 5h window inherits the binding weekly
    limit rather than its own raw remainingFraction.
    """
    provider = AntigravityAccount(account_id="test@example.com")
    raw = json.loads(
        (FIXTURE_DIR / "antigravity-quota-summary-pooled.json").read_text()
    )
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
    raw = json.loads(
        (FIXTURE_DIR / "antigravity-quota-summary-permodel.json").read_text()
    )
    rows = provider.to_rows(raw)
    ids = {r.identifier for r in rows}

    assert "Gemini 3.5 Flash (High)" in ids
    assert "Claude Sonnet 4.6 (Thinking)" in ids
    assert "GPT-OSS 120B (Medium)" in ids
    assert all(r.pct_used == 0 for r in rows)


def test_antigravity_quota_summary_request_uses_load_code_assist_project() -> None:
    """The quota summary request is scoped by the project returned from loadCodeAssist."""
    assert AntigravityAccount._quota_summary_request(
        {"cloudaicompanionProject": "speedy-ally-1jts2"}
    ) == {"project": "speedy-ally-1jts2"}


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
    raw = json.loads(
        (FIXTURE_DIR / "antigravity-quota-summary-pooled.json").read_text()
    )
    rows = provider.to_rows(raw)
    avail = {a.name: a for a in provider.availability(rows)}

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
