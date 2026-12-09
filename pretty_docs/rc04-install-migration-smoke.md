# RC04M — Installation migration contract smoke

## Purpose

Prove the data-revision mechanism independently before wiring it into Setup.exe.
This is an isolated prototype of one store-owner migration adapter, not a new
production database or a full-system recovery mechanism. It runs on real SQLite
files under a temporary directory. It never opens installed application state,
wallets, shared services, Docker, WSL or external networks. It uses only Python's
standard library. Source changes are additive; RC04/RC04A are not overwritten.

```powershell
python -u -m tools.install_migration_smoke
python -m pytest -q --confcutdir=tests tests/test_install_migrations.py
```

The smoke command prints each check, expected versus observed failure evidence,
child process exit status and report path. Reports are under
`runtime/reports/install-migration-smoke`. A nonzero exit means a failed check.
The same scenarios run under pytest. All writes other than the report go to
fixtures that are deleted on ordinary completion.

## Contract being tested

- A fresh install starts at data revision zero and runs the complete ordered
  migration chain to the selected supported revision.
- An upgrade reads durable per-store history and applies only missing revisions;
  skipping software releases does not skip data revisions. Appending later
  revisions leaves old migration identities and checksums immutable.
- The current data revision is not the Main Computer product version. Each
  persistent store may have its own migration lineage, even when multiple
  product releases use the same schema.
- Each migration has an explicit revision, name, SQL statements and read-only
  validation checks. SQLite schema/data changes and ledger rows commit together.
  A failed check, SQL error or process interruption must leave the former state
  intact. Repeated invocation at the current revision verifies the current
  checks without replaying the changes.
- An unknown nonempty legacy store, altered history, missing revision or
  unsupported downgrade is refused. A restored older executable cannot be
  assumed compatible with a newer data revision.

The append-only example registry in the smoke module is synthetic. It creates
fixture documents, preferences and metadata, extends the schema through three
revisions, then demonstrates appending a fourth revision. Both clean creation
and upgrading converge to the same schema. The interrupted-migration scenario
launches a child process and deliberately exits after an uncommitted migration
step. The parent verifies that the original SQL state survived, then retries.

## Integration boundary (not implemented in this patch)

The next production step is to inventory actual store owners and existing
migration entrypoints (including SLH and Gofer). Assign each persistent store a
verified baseline/adoption rule and an ordered owner-maintained migration chain.
Do not pretend the fixture registry describes the application's actual data.
Invoke the common migration coordinator from the real installer after target
shutdown and verified recovery-point creation, before any upgraded software
starts. First installation invokes that same coordinator on new stores. No
pending migration is a verified no-op. Keep existing install recovery journals
and post-install verification; do not add a parallel installer.

This adapter only proves single-SQLite-store transactional rollback before
commit. Multiple databases, filesystem stores, external authorities, committed
schema rollback, backup/restore compatibility and actual NSIS first-install /
upgrade integration remain unverified. Store-specific consistency, exclusive
ownership and recovery protocols must be established before using this on live
data. Do not reset financial history or automatically reverse external effects.
