# Tasks for [collector-owned reporting](https://github.com/dzackgarza/usage-limits/issues/23)

[Specification](spec.md) · [Implementation plan](plan.md)

Each unit depends on the previous one. Each heading is one native commit and push. Preserve the focused runner's log and first failure. Use one small file or named case per edit. Private hooks own staged and outgoing checks. Hosted CI exercises all credential-independent provider and consumer cases. A changed fetch or authentication path also requires selected live proof under E2.

<!-- itree-task-document:v1:start -->
### Unit 1: T001
Paths: tests/test_collector.py
- [x] T001 id = "T001"
    order = 0
    prerequisites = []
    requirements = ["FR-001"]
    evidence = {"resolved":[{"kind":"commit","repository":"dzackgarza/usage-limits","sha":"cc7b60af1a79d5e37e242541f3c55f6051af708d","url":"https://github.com/dzackgarza/usage-limits/commit/cc7b60af1a79d5e37e242541f3c55f6051af708d"}]}
    goals = []
    description = "[US1] Reproduce the entry-point authority defect through actual distribution metadata and the public registry. In tests/test_collector.py prove that a declaration cannot execute arbitrary code or publish an invented measurement. Prove the approved Claude alias uses the canonical source, captured cache, account, selection and deduplication in single and aggregate collection. Run `just test-file tests/test_collector.py` once against the original implementation. Confirm failure at the requested behavior before landing the red regression."
    acceptance = "The focused tests/test_collector.py regression fails on the original implementation at the requested declaration and alias behavior before the red commit lands."
### Unit 2: T002
Paths: src/usage_limits/registry.py, src/usage_limits/base.py, src/usage_limits/contracts.py, src/usage_limits/__init__.py, tests/test_base.py, tests/test_caching.py, README.md, AGENTS.md
- [x] T002 id = "T002"
    order = 1
    prerequisites = ["T001"]
    requirements = ["FR-001","FR-006"]
    evidence = {"resolved":[{"kind":"commit","repository":"dzackgarza/usage-limits","sha":"725ae2eb016f910df4ed5576f103048cbcad91a5","url":"https://github.com/dzackgarza/usage-limits/commit/725ae2eb016f910df4ed5576f103048cbcad91a5"}]}
    goals = []
    description = "[US1] In registry.py resolve metadata against exact approved source references without imports, reject collisions and unknowns, and bind account acquisition and interpretation for both collection paths. Own successful publication outside extension control. Retain per-account cache and error handling in base.py, carry account through contracts.py projections and document the declaration in README.md. Run the unchanged T001 file once green. Existing cache and failure assertions remain required."
    acceptance = "The unchanged T001 file passes; existing cache and failure assertions remain required; focused changed-file checks pass."
### Unit 3: T003
Paths: src/usage_limits/providers/deepseek.py, src/usage_limits/providers/opencode.py, src/usage_limits/providers/chatgpt_pro.py, src/usage_limits/providers/claude_console.py, src/usage_limits/config.py, src/usage_limits/rendering.py, src/usage_limits/base.py, src/usage_limits/registry.py, src/usage_limits/contracts.py, tests/test_deepseek.py, tests/test_opencode.py, tests/test_cli.py, tests/test_chatgpt_pro*.py, tests/test_claude_console.py, tests/test_rendering.py, README.md, AGENTS.md
- [x] T003 id = "T003"
    order = 2
    prerequisites = ["T002"]
    requirements = ["FR-005","FR-006","FR-007"]
    evidence = {"resolved":[{"kind":"commit","repository":"dzackgarza/usage-limits","sha":"87fa46bc752ced845390fec19f51d43c49e51d3d","url":"https://github.com/dzackgarza/usage-limits/commit/87fa46bc752ced845390fec19f51d43c49e51d3d"}]}
    goals = []
    description = "[US3] Report the issue 23 model observations, every currency and explicit sufficiency. Retain grant shares only with measured grants and show signed money alone otherwise. Keep estimates, assumptions and explicit block evidence separate from quota rows. Update the named readers, reporting consumers, obsolete calculation tests and setup text. Verify rendered text, JSON and projected availability for both probe outcomes, multiple currencies, missing fields, overdrawn Console and estimated versus blocked history. Use `just test-file tests/test_rendering.py` for captured consumer proof."
    acceptance = "Rendered text, JSON and projected availability prove both probe outcomes, multiple currencies, missing fields, overdrawn Console and estimated versus blocked history; `just test-file tests/test_rendering.py` passes. The DeepSeek strict-boundary follow-up is owned by T007."
