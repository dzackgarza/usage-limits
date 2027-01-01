import base64
import contextlib
import hashlib
import json
import secrets
import selectors
import socket
import sys
import time
import urllib.parse
import webbrowser
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Literal, TypedDict, cast

import requests

from usage_limits.auth.store import StoredCredential


class RefreshResult(TypedDict):
    """Result of an OAuth token refresh."""

    access_token: str
    expires_at: str | None
    new_refresh_token: str | None
    """Non-None when the provider rotates refresh tokens (e.g. OpenAI)."""


class OAuthTokenError(TypedDict):
    """OAuth token endpoint error body."""

    message: str
    type: str
    param: str | None
    code: str


class OAuthTokenErrorResponse(TypedDict):
    """OAuth token endpoint error response."""

    error: OAuthTokenError


class OAuthReauthRequiredError(RuntimeError):
    """Raised when a refresh token is invalidated and login is required."""

    def __init__(
        self, *, status_code: int, error_code: str, error_message: str
    ) -> None:
        self.status_code = status_code
        self.error_code = error_code
        self.error_message = error_message
        super().__init__(
            f"OAuth reauthorization required after refresh failed: {status_code} {error_code}: {error_message}"
        )


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    """Handler of the temporary callback server.

    Its class attributes hold the state of one login across requests.
    """

    auth_code: str | None = None
    auth_error: str | None = None
    expected_state: str | None = None

    @classmethod
    def reset(cls, state: str) -> None:
        """Clear per-login state before serving a new callback."""
        cls.auth_code = None
        cls.auth_error = None
        cls.expected_state = state

    def log_message(self, format: str, *args: Any) -> None:
        """Keep the HTTP log of the server out of stdout and stderr."""

    @classmethod
    def record(cls, query: dict[str, list[str]]) -> bytes:
        """Take the result from the query of the final address.

        Returns the page that reports the result to the browser.
        """
        if "error" in query:
            cls.auth_error = query["error"][0]
            return b"<html><body><h1>Authentication Failed</h1><p>You can close this window.</p></body></html>"

        if "state" not in query or query["state"][0] != cls.expected_state:
            cls.auth_error = "Invalid state parameter (CSRF mitigation failed)."
            return b"<html><body><h1>Authentication Failed</h1><p>Invalid state. You can close this window.</p></body></html>"

        if "code" in query:
            cls.auth_code = query["code"][0]
            return b"<html><body><h1>Authentication Successful</h1><p>You can close this window and return to the terminal.</p></body></html>"

        cls.auth_error = "No code or error received."
        return b"<html><body><h1>Authentication Failed</h1><p>No code received. You can close this window.</p></body></html>"

    def do_GET(self) -> None:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(OAuthCallbackHandler.record(query))

def _raise_for_status_with_body(resp: requests.Response) -> None:
    """Like ``raise_for_status``, but keeps the server's error body.

    The body (e.g. ``invalid_grant: Refresh token expired``) is the only place a
    token endpoint says why it refused.
    """
    if resp.ok:
        return
    raise requests.HTTPError(
        f"{resp.status_code} {resp.reason} for url: {resp.url}: {resp.text}",
        response=resp,
    )


