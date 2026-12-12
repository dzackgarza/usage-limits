"""Trae measurement normalization and local authentication-routing tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from usage_limits.providers.trae import TraeProvider, TraeUsageResponse


def test_captured_basic_usage_and_disabled_bonus_meter() -> None:
    """Authenticated capture: $0.00059 basic usage, no bonus quota.

    Source: https://github.com/misakano7545/traework2api-panel/blob/caa7c62095a6e90a8f34b1d92b6e91f4a536f2cc/internal/upstream/testdata/ent_usage-intl.json
    """
    fixture = Path(__file__).parent / "fixtures/trae-usage-intl.json"
    raw = cast(TraeUsageResponse, json.loads(fixture.read_text()))

    (row,) = TraeProvider().to_rows(raw)

    assert (row.identifier, row.pct_used, row.reset_at, row.is_exhausted) == (
        "Trae Basic (30d)",
        1,
        datetime(2026, 11, 1, tzinfo=UTC),
        False,
    )


def test_trae_routes_current_storage_to_account_region() -> None:
    """Redacted current Singapore auth record, encrypted with the real format."""
    provider = TraeProvider()
    provider.state_db = Path(__file__).parent / "fixtures/trae-storage-sg.json"
    assert provider.get_access_token() == "fixture"
    assert provider.get_api_origin() == "https://growsg-normal.trae.ai"


def test_trae_routes_legacy_storage_to_account_region() -> None:
    provider = TraeProvider()
    provider.state_db = Path(__file__).parent / "fixtures/trae-storage-legacy.json"
    assert provider.get_api_origin() == "https://growva-normal.trae.ai"


def test_trae_rejects_unknown_host_before_network_request() -> None:
    provider = TraeProvider()
    provider.state_db = Path(__file__).parent / "fixtures/trae-storage-unknown.json"
    with pytest.raises(ValueError):
        provider.fetch_raw()


def test_trae_rejects_nonstring_token_before_network_request() -> None:
    provider = TraeProvider()
    provider.state_db = (
        Path(__file__).parent / "fixtures/trae-storage-invalid-token.json"
    )
    with pytest.raises(TypeError):
        provider.fetch_raw()
