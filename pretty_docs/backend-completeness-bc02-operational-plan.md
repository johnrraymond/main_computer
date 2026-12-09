# BC02 — Operational Coverage and Final MCEL Migration Plan

## Decision and baseline

Finish the remaining MCEL applications by extending established Main Computer authorities with the smallest complementary set of qualified mechanisms. Do not deploy all 75 candidates, replace working incumbents, or establish another general execution, identity, financial, deployment, revision, or semantic authority. The migration is an operational completion campaign, not a catalog completion campaign.

Baseline: December 6 repository export `main_computer_test-20261206-183515.zip`; BC01 patches through BC01K and the user-reported local acceptance outcomes through the Directus sweep `20261208T181207Z-d99028816b`. The export predates several subsequent patches; this is a static first-pass audit, not a live census or certification. 52 candidate local PASS observations, seven composition PASS observations, 23 candidates deferred. Directus is accepted at the incumbent 11.5.1/SQLite profile; do not infer approval of the failed 11.8.0/PostgreSQL experiment. Existing Coolify resources remain incumbent finalists. The user reported 230 BC01J regression tests; BC01K live Directus PASS is confirmed, but the 237-test BC01K suite has not been reported by the user.

The 136 operations are retained with stable IDs. Each row contains the operation, current source-based disposition, incumbent functional path (or evidence gap), candidate mechanism, work tranche and concrete acceptance objective. These are the O, preliminary F and M dimensions; the acceptance objective is the functional contract, not a claim of completed implementation.

### Disposition law

- **R — Reuse:** an identifiable incumbent implementation path exists for the operation in at least one domain. This is not proof of generality, independent operation, live readiness or MCEL parity. Retain and verify before extending.
- **P — Partial:** related implementation exists, but a required boundary, scope, or independence property is unverified or missing. Inspect the actual route and test before changing it.
- **U — Unestablished:** the general operation is not established by the inspected source/evidence. This does not assert that the operation cannot exist elsewhere in the repository.
- **X tranche — Conditional:** no immediate application blocker established; do not implement until a concrete application requirement is accepted. It remains in the ledger.

No row status represents a BC03 managed admission, complete W01–W80 closure, or an independently rerun functional test. No row is automatically upgraded by a candidate PASS. A candidate becomes a dependency only when it fills a demonstrated operational deficiency without violating an incumbent authority.

## Coverage summary

| Disposition | Count |
|---|---:|
| R — identifiable incumbent path | 75 |
| P — partial or scope unverified | 54 |
| U — general contract unestablished | 7 |
| Total | 136 |

These are mutually exclusive static planning categories, not test outcomes. Four operations are conditional across these categories; the other 132 need an evidence disposition, not necessarily implementation.

## Operational matrix


### Execution

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/conductor.py`, `main_computer/conductor_worker.py`, `main_computer/task_manager.py`, `main_computer/executor_backend.py`, `main_computer/worker_live_session.py`, `main_computer/worker_runtime_supervisor.py`, `main_computer/mcel_navigation_receipts.py`, `main_computer/stable_hub_recovery.py`, `tests/test_conductor.py`, `tests/test_worker_execution_trust_boundary.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O01 — Submit operation | R | Conductor.submit; executor run | Conductor + executor | A | Return durable intention ID; close initiating client and retrieve same job. |
| O02 — Schedule future operation | R | Conductor.run_due; Task Manager schedules | Existing scheduler; Temporal candidate | A | Scheduled operation executes once after its due time, across restart. |
| O03 — Execute periodically | P | Conductor due-job loop; recurring semantics not established | Existing scheduler or Temporal | A | Three recurrences with defined missed-tick behavior and stop control. |
| O04 — Execute on event | P | Worker/session and log event paths | NATS + existing authority | A | Duplicate event cannot produce duplicate consequential action. |
| O05 — Sequence dependent operations | P | Conductor worker; executor tool loop | Temporal, existing executor | A | Dependency success/failure branches; downstream step not run on denied predecessor. |
| O06 — Concurrent operations | P | Executor and Worker services | Existing executor; Ray if needed | A | Two isolated jobs overlap without corrupting receipts. |
| O07 — Distribute operations | P | Worker/SLH/SEH remote execution | Worker first; Ray optional | A | Two admitted resources execute separate units; ownership recorded. |
| O08 — Suspend operation | U | No general checkpoint/suspend contract established | Cooperative execution checkpoint; Temporal where applicable | A | Pause supported job at safe boundary; unsupported job refuses honestly. |
| O09 — Resume operation | U | General resume contract not established | Existing execution owner + Temporal | A | Resume same intention and checkpoint without repeating committed effects. |
| O10 — Cancel operation | P | Task Manager process actions; domain-specific cancellation | Existing executor + Temporal | A | Cancel queued/running job; distinguish canceled from irreversible completed effect. |
| O11 — Retry operation | P | Existing worker and job-specific recovery | Temporal or existing scheduler | A | Retry transient failure with bounded policy, stable intention and attempt IDs. |
| O12 — Recover interrupted operation | P | Worker supervision; Stable Hub recovery | Existing owner + Temporal | A | Kill worker mid-job and recover terminal state without duplicate effect. |
| O13 — Inspect state/progress | R | Conductor.status; Task Manager.snapshot; Worker.snapshot | Existing status API | A | Independent client observes monotonic state/attempt history. |
| O14 — Execute independently of initiating app | P | Conductor worker process; executor service | Existing worker service; Temporal if needed | A | Close app, then viewport process; authorized job continues and reconnects. |
| O15 — Delegate to remote resource | R | Worker live session, hub provider, SLH/SEH | Retain existing transport/marketplace | A | Remote execution owner and principal verified; no bypass of paid-work gate. |
| O16 — Verify completion and deduplicate effects | P | Task Manager idempotence; navigation receipts | Existing effect authority; transactional outbox if needed | A | Retry/concurrent submit/crash around effect commit yields one effect and immutable receipt. |

