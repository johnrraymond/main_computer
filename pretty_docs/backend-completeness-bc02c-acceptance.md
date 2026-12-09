# BC02C — Test-first endpoint acceptance

## Purpose and status

This patch follows BC02A and deliberately precedes the production backend implementation. It defines the expected effects of all 192 proposed endpoint contracts in the existing 136-operation / 104-function ledger. BC02B must reconcile canonical routes, finalize the schemas, mount the mock/stub API and supply test drivers. BC02D and subsequent implementation work must supply real drivers and independent observation fixtures. No API is mounted, no technology is installed, no production state is touched, and no functional acceptance is claimed by this patch.

The 188 unconditional endpoint contracts are included in the mandatory endpoint gate; the four conditional contracts are explicitly deferred by default (E23, E65, E81, E93). Admission of conditional operations requires a concrete application requirement. Six internal authority contracts must additionally deny application principals. Their eventual binding may be in-process rather than HTTP: a driver can normalize that binding into the logical method/path exchange without creating a second public route.

## Files and execution

- `pretty_docs/backend-completeness-bc02-oxf-contracts.json` is the existing BC02A ledger; apply BC02A first. It is deliberately not overwritten by this patch.
- `pretty_docs/backend-completeness-bc02c-scenarios.txt` defines one primary scenario per endpoint, with an explicit action sequence and exact expected observations. These are proposed acceptance fixtures, not recorded observations. Each scenario can require several calls, failure injections, and independent reads.
- `tools/backend_completeness_bc02c.py` checks ledger integrity, evaluates normalized exchanges and observations, and writes a report under `runtime/reports/backend-discovery/BC02C/<run_id>/report.json`.
- `tests/test_backend_completeness_bc02c.py` verifies the specification and the checker, including perturbing every scenario observation. Synthetic checker inputs do not exercise a real API.

```powershell
python -m pytest -q --confcutdir=tests tests/test_backend_completeness_bc02c.py
python -m tools.backend_completeness_bc02c --mode spec
python -m tools.backend_completeness_bc02c --mode live
```

The first two commands should pass. The third is intentionally nonzero until drivers exist: 188 `BLOCKED` and 4 `DEFERRED_CONDITIONAL`. No Docker images, network calls or credentials are needed. Do not interpret `SPEC_PASS` as implementation or live acceptance. `--endpoint E01 --endpoint E16` selects a subset; a subset cannot complete the global mandatory gate. `--include-conditional` requests all conditional cases as well.

## Test layers

| Mode | What the test must establish | What it cannot establish |
|---|---|---|
| spec | Complete ledger coverage, unique routes, operation/function references, executable expectation declarations | Callable API, real effects |
| mock | Actual isolated mock API accepts valid requests and exercises deterministic state, lifecycle, negative cases and simulated effects | Real service behavior, production readiness |
| stub | Valid request to an unimplemented production-mode contract returns 501/503 with typed problem, no effect or receipt; malformed/unauthenticated/forbidden requests are denied | Implementation of the operation |
| live | Disposable real binding executes the scenario; independently observed state/bytes/effects match expected values; negative calls produce no effects; cleanup verified | Production admission, full resilience or release certification |

The same endpoint scenario is used for mock and live modes, with separately sourced evidence. Never use the synthetic checker fixture as a driver. Mock success is not live success. Stub success is not functional success. Production promotion and weakness closure are explicitly false in every report.

## Driver contract for BC02B and subsequent bindings

The runner is transport-independent: the trusted test driver owns fixture creation, actual calls, independent observations and guaranteed cleanup, using fresh disposable names and bounded resources. It must never target incumbent production or live paid-work state. Use a local synthetic settlement authority for financial acceptance. An explicit driver and disposable admission are required to execute a case. Driver import executes code, so use only reviewed repository test modules.

Example command once a driver actually exists (the example module is **not provided** by BC02C):

