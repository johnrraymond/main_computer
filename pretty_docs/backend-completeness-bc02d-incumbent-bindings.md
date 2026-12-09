# BC02D — Incumbent mechanism bindings and deficiency ledger

## Scope and status

BC02D extends BC02B's isolated HTTP surface with explicitly injected incumbent bindings. It does not mount new production viewport routes, admit services, or replace existing authorities. The BC02A contracts and BC02C scenario oracles remain unchanged. Mock and stub modes remain separate. No new Docker deployment is necessary.

The source baseline is the December 6 repository export plus BC02A/B/C. Source paths and hashes are reported from the repository in which the tool runs. A source path or a local qualification is not proof of production readiness.

## Implemented bindings

| Contract | Mechanism | Boundary |
|---|---|---|
| E30 | `executor_backend.resolve_executor_artifact` | Read a version-pinned output through an owner-issued fixture grant; no arbitrary URL or path fetch |
| E87 | Same | Pinned immutable object metadata; reject changed bytes |
| S10 | Same | Byte-exact content; verify digest |
| S08 | Adapter reservation | Bounded in-memory upload declaration; no publication or durable reservation claim |
| S09 | `DockerExecutor.save_upload` | Native upload storage; no Docker execution |
| P01 | `ConductorWorker.SUPPORTED_ACTIONS`, `discover_conductor_scripts` | Native action and script catalog; discovery is not approval |
| P02 | `ConductorWorker._action_dns_record` | `confirm=False` in reserved `.test` zone; no external provider mutation |
| S14 | `ai_control_profile_catalog`, `ai_control_prompt_catalog` | Native configuration catalog; return references, not prompt text |
| P32 | `ai_control_calls_snapshot` | Native call metadata; no messages or raw errors; fixture call record is not an inference run |
| P08 | `ViewportGameRoutesMixin._game_projects_payload` | Principal-local project list |
| P10 | `ViewportGameRoutesMixin._game_project_payload` | Project document hash and identity |
| P15 | `ViewportGameRoutesMixin._game_files_payload` | Asset/script inventory and hashes |
| E132 | `MainLogStore.recent_after` | Fixture-owned target and metadata; bounded retention |
| E114 | BC02D binding catalog | Actual binding inventory only; no deployment availability or freshness claim |

There are 12 incumbent-facing bindings and two adapter/inventory bindings. These use synthetic principals and per-principal disposable directories. Native output grants are provided by the trusted fixture owner, not accepted from caller-supplied filesystem paths. They are not durable production grants. The upload reservation is not a durable production upload authority. No synthetic settlement, committed effect or production job receipt is generated. No application can use the internal-only endpoints through this adapter.

The first isolated source-baseline qualification passed E30, E87, S08, S09, S10, S14, P01, P02, P32 and E132. The three game bindings were blocked by a missing game runtime manifest in the export, not tested by substituting a fake game runtime. E114 remains blocked on its full capability freshness/availability scenario. These results must be repeated on the current checkout.

## Execute

From the repository root, after applying BC02A, BC02C and BC02B:

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_backend_completeness_bc02b.py `
    tests/test_backend_completeness_bc02c.py `
    tests/test_backend_completeness_bc02d.py `
    --junitxml=runtime/reports/backend-discovery/BC02D-unit.xml

python -m tools.backend_completeness_bc02d qualify --admit-disposable
```

`qualify` evaluates each available native scenario with the existing BC02C evaluator, records evidence files under `runtime/reports/backend-discovery/BC02D`, and produces one 192-row catalog. An exit code of zero means the attempted scenarios produced no FAIL, **not** that all mandatory contracts pass. The report exposes `all_mandatory_accepted: false`, blocked counts and `production_bound: 0`. Missing prerequisites remain BLOCKED.

For inventory without running scenarios:

```powershell
python -m tools.backend_completeness_bc02d catalog
```

To run the BC02C live gate directly against this driver (expected nonzero until every mandatory endpoint passes):

```powershell
python -m tools.backend_completeness_bc02c --mode live `
    --driver tools.backend_completeness_bc02d_driver:create_driver `
    --admit-disposable
```

## Full contract accounting

The generated catalog enumerates every endpoint, operations, function, owner, incumbent candidates inherited from BC02A, source navigation paths, binding source/hash where bound, next requirement, scenario, current acceptance status (when qualified) and evidence references. Source navigation is domain-level guidance, not an individual verified endpoint-to-symbol binding. The reports are local to the current run and do not automatically promote historical passes.

Before qualification: 14 BOUND_UNVERIFIED, 7 EXTENSION_REQUIRED, 167 RECONCILIATION_REQUIRED, 4 DEFERRED_CONDITIONAL. The extension classifications refer to general contract gaps identified in the original operational plan; not a conclusion that new external services must be installed. Reconciliation indicates that an incumbent candidate exists but its input, state, ownership or result semantics have not yet been demonstrated at the new boundary. A catalog row alone is not an implementation.

After qualification, successful bindings are BOUND_ACCEPTED_ISOLATED. Unimplemented endpoints still fail closed. Conditional endpoints remain deferred. No endpoint is mounted in production.

## Deficiency-driven next implementation order

1. Durable execution and intention authority: E01/E02/E03/E13/E16/S01/S02/S03/S04 and related controls. Inspect native Conductor submit/run_due/status, Task Manager action idempotency, Executor and Worker identities. Bind the canonical owner per operation class. Persist intention-to-native-job mapping with owner and immutable input; require an authoritative effect receipt, not a fabricated success. Test duplicate submission, restart, cancellation and interruption. Extend checkpoint support only for work that genuinely supports it. Do not add Temporal until the existing mechanisms have been tested against this contract.
2. Scoped object and state authority: retain native artifact resolution, establish durable grants, versions, ownership and publication transactions. The current staging API is disposable only. Existing revision and data recovery authorities remain authoritative. Do not add SeaweedFS or a second database solely to translate object IDs.
3. Intelligence and browser sessions: bind real provider, retrieval, job/call/agent identity and browser lifecycle. Require principal binding, admission, tool receipt linkage, bounded program evaluation, artifact transfer and reconnect. Only introduce SearXNG, LangGraph or Browserless where native behavior fails the applicable tests.
4. Construction, simulation and rendering: qualify game reads on a complete checkout. Bind project edits through the established project authority; retain hash-based conflict checks, renderer/session ownership, numerical evidence and rollback. Blender is an admitted candidate for independent geometry work, not a replacement project authority.
5. Verification and deployment: bind MCEL compiler, application IR validation, proof and promotion; retain existing Coolify controller and deployment authorities. Deployment/rollback must require actual admission and approval, not fixture credentials.
6. Governance, observability and recovery: reconcile service identity, authorization, resource and economic receipts through the existing authorities. Correlate actual intention and trace/effect evidence. Use native backup/restore under disposable scopes with independent integrity checks; do not declare production acceptance from fixture recovery.

These are integration priorities, not an assertion that every unbound endpoint needs new implementation. The primary cross-cutting blocker is durable identity/authority reconciliation, not missing candidate technology. Production mounting and actual authorization integration are separate from this patch. Nested schemas are still design-level contracts and must be reconciled before production mounting.
