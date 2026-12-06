import base64
import hashlib
import json
import os
import select
import secrets
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests

from tests.http_replay import Exchange, replay
from usage_limits.auth.oauth import LocalhostBrowserFlow


@pytest.mark.parametrize("rotation", [False, True])
def test_refresh_exchanges_real_form_and_preserves_rotation(rotation: bool) -> None:
    access = secrets.token_hex(16)
    rotated = secrets.token_hex(16)
    previous = secrets.token_hex(16)
    payload = {"access_token": access, "expires_in": 3600}
    if rotation:
        payload["refresh_token"] = rotated
    with replay(Exchange("POST", "/token", 200, payload)) as (origin, received):
        flow = LocalhostBrowserFlow(
            client_id="test_client",
            client_secret="test_secret",
            scopes=[],
            auth_url=origin + "/authorize",
            token_url=origin + "/token",
        )
        before = datetime.now(UTC)
        result = flow.refresh(previous)
        after = datetime.now(UTC)
        assert result["access_token"] == access
        expiry = result["expires_at"]
        assert expiry is not None
        assert (
            before + timedelta(hours=1)
            <= datetime.fromisoformat(expiry)
            <= (after + timedelta(hours=1))
        )
        assert result["new_refresh_token"] == (rotated if rotation else None)
        assert urllib.parse.parse_qs(received[0].body.decode()) == {
            "grant_type": ["refresh_token"],
            "refresh_token": [previous],
            "client_id": ["test_client"],
            "client_secret": ["test_secret"],
        }


def test_refresh_missing_keys_raises_keyerror() -> None:
    with replay(Exchange("POST", "/token", 200, {"expires_in": 3600})) as (origin, _):
        flow = LocalhostBrowserFlow(
            client_id="test_client",
            client_secret="test_secret",
            scopes=[],
            auth_url=origin + "/authorize",
            token_url=origin + "/token",
        )
        with pytest.raises(KeyError):
            flow.refresh(secrets.token_hex(16))


def _authorization_url(process: subprocess.Popen[bytes]) -> str:
    assert process.stderr is not None
    deadline = time.monotonic() + 10
    output = b""
    prefix = b"Please open this URL in your browser to authorize:\n"
    while prefix not in output or b"\n" not in output.split(prefix, 1)[1]:
        remaining = deadline - time.monotonic()
        assert remaining > 0, output.decode(errors="replace")
        ready, _, _ = select.select([process.stderr], [], [], remaining)
        assert ready, output.decode(errors="replace")
        chunk = os.read(process.stderr.fileno(), 4096)
        assert chunk, output.decode(errors="replace")
        output += chunk
    return output.split(prefix, 1)[1].splitlines()[0].decode()


def _callback_parameters(url: str, callback_path: str) -> dict[str, list[str]]:
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    assert parsed.path == "/authorize"
    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["test_client"]
    assert query["scope"] == ["read write"]
    assert "access_type" not in query and "prompt" not in query
    assert query["code_challenge_method"] == ["S256"]
    redirect = urllib.parse.urlparse(query["redirect_uri"][0])
    assert (redirect.scheme, redirect.hostname, redirect.path) == (
        "http",
        "127.0.0.1",
        callback_path,
    )
    assert redirect.port is not None
    return query


def _assert_code_exchange(
    request_body: bytes, query: dict[str, list[str]], code: str
) -> None:
    body = urllib.parse.parse_qs(request_body.decode())
    assert body["grant_type"] == ["authorization_code"]
    assert body["code"] == [code]
    assert body["client_id"] == ["test_client"]
    assert body["client_secret"] == ["test_secret"]
    assert body["redirect_uri"] == query["redirect_uri"]
    challenge = (
        base64.urlsafe_b64encode(
            hashlib.sha256(body["code_verifier"][0].encode()).digest()
        )
        .decode()
        .rstrip("=")
    )
    assert query["code_challenge"] == [challenge]


