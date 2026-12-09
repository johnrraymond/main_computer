# BC01F — Executable catalog expansion

BC01E's 75-candidate / 80-weakness scope remains unchanged. This adds six
candidate-specific workloads and COMP03 to the existing BC01D disposable Lab
and BC01E catalog/sweep. Existing report locations and schemas remain compatible;
new observations carry `qualification_revision: BC01F`. Original proposed
contracts remain available in the catalog under `original_proposed_contract`.
The implemented check list is the only scope of a local PASS.

| Candidate | Workload | Scope boundary |
|---|---|---|
| pgvector | exact distances, ordering, filter, restart, password denial | single PostgreSQL instance; no ANN benchmark |
| Arrow Flight | upload and retrieve typed multiple record batches, invalid ticket | isolated anonymous SDK server; no authentication or durable store |
| Automerge | separate editing processes, two merge orders, duplicate application, reopen | library and shared disposable artifact volume; no sync server |
| Loki | labelled logs, time/label query, tenant header separation, restart | not authenticated tenant identity; no external ingress |
| EinsteinPy | analytic Schwarzschild exterior connection component and zero Ricci scalar, second mass, invalid fixture domain | geometric units; domain guard implemented by fixture; no ray tracing claim |
| LangGraph | interrupt, SQLite checkpoint, independent resume, duplicate-effect replay, thread separation | deterministic graph with explicit SQL idempotency fixture; no inference or general exactly-once guarantee |
| COMP03 | browser fetches local HTTP source; full-text and deterministic vector indexes preserve source identity; adapter rejects mismatch | no external web, trained embeddings, or universal provenance security claim |

The BC01E runner now supports `--new-tranche` for `sweep` and `compose`. It
restricts the execution plan to BC01F cases, retains current PASS observations
unless `--all` is also used, and leaves unresolved Ray history untouched.
Explicit candidate selection remains supported. No candidate is silently
removed from the full catalog; 42 of 75 candidates still have only planned
contracts. A tranche PASS does not mean the full catalog passes.

```powershell
python -u -m tools.backend_completeness_bc01e sweep --new-tranche --pull
python -u -m tools.backend_completeness_bc01e compose --new-tranche
python -m tools.backend_completeness_bc01e catalog
```

Existing Lab resource policies apply (20 GiB host/daemon free-space floor,
4 GiB distinct image size per experiment, bounded CPU/memory/processes, isolated
internal networks and exact-label cleanup). `--pull` authorizes new images and
SDK builds. These guards are not preallocated disk reservations. No pruning,
production credentials, public ports, Coolify writes, incumbent data or
production authority changes. Image tags and direct SDK versions are requested
versions; actual image IDs are recorded by the runner. Dependency/license
review and managed bake-in remain separate admission requirements.

Reference contracts consulted: pgvector installation and SQL documentation
(https://github.com/pgvector/pgvector), Arrow Flight cookbook
(https://arrow.apache.org/cookbook/py/flight.html), Automerge API
(https://automerge.org/automerge/api-docs/js/), Loki HTTP API
(https://grafana.com/docs/loki/latest/reference/loki-http-api/), and LangGraph
checkpoint reference (https://langchain-ai.github.io/langgraph/reference/checkpoints/).

Harness verification is not live backend qualification. Docker unavailable in
patch preparation environment; image resolution, SDK dependency resolution and
actual integration behavior remain to be tested on the operator's machine.