### Computation

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/docker_executor.py`, `main_computer/wsl_executor.py`, `main_computer/terminal_server.py`, `main_computer/mcel_node_runtime.py`, `main_computer/mathics_bridge.py`, `main_computer/astrometric_core.py`, `main_computer/game_gpu_forge_service.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O17 — Execute Python program | R | executor_backend.run; Docker/WSL executors | Existing executors | A | Run bounded script and return stdout, exit and artifact receipt. |
| O18 — Execute JavaScript program | R | MCEL Node runtime and browser programs | Existing runtime/executor | B | Run deterministic JS fixture with denied out-of-scope access. |
| O19 — Execute shell command | R | Terminal server and executor | Existing terminal/executor | A | Explicit authorized command, exit code and timeout. |
| O20 — Execute compiled native program | P | Executor subprocess support; native service paths | Existing executor / Worker | B | Pinned executable, input/output identity and bounded failure. |
| O21 — Execute containerized workload | R | Docker executor; container runtime | Existing Docker/WSL owner | A | Isolated workload, cleanup and resource receipt. |
| O22 — Execute GPU workload | R | Astrometric renderer; game GPU forge | Existing GPU service; Ray optional | E | Admitted GPU job executes within budget, releases lease on failure. |
| O23 — Execute interactive computational session | P | Terminal session; no general remote kernel proof | Jupyter Gateway deferred; existing terminal first | X | If required: reconnect to kernel, interrupt, delete and deny stale session. |
| O24 — Maintain computation state across invocations | P | Domain-specific session objects | Existing owner; Restate/Ray actors optional | B | Two calls share correct state; cross-principal access denied. |
| O25 — Parallelize computational problem | P | Worker transport; no general partition/reduce proof | Ray or Dask after concrete workload | B | Compare deterministic split/reduce against single execution and worker-loss case. |
| O26 — Numerical and symbolic mathematics | R | Astrometric core; Mathics bridge | Existing calculator/math APIs; EinsteinPy | E | Known analytic reference and tolerance; preserve symbolic semantics. |
| O27 — Scientific simulation | R | Astrometric core and renderer | Incumbent; EinsteinPy complementary | E | Reproduce known scientific case and convergence/error bounds. |
| O28 — Independently verify computational result | P | MCEL proof and scientific tests | Existing independent verifier; EinsteinPy/DuckDB as appropriate | E | Verifier detects intentionally corrupted output, not same algorithm alone. |

### Information and knowledge

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/ai_web_search.py`, `main_computer/duckduckgo_web_search.py`, `main_computer/tor_web_search.py`, `main_computer/rag_retriever.py`, `main_computer/rag_smoke_framework.py`, `main_computer/mcel_knowledge/semantic_graph.py`, `main_computer/mcel_evidence_provenance.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O29 — Discover public web information | R | AI web-search, DuckDuckGo/Tor adapters | SearXNG behind incumbent search authority | C | Query two isolated sources; provenance, failure and denied network scope. |
| O30 — Retrieve information from known source | R | AI search context; browser and file APIs | Existing retrieval; Browserless optional | C | Retrieve exact source identity/content; handle unavailable source. |
| O31 — Extract structured information | P | RAG context and browser observations | Existing extraction; Browserless | C | Extract expected fields with source identity and malformed input denial. |
| O32 — Index information | P | rag_retriever.inventory; repository retrieval | Meilisearch if persistent index required | C | Index versioned corpus; update/delete and reconcile stale records. |
| O33 — Lexical indexed search | R | rag_retriever tokenization/retrieve | Existing RAG; Meilisearch optional | C | Golden exact term queries and deleted document exclusion. |
| O34 — Semantic indexed search | P | RAG/semantic graph facilities; vector integration unproven | Qdrant or pgvector (choose one if adequate) | C | Known-neighbor retrieval, identity/tenant separation and stale version denial. |
| O35 — Represent relationships | R | MCEL semantic_graph | Retain canonical MCEL graph; Oxigraph/Neo4j projection optional | C | Versioned graph preserves object identities and provenance. |
| O36 — Query semantic relationships | P | MCEL graph extraction/audit | Existing graph; Oxigraph if SPARQL requirement | C | Known relationship query returns only authorized matching version. |
| O37 — Traverse graph relationships | P | MCEL semantic graph and RAG neighbors | Existing graph; Neo4j if traversal gap | C | Correct bounded multi-hop traversal and cycle handling. |
| O38 — Aggregate and transform datasets | P | Executor and retrieval transformations | DuckDB / Arrow Flight on demand | B | Aggregate fixture against independent expected result; no source mutation. |
| O39 — Establish provenance | R | MCEL evidence provenance; RAG traces | Existing provenance authority | C | Every result links source/version/hash and transformation receipt. |
| O40 — Detect source changes | P | Revision history and project hash checks | Existing revision; NATS notifications only if required | C | Change, deletion and stale index detected without phantom updates. |
| O41 — Reconstruct information from evidence | P | Revision and data recovery; evidence stores | Existing revision/recovery; Restic if gap | B | Reconstruct specified historical version, not latest approximation. |

