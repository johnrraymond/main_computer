# RC04 — Managed Windows software upgrade

## Setup workflow

The existing Setup.exe mode page is followed by an existing-installation page only when the selected managed slot exists. Upgrade is selected by default. Fresh software installation retains the previous tree through the existing archive-and-move path; it does not erase shared/external accounts, storage or service data. Cancel exits without replacing the selected slot. For a new slot, Setup skips the existing-installation page. After the user confirms Upgrade or Fresh, the Python bootstrap validates the selected managed root and its gateway ownership, calls the installed stop_v2.bat --no-docker when necessary, and checks that the target listeners and owned processes have exited. Foreign or unverified listeners block replacement; Dev is never stopped to upgrade Debug. The stop process has no overall timeout. No stop takes place during builder preflight, compilation, or cancellation. Choose the previously configured Docker/Podman runtime when upgrading.

An upgrade builds a new package tree beside the selected slot. It inventories the shipped files, copies the user-owned files from the stopped old tree, preserves directory ACLs and file DACLs on Windows, and compares SHA-256 contents. It then uses the existing verified archive-and-move operation, publishes the new tree at the original location, provisions a new mode-local Python environment, and regenerates the launcher and gateway registration. The prior venv, external instance state, gateway secrets and authentication authority are retained. Old generated process-control records are not restored into the new active tree. No WSL reset, data purge, financial replay, or service-version certification is part of the upgrade.

First migration from older packages: an exact historical package file inventory was not recorded. Changed or retired files in legacy software trees are kept in the full recovery tree, and their paths are listed in the upgrade journal. User-owned state outside those software trees is carried forward; the mutable runtime configuration default is preserved. Review the legacy archive list if you placed user documents inside program/source directories. Subsequent installs write an inventory and refuse modified package-file and user-file collisions instead of overwriting local changes. This is software upgrade preservation, not a general full-system backup. External databases and services are not copied, and database schema/downgrade compatibility is not established.

## Maintainer acceptance

Leave Dev running. Debug can remain running until the installer confirms the upgrade. Run the existing builder from the working checkout:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\build-main-computer-nsis-installer.experimental-v7.ps1 -VerifyDebugInstall
```

Select Upgrade and the existing container runtime. The maintainer harness checks the existing archive, the chosen install action, and the carried data hashes before starting the new installation. It then executes the normal installed launcher and the existing TLS/authenticated post-install verifier. No overall timeout is imposed on the interactive installer or startup wait. Reports retain the upgrade journal path and installed verifier receipt. Ordinary Setup still leaves startup to the user.

## Interrupted upgrade (before startup only)

The durable journal and `upgrade.active` marker are under the existing sibling `.main-computer-install-archives/<slot>` directory. The in-progress installed tree has an `upgrade-pending.json` marker; the updated launcher refuses to start that incomplete tree. If the bootstrap fails after the old tree was moved, leave both trees in place and inspect the recovery plan from the working checkout:

```powershell
$debug = "$env:USERPROFILE\.main-computer-tools\installs\main_computer_test-test-debug"
python -m tools.install_upgrade_recovery recover --root $debug
```

If the plan identifies the expected old tree, the installer process has exited, and the selected domain is stopped, explicit recovery is:

```powershell
python -m tools.install_upgrade_recovery recover --root $debug --apply
```

The recovery command requires the active journal, verifies the preserved state, quarantines the unfinished tree, restores the prior tree and prior gateway/installation metadata, and never deletes the failed tree or rewinds external user data. A completed install that has crossed the startup boundary cannot be downgraded with this command. If post-install verification fails after startup, the maintainer report identifies the retained recovery point, but automatic live rollback is deliberately not enabled. It requires state compatibility and migration/reconciliation rules; do not restore a historical database blindly. Arbitrary process interruption during recovery itself has not been certified; preserve the journal and both trees if recovery is interrupted.

## Verification boundary

The unit/integration tests run in disposable filesystem fixtures and exercise byte preservation, archive/move, user-data collisions, modified package refusal, pending startup guard and pre-start restoration. The actual Windows installer UI, ACL copying and installed upgrade still require native acceptance. This patch does not implement a standalone backup/restore UI or post-start database rollback and does not grant release approval.
