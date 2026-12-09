# BC01D — Second qualification and composition tranche

Prerequisite: BC01C1, with 19 local candidate PASS results. This is additive: no existing source, registry, acceptance report, Coolify resource or production authority is modified. Existing BC01/BC01C commands continue to work. BC01D coverage is the new cumulative view.

## Executable scope

| Candidate | Workload | Important limit |
| --- | --- | --- |
| Restate | Register a separately hosted virtual object, invoke, read from independent client, abruptly restart server and read again | Single server; no external side effect exactly-once guarantee |
| Temporal | Execute a workflow until its first task is completed, remove worker, signal while worker absent, start fresh worker, read result independently | Single server + PostgreSQL; no HA or external effect guarantee |
| Dapr | Same state API and workload against Redis and Valkey with sidecar replacement | Provider substitution, not data migration; no actor/workflow certification |
| Zenoh | Query separately hosted queryable via router, repeat with fresh client | No persistence or physical devices |
| Ray | Remote task, named detached actor, read from independent client | Single head; no distributed cluster recovery |
| DuckDB | Produce Parquet fixture, aggregate, reopen from independent process | Library fixture, not server |
| Yjs | Divergent map edits, merge in both orders, duplicate update invariance | Library fixture, not network collaboration server |
| LiteLLM | Route OpenAI-compatible request to deterministic local upstream, repeat independently, reject unauthorized request | Mock upstream, no actual LLM, no external provider credentials |

COMP01 is a NATS durable event -> explicit bridge client -> Node-RED transform -> PostgreSQL commit -> independent read following abrupt PostgreSQL restart. This is a functional data path, not certification of a production event bridge, atomic cross-engine delivery or exactly-once behavior.

COMP02 is Dask scheduler/worker -> SeaweedFS filer -> independent artifact read -> ClickHouse aggregation -> abrupt filer restart and artifact read. The experiment client carries the typed result across boundaries; no production connector is installed. No distributed storage replication claim.

Eight originally proposed candidates remain deferred: Windmill, Supabase, Steel, SearXNG, Langfuse, Garage, Nakama and Home Assistant. Their fixtures require further implementation. The other approved candidate registry entries remain unchanged. No candidate or composition is claimed to pass until a live run succeeds.

## Running

From the repository root, after applying with new_patch.py:

```powershell
python -m pytest -q --confcutdir=tests `
    tests/test_backend_completeness_bc01.py `
    tests/test_backend_completeness_bc01c.py `
    tests/test_backend_completeness_bc01d.py `
    --junitxml=runtime/reports/backend-discovery/BC01D-unit.xml
python -m tools.backend_completeness_bc01d list
python -u -m tools.backend_completeness_bc01d compose
python -u -m tools.backend_completeness_bc01d qualify --pull
python -m tools.backend_completeness_bc01d coverage
```

`--candidate` is repeatable. `--batch` selects a family for qualification; `bakein --candidate <id>` repeats a local candidate/composition experiment, not a managed Coolify bake-in. For a cached-only retest omit `--pull`. The flag authorizes pulls of missing images and construction of missing SDK fixture images; it does not repull cached tags. SDK direct versions are pinned, transitive resolution is not fully locked. Images are identified by resolved IDs in reports. No external endpoints are contacted during isolated experiment execution. LiteLLM uses a local mock; it will not exercise any user keys.

Resource guards default to 20 GiB free on the repository drive and daemon-side probe filesystem, and 4 GiB sum of distinct image sizes per experiment. The cached BC01 Python probe image is required to measure daemon free space. These are stop guards, not reservations or hard limits on downloads/build cache; check Docker Desktop storage before running. Each experiment has per-container CPU, memory and PID limits. The image size guard is evaluated after resolution, so a pull/build can consume disk before the guard rejects it. Override thresholds explicitly via `--min-free-gib` / `--max-image-gib` only after inspecting capacity. Docker images and build cache are deliberately retained, never globally pruned. Temporary containers, networks and volumes are scoped by unique `mc.bc01d` labels. Cleanup failure or disk-reserve violation halts remaining cases. Reports under `runtime/reports/backend-discovery/BC01D` retain partial results and sanitized failure diagnostics. No Coolify deployment or production admission occurs.

## Evidence policy

Local PASS evidence is scoped to the individual workload and version. Candidate weakness mappings remain potential relevance. Composition evidence is separate from candidate scores. Existing W01–W80 closure remains unauthorized. Keep the harness for regression and later managed bake-in. A startup/probe error is not sufficient evidence of an engine deficiency. Licensing, dependencies, deployment and operational suitability remain release gates.
