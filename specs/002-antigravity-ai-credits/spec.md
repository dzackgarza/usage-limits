# Feature Specification: Antigravity AI credit balance

**Feature Branch**: none (work on `main`)

**Created**: 2026-12-09

**Status**: Draft

**Owning issue**: dzackgarza/usage-limits#21

**Input**: Owner request to show the Antigravity (agy) AI credits left on the agy entry in AGS, in addition to what it shows now.

## Context and design rationale

The owner uses agy on a Google AI Pro plan. When a 5-hour or weekly quota pool is exhausted, agy can pay for requests with Google One AI credits. The agy quota text says: "If on a supported paid plan, you can use AI credits in the interim". Before the owner chooses to go on in agy, switch model family, wait or buy credits, they look at the AGS usage views.

### User path (dotfiles `stow/ags/.config/ags/control-panel` at fe5b7432)

1. The waybar module `custom/claude-usage` runs `ags toggle claude-usage` on click. This opens the control-center window, titled "Usage Limits" (`src/windows/control-center.tsx:481`).
2. The window has a row of AI provider icons, `AiProviderIcons` (`control-center.tsx:197-232`). Each icon (`ProviderIcon`, lines 136-195) is a button with:
   - the provider image;
   - an availability dot;
   - an optional 8 px sub-label: the 5-hour reset time, or for DeepSeek its money balance (lines 120-133);
   - a tooltip with every row (`getProviderTooltipText`, lines 76-104).
3. A click on any icon opens the usage popover (lines 374-377, `widget/ClaudeUsagePopover.tsx`). It has one section per provider: one progress bar per row, and the saved-resets line.

The "agy entry" is the Antigravity icon and its popover section. The credits appear in addition to what both show now.

### Source of the balance

The source is the `POST {cloudcode}/v1internal:loadCodeAssist` response, which the antigravity provider already requests for its project id. The field is `paidTier.availableCredits`, the entry whose `creditType` is `GOOGLE_ONE_AI`:

- `creditAmount` is the balance, a decimal string. The agy binary (`~/.local/bin/agy`, 2026-12-09) declares it as `protobuf:"varint,2,opt,name=credit_amount,json=creditAmount,proto3" json:"credit_amount,omitempty"`. A zero balance is therefore absent from the JSON. n2ns/antigravity-panel `docs/DEBUGGING.md` §3 says the same.
- `minimumCreditAmountForUsage` is the smallest balance that agy can spend, a decimal string such as `"50"`.

The response captured on 2026-12-09 had:

- `paidTier.id` `g1-pro-tier`;
- `availableCredits` `[{"creditType": "GOOGLE_ONE_AI", "minimumCreditAmountForUsage": "50"}]`;
- no `creditAmount`, so the balance is 0.

### Prior art, followed by this specification (read 2026-12-09, default branches)

- n2ns/antigravity-panel, `src/view/status-bar.ts` lines 188-197: the glance display is a credit-card glyph and the plain number (`$(credit-card) N`), with no colour of its own. The tooltip row is "Google One AI | N".
- crsxmilitaru/ag-usage, `src/panel/cards.ts` `buildTopRow` and `src/api.ts` lines 908-912:
  - An "Extra Credits" card inside the panel shows the number, coloured low or ok against `minimumCreditAmountForUsage`.
  - It has no bar and no percent.
  - A missing amount reads as 0.
- router-for-me/CLIProxyAPI, `internal/runtime/executor/antigravity_executor_credits.go` lines 874 and 881: credits are usable when the amount is at least the minimum. This specification uses the same rule for its low/ok colour, so the colour agrees with the text "{M} needed to use".
- In this repository, `ProviderSnapshot.saved_resets` is a typed, generic snapshot field. It is shown as one text line in the popover, the tooltip and the CLI table (`src/usage_limits/rendering.py:60-64`). The credit balance follows the same pattern.

### Rejected alternatives (independent design reviews 1-5 in the private run directory)

- **A usage row with a 0 %/100 % bar.** The response has no total, so a percent would be invented.
- **A separate provider.** It would repeat the token refresh and the request, and show the credits away from the quotas they back.
- **A layout that only Antigravity has.** The AGS rules forbid hardcoded provider layouts.
- **A red credit label on the icon.** In the icon row, red means "cannot be used". A zero balance does not block agy while a quota is open.
- **A text abbreviation such as `cr`.** It is a new term; a glyph does the same job.
- **A theme icon** (`view-financial-account-credit-card-symbolic`). The active icon theme (`Everforest`) is not installed, and the name does not resolve. The panel bundles its own glyph instead.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See the AI credits on the agy icon and in its popover section (Priority: P1)

