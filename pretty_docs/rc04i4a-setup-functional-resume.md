# RC04I4A — Restore commit versus installed readiness

A successful data commit followed by a failed application verification is not a successful Setup.exe invocation. Preserve both outcomes. Never replay the restore simply because the verifier returned nonzero.

## Resume the observed failure

From the development repository, use the same unchanged Setup.exe and the existing functional report:

```powershell
python -u -m tools.verify_debug_setup --setup .\release_reports\installer-nsis-experimental-v7\MainComputer-0.1.0-Setup.exe --resume .\runtime\reports\setup-functional\515423fcffb94c25b7f6687bef0c8d47\report.json --apply
```

The resume path accepts only a completed fixture/backup/modify prefix followed by a failed Restore. It requires the exact original executable hash, the same installed Debug build, the original backup and path reports, a unique committed restore journal in the failed invocation's time interval, no pending lifecycle operation, unchanged document and spreadsheet owner inventories, correct original and displaced fixture hashes, exclusion of the canary from the backup, and a fresh successful installed verifier (all 18 checks). It performs no Backup or Restore on resume. It then performs Upgrade, post-upgrade edits, Revert, Re-upgrade and fixture cleanup using the same executable. The failed Restore row is retained and a separate verification-only row records recovered data and health. The resumed campaign's PASS does not certify a zero exit from the original Restore executable invocation. Other interrupted mutation boundaries remain fail-closed rather than automatically retried. Do not run concurrently with another lifecycle operation or edit the test files.

## Production readiness and reporting

The next installer build polls the authenticated canonical Worker shell for up to 120 seconds, checking both required HTML markers. Only HTTP 200 with incomplete markers or 502/503/504 can be retried; authorization failures still fail immediately. All other baseline checks and session revocation remain mandatory. This is a bounded application readiness check, not an installer deadline. The current already-built Setup.exe and installed verifier remain unchanged.

Restore reports now distinguish committed data from failed startup without changing failure exit codes or undoing published data. The Setup path runner retains new underlying recovery and installed verification failures, printing their diagnostic reasons and report locations. No full raw child logs are echoed.

## Regression

Use the existing functional, recovery, path verification and installed verifier tests. Disposable tests cover the resume path through a real committed recovery journal, plus changed fixtures, changed backup, wrong executable, uncommitted journal, pending lifecycle and failed native verification. Windows execution and actual live executable acceptance remain separate gates.
