# RC04I4 — Installed Debug setup functional acceptance

Requires RC04I2A and RC04I3. The runner consumes the exact existing Setup.exe;
it never invokes the recovery CLIs directly. Use the executable built with
RC04I3 or later. No rebuild is needed to add this host-side runner.

From the main_computer checkout:

```powershell
$setup = (Resolve-Path .\release_reports\installer-nsis-experimental-v7\MainComputer-0.1.0-Setup.exe).Path
python -u -m tools.verify_debug_setup --setup "$setup" --apply
```

The test uses the fixed managed Debug slot only. Close Debug application
windows and do not use Debug or run other setup/recovery operations during the
campaign. Have the selected container runtime available, sufficient free space
for two upgrades and retained recovery points, and approve any Windows host
prompts if needed. The script itself does not ask for further operation
selections or file paths. `--container-runtime podman` is also supported.

If Debug is absent, the runner first installs it. An occupied slot is not
fresh-replaced by default. To exercise all five operations in a single run
against an occupied slot, explicitly authorize fresh replacement:

```powershell
python -u -m tools.verify_debug_setup --setup "$setup" --apply --allow-fresh-install
```

This archives the old Debug installation and starts a fresh Debug installation
before the test. It deliberately does not restore the old data into the new
installation automatically. Use this option only if that is desired. When
reusing a single installer for install and upgrade, the two installed build IDs
can be identical; the report does not claim a distinct-version test in that case.
For a distinct-version upgrade/revert test, begin with a different supported
build already installed and omit the fresh replacement option.

Steps: create unique text document and CSV spreadsheet fixtures in the declared
portable owners; create a verified targeted backup using Setup; validate the
exact v2 owner list and fixture bytes in the backup; edit the document and delete
the spreadsheet; restore using Setup and verify both recovered originals and the
retained modified document; upgrade using Setup and verify the original data;
edit both files; revert using Setup and check the predecessor identity and
post-upgrade data; re-upgrade and check the upgraded identity and data again.
An unregistered runtime canary checks that the backup does not copy arbitrary
installation files. Remove only the known, verified fixtures from the active
installation after successful completion. Retain backups, displaced data,
archives and all diagnostics. On failure, stop before further stages, leave
fixtures and recovery points for investigation, and return a nonzero exit code.

The runner invokes the existing RC04I3 PowerShell path verifier for each
operation; it checks the exact Setup SHA-256, requires a fresh matching per-path
PASS report, and inherits its progress output. The consolidated report is under
`runtime/reports/setup-functional/<run-id>/report.json`. Each stage is persisted
as it runs. `all_five_paths_exercised` and `distinct_builds_exercised` distinguish
coverage; `PASS` applies to the exercised paths only. The backup is retained
under `~/MCBackups/debug-functional-<run-id>` by default; override the parent
with `--backup-directory`. The test does not deliberately change financial or
identity data and does not grant release approval.

This is a real filesystem fixture test, not a document editor UI test, a
portable recovery to another machine, or an incompatible-format migration
experiment. Disposable regression tests remain the evidence for the latter
migration case. Native executable integration requires the actual Windows run.
