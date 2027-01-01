<!-- GENERATED FROM plan.json — DO NOT EDIT -->

# Tasks for collector-owned reporting (dzackgarza/usage-limits#23)

- **Feature:** `003-collector-owned-reporting`
- **Workflow:** `owner-sdd`

## Milestone v1.0: Tasks for collector-owned reporting
- **Deliverable:** Tasks for collector-owned reporting
- **Inspect:** `see plan.md`
- **Acceptance:** `just test`
- **Budget:** 6h

### U01 (T001) — 1h [standard]
Paths: tests/test_collector.py
- [x] T001 [US1] Reproduce the entry-point authority defect through actual distribution metadata and the public registry. In tests/test_collector.py prove that a declaration cannot execute arbitrary code or publish an invented measurement. Prove the approved Claude alias uses the canonical source, captured cache, account, selection and deduplication in single and aggregate collection. Run `just test-file tests/test_collector.py` once against the original implementation. Confirm failure at the requested behavior before landing the red regression.
  - Acceptance: The focused tests/test_collector.py regression fails on the original implementation at the requested declaration and alias behavior before the red commit lands.

### U02 (T002) — 1h [standard]
Paths: src/usage_limits/registry.py, src/usage_limits/base.py, src/usage_limits/contracts.py, src/usage_limits/__init__.py, tests/test_base.py, tests/test_caching.py, README.md, AGENTS.md
- [x] T002 [US1] In registry.py resolve metadata against exact approved source references without imports, reject collisions and unknowns, and bind account acquisition and interpretation for both collection paths. Own successful publication outside extension control. Retain per-account cache and error handling in base.py, carry account through contracts.py projections and document the declaration in README.md. Run the unchanged T001 file once green. Existing cache and failure assertions remain required. *(after: T001)*
  - Acceptance: The unchanged T001 file passes; existing cache and failure assertions remain required; focused changed-file checks pass.

### U03 (T003) — 1h [standard]
Paths: src/usage_limits/providers/deepseek.py, src/usage_limits/providers/opencode.py, src/usage_limits/providers/chatgpt_pro.py, src/usage_limits/providers/claude_console.py, src/usage_limits/config.py, src/usage_limits/rendering.py, src/usage_limits/base.py, src/usage_limits/registry.py, src/usage_limits/contracts.py, tests/test_deepseek.py, tests/test_opencode.py, tests/test_cli.py, tests/test_chatgpt_pro*.py, tests/test_claude_console.py, tests/test_rendering.py, README.md, AGENTS.md
- [x] T003 [US3] Report the issue 23 model observations, every currency and explicit sufficiency. Retain grant shares only with measured grants and show signed money alone otherwise. Keep estimates, assumptions and explicit block evidence separate from quota rows. Update the named readers, reporting consumers, obsolete calculation tests and setup text. Verify rendered text, JSON and projected availability for both probe outcomes, multiple currencies, missing fields, overdrawn Console and estimated versus blocked history. Use `just test-file tests/test_rendering.py` for captured consumer proof. *(after: T002)*
  - Acceptance: Rendered text, JSON and projected availability prove both probe outcomes, multiple currencies, missing fields, overdrawn Console and estimated versus blocked history; `just test-file tests/test_rendering.py` passes. The DeepSeek strict-boundary follow-up is owned by T007.

### U04 (T004) — 1h [standard]
Paths: src/usage_limits/providers/*.py, src/usage_limits/registry.py, src/usage_limits/base.py, src/usage_limits/table.py, src/usage_limits/contracts.py, tests/test_*.py, README.md, AGENTS.md
- [x] T004 [US2, US3] Apply FR-002 and FR-003 to every quota reader and table.py. Preserve real zeros, partial endpoints, reset evidence and optional scopes. Reject missing and invalid required measurements. Omit disabled windows, derive lease duration from source timestamps and keep unsupported service claims out of availability and notifications. Preserve real quota reset notifications and post-anchor reacquisition. Update affected captured tests for actual source limits, failures, model scope, saved resets, account identity and unsupported claims. Verify both CLI failure surfaces and agreement with the hosted JSON contract under SC-001 through SC-003. *(after: T003)*
  - Acceptance: All named readers and captured tests prove FR-002 and FR-003; both CLI failure surfaces and agreement with the hosted JSON contract pass under SC-001 through SC-003.

### U05 (T005, T006) — 1h [standard]
Paths: tests/test_copilot.py, tests/test_antigravity_client.py, tests/test_antigravity.py, tests/test_agy_secret.py
- [x] T005 [US3] F01. Remove required measurements from the captured Copilot and pooled responses. Assert KeyError for Copilot, Antigravity and Agy Secret Pool. *(after: T004)*
  - Acceptance: Captured Copilot, Antigravity and Agy Secret Pool tests remove required measurements and assert KeyError.
- [x] T006 [US3] F02. In tests/test_antigravity_client.py compare only enabled windows with their own fraction, scope and reset. Verify the focused live file and retain hosted proof for the missing measurements. *(after: T004)*
  - Acceptance: The focused live file compares only enabled windows with their own fraction, scope and reset, and hosted proof covers the missing measurements.

### U06 (T007) — 1h [standard]
Paths: src/usage_limits/providers/deepseek.py, tests/test_deepseek.py
- [ ] T007 [US3] Validate the complete DeepSeek /user/balance response strictly before constructing any successful snapshot: is_available is a JSON Boolean and each balance entry preserves its source strings. Reject missing, string-valued, numeric or null sufficiency flags and missing balance fields through the existing typed boundary. Extend tests/test_deepseek.py so valid true and false yield the same Boolean in metadata.available and projected ModelAvailability.available_now, while malformed flags fail instead of emitting an ok observation. *(after: T003)*
  - Acceptance: just test-file tests/test_deepseek.py proves strict Boolean agreement for valid true and false, rejects string, numeric, null and missing sufficiency flags, preserves currency strings and existing failure cases, and the collector publishes no successful snapshot for malformed evidence. just check-file src/usage_limits/providers/deepseek.py and just check-file tests/test_deepseek.py pass.
