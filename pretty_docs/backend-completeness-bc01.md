# BC01 — Backend completeness: weakness-driven admission, iteration 1

## Governing rules

- All already-managed Coolify resources enter as incumbent finalists, not automatically as certified capabilities. Do not change their deployment, configuration or credentials.
- The weakness inventory (W01–W80) is preliminary; distinguish observed limitations, suspected exposures and unproven guarantees. A local smoke pass is evidence only for its declared test scope.
- Select candidates for their strength against verified weaknesses. Preserve incumbents; compare alternatives and complementary ensembles. No aggregate score across unrelated capability families.
- Retain the probes and results permanently. A local repeated test is not a managed deployment bake-in. A later managed bake-in must exercise the same capability through an actual Coolify-managed endpoint, followed by composition, security and regression tests. No automatic release admission or production change in BC01.

## Commands (repository root, PowerShell)

```powershell
python -m pytest -q --confcutdir=tests tests/test_backend_completeness_bc01.py --junitxml=runtime/reports/backend-discovery/BC01-unit.xml
python -m tools.backend_completeness inventory
python -m tools.backend_completeness smoke --pull
```

The inventory uses the existing local Coolify configuration and token discovery. It enumerates applications, databases, services, service components and general resources using GET only. For each additional Coolify installation, set `MC_BC01_<LABEL>_URL` and `MC_BC01_<LABEL>_TOKEN` in the process environment (uppercase label, hyphens become underscores). Use `inventory --target local --target <label>` to include both. HTTPS or loopback HTTP is required by the existing CoolifyHTTP transport. Prefer a read-only API token with visibility across all intended projects. The census is restricted to the resources visible to those credentials; partial enumeration is not a pass. The report retains only resource metadata (names, IDs, types, parent relationships), not raw API bodies, credentials or configuration. Review administrator-defined names before sharing reports.

`smoke --pull` explicitly authorizes Docker image downloads; without `--pull` only locally cached images are used. Run with the local Docker Desktop Linux engine selected. No production stack, ports, files or volumes are mounted. Each candidate uses a unique internal network, named volume and resource label. Temporary test-only passwords are passed to the engine at launch, and are visible to local Docker administrators while the disposable container exists. The runner records the actual image IDs and removes only resources bearing its unique run label; images remain cached. A cleanup failure is a failed gate. Do not run on a production Docker context.

```powershell
python -m tools.backend_completeness list
python -m tools.backend_completeness smoke --candidate nats --candidate valkey --candidate redis
python -m tools.backend_completeness bakein --candidate nats
```

`bakein` currently repeats disposable qualification; it does not exercise a deployed endpoint and cannot certify managed integration. Reports are stored at `runtime/reports/backend-discovery/BC01/<run-id>/report.json`. PASS requires all seven checks. Missing images, unavailable infrastructure and unexecuted checks are not successes. Lower/upper bounds reflect unknown coverage; no result closes a weakness automatically.

## Event journal workload

NATS JetStream, Valkey and Redis execute the same minimal workload: authenticated startup, append two unique ordered records, read exact payloads from independent network clients, deny anonymous access, restart the server, read both records again and verify cleanup. NATS uses file-backed JetStream; Redis and Valkey use Streams with AOF and appendfsync always. This compares a narrowly scoped durable journal, not all features of a message broker. Live subscriptions, consumer acknowledgments, concurrent writes, duplicate prevention, abrupt crash recovery, multi-node resilience, latency under load, TLS and actual Coolify deployment remain untested. Candidate tags are starting test inputs, not release pins or licensing determinations. The research catalog preserves additional candidates and weaknesses for subsequent tranches.

## Next iterations

1. Durable execution (incumbent Conductor, Temporal, Restate, Windmill, n8n): interruption, idempotency, recovery, scheduling, cancellation.
2. Remote computation (Worker, Ray, Dask, remote kernels): independent execution, result transfer, resource placement.
3. Remote interaction, search, knowledge, storage and service composition; independently verify each family and compare alternatives.
4. Managed Coolify bake-ins and cross-family compositions; admit only demonstrated capabilities and retain cumulative regression evidence.
