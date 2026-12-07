"""Provider normalization test for Trae.

Exercises the fetch_raw -> to_rows pipeline against the live API.
The Trae provider reads encrypted auth from storage.json,
decrypts it using ByteCrypto (AES-128-CBC), and calls the
ide_user_ent_usage endpoint to get per-plan quota data.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from shutil import copyfile

import pytest
import requests

from tests.http_replay import Exchange, replay, run_in_home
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


def _assert_trae_http_401() -> None:
    provider = TraeProvider()
    assert provider.get_access_token() == "fixture"
    with pytest.raises(requests.HTTPError) as error:
        provider.fetch_raw()
    assert error.value.response is not None
    assert error.value.response.status_code == 401
    assert error.value.response.json()["code"] == 1001


def _assert_trae_captured_usage() -> None:
    provider = TraeProvider()
    raw = provider.fetch_raw()
    (row,) = provider.to_rows(raw)
    assert (row.identifier, row.pct_used, row.reset_at) == (
        "Trae (30d)",
        0,
        datetime(2026, 11, 1, tzinfo=UTC),
    )


def test_trae_captured_international_usage(tmp_path: Path) -> None:
    """Authenticated October 15, 2026 v1 capture; $0.00059 used of $1.

    https://github.com/misakano7545/traework2api-panel/blob/caa7c62095a6e90a8f34b1d92b6e91f4a536f2cc/internal/upstream/testdata/ent_usage-intl.json
    Only already-redacted account and entitlement IDs are omitted.
    """
    fixtures = Path(__file__).parent / "fixtures"
    raw = json.loads((fixtures / "trae-usage-intl.json").read_text())
    storage = tmp_path / ".config/Trae/User/globalStorage/storage.json"
    storage.parent.mkdir(parents=True)
    copyfile(fixtures / "trae-storage-sg.json", storage)
    exchange = Exchange("POST", "/trae/api/v1/pay/ide_user_ent_usage", 200, raw)
    with replay(exchange) as (origin, received):
        config = tmp_path / ".config/usage-limits/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'[trae.region_origins]\nSG = "{origin}"\n')
        run_in_home(tmp_path, __name__, "_assert_trae_captured_usage")
        (request,) = received
        assert request.headers["Authorization"] == "Cloud-IDE-JWT fixture"
        assert json.loads(request.body) == {"require_usage": True}


@pytest.mark.parametrize(("fixture", "region"), [("sg", "SG"), ("legacy", "US")])
def test_trae_routes_storage_and_propagates_auth_failure(
    tmp_path: Path, fixture: str, region: str
) -> None:
    """Replay identical HTTP 401 responses captured from SG and US on December 5, 2026."""
    storage = tmp_path / ".config/Trae/User/globalStorage/storage.json"
    storage.parent.mkdir(parents=True)
    copyfile(Path(__file__).parent / f"fixtures/trae-storage-{fixture}.json", storage)
    payload = {
        "code": 1001,
        "is_dollar_usage_billing": False,
        "is_pay_freshman": False,
        "message": (
            "We're sorry, but we are not able to authenticate you. If you continue "
            "to experience issues, please contact our support team for assistance."
        ),
        "user_entitlement_pack_list": [],
    }
    exchange = Exchange("POST", "/trae/api/v1/pay/ide_user_ent_usage", 401, payload)
    with replay(exchange) as (origin, received):
        config = tmp_path / ".config/usage-limits/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'[trae.region_origins]\n{region} = "{origin}"\n')
        run_in_home(tmp_path, __name__, "_assert_trae_http_401")
        (request,) = received
        assert request.headers["Authorization"] == "Cloud-IDE-JWT fixture"
        assert json.loads(request.body) == {"require_usage": True}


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


def test_trae_codeless_envelope_requires_dollar_billing() -> None:
    """Removing the captured billing discriminator cannot establish valid usage."""
    fixture = Path(__file__).parent / "fixtures/trae-usage-intl.json"
    raw = json.loads(fixture.read_text())
    raw["is_dollar_usage_billing"] = False
    with pytest.raises(ValueError):
        TraeProvider().to_rows(raw)
    del raw["is_dollar_usage_billing"]
    with pytest.raises(KeyError):
        TraeProvider().to_rows(raw)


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
