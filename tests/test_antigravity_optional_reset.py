from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from usage_limits.providers.antigravity import (
    AntigravityAccount,
    AntigravityRaw,
    antigravity_raw,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def captured_raw(summary_fixture: str) -> AntigravityRaw:
    load = json.loads((FIXTURE_DIR / "antigravity-load-code-assist.json").read_text())
    summary = json.loads((FIXTURE_DIR / summary_fixture).read_text())
    return antigravity_raw(load, summary)


def test_optional_summary_reset_preserves_authoritative_gemini_windows() -> None:
    raw = captured_raw("antigravity-quota-summary-optional-reset.json")

    rows = AntigravityAccount(account_id="test@example.com").to_rows(raw)

    assert [(row.identifier, row.pct_used, row.reset_at) for row in rows] == [
        (
            "Gemini Models (5h)",
            63,
            datetime(2026, 11, 28, 13, 7, 12, tzinfo=UTC),
        ),
        (
            "Gemini Models (Weekly)",
            17,
            datetime(2026, 12, 5, 8, 7, 12, tzinfo=UTC),
        ),
        ("Claude and GPT models (5h)", 0, None),
        ("Claude and GPT models (Weekly)", 0, None),
    ]


def test_per_model_quota_does_not_fabricate_a_gemini_window() -> None:
    raw = captured_raw("antigravity-quota-summary-partial-legacy.json")

    rows = AntigravityAccount(account_id="test@example.com").to_rows(raw)

    assert [(row.identifier, row.pct_used, row.reset_at) for row in rows] == [
        ("Claude and GPT models (5h)", 0, None),
        ("Claude and GPT models (Weekly)", 0, None),
    ]
