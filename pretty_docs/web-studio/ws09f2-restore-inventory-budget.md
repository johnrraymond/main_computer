# WS09F2 — Bounded installation restoration inventory

Hosted WS09F1 run `ac3561c897f5436d` reached the scoped historical restore review after passing the earlier hosted gates. Its failure changed from `INSTALLATION_WORKTREE_PROTECTED` to `OBSERVATION_TOO_LARGE`. The installed WS09E1 source was confirmed by the operator. No restoration execution was attempted.

## Defect and correction

`Git.run` defaults to a 512 KiB stdout budget. Historical restore review checks the entire index flags, index stage entries and HEAD tree for special entries, staged changes and case collisions. These observations can exceed that budget on a large installation even for a single small website file. The live receipt does not identify which command exceeded the budget.

WS09F2 uses the existing 16 MiB index size budget as an explicit per-inventory output limit for the three observations, only on a server-authorized website-bound installation restore. It retains complete inventories (no truncation), Git timeouts, the index/config digests, path collision checks, special index refusal, scope restrictions, dirty-file refusal and recovery verification. Other operations retain their existing budgets; the general Git runner is unchanged. Inventories exceeding the explicit limit still fail closed. This does not increase file content limits or authorize additional operations.

## Witnesses

A disposable real Git repository with 6,000 additional unrelated index entries exceeds 512 KiB for all three observations while remaining within 16 MiB. The test reproduces the original error before correction. After correction it verifies rejection of an unrelated skip-worktree entry and successful website restoration with unchanged HEAD, index and neighboring files; ordinary unqualified Git observations still refuse oversized output.

Local targeted regression: 49 passed, 1 skipped (opt-in live navigation); the added explicit ordinary-budget assertion was subsequently rerun and passed. Hosted acceptance remains pending. Restart the Main Computer service after applying the replacement Python files, then repeat WS09F with `MCEL_WS09F_HOSTED=1`. No live Coolify publication or historical restore execution is required for that hosted review.