### Intelligence

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/ai_control.py`, `main_computer/ai/context.py`, `main_computer/providers/ollama.py`, `main_computer/providers/hub.py`, `main_computer/providers/nanojev.py`, `main_computer/providers/openai_provider.py`, `main_computer/executor_tool_loop.py`, `main_computer/aider_agent.py`, `main_computer/rag_activity.py`, `main_computer/rag_trust_contract_chat.py`, `tests/test_ai_control_observer.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O42 — Discover AI models | P | Provider configuration and AI Control catalogs | Existing provider authority; LiteLLM inventory optional | C | Catalog actual availability and capability; offline model not offered as ready. |
| O43 — Execute local inference | R | providers/ollama.chat; NanoJev provider | Retain Ollama and NanoJev paths | C | Authorized local inference, streaming completion and failure receipt. |
| O44 — Execute remote inference | R | providers/hub.chat; OpenAI provider | Existing Worker/SLH/provider route; LiteLLM adapter optional | C | Remote result with identity, settlement constraints and no unauthorized fallback. |
| O45 — Execute embedding inference | P | Provider/retrieval path exists; embedding contract not proven | Selected embedding model + Qdrant if needed | C | Fixed dimension/model ID, deterministic fixture and version compatibility. |
| O46 — Route inference by capability/resource | P | AI profile and provider selection | Existing router; LiteLLM below authority if justified | C | Explicit policy chooses eligible backend; refuses unavailable capability. |
| O47 — Generate structured output | R | RAG trust/structured smoke fixtures; provider calls | Existing model adapters | C | Schema validation and bounded repair; invalid output never applied. |
| O48 — Execute model-directed tool calls | R | executor_tool_loop; Ollama.chat_with_tools | Existing MCP/tool authority | C | Authorized tool executes; denied call cannot mutate state. |
| O49 — Assemble computational context | R | ai/context.assemble_messages; rag_retriever | Existing context authority | C | Budgeted, provenance-bearing context excludes inaccessible records. |
| O50 — Execute multi-step agent process | P | aider_agent; executor tool loop | Existing agent controller; LangGraph if resumability gap | C | Multi-step task with tool policy and terminal receipt. |
| O51 — Suspend/resume agent process | U | General agent checkpoint contract not demonstrated | LangGraph + existing agent authority | C | Checkpoint interrupted process and resume once without replayed effects. |
| O52 — Maintain agent state outside conversation | P | AI profiles and agent traces; durable run state unproven | Existing state store; LangGraph checkpointer if needed | C | Independent process reloads same run, with principal-scoped state. |
| O53 — Compare model performance | R | RAG evaluation suites and model smoke harnesses | Retain evaluation authority | C | Same inputs, rubric and model identity; reproducible comparison. |
| O54 — Verify model outputs | R | RAG trust contract, typed proposal verification | Existing verification authority | C | Reject incorrect structured proposal and forbidden effect; no model self-certification. |
| O55 — Record and inspect AI execution | R | ai_control.begin_call/finish_call/fail_call; rag_activity | Existing audit; Langfuse optional projection | C | Correlate call/tool/receipt without leaking secrets. |
| O56 — Manage model/prompt configuration | R | ai_control profile/prompt/composable APIs | Existing configuration authority | C | Version update/reset and active-profile selection with authorization. |

### Remote interaction

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/mcel_backend_browser.py`, `main_computer/mcel_backend_browser_route.py`, `main_computer/mcel_browser_host.py`, `main_computer/astrometric_renderer_service.py`, `tests/test_mcel_backend_browser.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O57 — Establish browser session | R | mcel_backend_browser.BackendBrowser start | Retain browser authority; Browserless adapter if needed | D | Independent session created and bound to principal. |
| O58 — Navigate remote browser | R | BackendBrowser navigate/back/forward/reload | Existing browser or Browserless | D | Navigate known fixture; deny disallowed address. |
| O59 — Inspect/manipulate DOM | P | BackendBrowser click/type; screenshots; general DOM API not established | Browserless via scoped session API | D | Query known element and mutate via permitted action; inspect result. |
| O60 — Execute browser-side program | U | General authorized page evaluation not established | Browserless via restricted capability | D | Run bounded script on admitted page; deny disallowed origin/effect. |
| O61 — Capture browser presentation | R | BackendBrowser screenshot/frame | Existing browser | D | Capture frame with page/session identity. |
| O62 — Transfer files into/out of session | U | Browser upload/download contract not shown | Existing scoped artifact/executor + browser adapter | D | Upload/download known bytes; reject path traversal and cross-session access. |
| O63 — Disconnect/reconnect session | P | BackendBrowser in-process session/thread | Existing browser with independent session owner; Browserless evaluate | D | Detach UI and reconnect same state; separate server-restart semantics. |
| O64 — Maintain authenticated session state | P | Browser session object; restart durability unproven | Existing browser; encrypted scoped state if needed | D | Retain intended auth state, isolate principals, revoke on close. |
| O65 — Establish graphical app session | U | Renderer stream and terminal exist, generic desktop unproven | Selkies/Guacamole/Kasm deferred | X | Only if application demands generic desktop: create isolated admitted session. |
| O66 — Stream graphical presentation | P | Astrometric stream.mjpg; browser screenshots | Incumbent renderer/browser; generic desktop conditional | E | Frame stream remains responsive after reconnect; no cross-session frames. |
| O67 — Deliver keyboard/pointer input | R | BackendBrowser click/scroll/type/key; renderer camera | Retain domain-specific input | D | Input changes intended session only; unauthorized input rejected. |
| O68 — Terminate/isolate sessions | P | BackendBrowser close; executor isolation | Existing session owner; scoped credential and network policy | D | Close resources, deny stale session IDs and verify no leaks. |

