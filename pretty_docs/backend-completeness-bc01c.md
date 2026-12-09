# BC01C — Broad backend qualification and permanent experimental evidence

## Scope and admission law

Preserves BC01, BC01A, BC01B and their commands. Adds the approved 68 candidate mechanisms across **16** families plus seven retained baseline entries. Existing BC01 research inventory remains unchanged. Candidate names and mappings are hypotheses, not demonstrated strengths. The Coolify inventory is read-only and all visible incumbents remain finalists; neither the isolated tests nor their coverage aggregation authorizes deployment, promotion, or weakness closure.

This iteration adds 15 new executable candidate probes, a disposable PostgreSQL incumbent probe, and expanded NATS, Valkey and Redis probes. The other 53 approved candidates are registered but have no executable probe in this iteration. Some candidates are libraries or multi-service systems, requiring separate fixture and dependency design. Requested tags are provisional and image IDs are recorded. No image/tag compatibility, licensing, or redistribution claim is made until reviewed; some tags are mutable (`latest`). No Docker or live Coolify execution was performed while preparing the patch.

## Usage

From the repository root, with Docker Desktop running:

```powershell
python -m pytest -q --confcutdir=tests tests/test_backend_completeness_bc01.py tests/test_backend_completeness_bc01c.py --junitxml=runtime/reports/backend-discovery/BC01C-unit.xml
python -m tools.backend_completeness coverage
python -u -m tools.backend_completeness extended
python -u -m tools.backend_completeness qualify --batch event --pull
```

For subsequent batches, invoke one at a time (or select a single candidate with `--candidate <id>`). No download occurs without `--pull`. The original smoke and inventory commands still work unchanged. `candidates` displays the proposed registry, including explicit licensing/dependency review status. `coverage` accumulates previously saved BC01 and BC01C observations, retaining historical failures as well as passes. An incumbent entry is historical discovery evidence, not proof that the resource is currently running or that a deleted resource still exists. Run `inventory` again for a fresh census.

| Batch | Mechanisms | Workload |
|---|---|---|
| event | RabbitMQ, Mosquitto | Durable queue or retained MQTT record and independent replay |
| knowledge | Qdrant, Meilisearch, Typesense, Neo4j, Oxigraph | Ranked vector/text retrieval, property graph traversal and SPARQL paths |
| composition | Node-RED | Deploy HTTP input → transform → response flow, independent invocation and restart |
| analytics | ClickHouse | Insert fixture rows and filtered aggregation |
| compute | Dask | Separate scheduler, worker and independent clients submit deterministic tasks |
| artifacts | SeaweedFS | Filer byte round-trip and restart; not S3 or distributed replication |
| sessions | Browserless | Independent Chromium DOM and JavaScript execution, bad token denied |
| security | OpenBao | Disposable dev-mode KV, scoped read-only token and revocation; no production security claim |
| observability | Prometheus | Actual PromQL expression and scraped `up` metric |
| recovery | Restic | Encrypted repository backup, remove fixture source, independent restore, wrong password rejection |
| incumbent | PostgreSQL | Independent SQL writer and reader, bad password rejection and restart |

Extended NATS, Redis and Valkey tests: retain the original authenticated append, replay and deny checks, add live publish/subscribe, request/reply exchange, consumer acknowledgment and redelivery, concurrent producers and abrupt kill/restart replay. Redis/Valkey also test a rejected optimistic transaction using WATCH/MULTI/EXEC. Request/reply uses an application-level exchange on Redis/Valkey; this does not claim native RPC semantics. JetStream consumer tests use the native API. Filtering, scheduled delivery, load/backpressure, multi-tenant ACLs, benchmarking and HA remain for later tranches. All resource/elapsed times reflect the workload and include Docker client startup; do not use them as throughput benchmarks.

## Permanent test retention

`qualification-bakein --candidate <id>` repeats an implemented local qualification. For the initial three event engines it repeats the extended tests. It is deliberately named qualification-bakein rather than claiming managed production integration. For all candidates the managed bake-in contract must eventually include isolated Coolify provisioning, exact image identity, service contract verification, independent network clients, authorization, persistent state, restart/recovery (where applicable), clean deployment removal, incumbent nonregression and evidence retention. This iteration does **not** implement remote provisioning or promotion. Do not manually deploy these fixtures as production services.

## Operational boundaries

Each experiment uses a randomized named internal Docker network, resource limits, fresh synthetic data, dedicated labeled containers and volumes, no published ports, no host mounts or Docker socket, and no production credentials. Some fixtures intentionally lack internal authentication (MQTT, Oxigraph, Node-RED, Prometheus, SeaweedFS, Dask); these are isolated tests only. OpenBao is intentionally dev-mode. Cleanup removes only labeled experiment containers, their anonymous volumes and the experiment's named volumes/networks. A cleanup failure halts the current batch. Container images remain cached; `--pull` can consume significant disk space, especially browser and compute images. Do not run a bulk prune. Inspect Docker disk usage before pulling more batches. There is no assertion that the Docker daemon is on a particular host; verify your Docker context before running. No external network workloads, GPU or actual model downloads are included.

Reports: `runtime/reports/backend-discovery/BC01C/<run_id>/report.json` and `coverage.json`. The coverage report preserves exact observed checks and candidate-level potential weakness mappings, with closure explicitly not authorized. Local PASS is scoped to the fixture. A test failure is an observed experimental failure, not automatically an engine defect (BC01B is the precedent). No production changes occur.

## API implementation references

- https://docs.nats.io/learn/jetstream/pull-consumers
- https://www.rabbitmq.com/docs/http-api-reference
- https://mosquitto.org/man/mosquitto-conf-5.html
- https://qdrant.tech/documentation/
- https://www.meilisearch.com/docs
- https://typesense.org/docs/
- https://neo4j.com/docs/http-api/current/endpoints/
- https://github.com/oxigraph/oxigraph/blob/main/cli/README.md
- https://clickhouse.com/docs/interfaces/http
- https://nodered.org/docs/api/admin/
- https://prometheus.io/docs/prometheus/latest/querying/api/
- https://docs.dask.org/en/latest/deploying-cli.html
- https://docs.browserless.io/rest-apis/function
- https://openbao.org/docs/concepts/dev-server/
- https://github.com/seaweedfs/seaweedfs
- https://restic.readthedocs.io/
