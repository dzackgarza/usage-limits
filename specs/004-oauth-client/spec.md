# Feature Specification: Maintained OAuth client

**Feature** `004-oauth-client`
**Created** 2026-12-15
**Input** [Issue 22](https://github.com/dzackgarza/usage-limits/issues/22), audited at `bc3d92d4385570c9234162de9cf438e8234306f8`.

## Context and design rationale

The application logs in to provider subscriptions and refreshes their credentials. Those operations are ordinary OAuth 2.0 authorization-code, PKCE and refresh-token operations. The current source owns them in `src/usage_limits/auth/oauth.py`: it builds authorization URLs and query parameters, generates PKCE challenges, parses and checks callback responses itself, assembles token grants, parses token responses and expiry, and implements its own refresh-rotation result.

Those responsibilities belong to a maintained OAuth client. The verified owner is Authlib's OAuth 2.0 client with its Requests integration. Authlib provides authorization-response parsing, state verification, S256 PKCE, configurable client authentication, authorization-code exchange, token parsing and expiry, refresh and update-token callbacks, and preserves the prior refresh token when a response omits a replacement. Its documented custom client-auth/preparation hook is the narrow place for provider deviations such as Claude's JSON token body and token-body `state` field. The repository retains only provider-specific configuration, narrow adapters, the temporary localhost HTTP receiver, the CLI/browser experience, and independent application-owned credential policy.

The protocol ownership is the defect. The product still requires application-managed provider login, independent credentials, multiple accounts, unattended quota collection, account removal and durable reauthentication state. None of those move into a new credential store. This feature neither replaces the configuration consolidation in issue 8 nor changes quota parsing, provider selection, account resolution or cache policy. Existing actual-boundary proof obligations remain in issue 6 and apply to the migrated login and refresh paths.

## User Scenarios & Testing

### User Story 1 — Sign in through a maintained client (P1)

The owner runs `usage-limits login claude`, `usage-limits login codex` or `usage-limits login antigravity`, or selects a provider in the login wizard. The application opens or prints the local authorization URL, receives one callback on its temporary localhost listener, and exchanges it through Authlib. The saved credential has the existing stored shape and account identity.

**Independent Test.** Through a real local receiver and real HTTP token exchange using captured provider-shaped responses, perform each provider's authorization-code flow. Check the prepared authorization request, callback validation, token request wire shape, saved credential fields and reopened credential.

**Acceptance Scenarios**:

1. Given Claude login, Authlib constructs the authorization request with the configured client id, `user:profile` scope, callback host `localhost`, `/callback` path, PKCE S256, `code=true`, and no `access_type` or `prompt`; the browser is not opened automatically. The token exchange sends a JSON body containing `grant_type`, `code`, `redirect_uri`, `client_id`, `code_verifier` and the callback `state` value. The saved credential uses the existing fields and ISO UTC expiry.
2. Given Codex login, Authlib constructs the authorization request with the configured scopes, OpenAI endpoints, PKCE S256, fixed port `1455`, host `localhost`, path `/auth/callback`, and the existing extra parameters. The token exchange sends the existing form body; ID-token email populates the stored credential's `email` when present, an absent or malformed ID token leaves the stored email `unknown`, and the login command maps `unknown` to account `default`.
3. Given Antigravity login, Authlib constructs the authorization request with the existing Google endpoints, client id and secret, scopes, `access_type=offline`, `prompt=consent`, no PKCE, default free localhost port and `/oauth2callback`. The token exchange uses the form body; ID-token email populates the stored credential's `email` when present, absent or malformed email remains stored `unknown`, and account selection maps `unknown` to `default`.
4. Given a callback with an authorization denial (`error=access_denied`) or missing or mismatched state, login fails visibly before token exchange. Authlib owns authorization-response parsing and state validation; the adapter maps callback failures to existing visible `RuntimeError` surfaces, preserving `OAuth error: access_denied` for the login wizard. The transport receiver serves a generic browser page and passes the complete callback response to Authlib without protocol interpretation.
5. Given a token response missing required token data or an HTTP failure, the original failure is visible with its status and response body where the current application surfaces it.

### User Story 2 — Refresh and persist rotated credentials (P1)

A provider discovers an expired or rejected access token and refreshes it through the maintained client. The refreshed access token and any rotated refresh token are saved under the existing credential store; Codex and Claude retain their existing lock read/refresh/save critical sections, and Codex retains its reauthentication marker behavior. A later collection reopens the saved credential and uses it.

**Independent Test.** Exercise the real refresh exchange with captured provider-shaped token responses for rotation, omitted replacement refresh token, expiry conversion and invalidated refresh token. Reopen the credential through `CredentialStore`, perform a subsequent collection through the provider using the reopened credential, and verify the account state and successful use of the rotated access token.

**Acceptance Scenarios**:

1. Given a successful refresh returning a new access token and `expires_in`, the stored credential updates `access_token` and ISO UTC `expires_at`; when a new `refresh_token` is returned, it replaces the stored one; when omitted, the prior refresh token remains stored. A subsequent collection reopens the stored credential and succeeds using the rotated access token.
2. Given a Codex refresh token response with `error.code == "refresh_token_invalidated"` on HTTP 401, the existing reauthorization marker is written with status, code and time, the domain `OAuthReauthRequiredError` propagates, and later preflight rejects the account without network access.
3. Given Claude's JSON token error response (for example an expired refresh token), the response body remains in the propagated HTTP error instead of becoming an uninformative status-only failure.
4. Concurrent Codex refreshes keep the existing `CredentialStore.lock` read/refresh/save critical section; a process that finds another process's refreshed access token returns it without a second refresh.
5. Existing Claude, Codex and Antigravity refresh callers, account scoping, quota-collection behavior and error surfaces remain unchanged. No provider calls the removed handwritten protocol implementation.

### User Story 3 — Existing account workflows remain (P2)

The owner keeps credential discovery, migrations, multi-account isolation, account listing and removal, login selection, native/manual browser behavior, quota collection and invalidated-token reauthentication.

**Independent Test.** Exercise credential discovery/migration fixtures, account listing/removal, login selection and a mixed-account collection. Run the selected live provider flows where credentials are configured.

**Acceptance Scenarios**:

1. Accounts stored by earlier versions load unchanged, and login saves the same credential format under the same provider/account path.
2. Removing an account and selecting another account retain their current behavior; no new credential store or account index exists.
3. Provider deviations remain narrow named adapters or library hooks. No configurable general OAuth engine replaces the deleted one, and no permanent old-engine fallback remains.
4. Actual-boundary tests observed real local receiver and HTTP behavior, reopened credentials and account isolation; malformed state, denial, PKCE binding, JSON versus form bodies, rotation, omission, expiry and reauthentication are covered. Live selected provider flows prove changed authentication paths.

## Requirements

- **FR-001** Use a maintained OAuth 2.0 client (Authlib and its Requests integration) to construct authorization requests, manage state and S256 PKCE, parse/validate authorization responses, exchange authorization codes, parse token responses and expiry, and perform refresh and token-update handling. Add the dependency through the managed `uv` manifests and lockfile.
- **FR-002** Delete the handwritten protocol implementation: local authorization URL/grant construction, PKCE generation, ordinary grant-body construction, callback protocol parsing and state validation, token/expiry reconstruction and the bespoke `RefreshResult` rotation contract. The local HTTP listener may remain application transport only; it serves a generic callback page and passes the complete callback response/URL to Authlib without parsing state/code. Do not wrap the old engine or retain a fallback.
- **FR-003** Preserve every existing provider wire detail through provider-specific configuration/adapters:
  - Claude: client id `9d1c250a-e61b-44d9-88ed-5944d1962f5e`, no client secret, scope `user:profile`, authorization endpoint `https://claude.ai/oauth/authorize`, token endpoint `https://platform.claude.com/v1/oauth/token`, S256 PKCE, authorization parameter `code=true`, callback path `/callback`, redirect host `localhost`, automatic free port, no `access_type` or `prompt`, JSON token body, token-body `state` equal to the validated callback state, and `open_browser=False`.
  - Codex login: client id `app_EMoamEEZ73f0CkXaXp7hrann`, no client secret, scopes `openid profile email offline_access api.connectors.read api.connectors.invoke`, authorization endpoint `https://auth.openai.com/oauth/authorize`, token endpoint `https://auth.openai.com/oauth/token`, S256 PKCE, authorization parameters `id_token_add_organizations=true`, `codex_cli_simplified_flow=true`, `originator=codex_vscode`, port `1455`, callback path `/auth/callback`, redirect host `localhost`, no `access_type` or `prompt`, form token body and browser opening enabled.
  - Codex refresh: client id `app_EMoamEEZ73f0CkXaXp7hrann`, no client secret, form token body at `https://auth.openai.com/oauth/token`.
  - Antigravity login: configured client id/secret, Google authorization endpoint `https://accounts.google.com/o/oauth2/v2/auth` and token endpoint `https://oauth2.googleapis.com/token`, scopes `openid`, `https://www.googleapis.com/auth/cloud-platform`, `https://www.googleapis.com/auth/userinfo.email`, `https://www.googleapis.com/auth/userinfo.profile`, `https://www.googleapis.com/auth/cclog`, `https://www.googleapis.com/auth/experimentsandconfigs`, no PKCE, `access_type=offline`, `prompt=consent`, automatic free port, callback path `/oauth2callback`, host `127.0.0.1`, form token body and browser opening enabled.
  - Antigravity refresh: configured client id/secret, configured `oauth_token_endpoint`, form token body.
  - Preserve client-secret placement, the PKCE verifier/challenge binding, callback state matching, any nonce/provider-specific authorization parameter, provider error mapping and the email-from-ID-token account selection. Use `token_endpoint_auth_method="none"` for public clients Claude and Codex (no Basic auth header) and `token_endpoint_auth_method="client_secret_post"` for Antigravity login and refresh (client_id and client_secret in the form body), matching existing wire placement. The state value used to validate a callback is not automatically the extra token-body `state` field; preserve Claude's field explicitly only on authorization-code exchange. Refresh requests preserve existing wire bodies: no `scope` parameter and no Claude token-body `state`; tests assert both login and refresh wire requests.
- **FR-004** Keep the application-facing credential format and account behavior stable. Adapt the library token object at one boundary to `StoredCredential` from `data-model.md`: `access_token`, nullable `refresh_token`, nullable ISO 8601 UTC `expires_at`, `email`, and existing optional `requires_reauth`, `reauth_error_code`, `reauth_status_code`, `reauth_at` and `extra` fields. Convert token expiry to ISO UTC when the token response provides it; when expiry is omitted, preserve existing caller behavior (Claude and Codex store `expires_at=None`, Antigravity keeps its prior expiry). Preserve ID-token email in `email`, keep absent/malformed email as `unknown`, and map `unknown` to account `default` in Codex/Antigravity login while Claude saves the `default` account. Preserve rotated refresh tokens through the existing account store; retain the prior token when no replacement is returned. Keep `CredentialStore.lock` and the Codex and Claude read/refresh/save critical sections and their concurrent-refresh re-read behavior. No new credential store.
- **FR-005** Preserve credential discovery, migrations, multi-account isolation, login selection, native/manual browser behavior, quota collection, existing Codex-only invalidated-token reauthentication markers and actionable provider errors. Keep existing domain exception mapping where callers depend on it, including `OAuthReauthRequiredError` for `refresh_token_invalidated`, the wizard's visible `OAuth error: access_denied` denial surface, and response-body-preserving errors for Claude's JSON token failures. Remove no working provider.
- **FR-006** Treat provider deviations as narrowly named adapters or Authlib hooks. Do not replace the deleted class with another configurable OAuth framework. No provider may call the handwritten engine after cutover.
- **FR-007** Retain and satisfy actual-boundary proof obligations from issue 6: real local receiver, real HTTP exchange and credential persistence with captured provider-shaped responses, plus required live selected provider flows where credentials are configured. Cover authorization denial, missing/mismatched state, PKCE binding, JSON versus form requests, rotated and omitted refresh tokens, expiry conversion, invalidated-token reauthentication and account isolation. Observe wire requests and reopened credentials; actual-boundary tests use no prohibited mock, monkeypatch, stub, fake or patch usage, consistent with issue 6 and AGENTS.md. Remove tests whose only purpose is maintaining the deleted generic protocol implementation.

## Key Entities

- **Provider OAuth configuration**: endpoint, client id, optional client secret, scopes, redirect host/path/port, PKCE use, extra authorization parameters, token serialization, browser behavior and provider-specific token-error mapping.
- **Local callback receiver**: temporary localhost HTTP listener that returns a browser page and passes the complete callback response/URL to Authlib; it owns no OAuth state validation or token parsing.
- **Credential**: stored provider/account token record with access token, optional refresh token, optional ISO UTC expiry, email/account identity and optional reauthentication metadata.
- **Token result**: Authlib's token mapping adapted once into the application credential update; rotation and omitted-replacement semantics are explicit.

## Success Criteria

- **SC-001** No provider login or refresh calls the former handwritten protocol engine; the engine's protocol code and its generic protocol tests are deleted.
- **SC-002** Real local receiver plus real HTTP token exchanges preserve each provider's authorization and token wire shape, including Claude JSON/state, Codex port/path/extra parameters, Antigravity form/id-token email and PKCE binding.
- **SC-003** Reopened credentials after rotated, omitted-replacement and invalidated-token refresh responses satisfy existing account, reauthentication and quota-collection behavior, including subsequent provider collection using the rotated access token.
- **SC-004** Existing login selection, credential migration, multi-account isolation, removal, quota collection and selected live provider flows pass with the maintained client.

## Assumptions

- **Default: Authlib Requests integration.** It is the verified maintained owner cited by issue 22; provider differences remain explicit configuration and narrow hooks.
- **Default: existing endpoints and registration values.** No provider registration, scope, port or token serialization changes.
- **Default: existing credential format.** No migration of stored credentials or new account index is introduced.
- **Default: existing browser behavior.** Claude remains manual (`open_browser=False`, URL printed); Codex and Antigravity retain browser opening.
- **External dependency:** issue 8 retains configuration consolidation; issue 12 retains account/re-login semantics; issue 6 retains suite-wide real-boundary proof obligations. This feature does not absorb them.
- **Live proof:** captured local exchanges prove wire and persistence behavior without credentials; live selected provider flows require configured credentials and are not replaced by mocks.
