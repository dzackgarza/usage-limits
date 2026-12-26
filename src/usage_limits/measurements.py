"""Collector interpretation of Claude subscription measurements."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from usage_limits.contracts import SavedResets
from usage_limits.table import UsageRow, reported_percent

if TYPE_CHECKING:
    from usage_limits.providers.claude import ClaudeLimitEntry, ClaudeUsageResponse

CLAUDE_USAGE_URL = "https://claude.ai/settings/usage"


def saved_resets(raw: ClaudeUsageResponse, *, at: datetime) -> SavedResets:
    block = raw["cedar_ember"]
    assert block is not None, "Claude usage response omitted reset inventory"
    if not block["eligible"]:
        reason = block["ineligible_reason"]
        if reason != "no_grant":
            raise ValueError(f"Claude reset inventory unavailable: {reason}")
        assert not block["grants"]
        return SavedResets(
            available_count=0, applicable_now_count=0, usage_url=CLAUDE_USAGE_URL
        )

    active = [
        grant
        for grant in block["grants"]
        if not grant["paused"]
        and datetime.fromisoformat(grant["starts_at"])
        <= at
        < datetime.fromisoformat(grant["ends_at"])
    ]
    return SavedResets(
        available_count=sum(grant["resets_left"] for grant in active),
        applicable_now_count=sum(
            grant["resets_left"] for grant in active if grant["usable_now"]
        ),
        usage_url=CLAUDE_USAGE_URL,
    )


def to_rows(raw: ClaudeUsageResponse) -> list[UsageRow]:
    limits = raw["limits"]
    rows: list[UsageRow] = []
    for entry in limits:
        label = _limit_label(entry)
        scope = entry["scope"]
        rows.append(
            UsageRow(
                identifier=label,
                pct_used=reported_percent(entry["percent"]),
                reset_at=_parse_dt(entry["resets_at"]),
                model=None
                if scope is None or scope["model"] is None
                else scope["model"]["display_name"],
            )
        )

    spend_limit = raw["iguana_necktie"]
    if spend_limit is not None:
        limit_dollars = spend_limit["limit_dollars"]
        if limit_dollars is not None:
            label = f"Claude (API Spend ${int(limit_dollars)})"
        else:
            label = "Claude (API Spend)"
        rows.append(
            UsageRow(
                identifier=label,
                pct_used=reported_percent(spend_limit["utilization"]),
                reset_at=_parse_dt(spend_limit["resets_at"]),
            )
        )

    return rows


def _limit_label(entry: ClaudeLimitEntry) -> str:
    """Build a human-readable label from a limits-array entry."""
    scope = entry["scope"]
    if scope is not None and scope["model"] is not None:
        model_name = scope["model"]["display_name"]
        if model_name is not None:
            return f"Claude ({model_name})"
    group = entry["group"]
    return f"Claude ({group})"


def _parse_dt(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC)
