<!-- GENERATED FROM plan.json — DO NOT EDIT -->

# Tasks: Claude Console credit balance

- **Feature:** `001-claude-console-credits`
- **Workflow:** `owner-sdd`

## Milestone v1.0: Tasks: Claude Console credit balance
- **Deliverable:** Tasks: Claude Console credit balance
- **Inspect:** `see plan.md`
- **Acceptance:** `just test`
- **Budget:** 19h

### U01 (T001) — 1h [standard]
- [x] T001 Commit the two captured credits responses: `tests/fixtures/claude-console-prepaid-credits.json` (from the session capture `console-prepaid-credits.json`, `amount` 14457) and `tests/fixtures/claude-console-prepaid-credits-overdrawn.json` (`amount` -304, no grants).
  - Acceptance: see spec.md and plan.md

### U02 (T002) — 1h [standard]
- [x] T002 Change `UsageProvider.availability` to `availability(self, raw: ProviderRaw, rows)` in `src/usage_limits/base.py`, pass `raw` from `collect_snapshot`; update the overrides in `providers/antigravity.py`, `providers/chatgpt_pro.py`, `providers/openrouter.py` and the call sites in `tests/test_antigravity.py`, `tests/test_agy_secret.py`, `tests/test_chatgpt_pro.py`, `tests/test_openrouter.py`.
  - Acceptance: see spec.md and plan.md

### U03 (T003) — 1h [standard]
- [x] T003 [US1, US2, US3] Write `tests/test_claude_console.py`:
  - Acceptance: see spec.md and plan.md

### U04 (T004) — 1h [standard]
- [x] T004 [US1, US2, US3] Implement `src/usage_limits/providers/claude_console.py` per plan; export it from `providers/__init__.py`; register it in `registry.py` (active).
  - Acceptance: see spec.md and plan.md

### U05 (T005) — 1h [standard]
- [x] T005 Update README (provider coverage table and a "Claude Console" setup section) and the AGENTS.md target provider table.
  - Acceptance: see spec.md and plan.md

### U06 (T006) — 1h [standard]
- [x] T006 Select exactly one `api` organization and raise every HTTP error; delete the 403 skip loop and the helper test per AGENTS.md "Do not retry or recover" (unrequested)
  - Acceptance: see spec.md and plan.md

### U07 (T007) — 1h [standard]
- [x] T007 Delete non-USD formatting and its test; assert USD per FR-007 (unrequested)
  - Acceptance: see spec.md and plan.md

### U08 (T008) — 1h [standard]
- [x] T008 Delete the unobserved positive-balance-without-grants branch and its test (unrequested)
  - Acceptance: see spec.md and plan.md

### U09 (T009) — 1h [standard]
- [x] T009 Replace the test-only `cookie_domain` attribute with a module constant and delete the simulated missing-session test (unrequested)
  - Acceptance: see spec.md and plan.md

### U10 (T010) — 1h [standard]
- [x] T010 Delete `debt.md` (unrequested)
  - Acceptance: see spec.md and plan.md

### U11 (T011) — 1h [standard]
- [x] T011 Own the work unit on issue dzackgarza/usage-limits#20 per AGENTS.md planning migration (missing)
  - Acceptance: see spec.md and plan.md

### U02_2 (T012, T013, T014) — 1h [standard]
Paths: specs/001-claude-console-credits/tasks.md
- [x] T012 [F01] Exercise the real AGS provider icon and popover with the Claude Console JSON contract for positive, zero and overdrawn balances. Add `src/lib/__tests__/claude-console-usage-harness.tsx` and `claude-console-usage.test.ts`, preserving the actual currency signs and amounts through the rendered widgets. Collect and inspect the rendered snapshots and screenshots under the run's artifact directory.
  - Acceptance: see spec.md and plan.md
- [x] T013 [F02] Through the same real consumer boundary, render a mixed collection with a failed Claude Console snapshot and a successful other provider. Assert the original error remains visible and the other provider's results remain unchanged. Do not substitute a fabricated balance or an isolated helper check.
  - Acceptance: see spec.md and plan.md
- [x] T014 [F03] Replace the `metadata.balance as number` escape with a typed Zod contract at the collection boundary and numeric validation at display. Keep the existing dynamic provider model and visible-fetch-error behavior; do not add a provider-specific layout or a second balance implementation.
  - Acceptance: see spec.md and plan.md

