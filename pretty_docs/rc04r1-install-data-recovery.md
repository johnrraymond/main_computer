# RC04R1 — Installation-local backup and restoration

These are permanent commands, not a new application. Run from the source checkout (not the target install tree). Select `--mode debug`, `--mode safe`, or `--mode unleashed`, or use `--root` for the exact managed slot when multiple installations have the same mode. Preview commands do not stop the target or alter its state; command reports are still written. No financial transaction is submitted by these commands.

```powershell
python -u -m tools.install_recovery_smoke
python -m tools.install_backup --mode debug --destination D:\Backups --check
python -m tools.install_backup --mode debug --destination D:\Backups
python -m tools.install_restore --mode debug --backup D:\Backups\backup-<id>
python -m tools.install_restore --mode debug --backup D:\Backups\backup-<id> --apply
```

Use the actual backup directory returned by the backup command. `--apply` explicitly authorizes replacement of the selected data owners, including deletion from the active tree of files not present in that backup. Those displaced files are retained in the local recovery directory. Backup leaves an originally stopped installation stopped; otherwise it uses the existing installed stop and start launchers and verifier. Restore starts and verifies after a successful commit. A failure after startup is reported without automatically undoing state that the newly started installation may have written.

## Storage ownership and limits

| Owner | Path relative to install root | Policy |
|---|---|---|
| Legacy and candidate document drafts | `runtime/document_editor_drafts`, `runtime/mcel_document_candidate_drafts` | Restore; portable |
| Default spreadsheet library | `runtime/onlyoffice/workbooks` | Restore with ordered-save authority checks; portable without old callback grants |
| Additional conventional user folders | `documents`, `spreadsheets` | Restore; portable |
| Runtime configuration | `runtime/main-computer-runtime.json` | Same-install restore only |
| Navigation export receipts | `runtime/mcel_navigation_receipts` | Restore only if all logical receipt rows match current authority; run existing owner migrations on staged data |
| Legacy revision history and revision service registry/groups | `revision_control`, `runtime/revision-service` | Private snapshot; retained live on restore |
| Requester spend ledger | `runtime/requester_spend.sqlite3` | Private snapshot; retained live on restore |
| Installation-local SLH, worker and other private state | `runtime/state` | Private snapshot; retained live on restore |
| Local worker credentials and repository settings | `.main_computer`, `worker_multisession_keys.json`, `.main-computer` | Private snapshot; retained live on restore |

This is not full-system disaster recovery. The shared user-profile Identity/Worker/SLHApp stores, gateway authentication/TLS, remote ledgers, Gitea repositories, WSL, Docker volumes, external instance roots, custom workbook libraries, websites and unregistered paths are not backed up. Other owners need separate authority-aware recovery; never restore a historical spend/identity/SLH database by copying these snapshots into production. A custom workbook root supplied in the caller environment is refused. The commands cover the default install-local library, not an arbitrary externally configured library. No backup is claimed to cover unknown paths. A live backup is not supported; SQLite files must be closed/checkpointed (no WAL, SHM or rollback-journal sidecar), validated and stable across the cold copy. No live database journal is removed or checkpointed by force.

Backups are directories protected by the existing authentication ACL helper, not encrypted archives. Use a trusted NTFS destination, preferably on another protected drive; administrators and disk-level access are not cryptographically excluded. Do not send backups to untrusted recipients. File bytes and directory inventory are verified, not signed against malicious modification by an authorized backup writer. Junctions, symlinks, hardlinked files, unsafe names, case aliases and package-path collisions are refused.

## Portable restore

`--portable` with `--apply` restores the registered portable document owners only into a clean installation. It does not restore secrets, configuration, receipt authorities or ordered-save grants. Both source and target receipt histories must be empty; nonempty histories need explicit reconciliation. The backup must be accessible in a private directory under the authorized restoring Windows account; a different account's ACL cannot be silently bypassed. This is not a bare-metal or cross-machine credentials migration.

## Interrupted operations

The existing installer lock and `upgrade-pending.json` startup guard are reused. The journal and staged/displaced data live under the existing sibling `.main-computer-install-archives/<slot>/data-recovery-<id>` directory. Do not manually delete a lock or startup marker. If a process died before commit, inspect and then run the same restore command in recovery mode:

```powershell
python -m tools.install_restore --mode debug --recover
python -m tools.install_restore --mode debug --recover --apply
```

This reverses interrupted pre-start data swaps after checking preserved inventories, or releases an interrupted backup operation. It does not perform a software downgrade or a post-start database rollback. It refuses active installer/restore ownership, mismatched journals, and ambiguous or changed preserved files. No prior data or partial backup is automatically deleted. Retention is a separate follow-up.

## Acceptance

The smoke command executes the real storage core and CLI entrypoints against temporary managed installation fixtures. It uses a substitute lifecycle for the disposable fixtures, not running Dev/Debug. The tests cover an older backup migrated to an appended revision, legacy adoption, lost/corrupt files, refusal to rewind receipts or callback journals, failure after a directory swap, real abrupt child-process termination during backup and restore, repeat restore, clean portable restore, identity/authority preservation, isolation, sidecar refusal, and the existing installer/migration regression suites. Reports include JUnit, console log and consolidated result under `runtime/reports/install-recovery-smoke`.

Native Windows ACL, installed stop/start, and live post-install verifier behavior still require acceptance on the actual installed Debug lane. Do not conduct a destructive restore rehearsal against live user data until the backup scope has been reviewed. Backup/restore of shared external authorities, software rollback and retention are not implemented by this patch.
