# OAuth integration contract

## Login

A provider adapter creates an Authlib client with that provider's registration, generates the authorization URL/state/PKCE through the library, presents the URL (opening the browser only where the provider currently does), and waits for the local receiver to return the complete callback response. `fetch_token(authorization_response=...)` validates state and exchanges the code. The generic transport page does not choose state-specific success/failure text; callback denial/state failures map to existing visible RuntimeError surfaces, including the wizard's `OAuth error: access_denied` denial message. Configure `token_endpoint_auth_method="none"` for Claude/Codex and `"client_secret_post"` for Antigravity login/refresh. The adapter maps the returned token, ID token and expiry to `StoredCredential`; the login command saves it through `CredentialStore`.

The prepared authorization request and prepared token request must match FR-003 exactly, including Claude's JSON body and token-body `state` on authorization-code exchange only, Codex's fixed port/path/extra parameters, Antigravity's Google parameters, and the client-secret placement where present. Refresh requests send no `scope` and no Claude `state`, preserving existing bodies. Denial, missing state and mismatched state fail before exchange. HTTP/provider errors retain status and response body where the current caller exposes them.

## Refresh

A provider adapter refreshes through Authlib and returns the adapted access token, optional ISO UTC expiry and optional replacement refresh token. The caller preserves existing store/lock/concurrency behavior and persists rotation or omission. Codex's `refresh_token_invalidated` response maps to `OAuthReauthRequiredError` with status, code and message and writes the existing reauth marker; Claude's JSON token failure keeps its response body in the propagated error; other provider failures propagate.

## Deletion

The repository contains no authorization URL/builder, PKCE generator, callback protocol parser/state validator, ordinary grant-body builder, duplicate token/expiry parser or bespoke `RefreshResult` after the cutover. The local receiver is transport only. No provider imports or calls the removed engine, and no fallback or compatibility wrapper remains.
