# BC02D3 — Persistence, artifacts, versioning and cold recovery

Status: isolated implementation and functional qualification. This tranche follows BC02D2; production routes remain untouched. All 192 contracts remain accounted for. The accepted execution API, Conductor worker and previous native binding drivers remain intact. This is not a replacement for the installed persistence, revision, backup or settlement authorities.

## Binding inventory

| Endpoint | Mechanism | Contract boundary |
|---|---|---|
| E85 | Disposable SQLite record transaction | Scoped record identity, compare-and-set revision, receipt and replay in one commit. |
| E86 | Native DockerExecutor upload + disposable SQLite artifact commit | Validate staged bytes and declared digest/size/media; atomically persist immutable bytes and receipt. No container execution. |
| E88 | Disposable SQLite multi-record transaction | Trusted fixture-issued change set, expected transaction revision and per-record compare-and-set; rollback on conflict or abrupt loss. |
| E89 | Disposable SQLite version history | Append-only artifact revisions from pinned native staged bytes; exact base, no head rewind. Not Git or FoundationDB. |
| E94 | Existing navigation receipt `publish_once` primitive | Verify pinned historical bytes; separately materialize and read them through the API. Current head unchanged. |
| E95 | Native `data_recovery.inventory`, `snapshot`, `verify_sqlite` | Export current heads under the fixture transaction lock; produce cold SQLite record database and binary files; compare verified native inventory. |
| E96 | Native recovery inventory and snapshot | Restore only a verified backup into a separate, empty, trusted fixture target with exact plan and owner-issued approval. |
| E97 | Native recovery inventory and SQLite integrity | Verify restored files against the immutable retained inventory; reject corrupted bytes even when SQLite is structurally valid. |
| S16 | Native recovery inventory | Pin backup and target; report occupied target as conflict without changing target contents. |

The composed surface also implements durable S08/S09 staging reservations, E87/S10 object and historical reads, E13/E16 completed persistence job and receipt lookup, and S01 combined scoped execution/persistence listing. Legacy executor output grants remain available through the prior adapter. Persistence jobs execute synchronously within the bounded disposable request; they are not submitted to a second production scheduler.

## Authority and semantics

- The generic record/artifact ledger is a new bounded fixture implementation, not an incumbent FoundationDB binding. It uses standard SQLite transactions, following the established durable intention pattern. Separate per-principal databases enforce fixture ownership. Each mutation commits its record/version, receipt (when required), and replay result together. A same-key changed request is rejected, even across replacement HTTP services. Replayed receipts describe a past verified effect, not a new verification of current bytes.
- Object versions are immutable within the admitted API. E85 records have `record-` IDs and a fixed owner-issued collection reference. E86 publishes one immutable artifact per stored upload; E89 adds versions using exact current base and a stored upload as its changes reference. E88 uses a trusted provisioned bounded list of changes, not arbitrary authority paths. Receipt identifiers and job identifiers are server-generated.
- E94 reconstructs a version into a separate read-only-in-API artifact. E95 backs up **current heads only**, not full version history, intentions, replay records, receipts, credentials, revision repositories, external databases, Docker volumes, or financial state. The isolated backup manifest is retained in the fixture control database and binds the current-head references to native file inventory. It is not the installed backup schema or a portable backup product. The copy of the dataset contains a cold record database and artifact files.
- E96 never replaces an existing target. The owner provisions an opaque target and approves an exact plan. No user-provided path, real installation, restore approval or remote credential is accepted. E97 fresh verification requires a new intention key; replay of a prior key returns its immutable historical observation. E97 verifies native hashes, inventory, and SQLite consistency, not application-level installation migrations.
- Physical copy or staging may leave inaccessible private orphan files if a process dies before the DB commits. No successful receipt is published for an uncommitted operation. Native uploads and file materializations have resource bounds. A partial restore occupying its target is refused rather than overwritten or automatically retried. General crash-reconciliation for these file effects is not claimed. All test roots are disposable; no network services, real data or Docker runtime required.

## Acceptance

Run from repository root after BC02A, B, C, D and D2:

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_backend_completeness_bc02b.py `
    tests/test_backend_completeness_bc02c.py `
    tests/test_backend_completeness_bc02d.py `
    tests/test_backend_completeness_bc02d2.py `
    tests/test_backend_completeness_bc02d3.py `
    --junitxml=runtime/reports/backend-discovery/BC02D3-unit.xml
python -u -m tools.backend_completeness_bc02d3 qualify --admit-disposable
```

The new driver exercises nine BC02C scenarios over real HTTP, reads native upload files, SQLite data, retained receipts and physical backup/restore files independently; E88 additionally terminates a separate process inside a transaction. All cases include malformed, unauthenticated and denied requests with no observed fixture mutation. Extra tests exercise concurrent replay, conflicting paired writes, restart of staging adapter, corruption, cross-principal scope, restore approval, existing target collision, mixed job listing and fail-closed unsupported endpoints. Previous qualified scenarios are rerun using their established drivers, not falsely claimed to have run through a new production dispatcher. The extra composition tests cover the new surface. Reports are retained below `runtime/reports/backend-discovery/BC02D3/`.

Expected accounting on the full Windows checkout: 33 defined bindings, 32 isolated accepted, E114 unverified, 148 reconciliation required, 7 extension required, 4 conditional. 156 mandatory contracts remain blocked. No production mounting or production admission.

## Remaining work

E90 cross-store synchronization, E91 concurrent edit resolution, E92 durable subscriptions and E93 conditional collaborative sessions remain unavailable. Do not bind them to generic copies or fabricated events. Production integration must reconcile the existing document/workbook, game project, executor, revision/Gitea and external state authorities. Determine actual FoundationDB transaction coverage, ownership, locking and credential boundaries before using it. Production backup/restore stays under its established installer lifecycle and explicit approval; do not generalize the fixture snapshot into a real installation restore. Recurring scheduling, cancellation, genuine checkpoint recovery and remote execution also remain open from BC02D2. The next planned tranche is BC02D4: intelligence, knowledge and sessions.
