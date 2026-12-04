"""Tests for OpenAI Codex provider.

Proves correct parsing of WHAM usage responses and correct persistence of
rotated OAuth refresh tokens during 401 token refresh.
"""

from __future__ import annotations

import os
import subprocess
import sys
import urllib.parse
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from usage_limits.auth.store import CredentialStore, StoredCredential
from tests.http_replay import Exchange, replay
from usage_limits.auth.oauth import OAuthReauthRequiredError
from usage_limits.providers.codex import CodexProvider, WhamUsageResponse
from usage_limits.registry import collect_all


@pytest.mark.live
def test_codex_live_collection_returns_usage_rows_for_configured_accounts() -> None:
    """Match configured accounts exactly and prove at least one usable collection."""
    expected = (
        set(CredentialStore().list_accounts("codex")) - CodexProvider.inactive_accounts
    )
    assert expected, "Configure at least one active Codex account for live acceptance"
    collection = collect_all(providers=["codex"])
    snapshots = {snapshot.account: snapshot for snapshot in collection.providers}

    assert len(collection.providers) == len(expected)
    assert set(snapshots) == expected
    assert any(snapshot.status == "ok" for snapshot in snapshots.values())
    for _account, snapshot in snapshots.items():
        if snapshot.status == "ok":
            assert snapshot.errors == []
            identifiers = {row.identifier for row in snapshot.rows}
            assert any(i in identifiers for i in ["Codex (5h)", "Codex (7d)"])
        else:
            assert snapshot.rows == []
            assert len(snapshot.errors) >= 1
            assert snapshot.errors[0].type == "oauthreauthrequirederror"


def test_codex_to_rows_parses_wham_windows() -> None:
    """to_rows produces separate rows for 5h and 7d windows with correct pct_used."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 15.4,
                "reset_at": 1718712345,
            },
            "secondary_window": {
                "used_percent": 65.6,
                "reset_at": 1718798765,
            },
        }
    }
    rows = provider.to_rows(raw)

    assert len(rows) == 2
    assert rows[0].identifier == "Codex (5h)"
    assert rows[0].pct_used == 15
    assert rows[0].reset_at is not None

    assert rows[1].identifier == "Codex (7d)"
    assert rows[1].pct_used == 66
    assert rows[1].reset_at is not None


def test_codex_saved_resets_from_wham_response() -> None:
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {"used_percent": 20.0, "reset_at": 1718712345},
            "secondary_window": {"used_percent": 30.0, "reset_at": 1718798765},
        },
        "rate_limit_reset_credits": {
            "available_count": 1,
            "applicable_available_count": 0,
        },
    }

    resets = provider.saved_resets(raw, at=datetime(2026, 11, 4, tzinfo=UTC))

    assert resets.available_count == 1
    assert resets.applicable_now_count == 0
    assert resets.usage_url == "https://chatgpt.com/settings/usage"


def test_codex_to_rows_handles_missing_secondary_window() -> None:
    """to_rows handles cases where secondary window is missing from upstream."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 30.0,
                "reset_at": None,
            },
            "secondary_window": None,
        }
    }
    rows = provider.to_rows(raw)

    assert len(rows) == 1
    assert rows[0].identifier == "Codex (5h)"
    assert rows[0].pct_used == 30
    assert rows[0].reset_at is None


def test_codex_to_rows_parses_wham_windows_prolite() -> None:
    """to_rows produces a single 7d row for prolite standard model
    when secondary window is missing.
    """
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 2.0,
                "reset_at": 1784488523,
                "limit_window_seconds": 604800,
            },
            "secondary_window": None,
        }
    }
    rows = provider.to_rows(raw)

    assert len(rows) == 1
    assert rows[0].identifier == "Codex (7d)"
    assert rows[0].pct_used == 2


