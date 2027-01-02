# Ghost debt: unclassified failure class has no automated recovery

Status: blocked on a human decision about the owning repo. No code change is planned yet.

## Brain-dump entry

A task reached a human-only escalation with no re-admission bucket or signature matching it.

- Site: reject-retry-check:retry-cap-exhausted
- Task: adhoc-ff-6-the-context-panel-is-on-screen-in-a-chat-and-lists-the-profession-s-pages-1798523368046
- Failure signature: 4433db92114a16b398324bd0559cdbd54ce52a52
- Reason: REJECT [category: claim-contradicts-output]. The draft's RESOLUTION claimed 'Tests: 3/3 passed for test_context_panel_watcher', but test/test_context_panel_watcher.py did not finish in the review budget, so the claim contradicts the executed output.

A human must requeue this class until a deterministic recovery path exists, in the shape of needs-clarification-triage.js buckets or reject-retry-check.js forbidden-path re-admission.

## Orientation findings

- reject-retry-check, needs-clarification-triage, retry-cap-exhausted, and the signature above returned no hits in agent-manager-chat-plugin, the only repo reachable from the read-only pass.
- test/test_context_panel_watcher.py does not exist in that repo.

## Open question for a human

Which repo owns reject-retry-check and the triage buckets? Or was the test file renamed or removed? The answer decides which repo the implementation plan targets.

## Later stages (not started)

1. Once the owning repo is known, plan a deterministic re-admission rule for the claim-contradicts-output category.
2. Keep the manual requeue in place until that rule lands. It is a workaround, not a fix.
3. Any retry or re-admission rule is oversight code and needs human review before it ships.
