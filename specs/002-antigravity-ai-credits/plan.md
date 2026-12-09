# Implementation Plan: Antigravity AI credit balance

**Branch**: `main` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-antigravity-ai-credits/spec.md`

## Summary

The work adds a generic `credit_balance` snapshot field. It has three parts:

- **usage-limits:**
  - a `CreditBalance` model and a base hook;
  - the antigravity provider fills the field from the `paidTier` of the `loadCodeAssist` response it already requests;
  - the CLI table prints one line.
- **AGS control panel** (dotfiles):
  - the Antigravity icon gets a bundled credit-card glyph and the amount;
  - the tooltip and the popover section get the credit text.

## Technical Context

**Language/Version**:

- usage-limits: Python 3.12+.
- AGS control panel: TypeScript on GJS/GTK4 (AGS, Astal).

**Primary Dependencies**: `pydantic` and `requests` (existing); AGS `ags/gtk4` (existing).

**Storage**: none new.

**Testing**:

- usage-limits: pytest, run with `just test-file tests/test_antigravity.py`.
- AGS: vitest with `ags run` harnesses, run with `just test-file FILE` in `control-panel`.

**Target Platform**: Linux, Wayland, AGS 3 / GTK4.

**Project Type**: CLI and library (usage-limits); desktop widget (AGS).

**Performance Goals**: Not stated by the request

**Constraints**: Not stated by the request

**Scale/Scope**: Not stated by the request

## Constitution Check

The usage-limits constitution defers to AGENTS.md, CONTRIBUTING.md and README.md. The dotfiles constitution defers to its CONTRIBUTING.md and README.md, and to the AGS control-panel AGENTS.md.

| Rule | Plan |
| --- | --- |
| TypedDicts at every boundary; `cast()` only at `resp.json()` | `PaidTier` and `AvailableCredit` TypedDicts; `AntigravityRaw` gains `paid_tier: PaidTier` |
| No `.get` defaults, no existence checks | Hard indexing everywhere except one place: spec FR-004 reads `creditAmount` with `"creditAmount" in entry`. This departs from the literal AGENTS.md rule "Do not check existence before access", because proto3 `omitempty` encodes 0 as an absent key. The key-set check makes a renamed field raise. The owner decision on the rule is recorded on issue #21 |
| No try/except, fail loudly | No exception is caught. A missing key raises `KeyError`, and a wrong entry count raises `ValueError` |
| Provider test with a captured real response and failure modes by exception type; no mocks | `tests/fixtures/antigravity-load-code-assist.json`, captured 2026-12-09 with the email redacted; new cases in `tests/test_antigravity.py` |
| No code comments in changed files | Changed Python and TS files carry no comments. The SVG attribution is an XML comment in an asset (spec FR-013), not code |
| AGS: no hardcoded provider layouts; data-driven over `usage-limits --json` | The display depends only on `credit_balance`, with no provider name in the code |
| AGS GUI tests through the real widget path in an isolated instance | A new harness, `credit-balance-harness.tsx`, and a test, `credit-balance.test.ts`, following `usage-refresh-spinner-harness.tsx` |

Result: pass.

Frontier Simplify (before_plan hook, `~/ai/spec-kit/extensions/frontier-simplify`): the plan has one user-visible milestone per repository and no separate scaffolding, gates or trackers. Every supporting change (the model, the hook, the types and the glyph) lands with its first use.

## Research (decisions)

- **Raw shape.** `AntigravityRaw` becomes `{groups, paid_tier}`. The module function `antigravity_raw(load_response, summary)` returns `{"groups": summary["groups"], "paid_tier": load_response["paidTier"]}`. `fetch_raw` calls it. Existing tests build raw data from quota-summary fixtures, so they pass through `antigravity_raw` together with the captured `loadCodeAssist` fixture. Only their raw construction changes (spec SC-003).
- **Hook placement.**
  - `UsageProvider.credit_balance(self, raw: ProviderRaw) -> CreditBalance | None` returns None, beside `saved_resets` in `base.py`.
  - `collect_snapshot` passes `credit_balance=self.credit_balance(raw)`.
  - The cached-snapshot path builds snapshots through the same `collect_snapshot`, so it needs no change.
- **Key-set check.** `if not set(entry) <= {"creditType", "creditAmount", "minimumCreditAmountForUsage"}: raise ValueError(...)`, before the amount is read (spec FR-004).
- **Entry selection.** `entries = [c for c in paid_tier["availableCredits"] if c["creditType"] == "GOOGLE_ONE_AI"]`, then `if len(entries) != 1: raise ValueError(...)`. A one-element unpack would also fail, but it raises a `ValueError` with an unpacking message. The explicit check names the cause.
- **CLI line.** In `rendering.render_provider_snapshot`, after `UsageTable(...).render`, print `credit_balance_text(snapshot.credit_balance)` when it is not None. The saved-resets block follows. The text function lives in `contracts.py`, next to the model.
- **AGS types.** `claude-usage-fetcher.ts` gains the `CreditBalance` interface, the `credit_balance` field, `creditBalanceText` and `creditBalanceLow`.
- **Popover.** In the non-error branch, after the `provider.rows.map(...)` block and before the `saved_resets` box, add a `label` when `provider.credit_balance` is not null. Its class is `popover-resets-text popover-credits-low` or `popover-resets-text popover-credits-ok`.
- **Icon.** In `ProviderIcon`, after the `subLabel` label, add a horizontal `box` with class `provider-credits`, spacing 2 and `halign` center, when `provider.credit_balance` is not null. It holds an `image` (`iconName` `ai-credits-symbolic`, `pixelSize` 8) and a `label` with class `provider-reset-time`.
- **Other snapshot builders.** `src/lib/usage-status.ts` `usageFetchFailure` builds a `ProviderSnapshot` by hand, so it gains `credit_balance: null`.
- **Icon box position.** The credit box is the last child of the inner vertical box, the one that holds the dot and the sub-label (`spacing={4}`). It is not placed in the outer box.
- **Comments.** Each changed file loses all its code comments. This applies to the TS/TSX files `claude-usage-fetcher.ts`, `usage-status.ts`, `control-center.tsx` and `ClaudeUsagePopover.tsx`, and to the Python files.
- **Styles.**
  - `style/_claude-usage-popover.scss` gains `.popover-credits-low { color: rgb(239, 68, 68); opacity: 1; }` and `.popover-credits-ok { color: rgb(34, 197, 94); opacity: 1; }`.
  - The icon uses the existing `provider-reset-time` class and needs no new style.
- **Glyph.** `icons/hicolor/scalable/status/ai-credits-symbolic.svg` is the Breeze 22 px path with `fill="currentColor"`, with an XML comment naming "KDE Breeze icons, view-financial-account-credit-card, LGPL-3.0".
- **AGS test feed.** The control-center service has no setter for its polled usage data (`src/services/control-center.ts:1082`, `createPolledState`). The harness therefore does not use the service. Instead, `control-center.tsx` exports `ProviderIcon`, and the harness reads the tooltip from the rendered button. The harness:
  - renders `ProviderIcon` and `ClaudeUsagePopover` with fixed spec snapshots, passing a `createState` accessor for `claudeUsageData`;
  - starts the app with a unique instance name;
  - walks the widget tree and checks `Gtk.IconTheme.get_for_display(...).has_icon("ai-credits-symbolic")`;
  - prints one JSON line, which `credit-balance.test.ts` asserts.

## Data model

- `CreditBalance` (pydantic, frozen): `label: str`, `amount: int`, `minimum_for_use: int`.
- `AvailableCredit` (TypedDict): `creditType: str`, `minimumCreditAmountForUsage: str`, `creditAmount: NotRequired[str]`.
- `PaidTier` (TypedDict): `availableCredits: list[AvailableCredit]`. No other key is read.
- `LoadCodeAssistResponse` gains `paidTier: PaidTier`.
- `AntigravityRaw`: `groups: list[QuotaGroup]`, `paid_tier: PaidTier`.

## Delivery

- **usage-limits:** one commit through the native workflow at the task boundary, then pushed.
- **dotfiles:** the AGS changes are saved in the dotfiles checkout. The `gitwatch@-home-dzack-dotfiles` user service commits and pushes them. Delivery is verified with `git -C ~/dotfiles log` and the remote.
- **Live checks:**
  - `usage-limits --json -p antigravity` gives `credit_balance` (spec SC-001);
  - restart the owner's AGS control panel with `ags quit; ags run ~/.config/ags/control-panel` in the session, then inspect it (spec SC-002).