### Unit 4: T004
Paths: src/usage_limits/providers/*.py, src/usage_limits/registry.py, src/usage_limits/base.py, src/usage_limits/table.py, src/usage_limits/contracts.py, tests/test_*.py, README.md, AGENTS.md
- [x] T004 id = "T004"
    order = 3
    prerequisites = ["T003"]
    requirements = ["FR-002","FR-003"]
    evidence = {"resolved":[{"kind":"commit","repository":"dzackgarza/usage-limits","sha":"446a023f3f629704a665940cf804ff17101bf7b3","url":"https://github.com/dzackgarza/usage-limits/commit/446a023f3f629704a665940cf804ff17101bf7b3"}]}
    goals = []
    description = "[US2, US3] Apply FR-002 and FR-003 to every quota reader and table.py. Preserve real zeros, partial endpoints, reset evidence and optional scopes. Reject missing and invalid required measurements. Omit disabled windows, derive lease duration from source timestamps and keep unsupported service claims out of availability and notifications. Preserve real quota reset notifications and post-anchor reacquisition. Update affected captured tests for actual source limits, failures, model scope, saved resets, account identity and unsupported claims. Verify both CLI failure surfaces and agreement with the hosted JSON contract under SC-001 through SC-003."
    acceptance = "All named readers and captured tests prove FR-002 and FR-003; both CLI failure surfaces and agreement with the hosted JSON contract pass under SC-001 through SC-003."
### Unit 5: T005, T006
Paths: tests/test_copilot.py, tests/test_antigravity_client.py, tests/test_antigravity.py, tests/test_agy_secret.py
- [x] T005 id = "T005"
    order = 4
    prerequisites = ["T004"]
    requirements = ["FR-003"]
    evidence = {"resolved":[{"kind":"commit","repository":"dzackgarza/usage-limits","sha":"9f38facc7fb0883c18b05d30bf9f229ccdf55be0","url":"https://github.com/dzackgarza/usage-limits/commit/9f38facc7fb0883c18b05d30bf9f229ccdf55be0"}]}
    goals = []
    description = "[US3] F01. Remove required measurements from the captured Copilot and pooled responses. Assert KeyError for Copilot, Antigravity and Agy Secret Pool."
    acceptance = "Captured Copilot, Antigravity and Agy Secret Pool tests remove required measurements and assert KeyError."
- [x] T006 id = "T006"
    order = 5
    prerequisites = ["T004"]
    requirements = ["FR-003"]
    evidence = {"resolved":[{"kind":"commit","repository":"dzackgarza/usage-limits","sha":"9f38facc7fb0883c18b05d30bf9f229ccdf55be0","url":"https://github.com/dzackgarza/usage-limits/commit/9f38facc7fb0883c18b05d30bf9f229ccdf55be0"}]}
    goals = []
    description = "[US3] F02. In tests/test_antigravity_client.py compare only enabled windows with their own fraction, scope and reset. Verify the focused live file and retain hosted proof for the missing measurements."
    acceptance = "The focused live file compares only enabled windows with their own fraction, scope and reset, and hosted proof covers the missing measurements."
### Unit 6: T007
Paths: src/usage_limits/providers/deepseek.py, tests/test_deepseek.py
- [ ] T007 id = "T007"
    order = 6
    prerequisites = ["T003"]
    requirements = ["FR-005","FR-006"]
    evidence = {"pending":"Focused real-parser proof that valid and malformed DeepSeek sufficiency flags behave as specified."}
    goals = []
    description = "[US3] Validate the complete DeepSeek /user/balance response strictly before constructing any successful snapshot: is_available is a JSON Boolean and each balance entry preserves its source strings. Reject missing, string-valued, numeric or null sufficiency flags and missing balance fields through the existing typed boundary. Extend tests/test_deepseek.py so valid true and false yield the same Boolean in metadata.available and projected ModelAvailability.available_now, while malformed flags fail instead of emitting an ok observation."
    acceptance = "just test-file tests/test_deepseek.py proves strict Boolean agreement for valid true and false, rejects string, numeric, null and missing sufficiency flags, preserves currency strings and existing failure cases, and the collector publishes no successful snapshot for malformed evidence. just check-file src/usage_limits/providers/deepseek.py and just check-file tests/test_deepseek.py pass."
<!-- itree-task-document:v1:end -->