def test_codex_to_rows_handles_null_additional_rate_limits() -> None:
    """to_rows accepts the live WHAM shape where no extra model bucket is null."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 41.0,
                "reset_at": 1782715196,
                "limit_window_seconds": 18000,
                "reset_after_seconds": 15200,
            },
            "secondary_window": {
                "used_percent": 29.0,
                "reset_at": 1783295537,
                "limit_window_seconds": 604800,
                "reset_after_seconds": 595541,
            },
        },
        "additional_rate_limits": None,
    }

    rows = provider.to_rows(raw)

    assert [row.identifier for row in rows] == ["Codex (5h)", "Codex (7d)"]
    assert [row.pct_used for row in rows] == [41, 29]


def test_codex_to_rows_includes_additional_spark_bucket() -> None:
    """to_rows parses the Codex Spark additional window as its own two rows."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 15.4,
                "reset_at": 1718712345,
            },
            "secondary_window": {
                "used_percent": 65.6,
                "reset_at": 1718798765,
            },
        },
        "additional_rate_limits": [
            {
                "limit_name": "GPT-5.3-Codex-Spark",
                "metered_feature": "codex_bengalfox",
                "rate_limit": {
                    "primary_window": {
                        "used_percent": 18.0,
                        "reset_at": 1718720000,
                        "limit_window_seconds": 432000,
                    },
                    "secondary_window": {
                        "used_percent": 5.0,
                        "reset_at": 1718798765,
                        "limit_window_seconds": 604800,
                    },
                },
            }
        ],
    }
    rows = provider.to_rows(raw)

    assert len(rows) == 4
    assert rows[2].identifier == "Codex Spark (5d)"
    assert rows[2].pct_used == 18
    assert rows[3].identifier == "Codex Spark (7d)"
    assert rows[3].pct_used == 5


def test_codex_should_anchor_zero_codex_5h_with_weekly_capacity() -> None:
    """Codex warmup fires only when the matching 5h bucket is empty and 7d is open."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 0.0,
                "reset_at": None,
            },
            "secondary_window": {
                "used_percent": 65.0,
                "reset_at": 1718798765,
            },
        }
    }
    rows = provider.to_rows(raw)

    assert provider.should_anchor(rows) is True


def test_codex_should_not_anchor_nonzero_5h_bucket() -> None:
    """Codex warmup does not fire once the 5h bucket has any visible usage."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 1.0,
                "reset_at": None,
            },
            "secondary_window": {
                "used_percent": 65.0,
                "reset_at": 1718798765,
            },
        }
    }
    rows = provider.to_rows(raw)

    assert provider.should_anchor(rows) is False


def test_codex_should_not_anchor_when_matching_weekly_bucket_exhausted() -> None:
    """Codex warmup does not fire when the matching 7d bucket is exhausted."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 0.0,
                "reset_at": None,
            },
            "secondary_window": {
                "used_percent": 100.0,
                "reset_at": 1718798765,
            },
        }
    }
    rows = provider.to_rows(raw)

    assert provider.should_anchor(rows) is False


def test_codex_should_anchor_zero_spark_5h_with_weekly_capacity() -> None:
    """Codex Spark 5h buckets use the same warmup rule as the main Codex bucket."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 25.0,
                "reset_at": 1718712345,
            },
            "secondary_window": {
                "used_percent": 100.0,
                "reset_at": 1718798765,
            },
        },
        "additional_rate_limits": [
            {
                "limit_name": "GPT-5.3-Codex-Spark",
                "metered_feature": "codex_bengalfox",
                "rate_limit": {
                    "primary_window": {
                        "used_percent": 0.0,
                        "reset_at": None,
                        "limit_window_seconds": 18000,
                    },
                    "secondary_window": {
                        "used_percent": 5.0,
                        "reset_at": 1718798765,
                        "limit_window_seconds": 604800,
                    },
                },
            }
        ],
    }
    rows = provider.to_rows(raw)

    assert provider.should_anchor(rows) is True


