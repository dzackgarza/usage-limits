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
  - US1 scenario 5: overdrawn fixture → `Claude Console credits: -$3.04 left` without quota rows (feature 003 FR-004).
  - Null expiry and purchased-after-included order: a purchased grant with `expires_at` null appears after the included grant with no expiry clause.
  - US2: grant at 100% with amount > 0 → available now; overdrawn fixture → unavailable, `available_when` None, entry name `Claude Console`.
  - US3: missing `amount` → `KeyError`.
  - Live (`@pytest.mark.live`): `fetch_raw` + `to_rows` against the signed-in session; first identifier starts with `Claude Console credits: `.
- [x] T004 [US1, US2, US3] Implement `src/usage_limits/providers/claude_console.py` per plan; export it from `providers/__init__.py`; register it in `registry.py` (active).
- [x] T005 Update README (provider coverage table and a "Claude Console" setup section) and the AGENTS.md target provider table.

Acceptance for U1: `just test-file` passes for `tests/test_claude_console.py` and each touched test file; `just check-file` passes for each changed Python file; the live case passes with Chromium signed in; the first row matches the dashboard balance.

## Phase 2: Convergence

- [x] T006 Select exactly one `api` organization and raise every HTTP error; delete the 403 skip loop and the helper test per AGENTS.md "Do not retry or recover" (unrequested)
- [x] T007 Delete non-USD formatting and its test; assert USD per FR-007 (unrequested)
- [x] T008 Delete the unobserved positive-balance-without-grants branch and its test (unrequested)
- [x] T009 Replace the test-only `cookie_domain` attribute with a module constant and delete the simulated missing-session test (unrequested)
- [x] T010 Delete `debt.md` (unrequested)
- [x] T011 Own the work unit on issue dzackgarza/usage-limits#20 per AGENTS.md planning migration (missing)

### Unit 2: T012,T013,T014

Paths: specs/001-claude-console-credits/tasks.md

Prerequisites: U1 and the existing Claude Console AGS consumer. The usage-limits commit carries this task record; the AGS source and proofs are delivered in the consumer checkout.

- [x] T012 [F01] Exercise the real AGS provider icon and popover with the Claude Console JSON contract for positive, zero and overdrawn balances. Add `src/lib/__tests__/claude-console-usage-harness.tsx` and `claude-console-usage.test.ts`, preserving the actual currency signs and amounts through the rendered widgets. Collect and inspect the rendered snapshots and screenshots under the run's artifact directory.
- [x] T013 [F02] Through the same real consumer boundary, render a mixed collection with a failed Claude Console snapshot and a successful other provider. Assert the original error remains visible and the other provider's results remain unchanged. Do not substitute a fabricated balance or an isolated helper check.
- [x] T014 [F03] Replace the `metadata.balance as number` escape with a typed Zod contract at the collection boundary and numeric validation at display. Keep the existing dynamic provider model and visible-fetch-error behavior; do not add a provider-specific layout or a second balance implementation.

Acceptance for Unit 2: from `/home/dzack/gitclones/dotfiles`, `just test-file src/lib/__tests__/claude-console-usage.test.ts` runs the positive, zero, overdrawn and mixed-error cases with no failures within 60 seconds and retains its native output. The positive, zero and overdrawn label texts are exactly `$144.57`, `$0.00` and `-$3.04`. The error snapshot exposes its original error, and the other provider's rendered usage remains. The PNGs and structural snapshots are opened and inspected, and `control-center.tsx` contains no `metadata.balance` type assertion.

Repair contract for native run 8ce4ea90: the mixed-error red proof shows that an error snapshot has no balance while the unavailable icon branch nevertheless formats it. Restore the existing generic error path by skipping balance presentation for a provider with errors. Preserve the accepted design in `.specify/workflows/runs/8ce4ea90/product-design.md`, the unchanged mixed-error regression, the exact successful balance labels, and the original collection failure. Rerun that same regression after the guard to prove that both the original error and the other provider's usage render. Do not add error metadata, a fallback balance, a provider-specific layout, or any specification change.

Repair contract for native run 7fdcb2a5: keep the shared balance reader and typed collection boundary. Present a signed monetary observation in a successful popover even when there are no quota rows, without inventing a percentage. Keep rich grant detail with actual expiry text and no reset presentation for credits. Derive icon availability text from the reported availability rather than the presence of rows, while preserving detailed positive-balance rows and the original error with the other provider's usage. Acceptance is the unchanged `claude-console-usage.test.ts` regression, already red at `run-c74y_3bw`, followed by 4/4 passing and an inspection of all eight structured snapshots and textures. No specification change, metadata fabrication, second balance calculation, provider-specific layout or recovery path is authorized.

### Unit 3: T015

Paths: tests/test_claude_console.py, specs/001-claude-console-credits/tasks.md

Prerequisites: Unit 2. This applies audit-4 F01 to the retained FR-013 acceptance.

- [x] T015 [US1] In `tests/test_claude_console.py::test_overdrawn_balance_has_no_grant_denominator`, preserve `rows == []` and replace the balance-only metadata assertion with exact equality to `organization_uuid` `00000000-0000-4000-8000-000000000001`, `organization_name` `Console Org`, `currency` `USD`, `balance` `-3.04` and `grants` `[]`. Change no production code, fixture or percentage behavior.

Acceptance for Unit 3: `just test-file tests/test_claude_console.py test_overdrawn_balance_has_no_grant_denominator` passes the exact metadata and no-grant assertions through the captured overdrawn response. `just check-file tests/test_claude_console.py` passes. Existing metadata already supplies these observations; do not manufacture a red failure or add fallback data.

### Unit 4: T016

