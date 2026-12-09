# Feature Specification: Claude Console credit balance

**Feature Branch**: none (work on `main`)

**Created**: 2026-12-09

**Status**: Draft

**Input**: Owner request to show the remaining Claude Console prepaid credit balance, matching the platform.claude.com dashboard, in usage-limits.

## Context and design rationale

The owner's Claude plan includes monthly API credit in a separate Claude Console organization. An API key billed to that organization spends the included credit first, then purchased credit. The Claude Console dashboard (https://platform.claude.com/dashboard) shows the remaining credit balance. Before this feature, `usage-limits` showed only the Claude Code subscription limits of the claude.ai organization; no provider showed the Console balance.

Evidence gathered on 2026-12-09:

- The public API cannot read the balance with the owner's Console key: the Admin API endpoints answer HTTP 401 "The Admin API requires an Admin API key or an organization-scoped API key". The Admin API documentation has no balance endpoint.
- The dashboard reads the balance from the Console's own web endpoints with the signed-in browser session. A read with the Chromium session cookies of `platform.claude.com` returns the balance (HTTP 200).
- The Claude Code OAuth token cannot read it either: `GET https://api.anthropic.com/api/oauth/organizations/{uuid}/prepaid/credits` answers HTTP 403 "OAuth token does not meet scope requirement".
- Later the same day the included grant was fully spent. The response then listed no grants, `amount` -304, `balance.credits.amount_minor` 0, while the month-to-date spend endpoint `current_spend` reported 20304 (the credits response is captured as `tests/fixtures/claude-console-prepaid-credits-overdrawn.json`; the spend response is not stored). An overdrawn, grant-less balance is therefore a normal state that the provider must show.

Prior art, followed by this specification: CodexBar's "Claude Platform" provider, `docs/claudeplatform.md` and `docs/providers.md` at https://github.com/steipete/CodexBar/tree/c440f9992fc9076beaba66c5347c120678d5f111. Its rules that this feature adopts, stated here in full:

1. It is a provider separate from the Claude subscription provider; the two share no identity or session data.
2. It uses the browser session of `platform.claude.com`.
3. It lists the session's organizations and takes, in listed order, each organization whose capabilities include `api`. It requests the prepaid credit balance of each; a permission refusal (HTTP 403) moves to the next; the first readable organization supplies the balance and organization name.
4. Amounts are in minor units; the value is the amount divided by 10 to the power of the reported exponent.
5. It shows the total balance, and each credit grant as a used-share bar with the text "$X of $Y left · Expires DATE". This feature writes the same text as "$X of $Y left, expires YYYY-MM-DD" (FR-006), because the table identifier is plain text and ISO dates are the repository's date form.
6. Credit grants expire instead of resetting; their expiry is shown as text, not as a reset countdown.
7. When the included grant is spent, purchased credit still counts as available credit.

Rejected alternatives: adding the balance to the existing Claude Code provider (one failure would hide the other); estimating the balance from Admin API cost reports (needs an Admin key the owner does not have, and gives an estimate, not the dashboard figure); a configured organization identifier (an extra setup step; the organization list already marks the API organization).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See the Console credit balance with the other providers (Priority: P1)

The owner is signed in to platform.claude.com in Chromium. They run `usage-limits` (or an integration reads `usage-limits --json`). The output has a "Claude Console" provider whose first row gives the dollars left, the same figure the dashboard shows, followed by one row per credit grant with its dollars left, its granted amount and its expiry date.

**Why this priority**: It is the whole request: the dollar amount of Claude credits left, in usage-limits.

**Independent Test**: Parse the captured real Console response through the provider and check every row and the metadata; then run the provider live against the signed-in session and compare the first row's dollar figure with the dashboard.

**Acceptance Scenarios**:

1. **Given** the captured response with `amount` 14457, exponent 2, currency USD, and one grant "API credit (Ultra)" with granted 20000, remaining 14456, expiry 2026-12-19, **When** the provider converts it to rows, **Then** there are exactly two rows:
   - `Claude Console credits: $144.57 left`, percent used 28, no reset time;
   - `Claude Console API credit (Ultra): $144.56 of $200.00 left, expires 2026-12-19`, percent used 28, no reset time.
