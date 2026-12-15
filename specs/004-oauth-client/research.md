# OAuth client research and source decisions

## Verified maintained owner

- [Authlib OAuth 2.0 client](https://docs.authlib.org/en/stable/oauth2/client/http/index.html) provides authorization-code flow, state validation, S256 PKCE, configurable client authentication, token exchange, expiry-aware tokens, refresh and update-token callbacks.
- [Authlib Requests integration](https://docs.authlib.org/en/stable/oauth2/client/http/requests.html) accepts a custom client-auth preparation hook for nonstandard request preparation such as Claude's JSON body and extra token-body state.
- Authlib refresh retains the prior refresh token when the response omits a replacement and exposes update-token behavior; the application still owns persistence, locks and reauthentication policy.

## Current implementation evidence

At baseline `bc3d92d4385570c9234162de9cf438e8234306f8`, `src/usage_limits/auth/oauth.py` owns authorization URL/query construction, PKCE hashing, callback query parsing and state checking, authorization-code and refresh grant bodies, token response parsing and expiry calculation, and `RefreshResult` rotation. Consumers are `src/usage_limits/auth/login.py`, `src/usage_limits/auth/claude.py`, `src/usage_limits/providers/codex.py`, `src/usage_limits/providers/antigravity.py` and `src/usage_limits/providers/claude.py`. The localhost receiver is transport and login presentation; it may remain, but must hand the complete callback response to the library.

## Provider deviations

- **Claude:** S256 PKCE; manual browser (`open_browser=False`); callback `/callback` on `localhost`; no `access_type`/`prompt`; authorization `code=true`; JSON token body; token-body `state` equal to callback state; JSON token error body must remain visible.
- **Codex:** fixed port `1455` and `/auth/callback` on `localhost`; extra authorization parameters `id_token_add_organizations`, `codex_cli_simplified_flow`, `originator`; form token body; ID-token email; refresh uses form and the same client id; invalidation error code maps to `OAuthReauthRequiredError` and durable reauth marker; lock critical section and concurrent-refresh re-read remain.
- **Antigravity:** Google endpoints, client id/secret, scopes, offline/consent, no PKCE, automatic port and `/oauth2callback`; form body; ID-token email with `default` fallback; refresh uses configured token endpoint and client credentials.

## Rejected alternatives

- Wrapping the existing `LocalhostBrowserFlow` while adding Authlib does not remove protocol ownership and is rejected by issue 22.
- Replacing it with another configurable OAuth framework duplicates the same ownership problem; provider-specific narrow adapters and Authlib's documented hooks suffice.
- Reusing a native CLI login would break required credential independence and is rejected.
- Adding a new credential store or moving account policy into the OAuth library is unnecessary and violates existing account behavior.