Paths: specs/001-claude-console-credits/debt.md, specs/001-claude-console-credits/tasks.md

- [x] T016 Record audit-4 F02 as one row in `specs/001-claude-console-credits/debt.md`, retaining the historical workflow departure of `c5aa5cb` and its lack of a substantive implementation or acceptance correction. Do not add a new tracker, change the governance artifacts or claim the debt is closed.

Acceptance for Unit 4: the owning feature directory has exactly one debt row for this finding, its source and nonholding disposition. Verify the documentation diff and `git diff --check`; no behavioral test, plan change or independent review of this record alone is required.

### Unit 5: T017

Paths: tests/test_kiro.py, specs/001-claude-console-credits/tasks.md

- [x] T017 Apply audit-5 F03. In `tests/test_kiro.py`, pass the unchanged `fixtures/kiro-usage.json` capture through `to_rows` and assert exactly `Kiro (Credit)`, 100%, the real `nextDateReset` and exhaustion. Retain the separate trial-denominator proof. Replace shape-only live assertions with exact ordinary-credit measurement and reset comparisons for applicable reported nonzero limits. Keep optional unreported meters out of required observations; do not edit the fixture or provider.

Acceptance for Unit 5: `just test-file tests/test_kiro.py` passes the complete captured ordinary-credit proof, existing active-trial proof and live source-derived measurement comparison. `just check-file tests/test_kiro.py` passes. No new quota, fixture, denominator or availability state is fabricated.

### Unit 6: T018

Paths: tests/test_trae.py, tests/fixtures/trae-usage-intl.json, specs/001-claude-console-credits/tasks.md

- [x] T018 Apply audit-5 F02. Restore the byte-exact authenticated Trae quota capture from `e788866b1c82c66c38b8e368eafd34f9a955e6cb:tests/fixtures/trae-usage-intl.json`. Use its unchanged real fields to assert `Trae Basic (30d)`, 1% (0.00059 of 1, with positive partial usage preserved), reset `2026-11-01T00:00:00Z` (the actual `end_time` plus one), and no bonus rows with measured zero bonus limit. Replace the constructed normalization response and weak live case with this verified parser proof. Preserve the actual HTTP 401 attempt as authentication evidence only, not a successful current measurement. Fetch and authentication code is unchanged, so captured-response proof is the applicable required boundary. Do not fabricate enabled bonus or substitute arbitrary reset or count values.

Acceptance for Unit 6: `just test-file tests/test_trae.py` passes the verified real capture and remaining owned routing failures and region checks. `just check-file tests/test_trae.py` passes. The archived real response and all meter values remain unchanged. The failed live request is retained but not represented as successful fresh quota evidence; no provider production edit occurs without a meaningful red regression.

### Unit 7: T019

Paths: tests/test_cursor.py, tests/fixtures/cursor-usage-summary.json, specs/001-claude-console-credits/tasks.md

- [x] T019 Apply audit-5 F01. Use the verified live-Ultra `SAMPLE` published at `akitaonrails/ai-usagebar` `39689bf553a02e5c01f06d0d0bdd2f41d6447198`, `src/cursor/types.rs`, as a real current usage-summary capture. Assert exact rows for plan usage 40000/40000 at 100%, reset `2026-08-04T00:35:51Z`, and enabled on-demand usage 1785/35000 at 5% with no reset. Replace shape-only local live assertions that cannot currently obtain credentials and replace or clearly distinguish the unverified constructed on-demand case. Preserve the real capture and applicable fields; do not invent missing credentials, a disabled meter or different measurements. The local `state.vscdb` missing-database attempt is setup evidence only, not a successful live observation.

Acceptance for Unit 7: `just test-file tests/test_cursor.py` passes the published real-response normalization and remaining owned checks. `just check-file tests/test_cursor.py` passes. Do not represent the public verified capture as a new local service request or require unavailable optional observations.

### Unit 8: T020 — reproduce unsupported availability

Paths: specs/001-claude-console-credits/tasks.md

- [x] T020 Apply audit-6 F02 as a red regression in the real AGS widgets. Mixed-provider evidence keeps its real Gemini quota but omits unsupported availability. A successful history-only snapshot with no quota rows and no availability entry must report `Availability unknown`, not infer availability from quota or successful collection. Preserve all positive, zero, overdrawn and original HTTP 403 observations. Inspect the actual unknown and mixed tooltips plus native icon state from the production widgets.

Acceptance for Unit 8: the unchanged GTK fixture path fails the intended unknown-availability assertions before any production fix. From `/home/dzack/gitclones/dotfiles`, `just test-file src/lib/__tests__/claude-console-usage.test.ts` retains the red result and the actual tooltips, sections, state and textures. Commit this proof before changing the consumer.

### Unit 9: T021 — show unknown availability without fabricating access

Paths: specs/001-claude-console-credits/tasks.md

- [x] T021 In the consumer's shared availability reader, distinguish `status: ok`, measured quota and explicitly reported availability. With no availability entries, use the `unknown` label and the native unknown dot; do not infer availability from quota exhaustion or an empty row list. Preserve rate-limited/error handling, measured sublabel balances and resets, and the actual reported availability of Console. Show `Availability unknown` for the new cases, without denying monetary observations or inventing percentages, balances or reset dates.

Acceptance for Unit 9: the same focused GTK regression passes all five cases. Open and inspect all ten final PNG textures and all ten structural records from the run's artifacts. The mixed provider keeps Gemini usage and the original HTTP 403 message, and the positive, zero and overdrawn states remain correct. `just check-file src/windows/control-center.tsx` and the two changed test files passes within the selected-file recipe. No production source other than `control-center.tsx` changes in dotfiles.
