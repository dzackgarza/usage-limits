> **Planning migration — Spec Kit and itree**
>
> Select the work-unit issue with itree. Use Spec Kit to plan and execute the work.
> The issue body and comments hold the current plan, tasks, progress and evidence.
> Earlier instructions that assign this work to vault cards or a separate task list
> identify records to migrate. Match each obligation to its owning issue. Preserve
> task IDs, order, prerequisites, acceptance criteria and evidence. Verify the transfer
> on the issue before retiring the old tracker. An open obligation stays open.

The repository constitution is `.specify/memory/constitution.md`. The development
feedback loop is `specs/000-feedback-loop/spec.md`; the collection baseline is
`specs/002-quota-collection/spec.md`; provider features have their own specs.

# AGENTS.md

## Project Overview

`usage-limits` is a Python-based tool and library for tracking and reporting usage
quotas for various AI models and services (e.g., Anthropic, OpenAI, OpenRouter, GitHub
Copilot). It provides a unified interface for fetching raw usage data, converting it to
normalized usage rows, and rendering these as human-readable tables or firing
notifications (via `ntfy`) when limits are reached.

## Tech Stack

- **Language:** Python 3.12+
- **Dependency Management:** `uv`
- **Testing:** `pytest`
- **Linting/Formatting:** `ruff`
- **Type Checking:** `mypy`
- **CLI Framework:** Built-in `argparse` with `rich` for rendering.

## Code Conventions

- Follow standard Python conventions (PEP 8).
- Use `ruff` for all formatting and linting.
- Prefer type hints for all function signatures and class members.
- Define TypedDicts for each data shape that crosses a boundary (API response, file
  read, subprocess output). Use them instead of `dict[str, Any]` for structured data,
  so that each key access is typed.
- Do not suppress type errors with `# type: ignore`. If mypy reports an error, fix
  the type definition. The shared semgrep rules `py-no-type-ignore`, `py-no-any-type`
  and `py-no-object-return` in `~/ai-review-ci` report `# type: ignore`, `Any` and
  `-> object` in CI.
  Use `cast()` at JSON-decoding boundaries (`json.loads`, `resp.json()`) to assert the
  expected shape — this is an explicit programmer assertion, not a suppression.
- Providers should inherit from `UsageProvider` in `src/usage_limits/base.py`.
- New providers should be added to `src/usage_limits/providers/` and registered in
  `src/usage_limits/registry.py`.

## Error and Failure Philosophy

The only valid failure mode is an uncaught exception. Every rule below follows from
this.

### Do not interpret failures for the user

Do not `print("Error: ...")` + `sys.exit(1)`. Do not catch exceptions to produce
"helpful" messages. Do not try to guess what went wrong.

A 403 means "I don't know why."
It does not mean "log in again" — next week the API might return 403 for a different
reason, and the interpretation will be wrong.
The user reads the raw exception and figures it out.
If they can't, the tool needs better documentation, not better error guessing.

### Do not catch exceptions

No try/except blocks.
Let every exception propagate as a raw traceback.
The traceback tells the user exactly what failed, where, and with what data.

The only exception is `try/except` for genuinely expected control flow (e.g., re-raising
non-target status codes), never for wrapping or explaining errors.

### Do not check existence before access

Do not `if path.exists(): read()` — just `read()` and let `FileNotFoundError` propagate.
Do not `if key in dict:` before `dict[key]` — just index and let `KeyError` propagate.
The exception tells the user exactly what resource is missing.

### Do not use fallback defaults

Every `.get(key, default)` that could produce data indistinguishable from a real value
is fraud. Use hard key access (`dict[key]`) everywhere.
If the key is missing, `KeyError` propagates — the user sees the exact field name that
the API no longer returns.

`assert x is not None` is acceptable when a value is expected to exist but the type is
nullable — it crashes with a clear assertion failure at the exact point of violation.

### Do not retry or recover

If a network request fails, or a 401 is returned due to a non-refreshable or failed authentication error — propagate the error. Do not attempt retry or recovery logic for true failures.

Note that for token-based OAuth credentials, token expiration (resulting in an expected HTTP 401 status) is a natural part of the token lifecycle. In these specific cases, the app is expected to refresh the token internally using its cached refresh tokens. Once refreshed, the request is retried. If the refresh itself fails, or the token is non-refreshable, the resulting failure must propagate loudly. The user runs the tool again after fixing the issue.

## Testing Requirements

### Test and parsing rules

