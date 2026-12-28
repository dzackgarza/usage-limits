# Feature Specification: Quota collection, rendering and caching baseline

**Feature Branch**: `002-quota-collection`
**Created**: 2026-12-12
**Status**: Draft (baseline of shipped behavior, recovered from README.md,
AGENTS.md and the test suite)
**Input**: Existing collection pipeline at bc3d92d. Provider-specific
behavior is specified per provider (for example
`specs/001-claude-console-credits/spec.md`) and in README.md Provider setup.

## User Scenarios & Testing

### User Story 1 - Collect all default-active providers (Priority: P1)

The owner runs `usage-limits` and sees one snapshot per default-active
provider, each with its usage rows or its error.

**Independent Test**: `tests/test_cli.py::test_cli_runs_full_collection_pipeline`.

**Acceptance Scenarios**:

1. **Given** no `--provider`, **Then** every provider whose `active` field is
   true in `usage-limits providers list --json` is collected.
2. **Given** `--provider <slug>` for an inactive provider, **Then** it is
   collected explicitly.
3. **Given** one provider fails during collection, **Then** its snapshot has
   status `error`, no rows, and the original exception type and message; the
   other providers' snapshots are unaffected
   (`tests/test_collection_failures.py::test_missing_credentials_remain_a_provider_error`).
4. **Given** an unknown slug, **Then** the command terminates before
   collection.

### User Story 2 - Read the collection as JSON (Priority: P1)

An integration reads `usage-limits --json` and gets the same collection,
including per-provider status, errors and saved resets.

**Independent Test**: `tests/test_cli.py::test_module_cli_lists_registered_providers_as_json`
for the registry listing; the collection JSON is exercised by
`::test_cli_runs_full_collection_pipeline`.

**Acceptance Scenarios**:

1. **Given** a provider that reports saved resets, **Then**
   `providers[].saved_resets` holds `available_count`,
   `applicable_now_count` and `usage_url`; `null` means not reported, zero
   means a known empty inventory.

### User Story 3 - Cache without hiding failures (Priority: P1)

**Independent Test**: `tests/test_caching.py::test_write_cache_error_wipes_raw_data`,
`::test_fresh_cache_hit_within_ttl`, `::test_ttl_zero_re_fetches_each_time`,
`::test_account_providers_do_not_share_fetch_cache_files`,
`tests/test_cli.py::test_cli_fetch_failure_replaces_stale_cache_and_is_retried`,
`tests/test_claude_cooldown.py::test_claude_honors_retry_after_across_processes`.

**Acceptance Scenarios**:

1. **Given** TTL 0 (the default), **Then** every collection fetches and still
   persists the result.
2. **Given** a positive TTL (Claude Code, ChatGPT Pro: 300 s) and a fresh
   entry, **Then** the cached result is reused.
3. **Given** a live-fetch failure, **Then** the entry becomes error-only, raw
   data is discarded, the failure propagates, and the next permitted collection
   fetches again.
4. **Given** an account-scoped provider, **Then** each account has its own
   cache file.
5. **Given** a Claude Code 429 with a `Retry-After` delay or HTTP date,
   **Then** collectors for that account report the original error without
   sending a request or moving the deadline until the delay expires.
6. **Given** an expired Claude Code CLI login with a refresh token and no
   app-owned credential, **Then** initialize Claude Code without a prompt
   and reread its login before requesting usage. If the CLI is missing or
   the login remains expired, report that failure without sending the token.

### User Story 4 - Render snapshots (Priority: P2)

**Independent Test**: `tests/test_rendering.py::test_render_provider_snapshot_includes_account_in_title`,
`::test_render_saved_resets_links_usage_page_when_one_applies`.

**Acceptance Scenarios**:

1. **Given** a non-default account, **Then** the title names the account.
2. **Given** saved resets of which one applies now, **Then** the count is
   shown with the provider's usage page URL; with none applicable, only the
   banked count.

### User Story 5 - Manage app-owned credentials (Priority: P2)

**Independent Test**: `tests/test_store.py::test_credential_store_lifecycle`,
`::test_get_nonexistent_raises_file_not_found`,
`tests/test_login_wizard.py::test_login_wizard_fails_loudly_when_gum_missing`.

### Edge Cases

- A truncated cache file reads as a miss (`tests/test_caching.py::test_read_cache_returns_none_on_truncated_file`).
- A malformed stored credential raises `KeyError`; a missing one raises
  `FileNotFoundError` (`tests/test_store.py`).
- The OTLP sink rejects unauthorized posts (`tests/test_server.py::test_unauthorized`);
  its local trace counts are never substituted for a provider's quota [RM].

## Requirements

- **FR-001**: Collection MUST produce one snapshot per selected provider and
  account, with status, rows, availability and errors.
- **FR-002**: A provider failure MUST be recorded with its original exception
  type and message and no rows.
- **FR-003**: The cache MUST never return data after a failed live fetch.
- **FR-004**: Activation MUST be defined only by the registry and reported by
  `providers list --json`.
- **FR-005**: Third-party selections MUST resolve through the
  `usage_limits.providers` entry point group to collector-approved sources
  under [feature 003 FR-001](../003-collector-owned-reporting/spec.md).

## Key Entities

- **Provider snapshot**: provider slug, account, status (`ok`, `error` or
  `rate_limited`), rows,
  availability, errors, saved resets, metadata.
- **Usage row**: identifier, percent used, reset time (absent for expiring
  credit).
- **Cache entry**: per provider and account; raw data or error only.

## Success Criteria

- **SC-001**: A broken provider never yields rows that look like valid usage.
- **SC-002**: Every User Story's Independent Test passes with no mocks.

## Acceptance repair: native run c8ff6e7f

The original Independent Test for US1 selected only inactive OpenCode Zen and
therefore did not exercise default-active collection. The unselected production
invocation already satisfies US1; this repair changes its proof, not collection
behavior.

- Replace that test's provider selection with the real unfiltered
  `usage-limits --json` invocation and parse its `UsageCollection`.
- Compare a `Counter` of `(provider, account)` identities against the typed
  active registry entries resolved through `get_provider_class` and
  `resolve_accounts`. Deduplicate canonical provider classes before resolving
  accounts so an approved alias does not create a second source.
- Require successful snapshots to have no errors. Require failed snapshots to
  have no rows or availability and exactly one structured error recording an
  exception type. Preserve each provider's own usage assertions and the
  original-exception normalization proof rather than requiring universal live
  success or inventing quotas.
- Retain the original successful explicit OpenCode Zen invocation and all its
  assertions in a separate live test named for explicit inactive selection.

Acceptance is one passing focused run of `just test-file tests/test_cli.py`,
including the real default-active invocation and the retained explicit-selection
case, within the existing 60-second focused bound. No production change or
fabricated provider inventory, credential, response or error is authorized.