2. **Given** the same response for organization uuid `00000000-0000-4000-8000-000000000001` named `Console Org` (the test input is that organization plus the captured credits response; the captured response itself holds no organization), **When** metadata is computed, **Then** it equals `organization_uuid` `00000000-0000-4000-8000-000000000001`, `organization_name` `Console Org`, `currency` "USD", `balance` 144.57, and `grants` `[{name: "API credit (Ultra)", granted: 200.0, remaining: 144.56, expires_at: "2026-12-19T00:00:00Z"}]`.
3. **Given** a signed-in Chromium session, **When** the owner runs `usage-limits --provider claude-console`, **Then** the first row's dollar figure equals the credit balance on the dashboard at that time.
4. **Given** no provider selection, **When** the owner runs `usage-limits`, **Then** the Claude Console provider is collected with the other active providers (`usage-limits providers list --json` lists `claude-console` with `active` true).
5. **Given** the captured overdrawn response (`amount` -304, no grants), **When** the provider converts it to rows, **Then** there is exactly one row, `Claude Console credits: -$3.04 left`, percent used 100, no reset time.

---

### User Story 2 - Availability follows the money left (Priority: P2)

Integrations read the provider's availability to know whether Console credit can still be spent.

**Why this priority**: A spent grant with purchased credit remaining must not report "unavailable".

**Independent Test**: Convert responses with a spent grant and nonzero total, and with a zero total, and read the availability.

**Acceptance Scenarios**:

1. **Given** a response with one grant at 100% used and a total `amount` above 0, **When** availability is computed, **Then** the provider is available now.
2. **Given** a response with total `amount` 0, or the captured overdrawn response, **When** availability is computed, **Then** the availability entry named `Claude Console` is unavailable with no time at which it becomes available.

---

### User Story 3 - Failures stay visible (Priority: P3)

When the session is missing or the response changes, the owner sees the raw error in the Claude Console panel, and every other provider's result is unchanged.

**Why this priority**: Repository rule: a visible failure is the only acceptable failure; fabricated data is not.

**Independent Test**: Convert a response with a required field removed; select an organization from a list with no API organization; collect with no session cookie against the real Console.

**Acceptance Scenarios**:

1. **Given** a response missing a required field (for example `amount`), **When** it is converted, **Then** a `KeyError` is raised and no rows are produced.
2. **Given** an organization list with no organization whose capabilities include `api`, **When** the provider selects the organization, **Then** it raises `ValueError`; it does not report a zero balance.
3. **Given** a request without a valid session (the Console answers the organization list with HTTP 403 when no session cookie is sent), **When** collection runs, **Then** the provider snapshot has status `error`, no rows, and one error of type `httperror`. Other providers keep their own snapshots because the shared collection code (`registry.collect_all`) runs each provider in its own future and turns each failure into that provider's own error snapshot; this feature does not change that code and adds no test of it.

### Edge Cases

