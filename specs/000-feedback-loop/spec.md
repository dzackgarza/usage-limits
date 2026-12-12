# Feature Specification: Development feedback loop

**Feature Branch**: `000-feedback-loop`
**Created**: 2026-12-12
**Status**: Draft (records the measured current state; unmet requirements are marked)
**Input**: Global Spec Kit constitution defaults (feedback-loop spec, test tiers,
feedback cadence, timing history) applied to this repository's `justfile` and
AGENTS.md Testing Requirements.

This is the one specification of how a change to usage-limits is exercised
while it is being made, and the only one that states timing.

## Current state (measured from `justfile` at bc3d92d)

| Recipe | Visibility | What it runs |
| --- | --- | --- |
| `test-file file case=""` | public | `ai-test-focus --runner pytest --file <file> [--case <case>]`, 60 s bound |
| `test-hosted` | public | `scripts/test_hosted.py`: credential-independent acceptance in a temporary home, real local tools (Bun, gum) |
| `test-live *ARGS` | public | `pytest -m live`: configured live-provider acceptance; missing credentials fail |
| `check-file file` | private | `ruff check` and `ruff format --check` on one file, 60 s each, log under `<git-common-dir>/ai-review-ci/check-file/` |
| `setup` | private | prepares the locked environment; collection never installs |
| `check` | private | `lint`, `typecheck`, `test` (all tests; needs a configured live environment) |
| `test-commit`, `test-push`, `test-ci` | private | central ai-review-ci tiers |
| `typecheck` | private | dependency-wide mypy |

## User Scenarios & Testing

### User Story 1 - Exercise one provider while editing (Priority: P1)

A contributor changing one provider runs its test file and gets a bounded
result with retained native output.

**Independent Test**: `just test-file tests/test_caching.py` runs that module
through `ai-test-focus` within 60 s.

**Acceptance Scenarios**:

1. **Given** a prepared environment, **When** `just test-file <file> [case]`
   runs, **Then** only that file or node runs and the log is retained.
2. **Given** a failure, **Then** the first failure log is read before another
   attempt; the selected case is not replaced by `-k`, skips, retries or a
   different provider [AG].

### User Story 2 - Prove a fetch or auth change live (Priority: P1)

A change to how a provider fetches or authenticates is proved against its
real service.

**Independent Test**: `just test-live tests/test_codex.py` with Codex
configured collects live; with credentials absent it fails.

### User Story 3 - Hosted acceptance without credentials (Priority: P2)

**Independent Test**: `just test-hosted` passes in a temporary home with no
inherited credential environment variables
(`tests/test_hosted_acceptance.py::test_hosted_acceptance_isolates_process_environment`).

## Requirements

- **FR-001**: A public focused recipe MUST run one test file or node through
  the shared focused runner within 60 s. *Current state: met.*
- **FR-002**: Focused runs MUST NOT install dependencies; `setup` prepares
  them explicitly. *Current state: met (`uv run --no-sync`).*
- **FR-003**: Hooks MUST check staged and outgoing files only. *Current state:
  met by delegation to the central tiers.*
- **FR-004**: A selected-file lint/format check MUST exist with a bound and a
  retained log. *Current state: met (`check-file`, private).*
- **FR-005**: Live and hosted acceptance MUST be separate public recipes, and
  a missing prerequisite MUST fail. *Current state: met.*
- **FR-006**: Timing history MUST be kept where the global default says it
  ships with the repository. *Current state: not met; logs are under the Git
  common directory and timing is not committed. Conflict tracked in
  [dzackgarza/ai#84](https://github.com/dzackgarza/ai/issues/84).*

## Success Criteria

- **SC-001**: Any provider test file is exercised with one public command in
  at most 60 s.
- **SC-002**: No hook runs live collection, an install or the full suite.