### Construction and simulation

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/viewport_routes_game.py`, `main_computer/game_web_loader.py`, `main_computer/gameplay_plugin_registry.py`, `main_computer/gamer_numerical_authority.py`, `main_computer/game_gpu_forge_service.py`, `main_computer/astrometric_core.py`, `main_computer/astrometric_renderer_service.py`, `tests/test_game_editor_functional.py`, `tests/test_astrometric_core.py`, `tests/test_astrometric_3d_renderer.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O69 — Construct 2D object | P | Game project/file/asset routes and WebGL source | Existing project authority; Blender only if needed | E | Create object via canonical project mutation and reload. |
| O70 — Construct 3D object | P | Game project API; Blender separately qualified | Blender on-demand behind project authority | E | Build known mesh, verify geometry and import into existing project format. |
| O71 — Transform geometric objects | P | Game project writes and scene runtime | Existing game runtime; Blender on demand | E | Transform object, independently verify coordinates and revision. |
| O72 — Import/export geometry | P | Game asset and project import/export APIs | Blender conversion adapter; preserve project schema | E | Round-trip supported geometry with units/axes/material identity and validation. |
| O73 — Generate/transform textures/materials | R | game_gpu_forge_service.bake_effect_atlas | Existing GPU forge; Blender optional | E | Generate known atlas/material, validate bytes, bind to correct project revision. |
| O74 — Construct/modify scene | R | Game Editor project writes, gameplay templates | Existing project/scene authority | E | Create/edit scene transaction; reject stale revision and invalid asset reference. |
| O75 — Render scene | R | Game GPU forge, WebGL; Astrometric renderer | Existing renderers; Blender offline | E | Render expected frame/artifact with version and camera identity. |
| O76 — Execute interactive simulation | R | Game WebGL loader and tactical AI runtime | Retain WebGL; Godot only complementary | E | Run existing game fixture with deterministic input trace where supported. |
| O77 — Advance deterministic simulation | P | gamer numerical authority; Godot qualified separately | Existing game simulation; Godot optional reference | E | Fixed seed/input, state hashes/tolerances; document nondeterministic boundaries. |
| O78 — Apply external simulation input | P | Game runtime and tactical routes; renderer camera | Existing input owner | E | Authorized input reaches correct simulation tick, duplicate policy tested. |
| O79 — Inspect simulation state | P | Tactical status and game runtime; renderer status | Existing simulation owner | E | Independent snapshot exposes expected state and version. |
| O80 — Save/reconstruct simulation state | P | Game project persistence; simulation snapshot proof missing | Existing project/state owner; artifact store if needed | E | Save state, destroy disposable runtime, restore state and continue. |
| O81 — Synchronize simulation participants | U | General multiplayer authority not proven | NATS transport only; Nakama deferred | X | Only if required: concurrent participants, ordering, reconnect and denied illegal actions. |
| O82 — Execute relativistic calculations | R | astrometric_core.trace_ray/simulate_astrometric_lensing | Existing scientific core; EinsteinPy independent reference | E | Known Schwarzschild/Kerr reference as applicable; stated units and tolerance. |
| O83 — Execute ray tracing | R | astrometric_core.trace_ray; independent renderer | Retain existing GPU renderer; GYOTO deferred | E | Known reference rays plus rendered output; compare CPU/GPU if applicable. |
| O84 — Validate geometric/scientific invariants | P | Astrometric tests; Game Editor functional tests | Existing test authority; Blender/EinsteinPy verification | E | Independent invariant checks and deliberate invalid geometry/numerical case. |

