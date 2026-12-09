# Feature Specification: Antigravity AI credit balance

**Feature Branch**: none (work on `main`)

**Created**: 2026-12-09

**Status**: Draft

**Owning issue**: dzackgarza/usage-limits#21

**Input**: Owner request to show the Antigravity (agy) AI credits left in the AGS usage popover, beside the agy quotas.

## Context and design rationale

The owner uses agy on a Google AI Pro plan. When a 5-hour or weekly quota pool is exhausted, agy can pay for requests with Google One AI credits. The agy quota text itself says so: "If on a supported paid plan, you can use AI credits in the interim". Before choosing to keep working in agy, to switch model family, to wait or to buy credits, the owner opens the AGS usage popover. The waybar module `custom/claude-usage` runs `ags toggle claude-usage` on click. The popover's Antigravity section shows the quota bars but not the credit balance.

Source of the balance: the `POST {cloudcode}/v1internal:loadCodeAssist` response, which the antigravity provider already requests for its project id. The field is `paidTier.availableCredits`, the entry whose `creditType` is `GOOGLE_ONE_AI`:

- `creditAmount` is the balance. The agy binary (`~/.local/bin/agy`, 2026-12-09) declares it as `protobuf:"varint,2,opt,name=credit_amount,json=creditAmount,proto3" json:"credit_amount,omitempty"`. A zero balance is therefore absent from the JSON. n2ns/antigravity-panel `docs/DEBUGGING.md` §3 states the same.
- `minimumCreditAmountForUsage` is the smallest balance that agy can spend. It is a decimal string, for example `"50"`.

Captured on 2026-12-09: `paidTier.id` `g1-pro-tier`, `availableCredits` `[{"creditType": "GOOGLE_ONE_AI", "minimumCreditAmountForUsage": "50"}]`, no `creditAmount`. The balance is 0.

Prior art, followed by this specification:

- crsxmilitaru/ag-usage, `src/panel/cards.ts` `buildTopRow` and `src/api.ts` lines 908-912 (default branch, read 2026-12-09):
  - It shows an "Extra Credits" card with the amount.
  - The card is coloured `credits-low` when `creditAmount <= minimumCreditAmountForUsage`, else `credits-ok`.
  - It has no bar and no percent.
  - A missing amount reads as 0.
- n2ns/antigravity-panel, `src/view/status-bar.ts` lines 188-197 (read 2026-12-09): shows the Google One AI credit as a plain number.
- router-for-me/CLIProxyAPI, `internal/runtime/executor/antigravity_executor_credits.go` lines 2647-2671: reads the same entry, and treats credits as usable when the amount reaches the minimum.

Rejected alternatives:

- A usage row with a 0 %/100 % bar. The response has no total, so a percent would be invented (design review 1).
- A separate provider. It would repeat the token refresh and the request, and show the credits away from the quotas they back.
- A card that only the Antigravity section has. The AGS rules forbid hardcoded provider layouts.

The selected design follows the existing `saved_resets` pattern. A typed, generic snapshot field is shown as one text line under a provider's rows, in the popover, the control-center tooltip and the CLI table.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See the AI credits left in the AGS usage popover (Priority: P1)

The owner clicks the waybar usage module, and the AGS usage popover opens. Under the Antigravity quota bars there is one text line: "AI credits: 0 left (50 needed to use)", in the low colour. After a refresh with a balance of 1000, the line reads "AI credits: 1000 left (50 needed to use)", in the ok colour.

**Why this priority**: It is the whole request.

**Independent Test**: Pass the captured `loadCodeAssist` response through the provider, and assert the snapshot's `credit_balance`. Then render the popover with a snapshot that has a `credit_balance`, and read the line's text and CSS class from the real widget tree.

**Acceptance Scenarios**:

1. **Given** the captured 2026-12-09 `loadCodeAssist` response, **When** the provider builds its credit balance, **Then** it is `{"label": "AI credits", "amount": 0, "minimum_for_use": 50}`.
2. **Given** an antigravity snapshot whose `credit_balance` is `{"label": "AI credits", "amount": 0, "minimum_for_use": 50}`, **When** the popover renders it, **Then** the Antigravity section has a label "AI credits: 0 left (50 needed to use)" with the CSS classes `popover-resets-text` and `popover-credits-low`. The label is placed after the quota rows and before the saved-resets line, if there is one.
3. **Given** the same snapshot with `amount` 1000, **When** the popover renders it, **Then** the label reads "AI credits: 1000 left (50 needed to use)" and has the class `popover-credits-ok` and not `popover-credits-low`.
4. **Given** a snapshot whose `credit_balance` is null, **When** the popover renders it, **Then** the section has no credits label.

### User Story 2 - The same line in the tooltip and the CLI (Priority: P2)

When the owner hovers over a provider in the control center, or runs `usage-limits`, the same text appears under that provider's rows.

**Why this priority**: The tooltip and the table already show the saved-resets line in the same way. If they left out the credits line, the three views would differ.

**Independent Test**: Render the CLI table for a snapshot with a `credit_balance` and read the console output. Build the control-center tooltip text for a snapshot with a `credit_balance`.

**Acceptance Scenarios**:

1. **Given** a snapshot with `credit_balance` `{"label": "AI credits", "amount": 0, "minimum_for_use": 50}`, **When** `render_provider_snapshot` prints it, **Then** the output has the line `AI credits: 0 left (50 needed to use)` after the table and before the saved-resets line.
2. **Given** the same snapshot, **When** the control-center tooltip text is built, **Then** it has the line `AI credits: 0 left (50 needed to use)` after the row lines and before the saved-resets line.

