import contextlib
import os
import threading
import time
import urllib.parse
from typing import Any

import pytest
import requests
import responses

from usage_limits.auth.oauth import LocalhostBrowserFlow


def test_refresh_success() -> None:
    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret="test_secret",
        scopes=[],
        auth_url="https://auth.example.com",
        token_url="https://token.example.com/token",
    )

    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.POST,
            "https://token.example.com/token",
            json={"access_token": "new_access_123", "expires_in": 3600},
            status=200,
        )

        result = flow.refresh("old_refresh_123")

        assert result["access_token"] == "new_access_123"
        assert result["expires_at"] is not None
        assert "T" in result["expires_at"]
        assert result["new_refresh_token"] is None

        assert len(rsps.calls) == 1
        req = rsps.calls[0].request
        body = urllib.parse.parse_qs(str(req.body))
        assert body["grant_type"][0] == "refresh_token"
        assert body["refresh_token"][0] == "old_refresh_123"
        assert body["client_id"][0] == "test_client"
        assert body["client_secret"][0] == "test_secret"


def test_refresh_success_rotating() -> None:
    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret="test_secret",
        scopes=[],
        auth_url="https://auth.example.com",
        token_url="https://token.example.com/token",
    )

    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.POST,
            "https://token.example.com/token",
            json={
                "access_token": "new_access_123",
                "refresh_token": "new_refresh_123",
                "expires_in": 3600,
            },
            status=200,
        )

        result = flow.refresh("old_refresh_123")

        assert result["access_token"] == "new_access_123"
        assert result["expires_at"] is not None
        assert "T" in result["expires_at"]
        assert result["new_refresh_token"] == "new_refresh_123"


def test_refresh_missing_keys_raises_keyerror() -> None:
    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret="test_secret",
        scopes=[],
        auth_url="https://auth.example.com",
        token_url="https://token.example.com/token",
    )

    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.POST,
            "https://token.example.com/token",
            json={"expires_in": 3600},
            status=200,
        )

        with pytest.raises(KeyError):
            flow.refresh("old_refresh_123")


class StderrCapture:
    def __init__(self) -> None:
        self.output = ""
        self.auth_url: str | None = None

    def write(self, s: str) -> None:
        self.output += s
        if "http://" in s or "https://" in s:
            for line in s.splitlines():
                if "http" in line:
                    self.auth_url = line.strip()

    def flush(self) -> None:
        pass


def test_login_flow_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROWSER", "true")

    cap = StderrCapture()
    monkeypatch.setattr("sys.stderr", cap)

    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret="test_secret",
        scopes=["read", "write"],
        auth_url="https://auth.example.com/auth",
        token_url="https://token.example.com/token",
        use_pkce=True,
    )

    result: dict[str, Any] = {}
    exc = []

    def run_flow() -> None:
        try:
            result.update(flow.login())
        except Exception as e:
            exc.append(e)

    t = threading.Thread(target=run_flow)
    t.daemon = True

    import re

    with responses.RequestsMock() as rsps:
        rsps.add_passthru(re.compile(r"http://127\.0\.0\.1:.*"))
        rsps.add(
            responses.POST,
            "https://token.example.com/token",
            json={
                "access_token": "acc_token_123",
                "refresh_token": "ref_token_123",
                "expires_in": 3600,
            },
            status=200,
        )

        t.start()

        for _ in range(50):
            if cap.auth_url:
                break
            time.sleep(0.05)

        assert cap.auth_url is not None

        parsed = urllib.parse.urlparse(cap.auth_url)
        query = urllib.parse.parse_qs(parsed.query)

        redirect_uri = query["redirect_uri"][0]
        state = query["state"][0]
        assert "code_challenge" in query

        assert redirect_uri.startswith("http://127.0.0.1:")

        callback_url = f"{redirect_uri}?state={state}&code=auth_code_123"
        resp = requests.get(callback_url)
        assert resp.status_code == 200
        assert "Authentication Successful" in resp.text

        t.join(timeout=2.0)
        assert not t.is_alive()

        if exc:
            raise exc[0]

        assert result["access_token"] == "acc_token_123"
        assert result["refresh_token"] == "ref_token_123"
        assert "T" in result["expires_at"]
        assert result["email"] == "unknown"

        assert len(rsps.calls) == 1
        req = rsps.calls[0].request
        body = urllib.parse.parse_qs(str(req.body))
        assert body["grant_type"][0] == "authorization_code"
        assert body["code"][0] == "auth_code_123"
        assert body["client_id"][0] == "test_client"
        assert body["client_secret"][0] == "test_secret"
        assert "code_verifier" in body


def test_login_flow_invalid_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROWSER", "true")
    cap = StderrCapture()
    monkeypatch.setattr("sys.stderr", cap)

    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret="test_secret",
        scopes=["read"],
        auth_url="https://auth.example.com/auth",
        token_url="https://token.example.com/token",
    )

    exc = []

    def run_flow() -> None:
        try:
            flow.login()
        except Exception as e:
            exc.append(e)

    t = threading.Thread(target=run_flow)
    t.daemon = True
    t.start()

    for _ in range(50):
        if cap.auth_url:
            break
        time.sleep(0.05)

    assert cap.auth_url is not None
    parsed = urllib.parse.urlparse(cap.auth_url)
    query = urllib.parse.parse_qs(parsed.query)
    redirect_uri = query["redirect_uri"][0]

    callback_url = f"{redirect_uri}?state=wrong_state_abc&code=auth_code_123"
    resp = requests.get(callback_url)
    assert resp.status_code == 200
    assert "Invalid state" in resp.text

    t.join(timeout=2.0)
    assert len(exc) == 1
    assert "Invalid state parameter" in str(exc[0])