### Persistence and collaboration

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/mcel_project_edit_transaction.py`, `main_computer/revision_service/service.py`, `main_computer/revision_service/historical_ops.py`, `main_computer/bootstrap/data_recovery.py`, `main_computer/slh/storage.py`, `main_computer/mcel_navigation_receipts.py`, `main_computer/mcel_onlyoffice_application.py`, `main_computer/main_log_service.py`, `main_computer/directus_blog_bootstrap.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O85 — Persist structured records | R | Conductor JSON; SLH storage; FDB; Directus | Retain domain-specific authoritative stores | B | Persist/reload record; transactional requirements mapped by domain. |
| O86 — Persist binary objects | R | Executor artifacts; Game Editor assets; existing file store | Existing storage; SeaweedFS if remote object gap | B | Byte-exact durable object with owner, digest and cleanup policy. |
| O87 — Retrieve persistent objects | R | Executor artifact_path; Game Editor file/asset reads | Existing storage APIs | B | Read intended version and deny other principal/path. |
| O88 — Execute transactional state change | R | FDB, revision transaction and navigation receipt store | Retain domain transactions | A | Atomic state change, conflict rejection, crash recovery. |
| O89 — Version persistent objects | R | Revision Service; project edit transactions | Gitea/Revision Control | B | Version identity, commit/revert and stale-edit refusal. |
| O90 — Synchronize objects across environments | P | Revision remote operations; existing publication paths | Revision Control; Syncthing only if non-authoritative replica need | B | Synchronize versions, detect divergent edits; no bypass of revision lock. |
| O91 — Detect/resolve concurrent modifications | R | Project expected hashes; revision transaction | Existing authority; CRDT only by domain | B | Concurrent conflicting changes produce explicit conflict or lawful merge. |
| O92 — Publish/subscribe state changes | P | Main log wait_for_recent_after; worker signals | Existing stream; NATS if durable subscription gap | A | Two independent subscribers, replay and duplicate handling. |
| O93 — Establish collaborative editing | P | OnlyOffice integration; general shared game/MCEL editing unproven | Retain OnlyOffice; Yjs/Automerge conditional | X | If required: independent peers converge, enforce access and persist edits. |
| O94 — Reconstruct historical state | R | Revision Service historical_ops; recovery inventory | Existing revision/backup | B | Restore specified version and verify digest. |
| O95 — Backup persistent state | R | bootstrap/data_recovery.backup_create | Existing recovery; Restic/Kopia if gap | F | Consistent backup manifest for selected state and artifacts. |
| O96 — Restore persistent state | R | bootstrap/data_recovery.restore_plan/restore_apply | Existing recovery; Restic optional | F | Destructive disposable recovery with original authority and data. |
| O97 — Verify restored state | R | bootstrap/data_recovery.verify_backup/verify_sqlite | Existing verifier | F | Compare hashes, database consistency and independently read restored state. |

### Application development and verification

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/mcel_scaffolding/generator.py`, `main_computer/mcel_app_compile.py`, `main_computer/mcel_app_prove.py`, `main_computer/mcel_app_promote.py`, `main_computer/mcel_acceptance_runner.py`, `main_computer/mcel_application_observation_runner.py`, `main_computer/mcel_standalone_package.py`, `main_computer/mcel_layout_certification.py`, `pretty_docs/mcel-existing-application-definition-migration-inventory.md`, `tests/test_mcel_lab_app.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O98 — Construct application | R | MCEL scaffolding, application project | Existing MCEL authoring | D | Construct canonical app from defined requirements; no alternate authoring authority. |
| O99 — Compile application | R | mcel_app_compile.compile_application | Existing MCEL compiler | D | Compile deterministic fixture; diagnostics for invalid spec. |
| O100 — Validate application specification | R | MCEL normalizer/IR/package validator | Existing canonical validator | D | Reject invalid schema, missing bindings and prohibited effects. |
| O101 — Instantiate isolated app environment | R | MCEL standalone package; Docker executor | Existing environment host | D | Instantiate package with isolated workspace and explicit capability grant. |
| O102 — Execute application independently | P | MCEL standalone execution and backend services | Existing host + execution adapter | D | Standalone app runs against permitted backend without legacy app page. |
| O103 — Inspect application runtime | R | MCEL observation runner; Lab semantic presentation | Existing observation authority | D | Inspect live semantic/runtime state tied to app/version. |
| O104 — Execute functional acceptance | R | mcel_acceptance_runner.run_pytest_binding | Existing acceptance runner | D | Run real effect tests and distinguish skip/fail/pass. |
| O105 — Execute presentation acceptance | R | MCEL layout certification; browser observations | Existing browser oracle; Browserless if necessary | D | Measure real presentation and verify reversible theme lifecycle. |
| O106 — Execute semantic acceptance | R | MCEL graph/audit and semantic proof paths | Existing MCEL proof | D | Semantic intent maps to observed correct state/effect. |
| O107 — Execute API contract tests | R | Existing pytest service and route tests | Existing pytest; Schemathesis optional | D | Positive, negative, malformed and unauthorized request tests. |
| O108 — Execute regression tests | R | Existing pytest/MCEL acceptance runner | Existing permanent suites | D | Run baseline and changed dependency regressions, report skipped cases. |
| O109 — Capture diagnostic evidence | R | MCEL evidence provenance, acceptance reports | Existing evidence store | D | Structured report with scope, revision and artifact references. |
| O110 — Compare expected/observed behavior | R | MCEL prove and acceptance runner | Existing oracle | D | Inject known violation; acceptance fails with specific evidence. |
| O111 — Publish verified app artifact | R | MCEL app promotion; Revision Service publication | Existing promotion/revision authority | D | Publish only proven version with immutable identity and authorization. |
| O112 — Deploy/activate verified app | R | MCEL promotion; local platform lifecycle | Existing Coolify/controller and MCEL activation | D | Activate selected version; verify app registry and health. |
| O113 — Replace/rollback application | R | mcel_app_promote.rollback_application_promotion | Existing promotion and revision authority | D | Failed candidate rolls back without loss of user state. |

### Infrastructure and governance

Source anchors (paths verified in export; selected implementations inspected; not all listed tests executed): `main_computer/local_platform_registry.py`, `main_computer/local_platform_lifecycle.py`, `main_computer/deployment_controllers.py`, `main_computer/slh/authority.py`, `main_computer/slh/coolify.py`, `main_computer/task_http_authority.py`, `main_computer/hub_resource_limits.py`, `main_computer/main_log_service.py`, `main_computer/level1_telemetry.py`, `main_computer/worker_earnings_settlement.py`, `main_computer/bootstrap/software_rollback.py`, `main_computer/stable_hub_temporal.py`.

