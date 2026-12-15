# Application credential and provider boundaries

## Stored credential

`StoredCredential` in `src/usage_limits/auth/store.py` remains the application contract: required `access_token`, nullable `refresh_token`, nullable ISO 8601 UTC `expires_at` (when the token response omits expiry, Claude/Codex store `None` and Antigravity keeps its prior expiry), required `email` (ID-token email when present, otherwise `unknown`; login account selection maps `unknown` to `default` for Codex/Antigravity and Claude saves `default`), and the existing optional `requires_reauth`, `reauth_error_code`, `reauth_status_code`, `reauth_at` and `extra` fields. The library's token object is adapted once at the Authlib adapter boundary; provider callers and storage never read library-specific objects.

## Provider registration

Provider-specific modules hold the exact values in FR-003: endpoints, client id/secret, scopes, redirect host/path/port, PKCE, extra authorization parameters, token serialization and manual browser behavior. Tests use the same provider adapters and boundary with captured provider-shaped token/callback responses; they must not construct a generic configurable engine to exercise protocol code.

## Callback transport

The localhost receiver accepts one HTTP callback, serves a generic browser page and returns the complete callback URL/query to the Authlib adapter. It does not parse OAuth error/state/code semantics or exchange the code itself. Authlib validates the callback state and authorization response; the adapter maps callback failures to existing visible application errors, including `RuntimeError: OAuth error: access_denied` for the login-wizard denial assertion.

## Refresh and persistence

Refresh returns a complete token result plus whether a replacement refresh token was present. Callers retain existing lock and store boundaries: Codex and Claude hold `CredentialStore.lock` and re-read the credential before refresh; a rotated refresh token replaces the stored one; an omitted replacement retains the old refresh token. Codex's invalidated-token mapping writes the existing reauth marker before propagating `OAuthReauthRequiredError`.
