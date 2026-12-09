# BC02B — Callable backend contract surface

## Scope and admission

BC02A (136 operations, 104 functional families, 192 endpoint contracts) and BC02C (192 acceptance scenarios) are required. This patch implements an isolated HTTP development service driven by the unmodified BC02A ledger. It is **not mounted in the Main Computer viewport dispatcher**. The December 6 source export is not a current authority binding baseline; introducing a second production router or synthetic authorization into the live app would violate incumbent-first and single-authority constraints. BC02D must reconcile the current routes and use the established transport, principal, approval, resource and receipt authorities. No provider, Docker deployment, native execution, external network or production state is used here.

The registry lists all 192 contracts as `STUBBED_NOT_MOUNTED` in live mode. The isolated stub service refuses authorized, valid operations with 501 `CAPABILITY_NOT_IMPLEMENTED`, not a success envelope. Malformed, unauthenticated and unauthorized requests are denied before dispatch. Internal routes require a separate synthetic authority token. These are fixture credentials only, not production authentication, authorization or financial admission. The fixture listener is bound to 127.0.0.1, rejects Origin and nonlocal Host, uses random process-local bearer tokens, and refuses live mode. Do not put a real credential in any fixture request. Do not expose the service through a network-facing proxy. Direct browser-origin use is not enabled; a future local development integration must handle its own admitted origin and credential boundary.

## Coverage levels

- `stateful`: 45 routes have shared in-memory fixture state, including execution lifecycle, schedules, sessions, simulation tick state, projects, records and staged artifact bytes. This label is not a claim that every BC02C scenario is implemented. For example schedule time advancement and real recovery remain outstanding.
- `lifecycle_only`: 74 routes create a scoped retrievable mock job or session. Generic jobs remain queued; no real program, AI inference, backup, deployment or render is simulated as completed. Only the bounded increment fixture has an explicit mock worker step.
- `shape_only`: 73 routes return clearly labelled synthetic examples, not behavioral implementations. No effect or authoritative receipt is committed. All responses use `mode: mock`, `fixture_id`, `mock_coverage` and non-admissible mock receipts. Binary transport uses equivalent headers and a verified digest.

All 192 routes have executable top-level field descriptors, primitive validation and request bounds, with provisional fixture-dialect enum and common-object validation. The BC02A named nested schemas are still design-level, not finalized production schemas. This patch does not claim complete nested-schema or provider-specific validation. No unrestricted evaluator, host path access, real credential exchange or external execution is implemented. Fixture state is process-local and disposable, not persistent across process restart. Version, scope and replay behavior are exercised in the implemented paths; production durable idempotency is outstanding. The binary service supports a bounded in-memory staging and finalize/read flow; it does not implement production streams or object retention.

## Commands

```powershell
python -m pytest -q --confcutdir=tests tests/test_backend_completeness_bc02b.py tests/test_backend_completeness_bc02c.py --junitxml=runtime/reports/backend-discovery/BC02B-unit.xml
python -m tools.backend_completeness_bc02b catalog
python -m tools.backend_completeness_bc02b_driver --mode mock
python -m tools.backend_completeness_bc02b_driver --mode stub
python -m tools.backend_completeness_bc02c --mode stub --driver tools.backend_completeness_bc02b_driver:create_driver --admit-disposable --include-conditional
python -m tools.backend_completeness_bc02c --mode mock --driver tools.backend_completeness_bc02b_driver:create_driver --admit-disposable --include-conditional
python -m tools.backend_completeness_bc02c --mode live
```

The protocol sweeps should return 192 `PROTOCOL_PASS` each. BC02C stub should return 192 `STUB_PASS`. BC02C mock should return 22 `MOCK_PASS` and 170 `BLOCKED`, deliberately exit nonzero. The latter is behavioral acceptance, not the same measure as shape/transport coverage. Live remains 188 blocked, four deferred; no mode promotes production. Reports under runtime/reports/backend-discovery/BC02B and BC02C. BC02C retains evidence from actual HTTP exchanges and synthetic fixture-state observations. The mock driver cannot run live operations; an unsupported scenario returns an explicit blocked result rather than oracle-derived fabricated observations.

To run the isolated fixture service manually:

```powershell
python -u -m tools.backend_completeness_bc02b serve --mode mock --port 18791 --admit-disposable
```

The service prints its synthetic development bearer token; the token expires when the process ends. Use the BC02A endpoint specification as the request reference. JSON mutations require `Idempotency-Key`; query fields are passed as query parameters. Binary upload requires application/octet-stream and X-Content-SHA256. Use `--mode stub` instead to exercise valid 501 responses. Ctrl+C terminates the service. The service is not installed, supervised or enabled automatically.

Example (in another PowerShell terminal, substitute the synthetic token printed by the service):

```powershell
$headers = @{ Authorization = 'Bearer <fixture-token>'; 'Idempotency-Key' = 'example-job-1' }
$spec = @{ kind = 'fixture.increment'; operation_id = 'O01'; inputs = @(); parameters = @{ increment = 1 }; limits = @{ cpu = 1; memory_bytes = 1048576; disk_bytes = 1048576; wall_seconds = 5; network_policy = 'fixture-only' }; lifetime = 'detached' }
$result = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:18791/api/backend/v1/execution/jobs' -Headers $headers -ContentType 'application/json' -Body (@{spec=$spec} | ConvertTo-Json -Depth 10)
Invoke-RestMethod -Method Get -Uri ('http://127.0.0.1:18791/api/backend/v1/execution/jobs/' + $result.data.job.job_id) -Headers $headers
```

The job remains queued until a test driver advances the synthetic worker; the public HTTP surface cannot advance a real worker or forge a live receipt.

## Next gate

Do not treat shape-only examples as complete application mocks or 501 responses as live endpoints mounted in production. Complete remaining behavioral drivers according to immediate application needs; reconcile nested schemas with incumbent types; connect existing functional mechanisms through the current production transport and authorization layer. Maintain one functional authority per effect. The mandatory production cutover gate remains zero required stubs and passing real BC02C acceptance with independent evidence. No new service is admitted by this patch.