### U03_2 (T015) — 1h [standard]
Paths: tests/test_claude_console.py, specs/001-claude-console-credits/tasks.md
- [x] T015 [US1] In `tests/test_claude_console.py::test_overdrawn_balance_has_no_grant_denominator`, preserve `rows == []` and replace the balance-only metadata assertion with exact equality to `organization_uuid` `00000000-0000-4000-8000-000000000001`, `organization_name` `Console Org`, `currency` `USD`, `balance` `-3.04` and `grants` `[]`. Change no production code, fixture or percentage behavior.
  - Acceptance: see spec.md and plan.md

### U04_2 (T016) — 1h [standard]
Paths: specs/001-claude-console-credits/debt.md, specs/001-claude-console-credits/tasks.md
- [x] T016 Record audit-4 F02 as one row in `specs/001-claude-console-credits/debt.md`, retaining the historical workflow departure of `c5aa5cb` and its lack of a substantive implementation or acceptance correction. Do not add a new tracker, change the governance artifacts or claim the debt is closed.
  - Acceptance: see spec.md and plan.md

### U05_2 (T017) — 1h [standard]
Paths: tests/test_kiro.py, specs/001-claude-console-credits/tasks.md
- [x] T017 Apply audit-5 F03. In `tests/test_kiro.py`, pass the unchanged `fixtures/kiro-usage.json` capture through `to_rows` and assert exactly `Kiro (Credit)`, 100%, the real `nextDateReset` and exhaustion. Retain the separate trial-denominator proof. Replace shape-only live assertions with exact ordinary-credit measurement and reset comparisons for applicable reported nonzero limits. Keep optional unreported meters out of required observations; do not edit the fixture or provider.
  - Acceptance: see spec.md and plan.md

### U06_2 (T018) — 1h [standard]
Paths: tests/test_trae.py, tests/fixtures/trae-usage-intl.json, specs/001-claude-console-credits/tasks.md
- [x] T018 Apply audit-5 F02. Restore the byte-exact authenticated Trae quota capture from `e788866b1c82c66c38b8e368eafd34f9a955e6cb:tests/fixtures/trae-usage-intl.json`. Use its unchanged real fields to assert `Trae Basic (30d)`, 1% (0.00059 of 1, with positive partial usage preserved), reset `2026-11-01T00:00:00Z` (the actual `end_time` plus one), and no bonus rows with measured zero bonus limit. Replace the constructed normalization response and weak live case with this verified parser proof. Preserve the actual HTTP 401 attempt as authentication evidence only, not a successful current measurement. Fetch and authentication code is unchanged, so captured-response proof is the applicable required boundary. Do not fabricate enabled bonus or substitute arbitrary reset or count values.
  - Acceptance: see spec.md and plan.md

### U07_2 (T019) — 1h [standard]
Paths: tests/test_cursor.py, tests/fixtures/cursor-usage-summary.json, specs/001-claude-console-credits/tasks.md
- [x] T019 Apply audit-5 F01. Use the verified live-Ultra `SAMPLE` published at `akitaonrails/ai-usagebar` `39689bf553a02e5c01f06d0d0bdd2f41d6447198`, `src/cursor/types.rs`, as a real current usage-summary capture. Assert exact rows for plan usage 40000/40000 at 100%, reset `2026-08-04T00:35:51Z`, and enabled on-demand usage 1785/35000 at 5% with no reset. Replace shape-only local live assertions that cannot currently obtain credentials and replace or clearly distinguish the unverified constructed on-demand case. Preserve the real capture and applicable fields; do not invent missing credentials, a disabled meter or different measurements. The local `state.vscdb` missing-database attempt is setup evidence only, not a successful live observation.
  - Acceptance: see spec.md and plan.md

### U08_2 (T020) — 1h [standard]
Paths: specs/001-claude-console-credits/tasks.md
- [x] T020 Apply audit-6 F02 as a red regression in the real AGS widgets. Mixed-provider evidence keeps its real Gemini quota but omits unsupported availability. A successful history-only snapshot with no quota rows and no availability entry must report `Availability unknown`, not infer availability from quota or successful collection. Preserve all positive, zero, overdrawn and original HTTP 403 observations. Inspect the actual unknown and mixed tooltips plus native icon state from the production widgets.
  - Acceptance: see spec.md and plan.md

### U09_2 (T021) — 1h [standard]
Paths: specs/001-claude-console-credits/tasks.md
- [x] T021 In the consumer's shared availability reader, distinguish `status: ok`, measured quota and explicitly reported availability. With no availability entries, use the `unknown` label and the native unknown dot; do not infer availability from quota exhaustion or an empty row list. Preserve rate-limited/error handling, measured sublabel balances and resets, and the actual reported availability of Console. Show `Availability unknown` for the new cases, without denying monetary observations or inventing percentages, balances or reset dates.
  - Acceptance: see spec.md and plan.md
