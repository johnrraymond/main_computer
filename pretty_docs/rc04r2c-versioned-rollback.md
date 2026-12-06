# RC04R2C — Versioned data compatibility and software rollback

The permanent command remains `python -m tools.install_rollback --mode debug`
(read-only preflight), with `--apply` for execution. No UI is added. Run the
existing `python -u -m tools.install_recovery_smoke` on disposable installations.

## Data contract

Each new package carries `main_computer/install_data_contract.json`, included in
both the critical build manifest and the installed file inventory. The owner
publishes its scope and semantic witness version, exact data revision, ordered
forward migration fingerprints, and registered reverse transition fingerprints.
A source implementation may change without changing its data contract. Package
integrity remains mandatory; code identity is no longer the compatibility test.
The installer checks the declaration against its own registry before migration.
When a migration owner changes, regenerate the declaration using
`python -m main_computer.bootstrap.install_data_contract`, then validate it with
`python -m main_computer.bootstrap.install_data_contract --check`. The contract
must be reviewed with owner changes; a declaration is not a proof that arbitrary
new application code preserves semantics.

The registered navigation-export-receipt owner currently has only revision 1.
A narrow historical bridge recognizes the exact RC04M2 shipped authorities
(with line-ending normalization for the historical fingerprints, raw integrity
verification still mandatory). This lets the current migration-enabled Debug
build be a rollback target after the next upgrade. Pre-migration and unknown
historical builds remain refused; nothing is patched inside a historical archive.
Adding an owner requires an explicit adapter; unknown owners and histories fail
closed. Unregistered SQLite stores retain the existing schema comparison check.

## Reverse transitions

A `ReverseMigration` registration binds the transition N -> N-1 to its immutable
forward migration checksum and supplies SQL, data-representability preconditions,
and postconditions. No reverse step is inferred from forward SQL. The owner
must supply a complete semantic witness and prove that information lost by the
schema transformation is regenerable or representable at the previous revision.
All steps, ledger changes, postconditions, witness checks and SQLite integrity
checks run in one transaction on the stopped, copied database. Failure discards
staging without changing the original installation. Production has no revision
2 or reverse migration yet: the index-addition/removal tests exercise the actual
receipt owner with a disposable revision 2. They also demonstrate unsafe
registered reversal refusal, no registered reverse refusal, and re-upgrade.

The preview validates declared revision compatibility and rejects unsupported
predecessors before full file scans. Actual stopped data and any data-dependent
reverse preconditions are checked during apply, not guaranteed by preview.
The script creates a new migration receipt for the target revision, binds it to
the target install and external registration records, and records separate
source/target data hashes before the directory swap. Crash recovery uses the
appropriate hashes for the original and transformed installations. User rows,
pending receipts, workbooks and credentials are not reverted to archived copies.
External authorities are not migrated or rewound. No automatic destructive
reverse transformation, pre-migration downgrade or financial transaction replay.

Native acceptance still requires two migration-enabled Debug builds. The current
pre-migration predecessor is not a valid test target. No rebuild is required
for the disposable regression harness. The existing final integrated campaign
will exercise the real installer, backup, rollback and restore workflow.