class LocalhostBrowserFlow:
    """OAuth 2.0 Authorization Code grant via localhost redirect."""

    def __init__(
        self,
        client_id: str,
        client_secret: str | None,
        scopes: list[str],
        auth_url: str,
        token_url: str,
        use_pkce: bool = False,
        extra_params: dict[str, str] | None = None,
        port: int | None = None,
        callback_path: str = "/oauth2callback",
        access_type: str | None = "offline",
        prompt: str | None = "consent",
        redirect_host: str = "127.0.0.1",
        token_encoding: Literal["form", "json"] = "form",
        token_state: bool = False,
        open_browser: bool = True,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.scopes = scopes
        self.auth_url = auth_url
        self.token_url = token_url
        self.use_pkce = use_pkce
        self.extra_params = extra_params or {}
        self.port = port
        self.callback_path = callback_path
        self.access_type = access_type
        self.prompt = prompt
        self.redirect_host = redirect_host
        self.token_encoding = token_encoding
        self.token_state = token_state
        self.open_browser = open_browser

    def _post_token(self, payload: dict[str, str]) -> requests.Response:
        if self.token_encoding == "json":
            return requests.post(self.token_url, json=payload, timeout=30)
        return requests.post(self.token_url, data=payload, timeout=30)

    def _get_free_port(self) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    def _generate_pkce(self) -> tuple[str, str]:
        code_verifier = secrets.token_urlsafe(96)
        code_challenge = (
            base64.urlsafe_b64encode(
                hashlib.sha256(code_verifier.encode("ascii")).digest()
            )
            .decode("ascii")
            .rstrip("=")
        )
        return code_verifier, code_challenge

    def _get_email_from_id_token(self, id_token: str) -> str:
        try:
            parts = id_token.split(".")
            if len(parts) != 3:
                return "unknown"

            payload_b64 = parts[1]
            payload_b64 += "=" * ((4 - len(payload_b64) % 4) % 4)
            payload_json = base64.urlsafe_b64decode(payload_b64).decode("utf-8")
            payload = json.loads(payload_json)
            return str(payload.get("email", "unknown"))
        except Exception:
            return "unknown"

    def _await_authorization(self, server: HTTPServer) -> None:
        """Wait for the result on the callback server or on the terminal.

        A browser on another device cannot reach the loopback address of this
        host, so the person pastes the address that the browser ended on.
        Input that cannot be watched, such as a closed or redirected one,
        leaves the callback server as the only source.
        """
        with selectors.DefaultSelector() as waiting:
            waiting.register(server, selectors.EVENT_READ)
            with contextlib.suppress(OSError, ValueError):
                waiting.register(sys.stdin, selectors.EVENT_READ)
            while (
                OAuthCallbackHandler.auth_code is None
                and OAuthCallbackHandler.auth_error is None
            ):
                for key, _ in waiting.select():
                    if key.fileobj is server:
                        server.handle_request()
                        continue
                    pasted = sys.stdin.readline()
                    if not pasted:
                        waiting.unregister(sys.stdin)
                    elif pasted.strip():
                        OAuthCallbackHandler.record(
                            urllib.parse.parse_qs(
                                urllib.parse.urlparse(pasted.strip()).query
                            )
                        )

    def login(self) -> StoredCredential:
        """Run the interactive flow. Blocks until user authorizes."""
        port = self.port if self.port is not None else self._get_free_port()
        redirect_uri = f"http://{self.redirect_host}:{port}{self.callback_path}"

        state = secrets.token_urlsafe(32)

        OAuthCallbackHandler.reset(state)

        server = HTTPServer(("127.0.0.1", port), OAuthCallbackHandler)

        params: dict[str, str] = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(self.scopes),
            "state": state,
        }
        if self.access_type is not None:
            params["access_type"] = self.access_type
        if self.prompt is not None:
            params["prompt"] = self.prompt
        params.update(self.extra_params)

        code_verifier = None
        if self.use_pkce:
            code_verifier, code_challenge = self._generate_pkce()
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"

        url_parts = list(urllib.parse.urlparse(self.auth_url))
        query = urllib.parse.parse_qsl(url_parts[4])
        query.extend(params.items())
        url_parts[4] = urllib.parse.urlencode(query)
        auth_url = urllib.parse.urlunparse(url_parts)

        sys.stderr.write(
            f"Please open this URL in your browser to authorize:\n{auth_url}\n\n"
        )
        sys.stderr.write(
            "Without a browser on this host, open the address on another device. "
            "The browser ends on a page that it cannot load: paste the address of "
            "that page here and press Enter.\n\n"
        )
        sys.stderr.write("Waiting for authorization... ")
        sys.stderr.flush()

        if self.open_browser:
            with contextlib.suppress(Exception):
                webbrowser.open(auth_url)

        self._await_authorization(server)

        sys.stderr.write("✓\n")

        if OAuthCallbackHandler.auth_error is not None:
            raise RuntimeError(f"OAuth error: {OAuthCallbackHandler.auth_error}")

        code = OAuthCallbackHandler.auth_code
        assert code is not None

        token_data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self.client_id,
        }
        if self.client_secret:
            token_data["client_secret"] = self.client_secret
        if self.use_pkce and code_verifier:
            token_data["code_verifier"] = code_verifier
        if self.token_state:
            token_data["state"] = state

        resp = self._post_token(token_data)
        if self.token_encoding == "json":
            _raise_for_status_with_body(resp)
        if not resp.ok:
            raise RuntimeError(f"Token exchange failed: {resp.status_code} {resp.text}")

        data = resp.json()
        access_token = str(data["access_token"])
        refresh_token = str(data["refresh_token"]) if "refresh_token" in data else None

        expires_at = None
        if "expires_in" in data:
            now = time.time()
            expires_at = datetime.fromtimestamp(
                now + float(data["expires_in"]), tz=UTC
            ).isoformat()

        email = "unknown"
        if "id_token" in data:
            email = self._get_email_from_id_token(str(data["id_token"]))

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": expires_at,
            "email": email,
        }

    def refresh(self, refresh_token: str) -> RefreshResult:
        """Refresh an access token.

        Returns a ``RefreshResult`` containing the new access token,
        optional expiry, and — critically — the rotated refresh token
        when the provider issues one (e.g. OpenAI).  Callers **must**
        persist ``new_refresh_token`` when it is not ``None``; failing
        to do so will cause ``refresh_token_invalidated`` on the next
        attempt.
        """
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.client_id,
        }
        if self.client_secret:
            data["client_secret"] = self.client_secret

        resp = self._post_token(data)
        if self.token_encoding == "json":
            _raise_for_status_with_body(resp)
        if not resp.ok:
            if resp.status_code == 401:
                error_response = cast(OAuthTokenErrorResponse, resp.json())
                error = error_response["error"]
                if error["code"] == "refresh_token_invalidated":
                    raise OAuthReauthRequiredError(
                        status_code=resp.status_code,
                        error_code=error["code"],
                        error_message=error["message"],
                    )
            raise RuntimeError(f"Token refresh failed: {resp.status_code} {resp.text}")

        resp_data = resp.json()
        access_token = str(resp_data["access_token"])

        expires_at = None
        if "expires_in" in resp_data:
            now = time.time()
            expires_at = datetime.fromtimestamp(
                now + float(resp_data["expires_in"]), tz=UTC
            ).isoformat()

        new_refresh_token: str | None = None
        if "refresh_token" in resp_data:
            new_refresh_token = str(resp_data["refresh_token"])

        return RefreshResult(
            access_token=access_token,
            expires_at=expires_at,
            new_refresh_token=new_refresh_token,
        )
