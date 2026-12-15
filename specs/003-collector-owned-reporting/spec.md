# Feature Specification: Collector-owned reporting

**Feature** `003-collector-owned-reporting`
**Created** 2026-12-12
**Input** Approved collection design and [issue 23](https://github.com/dzackgarza/usage-limits/issues/23), which owns the Zen and DeepSeek corrections.

The account owner chooses which account or model to use. A plausible percentage can pass a range check even if its author invented it. Only the collector may choose credentials, acquire evidence, interpret fields and publish findings. A provider extension can select an approved source. This boundary covers discovery and collection under the extension contract. It assumes trusted collector code, user configuration, local state and upstream services. It cannot protect against arbitrary changes to the installed application.

The [Prometheus naming guidance](https://prometheus.io/docs/practices/naming/) distinguishes quantities and units. Apply that distinction to each displayed fact. The [OpenRouter policy counter](../../README.md#openrouter) already demonstrates why a counter need not imply access. The [DeepSeek balance schema](https://api-docs.deepseek.com/api/get-user-balance/) supplies currency amounts and an explicit sufficiency flag. The examples and requirements below fix the interpretation. Local baseline references refer to `df6d1684aed265ae1af03f7b7a41e199941155da`.

## User Scenarios & Testing

### User Story 1 — Trust a provider selection (P1)

**Independent test.** Discover an installed extension through `usage-limits providers list --json`. Select it by name in both collection interfaces. Check the actual source and account on the result.

1. Given a declaration for an approved source, the listing identifies the selection name, the actual source's display name and module, entry-point origin and the source's activation. A selection resolves to the same canonical provider, account, credentials, measurements and cache as a direct request. Repeated aliases for the same source collect it once.
2. Given a package advertising executable code, a fabricated snapshot, raw payload or an unknown source, discovery never imports it. Its declaration fails before collection. A declaration that shadows a built-in or another selection name also fails before collection. A package cannot rename the account, substitute an endpoint, choose fields or publish errors, resets, availability or metadata.
3. With no selection, collect each active source once for each resolved account. Explicit selection includes inactive sources. A dedicated alias uses the first resolved account. Keep the active set from `src/usage_limits/registry.py` and the existing setup commands. Adding a new source requires a reviewed collector binding and proof from its actual response structure.

### User Story 2 — Distinguish missing meters and measured zero (P1)

**Independent test.** Compare a measured zero with a missing required quota field.

1. The dedicated command preserves measured zero and reported reset times. A missing or malformed meter raises the original failure before notification or anchoring.
2. `usage-limits --provider claude --json` returns a collection even for one selection. The same failure gives that account status `error`, original exception type and message, empty rows and empty availability. Other accounts retain their results. Unhandled HTTP 429 gives `rate_limited`. Unknown selections fail before collection.
3. Repeated requests preserve each account's freshness rules. Only a fresh successful acquisition within a positive TTL can be reused. A failed live fetch replaces the entry with its error and the next collection fetches again. Reinterpret cached evidence under the same rules as fresh evidence.

### User Story 3 — Read the actual measurement (P1)

**Independent test.** Compare terminal, JSON and availability projections for the published CNY example, simultaneous USD and CNY balances, accepted and throttled probes, measured quotas and a history estimate.

1. DeepSeek shows CNY 110.00 for that example. For each returned currency show the exact total, granted and topped-up amounts in source order. Preserve these strings in `metadata.balance_infos` and the explicit `metadata.available` flag. Only that flag determines balance sufficiency. Validate the complete source response strictly before any successful snapshot: `is_available` is a JSON Boolean, and a missing, string-valued, numeric or null flag fails. Valid true and false produce the same Boolean in `metadata.available` and projected availability. Missing fields or an empty balance list fail. No quota ceiling or percentage applies.
2. OpenCode Zen identifies the configured model and the observed outcome. Acceptance means available at observation. HTTP 429 means rate limited for that probe. Both produce a successful observation with a model availability entry, no predicted reset and no quota rows. Other failures propagate.
3. ChatGPT Pro displays the estimated grouped-to-raw message range, configured cap and existing coverage assumptions. Only a server block establishes unavailable access and a server reset supplies its time. A history estimate supplies no quota bar or exhaustion claim.
4. Real windows retain identifiers, measured percentages, reset times and model scope. Saved reset inventory remains separate. An unsupported availability claim yields an empty availability list, including for OpenRouter.

## Requirements

- **FR-001** The collector binds every built-in and third-party selection as in story 1. Use the existing `usage_limits.providers` group for declarative selection only. The entry name is the alias. Its value names the approved built-in module and class exactly. Read the value as metadata. This supersedes executable third-party registration in U4 and baseline FR-005. Internal approved readers remain subject to U3 and U5.
- **FR-002** Publish quota rows only for source percentages, complements of remaining fractions, or usage divided by a positive limit for the same quantity, unit, scope and period. Preserve real zero and exhaustion. Rounding must not create either endpoint for partial usage. Reject malformed measurements and absent required windows. A disabled window cannot borrow another window's measurement.
- **FR-003** Apply FR-002 to Antigravity and Agy Secret Pool bucket fractions, Claude and Codex reported windows, Copilot premium remaining percentage, OpenCode Go meters, Cursor plan and enabled on-demand counters, Kiro usage and bonus counters, Freebuff daily spend and active lease time, OpenMath USD windows, OpenRouter daily requests and Trae basic and bonus counters. Derive active lease duration from admission and expiry. Preserve optional window omissions. Zero denominators supply no percentage. An expected quota source without usable measurements fails.
- **FR-004** Preserve Claude Console's signed USD balance, grant amounts, expiry and positive-balance sufficiency from feature 001. Grant shares require actual grants. A total without a grant denominator displays money alone, including the overdrawn −$3.04 example. This supersedes feature 001 FR-005's unconditional exhausted percentage.
- **FR-005** Apply story 3 to the remaining three sources. Distinguish model health, credit sufficiency and server-reported blocks by name and scope. A usage percentage alone never establishes service access. Preserve quota reset notifications for measured windows. An idle anchor must use actual evidence and a fresh acquisition after success. No availability announcement may rely on an unsupported inference. Validate the complete DeepSeek response strictly at the reader boundary before any successful snapshot: `is_available` is a JSON Boolean, missing or wrong-typed fields fail, and valid true and false agree across metadata and projected availability. Preserve every currency balance string.
- **FR-006** Use the existing version 1 collection envelope, snapshot names and account, status, metadata, errors, saved resets, rows and availability. Keep source and account identity in the availability projection. Hosted JSON consumers read the same collection. The repository's hosted acceptance uses captured sources without credentials. No separate hosted application is defined here.
- **FR-007** In the terminal keep the provider heading with non-default account, then monetary amounts, model observation or labelled estimate when applicable, then any measured rows in identifier, bar, percent and reset order. Show saved resets below with the usage URL when applicable. A successful non-quota result shows its facts without an empty usage panel. A failure shows the existing error or rate-limit panel with the source and original message. JSON and terminal must agree. No extra setup, user budget, polling invocation or interactive screen is required.

### Measurement and projection rules

Round to the nearest whole percent with ties to even. Bound positive partial use to 1 through 99. Actual zero maps to zero and usage at or beyond a positive limit maps to 100. A zero limit disables that counter. Omit it and retain other valid windows. Fail when none remain. A missing required field or negative limit fails even when another window is usable.

| Source | Required measurements and allowed omissions |
| --- | --- |
| Antigravity and Agy Secret Pool | At least one enabled bucket. Use each enabled bucket's own fraction. Reset and disabled buckets may be absent. |
| Claude | At least one limit or spend window. Individual scoped windows and a null spend window may be absent. |
| Codex | Primary window. Secondary and additional limits may be absent. Each reported additional limit requires its primary. |
| Copilot and OpenRouter | Premium remaining percentage and daily free-request counter respectively. |
| OpenCode Go | At least one recognized meter. The other periods may be absent. Each recognized meter requires a percentage. |
| Cursor | Plan counters. Include enabled on-demand counters when reported. |
| Kiro | Credit breakdown. Include a reported unexpired trial. |
| Freebuff | Daily counter. Active leases also require admission, expiry and remaining time. |
| OpenMath | At least one measured USD window. Individual periods may be absent. |
| Trae | At least one enabled basic or bonus counter. Label the two separately. |

Availability names are `DeepSeek balance` (source sufficiency), `Claude Console` (positive credit), the configured Zen model (accepted probe), and `ChatGPT Pro` (server block only). For a block use false with the reported reset. Without a block ChatGPT Pro returns an empty list. For the other three use the stated Boolean and a null availability time. Quota counters alone return an empty list.

## Key Entities

A source is a collector-approved upstream contract. A selection is a name for that source. An observation belongs to the canonical source and account at acquisition time. A quota window identifies a measured allowance and its scope. A balance records money by currency. A probe records the named model's response. An estimate retains its assumptions.

## Success Criteria

- **SC-001** An extension cannot publish even a plausible fictional 30 percent through any selection or consumer in story 1.
- **SC-002** Dedicated and aggregate commands distinguish zero from absence. Failed collection cannot display cached success or affect another account.
- **SC-003** Each registered source has captured or verified boundary evidence for its facts and failures. Terminal and structured reports agree on values, scope, and unsupported claims. Hosted checks require no personal credentials. Changed live acquisition or authentication requires proof with the configured service.
