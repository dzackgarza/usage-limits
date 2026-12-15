# Specification quality checklist

[Maintained OAuth client](../spec.md) · 2026-12-15

The reviewer checks requirements quality. Check marks indicate a requirement is clear enough to implement and test.

## Authority and evidence

- [x] CHK001 Story 1 and FR-003 preserve all three providers' exact wire behavior, including Claude JSON/state, Codex fixed callback and Antigravity Google parameters.
- [x] CHK002 Story 2 and FR-004 define the single credential adaptation boundary, rotation/omission, ISO expiry and existing lock/reauth behavior.
- [x] CHK003 FR-001 and FR-002 select Authlib and delete the handwritten protocol engine rather than wrapping it.
- [x] CHK004 FR-005 through FR-007 preserve existing account workflows and issue 6 actual-boundary/live proof obligations.

## Consumers and scope

- [x] CHK005 Each story names an independent observable test through real local receiver/HTTP/store boundaries.
- [x] CHK006 The specification keeps issue 8 configuration consolidation, issue 12 account semantics and quota parsing outside this feature.
- [x] CHK007 The specification forbids a new configurable OAuth engine or permanent fallback.
