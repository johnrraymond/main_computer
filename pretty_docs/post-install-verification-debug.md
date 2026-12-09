# Installed-product verification — Debug maintainer run

This is a diagnostic lane, not release certification. The existing v7 NSIS builder still builds the ordinary distribution and does not automatically install it unless asked. The verifier is included in every distribution. It does not repair the machine, submit paid work or approve a release.

## Maintainer

On a Windows build/test machine (normal installer prerequisites and split-export inputs available), from the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\build-main-computer-nsis-installer.experimental-v7.ps1 -VerifyDebugInstall
```

The command builds Setup.exe, generates a critical-file hash manifest, launches that same Setup.exe with `/VERIFYDEBUG`, and forces the ordinary Debug installation mode. The normal container-runtime selection remains interactive. It permits an existing managed Debug slot with a matching installed launcher, and requires the Debug application and heartbeat listeners to be stopped. Other installation modes and the primary HTTPS gateway are not required to stop. The existing installer archives and moves the old Debug tree before refreshing it. The maintainer runner checks for the newly created archive and moved prior launcher before startup. The setup payload and uninstaller are staged in a separate short per-build directory under `%USERPROFILE%\.mcv` using NSIS /D. The builder checks every composed payload extraction destination against the legacy NSIS path budget before compilation and again before launching setup; the normal Debug install root and shortcut remain unchanged. This is a Debug refresh, not clean-OS certification or proof of complete rollback of external state. Shared host prerequisites may still be updated by the ordinary setup.

After setup exits, the harness requires the Debug install root and Debug launcher record, checks the installed manifest against the built manifest, starts the installed normal launcher, invokes the installed verifier and validates the resulting Debug receipt. The installer is not rebuilt after testing. The refreshed Debug installation and private setup staging directory are left intact for inspection. Setup and startup process waits have no overall timeout. The runner prints a heartbeat every ten seconds until each process exits; click Close when the interactive installer completes. Ctrl+C can interrupt the wait without intentionally terminating the installer or launcher. Nonzero process exits, missing or incorrect receipts and verifier failures remain failures. Individual health checks retain their diagnostic limits.

Build verification reports: `runtime/reports/post-install-build-verification/` in the build tree. Installed verification reports: `runtime/reports/post-install-verification/` under the installed root. Ordinary setup build output stays in its existing directory.

## Installed user

Once Main Computer is running, execute from its installed root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\verify-main-computer-installation.ps1
```

The verifier resolves the installed Python from the launcher record. It checks selected critical-file integrity, installation/launcher identity, installed Python dependencies, selected container runtime, hardened HTTPS registration, protected proof ACL, authenticated canonical Worker shell and identity API, disposable session revocation, and direct-backend denial. It uses trusted TLS against loopback, does not persist credentials, and records a failure or NOT_RUN for unverified checks. The critical-file manifest is a baseline subset, not a comprehensive signed distribution manifest.

## Current limitation

The existing hardened deployment policy permits only `dev` or `unleashed` as primary; Debug is a secondary lane. The clean Debug setup path does not automatically establish that policy or its primary HTTPS gateway. A fresh Debug install can therefore fail the hardened registration check, even if the installer itself succeeded. This is intentionally not bypassed or auto-configured by the verifier. The report distinguishes successful preceding checks from unexecuted checks. Debug startup may also fail before the verifier can run. The patch does not change startup or authentication architecture, the independent service versioning campaign, or RC01 release gates. Actual Setup.exe compilation and execution on Windows are required; the regression tests exercise Python checks and static installer wiring, not a Windows installation.
