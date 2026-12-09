# RC04I4B — Committed Revert checkpoint

The same executable hash and original campaign report are required. Use:

```
python -u -m tools.verify_debug_setup --setup <existing Setup.exe> --resume <campaign report.json> --apply
```

The runner accepts either the RC04I4A committed Restore boundary or a failed Revert following a successful Upgrade and post-upgrade fixture edit. In the latter case it checks the original backup and stage reports, identifies the source upgrade journal and the corresponding rollback preview and failed apply reports, and matches exactly one committed rollback journal within the failed apply interval. RC04R2E journals lack a finish timestamp after startup failure, so this correlation uses journal modification time plus root, source journal, builds, and the recorded commit and startup failure. No pending or later lifecycle operation is admitted.

The active and displaced installation records, inventories and both fixture hashes must agree with that journal. The original backup and exclusion canary must remain intact. A fresh installed verifier must pass all checks, and the selected state is checked again. The failed executable result and journal are not rewritten. Only Re-upgrade and fixture cleanup are then invoked. The original failed Restore and Revert remain recorded; overall functional completion is distinct from all executable paths passing. Fresh install remains skipped unless authorized in a separate campaign.

Both document and spreadsheet expected hashes are now recorded at edit stages; legacy reports are validated against deterministic fixture bytes, not against the old spreadsheet hash. This is a test runner change, not a change to production rollback or restore. It supports these two specific verified boundaries; other interruptions fail closed. Do not rebuild the executable for this resume. The RC04I4A readiness correction must still be exercised in a subsequent native build.
