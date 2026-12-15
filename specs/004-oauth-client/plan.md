# Implementation plan for maintained OAuth client

[Feature 004](spec.md) · issue 22 · 2026-12-15

## Summary

Replace the repository-owned OAuth protocol implementation with Authlib's OAuth 2.0 Requests client. Each provider module owns its narrow registration configuration and adapter hooks; the localhost receiver remains transport only. Token results cross one application boundary into the existing `StoredCredential` format, with existing store, lock, rotation, reauthentication and error behavior retained.

## Technical context

Python 3.14 (project requirement), existing `requests`, Pydantic, Typer and pytest environment; add `authlib` through `uv` and update `pyproject.toml` and `uv.lock`. No new service, storage engine, configuration system or account index. Keep `src/usage_limits/auth/store.py` and the existing credential paths. The request states no performance target.

## Constitution check

U1–U3: preserve exact provider wire values, fail loudly on token/state/HTTP errors and keep typed boundaries (`StoredCredential`, Authlib token mapping, no new `Any`/`object` escapes; preserve existing `StoredCredential.extra`). U4: provider selection and reader ownership are unchanged. U5: real captured provider-shaped responses through actual boundary paths and existing live proof for authentication changes. U6: CLI/JSON surfaces remain unchanged. U7: cache behavior unchanged.

## Design and integration boundary

1. **Dependency and shared transport.** Add `authlib` to the project dependencies with `uv` and commit the lockfile. Keep the temporary localhost listener as a small transport helper in `src/usage_limits/auth/callback.py`; it captures the complete callback request URL/query, serves a generic browser page (it cannot select the old state-specific error page without validating state), and returns the response to the caller. It performs no OAuth state/code interpretation. Unit 1 declares `Focused preparation: just setup` before its focused test so the locked dependency is prepared explicitly; settings/config are not changed.
2. **Provider-specific Authlib adapters.** Give Claude, Codex and Antigravity narrow modules/functions using Authlib `OAuth2Session` and the exact values in FR-003. Configure `token_endpoint_auth_method="none"` for Claude/Codex and `"client_secret_post"` for Antigravity login/refresh. Claude uses the supported custom client-auth/prepare hook to add the token-body `state` field and keep JSON token serialization only for the authorization-code exchange; Authlib still constructs the grant and parses the token/expiry. Codex and Antigravity use form serialization and their existing extra authorization parameters/redirect registration. Refresh sessions preserve existing bodies: no scope parameter and no Claude token-body state. Adapter callback failures map to existing visible RuntimeError surfaces, including `OAuth error: access_denied` for wizard denial. Narrow adapter functions and their provider callers accept a defaulted endpoint override, so focused real-boundary tests can point at a real local loopback HTTP server without response mocking or user-visible configuration; the seam stays confined to the provider adapter/caller modules and tests. No general configurable OAuth engine replaces the deleted class.
3. **Token adaptation and errors.** Convert Authlib token objects once into the `StoredCredential` fields in `data-model.md` (`access_token`, nullable `refresh_token`, nullable ISO 8601 UTC `expires_at`, `email`, and optional `requires_reauth`, `reauth_error_code`, `reauth_status_code`, `reauth_at`, `extra`). Convert expiry to ISO UTC when provided and preserve existing per-caller omission behavior: Claude/Codex store `expires_at=None`; Antigravity keeps prior expiry. Preserve ID-token email and absent/malformed `unknown` storage, with login account selection mapping `unknown` to `default` for Codex/Antigravity and Claude saving `default`. Preserve the prior refresh token when Authlib returns no replacement. Relocate `OAuthReauthRequiredError` to `src/usage_limits/auth/codex.py` during unit 2 and update Codex/provider imports there, so `auth/oauth.py` can be deleted in unit 3 with no surviving Codex dependency on it. Preserve the status/body-preserving error for Claude JSON token failures and existing HTTP/error propagation otherwise. Keep `CredentialStore.lock` critical sections in Codex and Claude unchanged; keep Codex account ordering and reauth preflight.
4. **Caller migration and deletion.** Migrate `auth/login.py`, `auth/claude.py`, `providers/claude.py`, `providers/codex.py` and `providers/antigravity.py`; delete `auth/oauth.py` (`LocalhostBrowserFlow`, `RefreshResult`, PKCE generation, authorization URL/grant construction, callback state parsing and duplicate token/expiry code). Delete the generic protocol tests `tests/test_oauth.py` and repository-root `test_codex_auth.py` in unit 3; unit 4 may create `tests/test_oauth.py` anew only for application-boundary tests. No repository file imports or calls the deleted engine after unit 3.
5. **Verification.** Use focused `just test-file` checks on `tests/test_oauth.py` (after unit 4 recreates its application-boundary tests), `tests/test_claude.py`, `tests/test_codex.py`, `tests/test_antigravity.py`, `tests/test_login_wizard.py` and existing consumer checks `tests/test_store.py`, `tests/test_cli.py`, `tests/test_agy_secret.py`, `tests/test_antigravity_client.py`, plus `just check-file` on changed Python files. Real local receiver and loopback HTTP exchange tests use captured provider-shaped responses and reopened credentials; unit 2 and unit 3 also rerun the affected prior provider/login-wizard checks because they edit shared callback/login modules. Unit 4 asserts a subsequent provider collection uses the reopened rotated access token through the existing temp-HOME `config.toml` data endpoint seam (`settings.claude.api_url`, `settings.codex.api_url`, `settings.antigravity.cloudcode_base_url`), preserves existing omitted-expiry behavior and migrates the credential-independent Codex authorization-URL check. Selected live provider flows run only with configured credentials. Full broader acceptance remains at the repository milestone/CI boundary.

## Project structure and acceptance

```text
specs/004-oauth-client/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/oauth.md
├── checklists/requirements.md
└── tasks.md
```

Source: `pyproject.toml`, `uv.lock`, `src/usage_limits/auth/callback.py` (transport), new narrow provider auth modules as needed, `src/usage_limits/auth/claude.py`, `src/usage_limits/auth/login.py`, `src/usage_limits/providers/claude.py`, `src/usage_limits/providers/codex.py`, `src/usage_limits/providers/antigravity.py`; `src/usage_limits/auth/oauth.py` is deleted in unit 3; tests under `tests/`.

Acceptance units are ordered and land atomically: (1) Authlib dependency, callback transport and Claude login/refresh adapter; (2) Codex login/refresh adapter with rotation, reauth and lock behavior; (3) Antigravity adapter and deletion of the remaining handwritten engine/generic protocol tests; (4) actual-boundary acceptance and live selected-flow proof obligations. Each unit must pass its focused checks before the next unit starts. No provider may continue calling the deleted engine after unit 3.