@contextmanager
def _login_process(
    tmp_path: Path, origin: str, callback_path: str
) -> Iterator[subprocess.Popen[bytes]]:
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            """
import json, sys
from usage_limits.auth.oauth import LocalhostBrowserFlow
flow = LocalhostBrowserFlow(
    client_id="test_client", client_secret="test_secret", scopes=["read", "write"],
    auth_url=sys.argv[1] + "/authorize", token_url=sys.argv[1] + "/token",
    callback_path=sys.argv[2],
    use_pkce=True, open_browser=False, access_type=None, prompt=None,
)
print(json.dumps(flow.login()))
""",
            origin,
            callback_path,
        ],
        env={
            "HOME": str(tmp_path),
            "PATH": os.environ["PATH"],
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


@pytest.mark.parametrize("callback_path", ["/oauth2callback", "/auth/callback"])
def test_login_real_callback_and_pkce(tmp_path: Path, callback_path: str) -> None:
    access, refresh, code = (secrets.token_hex(16) for _ in range(3))
    exchange = Exchange(
        "POST",
        "/token",
        200,
        {
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": 3600,
        },
    )
    with replay(exchange) as (origin, received):
        with _login_process(tmp_path, origin, callback_path) as process:
            query = _callback_parameters(_authorization_url(process), callback_path)
            params = {"state": query["state"][0], "code": code}
            unrelated = urllib.parse.urljoin(query["redirect_uri"][0], "/favicon.ico")
            assert requests.get(unrelated, timeout=5).status_code == 404
            assert requests.get(unrelated, params=params, timeout=5).status_code == 404
            assert received == []
            resp = requests.get(query["redirect_uri"][0], params=params, timeout=5)
            assert resp.status_code == 200
            stdout, stderr = process.communicate(timeout=10)
            assert "Authentication Successful" in resp.text
            assert process.returncode == 0, stderr
            result = json.loads(stdout)
            assert result["access_token"] == access
            assert result["refresh_token"] == refresh
            assert result["email"] == "unknown"
            _assert_code_exchange(received[0].body, query, code)


@pytest.mark.parametrize(
    ("callback", "denied"),
    [
        ("wrong_state", False),
        ("missing_state", False),
        ("missing_code", False),
        ("wrong_state", True),
        ("missing_state", True),
        ("valid_state", True),
    ],
)
def test_login_rejects_invalid_callbacks_without_exchange(
    tmp_path: Path, callback: str, denied: bool
) -> None:
    code = secrets.token_hex(16)
    with replay() as (origin, received):
        with _login_process(tmp_path, origin, "/oauth2callback") as process:
            query = _callback_parameters(_authorization_url(process), "/oauth2callback")
            params = {"state": query["state"][0]}
            if denied:
                params["error"] = "access_denied"
            elif callback != "missing_code":
                params["code"] = code
            if callback == "wrong_state":
                params["state"] = "wrong-state"
            elif callback == "missing_state":
                del params["state"]
            resp = requests.get(query["redirect_uri"][0], params=params, timeout=5)
            assert resp.status_code == 200
            _, stderr = process.communicate(timeout=10)
            expected, error = {
                "missing_code": ("No code received", b"No code or error received"),
                "wrong_state": ("Invalid state", b"Invalid state parameter"),
                "missing_state": ("Invalid state", b"Invalid state parameter"),
                "valid_state": ("Authentication Failed", b"access_denied"),
            }[callback]
            assert expected in resp.text
            assert process.returncode != 0
            assert error in stderr
            assert received == []


@pytest.mark.live
def test_codex_authorize_url_resolves_correctly_on_live_openai(tmp_path: Path) -> None:
    """Validate the URL emitted by the real CLI, not a reconstruction in the test."""
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen(
        [sys.executable, "-m", "usage_limits", "login", "codex"],
        cwd=root,
        env={
            "HOME": str(tmp_path),
            "PATH": os.environ["PATH"],
            "PYTHONPATH": str(root / "src"),
            "BROWSER": "true",
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            auth_url = _authorization_url(process)
            parsed = urllib.parse.urlparse(auth_url)
            assert (parsed.scheme, parsed.netloc, parsed.path) == (
                "https",
                "auth.openai.com",
                "/oauth/authorize",
            )
            query = urllib.parse.parse_qs(parsed.query)
            assert query["redirect_uri"] == ["http://localhost:1455/auth/callback"]
            assert query["code_challenge_method"] == ["S256"]
            resp = requests.get(auth_url, timeout=10)
            assert resp.headers.get("cf-mitigated") != "challenge", (
                "Cloudflare challenge prevented validation of the live authorization URL"
            )
            assert "error" not in resp.url
            assert "authorize_hydra_invalid_request" not in resp.text
            assert resp.status_code == 200
            callback = requests.get(
                query["redirect_uri"][0],
                params={"error": "access_denied", "state": query["state"][0]},
                timeout=5,
            )
            callback.raise_for_status()
            assert "Authentication Failed" in callback.text
            _, stderr = process.communicate(timeout=5)
            assert process.returncode != 0
            assert b"access_denied" in stderr
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def test_refresh_json_error_surfaces_response_body() -> None:
    previous = secrets.token_hex(16)
    with replay(
        Exchange(
            "POST",
            "/token",
            400,
            {
                "error": "invalid_grant",
                "error_description": "Refresh token expired",
            },
        )
    ) as (origin, received):
        flow = LocalhostBrowserFlow(
            client_id="test_client",
            client_secret=None,
            scopes=[],
            auth_url=origin + "/authorize",
            token_url=origin + "/token",
            token_encoding="json",
        )
        with pytest.raises(requests.HTTPError, match="Refresh token expired"):
            flow.refresh(previous)
        assert json.loads(received[0].body) == {
            "grant_type": "refresh_token",
            "refresh_token": previous,
            "client_id": "test_client",
        }
