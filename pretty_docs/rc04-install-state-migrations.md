# RC04M2 — Production installation migrations

## Governing law

A package release version and a persistent store's schema revision are different concepts. The existing installer owns software installation and upgrade. Store owners declare immutable, contiguous migrations, while the common SQLite migration authority owns execution, transactional validation and the durable revision ledger. First installation initializes revision zero through the current revision. Upgrades apply only missing revisions. Legacy adoption is explicit and requires the owner's exact known baseline; an unknown schema is not a fresh database. Unsupported downgrades and edited history are refused.

The installer invokes the registered owners before creating a first-install launcher and, for an upgrade, on the verified staged copy **before moving the old installation**. A failed staged migration leaves all original stores and the old software untouched (the selected installation has already been stopped). The installer reports the failing owner and path and retains the staging directory and its migration receipt. A failed new/fresh migration retains the pending marker and blocks the normal installed start/restart path. No automatic post-start database downgrade is authorized.

## First production owner

`main_computer/navigation_receipt_migrations.py` owns the existing Chat Console -> spreadsheet export receipt ledger. Its actual storage is `runtime/mcel_navigation_receipts/<library-path SHA256>/exports.sqlite3` within the selected installation. The owner uses the same path calculation as the application. The default or configured workbook-library scope is initialized on first install; existing recognized scopes are migrated on upgrade. External workbook directories are not opened or written by the migration dispatcher. The existing request handler uses this owner for initialization; read-only lookup of a recognized legacy v1 store does not perform writes. Existing tracked runtime lookups use read-only schema and history validation rather than repeating full migrations or integrity scans.

Revision one establishes the exact existing `exports_v1` schema and migration ledger. The known legacy `CREATE TABLE IF NOT EXISTS` statement is accepted only with the original schema and no additional user schema objects. Every receipt row, including pending workbook and metadata bytes, has a canonical content witness before and after migration. Migration does not execute pending operations. The install-local databases use SQLite DELETE journal mode. Installation refuses a present rollback/WAL sidecar or unexpected journal mode; recover that stopped database through its owner before retrying. Other persistent stores are **not yet registered**: wallets, authentication, requester spending, SLH, external stores, Docker and WSL are not migrated by this patch. No money or pending work is replayed. Existing data outside the first owner remains protected by the earlier RC04 preservation mechanism where applicable.

## Evidence and recovery boundary

The migration receipt lives at `runtime/install-lifecycle/migration-receipt.json`. It records owner, relative path, original and resulting SHA-256, revisions, applied/adopted steps and row witnesses, not raw rows. The installed manifest binds its digest. During an upgrade, the full receipt is also bound into the existing upgrade journal; the original archive retains original hashes and each authorized migrated file must match its verified result. Unrelated carried files retain the ordinary identical-byte check. The maintainer verifier checks migrations before startup. The post-install verifier checks the receipt binding and current schema/history after startup without requiring runtime user data to remain unchanged.

The dispatcher currently targets only installation-local SQLite stores. Support for different storage engines or external shared authorities requires an explicit owner and its consistency/recovery protocol. Future changes to receipt schema append a revision in the owner registry. If a future revision legitimately changes row representations, the owner must define a version-aware semantic preservation witness rather than simply suppress verification. Full backup/restore and post-start rollback remain separate outstanding requirements.

## Maintainer acceptance

From the working repository run:

```powershell
python -m pytest -q tests/test_install_migrations.py tests/test_install_state_migrations.py tests/test_managed_install_upgrade.py tests/test_mcel_durable_export_receipts.py tests/test_post_install_verification.py tests/test_post_install_domain_tls.py tests/test_windows_nsis_installer_v7_host_requirements.py --junitxml=runtime/reports/install-migrations/RC04M2.xml
```

A split-export-only checkout may omit the independently composed hardened OnlyOffice deployment payload required by `test_actual_source_manifest_inputs_exist_and_survive_install_filter`. Do not treat a missing packaged asset in a real installer as a success.

Leave Debug running and execute the accepted one-command maintainer build/upgrade:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\build-main-computer-nsis-installer.experimental-v7.ps1 -VerifyDebugInstall
```

Choose Upgrade and the same previously configured container runtime. No manual shutdown. Expect `MC INSTALL MIGRATIONS PASS`, `MC INSTALL MIGRATION VERIFY PASS`, and the new `install-migrations` check in the installed verifier receipt. Native first-install verification should use a genuinely unoccupied managed installation slot, not a destructive reinstall of a user's existing instance. The disposable tests exercise first install and later revisions without touching the running installations. The earlier RC04M smoke still runs unchanged, including the subprocess crash and retry case.