| Operation | Disposition | Incumbent / gap | Candidate mechanism | Tranche | Acceptance objective |
|---|---|---|---|---|---|
| O114 — Discover backend capabilities | P | Local platform registry; deployment controllers; BC01 catalog | Read-only union of current authorities, no new registry | F | Inventory version, endpoint, owner and qualification evidence; stale entries marked. |
| O115 — Provision backend service | R | local_platform_lifecycle.install_site; SLH Coolify | Existing deployment authority | F | Provision isolated service; no production changes without approval. |
| O116 — Configure backend service | R | Deployment controller registry; compose | Existing Coolify/config authority | F | Apply scoped configuration, preserve secrets and detect drift. |
| O117 — Activate/deactivate service | R | local_platform_lifecycle.website_docker_action; renderer actions | Existing lifecycle owner | F | Start/stop admitted service without impacting others. |
| O118 — Inspect backend availability | R | Service health endpoints, renderer health, SLH probes | Existing health authority | F | Report degraded/unknown truthfully, not just running container. |
| O119 — Reconcile desired/actual deployment | P | Local platform registry/lifecycle; SLH deployment management | Existing Coolify reconciliation | F | Detect divergence; approved correction or blocked disposition. |
| O120 — Establish service identity | R | SLH authority and hub identity | Retain SLH/SEH identity | F | Verify service identity across deployment/restart; deny spoofed identity. |
| O121 — Authenticate operation principal | R | SLH authority.authenticate; task_http_authority | Existing auth authority | A | Valid principal succeeds; expired/wrong credential denied. |
| O122 — Authorize operation | R | SLH policies; task authority; worker trust boundary | Existing policy owner | A | Allow scoped operation; refuse unauthorized effects regardless of backend. |
| O123 — Issue scoped credentials | R | SLH MSK and task_http_authority.issue | Existing issuance; OpenBao optional service secret storage | F | Credential bound to principal, target and expiry. |
| O124 — Revoke credentials | R | SLH multisession key and Gofer revocation paths | Existing revocation owner; OpenBao if needed | F | Revoke and verify no new authorized effects with old credential. |
| O125 — Isolate execution environments | R | Docker executor and scoped execution tests | Existing executor isolation | A | Deny cross-workspace/secret/network access; cleanup verified. |
| O126 — Allocate compute resources | P | Docker instance pool; Worker resource policy | Existing Worker/SLH admission; Ray only below it | A | Admit within CPU/GPU/disk budget, refuse excess and release lease. |
| O127 — Measure resource consumption | P | Task Manager hardware snapshot; telemetry | Existing accounting; Prometheus/OTel supplemental | F | Measure job-attributable resource use with stated accuracy. |
| O128 — Enforce resource constraints | R | hub_resource_limits; Docker executor guards; BC01 disk guards | Existing resource authority | A | Bounded denial before over-allocation; no global prune or safety bypass. |
| O129 — Record economic consequences | R | SLH/Stable Hub ledger and Worker settlement | Retain financial authority exclusively | A | One paid intention settles once; denied/unpaid action cannot charge. |
| O130 — Collect operational metrics | P | level1_telemetry; task hardware snapshots | Prometheus if integrated metrics gap | F | Metric source/unit/job identity; known fixture values independently observed. |
| O131 — Collect execution traces | P | RAG activity and MCEL evidence | OpenTelemetry + Jaeger or Langfuse as scoped | F | Trace spans correlate to authoritative job ID without secrets. |
| O132 — Collect operational logs | R | main_log_service.append_many/recent | Retain log authority; Loki optional projection | F | Collect structured logs, redaction and bounded retention. |
| O133 — Correlate operational evidence | P | MCEL evidence provenance and job receipts | Existing IDs + OpenTelemetry correlation | F | Join job, trace, logs, artifact and terminal receipt deterministically. |
| O134 — Detect operational failure | R | Health probes; Worker supervisor; acceptance diagnostics | Existing monitoring; Prometheus optional | F | Detect failed service and record cause, not false success. |
| O135 — Recover backend failure | P | Stable Hub recovery; Worker supervisor; data recovery | Existing recovery; Temporal/Restic only as gaps require | F | Interrupt service and prove correct recovery/blocked terminal state. |
| O136 — Upgrade/rollback backend service | R | bootstrap/software_rollback; Coolify lifecycle; Gofer upgrade recovery tests | Existing deployment/rollback authority | F | Upgrade isolated version, fail it, restore previous compatible state. |

## Work sequence — deliver real capability, not another framework

Tranches are dependency groups, not a mandate for a patch per group or per operation. Run existing acceptance first; if it proves the required behavior, record the evidence and do not write replacement code. Combine adjacent changes into one patch when they share an authority. A capability can enter managed bake-in once its own dependencies pass, without waiting for the whole ensemble.

### A — Conductor / execution and authority (27 operations)

First production work. Inspect `ConductorService.submit/run_due`, `ConductorWorker.execute`, Task Manager scheduling/idempotence, executor and Worker/SLH/SEH routes. Preserve Conductor's existing script discovery, confirmed script execution, DNS desired-state actions, local secret generation and SSL key/certificate generation. Those are concrete operations, not merely generic jobs. Establish exactly which component owns each job class and which owns each external effect. Preserve existing scheduler default and paid-worker admission. Existing Stable Hub Temporal support is evidence of a possible integration path, not permission to route all jobs through it.

