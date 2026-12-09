# Tasks: Antigravity AI credit balance

**Input**: [spec.md](spec.md), [plan.md](plan.md)

## Unit U1: usage-limits credit balance (one commit in usage-limits)

Prerequisites: none. The tasks are coupled: the model, the hook, the provider, the CLI line and their tests land together.

- [x] T001 Commit the captured response `tests/fixtures/antigravity-load-code-assist.json` (2026-12-09, account email redacted). It has `paidTier.availableCredits` = `[{"creditType": "GOOGLE_ONE_AI", "minimumCreditAmountForUsage": "50"}]`.
- [x] T002 [US3] In `tests/test_antigravity.py`, build every raw value through `antigravity_raw(load_fixture, summary_fixture)`. In `tests/test_agy_secret.py` and `tests/test_antigravity_optional_reset.py`, do the same where they build raw values. The existing rows and availability assertions do not change (SC-003). Then add:
  - US1/1: the captured response gives `CreditBalance(label="AI credits", amount=0, minimum_for_use=50)`.
  - The response with `"creditAmount": "1000"` gives amount 1000.
  - US3/2: `paidTier` removed raises `KeyError`.
  - US3/3: no `GOOGLE_ONE_AI` entry raises `ValueError`.
  - Missing `minimumCreditAmountForUsage` raises `KeyError`.
  - An entry with an unknown key (the balance renamed) raises `ValueError`.
- [x] T003 [US2] Test that `render_provider_snapshot` prints `AI credits: 0 left (50 needed to use)` after the table and before `Saved resets:` for a snapshot with both fields (FR-007). The test lives in `tests/test_rendering.py`.
- [x] T004 Implement:
  - FR-001: `CreditBalance` and `credit_balance_text` in `contracts.py`, and the `credit_balance` field;
  - FR-002: the base hook in `base.py`, and the `collect_snapshot` pass-through;
  - FR-003 and FR-004: `PaidTier`, `AvailableCredit`, `antigravity_raw`, `fetch_raw` and `credit_balance` in `providers/antigravity.py`;
  - FR-007: the CLI line in `rendering.py`.

  Remove the code comments in each changed file.

Acceptance for U1:

- `just test-file` passes for `tests/test_antigravity.py`, `tests/test_agy_secret.py`, `tests/test_antigravity_optional_reset.py` and `tests/test_rendering.py`.
- The commit hooks pass.
- `usage-limits --json -p antigravity` gives a `credit_balance` equal to the live `loadCodeAssist` values (SC-001).

## Unit U2: AGS control panel display (dotfiles, delivered by gitwatch)

Prerequisites: U1. The panel reads the `credit_balance` that U1 emits.

- [x] T005 Add `icons/hicolor/scalable/status/ai-credits-symbolic.svg` (FR-013).
- [x] T006 In `services/claude-usage-fetcher.ts`, add the `CreditBalance` interface, the `credit_balance` field, `creditBalanceText` and `creditBalanceLow` (FR-008). Add `credit_balance: null` in `src/lib/usage-status.ts`.
- [x] T007 Write `src/lib/__tests__/credit-balance-harness.tsx` and `src/lib/__tests__/credit-balance.test.ts` (FR-015). They assert US1 scenarios 2-7 and US2 scenario 2 through the real widgets, including the `has_icon` check, the rendered label colours and the tooltip read from the rendered button.
- [x] T008 Implement:
  - FR-009: the popover label in `widget/ClaudeUsagePopover.tsx`;
  - FR-010: the styles in `style/_claude-usage-popover.scss`;
  - FR-011 and FR-012: the tooltip line and the icon credit box in `src/windows/control-center.tsx`, with `ProviderIcon` exported for the harness.

  Remove the code comments in each changed file.

Acceptance for U2:

- `just test-file src/lib/__tests__/credit-balance.test.ts` passes in `control-panel`.
- The existing `antigravity-usage.test.ts` and `usage-refresh-spinner.test.ts` still pass.
- gitwatch has pushed the changes.
- After a restart, the owner's panel shows the glyph and amount on the Antigravity icon (SC-002).

## Phase 3: Convergence

Unit U3, one commit, from contribution audit 1. The dotfiles part is delivered by gitwatch.

- [x] T009 Delete the CLI credits line: the `rendering.py` change, `credit_balance_text`, the rendering test, US2 scenario 1 and FR-007, because the request names AGS as the surface (unrequested).
- [x] T010 Delete the `label` field of `CreditBalance` in `contracts.py`, the provider, the tests, `claude-usage-fetcher.ts`, the harness and the spec. The TS formatter writes "AI credits" (unrequested, KISS).
- [x] T011 In the live test, assert the amount only when the service reports `creditAmount` (test-guidelines, independent oracle).
- [x] T012 In `credit-balance.test.ts`, delete the layout assertions (sibling count, index, orientation, pixel size) and the layout wording in FR-012 and US1 scenario 2 (AGENTS.md "Private trivia").
- [x] T013 Delete the repeated Breeze source sentence in FR-013 (anti-slop).
- [x] T014 Keep live evidence in the run directory: the SC-001 live test log and a screenshot of the live popover credits line for SC-002 (partial).

Acceptance for U3: `just test-file` passes for `tests/test_antigravity.py` in usage-limits and for `src/lib/__tests__/credit-balance.test.ts` in control-panel; the commit hooks pass; gitwatch has pushed.
