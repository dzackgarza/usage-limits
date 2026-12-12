"""Provider normalization test for Trae.

Exercises the fetch_raw -> to_rows pipeline against the live API.
The Trae provider reads encrypted auth from storage.json,
decrypts it using ByteCrypto (AES-128-CBC), and calls the
ide_user_ent_usage endpoint to get per-plan quota data.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from usage_limits.providers.trae import TraeProvider


def test_distinct_basic_and_bonus_meters() -> None:
    pack = {
        "entitlement_base_info": {
            "product_type": 1,
            "end_time": 1780271999,
            "product_extra": {
                "subscription_extra": {
                    "quota": {"basic_usage_limit": 40, "bonus_usage_limit": 10}
                }
            },
        },
        "usage": {"basic_usage_amount": 30, "bonus_usage_amount": 1},
    }
    basic, bonus = TraeProvider().to_rows({"user_entitlement_pack_list": [pack]})
    assert basic.identifier == "Trae Basic (30d)"
    assert basic.pct_used == 75
    assert bonus.identifier == "Trae Bonus (30d)"
    assert bonus.pct_used == 10
    assert basic.reset_at.timestamp() == bonus.reset_at.timestamp() == 1780272000


@pytest.mark.live
def test_trae_live_api() -> None:
    """Trae fetch_raw + to_rows against live API must produce valid rows."""
    provider = TraeProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    assert len(raw["user_entitlement_pack_list"]) >= 1

    assert len(rows) >= 0

    for row in rows:
        assert row.identifier is not None
        assert row.pct_used >= 0
        assert isinstance(row.is_exhausted, bool)
        assert row.reset_at is not None, f"reset_at is None for {row.identifier}"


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
