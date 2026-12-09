# Tasks: Claude Console credit balance

**Input**: [spec.md](spec.md), [plan.md](plan.md)

## Unit U1 — claude-console provider (one commit)

Prerequisites: none. All tasks are coupled: the provider needs the availability signature, and the tests and docs describe the provider.

- [ ] T001 Commit the captured response as `tests/fixtures/claude-console-prepaid-credits.json`.
- [ ] T002 Change `UsageProvider.availability` to `availability(self, raw, rows)` in `src/usage_limits/base.py`, pass `raw` from `collect_snapshot`; update the overrides in `providers/antigravity.py`, `providers/chatgpt_pro.py`, `providers/openrouter.py` and the call sites in `tests/test_antigravity.py`, `tests/test_agy_secret.py`, `tests/test_chatgpt_pro.py`, `tests/test_openrouter.py`.
- [ ] T003 [US1, US2, US3] Write `tests/test_claude_console.py`:
  - US1 scenario 1: fixture → exactly the two rows of the spec (identifiers, pct 28, `reset_at` None).
  - US1 scenario 2: metadata equals the spec's fields and values.
  - US2: grant at 100% with amount > 0 → available now; amount 0 → unavailable, `available_when` None.
  - US3: missing `amount` → `KeyError`; organization list with no `api` capability → `ValueError`; non-USD currency → `EUR` prefix.
  - `api_organizations` keeps only `api` organizations, in order.
  - Live (`@pytest.mark.live`): `fetch_raw` + `to_rows` against the signed-in session; first identifier starts with `Claude Console credits: `.
- [ ] T004 [US1, US2, US3] Implement `src/usage_limits/providers/claude_console.py` per plan; export it from `providers/__init__.py`; register it in `registry.py` (active).
- [ ] T005 Update README (provider coverage table and a "Claude Console" setup section) and the AGENTS.md target provider table.

Acceptance for U1: `just test-file` passes for `tests/test_claude_console.py` and each touched test file; `just check-file` passes for each changed Python file; the live case passes with Chromium signed in; the first row matches the dashboard balance.
