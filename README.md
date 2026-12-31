[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/I2I57UKJ8)

# usage-limits

Uniform quota collection and rendering for CLI- and API-backed LLM providers.

## Quick start

Install the CLI with [uv](https://docs.astral.sh/uv/):

```sh
uv tool install git+https://github.com/dzackgarza/usage-limits
```

1. Run `usage-limits --help` to discover commands and flags, and
   `usage-limits providers list --json` to discover provider slugs and their default activation status.
2. Set up the providers you intend to use according to the table below. For
   app-managed OAuth, run a named login command, e.g. `usage-limits login claude`.
   `usage-limits login --help` lists the supported login subcommands; other providers
   use external CLIs, local files, or environment variables.
   On a host without a browser, for example over SSH, open the printed address on
   another device. The browser ends on a `localhost` address that it cannot load.
   Paste that address into the waiting terminal and press Enter.
   `usage-limits login openmath` needs no paste: it waits for the approval itself.
3. Run `usage-limits doctor` for local credential and prerequisite checks and setup hints.
   This is not a live quota check or proof that an API credential will work.
4. Run `usage-limits --provider claude` to collect a single configured provider,
   or `usage-limits` to collect all default-active providers. Add `--json` for the
   same collection as structured data (including per-provider status and errors).

For a one-off invocation without installing the tool, use
`uvx --from git+https://github.com/dzackgarza/usage-limits usage-limits --help`.

For old `cockpit-tools` credentials, use `usage-limits migrate antigravity` or
`usage-limits migrate codex`; `usage-limits migrate --help` lists the available migrations.

The `usage-limits` CLI is the primary interface. Its root command collects usage;
named subcommands handle setup, inspection and the trace server. For example,
`usage-limits providers list --help` shows the options for that command. Integrations should use the
collection's `--json` output rather than scraping the rendered table or duplicating
provider authentication and collection logic.

## Provider coverage

An installed package can declare a selection name in the
`usage_limits.providers` entry-point group. For example,
`work-claude = usage_limits.providers.claude:ClaudeProvider` selects Claude
Code with its usual credentials, account and cache. The value must exactly
identify a built-in reader. Duplicate names and unknown targets fail before
collection. Selecting both names collects the source once. The collector reads
the declaration without importing the package.

Collection displays each provider's result separately.
Failed providers show the original error type and message with no usage rows; successful providers remain visible.
This applies to failures during a provider's collection. Errors before collection
(for example, an unknown provider slug) can terminate the command. Check the
provider status in JSON output; a command that returns a collection can contain
failed providers. Missing credentials are not equivalent to zero usage.

The table includes registered providers, not just those collected by default.
Use `usage-limits --provider <slug>` to explicitly select a provider whose `active`
field in `usage-limits providers list --json` is false.

| Provider | Strategy | How to set up |
| :--- | :--- | :--- |
| Antigravity | Local OAuth | Run `usage-limits login antigravity` |
| Agy Secret Pool | Archived; inactive by default | Run `usage-limits --provider agy-secret-pool` to collect explicitly |
| Claude Code | App-owned subscription OAuth | Run `usage-limits login claude` |
| Claude Console | Cookie session, prepaid credit balance | Sign in at platform.claude.com in Chromium |
| Claude Duet | Cookie session, `maple_sundial` promo credit | Sign in at claude.ai in Chromium |
| Codex | Local OAuth | Run `usage-limits login codex` (or `codex login`) |
| ChatGPT Pro | Archived; inactive by default | Run `usage-limits --provider chatgpt-pro` to collect explicitly |
| Copilot | GitHub CLI token | Run `gh auth login` |
| Cursor | SQLite database | Have Cursor installed and logged in |
| DeepSeek | API key + balance query | Set `DEEPSEEK_API_KEY` environment variable |
| Freebuff | CLI profile / credential store | Log in through the Freebuff CLI; install Bun for keychain-backed profiles |
| Kiro | SQLite | Have Kiro CLI installed and logged in |
| OpenCode Go | Cookie scrape | Visit opencode.ai and log in via Chromium |
| OpenCode Zen | API probe | Nothing — pings a free endpoint, no auth needed |
| OpenMath | OpenMath session | Run `usage-limits login openmath` |
| OpenRouter | Authenticated key metadata | Set `OPENROUTER_API_KEY` |
| Trae | SQLite database | Have Trae installed and logged in |

## Provider setup

### Antigravity

Reads OAuth refresh tokens from the internal credential store, then calls the Google Cloud Code API (`loadCodeAssist`, then project-scoped `retrieveUserQuotaSummary`). Supports multiple accounts and AGY's Gemini vs. Claude/GPT quota pools.

- **Setup**: Run `usage-limits login antigravity` and complete the Google OAuth login.

- **Files**: `~/.config/usage-limits/credentials/antigravity/<account>.json`. With no stored account, the provider reads the `agy` login at `~/.gemini/antigravity-cli/antigravity-oauth-token`. It uses the refresh token of that login to get its own access token and never writes the file.

### Claude Code

Uses its own OAuth login and refresh token to read Claude subscription usage.
The saved reset count comes from the reset grant block in the OAuth usage response.
`available_count` counts active, unpaused grants; `applicable_now_count` counts grants
the service marks `usable_now`. The grant block requires the Claude Code client surface and may change with that private API.

- **Setup**: Run `usage-limits login claude` and complete the browser-based OAuth flow.

- **File**: `~/.config/usage-limits/credentials/claude/default.json`

If the file is missing or empty, the provider reads the Claude Code login at
`~/.claude/.credentials.json`. When the access token has expired and a refresh
token exists, the collector starts Claude Code in safe mode with an initialization
request only. Claude Code refreshes its own login without a model prompt. The
collector rereads the file and fails before contacting the usage endpoint if
the token is still expired.
Malformed nonempty credentials raise a parsing error.

### Claude Console

Reads the prepaid API credit balance of the Claude Console organization, the figure
that https://platform.claude.com/dashboard shows. It uses the Chromium session
cookies of `platform.claude.com`; API keys and the Claude Code OAuth token cannot
read this balance. The provider lists the session's organizations and reads the one
with the `api` capability.

The first row is the total balance, for example `Claude Console credits: $144.57 left`.
With grants, its percentage is the share of the listed grants already used.
Without grants, the report shows the signed balance alone. Each credit grant has its own row, for example
`Claude Console API credit (Ultra): $144.56 of $200.00 left, expires 2026-12-19`.
Grants expire rather than reset, so no row has a reset time. The provider counts as
available while the total balance is above zero. JSON metadata holds the organization,
currency, balance and grants.

These are undocumented Console endpoints and may change without notice.

- **Setup**: Sign in at [platform.claude.com](https://platform.claude.com) in Chromium.

- **No local file to configure**: the cookie is read from the Chromium cookie store.

### Claude Duet

Reads the Claude Duet promotional credit usage (`maple_sundial`) from the `claude.ai` web usage API (`GET https://claude.ai/api/organizations/{org_uuid}/usage`). The Claude Code OAuth usage endpoint (`/api/oauth/usage`) returns `maple_sundial: null`, so this provider uses the Chromium `claude.ai` session cookies (`sessionKey`) with `curl_cffi` Chrome impersonation, selects the organization with the `chat` capability, and reads its `maple_sundial` block.

Reports weekly promotional usage and reset time (`Claude Duet (Weekly): $X of $Y left`), an optional daily window when reported, and the overall promotional offer total and end date (`Claude Duet (Promo Total): $X of $Y left`). Availability is true while `state == "available"`, `remaining_dollars > 0`, and `locked_reason` is unset. JSON metadata includes organization info, `currency`, `balance` (`remaining_dollars`), weekly/total dollar fields, `state`, `ends_at`, and `terms_url`. Also available via the `usage-claude-duet` CLI alias.

- **Setup**: Sign in at [claude.ai](https://claude.ai) in Chromium.

- **No local file to configure**: cookies are read from the Chromium cookie store (D-Bus session bus is configured automatically when running headless).

### Codex

Reads a ChatGPT WHAM API auth file, using either `usage-limits login codex` or the `codex login` command.
The WHAM response reports saved reset credits for each active account.
`available_count` is the held count; `applicable_now_count` is the count that
would restore a usage window now.

- **Setup**: Run `usage-limits login codex` (for multi-account support) or `codex login`.

- **Files**: `~/.config/usage-limits/credentials/codex/<account>.json`. With no stored account, the provider reads the Codex CLI login at `$CODEX_HOME/auth.json` (default `~/.codex/auth.json`) under the email in its `id_token`, the same account name the store uses. It uses that access token as it is and never refreshes it; the Codex CLI refreshes its own login.

### ChatGPT Pro

OpenAI reports Codex, ChatGPT, and Pro usage in one pool, so default collection
reports that pool through Codex. ChatGPT Pro is inactive by default.
Run `usage-limits --provider chatgpt-pro` to collect the history estimate explicitly.
It follows the accounting observations in [CodexBar issue 3436](https://github.com/steipete/CodexBar/issues/3436).

The meter counts completed Pro assistant messages across active, archived, and Project conversations.
A send can produce several completed assistant records.
The displayed range runs from strongly grouped interactions to raw final records.
Grouping requires a shared user turn, exchange, model, active branch, and serial tool continuation.
JSON metadata includes the corresponding remaining range.
These are history estimates.
Deleted, temporary, and unavailable chats can leave gaps.
A history count alone never marks the allowance exhausted.

The default cap is an **assumption** from the issue's Pro plan sample.
Set the cap for your plan in `~/.config/usage-limits/config.toml`:

```toml
[chatgpt_pro]
weekly_limit = 50
refresh_deadline_seconds = 10
# auth_file = "/path/to/codex/auth.json"
```

The window is a provisional rolling week.
A reported Pro model reset anchors the window end; the seven-day span remains an assumption.
A future Pro model limit reported by the server marks access blocked and supplies the reset display.
Empty initialization data does not supply an exact remaining balance.
The JSON output states the window and cap assumptions.

Credentials come from `$CODEX_HOME/auth.json`, or `~/.codex/auth.json` when `CODEX_HOME` is unset.
Only ChatGPT login mode is supported.
On an HTTP 401, the provider rereads a changed credential for the same account and retries once.
Run `codex login` if the credential needs renewal.

Conversation contents enter the process during collection.
Persistent state contains salted identifiers, timestamps, model and grouping data, reset observations, refresh progress, and any server-supplied rate-limit cooldown.
The ledger is scoped to the authenticated account under `~/.local/state/chatgpt_pro_usage/`. Only changed conversations are fetched again.
Later collections stop history pagination at the last successful observation.
An interrupted or timed-out collection saves each completed conversation and resumes from refresh progress on the next collection; it never publishes partial history as a successful usage estimate.
Successful collections are cached for five minutes.
Requests are spaced and bounded by `refresh_deadline_seconds`, which defaults to 10 seconds across the request crawl.
An HTTP 429 with a valid `Retry-After` persists a cooldown until that time; later collections report the rate limit without making history requests.
Without a valid `Retry-After`, the next collection makes a fresh attempt rather than inventing a local delay.
Collection errors preserve the resumable ledger and report unavailable usage with no rows.

### Freebuff

Reads the CLI profile at `~/.config/manicode/credentials.json`. Profiles with `tokenStore = "keychain"` use Bun's native credential-store API with the same service and profile path as the Freebuff CLI. Install Bun for those profiles.
On headless Linux, the lookup connects to the login user's systemd session bus.
File-backed profiles read their `authToken` directly.
Tokens remain in their existing store.

### Copilot

Uses the GitHub OAuth token managed by `gh`.

- **Setup**: Run `gh auth login`.

- **Token**: Retrieved via `gh auth token`.

### Cursor

Reads session tokens from the VS Code global storage SQLite database, then exchanges them for API access to Cursor's usage-summary endpoint.

- **Setup**: Install Cursor and log in.

- **Database**: `~/.config/Cursor/User/globalStorage/state.vscdb` (Linux) or equivalent per-platform VS Code global storage path.

### Agy Secret Pool

The archived provider reads the second, independently-metered Gemini quota pool on production `cloudcode-pa` with the same Antigravity credentials.
It is inactive by default.
Run `usage-limits --provider agy-secret-pool` to collect it explicitly.

- **Files**: shares `~/.config/usage-limits/credentials/antigravity/<account>.json`

### Kiro

Reads OAuth tokens from the Kiro CLI SQLite database.

- **Setup**: Install Kiro CLI and run `kiro login`.

- **Files**: `~/.local/share/kiro-cli/data.sqlite3`

### DeepSeek

Queries the DeepSeek `/user/balance` endpoint. Each currency retains its total,
granted and topped-up amounts. DeepSeek reports whether the balance is sufficient.

- **Setup**: Set the `DEEPSEEK_API_KEY` environment variable.

- **Note**: An unset `DEEPSEEK_API_KEY` raises `KeyError`; the collection reports a provider error, not an empty successful balance. Set the key before running `usage-limits --provider deepseek`.

### OpenCode Go

Scrapes the OpenCode workspace subscription page using a Chromium session cookie.
The workspace ID is auto-discovered from `opencode.ai`.

- **Setup**: Visit [opencode.ai](https://opencode.ai) in Chromium and log in.

- **No local file to configure**: the cookie is read from the Chromium cookie store.

### OpenCode Zen

Pings the free OpenCode inference endpoint as a health check.
The report identifies the probed model and whether it accepted the request or
returned HTTP 429. Other errors propagate.

- **Setup**: Nothing required — no auth, no local files.

- The free probe model and API base are configurable under `[opencode]` as
  `zen_probe_model` and `zen_api_base`. Check the current [model catalog](https://opencode.ai/zen/v1/models)
  before replacing a retired free model.

### OpenMath

Run `usage-limits login openmath` and approve the sign-in through SAIR in your
browser. The command waits for OpenMath to confirm authorization, then saves the
session to `~/.config/usage-limits/credentials/openmath/default.json`.
Run the same command again to replace an expired or revoked session.

`usage-limits --provider openmath` uses that saved session to collect usage.
`OPENMATH_SESSION_TOKEN` and `OPENMATH_TOKEN`, when set, override the saved session.

### OpenRouter

Set `OPENROUTER_API_KEY` and run `usage-limits --provider openrouter` or
`usage-openrouter`. The provider reads `data.free_model_daily_requests` from
[GET /api/v1/key](https://openrouter.ai/docs/api_reference/limits#checking-your-limits).
It reports the service's used, limit and remaining counts for the UTC day, not a
local trace estimate. The daily ceiling is selected by OpenRouter and the counter
resets at midnight UTC. Missing credentials or missing quota data fail
explicitly.

This is the free-model daily policy counter. Exempt accounts/endpoints, BYOK,
paid traffic and per-minute limits are not described by this counter. The API does
not identify enforcement exemptions, so this provider does not infer actual
model/account availability. Reset notices describe only the daily policy counter.
OpenRouter remains inactive by default; explicitly request its provider.

The existing OTLP sink (`usage-limits serve`, `OPENROUTER_SINK_TOKEN`) can still
record locally observed traces in `~/.local/state/openrouter_usage/traces.json`.
Those counts are not substituted for the provider's quota.

### Trae

Reads session tokens from the Trae global storage file, then exchanges them for API access to Trae's usage endpoint.

- **Setup**: Install Trae and log in.

- **File**: `~/.config/Trae/User/globalStorage/storage.json` (Linux) or equivalent per-platform path.

## Configuration

The optional `~/.config/usage-limits/config.toml` contains only overrides to the
built-in defaults. `just init-config` creates an empty configuration without
replacing an existing one. The [settings models](src/usage_limits/config.py)
are the authoritative reference for sections, keys and default values.
Relative credential paths resolve against the home directory.

## Caching

All providers have a per-provider TTL on cached fetch results. The default is
0 seconds (always fetch; results are still persisted). Claude Code and ChatGPT Pro
use a 300-second TTL.

The caching layer:

- Writes every successful `fetch_raw` result to a JSON cache file in the provider's state directory (separate per account for account-scoped providers).

- Reuses a successful cached result only while it is within a positive TTL. Otherwise it attempts a fresh fetch; a failed live fetch never falls back to stale quota data.

- Persists live-fetch failures as error-only entries and discards the previous raw data. The next collection tries again unless the server supplied a request deadline.

For Claude Code, a 429 with a valid `Retry-After` sets a deadline for that
account. Concurrent collectors share the deadline. Until it expires, even a
manual refresh reports `rate_limited` with no quota rows and makes no request.
The next collection after the deadline contacts Anthropic again.

Successful Claude and Codex snapshots show the saved reset count below their usage
table, followed by the provider's usage page URL when a reset applies now.
JSON output puts `available_count`, `applicable_now_count`, and `usage_url` in
`providers[].saved_resets`; `null` means that
the provider did not report a saved reset inventory, while a reported zero is a
known empty inventory. These are saved one-time resets, separate from scheduled
usage-window refresh times.

## Development

- `just check`: Run lint, typecheck, and all tests (requires a configured live-provider environment).
- `just test-hosted`: Run credential-independent acceptance in a temporary home without inherited credential environment variables. Install Bun and gum for the actual native credential lookup and terminal login boundary. GitHub Check and Publish share this acceptance action and build the package.
- `just test-live`: Run tests requiring live endpoints or actual provider accounts. Configure providers using the setup instructions above. Missing credentials, rejected requests and unavailable endpoints fail acceptance. To verify one configured provider, run `just test-live tests/test_codex.py`; a subset is not full live acceptance. Do not copy personal credentials to hosted CI.

- `just bump`: Increment the patch version and tag it.

- `just publish`: Push tags to trigger the PyPI publishing workflow.