```powershell
python -m tools.backend_completeness_bc02c --mode mock --endpoint E01 --driver tools.bc02b_mock_driver:create_driver --admit-disposable
```

The factory returns an object implementing `run_case(endpoint, case, mode) -> dict`. Each result is scoped to one endpoint and mode and has:

- `endpoint_id`, `mode` (`mock`, `stub`, or `live`), `scope` = `isolated_disposable`, `production_changes` = false, `cleanup_verified` = true (verified after cleanup, not assumed).
- `protocol`: four actual exchanges, `valid`, `malformed`, `unauthenticated`, `forbidden`. Each includes `endpoint_id`, `method`, `actual_path`, `status` and, for valid calls, normalized `request`. Negative calls target the same resource and route with different malformed input or principal, not a different route. A credential exchange uses invalid/expired credentials instead of requiring prior authentication; for internal bindings, the forbidden call represents an ordinary application principal. Test binary cases with malformed length/digest or transport metadata. For a bodyless read, use an invalid path/query shape where the incumbent contract permits. Reconcile any exceptions to these conventions explicitly before accepting the test.
- A successful exchange contains `response` with canonical envelope `request_id`, `operation_id`, `api_version`, `mode`, `data`; mock also includes `fixture_id`. The driver normalizes an admitted incumbent response into this canonical contract, retaining its raw evidence separately. Binary requests/results use normalized `size` and `sha256` metadata, but the independent reader must actually inspect the bytes. A streamed result must actually be consumed by the scenario, not merely return a stream ID.
- A denied exchange contains `problem` (`code`, `message`, `request_id`, `operation_id`, `retryable`), not a successful response or data. The checker enforces HTTP status/code pairs. In-process adapters normalize their typed errors into the equivalent contract.
- `observations`: every expected key in the scenario plus `negative_request_effect_count` (expected 0). Stub mode substitutes `effect_count` and `receipt_count` (both 0) for scenario effects. Each observation has `value`, `source` (one of `independent_client`, `effect_owner`, `artifact_reader`, `process_inspector`, `fixture_upstream`, `independent_oracle`, `resource_inspector`, `ledger_reader`) and `evidence` (repo-relative path to a retained raw evidence file under `runtime/reports`). Driver must collect actual observations, not copy the expected values. For a mock, read the independent mock state; for live, read the actual effect owner's state, process/ledger/artifact or external fixture. Normalize unordered IDs to sorted arrays, exact integer-valued quantities to integers where the oracle expects them, and timestamp/version identities according to the fixture. Numerical checks expressed as tolerance predicates must compute the predicate from separately retained expected/observed values, units and a declared tolerance. For example E70 counts canonical unique mesh vertices, not duplicated per-face indices.

The checker validates top-level declared request/result field names, required/optional status, arrays, primitive types, digest/time/ref structure and success/error envelopes. **BC02A contains design-level types, not complete nested JSON Schemas.** BC02B must define actual domain schema validation, enum values, variant-specific bounds and permissions. The driver must exercise those actual validators; the checker does not substitute for them. Likewise a driver must supply actual resource fixtures, fault injections and raw independent evidence for each scenario. Named boolean predicates are not a permission to self-certify: the driver must calculate them using independent observations. The runner validates the observation shape, labels and values and requires contained, existing evidence files for executed driver cases; it cannot prove a driver actually performed an observation. Review driver code and retain raw evidence before admitting its results. The suite does not yet ship these drivers or perform HTTP requests on its own.

## Completion rule and next patch

BC02B should mount the reconciled API, implement deterministic mock state and production-safe unavailable responses, and begin attaching real transport drivers to these acceptance scenarios. BC02D binds incumbents; later implementation fills missing mechanisms. The full mandatory live gate requires all 188 mandatory endpoint scenarios to pass in a single full selected live run with independent evidence; later managed deployment and application cutover remain separate gates. If new endpoint requirements are discovered, update the BC02A ledger, scenario inventory and expected counts together; do not silently drop an operation or treat an omitted scenario as successful.
