# RC04R2 — Software rollback

This is an independently callable production script. It does not alter Setup.exe or add a UI. Run from the working source checkout, not the installed tree being replaced.

## Use

```powershell
python -m tools.install_rollback --mode debug
python -m tools.install_rollback --mode debug --apply
```

The first command previews the immediate predecessor identified by the installed upgrade journal. The second executes only after repeating the same preflight. `--root` selects an exact managed installation when the mode is ambiguous. `--journal` optionally identifies the journal, but it must match the immediate predecessor. The command report is under `runtime/reports/install-recovery`. Both preview and execution print flushed stage starts, completions, failures, file counts and the current file during hash/copy scans. A heartbeat names the active stage every ten seconds, including during a blocked filesystem operation or subprocess. This is observational only: no execution deadline or mutation of installation data is introduced by preview.

The command verifies the old build manifest and package inventory, retained interpreter/environment, installation identity, mode profile, gateway owner and migration receipts. It stops only the selected installed lane, then stages the older package with the latest user files from the current installation. It preserves the current migration receipt and its manifest binding. It never copies historical documents, databases, credentials, receipts or pending work back from the retained tree. The preserved prior venv is used at its original path; dependencies and shared services are not downgraded. Generated process records are excluded. The current complete tree is retained in `software-rollback-<id>/displaced` beside the existing upgrade archives. The older package remains intact. The normal installed launcher and post-install verifier run after publication. A startup failure is reported, not silently followed by a second destructive swap.

## Compatibility policy

The predecessor must have an RC04 migration receipt, package inventory, compatible launcher guard and retained upgrade registration. The migration engine, owner registry and navigation receipt owner source must agree with the current installed version and the executing command, except for Python UTF-8 BOM and universal newline encoding. Raw package hashes remain mandatory. Early admission compares the four contract files and receipts before the full package scans. It distinguishes absent predecessor contracts, missing files, damaged package bytes and changed implementation, prints the affected lane and paths, and refuses unsupported targets without stopping services. A changed executable contract is unproven compatibility, not proof that an inverse migration is required. Every registered receipt store is validated cold using the existing owner API, including scopes created since installation. Unregistered SQLite stores require matching historical/current SQLite schema, application ID and user version, with no live sidecars. This is a conservative initial compatibility gate, not proof of arbitrary application-level schema semantics. Shared/profile-wide and external authorities stay live and are not restored. Non-SQLite stores and remote-service compatibility are not independently certified. No inverse migration exists yet; incompatible changes fail closed, including rollback to pre-migration packages. A later owner-specific reversible migration can extend the compatibility policy. Never discard or rewrite migration history merely to make an older version start.

## Interrupted rollback

The operation uses the same `upgrade.active` interlock and installed startup guard as upgrade/restore. A private journal identifies stage, displaced tree and both metadata versions. Before commit, recovery returns to the displaced current software and its latest data, without deleting the failed tree. After commit, recovery retains the selected software; startup may have changed data. Do not manually remove markers or move directories.

```powershell
$debug = "$env:USERPROFILE\.main-computer-tools\installs\main_computer_test-test-debug"
python -m tools.install_rollback --root $debug --recover
python -m tools.install_rollback --root $debug --recover --apply
```

The explicit root works even if the installed directory is temporarily absent after a crash. An active process or mismatched journal/marker blocks recovery. A failed verification after startup is not an interrupted pre-start transaction; diagnose the retained current installation rather than automatically restoring historical state.

## Acceptance

```powershell
python -u -m tools.install_recovery_smoke
```

The existing recovery smoke now covers rollback as well as backup and restoration. Tests use real files, SQLite and directory renames; resident process lifecycle and external Windows gateway-policy writes are substituted by disposable fixtures. The real child-process exit is recovered through the same rollback core. Native ACL regression tests remain in the suite. This does not certify actual installed gateway switching or the retained Windows environment. Reserve live acceptance for the consolidated Debug campaign, using two migration-enabled compatible builds. No financial replay, release approval, or recovery-point deletion occurs.
