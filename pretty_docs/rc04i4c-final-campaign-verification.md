# RC04I4C — Close the existing functional campaign

This is a verification-only continuation of RC04I4B. It does not invoke Setup.exe, stop or start the installation, change software, restore data, or replay financial authorities. Run from the development checkout:

```powershell
python -u -m tools.verify_debug_setup_finalize --report .\runtime\reports\setup-functional\515423fcffb94c25b7f6687bef0c8d47\report.json --apply
```

The original executable must remain unchanged. The finalizer accepts the observed failed re-upgrade boundary only: Setup and startup exited zero; carry-state and migration checks passed; the sole native failure was the Worker canonical shell. It requires the matching active build, manifest, installation record, source upgrade journal, prior preservation receipt, retained predecessor and both current and retained fixture hashes (including the exclusion canary). It refuses later or pending lifecycle operations. It executes the installed, manifest-bound verifier, requiring all 18 checks, and revalidates state before cleanup. It preserves the original report as `report.before-i4c.json`, records a distinct verification stage, removes only the three campaign fixtures from the active Debug tree and records functional completion. The predecessor, backup and original failed stages remain untouched. Fresh-install and clean executable certification remain outstanding. Interrupted cleanup is explicitly FINALIZING, not PASS; do not start another lifecycle operation or manually rewrite the evidence.

RC04I4C1 separates source export from finalization. Finalization prints immediately and emits a heartbeat every ten seconds during expensive validation and native verification. It refuses to restart a completed or interrupted cleanup. The old recursive search through `tools` is removed; it could traverse generated patch histories without producing output. Source export now uses a fixed list of current readiness-related files and tests with a per-file size limit and progress output. To export the remaining production-readiness source separately, run:

```powershell
python -u -m tools.verify_debug_setup_finalize --export-only
```

The resulting ZIP is written under `runtime/reports/rc04-finalization/`. Export does not change the campaign or installed files. The fixed list is deliberately limited to known call sites, not an exhaustive repository-wide audit. Upload this ZIP for the final production readiness correction.

The readiness correction needs to apply at the lifecycle caller outside the replaceable tree as well as the installed verifier, so a revert to an older verifier cannot reintroduce the race. Retain the existing manifest integrity checks, session revocation, authentication requirements and fail-closed handling for other failures. Certify it on native Windows before repeating full installer operations.