The owner clicks the waybar usage module, and the control-center opens. The Antigravity icon shows its dot and its reset time, as before. Under them is a credit-card glyph and a grey `0`.

Hovering the icon shows the tooltip, whose last line before any saved-resets line is "AI credits: 0 left (50 needed to use)". Clicking the icon opens the popover. Under the Antigravity quota bars is the text "AI credits: 0 left (50 needed to use)" in red.

After a refresh with a balance of 1000:

- the icon shows `1000`;
- the popover line reads "AI credits: 1000 left (50 needed to use)" in green.

**Why this priority**: It is the whole request.

**Independent Test**:

1. Pass the captured `loadCodeAssist` response through the provider and assert the credit balance.
2. Start the control panel in a test instance and feed it snapshots that have a `credit_balance`. Read the icon's credit box, the popover's credit label, their texts and CSS classes, the icon name, and the theme lookup from the real widget tree.

**Acceptance Scenarios**:

1. **Given** the captured 2026-12-09 `loadCodeAssist` response, **When** the provider builds its credit balance, **Then** it is `{"label": "AI credits", "amount": 0, "minimum_for_use": 50}`.
2. **Given** an antigravity snapshot whose `credit_balance` is `{"label": "AI credits", "amount": 0, "minimum_for_use": 50}`, **When** the control-center renders it, **Then** the Antigravity icon has a horizontal box with the CSS class `provider-credits`, placed after the sub-label if there is one, containing:
   - a `Gtk.Image` whose `icon_name` is `ai-credits-symbolic`;
   - a `Gtk.Label` with the text `0` and the class `provider-reset-time`.
3. **Given** the same snapshot with `amount` 1000, **When** the control-center renders it, **Then** the label text is `1000` and its class is `provider-reset-time`.
4. **Given** the control panel's test instance, **When** it has started, **Then** `Gtk.IconTheme.get_for_display(display).has_icon("ai-credits-symbolic")` is true.
5. **Given** the snapshot of scenario 2, **When** the popover renders it, **Then** the Antigravity section has a `Gtk.Label` with:
   - the text "AI credits: 0 left (50 needed to use)";
   - the CSS classes `popover-resets-text` and `popover-credits-low`;
   - a position after the quota rows and before the saved-resets box, if there is one.
6. **Given** a snapshot with `amount` 50 and `minimum_for_use` 50, **When** the popover renders it, **Then** the label has `popover-credits-ok` and not `popover-credits-low`. **And given** `amount` 1000, the label also has `popover-credits-ok`.
7. **Given** a snapshot whose `credit_balance` is null, **When** the control-center and the popover render it, **Then** the icon has no `provider-credits` box and the section has no credits label.

### User Story 2 - The same text in the tooltip and the CLI (Priority: P2)

When the owner hovers over a provider icon, or runs `usage-limits`, the credit text appears under that provider's rows.

**Why this priority**: The tooltip and the table already show the saved-resets line in this way. If they left out the credits line, the views would differ.

**Independent Test**:

- Render the CLI table for a snapshot with a `credit_balance` and read the console output.
- Build the tooltip text for a snapshot with a `credit_balance`.

**Acceptance Scenarios**:

1. **Given** a snapshot with `credit_balance` `{"label": "AI credits", "amount": 0, "minimum_for_use": 50}`, **When** `render_provider_snapshot` prints it, **Then** the output has the line `AI credits: 0 left (50 needed to use)` after the table and before the saved-resets line.
2. **Given** the same snapshot, **When** the tooltip text is built, **Then** it has the line `AI credits: 0 left (50 needed to use)` after the row lines and before the saved-resets line.

### User Story 3 - Quotas unchanged and failures visible (Priority: P2)

The quota rows, availability and notifications of the antigravity provider are the same as before.

**Independent Test**:

- Convert the captured quota summaries, as the existing tests do.
- Remove a required field from the captured `loadCodeAssist` response.

**Acceptance Scenarios**:

1. **Given** the existing captured quota-summary fixtures, **When** they are converted, **Then** the rows and availability equal the existing expected values.
2. **Given** the captured `loadCodeAssist` response with `paidTier` removed, **When** `antigravity_raw(load_response, summary)` builds the raw data, **Then** it raises `KeyError`.
3. **Given** the captured response with no `GOOGLE_ONE_AI` entry in `availableCredits`, **When** the credit balance is built, **Then** it raises `ValueError`.