- **Several API organizations**: the first readable one, in listed order, is shown (rule 3). A 403 on one moves to the next; any other HTTP error is raised.
- **Every API organization refuses with 403**: the last refusal is raised as the provider error.
- **No grants and `amount` ≤ 0** (observed, overdrawn): one total row with percent used 100.
- **No grants and `amount` > 0**: not observed; the total row has no denominator for its percent, so conversion raises `ValueError` rather than invent a percent.
- **Purchased credit**: grants from the purchased list (`tranches`) produce rows in the same form as included grants (`promo_tranches`), after them. Their fields are assumed to match the included grant fields; a missing field raises `KeyError`.
- **Currency other than USD**: amounts are written with the ISO currency code and a space instead of `$`, for example `EUR 55.97`.
- **Grant without expiry** (`expires_at` null): the identifier ends after "left" with no expiry clause.
- **Percent rounding**: percent used is rounded to the nearest integer, as for every other row.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a provider with slug `claude-console` and display name "Claude Console", separate from the `claude` provider, registered with the first-party providers and active by default.
- **FR-002**: The provider MUST read the `platform.claude.com` session cookies from the Chromium cookie store, the same store the Ollama and OpenCode Go providers read.
- **FR-003**: The provider MUST list the session's organizations from `https://platform.claude.com/api/organizations` and select the organization by rule 3: candidates are organizations whose `capabilities` contain `api`, in listed order; HTTP 403 on the credit request moves to the next candidate; any other error is raised.
- **FR-004**: The provider MUST read the balance from `https://platform.claude.com/api/organizations/{uuid}/prepaid/credits` for the selected organization.
- **FR-005**: The first row MUST be the total: identifier `Claude Console credits: <money> left`, where money is `amount` / 10^`balance.credits.exponent`, signed; percent used = 100 when `amount` ≤ 0, otherwise Σ(granted − remaining) / Σ granted over all grants × 100; no reset time.
- **FR-006**: After the total row, the provider MUST emit one row per grant, included grants (`promo_tranches`) first then purchased grants (`tranches`), each in response order: identifier `Claude Console <grant name>: <remaining> of <granted> left, expires <YYYY-MM-DD>`; percent used = (granted − remaining) / granted × 100; no reset time. Grant amounts use `remaining_amount_minor_units` and `granted_amount_minor_units` with the same exponent as the balance.
- **FR-007**: Money MUST be written with two decimals for exponent 2 (the exponent's number of decimals in general), prefixed `$` for currency USD and `<ISO code> ` otherwise; a negative value puts the minus sign first (`-$3.04`).
- **FR-008**: The provider's availability MUST be one entry named `Claude Console`, "available now" exactly when `amount` > 0, with no available-when time; it MUST NOT derive availability from the grant rows.
- **FR-009**: The snapshot metadata MUST contain `organization_uuid`, `organization_name`, `currency`, `balance` (currency units), and `grants` (list of `name`, `granted`, `remaining` in currency units and `expires_at` as given).
- **FR-010**: The provider MUST NOT use defaults for missing fields; a missing field raises `KeyError`. It MUST NOT catch or reinterpret HTTP errors other than the 403 candidate skip.
- **FR-011**: The provider MUST NOT schedule reset notifications and MUST NOT anchor windows.
- **FR-012**: README provider tables and setup section, and the AGENTS.md target provider table, MUST list the provider with its setup: sign in at platform.claude.com in Chromium.
- **FR-013**: Tests MUST pass both captured real responses through the provider's parsing and assert exact identifiers, percents, reset times and metadata, and MUST test the failure modes of User Story 3 by exception type or error type.

### Key Entities

- **Console organization**: an organization in the session's list; has uuid, name, capabilities.
- **Credit balance**: total amount in minor units, currency, exponent.
- **Credit grant**: name, granted amount, remaining amount, expiry; included (`promo_tranches`) or purchased (`tranches`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With a signed-in Chromium session, `usage-limits` shows a Claude Console row whose dollar figure equals the dashboard's credit balance at that time.
- **SC-002**: `usage-limits --json` gives the same balance in the provider's metadata.
- **SC-003**: Each credit grant appears as a row with its dollars left, granted amount and expiry date; an overdrawn balance with no grants appears as one negative total row.
- **SC-004**: A signed-out session shows an error in the Claude Console panel and leaves every other provider's rows unchanged.

## Assumptions

- **Default: active.** The request is for the balance to appear in the normal `usage-limits` output; the default collection is that output.
- **Default: Chromium only.** The repository's existing cookie providers read Chromium; no browser choice is added.
- **Default: month-to-date spend is not shown.** Not requested.
- **Default: `usage-limits doctor` is unchanged.** It has no checks for the other cookie providers.
- **Default: no dedicated `usage-claude-console` script.** `usage-limits --provider claude-console` selects it; not every provider has a script.
- **The Console endpoints are undocumented** and may change; a change shows as a raised error, per FR-010.
- **Dashboard figure when overdrawn**: the total uses `amount` (signed), not `balance.credits.amount_minor`. Observed 2026-12-09: with `amount` -304 and `balance.credits.amount_minor` 0, the dashboard's "Organization credits" card showed "-$3.04". CodexBar also uses `amount` (rule 4).
- **Expired grants**: the endpoint is assumed to drop them (the response carries `next_expires_at` and `past_credits`); if one stays listed it is shown as a row.