1. Capture live baseline for existing submission, scheduling, process execution, remote work, and receipt paths. Identify schedule ownership, stable intention IDs and effect commit boundaries.
2. Extend the existing Conductor execution contract for queued/running/terminal state, bounded retries, cooperative suspend/resume where supported, cancellation and recovery. Use Temporal only where the existing scheduler cannot satisfy durability; no parallel scheduler for the same intention. Use NATS only where independent event/replay semantics are missing. Use Worker/executor first; Ray only for a concrete partitioned workload, under existing authorization and resource admission.
3. Exercise an actual governed Conductor script through the selected execution path; close UI, interrupt worker, restart, retry and inspect final state. Include denied principal, duplicate intention, concurrent retry and crash around a consequential effect. Separate accepted submission, completed execution, effect receipt and settlement. No claim of exactly-once arbitrary external effects: effects that cannot be deduplicated must fail safely or require reconciliation.
4. Migrate Conductor after the authority and lifecycle tests pass. Do not remove the incumbent path before parity and rollback are demonstrated.

### B — State, artifacts and distributed computation (13 operations)

Retain domain stores (FoundationDB/Stable Hub, existing project files, revision and receipts) and existing backup authority. Establish an independent read/write artifact contract only where remote execution cannot use current storage. Choose SeaweedFS if required; do not move canonical project files or ledger state just to use it. PostgreSQL is a candidate for new operational state only if the existing owner cannot satisfy it. Validate identity, digest, version, retention, conflict and scope. Exercise an actual split/aggregate workload if needed; compare Ray/Dask/DuckDB against the incumbent executor, not each other on unrelated functions. Link artifacts to the same intention and terminal receipt established in A. Do not create another revision or file authority.

### C — AI Control and information acquisition (26 operations)

Retain AI Control profile/prompt/composable CRUD and observed calls; current provider routes, context packing, RAG and native tool authority. Bind SearXNG behind existing search selection, test retrieval provenance and isolated upstream failure. Evaluate whether current lexical retrieval is adequate before adding Meilisearch; add one vector mechanism only if a required semantic retrieval test fails. LiteLLM is an adapter below existing routing, not a replacement for local NanoJev/Ollama, Worker or SLH authorization. LangGraph is conditional on the durable agent run gap, with an explicit checkpoint/effect boundary. Langfuse is a projection of trace evidence, not a new prompt/configuration owner. Test structured inference, tool denial, remote/local selection, profile persistence, a recoverable multi-step research operation and independent output verification. Migrate AI Control on these functions, not on a new provider registry.

### D — Browser and MCEL Lab (26 operations)

Browser already has a Playwright backend thread, navigation, frame capture and input. The gap is remote session lifetime, scoped interaction, browser evaluation, file transfer and reconnect independent of the viewport process. Do not create a second session authority. Establish what the incumbent can do; if required, integrate Browserless beneath the same session API. Preserve navigation history, auth/session isolation, resize, mouse/keyboard input, frame delivery and termination. Use a local controlled page for positive and denied effects. Then use the existing MCEL compiler, standalone package, proof, acceptance, promotion and rollback machinery to exercise an actual Lab blueprint through compilation, mounting, point inspection, annotations, semantic preview and promotion; no alternate compiler or truth gate. Convert Lab and Browser to the canonical MCEL surface only once real effects match.

### E — Game Editor, Game Surface and Astrometric (20 operations)

Preserve Game Editor project CRUD, duplicate/import/export, annotations, file/asset CRUD, expected hashes, gameplay-pack load, chat edit and proposal application, GPU forge and revision integration. Extract only necessary project-independent processing from viewport routes. Use qualified Blender as an on-demand mesh/asset converter and render engine, with an explicit game-format/units/material adapter and independently verified output. Retain WebGL gameplay and canonical project schema. Godot is a complementary headless engine/reference if a real workload proves compatibility; it does not replace WebGL. Validate existing game runtime input, state snapshot/replay and correct state recovery; do not build multiplayer until it is required.

Astrometric already has a separate renderer service with health/status, camera, frame and MJPEG stream endpoints and a numerical core. Preserve renderer and GPU lifecycle. Prove a real headless numerical task, independent reference check with EinsteinPy where appropriate, camera/input stream, disconnect/reconnect and bounded GPU execution. GYOTO/Gazebo remain deferred until an actual numerical or physical simulation requirement cannot be met. Migrate the presentation without rewriting the scientific core unnecessarily.

### F — Managed bake-in, safety, and system acceptance (20 operations)

Cross-cutting gates start in A, not after E. Inventory actual Coolify/controller deployments, identities, versions, storage ownership, readiness and rollback. Reuse services that exist and qualify against exact deployed profile. Select OpenBao only for an unmet scoped service-secret requirement; SLH remains identity/credential policy owner. Use existing logs and metrics first; instrument missing execution correlation with OpenTelemetry and the minimum required collectors/sinks. Restic/Kopia only if existing recovery does not cover the selected artifact/state topology. Demonstrate controlled outage, denial, destructive recovery of disposable state, persistence of authorization and version rollback. Keep 20 GiB disk guard and no automatic global prune. Admit only verified services through existing Coolify and approved local/remote ownership; do not turn an experimental container into an unreviewed permanent deployment.

### X — Conditional operations (4)

O23 interactive general-purpose remote kernels, O65 generic graphical desktops, O81 general multiplayer synchronization and O93 general-purpose collaborative editing beyond incumbent support. The existing terminal, browser/render streams, game runtime and OnlyOffice respectively remain available. Reopen each only against a named application operation and a failing requirement. Generic remote desktops, new multiplayer authority, new CRDT collaboration platform and generic interactive kernels are not immediate dependencies.

