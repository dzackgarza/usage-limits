# Implementation Plan: Claude Console credit balance

**Branch**: `main` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-claude-console-credits/spec.md`

## Summary

Add a `claude-console` provider that reads the Chromium session cookies of `platform.claude.com`, selects the first readable organization with the `api` capability, reads its prepaid credits, and returns a total-balance row followed by one row per credit grant. Availability follows the total balance; to make that possible, `UsageProvider.availability` receives the raw provider data as well as the rows.

## Technical Context

**Language/Version**: Python 3.12+

**Primary Dependencies**: `requests`, `browser_cookie3` (already used by the Ollama and OpenCode Go providers), `pydantic` (`UsageRow`)

**Storage**: the shared fetch cache in the provider state directory (base class); nothing new

**Testing**: pytest; `just test-file tests/test_claude_console.py`; live case marked `live`

**Target Platform**: Linux with Chromium

**Project Type**: CLI and library

**Performance Goals**: Not stated by the request

**Constraints**: Not stated by the request

**Scale/Scope**: Not stated by the request

## Constitution Check

The constitution defers to AGENTS.md, CONTRIBUTING.md and README.md.

| Rule (AGENTS.md) | Plan |
| --- | --- |
| Providers inherit `UsageProvider`, live in `providers/`, are registered in `registry.py` | `ClaudeConsoleProvider(ProviderAccount)` in `providers/claude_console.py`, exported from `providers/__init__.py`, added to `FIRST_PARTY_PROVIDER_CLASSES` |
| TypedDicts for every boundary shape; `cast()` only at `resp.json()` | TypedDicts for the organization list entry, the credits response, a grant, and the raw snapshot |
| No try/except except expected control flow on status codes | The only branch on an error is the HTTP 403 candidate skip, done by checking `status_code` before `raise_for_status()`; no exception is caught |
| No existence checks, no `.get` defaults | Hard key access throughout |
| Provider test with captured real response, exact fields, one failure mode by exception type, no mocks | `tests/test_claude_console.py` with the captured response committed as a fixture |
| README / AGENTS.md provider tables | Updated |

Result: pass. Re-checked after design: pass.

## Research (decisions)

- **Availability needs the balance.** `UsageProvider.availability(rows)` sees only rows; the total row's rounded percent cannot express "amount > 0" exactly (1 cent left of $200 rounds to 100%). Decision: change the base signature to `availability(self, raw: ProviderRaw, rows)` (the alias `saved_resets` already uses; overrides use their provider's raw TypedDict), pass `raw` from `collect_snapshot`, and update the three existing overrides (antigravity, chatgpt_pro, openrouter) and their test call sites to pass `raw`. This is one general mechanism; `metadata(raw, rows)` already has the same shape. Rejected: storing the raw response on the instance during collection (hidden state; availability then untestable without a live fetch).
- **Endpoints**: module constants in `providers/claude_console.py` (`https://platform.claude.com/api/organizations` and `.../{uuid}/prepaid/credits`), as `providers/claude.py` keeps `CLAUDE_USAGE_URL`. No config section: the spec adds no setting.
- **Cookies**: `browser_cookie3.chromium(domain_name=self.cookie_domain)`, where the class attribute `cookie_domain = "platform.claude.com"` lets the rejected-session test point at a domain with no cookies, yields the cookies, collected into a name→value dict passed to `requests` as `cookies=`; a browser `User-Agent` and `Accept: application/json` header as in the Ollama provider.
- **Organization selection**: a module function `api_organizations(orgs)` returns the entries whose `capabilities` contain `"api"`, in order. `fetch_raw` requests credits for each; `status_code == 403` moves to the next; otherwise `raise_for_status()` and return. After the loop, the last 403 response's `raise_for_status()` raises; with no candidate at all, `ValueError`.
- **Money**: `minor / 10**exponent` formatted with `exponent` decimals; prefix `$` when `currency == "USD"`, else `"<currency> "`. Exponent from `balance.credits.exponent`.
- **Overdrawn balance**: `amount` ≤ 0 gives the total row percent 100 and no grant rows when none are listed; `amount` > 0 with no grants raises `ValueError`. Negative money is written `-$3.04`.
- **Expiry text**: `datetime.fromisoformat(expires_at).date().isoformat()`; null expiry omits the clause.

## Data model

- `ConsoleOrganization`: `uuid: str`, `name: str`, `capabilities: list[str]`
- `ConsoleGrant`: `name: str`, `granted_amount_minor_units: int`, `remaining_amount_minor_units: int`, `expires_at: str | None`
- `ConsoleCredits`: `amount: int`, `currency: str`, `balance: {credits: {amount_minor: int, exponent: int}}`, `promo_tranches: list[ConsoleGrant]`, `tranches: list[ConsoleGrant]`
- `ClaudeConsoleRaw`: `organization: {uuid, name}`, `credits: ConsoleCredits`

Rows and metadata are as in spec FR-005 to FR-009.

## Project Structure

```text
src/usage_limits/
├── base.py                      # availability(raw, rows)
├── registry.py                  # register ClaudeConsoleProvider
└── providers/
    ├── __init__.py              # export
    ├── claude_console.py        # new provider
    ├── antigravity.py           # availability signature
    ├── chatgpt_pro.py           # availability signature
    └── openrouter.py            # availability signature
tests/
├── fixtures/claude-console-prepaid-credits.json            # captured 2026-12-09, with grant
├── fixtures/claude-console-prepaid-credits-overdrawn.json  # captured 2026-12-09, overdrawn
├── test_claude_console.py
├── test_antigravity.py, test_agy_secret.py, test_chatgpt_pro.py, test_openrouter.py  # call sites
README.md, AGENTS.md             # provider tables and setup
```

**Structure Decision**: single project, existing layout.

## Validation

- `just test-file tests/test_claude_console.py` — captured-response parsing, availability, failure modes.
- `just test-file` on each touched existing test file — signature change.
- Live: `just test-live tests/test_claude_console.py` with Chromium signed in to platform.claude.com; compare the first row with the dashboard and record the two figures in the run's evidence.

skipped: ceremony — separate research.md, data-model.md, contracts/, quickstart.md; their content is the sections above.