def test_codex_should_not_anchor_zero_spark_non_5h_bucket() -> None:
    """Only 5h rows trigger warmup; other Spark windows do not."""
    provider = CodexProvider(account_id="test@example.com")
    raw: WhamUsageResponse = {
        "rate_limit": {
            "primary_window": {
                "used_percent": 25.0,
                "reset_at": 1718712345,
            },
            "secondary_window": {
                "used_percent": 65.0,
                "reset_at": 1718798765,
            },
        },
        "additional_rate_limits": [
            {
                "limit_name": "GPT-5.3-Codex-Spark",
                "metered_feature": "codex_bengalfox",
                "rate_limit": {
                    "primary_window": {
                        "used_percent": 0.0,
                        "reset_at": None,
                        "limit_window_seconds": 432000,
                    },
                    "secondary_window": {
                        "used_percent": 5.0,
                        "reset_at": 1718798765,
                        "limit_window_seconds": 604800,
                    },
                },
            }
        ],
    }
    rows = provider.to_rows(raw)

    assert provider.should_anchor(rows) is False


def _run_isolated(home: Path, function: str) -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            f"from tests.test_codex import {function}; {function}()",
        ],
        env={"HOME": str(home), "PATH": os.environ["PATH"]},
        check=True,
        timeout=20,
    )


def _configure_replay(home: Path, origin: str) -> None:
    config = home / ".config/usage-limits/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(
        f'[codex]\napi_url = "{origin}/usage"\noauth_token_endpoint = "{origin}/token"\n'
    )


def _initial_credential() -> StoredCredential:
    return {
        "access_token": "old_access",
        "refresh_token": "old_refresh",
        "expires_at": None,
        "email": "test@example.com",
    }


def _refresh_rotates_credentials() -> None:
    store = CredentialStore()
    store.save("codex", "test@example.com", _initial_credential())
    raw = CodexProvider(account_id="test@example.com").fetch_raw()
    assert raw["rate_limit"]["primary_window"]["used_percent"] == 20.0
    saved = store.get("codex", "test@example.com")
    assert saved["access_token"] == "new_access"
    assert saved["refresh_token"] == "new_refresh"


def test_codex_store_refresh_persists_rotated_token(tmp_path: Path) -> None:
    with replay(
        Exchange("GET", "/usage", 401, {}),
        Exchange(
            "POST",
            "/token",
            200,
            {
                "access_token": "new_access",
                "refresh_token": "new_refresh",
                "expires_in": 3600,
            },
        ),
        Exchange(
            "GET",
            "/usage",
            200,
            {
                "rate_limit": {
                    "primary_window": {"used_percent": 20.0, "reset_at": None},
                    "secondary_window": None,
                }
            },
        ),
    ) as (origin, received):
        _configure_replay(tmp_path, origin)
        _run_isolated(tmp_path, "_refresh_rotates_credentials")
        assert received[0].headers["Authorization"] == "Bearer old_access"
        assert received[2].headers["Authorization"] == "Bearer new_access"
        body = urllib.parse.parse_qs(received[1].body.decode())
        assert body["grant_type"] == ["refresh_token"]
        assert body["refresh_token"] == ["old_refresh"]


def _refresh_marks_reauth() -> None:
    store = CredentialStore()
    store.save("codex", "test@example.com", _initial_credential())
    provider = CodexProvider(account_id="test@example.com")
    with pytest.raises(OAuthReauthRequiredError) as error:
        provider.fetch_raw()
    assert error.value.status_code == 401
    assert error.value.error_code == "refresh_token_invalidated"
    saved = store.get("codex", "test@example.com")
    assert saved["access_token"] == "old_access"
    assert saved["refresh_token"] == "old_refresh"
    assert saved["requires_reauth"] is True
    assert saved["reauth_error_code"] == "refresh_token_invalidated"
    assert saved["reauth_status_code"] == 401
    with pytest.raises(OAuthReauthRequiredError):
        provider.fetch_raw()


