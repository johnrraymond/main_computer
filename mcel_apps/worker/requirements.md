# Worker — canonical MCEL application

`application.js` is the sole native semantic application source; generated composition is the layout authority. A bounded local-only observer projects existing Worker settings, runtime and network destination. The only navigation destinations are Hub Choice, Worker, and Requester. Hub Choice contains exactly six mutually exclusive radio choices: None, Mainnet, Testnet, Local Test, Local Dev, and SLH/SEH. Selecting SLH/SEH reveals a separately configured managed SLH/SEH HTTPS Hub endpoint. Choosing a Hub radio saves the selected Hub through a bounded settings update; saving the endpoint is a separate consequential operation using a single allowed settings key. Only explicitly requested operations have consequential authority. Identity selection does not enroll or authenticate a device. The signed enrollment bridge is request-only: the selected LMS identity requests Worker admission to the local SLH or an already paired direct SLH / SEH endpoint, and the Worker observes Pending / Denied / authenticated role from the organization authority. The Worker never offers an administrator credential input, key redemption, or direct approval. The separate SLH administrator application owns authorization. A verified login receipt is not proof of a persistent managed Worker connection. The canonical Worker UI is permanently selected with no legacy application rollback; live approval acceptance remains a separate requirement.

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

```mcel-use-case
id: worker.use-case.observe
app: worker
status: specified
type: roadmap-use-case
primary_object: WorkerSession
user_goal: See current destination, runtime and policy from a local, non-mutating observation.
acceptance: No Hub probe, signed connection, wallet, SLH admin privilege, or enrollment is performed.
```

```mcel-region
id: worker.region.generated
app: worker
status: specified
region: Generated Worker workspace
role: generated-application-surface
responsibility: Generate a three-destination navigation rail, Hub Choice radio workspace, conditional SLH/SEH endpoint form, Worker policy workspace, Requester context, and supporting observations from semantic states and intents.
```

```mcel-requirement
id: worker.requirement.authority
app: worker
status: specified
aspect: authorization
object: Worker destination and enrollment authority
type: safety
requirement: An SLH destination does not verify the identity, an authenticated session, or a registered Worker.
acceptance: The observer reports SLH enrollment NOT_VERIFIED; the port refuses undeclared operations.
```

```mcel-intent
id: worker.intent.select-destination
app: worker
status: specified
intent: Select Worker destination
risk: remote-mutation
requires: An explicitly selected observed destination and requested ring.
produces: Typed destination receipt and refreshed server observation.
```

```mcel-acceptance
id: worker.acceptance.candidate
app: worker
status: specified
requires:
  - Valid generated P3 composition with no authored Worker HTML layout
  - Typed Worker capability boundaries for read, destination, policy, and a single-field SLH target update; destination selection, disconnect, policy save, SLH target save and enrollment request declare mandatory confirmation
  - Structural read-only observer and request/status-only enrollment capability declarations; no Worker approval authority
  - Behavioral local-only non-mutating observation, credential and private-key redaction, and request-only enrollment are verified by worker.acceptance.canonical-surface; the SLH notebook owns approval
  - Structural package acceptance is distinct from behavioral and live acceptance
```

```mcel-finding
id: worker.finding.cutover
app: worker
aspect: evidence
severity: info
desired_behavior: Keep native promotion and signed enrollment implementation distinct from live approval and managed registration verification.
status: open
problem: Native Worker is promoted; the signed enrollment bridge is implemented, with live approval and managed registration requiring distinct verification.
```
