# RC04I4D — Common installed-readiness boundary

RC04I4C has already demonstrated the backup, restore, upgrade, revert and re-upgrade lifecycle and removed its verified test fixtures. Preserve that report and its historical executable failures. Do not replay that campaign.

## Authority

The caller of the verification operation controls retry policy, not the selected software version. `main_computer/bootstrap/installed_verification.py` is loaded from the currently invoking package before Revert, or from the development source by acceptance callers. It runs the selected installation's own original PowerShell/Python verifier, whose bytes and manifest must match. It never injects a new verifier into an older restored installation. The selected build's launcher, installation record and verifier hashes are checked before and after each attempt. Every successful receipt must contain all eighteen original PASS checks, the selected build, mode and manifest, no financial replay or release approval, and a fresh timestamp. No changes are made to the selected installation's software, user data, trust settings or financial authorities.

All observed callers in the supplied source export are routed to this policy: WindowsLifecycle (used by packaged restore and rollback), build acceptance, Setup path acceptance, functional resume verification and finalization. The direct installed verifier retains its own 120-second Worker polling rule. A new build distinguishes 401/403 and other unexpected HTTP statuses from incomplete canonical HTML or transient 502/503/504. A known authentication, authorization, integrity or session-cleanup failure is terminal. Older verifiers combine several Worker-route failures under `WORKER_CANONICAL_SHELL_UNAVAILABLE`; for compatibility, only the exact previously observed receipt with all prior authentication checks and revocation PASS is eligible to retry the whole verifier. That historical reason alone cannot identify the HTTP status; an old route denial may therefore be re-probed, never treated as success or bypassed. Each attempt uses the original authentication/session cleanup and full security checks.

The common retry admission window is 240 seconds, up to six complete verifier invocations, with 15 seconds between eligible failures. The window controls admission of another attempt, not termination of an in-flight verifier: a verifier must finish and revoke its session. There is no added hard subprocess kill deadline. Ten-second heartbeats expose progress. A persistent failure still returns nonzero. All individual receipts are retained under `runtime/reports/post-install-verification/readiness-attempts/<id>/`; the final receipt is copied byte-for-byte to the requested unique top-level report. Historical receipts are not overwritten. No operation is repeated by the driver. The earlier operation-specific checkpoint validators remain intact; a separate universal transaction-resume system is not added.

The builder includes the driver and recovery caller in the new package manifest, and checks source-to-staged-payload identity. The previous builds' manifest sets remain unchanged and are validated by their own original verifiers. Install/Upgrade leave startup to the normal launcher in ordinary Setup, as before; the native acceptance caller verifies after that launch. Backup does not start a previously stopped installation merely to perform verification.

## Windows pre-build smoke

```powershell
python -m pytest -q -s --confcutdir=tests tests/test_installed_readiness_boundary.py tests/test_post_install_verification.py
$debug = "$env:USERPROFILE\.main-computer-tools\installs\main_computer_test-test-debug"
python -u -m main_computer.bootstrap.installed_verification --root "$debug" --mode debug
```

The disposable Windows test invokes actual PowerShell with an old-verifier fixture, a temporary failure, and an eventual valid receipt; it also exercises the same PowerShell helper used by acceptance. The second command checks the existing live Debug build without installation, restart or historical report changes. It is not proof that a real cold startup is corrected; fresh native Setup acceptance still needs a new build. Do not run simultaneous lifecycle operations during verification.

Once the smoke passes, build the corrected Setup.exe through the ordinary builder, inspect its staging/manifest evidence, and perform the outstanding targeted native gates. Preserve the distinction between functional lifecycle PASS and clean executable acceptance; a new corrected installer cannot retroactively change previous results.