def test_login_flow_can_omit_google_params(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROWSER", "true")
    cap = StderrCapture()
    monkeypatch.setattr("sys.stderr", cap)

    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret="test_secret",
        scopes=[],
        auth_url="https://auth.example.com/auth",
        token_url="https://token.example.com/token",
        access_type=None,
        prompt=None,
    )

    def run_flow() -> None:
        with contextlib.suppress(Exception):
            flow.login()

    t = threading.Thread(target=run_flow)
    t.daemon = True
    t.start()

    for _ in range(50):
        if cap.auth_url:
            break
        time.sleep(0.05)

    assert cap.auth_url is not None
    parsed = urllib.parse.urlparse(cap.auth_url)
    query = urllib.parse.parse_qs(parsed.query)

    assert "access_type" not in query
    assert "prompt" not in query


@pytest.mark.live
def test_codex_authorize_url_resolves_correctly_on_live_openai() -> None:
    from usage_limits.auth.oauth import LocalhostBrowserFlow

    flow = LocalhostBrowserFlow(
        client_id="app_EMoamEEZ73f0CkXaXp7hrann",
        client_secret=None,
        scopes=[
            "openid",
            "profile",
            "email",
            "offline_access",
            "api.connectors.read",
            "api.connectors.invoke",
        ],
        auth_url="https://auth.openai.com/oauth/authorize",
        token_url="https://auth.openai.com/oauth/token",
        use_pkce=True,
        extra_params={
            "id_token_add_organizations": "true",
            "codex_cli_simplified_flow": "true",
            "originator": "codex_vscode",
        },
        port=1455,
        callback_path="/auth/callback",
        access_type=None,
        prompt=None,
        redirect_host="localhost",
    )

    port = flow.port
    redirect_host = getattr(flow, "redirect_host", "127.0.0.1")
    redirect_uri = f"http://{redirect_host}:{port}{flow.callback_path}"

    params = {
        "response_type": "code",
        "client_id": flow.client_id,
        "redirect_uri": redirect_uri,
        "scope": " ".join(flow.scopes),
        "state": "test_state",
    }
    if flow.access_type is not None:
        params["access_type"] = flow.access_type
    if flow.prompt is not None:
        params["prompt"] = flow.prompt
    params.update(flow.extra_params)
    if flow.use_pkce:
        params["code_challenge"] = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWBuGJSstw-cM"
        params["code_challenge_method"] = "S256"

    url_parts = list(urllib.parse.urlparse(flow.auth_url))
    query = urllib.parse.parse_qsl(url_parts[4])
    query.extend(params.items())
    url_parts[4] = urllib.parse.urlencode(query)
    auth_url = urllib.parse.urlunparse(url_parts)

    resp = requests.get(auth_url, timeout=10)
    assert resp.headers.get("cf-mitigated") != "challenge", (
        "Cloudflare challenge prevented validation of the live authorization URL"
    )
    assert "error" not in resp.url
    assert "authorize_hydra_invalid_request" not in resp.text
    assert resp.status_code == 200


def test_refresh_json_error_surfaces_response_body() -> None:
    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret=None,
        scopes=[],
        auth_url="https://auth.example.com",
        token_url="https://token.example.com/token",
        token_encoding="json",
    )

    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.POST,
            "https://token.example.com/token",
            json={
                "error": "invalid_grant",
                "error_description": "Refresh token expired",
            },
            status=400,
        )

        with pytest.raises(requests.HTTPError, match="Refresh token expired"):
            flow.refresh("old_refresh_123")


def test_login_flow_takes_the_final_address_from_the_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A browser on another device cannot reach the callback of this host.

    The address that the browser ended on, pasted into the terminal, completes
    the login.
    """
    monkeypatch.setenv("BROWSER", "true")
    cap = StderrCapture()
    monkeypatch.setattr("sys.stderr", cap)
    read_end, write_end = os.pipe()
    terminal_input = os.fdopen(read_end)
    monkeypatch.setattr("sys.stdin", terminal_input)

    flow = LocalhostBrowserFlow(
        client_id="test_client",
        client_secret=None,
        scopes=["read"],
        auth_url="https://auth.example.com/auth",
        token_url="https://token.example.com/token",
        redirect_host="localhost",
    )

    result: dict[str, Any] = {}
    exc = []

    def run_flow() -> None:
        try:
            result.update(flow.login())
        except Exception as e:
            exc.append(e)

    t = threading.Thread(target=run_flow)
    t.daemon = True

    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.POST,
            "https://token.example.com/token",
            json={"access_token": "acc_pasted", "refresh_token": "ref_pasted"},
            status=200,
        )

        t.start()

        for _ in range(50):
            if cap.auth_url:
                break
            time.sleep(0.05)

        assert cap.auth_url is not None
        query = urllib.parse.parse_qs(urllib.parse.urlparse(cap.auth_url).query)
        redirect_uri = query["redirect_uri"][0]
        assert redirect_uri.startswith("http://localhost:")

        with os.fdopen(write_end, "w") as terminal:
            terminal.write(
                f"{redirect_uri}?code=pasted_code&state={query['state'][0]}\n"
            )

        t.join(timeout=2.0)
        assert not t.is_alive()
        terminal_input.close()

        if exc:
            raise exc[0]

        assert result["access_token"] == "acc_pasted"
        body = urllib.parse.parse_qs(str(rsps.calls[0].request.body))
        assert body["code"][0] == "pasted_code"

    assert "paste the address" in cap.output
