"""OpenMath provider tests against captured and live API responses."""

from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import cast

import pytest

from tests.http_replay import Exchange, replay, run_in_home
from usage_limits.providers.openmath import OpenMathProvider, OpenMathUsageResponse

FIXTURE = Path(__file__).parent / "fixtures" / "openmath_usage.json"


def _assert_captured_usage(expected: str) -> None:
    provider = OpenMathProvider()
    rows = provider.to_rows(provider.fetch_raw())

    assert [
        [
            row.identifier,
            row.pct_used,
            row.reset_at.isoformat() if row.reset_at else None,
        ]
        for row in rows
    ] == json.loads(expected)


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        (
            "openmath_usage.json",
            [
                ("OpenMath (5h)", 24, "2026-11-03T21:22:48+00:00"),
                ("OpenMath (7d)", 92, "2026-11-10T06:22:45+00:00"),
            ],
        ),
        (
            "openmath_usage_20261206.json",
            [
                ("OpenMath (5h)", 0, None),
                ("OpenMath (7d)", 100, "2026-12-12T06:15:03+00:00"),
            ],
        ),
    ],
)
def test_openmath_captured_response_normalizes_usage(
    tmp_path: Path, fixture: str, expected: list[tuple[str, int, str | None]]
) -> None:
    """Authenticated usage captures and December 6, 2026 orgs capture (id/name redacted)."""
    token = secrets.token_hex(16)
    raw = json.loads(FIXTURE.with_name(fixture).read_text())
    orgs = json.loads(FIXTURE.with_name("openmath_orgs_20261206.json").read_text())
    with replay(
        Exchange("POST", "/v1/orgs", 200, orgs),
        Exchange("POST", "/v1/org_model_usage", 200, raw),
    ) as (origin, received):
        config = tmp_path / ".config/usage-limits/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(
            f'[openmath]\norgs_url = "{origin}/v1/orgs"\n'
            f'api_url = "{origin}/v1/org_model_usage"\n'
        )
        run_in_home(
            tmp_path,
            __name__,
            "_assert_captured_usage",
            json.dumps(expected),
            environment={"OPENMATH_SESSION_TOKEN": token},
        )
        assert [request.headers["authorization"] for request in received] == [
            f"Bearer {token}"
        ] * 2
        assert [json.loads(request.body) for request in received] == [
            {},
            {"team": "team-example"},
        ]


@pytest.mark.live
def test_openmath_live_fetch_normalizes_usage() -> None:
    provider = OpenMathProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    assert {row.identifier for row in rows} == {"OpenMath (5h)", "OpenMath (7d)"}
    for window, row in zip(raw["windows"], rows, strict=True):
        assert row.pct_used == round(100 * window["spent_usd"] / window["limit_usd"])
        if window["resets_at"] is None:
            assert row.reset_at is None
        else:
            assert row.reset_at == datetime.fromisoformat(
                window["resets_at"].replace("Z", "+00:00")
            )


def test_openmath_missing_spend_fails_instead_of_reporting_zero() -> None:
    raw = json.loads(FIXTURE.read_text())
    del raw["windows"][0]["spent_usd"]

    with pytest.raises(KeyError):
        OpenMathProvider().to_rows(cast(OpenMathUsageResponse, raw))


@pytest.mark.parametrize("indices", [[], [0], [1], [0, 0], [0, 1, 1]])
def test_openmath_requires_one_of_each_quota_window(indices: list[int]) -> None:
    """A truncated or duplicate window inventory cannot certify account usage."""
    raw = json.loads(FIXTURE.read_text())
    raw["windows"] = [raw["windows"][index] for index in indices]
    with pytest.raises(ValueError):
        OpenMathProvider().to_rows(cast(OpenMathUsageResponse, raw))