### Edge Cases

- **`creditAmount` absent**: the balance is 0, because the protocol omits a zero value (see Context). This is the observed case. If the service renames the field, the entry has a key outside the three known keys and the provider raises `ValueError` (FR-004); it never shows a 0 that the response did not encode.
- **`creditAmount` present**: it is a decimal string, for example `"1000"`, and is read as an integer.
- **`paidTier`, `availableCredits` or `minimumCreditAmountForUsage` missing**: `KeyError`. The Antigravity snapshot then has status `error`. The icon shows the error state and the popover shows the error message in place of the section, as for any other provider error.
- **More than one `GOOGLE_ONE_AI` entry**: not observed. Selection requires exactly one entry and raises `ValueError` otherwise.
- **The secret-pool subclass (`agy-secret-pool`)**: it is inactive and shares the fetch path. It inherits the same `credit_balance`.
- **Icon state**: the icon credit box shows in both states that an `ok` snapshot can have (available and unavailable), with the same grey class. Error and rate-limited snapshots carry no `credit_balance` (FR-002).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `usage_limits.contracts` MUST define a frozen model `CreditBalance` with the fields `label: str`, `amount: int` and `minimum_for_use: int`.
  - `ProviderSnapshot` MUST have a field `credit_balance: CreditBalance | None = None`, placed after `saved_resets`.
  - `AvailabilitySnapshot` is not changed.