### User Story 3 - Quotas unchanged and failures visible (Priority: P2)

The quota rows, availability and notifications of the antigravity provider are the same as before.

**Independent Test**:

- Convert the captured quota summaries with the provider, as the existing tests do.
- Remove a required field from the captured `loadCodeAssist` response.

**Acceptance Scenarios**:

1. **Given** the existing captured quota-summary fixtures, **When** they are converted, **Then** the rows and availability equal the existing expected values.
2. **Given** the captured `loadCodeAssist` response with `paidTier` removed, **When** the credit balance is built, **Then** it raises `KeyError`.
3. **Given** the captured response with no `GOOGLE_ONE_AI` entry in `availableCredits`, **When** the credit balance is built, **Then** it raises `ValueError`.

### Edge Cases

- **`creditAmount` absent**: the balance is 0. The protocol omits a zero value (see Context). This is the observed case.
- **`creditAmount` present**: it is a decimal string, for example `"1000"`. It is read as an integer.
- **`paidTier`, `availableCredits` or `minimumCreditAmountForUsage` missing**: `KeyError`. The Antigravity snapshot then has status `error`, and the popover shows the error in place of the section, as for any other provider error.
- **More than one `GOOGLE_ONE_AI` entry**: not observed. Selection requires exactly one entry and raises `ValueError` otherwise.
- **The secret-pool subclass (`agy-secret`)**: it is inactive and shares the fetch path. It gets the same `credit_balance`, because it inherits the hook.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `usage_limits.contracts` MUST define a model `CreditBalance` with the fields `label: str`, `amount: int` and `minimum_for_use: int`. `ProviderSnapshot` MUST have a field `credit_balance: CreditBalance | None = None`, placed after `saved_resets`. `AvailabilitySnapshot` is not changed.
- **FR-002**: `UsageProvider` MUST have a method `credit_balance(self, raw) -> CreditBalance | None` that returns None. `collect_snapshot` MUST set `credit_balance` from it on an `ok` snapshot.
- **FR-003**: `AntigravityRaw` MUST carry the `loadCodeAssist` response's `paidTier` under the key `paid_tier`, beside `groups`. `fetch_raw` MUST take it from the `loadCodeAssist` response it already requests, so that no new request is made.
- **FR-004**: The antigravity provider's `credit_balance` MUST return `CreditBalance(label="AI credits", amount=A, minimum_for_use=M)` for the single entry of `paid_tier["availableCredits"]` whose `creditType` is `GOOGLE_ONE_AI`:
  - `A` is `int(creditAmount)` when the key is present, and 0 when it is absent.
  - `M` is `int(minimumCreditAmountForUsage)`.
  - A missing `paidTier`, `availableCredits` or `minimumCreditAmountForUsage` MUST raise `KeyError`.
  - Not exactly one `GOOGLE_ONE_AI` entry MUST raise `ValueError`.
- **FR-005**: The antigravity rows, the availability and the notifications MUST NOT change.
- **FR-006**: The credit text MUST be `{label}: {amount} left ({minimum_for_use} needed to use)`.
- **FR-007**: The CLI table rendering MUST print the credit text on its own line, after the provider's table and before the saved-resets line, when `credit_balance` is not null.
- **FR-008**: The AGS service type `ProviderSnapshot` (`services/claude-usage-fetcher.ts`) MUST have `credit_balance: CreditBalance | null`. It MUST export `creditBalanceText(balance)`, which returns the FR-006 text.
- **FR-009**: The popover (`widget/ClaudeUsagePopover.tsx`) MUST render a non-null `credit_balance` in the provider's non-error section:
  - It is one `label` with `xalign` 0, after the quota rows and before the saved-resets box.
  - The label is the FR-006 text.
  - Its CSS classes are `popover-resets-text` and either `popover-credits-low` (when `amount <= minimum_for_use`) or `popover-credits-ok`.
  - It has no progress bar, no percent and no reset text.
- **FR-010**: The style (`style/_claude-usage-popover.scss`) MUST colour `.popover-credits-low` with `rgb(239, 68, 68)` and `.popover-credits-ok` with `rgb(34, 197, 94)`. These are the popover's existing red and green. Both classes MUST have full opacity.
- **FR-011**: The control-center tooltip text (`src/windows/control-center.tsx`) MUST add the FR-006 text after the row lines and before the saved-resets line, when `credit_balance` is not null.
- **FR-012**: The usage-limits tests MUST pass a captured real `loadCodeAssist` response (redacted of the account email) through the provider and assert the exact `CreditBalance`. They MUST assert the FR-004 failures by exception type, and the FR-007 line through `render_provider_snapshot`.
- **FR-013**: The AGS tests MUST render the popover through the real widget path, with snapshots that have a `credit_balance`, and assert the label text and CSS classes of scenarios US1/2 to US1/4. A further test MUST assert the tooltip text of US2/2.

### Key Entities

- **CreditBalance**: a balance of credits that a provider can spend. It has a display label, an integer amount and the minimum amount for use.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With the owner's live account, `usage-limits --json -p antigravity` gives `credit_balance` equal to the balance and minimum in the live `loadCodeAssist` response.
- **SC-002**: The running AGS popover shows the credits line in the Antigravity section after `ags` reloads the control panel.
- **SC-003**: All existing antigravity tests pass unchanged.

## Assumptions

- The owner has one Antigravity account, on a paid tier with a `paidTier` object. A free-tier account without `paidTier` makes the provider raise. This is acceptable under the fail-loud rule, because no such account is configured.
- The AGS control panel loads its source at start (`ags run`). The owner's running instance shows the change after it is restarted.