## Selection rule and initial decision register

| Decision | Mechanism | Status |
|---|---|---|
| Preserve established control/identity/economics | SLH/SEH, Worker, Stable Hub, Task Manager, Conductor, FoundationDB, Revision Control, Coolify | Retain; current authority wins |
| Preserve incumbent functional backends | Gofer, Directus, OnlyOffice, existing inference, browser, GPU forge and Astrometric renderer | Retain; verify exact deployed profile |
| Fill confirmed distinct functional opportunities | SearXNG for search aggregation; Blender for headless geometry processing | First integration candidates, locally qualified; admission requires domain tests |
| Durable execution and events | Temporal, NATS | High priority evaluation in A; use only if incumbent gap proven |
| Remote artifact handling | SeaweedFS | Evaluate in B if current artifact route cannot satisfy remote persistence |
| Browser independence | Browserless | Evaluate in D against current backend browser, no competing session owner |
| Intelligence | LiteLLM, LangGraph, Langfuse, Qdrant/pgvector, Meilisearch | Conditional on C functional tests; use existing providers/context/verification |
| Distributed computation and science | Ray, Dask, DuckDB, Arrow Flight, EinsteinPy, Godot | On-demand/optional; select per demonstrated task, no permanent deployment by default |
| Operational protection | OpenBao, OTel, Prometheus, Loki, Jaeger, Restic/Kopia | Select smallest missing set in F; incumbent policy and logs remain authoritative |
| Unselected or unqualified alternatives | All other BC01 registry entries | Deferred, not rejected; no new broad sweep |

The 52 local-pass candidates are the eligible experimental pool, not a required deployment list. A selected mechanism must have a versioned scope, explicit authority owner, application consumer, functional acceptance and lifecycle requirements. Mutable-tag candidates require image pinning before managed admission. No inference of license approval or security hardening from experimental results.

## Application cutover gates

| Application | First real workflow to certify | Dependency | Owner retained |
|---|---|---|---|
| Conductor | Discover/confirm/run script, schedule it, interrupt/recover, inspect receipt; verify DNS/secret/SSL paths separately | A, B as required | Existing Conductor and task/execution authority |
| AI Control | Change profile/prompt, infer via selected provider, retrieve/search, execute scoped tools, resume agent if required | A, C | AI Control/provider/tool authority |
| Browser | Navigate independent session, inspect page and input, transfer bytes, detach/reconnect, terminate | D, B if required | Existing browser session authority |
| MCEL Lab | Author blueprint, compile, preview, inspect, annotate, prove and promote an actual candidate | A, C/D as needed | MCEL compiler, proof and promotion |
| Game Editor | Create/import/edit project, build asset via backend, validate and revision-save; reload identical project | B, E | Project and Revision Control authority |
| Game Surface (WebGL) | Run canonical project, input/state observation, save/reconstruct and render | E | Existing game runtime and project identity |
| Astrometric | Compute scientific case, independently verify, render and manipulate camera, recover bounded session | E | Scientific core and renderer |

Each cutover requires positive functional parity, forbidden-effect tests, backend independence (UI closed; server interruption where required), MCEL navigation/lifecycle/chrome and evidence regression, explicit rollback and removal of superseded paths after acceptance. Scope-specific backend services may remain local, remote, or on demand; do not require every operation to be network-distributed.

## Evidence, readiness, and execution order

Before the first change, regenerate the catalog using `python -m tools.backend_completeness_bc01e catalog`; run the cumulative regression suite (BC01K) if not already recorded. Reconcile current source differences from the December 6 export and inspect the live deployment registry without changing deployments. Verify the seven app inventories against current registry; include additional suboperations if any appear, preserving stable O IDs. Begin A immediately after this preflight. B and C/D can proceed on existing independent capabilities where their prerequisites already pass; E need not wait for generic multiplayer or desktop support. F managed bake-in and recovery tests accompany each admitted tranche.

For each operation, track source revision, exact route/service owner, test command, evidence report path, scope, mechanism/version, last pass, missing behavior and decision (reuse, adapt, add, defer). Store runtime evidence under `runtime/reports/` using existing runners. A static source path, a local PASS, or a test skip must never count as integrated/managed/production PASS. Reuse existing regression harnesses; do not add a new generic orchestrator/catalog merely to track the plan. Link W01–W80 weakness dispositions to these actual verified operations during acceptance, rather than declare all weaknesses closed by nominal coverage.

## Completion conditions

- All required operations have verified evidence at their applicable scope, or explicit user-approved disposition; X operations do not gate migration unless required.
- Every selected new mechanism serves a demonstrated unmet requirement; no duplicate authoritative state or privilege escalation.
- All seven remaining application migrations accepted, retained authorities verified, legacy presentation/execution removed only after parity.
- Selected managed services certified through Coolify with resource, security, outage and recovery tests; permanent regressions retained.
- Final system acceptance reconciles W01–W80 without claiming unsupported closure.

## Source and evidence limitations

This is a static inventory using the named source archive, sampled implementation and test files, and the conversation's live BC01 results. It is not an exhaustive trace of every route, an up-to-date deployment census, or an execution of the 136 proposed tests. The matrix is intentionally provisional wherever the general contract is not established. No production, runtime, Docker, or existing code changes are included in this documentation patch.
