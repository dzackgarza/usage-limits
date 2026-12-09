# Tasks: Claude Console credit balance

**Input**: [spec.md](spec.md), [plan.md](plan.md)

## Unit U1 — claude-console provider (one commit)

Prerequisites: none. All tasks are coupled: the provider needs the availability signature, and the tests and docs describe the provider.

- [x] T001 Commit the two captured credits responses: `tests/fixtures/claude-console-prepaid-credits.json` (from the session capture `console-prepaid-credits.json`, `amount` 14457) and `tests/fixtures/claude-console-prepaid-credits-overdrawn.json` (`amount` -304, no grants).
- [x] T002 Change `UsageProvider.availability` to `availability(self, raw: ProviderRaw, rows)` in `src/usage_limits/base.py`, pass `raw` from `collect_snapshot`; update the overrides in `providers/antigravity.py`, `providers/chatgpt_pro.py`, `providers/openrouter.py` and the call sites in `tests/test_antigravity.py`, `tests/test_agy_secret.py`, `tests/test_chatgpt_pro.py`, `tests/test_openrouter.py`.
- [x] T003 [US1, US2, US3] Write `tests/test_claude_console.py`:
  - US1 scenario 1: fixture → exactly the two rows of the spec (identifiers, pct 28, `reset_at` None).
  - US1 scenario 2: metadata equals the spec's fields and values.
  - US1 scenario 4: `list_providers()` lists `claude-console` active.
  - US1 scenario 5: overdrawn fixture → one row `Claude Console credits: -$3.04 left`, pct 100.
  - Null expiry and purchased-after-included order: a purchased grant with `expires_at` null appears after the included grant with no expiry clause.
  - US2: grant at 100% with amount > 0 → available now; overdrawn fixture → unavailable, `available_when` None, entry name `Claude Console`.
  - US3: missing `amount` → `KeyError`; organization list with no `api` capability → `ValueError`; no grants with `amount` > 0 → `ValueError`.
  - US3 scenario 3 (`@pytest.mark.live`, network): provider with no session cookie, collected through `registry._completed_snapshot` → status `error`, no rows, error type `httperror`. The cookie source domain is a provider attribute so the test can point it at a domain with no cookies.
  - FR-007: non-USD currency → `EUR` prefix.
  - `api_organizations` keeps only `api` organizations, in order.
  - Live (`@pytest.mark.live`): `fetch_raw` + `to_rows` against the signed-in session; first identifier starts with `Claude Console credits: `.
- [x] T004 [US1, US2, US3] Implement `src/usage_limits/providers/claude_console.py` per plan; export it from `providers/__init__.py`; register it in `registry.py` (active).
- [x] T005 Update README (provider coverage table and a "Claude Console" setup section) and the AGENTS.md target provider table.

Acceptance for U1: `just test-file` passes for `tests/test_claude_console.py` and each touched test file; `just check-file` passes for each changed Python file; the live case passes with Chromium signed in; the first row matches the dashboard balance.