def test_codex_store_refresh_marks_invalidated_token_reauth_required(
    tmp_path: Path,
) -> None:
    with replay(
        Exchange("GET", "/usage", 401, {}),
        Exchange(
            "POST",
            "/token",
            401,
            {
                "error": {
                    "message": "Your session has ended. Please log in again.",
                    "type": "invalid_request_error",
                    "param": None,
                    "code": "refresh_token_invalidated",
                }
            },
        ),
    ) as (origin, received):
        _configure_replay(tmp_path, origin)
        _run_isolated(tmp_path, "_refresh_marks_reauth")
        assert len(received) == 2


def _test_codex_resolve_accounts_prefers_recent_login() -> None:
    """Recent store credentials are selected before older store entries."""

    store = CredentialStore()
    now = time.time()

    old_cred: StoredCredential = {
        "access_token": "old_access",
        "refresh_token": "old_refresh",
        "expires_at": "2026-06-18T12:00:00Z",
        "email": "alpha@example.com",
        "extra": {},
    }
    new_cred: StoredCredential = {
        "access_token": "new_access",
        "refresh_token": "new_refresh",
        "expires_at": "2026-06-18T12:00:00Z",
        "email": "zeta@example.com",
        "extra": {},
    }

    store.save("codex", "alpha@example.com", old_cred)
    store.save("codex", "zeta@example.com", new_cred)

    os.utime(
        store._credential_path("codex", "alpha@example.com"),
        (now - 7200, now - 7200),
    )
    os.utime(
        store._credential_path("codex", "zeta@example.com"),
        (now - 3600, now - 3600),
    )

    accounts = CodexProvider.resolve_accounts()
    assert [acct.account_id for acct in accounts] == [
        "zeta@example.com",
        "alpha@example.com",
    ]


def _test_codex_resolve_accounts_keeps_reauth_required_accounts_after_usable_accounts() -> (
    None
):
    """Reauth markers remain visible without becoming the default account."""

    store = CredentialStore()
    now = time.time()
    usable_cred: StoredCredential = {
        "access_token": "usable_access",
        "refresh_token": "usable_refresh",
        "expires_at": "2026-06-18T12:00:00Z",
        "email": "usable@example.com",
        "extra": {},
    }
    reauth_cred: StoredCredential = {
        "access_token": "reauth_access",
        "refresh_token": "reauth_refresh",
        "expires_at": "2026-06-18T12:00:00Z",
        "email": "reauth@example.com",
        "requires_reauth": True,
        "reauth_error_code": "refresh_token_invalidated",
        "reauth_status_code": 401,
        "reauth_at": "2026-06-29T06:00:00+00:00",
        "extra": {},
    }

    store.save("codex", "usable@example.com", usable_cred)
    store.save("codex", "reauth@example.com", reauth_cred)

    os.utime(
        store._credential_path("codex", "usable@example.com"),
        (now - 7200, now - 7200),
    )
    os.utime(
        store._credential_path("codex", "reauth@example.com"),
        (now, now),
    )

    accounts = CodexProvider.resolve_accounts()
    assert [acct.account_id for acct in accounts] == [
        "usable@example.com",
        "reauth@example.com",
    ]


def _test_codex_resolve_accounts_returns_empty_without_store() -> None:
    """With no stored credentials, usage-limits resolves no accounts."""
    _ = CredentialStore()

    accounts = CodexProvider.resolve_accounts()
    assert [acct.account_id for acct in accounts] == []


@pytest.mark.parametrize(
    "function",
    [
        "_test_codex_resolve_accounts_prefers_recent_login",
        "_test_codex_resolve_accounts_keeps_reauth_required_accounts_after_usable_accounts",
        "_test_codex_resolve_accounts_returns_empty_without_store",
    ],
)
def test_codex_resolve_accounts_in_isolated_home(tmp_path: Path, function: str) -> None:
    _run_isolated(tmp_path, function)
