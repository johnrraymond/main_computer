# RC04R3 — Recovery inventory and conservative cleanup

## Operational use

Run from the development checkout or an installed version that contains these commands.

```powershell
python -m tools.install_recovery_inventory --mode debug
python -m tools.install_recovery_inventory --mode debug --backup-directory D:\Backups
```

Use `--root <exact managed installation path>` instead of `--mode` when there are multiple installations of the same mode. The report is written to `runtime/reports/install-recovery`. The inventory does not stop the installation, write to its data, or delete any artifact. It reads metadata and measures logical file bytes. A report with `inventory_status=INCOMPLETE` is not a complete storage inventory, even when the command itself succeeded. Filesystem allocation, compression, hard links and external backup locations can make actual disk usage or recoverable space differ. External backups are discovered from recovery journals and explicitly supplied directories, not from a whole-machine search. Backup content is not cryptographically validated by inventory; the restore authority performs that validation.

The inventory groups safety ZIPs, moved installations, recovery operation directories (including displaced state), journals, external backup directories and selected-mode Python environments. Referenced environments are annotated; environments without a known reference remain protected. Missing paths, unreadable entries and reparse points are reported rather than followed. Unknown artifacts are protected. A pending lifecycle operation disables cleanup admission.

## Explicit retirement

Only a superseded completed upgrade's safety ZIP can be admitted, and only if its uniquely associated moved installation still exists with every archived file byte-for-byte identical. The immediate predecessor and its ZIP are protected. The full historical trees, recovery journals, backup data, retained environments and ambiguous artifacts are never deleted by this command. A ZIP can be redundant as a payload yet still provide independent physical redundancy; removing it is an explicit operator choice, not an automatic retention policy.

Copy the exact `path` of a row marked `candidate-needs-verification`. Preview validates every ZIP member against its retained tree and rejects invalid paths, duplicates, changed contents, hard links and unsafe filesystem objects. The preview is not authorization.

```powershell
python -m tools.install_recovery_cleanup --mode debug --candidate "<exact candidate ZIP path>"
python -m tools.install_recovery_cleanup --mode debug --candidate "<exact candidate ZIP path>" --apply
```

Apply repeats admission under the shared lifecycle lock, repeats stream verification, checks file identities and records the intended deletion in a durable journal before unlinking the one ZIP. No wildcard or recursive deletion is supported. No service restart is needed. Do not run non-cooperating manual installers or edit recovery archives concurrently. Locking coordinates the managed lifecycle commands, not arbitrary processes modifying filesystem objects.

If an interrupted cleanup leaves its own active journal, inspect and release it using:

```powershell
python -m tools.install_recovery_cleanup --mode debug --recover
python -m tools.install_recovery_cleanup --mode debug --recover --apply
```

Recovery refuses a live PID or a different lifecycle owner's lock. It records whether the ZIP is present; it never retries deletion. A malformed or unowned lock must be investigated, not automatically removed. These commands report their current operation and a ten-second heartbeat without imposing an execution deadline.

## Acceptance and limits

```powershell
python -u -m tools.install_recovery_smoke
```

Includes inventory, actual duplicate ZIP retirement, explicit-path enforcement, corruption/refusal, hard links, junctions/symlinks, pending operation isolation, interrupted lock recovery and actual child-process exit after unlink. Uses disposable installations. Windows acceptance requires no skips.

This patch deliberately does not select a policy for destroying historical user data, backups or Python environments. Retiring those would change the available recovery points and requires a separate explicit retention decision and dependency proof. Actual installed Debug upgrade/rollback/restore and real archive inventory remain for RC04R4.