- Each provider has a test. A provider with no test is assumed broken until
  proven otherwise. The test must exercise `fetch_raw` + `to_rows` against a captured
  real response or verified fixture.
- No silent fallthrough. `to_rows` does not use `.get(key, default)` with a
  default that is indistinguishable from valid low-usage data. The ai-review-ci semgrep
  rule `py-no-dict-get-default` rejects this pattern at commit time.
  If a key is missing from `fetch_raw` output, that is a parse error — fail explicitly,
  do not default to `0.0` or `[]`.
- No syntax-only rendering tests. Constructing a `UsageRow` by hand and asserting it
  renders is not a provider test.
  It tests rich, not the repository.
  Every provider test must pass real or captured API output through the provider's
  parsing logic.
- No coverage theater. A passing test suite with zero provider coverage proves nothing about the providers.
  Each provider's test must prove the provider produces correct rows from real-world
  representative input, not just that the framework doesn't crash.
- During editing use `just test-file FILE [CASE]` for one small file or exact pytest
  node suffix. It retains native output and imposes a 60-second process bound.
  `just setup` prepares locked dependencies explicitly; collection never installs them.
  Use `just check-file FILE` for selected-file formatting/lint. `just typecheck`
  performs dependency-wide type analysis, so its imported-module findings belong to
  the required broad acceptance boundary rather than every local edit.
- Preserve and read the first failure log before another attempt. Run the regression
  once red and once after the fix. Do not replace a failing selected case with `-k`,
  skip markers, repeated retries, a different provider, or a full-suite detour.
  Captured-response parsing proof and live collection proof establish different
  guarantees: provider fetch/auth changes require their real selected live boundary
  after explicit credential/service preparation. A missing prerequisite is a setup
  failure, never evidence that the provider works. Required complete acceptance
  remains in `just check`/`test-ci` at the milestone, with valid unchanged evidence reused.
- No mocks. Test against real data or captured responses, not `unittest.mock`,
  `monkeypatch`, stubs, fakes, or simulated environments. The ai-review-ci semgrep rules
  `py-no-mock-import`, `py-no-magicmock`, and `py-no-monkeypatch` reject the first two.

### Banned patterns — the principle

A provider never presents fabricated data to the user.
A crash with a visible error is correct.
Plausible-looking output from a broken parser misleads the user.

Code asserts that the resource it needs exists, and fails
immediately if it does not.
Fallbacks, defaults, silent recovery, and synthetic data are not acceptable. If
`fetch_raw` needs a file, the file must be present.
If `to_rows` needs a key, the key must be in the dict.
If an API is required, the endpoint must respond.
The only acceptable failure mode is visible failure.

| Pattern | Why it's an instance of the principle |
| --- | --- |
| `raw.get("key", 0.0)` in `to_rows` | A missing key produces `0.0`, which looks like "0% used — everything is fine." User can't tell the difference between a real zero and a broken parser. |
| `return {}` from `fetch_raw` on parse failure | `{}` flows through `to_rows` and every `.get(key, default)` produces a default. User sees a full table of fabricated data. |
| `pct_used=0.0` as default | A fresh quota window and a broken parser are indistinguishable — both produce 0%. |
| `{"count": 0}` when state file doesn't exist | User sees "0 requests used" and thinks the tool is working. The tool is disconnected. |
| Hand-constructed `UsageRow` in provider tests | Proves the renderer works, proves nothing about the provider. Skips the entire data-collection boundary. |
| `try/except` that prints a custom message | Catches the real error, replaces it with a guess that will go stale. The real traceback is always more informative. |
| `# type: ignore` | Hides a real type error instead of fixing the type definition. |
| `print("Error: ..."); sys.exit(1)` | Interprets the failure for the user. The interpretation will be wrong when the API changes. |
| Retry/re-auth logic on HTTP 401 for non-refreshable credentials | Attempts recovery or prompts the user for credentials during a background/hot path instead of propagating the error. Real authentication failures (e.g., invalid client secret, expired refresh token) must propagate loudly. Internally refreshing an expired access token via a valid refresh token is allowed and expected. |
| `dict[str, Any]` for structured data | Every key access is untyped — a missing key becomes a runtime KeyError instead of a type-checker error. |

### What constitutes a provider test

A valid test for provider `Foo` must:

1. Have a captured real response from `foo fetch` / `foo usage` / the relevant API (or a
   minimal fixture that preserves the real boundary structure).
2. Call `FooProvider().fetch_raw()` or simulate the boundary with the captured response
   as input.
