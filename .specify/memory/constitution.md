# usage-limits Constitution

The existing repository governing sources are [AGENTS.md](../../AGENTS.md),
[CONTRIBUTING.md](../../CONTRIBUTING.md) and [README.md](../../README.md).
Preserve their requirements and acceptance criteria.

Every authorized work unit follows the
[shared native Spec Kit workflow](https://github.com/dzackgarza/ai/blob/main/spec-kit/workflows/README.md).
The global policy supplies the common constitution defaults and required
contribution alignment; the repository-specific principles below govern the
substantive work. The owning issue and its feature artifacts retain
requirements, dependencies, proofs, tests and delivery evidence. No local copy
of the global workflow or Frontier extension is required.

## Sources

| ID | Source |
| --- | --- |
| [AG] | `AGENTS.md` (Code Conventions, Error and Failure Philosophy, Testing Requirements, Target Providers) |
| [RM] | `README.md` (Quick start, Provider coverage, Provider setup, Caching, Development) |

## Core Principles

### U1. A provider never presents fabricated data

Plausible-looking output from a broken parser is the failure this tool exists
to prevent. Missing keys, files, credentials or endpoints fail visibly; no
`.get(key, default)` that is indistinguishable from real data, no `return {}`
on parse failure, no default `pct_used=0.0`, no synthetic state when a state
file is absent [AG]. Missing credentials are never zero usage [RM].

### U2. Failures propagate unaltered

Provider code does not catch, interpret, retry or explain failures: no
`try/except` that prints a guessed message, no `print(...); sys.exit(1)`, no
existence check before access, no retry or re-authentication on a true
failure [AG]. Two boundaries are defined behavior, not exceptions to this
rule:

- An expired OAuth access token with a valid refresh token is refreshed
  internally and the request retried once; a failed refresh propagates [AG].
- The collection boundary records each provider's exception as that
  provider's error snapshot with the original type and message and no rows,
  while successful providers stay visible; errors before collection (for
  example an unknown provider slug) terminate the command [RM;
  `tests/test_collection_failures.py`].

### U3. Typed boundaries

Every data shape that crosses a boundary (API response, file read,
subprocess output) has a TypedDict or model; no `dict[str, Any]`, no `Any`,
no `-> object`, no `# type: ignore`; `cast()` is used only at JSON-decoding
boundaries [AG].

### U4. One provider contract

The collector owns account resolution, acquisition, interpretation and publication.
Its approved readers inherit `UsageProvider` in `src/usage_limits/providers/`.
The registry binds each source to its reader. The `usage_limits.providers`
entry point group declares aliases for approved sources. The collector reads
these declarations without importing extension code.
Default activation is the registry's `INACTIVE_PROVIDERS`
complement; `usage-limits providers list --json` is its public statement
[AG, RM].

### U5. Every provider is proved through its own parser

Each provider has a test that passes a captured real response (or a fixture
preserving the real boundary structure) through `fetch_raw`/`to_rows`,
asserts exact row fields, and tests at least one failure mode by exception
type. No mocks, monkeypatching, stubs or fakes; no hand-built `UsageRow`
rendering tests; no coverage theater. Tests are classified before they are
kept: owned substantive and boundary/interlock tests stay, the rest go [AG].
Captured-response proof and live collection proof are different guarantees:
a fetch or authentication change needs its live boundary, and a missing
prerequisite is a setup failure, never evidence [AG].

### U6. The CLI's JSON is the integration surface

Integrations use `usage-limits --json` rather than scraping the table or
duplicating provider authentication or collection [RM]. `doctor` checks local
credentials and prerequisites; it is not a live quota check [RM].

### U7. Caches never stand in for a failed fetch

A cached result is reused only within a positive TTL; a failed live fetch
replaces the cache entry with an error-only entry and propagates; stale data
is never shown after a failure [RM; `tests/test_caching.py`].

## Engineering defaults particular to this repository

- **E1. Tier 1.** Tier 1 core behavioral acceptance is the Independent Tests
  of the P1 stories in `specs/002-quota-collection/spec.md` and each provider
  feature spec.
- **E2. Live acceptance.** `just test-live` is the live boundary; hosted CI
  runs `just test-hosted` without credentials. Personal credentials never
  enter hosted CI [RM].
- **E3. Feedback loop.** `specs/000-feedback-loop/spec.md` is the one
  specification of the development feedback loop and its timing.

## Governance

Amend in place with a version bump: MAJOR when a principle is removed or
reversed, MINOR when one is added or materially expanded, PATCH for
clarifications.

**Version**: 2.0.0 | **Ratified**: 2026-12-12 | **Last Amended**: 2026-12-12
