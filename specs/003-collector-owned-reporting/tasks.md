# Tasks for collector-owned reporting

[Specification](spec.md) · [Implementation plan](plan.md)

Each unit depends on the previous one. Each heading is one native commit and push. Preserve the focused runner's log and first failure. Use one small file or named case per edit. Private hooks own staged and outgoing checks. Hosted CI exercises all credential-independent provider and consumer cases. A changed fetch or authentication path also requires selected live proof under E2.

### Unit 1: T001

Paths: tests/test_collector.py

- [x] T001 [US1] Reproduce the entry-point authority defect through actual distribution metadata and the public registry. In tests/test_collector.py prove that a declaration cannot execute arbitrary code or publish an invented measurement. Prove the approved Claude alias uses the canonical source, captured cache, account, selection and deduplication in single and aggregate collection. Run `just test-file tests/test_collector.py` once against the original implementation. Confirm failure at the requested behavior before landing the red regression.

### Unit 2: T002

Paths: src/usage_limits/registry.py, src/usage_limits/base.py, src/usage_limits/contracts.py, src/usage_limits/__init__.py, tests/test_base.py, tests/test_caching.py, README.md, AGENTS.md

- [x] T002 [US1] In registry.py resolve metadata against exact approved source references without imports, reject collisions and unknowns, and bind account acquisition and interpretation for both collection paths. Own successful publication outside extension control. Retain per-account cache and error handling in base.py, carry account through contracts.py projections and document the declaration in README.md. Run the unchanged T001 file once green. Existing cache and failure assertions remain required.

### Unit 3: T003

Paths: src/usage_limits/providers/deepseek.py, src/usage_limits/providers/opencode.py, src/usage_limits/providers/chatgpt_pro.py, src/usage_limits/providers/claude_console.py, src/usage_limits/config.py, src/usage_limits/rendering.py, src/usage_limits/base.py, src/usage_limits/registry.py, src/usage_limits/contracts.py, tests/test_deepseek.py, tests/test_opencode.py, tests/test_cli.py, tests/test_chatgpt_pro*.py, tests/test_claude_console.py, tests/test_rendering.py, README.md, AGENTS.md

- [x] T003 [US3] Report the issue 23 model observations, every currency and explicit sufficiency. Retain grant shares only with measured grants and show signed money alone otherwise. Keep estimates, assumptions and explicit block evidence separate from quota rows. Update the named readers, reporting consumers, obsolete calculation tests and setup text. Verify rendered text, JSON and projected availability for both probe outcomes, multiple currencies, missing fields, overdrawn Console and estimated versus blocked history. Use `just test-file tests/test_rendering.py` for captured consumer proof.

### Unit 4: T004

The Ollama cases must distinguish idle zero without session reset from a partial meter without reset, a running zero with reset and an exhausted weekly window.

Paths: src/usage_limits/providers/*.py, src/usage_limits/registry.py, src/usage_limits/base.py, src/usage_limits/table.py, src/usage_limits/contracts.py, tests/test_*.py, README.md, AGENTS.md

- [x] T004 [US2, US3] Apply FR-002 and FR-003 to every quota reader and table.py. Require both Ollama meters before side effects. Preserve real zeros, partial endpoints, reset evidence and optional scopes. Reject missing and invalid required measurements. Omit disabled windows, derive lease duration from source timestamps and keep unsupported service claims out of availability and notifications. Preserve real quota reset notifications and post-anchor reacquisition. Exercise `just test-file tests/test_ollama.py` for zero, missing and malformed evidence. Update affected captured tests for actual source limits, failures, model scope, saved resets, account identity and unsupported claims. Verify both CLI failure surfaces and agreement with the hosted JSON contract under SC-001 through SC-003.

## Phase 2: Convergence

### Unit 5: T005, T006

Paths: tests/test_copilot.py, tests/test_antigravity_client.py, tests/test_antigravity.py, tests/test_agy_secret.py

- [x] T005 [US3] F01. Remove required measurements from the captured Copilot and pooled responses. Assert KeyError for Copilot, Antigravity and Agy Secret Pool.
- [x] T006 [US3] F02. In tests/test_antigravity_client.py compare only enabled windows with their own fraction, scope and reset. Verify the focused live file and retain hosted proof for the missing measurements.
