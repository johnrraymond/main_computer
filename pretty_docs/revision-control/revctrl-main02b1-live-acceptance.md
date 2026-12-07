# REVCTRL-MAIN02B1 — Routine live acceptance and native origin publication

Supersedes the manual MAIN02B DevTools acceptance procedure. The development checkout must be running the patched Viewport at its canonical signed HTTPS endpoint. From the source checkout, run:

```powershell
python -m tools.revision_main02b_live_acceptance --confirm-lock-cycle
```

The flag explicitly consents to temporarily locking/unlocking the selected source repository. The acceptance runner authenticates using the existing signed bootstrap, verifies the exact running source/runtime root and process, observes the Main Computer checkout and origin, performs the nonmutating dry-run, tests publication refusal while locked, unlocks, plans the exact current revision and tests execution refusal without confirmation. It restores the original lock state using expected registry versions even on ordinary failures; concurrent changes or a lost response block blind restoration. Registry versions and the immutable planning journal may change. The runner does not create commits, alter origin or tracking, submit an approved operation, or push. Do not use the application to modify the same checkout during the run. An already-current remote yields PASS_NO_OUTGOING, not evidence of a completed outgoing scan. A successful scan and refusal test yield PASS_PLAN_ONLY, not live push certification. Results are recorded in runtime/reports/revision-control/REVCTRL-MAIN02B1-*.json. A failed scan or authentication/refusal check is a failed acceptance. The signed session is revoked afterward. The existing bounded scanner is unchanged.

The Remote workspace automatically discovers configured Git remotes. It provides Test GitHub origin access (no push) and Review push to GitHub origin (current HEAD). Planning binds the observed branch, HEAD, version and destination; the existing immutable plan review and explicit approval execute the push. Operation receipts remain available in Operations. Existing Gitea binding controls are separate; independent production Gitea publication is MAIN02C. Existing commit controls remain in Changes. No Terminal or Git Tools dependency is introduced.
