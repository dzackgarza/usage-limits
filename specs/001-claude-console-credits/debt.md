# Debt: Claude Console credit balance

| Finding | Severity | Why it stays open |
| --- | --- | --- |
| The 403 skip to the next API organization and the all-403 path have no automated test (analysis E2). | MEDIUM | The owner's session has one API organization, and the repository bans mocks, so no real input reaches these branches. |
| Live check asserts the identifier prefix; the dashboard comparison is manual (analysis E4). | LOW | The dashboard is a browser page; the figures are recorded in the run evidence. |
| FR-011 has no dedicated test (analysis E5). | LOW | Rows carry no reset time, so the base notification code schedules nothing, and `should_anchor` returns False. |
| Non-USD formatting is not requested (analysis R1). | LOW | Kept: two spec reviews judged it inside the accepted design; it costs one branch. |
| Isolation of one provider's failure from the other providers (SC-004) has no test that collects two providers (analysis 2, E1). | MEDIUM | The property belongs to `registry.collect_all`, which this feature does not change; the existing collection-failure test asserts only the failing provider's snapshot. |
