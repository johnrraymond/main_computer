# MCEL Worker requirements registry projection

The package requirements and compiled application define the Worker surface. This projection enrolls the current implementation, not a certification claim.

```mcel-app
id: worker
title: Worker
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: fullApplicationSemanticReady
dominant_object: WorkerSession
primary_user_goal: Inspect and deliberately configure a local Worker, select a Hub, and manage Worker and Requester policy through explicit authorized operations without accidentally invoking credential or payment authority.
current_sources:
  - mcel_apps/worker/application.js
  - main_computer/mcel_worker_application.py
  - main_computer/web/applications/scripts/mcel-semantic-worker-ports.js
verification:
  - tests/test_mcel_worker_canonical_cutover.py
  - tests/test_mcel_worker_hub_navigation.py
  - tests/test_mcel_worker_wallet_compat.py
```

```mcel-acceptance
id: worker.acceptance.canonical-surface
app: worker
status: specified
requires:
  - All canonical route aliases select the generated Worker; no legacy rollback.
  - Hub Choice remains independent of Worker and Requester navigation.
  - Wallet and MSK operations require a matching active marketplace session.
  - No implicit enrollment, signing, funding or registration on navigation.
  - Local-only non-mutating observation excludes credentials and private keys; remote observation is refused, and an SLH destination alone does not establish enrollment.
  - Typed operations enforce destination, policy and single-field SLH target update boundaries; Hub Choice persistence does not modify the active session or wake the supervisor.
  - Enrollment is request-only through an observed identity and an admitted local or paired SLH/SEH target; reject unauthorized identities, operations, origins and forged enrollment receipts. Approval belongs to the SLH notebook.
  - Live approval, managed registration, employment and settlement require separate live acceptance.
```
