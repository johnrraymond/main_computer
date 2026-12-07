# RC04I2 — Setup lifecycle integration

Setup.exe is the entry point for installation and recovery. The current NSIS
mode page remains the authority for selecting Unleashed, Debug or Safe.

## Operation selection

For an existing slot: upgrade, revert, backup, same-install restore, portable
restore to a clean target, fresh installation, or cancel. For an empty slot:
install, or install followed by portable restore. The latter installs the
software first; declining or failing restoration leaves the installation in
place. No backup is applied as part of a normal upgrade.

Maintenance operations use a temporary unpacked copy of the Setup payload,
not a replacement of the existing installation or persistent Setup package.
They skip host provisioning and shortcut changes. The wrapper resolves the
selected slot's registered, mode-local Python executable, refuses redirected
paths, and calls the recovery modules packaged with this Setup from outside
the installed tree. Existing recovery authorities remain the only mutation
owners; their compatibility, locking, migration, stop/start, ACL and integrity
checks are unchanged. The old command-line entry points remain available.

Backup uses a destination folder; restore uses the backup folder containing
manifest.json. Setup displays the read-only preview in Details and requires
explicit confirmation (No is the default). A one-use approval ticket binds the
mode, exact root, operation, selected path and install-record digest, plus the
backup manifest or upgrade journal digest as applicable. Apply re-runs the
production owner's preflight. This is a UI consistency check, not a replacement
for the recovery owner's concurrency and integrity checks.

Full backup/restore remains limited to registered install-local owners and
same-install authority policies. Portable restore transfers only registered
portable documents and workbooks into an eligible clean target. External
libraries, shared identities, machine credentials, containers, external
repositories and remote financial state are not portable. Backups have native
access protection, not encryption. Prefer separate storage for disaster recovery.

## Diagnostics

Recovery-only operations project selected stage progress into the same NSIS
Details window, including a 10-second heartbeat when silent. Unfiltered CLI
output and its normal JSON report are retained in a unique private directory:

    %USERPROFILE%\.main-computer-tools\setup-recovery\<run-id>\command.log
    %USERPROFILE%\.main-computer-tools\setup-recovery\<run-id>\runtime\reports\install-recovery\*.json

The directory is shown in Details. Preview and apply are separately recorded.
Exit 0 indicates success; failures or refused operations abort Setup, and No
cancels the operation. Setup's `/VERIFYDEBUG` path remains installation-only;
recovery must be tested by opening the ordinary Setup.exe.

## Acceptance

Run the focused tests before building the ordinary Setup.exe:

    python -m pytest -v --confcutdir=tests tests/test_installer_recovery_integration.py tests/test_installer_live_bootstrap_output.py tests/test_windows_nsis_installer_v7_host_requirements.py tests/test_install_gateway_listener_scope.py

The new suite exercises real disposable data backup, restore, portable restore
and software rollback, with only service lifecycle/metadata external test
fixtures. It also tests cancellation, stale approval, progress filtering, the
NSIS branch structure and the registered Python bridge. The native Windows
NSIS test compiles the actual generated definition with a minimal test payload.
A full live acceptance uses the ordinary built Setup.exe: choose Debug, backup
to an independent folder, modify a disposable test document, then reopen Setup
and restore the selected backup. Avoid unrelated work between backup and
restore: the operation restores registered data scopes, not one selected file.
Confirm the recovered bytes, preserved displaced bytes, and healthy Debug
startup. Do not claim live GUI acceptance merely from the disposable tests.

Local verification: 119 passed, 5 skipped in the combined integration and
recovery suite. Native Windows NSIS and PowerShell verification is outstanding.
