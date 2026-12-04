"""Provider normalization test for Trae.

Exercises the fetch_raw -> to_rows pipeline against the live API.
The Trae provider reads encrypted auth from storage.json,
decrypts it using ByteCrypto (AES-128-CBC), and calls the
ide_user_ent_usage endpoint to get per-plan quota data.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from usage_limits.providers.trae import TraeProvider, TraeUsageResponse


@pytest.mark.live
def test_trae_live_api() -> None:
    """Trae fetch_raw + to_rows against live API must produce valid rows."""
    provider = TraeProvider()
    raw = provider.fetch_raw()
    rows = provider.to_rows(raw)

    assert len(raw["user_entitlement_pack_list"]) >= 1

    assert rows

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


@pytest.mark.parametrize("code", [0, 1])
def test_trae_empty_entitlement_inventory_fails(code: int) -> None:
    """An empty or failed entitlement response cannot prove available quota."""
    with pytest.raises(ValueError):
        TraeProvider().to_rows({"code": code, "user_entitlement_pack_list": []})


def test_trae_entitlement_without_reportable_quota_fails() -> None:
    """The legacy entitlement structure alone does not certify any metered usage."""
    raw: TraeUsageResponse = {
        "code": 0,
        "user_entitlement_pack_list": [
            {
                "product_type": 0,
                "status": 1,
                "entitlement_base_info": {
                    "product_type": 0,
                    "quota": {"basic_usage_limit": 0, "bonus_usage_limit": 0},
                    "end_time": 1748044800,
                    "product_extra": {"subscription_extra": None},
                },
                "usage": {
                    "basic_usage_amount": 0,
                    "bonus_usage_amount": 0,
                    "is_flash_consuming": False,
                    "pay_go_amount": 0,
                },
                "next_billing_time": 0,
            }
        ],
    }
    with pytest.raises(ValueError):
        TraeProvider().to_rows(raw)