3. Call `FooProvider().to_rows(raw)` and assert the resulting `UsageRow` fields match
   expected values — exact `pct_used`, exact `reset_at`, exact `identifier`.
4. Test at least one failure mode: missing credentials, malformed response, timeout, or
   exhausted quota — asserted by exception type, not error message string.

### Audit procedure for existing tests

Before keeping any test, classify it:

- **Owned substantive** — Proves repository-owned nontrivial behavior (parsing,
  normalization, failure handling).
- **Boundary/interlock** — Proves correct interaction at an owned edge (CLI output →
  data model).
- **Redundant** — Repeats an already-proved claim without adding a new owned guarantee.
- **Dependency-owned** — Tests rich, pydantic, or another dependency rather than
  repository logic.
- **Private trivia** — Tests internal details with no meaningful contract value.

Keep the first two. Delete the rest.

## Key Files

- `src/usage_limits/base.py`: Abstract base class for providers.
- `src/usage_limits/contracts.py`: Data models and contracts.
- `src/usage_limits/registry.py`: Provider registration and discovery.
- `src/usage_limits/table.py`: Table rendering logic.
- `src/usage_limits/providers/`: Individual service implementations.

## Target Providers

The following providers are required.
Checkmarks indicate implemented + tested.

| Provider | Status | Technique |
| --- | :---: | --- |
| Antigravity | ✅ | builtin |
| Agy Secret Pool | ⬜️ | disabled (listed in `INACTIVE_PROVIDERS`); shares Antigravity credentials |
| Claude Code | ✅ | builtin |
| Claude Console | ✅ | Chromium cookie → `/api/organizations` → `prepaid/credits` |
| Claude Duet | ✅ | Chromium cookie + `curl_cffi` → `claude.ai/api/organizations` → `/usage` (`maple_sundial`) |
| Codex | ✅ | builtin |
| Copilot | ✅ | `gh auth token` → `GET /copilot_internal/user` |
| Windsurf | :x: | archived — free tier unusable, constant "high demand" errors |
| Kiro | ✅ | builtin |
| Cursor | ⬜️ | disabled (listed in `INACTIVE_PROVIDERS`); SQLite `state.vscdb` → JWT → usage-summary API |
| Gemini CLI | ❌ | CLI hangs; will be deprecated soon |
| Qoder | :x: | archived — free tier model worse than GPT-4o, unusable for real work |
| Trae | ✅ | SQLite `storage.json` → `Cloud-IDE-JWT` → ent_usage API |
| OpenCode Go | ✅ | Chrome cookie → `/workspace/{id}/go` HTML scrape |
| OpenCode Zen | ⬜️ | disabled (listed in `INACTIVE_PROVIDERS`); model-specific inference probe |
| OpenMath | ✅ | Bearer token → `POST /v1/org_model_usage` |
| ChatGPT Pro | ⬜️ | disabled (listed in `INACTIVE_PROVIDERS`); Codex ChatGPT auth → conversation history → estimated Pro message counts |
| DeepSeek | ⬜️ | disabled (listed in `INACTIVE_PROVIDERS`); `DEEPSEEK_API_KEY` → `/user/balance` |
| Freebuff | ✅ | CLI profile; keychain profiles through Bun |
| OpenRouter | ⬜️ | disabled (listed in `INACTIVE_PROVIDERS`); `OPENROUTER_API_KEY` → `GET /api/v1/key` free-model daily counter |

<!-- agent-memory:start -->
# Agent memory

This repository uses the central agent memory vault at `/home/dzack/.agent-memory-vault`.

Project memory key: `projects/github.com__dzackgarza__usage-limits/index`.

Repository `.agents` and `.hermes` paths are symlinks to the same vault-owned project directory.

Before changing architecture, search both project and global memory:

```bash
agent-memory search --scope both "<task or subsystem>"
```

Record durable repo-specific lessons with:

```bash
agent-memory add --scope project --type decision --title <title> --content <content>
agent-memory add --scope project --type trap --title <title> --content <content>
agent-memory add --scope project --type advice --title <title> --content <content>
agent-memory add --scope project --type context --title <title> --content <content>
agent-memory add --scope project --type reference --title <title> --content <content>
```

Use `agent-memory retrieve <key>`, `agent-memory update <key>`, and `agent-memory delete <key>` for memory CRUD.

Move reusable lessons during maintenance with:

```bash
agent-memory maintain move <key> --to global/advice
```
<!-- agent-memory:end -->
