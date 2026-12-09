# RC04I3 — Verify Setup.exe operation paths

This is an acceptance entry point to the existing Setup executable, not a new installation, recovery, or maintenance tool. Apply after RC04I2A. Rebuild once and pass the **same built executable** to the runner for each operation. The ordinary five-option setup interface is unchanged.

## Build

From the Main Computer development repository:

```powershell
python -m pytest -v --confcutdir=tests tests/test_setup_path_verification.py tests/test_installer_recovery_integration.py tests/test_installer_live_bootstrap_output.py tests/test_windows_nsis_installer_v7_host_requirements.py tests/test_install_gateway_listener_scope.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\build-main-computer-nsis-installer.experimental-v7.ps1
```

Do not pass `-VerifyDebugInstall` for this build; the new script performs the selected verification against the finished artifact.

## Execute against the installed Debug slot

```powershell
$setup = (Resolve-Path .\release_reports\installer-nsis-experimental-v7\MainComputer-0.1.0-Setup.exe).Path
$verify = '.\scripts\windows\verify-main-computer-setup-path.ps1'
& $verify -SetupExe $setup -Operation Backup -Apply
```

The runner prints the actual verified backup directory. By default it uses a unique directory under `~/MCBackups`; an explicit new destination can be supplied with `-BackupPath`. Restore expects the actual `backup-<id>` directory, not its parent. Use a backup created by the targeted backup implementation, and do not make new durable transactions between backup and restore. Restoration intentionally refuses a receipt-history rewind.

```powershell
& $verify -SetupExe $setup -Operation Restore -BackupPath 'C:\path\to\backup-<id>' -Apply
& $verify -SetupExe $setup -Operation Upgrade -Apply
& $verify -SetupExe $setup -Operation Revert -Apply
& $verify -SetupExe $setup -Operation Upgrade -Apply
```

The above commands perform real operations. Run one at a time; do not issue a second operation while the first is active. For an observable backup/restore data exercise, create a controlled test document in the Debug `documents` directory before Backup, modify only that document after Backup, and compare it to the original after Restore. The production backup and restore authorities verify bytes; the runner does not manufacture user data. No financial transaction is needed. Use `-ContainerRuntime podman` if required; the default is `docker` for install or upgrade. Recovery uses the selected slot's existing registered runtime.

## Install path

Use an empty Debug slot to verify new installation. Do not remove an occupied slot manually. On an occupied slot, the runner refuses Install unless `-AllowFreshInstall` is explicitly supplied; the normal fresh-install path then archives the existing tree. This is intentionally **not** part of an automatic recovery cycle because it replaces the active user's data. Only authorize it if you want that behavior.

```powershell
& $verify -SetupExe $setup -Operation Install -Apply
# Explicitly authorized fresh replacement of occupied Debug only:
# & $verify -SetupExe $setup -Operation Install -Apply -AllowFreshInstall
```

Restore into an empty slot selects the existing install-and-portable-recovery behavior automatically. It still must pass the production portable eligibility checks. No separate UI option is added.

## Executable contract and evidence

The runner passes `/VERIFYDEBUG /VERIFYOP=<install|upgrade|revert|backup|restore> /VERIFYRUN=<12 lowercase hex characters> /VERIFYRUNTIME=<docker|podman>`. It supplies the backup path as a process environment value (`MC_SETUP_VERIFY_BACKUP_PATH`) rather than interpolating arbitrary paths into the Setup command line. The optional `/VERIFYFRESH` authorizes an occupied-slot Install. Verification flags are explicit; unattended execution without a selected operation is refused. They bind to the Debug slot and a new short isolated package directory under `~/.mcv`. The ordinary interactive `/VERIFYDEBUG` verification path still works. No release approval is produced.

The setup callbacks set the operation selection, skip choice pages, keep the live installer detail window, execute the ordinary NSIS sections and recovery preview/apply logic, and emit a success receipt only at the normal completion callback. The runner waits with the existing ten-second heartbeat and no installation deadline. It checks executable integrity, the exact operation receipt, real installed identity, upgrade state/preservation, new recovery reports, and the existing native installed verifier as applicable. Backup verifies its snapshot and does not start an installation that was previously stopped. Setup reports are retained under `runtime/reports/setup-path-verification/`. The underlying recovery logs and journals remain in their existing locations.

Verification-mode invocation tests actual operation paths, not the manual GUI radio-button interaction. Native NSIS compilation, native command dispatch, and actual Setup.exe acceptance on Windows remain required. Do not claim release certification based solely on the static or fixture tests.
