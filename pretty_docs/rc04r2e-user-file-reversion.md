# RC04R2E — User-file reversion

Upgrade and revert are distinct from restoring a historical data backup. A
revert selects the previous software, carries compatible current user files,
restores the verified pre-upgrade version of an incompatible registered user
file when one exists, and leaves newer bytes in the displaced installation.
A file created after the upgrade has no historical fallback and is deferred.
Deletion after upgrade is respected; historical files are not resurrected just
because the earlier tree contains them.

## Commands

From the maintenance checkout:

```
python -m tools.install_revert --mode debug
python -m tools.install_revert --mode debug --apply
```

`install_revert` invokes the existing rollback authority; the old command
remains supported. Preview is read-only, package/authority preflight only;
per-file compatibility decisions are made after the selected lane is stopped.
The apply report includes `deferred_user_files` with file paths, revisions,
original and newer hashes, and a `displaced` recovery tree location. Existing
interrupted-rollback recovery commands and shared lifecycle lock still apply.

## File contract

`main_computer/install_user_file_contract.json` is part of the installer
manifest. `bootstrap/user_file_lifecycle.py` registers portable file owners.
An owner supplies a scoped extension, recognized revisions, the release's
write revision and readable revisions, a format validator/revision detector,
a forward conversion and a semantic witness. Forward conversion runs only on
the staged copy and must preserve the witness. The pre-upgrade source is
verified and moved intact before publication. Contracts are checked against
package inventory and build manifest. No arbitrary archived Python executes.

No existing ordinary document format has been demonstrated to require a new
migration; consequently the shipped portable file owner registry is empty.
Ordinary unregistered files continue to be carried as before, NOT certified
by a generic version detector. Register actual format owners when changing
their storage formats; do not declare a new revision without its implementation
and tests. Disposable tests register a test-only format, never deployed.

The file selection mechanism is limited to explicitly registered portable
scopes; hidden metadata, SQLite and transactional authorities are excluded.
For a workbook with an ordered-save journal, byte changes are refused until
its owner supplies a coordinated migration. Existing receipt migration,
identity, unknown database compatibility, and external authority gates remain.
Reverse conversion of ordinary files is not required or attempted by this patch.

## Re-upgrade

The active tree records pending deferred work in
`runtime/install-lifecycle/deferred-user-files.json`. It references committed
rollback journals and verified displaced bytes. The next compatible upgrade
reads and validates the index; if the fallback has not changed, it reactivates
the newer bytes at the original path. If the fallback was edited or deleted,
recover the newer bytes under a separate `.recovered-<rollback-id>-<n>` filename
without overwriting or resurrecting the original path. Incompatible intermediate
upgrades retain the deferred index. Reactivation occurs in staging before
publication and is recorded in `user_file_receipt`; the original displaced
tree remains protected. Do not remove deferred archives or their journals.
The index is maintained by installers implementing this protocol; older
installers are not certified to reactivate it. Independent data backups are
not a full backup of the deferred archive chain.

## Acceptance

`python -u -m tools.install_recovery_smoke` runs disposable tests; no resident
installation is modified. The added cases exercise real upgrade staging,
rollback staging, later upgrade, edits/deletion while reverted, intermediate
incompatible upgrade, legacy portable contract absence, failed migration,
corrupted archive refusal, interruption recovery and authority exclusion.
The real Debug installer cycle remains the separate RC04R4 acceptance gate.