- **FR-002**: `UsageProvider` MUST have a method `credit_balance(self, raw) -> CreditBalance | None` that returns None. `collect_snapshot` MUST set `credit_balance` from it on an `ok` snapshot.
- **FR-003**: `AntigravityRaw` MUST have the keys `groups` (as now) and `paid_tier` (the `loadCodeAssist` response's `paidTier`).
  - A module function `antigravity_raw(load_response, summary)` MUST build it from the two responses. It indexes `load_response["paidTier"]`, so a missing key raises `KeyError`.
  - `fetch_raw` MUST call it with the `loadCodeAssist` response that it already requests, so no new request is made.
- **FR-004**: The antigravity provider's `credit_balance` MUST return `CreditBalance(label="AI credits", amount=A, minimum_for_use=M)` for the single entry of `paid_tier["availableCredits"]` whose `creditType` is `GOOGLE_ONE_AI`.
  - `A` is `int(creditAmount)` when the key is present, and 0 when it is absent. The credit entry is a TypedDict `AvailableCredit` with `creditType: str`, `minimumCreditAmountForUsage: str` and `creditAmount: NotRequired[str]`. The read is `int(entry["creditAmount"]) if "creditAmount" in entry else 0`.
  - The entry's keys MUST be a subset of `{"creditType", "creditAmount", "minimumCreditAmountForUsage"}`; any other key raises `ValueError`. A renamed balance field therefore fails loudly instead of reading as 0.
  - This read follows usage-limits AGENTS.md "Do not use fallback defaults": that rule bans a default "that could produce data indistinguishable from a real value". Here the absent key is the real value: proto3 JSON with `omitempty` (the agy binary's struct tag, cited in Context) encodes 0 as an absent key, and the key-set check rules out the other cause of absence that the response could show (a renamed field). It does not use the `.get(key, default)` form that the semgrep rule `py-no-dict-get-default` rejects. Every other key in FR-003 and FR-004 is read with hard indexing.
  - `M` is `int(minimumCreditAmountForUsage)`.
  - A missing `availableCredits` or `minimumCreditAmountForUsage` MUST raise `KeyError`.
  - Not exactly one `GOOGLE_ONE_AI` entry MUST raise `ValueError`.
- **FR-005**: The antigravity rows and availability MUST NOT change. The notifications (`notify_always`, `should_notify`) read only the rows, so they do not change either; the row assertions of US3/1 cover them.
- **FR-006**: The credit text MUST be `{label}: {amount} left ({minimum_for_use} needed to use)`.
- **FR-007**: The CLI rendering (`render_provider_snapshot`) MUST print the credit text on its own line, after the provider's table and before the saved-resets line, when `credit_balance` is not null.
- **FR-008**: The AGS service module `services/claude-usage-fetcher.ts` MUST define `interface CreditBalance { label: string; amount: number; minimum_for_use: number }`.
  - `ProviderSnapshot` MUST have `credit_balance: CreditBalance | null`.
  - The module MUST export `creditBalanceText(balance)`, which returns the FR-006 text.
  - The module MUST export `creditBalanceLow(balance)`, which returns `amount < minimum_for_use`.
- **FR-009**: The popover (`widget/ClaudeUsagePopover.tsx`) MUST render a non-null `credit_balance` in the provider's non-error section:
  - one `label` with `xalign` 0, after the quota rows and before the saved-resets box;
  - the FR-006 text;
  - the CSS classes `popover-resets-text` and either `popover-credits-low` (when `creditBalanceLow`) or `popover-credits-ok`;
  - no progress bar, no percent and no reset text.
- **FR-010**: The popover style (`style/_claude-usage-popover.scss`) MUST define `.popover-credits-low { color: rgb(239, 68, 68); opacity: 1; }` and `.popover-credits-ok { color: rgb(34, 197, 94); opacity: 1; }` inside the `window.ClaudeUsagePopover { … }` block, after `.popover-resets-text`, so that they override its colour and opacity. These are the popover's existing red and green.
- **FR-011**: The tooltip text (`getProviderTooltipText` in `src/windows/control-center.tsx`) MUST add the FR-006 text after the row lines and before the saved-resets line, when `credit_balance` is not null.
- **FR-012**: `ProviderIcon` (`src/windows/control-center.tsx`) MUST render a non-null `credit_balance` as a horizontal `box` with the class `provider-credits`, spacing 2 and `halign` center, as the last child of the inner vertical box that holds the dot and the sub-label. The box contains:
  - an `image` with `iconName` `ai-credits-symbolic` and `pixelSize` 8;
  - a `label` with the text `String(amount)` and the class `provider-reset-time`.

  The existing dot, sub-label and tooltip are unchanged.
- **FR-013**: The control panel MUST bundle `icons/hicolor/scalable/status/ai-credits-symbolic.svg`: an SVG with `viewBox="0 0 22 22"` and one `path` with `fill="currentColor"` and this `d`:

  `m4 5c-.553998 0-1 .446002-1 1v2 3 6c0 .553998.446002 1 1 1h14c.553998 0 1-.446002 1-1v-11c0-.553998-.446002-1-1-1h-14m0 1h14v2h-14v-2m0 5h14v6h-14v-6m1 3v1h3v-1h-3m4 0v1h4v-1h-4`

  The path is Breeze `icons/actions/22/view-financial-account-credit-card.svg` (KDE Breeze icons, LGPL-3.0, as installed at `/usr/share/icons/breeze/actions/22/` on 2026-12-09).
  - It is the path of Breeze `actions/22/view-financial-account-credit-card.svg` (KDE Breeze icons, LGPL-3.0), with `viewBox="0 0 22 22"` and `fill="currentColor"`.
  - It keeps an XML comment that names the source and the licence.
- **FR-014**: The usage-limits tests MUST:
  - pass a captured real `loadCodeAssist` response (with the account email redacted) through `antigravity_raw` and the provider, and assert the exact `CreditBalance`;
  - assert the FR-003 and FR-004 failures by exception type;
  - assert the FR-007 line through `render_provider_snapshot`.
- **FR-015**: The AGS tests MUST run the control panel's real widgets in a test instance, with snapshots that have a `credit_balance`. They MUST assert US1 scenarios 2-7 (including the rendered foreground colour of the popover label, read with `Gtk.Widget.get_color()`: `rgb(239, 68, 68)` for low and `rgb(34, 197, 94)` for ok) and US2 scenario 2, reading the tooltip from the rendered `ProviderIcon` button's `tooltipText`.

### Key Entities

- **CreditBalance**: a balance of credits that a provider can spend. It has a display label, an integer amount and the minimum amount for use.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With the owner's live account, `usage-limits --json -p antigravity` gives a `credit_balance` equal to the balance and minimum in the live `loadCodeAssist` response.
- **SC-002**: After the owner's control panel restarts, the Antigravity icon shows the credit glyph and the amount. Its popover section shows the credits line.
- **SC-003**: All existing antigravity tests pass with only their raw construction changed for the new `paid_tier` key.

## Assumptions

- The owner has one Antigravity account (`~/.config/usage-limits/credentials/antigravity/` holds one credential file, and `resolve_accounts` returns one account; checked 2026-12-09). Its `loadCodeAssist` response has a `paidTier` (`g1-pro-tier`). An account without `paidTier` makes the provider raise, under the fail-loud rule.
- The AGS control panel loads its source at start (`ags run`). The owner's running instance shows the change after it restarts.
- The dotfiles repository commits and pushes its own changes (the `gitwatch@-home-dzack-dotfiles` user service), so the AGS part is delivered when its files are saved.
