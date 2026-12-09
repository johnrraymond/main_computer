# BC02A — Operation × Function specification

## Decision

The contract is the basis of the final seven MCEL cutovers. Freeze what a caller must be able to do before selecting a mechanism. O is the externally required operation; F is the callable functional transformation (inputs, result and observable postcondition); M is the eventual mechanism. This patch answers O×F; it deliberately does not select or deploy M. Multiple operations can share a function, and an operation may require several functions. Functions do not create new authorities.

Baseline: `backend-completeness-bc02-operational-plan.md` (136 stable operation IDs), December 6 source export `main_computer_test-20261206-183515.zip`, and user-reported BC01K acceptance (52 local candidate passes; 7 composition passes). R/P/U are static inventory dispositions, not test results; X marks a conditional contract. Source export is older than current checkout. No code, runtime routes, deployment, proof or production admission is changed. All proposed paths require review against the current checkout before mounting.

## Deliverables and counts

- 136/136 original operations mapped, including 4 conditional operations (O23, O65, O81, O93).
- 104 functional families with explicit input/output variants and existing authority boundaries.
- 192 proposed method/path contracts: 135 primary operation endpoints, 25 supporting contracts, 32 application-parity contracts. O14 shares E01 rather than inventing a second scheduler. Some proposed routes are internal authority-to-authority calls, not public API endpoints.
- `backend-completeness-bc02-api-endpoints.md` specifies HTTP contract shapes, lifecycle, errors, route reuse, mock behavior and cutover gates.
- `backend-completeness-bc02-oxf-contracts.json` is a machine-readable traceability ledger, **not** OpenAPI or executable validation schemas. No stub runner is included in this specification patch.

## O×F matrix

Primary F is the transformation responsible for the operation; other F entries are supporting contract dependencies, not requirements for a separate service. Endpoint IDs point to the endpoint document. Authentication/authorization are shared functions except when bootstrapping authentication itself. Each row retains the original acceptance objective verbatim. The row's incumbent candidate is a source clue, not confirmation of matching endpoint semantics.

| O | Operation | Inventory | Primary F | Supporting F | Endpoint contracts | Incumbent path / gap | Acceptance |
|---|---|---|---|---|---|---|---|
| O01 | Submit operation | R | F01 | F08, F09, F82, F83, F86, F92, F97, F98 | E01, S01, S22, P01, P02, P03, P04, P05, P06 | Conductor.submit; executor run | Return durable intention ID; close initiating client and retrieve same job. |
| O02 | Schedule future operation | R | F02 | F01, F08, F09, F82, F83, F86, F92, F98 | E02, S02, S03, S04, P06, P07 | Conductor.run_due; Task Manager schedules | Scheduled operation executes once after its due time, across restart. |
| O03 | Execute periodically | P | F02 | F82, F83, F98 | E03, S02, S03, S04, P07 | Conductor due-job loop; recurring semantics not established | Three recurrences with defined missed-tick behavior and stop control. |
| O04 | Execute on event | P | F03 | F62, F82, F83 | E04, S06, S07, S18, S23 | Worker/session and log event paths | Duplicate event cannot produce duplicate consequential action. |
| O05 | Sequence dependent operations | P | F04 | F01, F08, F09, F82, F83, F86, F92 | E05 | Conductor worker; executor tool loop | Dependency success/failure branches; downstream step not run on denied predecessor. |
| O06 | Concurrent operations | P | F04 | F01, F08, F09, F82, F83, F86, F92 | E06 | Executor and Worker services | Two isolated jobs overlap without corrupting receipts. |
| O07 | Distribute operations | P | F05 | F01, F08, F09, F82, F83, F86, F92 | E07 | Worker/SLH/SEH remote execution | Two admitted resources execute separate units; ownership recorded. |
| O08 | Suspend operation | U | F06 | F01, F08, F09, F82, F83, F86, F92 | E08, S22 | No general checkpoint/suspend contract established | Pause supported job at safe boundary; unsupported job refuses honestly. |
| O09 | Resume operation | U | F06 | F01, F08, F09, F82, F83, F86, F92 | E09, S22 | General resume contract not established | Resume same intention and checkpoint without repeating committed effects. |
| O10 | Cancel operation | P | F06 | F01, F08, F09, F82, F83, F86, F92 | E10, S22 | Task Manager process actions; domain-specific cancellation | Cancel queued/running job; distinguish canceled from irreversible completed effect. |
| O11 | Retry operation | P | F06 | F01, F08, F09, F82, F83, F86, F92 | E11, S22 | Existing worker and job-specific recovery | Retry transient failure with bounded policy, stable intention and attempt IDs. |
| O12 | Recover interrupted operation | P | F07 | F01, F08, F09, F82, F83, F86, F92 | E12, S22 | Worker supervision; Stable Hub recovery | Kill worker mid-job and recover terminal state without duplicate effect. |
| O13 | Inspect state/progress | R | F08 | F01, F09, F82, F83, F86, F92, F97, F98 | E13, S01, S05, P01, P07 | Conductor.status; Task Manager.snapshot; Worker.snapshot | Independent client observes monotonic state/attempt history. |
| O14 | Execute independently of initiating app | P | F01 | F08, F09, F82, F83, F86, F92 | E01, S01, S05 | Conductor worker process; executor service | Close app, then viewport process; authorized job continues and reconnects. |
| O15 | Delegate to remote resource | R | F05 | F01, F08, F09, F82, F83, F86, F92 | E15 | Worker live session, hub provider, SLH/SEH | Remote execution owner and principal verified; no bypass of paid-work gate. |
| O16 | Verify completion and deduplicate effects | P | F09 | F01, F08, F62, F82, F83, F86, F88, F92, F98 | E16, S18, S20, S22, P03 | Task Manager idempotence; navigation receipts | Retry/concurrent submit/crash around effect commit yields one effect and immutable receipt. |
| O17 | Execute Python program | R | F10 | F01, F08, F09, F82, F83, F86, F92, F98 | E17, P06 | executor_backend.run; Docker/WSL executors | Run bounded script and return stdout, exit and artifact receipt. |
| O18 | Execute JavaScript program | R | F10 | F01, F08, F09, F82, F83, F86, F92 | E18 | MCEL Node runtime and browser programs | Run deterministic JS fixture with denied out-of-scope access. |
| O19 | Execute shell command | R | F10 | F01, F08, F09, F82, F83, F86, F92, F98 | E19, P06 | Terminal server and executor | Explicit authorized command, exit code and timeout. |
| O20 | Execute compiled native program | P | F10 | F01, F08, F09, F82, F83, F86, F92, F98 | E20, P05 | Executor subprocess support; native service paths | Pinned executable, input/output identity and bounded failure. |
| O21 | Execute containerized workload | R | F10 | F01, F08, F09, F82, F83, F86, F92 | E21 | Docker executor; container runtime | Isolated workload, cleanup and resource receipt. |
| O22 | Execute GPU workload | R | F10 | F01, F08, F09, F46, F48, F82, F83, F86, F92 | E22, P19, P26 | Astrometric renderer; game GPU forge | Admitted GPU job executes within budget, releases lease on failure. |
| O23 | Execute interactive computational session | P/X | F11 | F43, F82, F83, F95 | E23, S11, S25 | Terminal session; no general remote kernel proof | If required: reconnect to kernel, interrupt, delete and deny stale session. |
| O24 | Maintain computation state across invocations | P | F11 | F01, F08, F09, F43, F82, F83, F86, F92 | E24, S25 | Domain-specific session objects | Two calls share correct state; cross-principal access denied. |
| O25 | Parallelize computational problem | P | F12 | F01, F08, F09, F82, F83, F86, F92 | E25 | Worker transport; no general partition/reduce proof | Compare deterministic split/reduce against single execution and worker-loss case. |
| O26 | Numerical and symbolic mathematics | R | F13 | F01, F08, F09, F82, F83, F86, F92 | E26 | Astrometric core; Mathics bridge | Known analytic reference and tolerance; preserve symbolic semantics. |
| O27 | Scientific simulation | R | F14 | F01, F08, F09, F82, F83, F86, F92 | E27 | Astrometric core and renderer | Reproduce known scientific case and convergence/error bounds. |
| O28 | Independently verify computational result | P | F15 | F01, F08, F09, F82, F83, F86, F92 | E28 | MCEL proof and scientific tests | Verifier detects intentionally corrupted output, not same algorithm alone. |
| O29 | Discover public web information | R | F16 | F82, F83 | E29 | AI web-search, DuckDuckGo/Tor adapters | Query two isolated sources; provenance, failure and denied network scope. |
| O30 | Retrieve information from known source | R | F17 | F82, F83 | E30 | AI search context; browser and file APIs | Retrieve exact source identity/content; handle unavailable source. |
| O31 | Extract structured information | P | F18 | F01, F08, F09, F82, F83, F86, F92 | E31 | RAG context and browser observations | Extract expected fields with source identity and malformed input denial. |
| O32 | Index information | P | F19 | F01, F08, F09, F82, F83, F86, F92 | E32 | rag_retriever.inventory; repository retrieval | Index versioned corpus; update/delete and reconcile stale records. |
| O33 | Lexical indexed search | R | F20 | F82, F83 | E33 | rag_retriever tokenization/retrieve | Golden exact term queries and deleted document exclusion. |
| O34 | Semantic indexed search | P | F20 | F82, F83 | E34 | RAG/semantic graph facilities; vector integration unproven | Known-neighbor retrieval, identity/tenant separation and stale version denial. |
| O35 | Represent relationships | R | F21 | F82, F83 | E35 | MCEL semantic_graph | Versioned graph preserves object identities and provenance. |
| O36 | Query semantic relationships | P | F21 | F82, F83 | E36 | MCEL graph extraction/audit | Known relationship query returns only authorized matching version. |
| O37 | Traverse graph relationships | P | F21 | F82, F83 | E37 | MCEL semantic graph and RAG neighbors | Correct bounded multi-hop traversal and cycle handling. |
| O38 | Aggregate and transform datasets | P | F12 | F01, F08, F09, F82, F83, F86, F92 | E38 | Executor and retrieval transformations | Aggregate fixture against independent expected result; no source mutation. |
| O39 | Establish provenance | R | F22 | F82, F83 | E39 | MCEL evidence provenance; RAG traces | Every result links source/version/hash and transformation receipt. |
| O40 | Detect source changes | P | F23 | F62, F82, F83 | E40, S18 | Revision history and project hash checks | Change, deletion and stale index detected without phantom updates. |
| O41 | Reconstruct information from evidence | P | F24 | F01, F08, F09, F82, F83, F86, F92 | E41 | Revision and data recovery; evidence stores | Reconstruct specified historical version, not latest approximation. |
| O42 | Discover AI models | P | F25 | F33, F82, F83 | E42, S14 | Provider configuration and AI Control catalogs | Catalog actual availability and capability; offline model not offered as ready. |
| O43 | Execute local inference | R | F26 | F01, F08, F09, F82, F83, F86, F92 | E43 | providers/ollama.chat; NanoJev provider | Authorized local inference, streaming completion and failure receipt. |
| O44 | Execute remote inference | R | F26 | F01, F08, F09, F82, F83, F86, F92 | E44 | providers/hub.chat; OpenAI provider | Remote result with identity, settlement constraints and no unauthorized fallback. |
| O45 | Execute embedding inference | P | F26 | F01, F08, F09, F82, F83, F86, F92 | E45 | Provider/retrieval path exists; embedding contract not proven | Fixed dimension/model ID, deterministic fixture and version compatibility. |
| O46 | Route inference by capability/resource | P | F27 | F82, F83 | E46 | AI profile and provider selection | Explicit policy chooses eligible backend; refuses unavailable capability. |
| O47 | Generate structured output | R | F26 | F01, F08, F09, F82, F83, F86, F92, F99 | E47, P20 | RAG trust/structured smoke fixtures; provider calls | Schema validation and bounded repair; invalid output never applied. |
| O48 | Execute model-directed tool calls | R | F28 | F01, F08, F09, F82, F83, F86, F92 | E48 | executor_tool_loop; Ollama.chat_with_tools | Authorized tool executes; denied call cannot mutate state. |
| O49 | Assemble computational context | R | F29 | F82, F83 | E49 | ai/context.assemble_messages; rag_retriever | Budgeted, provenance-bearing context excludes inaccessible records. |
| O50 | Execute multi-step agent process | P | F30 | F01, F08, F09, F82, F83, F86, F92 | E50 | aider_agent; executor tool loop | Multi-step task with tool policy and terminal receipt. |
| O51 | Suspend/resume agent process | U | F30 | F01, F08, F09, F82, F83, F86, F92 | E51 | General agent checkpoint contract not demonstrated | Checkpoint interrupted process and resume once without replayed effects. |
| O52 | Maintain agent state outside conversation | P | F30 | F01, F08, F09, F82, F83, F86, F92 | E52 | AI profiles and agent traces; durable run state unproven | Independent process reloads same run, with principal-scoped state. |
| O53 | Compare model performance | R | F31 | F01, F08, F09, F82, F83, F86, F92 | E53 | RAG evaluation suites and model smoke harnesses | Same inputs, rubric and model identity; reproducible comparison. |
| O54 | Verify model outputs | R | F15 | F01, F08, F09, F82, F83, F86, F92, F99 | E54, P20, P21 | RAG trust contract, typed proposal verification | Reject incorrect structured proposal and forbidden effect; no model self-certification. |
| O55 | Record and inspect AI execution | R | F32 | F08, F82, F83 | E55, S05, P32 | ai_control.begin_call/finish_call/fail_call; rag_activity | Correlate call/tool/receipt without leaking secrets. |
| O56 | Manage model/prompt configuration | R | F33 | F82, F83 | E56, S14 | ai_control profile/prompt/composable APIs | Version update/reset and active-profile selection with authorization. |
| O57 | Establish browser session | R | F34 | F40, F42, F82, F83, F95 | E57, S11, S12, P30 | mcel_backend_browser.BackendBrowser start | Independent session created and bound to principal. |
| O58 | Navigate remote browser | R | F35 | F82, F83 | E58 | BackendBrowser navigate/back/forward/reload | Navigate known fixture; deny disallowed address. |
| O59 | Inspect/manipulate DOM | P | F36 | F82, F83 | E59 | BackendBrowser click/type; screenshots; general DOM API not established | Query known element and mutate via permitted action; inspect result. |
| O60 | Execute browser-side program | U | F37 | F01, F08, F09, F82, F83, F86, F92 | E60 | General authorized page evaluation not established | Run bounded script on admitted page; deny disallowed origin/effect. |
| O61 | Capture browser presentation | R | F38 | F42, F48, F82, F83 | E61, S12, P24 | BackendBrowser screenshot/frame | Capture frame with page/session identity. |
| O62 | Transfer files into/out of session | U | F39 | F01, F08, F09, F56, F57, F82, F83, F86, F92 | E62, S08, S09, S10 | Browser upload/download contract not shown | Upload/download known bytes; reject path traversal and cross-session access. |
| O63 | Disconnect/reconnect session | P | F40 | F82, F83, F95 | E63, S11, P30 | BackendBrowser in-process session/thread | Detach UI and reconnect same state; separate server-restart semantics. |
| O64 | Maintain authenticated session state | P | F41 | F82, F83, F95 | E64, S11 | Browser session object; restart durability unproven | Retain intended auth state, isolate principals, revoke on close. |
| O65 | Establish graphical app session | U/X | F34 | F82, F83, F95 | E65, S11 | Renderer stream and terminal exist, generic desktop unproven | Only if application demands generic desktop: create isolated admitted session. |
| O66 | Stream graphical presentation | P | F38 | F42, F48, F82, F83 | E66, S12, P24, P25 | Astrometric stream.mjpg; browser screenshots | Frame stream remains responsive after reconnect; no cross-session frames. |
| O67 | Deliver keyboard/pointer input | R | F42 | F82, F83 | E67, S12 | BackendBrowser click/scroll/type/key; renderer camera | Input changes intended session only; unauthorized input rejected. |
| O68 | Terminate/isolate sessions | P | F43 | F40, F82, F83, F95 | E68, S11, S25, P30 | BackendBrowser close; executor isolation | Close resources, deny stale session IDs and verify no leaks. |
| O69 | Construct 2D object | P | F44 | F01, F08, F09, F82, F83, F86, F92, F99 | E69, P09 | Game project/file/asset routes and WebGL source | Create object via canonical project mutation and reload. |
| O70 | Construct 3D object | P | F44 | F01, F08, F09, F82, F83, F86, F92, F99 | E70, P09 | Game project API; Blender separately qualified | Build known mesh, verify geometry and import into existing project format. |
| O71 | Transform geometric objects | P | F44 | F01, F08, F09, F82, F83, F86, F92 | E71 | Game project writes and scene runtime | Transform object, independently verify coordinates and revision. |
| O72 | Import/export geometry | P | F45 | F01, F08, F09, F82, F83, F86, F92, F99, F100 | E72, P13, P14, P16 | Game asset and project import/export APIs | Round-trip supported geometry with units/axes/material identity and validation. |
| O73 | Generate/transform textures/materials | R | F46 | F01, F08, F09, F82, F83, F86, F92 | E73, P19 | game_gpu_forge_service.bake_effect_atlas | Generate known atlas/material, validate bytes, bind to correct project revision. |
| O74 | Construct/modify scene | R | F47 | F01, F08, F09, F82, F83, F86, F92, F99, F100, F101 | E74, P08, P09, P10, P11, P12, P13, P15, P16, P17, P18, P20, P21 | Game Editor project writes, gameplay templates | Create/edit scene transaction; reject stale revision and invalid asset reference. |
| O75 | Render scene | R | F48 | F01, F08, F09, F46, F82, F83, F86, F92 | E75, P19, P23, P24, P25, P26 | Game GPU forge, WebGL; Astrometric renderer | Render expected frame/artifact with version and camera identity. |
| O76 | Execute interactive simulation | R | F49 | F82, F83, F101, F102 | E76, S13, P18, P22 | Game WebGL loader and tactical AI runtime | Run existing game fixture with deterministic input trace where supported. |
| O77 | Advance deterministic simulation | P | F50 | F49, F82, F83 | E77, S13 | gamer numerical authority; Godot qualified separately | Fixed seed/input, state hashes/tolerances; document nondeterministic boundaries. |
| O78 | Apply external simulation input | P | F51 | F48, F82, F83, F102 | E78, P22, P23 | Game runtime and tactical routes; renderer camera | Authorized input reaches correct simulation tick, duplicate policy tested. |
| O79 | Inspect simulation state | P | F52 | F48, F82, F83, F102 | E79, P22, P31 | Tactical status and game runtime; renderer status | Independent snapshot exposes expected state and version. |
| O80 | Save/reconstruct simulation state | P | F53 | F49, F82, F83, F102 | E80, S13, P22 | Game project persistence; simulation snapshot proof missing | Save state, destroy disposable runtime, restore state and continue. |
| O81 | Synchronize simulation participants | U/X | F54 | F82, F83 | E81 | General multiplayer authority not proven | Only if required: concurrent participants, ordering, reconnect and denied illegal actions. |
| O82 | Execute relativistic calculations | R | F14 | F01, F08, F09, F82, F83, F86, F92 | E82 | astrometric_core.trace_ray/simulate_astrometric_lensing | Known Schwarzschild/Kerr reference as applicable; stated units and tolerance. |
| O83 | Execute ray tracing | R | F14 | F01, F08, F09, F48, F82, F83, F86, F92 | E83, P23, P24, P25 | astrometric_core.trace_ray; independent renderer | Known reference rays plus rendered output; compare CPU/GPU if applicable. |
| O84 | Validate geometric/scientific invariants | P | F15 | F01, F08, F09, F82, F83, F86, F92 | E84 | Astrometric tests; Game Editor functional tests | Independent invariant checks and deliberate invalid geometry/numerical case. |
| O85 | Persist structured records | R | F55 | F82, F83, F99 | E85, P08, P09, P17 | Conductor JSON; SLH storage; FDB; Directus | Persist/reload record; transactional requirements mapped by domain. |
| O86 | Persist binary objects | R | F56 | F01, F08, F09, F57, F82, F83, F86, F92, F99, F100 | E86, S08, S09, S10, P13, P14, P15, P16 | Executor artifacts; Game Editor assets; existing file store | Byte-exact durable object with owner, digest and cleanup policy. |
| O87 | Retrieve persistent objects | R | F57 | F01, F08, F09, F82, F83, F86, F92, F99, F100 | E87, S10, P08, P10, P14, P15, P16 | Executor artifact_path; Game Editor file/asset reads | Read intended version and deny other principal/path. |
| O88 | Execute transactional state change | R | F58 | F09, F82, F83, F99, F100 | E88, S22, P11, P16, P21 | FDB, revision transaction and navigation receipt store | Atomic state change, conflict rejection, crash recovery. |
| O89 | Version persistent objects | R | F59 | F82, F83, F99 | E89, P12 | Revision Service; project edit transactions | Version identity, commit/revert and stale-edit refusal. |
| O90 | Synchronize objects across environments | P | F60 | F01, F08, F09, F82, F83, F86, F92 | E90 | Revision remote operations; existing publication paths | Synchronize versions, detect divergent edits; no bypass of revision lock. |
| O91 | Detect/resolve concurrent modifications | R | F61 | F82, F83, F99, F100 | E91, P11, P16, P17, P21 | Project expected hashes; revision transaction | Concurrent conflicting changes produce explicit conflict or lawful merge. |
| O92 | Publish/subscribe state changes | P | F62 | F82, F83 | E92, S06, S07, S18 | Main log wait_for_recent_after; worker signals | Two independent subscribers, replay and duplicate handling. |
| O93 | Establish collaborative editing | P/X | F63 | F82, F83 | E93 | OnlyOffice integration; general shared game/MCEL editing unproven | If required: independent peers converge, enforce access and persist edits. |
| O94 | Reconstruct historical state | R | F24 | F01, F08, F09, F82, F83, F86, F92 | E94 | Revision Service historical_ops; recovery inventory | Restore specified version and verify digest. |
| O95 | Backup persistent state | R | F64 | F01, F08, F09, F82, F83, F86, F92 | E95 | bootstrap/data_recovery.backup_create | Consistent backup manifest for selected state and artifacts. |
| O96 | Restore persistent state | R | F65 | F01, F08, F09, F82, F83, F86, F92 | E96, S16 | bootstrap/data_recovery.restore_plan/restore_apply | Destructive disposable recovery with original authority and data. |
| O97 | Verify restored state | R | F66 | F01, F08, F09, F65, F82, F83, F86, F92 | E97, S16 | bootstrap/data_recovery.verify_backup/verify_sqlite | Compare hashes, database consistency and independently read restored state. |
| O98 | Construct application | R | F67 | F82, F83, F103 | E98, P27 | MCEL scaffolding, application project | Construct canonical app from defined requirements; no alternate authoring authority. |
| O99 | Compile application | R | F68 | F01, F08, F09, F82, F83, F86, F92 | E99 | mcel_app_compile.compile_application | Compile deterministic fixture; diagnostics for invalid spec. |
| O100 | Validate application specification | R | F69 | F01, F08, F09, F82, F83, F86, F92, F101, F104 | E100, P18, P29 | MCEL normalizer/IR/package validator | Reject invalid schema, missing bindings and prohibited effects. |
| O101 | Instantiate isolated app environment | R | F70 | F82, F83 | E101, S24 | MCEL standalone package; Docker executor | Instantiate package with isolated workspace and explicit capability grant. |
| O102 | Execute application independently | P | F70 | F01, F08, F09, F82, F83, F86, F92 | E102, S24 | MCEL standalone execution and backend services | Standalone app runs against permitted backend without legacy app page. |
| O103 | Inspect application runtime | R | F71 | F70, F82, F83, F103 | E103, S24, P27, P28 | MCEL observation runner; Lab semantic presentation | Inspect live semantic/runtime state tied to app/version. |
| O104 | Execute functional acceptance | R | F72 | F01, F08, F09, F82, F83, F86, F92, F104 | E104, P29 | mcel_acceptance_runner.run_pytest_binding | Run real effect tests and distinguish skip/fail/pass. |
| O105 | Execute presentation acceptance | R | F72 | F01, F08, F09, F71, F82, F83, F86, F92 | E105, P28 | MCEL layout certification; browser observations | Measure real presentation and verify reversible theme lifecycle. |
| O106 | Execute semantic acceptance | R | F72 | F01, F08, F09, F71, F82, F83, F86, F92, F103, F104 | E106, P27, P28, P29 | MCEL graph/audit and semantic proof paths | Semantic intent maps to observed correct state/effect. |
| O107 | Execute API contract tests | R | F72 | F01, F08, F09, F82, F83, F86, F92 | E107 | Existing pytest service and route tests | Positive, negative, malformed and unauthorized request tests. |
| O108 | Execute regression tests | R | F72 | F01, F08, F09, F82, F83, F86, F92 | E108 | Existing pytest/MCEL acceptance runner | Run baseline and changed dependency regressions, report skipped cases. |
| O109 | Capture diagnostic evidence | R | F73 | F82, F83, F96 | E109, S21 | MCEL evidence provenance, acceptance reports | Structured report with scope, revision and artifact references. |
| O110 | Compare expected/observed behavior | R | F15 | F01, F08, F09, F82, F83, F86, F92, F104 | E110, P29 | MCEL prove and acceptance runner | Inject known violation; acceptance fails with specific evidence. |
| O111 | Publish verified app artifact | R | F74 | F01, F08, F09, F82, F83, F86, F92, F104 | E111, P29 | MCEL app promotion; Revision Service publication | Publish only proven version with immutable identity and authorization. |
| O112 | Deploy/activate verified app | R | F74 | F01, F08, F09, F82, F83, F86, F92 | E112 | MCEL promotion; local platform lifecycle | Activate selected version; verify app registry and health. |
| O113 | Replace/rollback application | R | F74 | F01, F08, F09, F82, F83, F86, F92 | E113 | mcel_app_promote.rollback_application_promotion | Failed candidate rolls back without loss of user state. |
| O114 | Discover backend capabilities | P | F75 | F79, F82, F83, F97 | E114, S15, P01 | Local platform registry; deployment controllers; BC01 catalog | Inventory version, endpoint, owner and qualification evidence; stale entries marked. |
| O115 | Provision backend service | R | F76 | F01, F08, F09, F82, F83, F86, F92 | E115 | local_platform_lifecycle.install_site; SLH Coolify | Provision isolated service; no production changes without approval. |
| O116 | Configure backend service | R | F77 | F01, F08, F09, F82, F83, F86, F92 | E116 | Deployment controller registry; compose | Apply scoped configuration, preserve secrets and detect drift. |
| O117 | Activate/deactivate service | R | F78 | F01, F08, F09, F48, F82, F83, F86, F92 | E117, P26 | local_platform_lifecycle.website_docker_action; renderer actions | Start/stop admitted service without impacting others. |
| O118 | Inspect backend availability | R | F79 | F48, F82, F83 | E118, S15, P31 | Service health endpoints, renderer health, SLH probes | Report degraded/unknown truthfully, not just running container. |
| O119 | Reconcile desired/actual deployment | P | F80 | F01, F08, F09, F82, F83, F86, F92 | E119 | Local platform registry/lifecycle; SLH deployment management | Detect divergence; approved correction or blocked disposition. |
| O120 | Establish service identity | R | F81 | F82, F83 | E120, S19 | SLH authority and hub identity | Verify service identity across deployment/restart; deny spoofed identity. |
| O121 | Authenticate operation principal | R | F82 | — | E121 | SLH authority.authenticate; task_http_authority | Valid principal succeeds; expired/wrong credential denied. |
| O122 | Authorize operation | R | F83 | F01, F08, F09, F82, F86, F92, F98 | E122, P02, P03 | SLH policies; task authority; worker trust boundary | Allow scoped operation; refuse unauthorized effects regardless of backend. |
| O123 | Issue scoped credentials | R | F84 | F01, F08, F09, F82, F83, F86, F92, F98 | E123, P04, P05 | SLH MSK and task_http_authority.issue | Credential bound to principal, target and expiry. |
| O124 | Revoke credentials | R | F84 | F82, F83 | E124 | SLH multisession key and Gofer revocation paths | Revoke and verify no new authorized effects with old credential. |
| O125 | Isolate execution environments | R | F85 | F82, F83 | E125 | Docker executor and scoped execution tests | Deny cross-workspace/secret/network access; cleanup verified. |
| O126 | Allocate compute resources | P | F86 | F82, F83 | E126, S17 | Docker instance pool; Worker resource policy | Admit within CPU/GPU/disk budget, refuse excess and release lease. |
| O127 | Measure resource consumption | P | F87 | F82, F83 | E127 | Task Manager hardware snapshot; telemetry | Measure job-attributable resource use with stated accuracy. |
| O128 | Enforce resource constraints | R | F86 | F82, F83 | E128, S17 | hub_resource_limits; Docker executor guards; BC01 disk guards | Bounded denial before over-allocation; no global prune or safety bypass. |
| O129 | Record economic consequences | R | F88 | F09, F82, F83 | E129, S20, S22 | SLH/Stable Hub ledger and Worker settlement | One paid intention settles once; denied/unpaid action cannot charge. |
| O130 | Collect operational metrics | P | F96 | F82, F83, F89 | E130, S21 | level1_telemetry; task hardware snapshots | Metric source/unit/job identity; known fixture values independently observed. |
| O131 | Collect execution traces | P | F96 | F82, F83, F90 | E131, S21 | RAG activity and MCEL evidence | Trace spans correlate to authoritative job ID without secrets. |
| O132 | Collect operational logs | R | F96 | F82, F83, F91 | E132, S21 | main_log_service.append_many/recent | Collect structured logs, redaction and bounded retention. |
| O133 | Correlate operational evidence | P | F92 | F32, F82, F83, F96 | E133, S21, P32 | MCEL evidence provenance and job receipts | Join job, trace, logs, artifact and terminal receipt deterministically. |
| O134 | Detect operational failure | R | F93 | F48, F82, F83, F96 | E134, S21, P31 | Health probes; Worker supervisor; acceptance diagnostics | Detect failed service and record cause, not false success. |
| O135 | Recover backend failure | P | F94 | F01, F08, F09, F82, F83, F86, F92 | E135 | Stable Hub recovery; Worker supervisor; data recovery | Interrupt service and prove correct recovery/blocked terminal state. |
| O136 | Upgrade/rollback backend service | R | F78 | F01, F08, F09, F82, F83, F86, F92 | E136 | bootstrap/software_rollback; Coolify lifecycle; Gofer upgrade recovery tests | Upgrade isolated version, fail it, restore previous compatible state. |

## Functional decomposition

Each function is defined through its typed endpoint variants, not through a technology name. Primary O marks functional responsibility; related O includes supporting and parity work. The authoritative owner column is a proposed boundary to reconcile with existing ownership.

| Function | Functional family | Primary O | Related O | Endpoint variants | Authority to retain |
|---|---|---|---|---|---|
| F01 | `execution.submit` | O01, O14 | O01, O14 | E01 | Conductor / Task Manager / Worker; one owner per job class |
| F02 | `execution.schedule` | O02, O03 | O02, O03 | E02, E03, S02, S03, S04 | Conductor / Task Manager / Worker; one owner per job class |
| F03 | `execution.trigger` | O04 | O04 | E04, S23 | Conductor / Task Manager / Worker; one owner per job class |
| F04 | `execution.workflow` | O05, O06 | O05, O06 | E05, E06 | Conductor / Task Manager / Worker; one owner per job class |
| F05 | `execution.dispatch` | O07, O15 | O07, O15 | E07, E15 | Conductor / Task Manager / Worker; one owner per job class |
| F06 | `execution.control` | O08, O09, O10, O11 | O08, O09, O10, O11 | E08, E09, E10, E11 | Conductor / Task Manager / Worker; one owner per job class |
| F07 | `execution.recover` | O12 | O12 | E12 | Conductor / Task Manager / Worker; one owner per job class |
| F08 | `execution.observe` | O13 | O01, O13, O14, O55 | E13, S01, S05 | Conductor / Task Manager / Worker; one owner per job class |
| F09 | `execution.receipts` | O16 | O01, O08, O09, O10, O11, O12, O16, O88, O129 | E16, S22 | Conductor / Task Manager / Worker; one owner per job class |
| F10 | `compute.run` | O17, O18, O19, O20, O21, O22 | O17, O18, O19, O20, O21, O22 | E17, E18, E19, E20, E21, E22 | Executor / Worker / existing math or GPU owner |
| F11 | `compute.session` | O23, O24 | O23, O24 | E23, E24 | Executor / Worker / existing math or GPU owner |
| F12 | `compute.partition` | O25, O38 | O25, O38 | E25, E38 | Executor / Worker / existing math or GPU owner |
| F13 | `compute.math` | O26 | O26 | E26 | Executor / Worker / existing math or GPU owner |
| F14 | `simulation.science` | O27, O82, O83 | O27, O82, O83 | E27, E82, E83 | Existing game runtime or Astrometric core and renderer |
| F15 | `verification.check` | O28, O54, O84, O110 | O28, O54, O84, O110 | E28, E54, E84, E110 | Existing independent MCEL or domain verification owner |
| F16 | `knowledge.discover` | O29 | O29 | E29 | Existing search, retrieval and semantic-graph authority |
| F17 | `knowledge.retrieve` | O30 | O30 | E30 | Existing search, retrieval and semantic-graph authority |
| F18 | `knowledge.extract` | O31 | O31 | E31 | Existing search, retrieval and semantic-graph authority |
| F19 | `knowledge.index` | O32 | O32 | E32 | Existing search, retrieval and semantic-graph authority |
| F20 | `knowledge.search` | O33, O34 | O33, O34 | E33, E34 | Existing search, retrieval and semantic-graph authority |
| F21 | `knowledge.graph` | O35, O36, O37 | O35, O36, O37 | E35, E36, E37 | Existing search, retrieval and semantic-graph authority |
| F22 | `knowledge.provenance` | O39 | O39 | E39 | Existing search, retrieval and semantic-graph authority |
| F23 | `knowledge.watch` | O40 | O40 | E40 | Existing search, retrieval and semantic-graph authority |
| F24 | `persistence.reconstruct` | O41, O94 | O41, O94 | E41, E94 | Existing domain store / artifact / Revision Control authority |
| F25 | `intelligence.models` | O42 | O42 | E42 | AI Control / provider / native tool authority |
| F26 | `intelligence.infer` | O43, O44, O45, O47 | O43, O44, O45, O47 | E43, E44, E45, E47 | AI Control / provider / native tool authority |
| F27 | `intelligence.route` | O46 | O46 | E46 | AI Control / provider / native tool authority |
| F28 | `intelligence.tools` | O48 | O48 | E48 | AI Control / provider / native tool authority |
| F29 | `intelligence.context` | O49 | O49 | E49 | AI Control / provider / native tool authority |
| F30 | `intelligence.agent` | O50, O51, O52 | O50, O51, O52 | E50, E51, E52 | AI Control / provider / native tool authority |
| F31 | `intelligence.evaluate` | O53 | O53 | E53 | AI Control / provider / native tool authority |
| F32 | `intelligence.observe` | O55 | O55, O133 | E55, P32 | AI Control / provider / native tool authority |
| F33 | `intelligence.configure` | O56 | O42, O56 | E56, S14 | AI Control / provider / native tool authority |
| F34 | `session.create` | O57, O65 | O57, O65 | E57, E65 | Existing Browser session authority; renderer for its own sessions |
| F35 | `session.navigate` | O58 | O58 | E58 | Existing Browser session authority; renderer for its own sessions |
| F36 | `session.dom` | O59 | O59 | E59 | Existing Browser session authority; renderer for its own sessions |
| F37 | `session.evaluate` | O60 | O60 | E60 | Existing Browser session authority; renderer for its own sessions |
| F38 | `session.capture` | O61, O66 | O61, O66 | E61, E66 | Existing Browser session authority; renderer for its own sessions |
| F39 | `session.transfer` | O62 | O62 | E62 | Existing Browser session authority; renderer for its own sessions |
| F40 | `session.attach` | O63 | O57, O63, O68 | E63, P30 | Existing Browser session authority; renderer for its own sessions |
| F41 | `session.auth` | O64 | O64 | E64 | Existing Browser session authority; renderer for its own sessions |
| F42 | `session.input` | O67 | O57, O61, O66, O67 | E67, S12 | Existing Browser session authority; renderer for its own sessions |
| F43 | `session.close` | O68 | O23, O24, O68 | E68, S25 | Existing Browser session authority; renderer for its own sessions |
| F44 | `construction.geometry` | O69, O70, O71 | O69, O70, O71 | E69, E70, E71 | Game Editor project / GPU Forge / Revision Control |
| F45 | `construction.convert` | O72 | O72 | E72 | Game Editor project / GPU Forge / Revision Control |
| F46 | `construction.materials` | O73 | O22, O73, O75 | E73, P19 | Game Editor project / GPU Forge / Revision Control |
| F47 | `construction.scene` | O74 | O74 | E74 | Game Editor project / GPU Forge / Revision Control |
| F48 | `simulation.render` | O75 | O22, O61, O66, O75, O78, O79, O83, O117, O118, O134 | E75, P23, P24, P25, P26, P31 | Existing game runtime or Astrometric core and renderer |
| F49 | `simulation.run` | O76 | O76, O77, O80 | E76, S13 | Existing game runtime or Astrometric core and renderer |
| F50 | `simulation.step` | O77 | O77 | E77 | Existing game runtime or Astrometric core and renderer |
| F51 | `simulation.input` | O78 | O78 | E78 | Existing game runtime or Astrometric core and renderer |
| F52 | `simulation.observe` | O79 | O79 | E79 | Existing game runtime or Astrometric core and renderer |
| F53 | `simulation.snapshot` | O80 | O80 | E80 | Existing game runtime or Astrometric core and renderer |
| F54 | `simulation.sync` | O81 | O81 | E81 | Existing game runtime or Astrometric core and renderer |
| F55 | `persistence.records` | O85 | O85 | E85 | Existing domain store / artifact / Revision Control authority |
| F56 | `persistence.artifacts` | O86 | O62, O86 | E86, S08, S09 | Existing domain store / artifact / Revision Control authority |
| F57 | `persistence.read` | O87 | O62, O86, O87 | E87, S10 | Existing domain store / artifact / Revision Control authority |
| F58 | `persistence.transaction` | O88 | O88 | E88 | Existing domain store / artifact / Revision Control authority |
| F59 | `persistence.version` | O89 | O89 | E89 | Existing domain store / artifact / Revision Control authority |
| F60 | `persistence.sync` | O90 | O90 | E90 | Existing domain store / artifact / Revision Control authority |
| F61 | `persistence.conflict` | O91 | O91 | E91 | Existing domain store / artifact / Revision Control authority |
| F62 | `events.subscription` | O92 | O04, O16, O40, O92 | E92, S06, S07, S18 | Existing event/effect owner; durable transport beneath it |
| F63 | `persistence.collaboration` | O93 | O93 | E93 | Existing domain store / artifact / Revision Control authority |
| F64 | `recovery.backup` | O95 | O95 | E95 | Existing backup and service recovery authority |
| F65 | `recovery.restore` | O96 | O96, O97 | E96, S16 | Existing backup and service recovery authority |
| F66 | `recovery.verify` | O97 | O97 | E97 | Existing backup and service recovery authority |
| F67 | `application.author` | O98 | O98 | E98 | MCEL compiler / observation / proof / promotion |
| F68 | `application.compile` | O99 | O99 | E99 | MCEL compiler / observation / proof / promotion |
| F69 | `application.validate` | O100 | O100 | E100 | MCEL compiler / observation / proof / promotion |
| F70 | `application.environment` | O101, O102 | O101, O102, O103 | E101, E102, S24 | MCEL compiler / observation / proof / promotion |
| F71 | `application.observe` | O103 | O103, O105, O106 | E103, P28 | MCEL compiler / observation / proof / promotion |
| F72 | `verification.suite` | O104, O105, O106, O107, O108 | O104, O105, O106, O107, O108 | E104, E105, E106, E107, E108 | Existing independent MCEL or domain verification owner |
| F73 | `verification.evidence` | O109 | O109 | E109 | Existing independent MCEL or domain verification owner |
| F74 | `application.promote` | O111, O112, O113 | O111, O112, O113 | E111, E112, E113 | MCEL compiler / observation / proof / promotion |
| F75 | `infrastructure.discover` | O114 | O114 | E114 | Coolify / existing deployment controller |
| F76 | `infrastructure.provision` | O115 | O115 | E115 | Coolify / existing deployment controller |
| F77 | `infrastructure.configure` | O116 | O116 | E116 | Coolify / existing deployment controller |
| F78 | `infrastructure.lifecycle` | O117, O136 | O117, O136 | E117, E136 | Coolify / existing deployment controller |
| F79 | `infrastructure.observe` | O118 | O114, O118 | E118, S15 | Coolify / existing deployment controller |
| F80 | `infrastructure.reconcile` | O119 | O119 | E119 | Coolify / existing deployment controller |
| F81 | `governance.identity` | O120 | O120 | E120, S19 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F82 | `governance.authenticate` | O121 | O121 | E121 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F83 | `governance.authorize` | O122 | O122 | E122 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F84 | `governance.credentials` | O123, O124 | O123, O124 | E123, E124 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F85 | `governance.isolate` | O125 | O125 | E125 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F86 | `governance.resources` | O126, O128 | O126, O128 | E126, E128, S17 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F87 | `governance.meter` | O127 | O127 | E127 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F88 | `governance.settlement` | O129 | O16, O129 | E129, S20 | SLH/SEH / Task HTTP / Worker / Stable Hub policy and ledger |
| F89 | `observability.metrics` | Supporting only | O130 | E130 | Existing log / telemetry / evidence authority |
| F90 | `observability.traces` | Supporting only | O131 | E131 | Existing log / telemetry / evidence authority |
| F91 | `observability.logs` | Supporting only | O132 | E132 | Existing log / telemetry / evidence authority |
| F92 | `observability.correlate` | O133 | O133 | E133 | Existing log / telemetry / evidence authority |
| F93 | `observability.detect` | O134 | O134 | E134 | Existing log / telemetry / evidence authority |
| F94 | `recovery.service` | O135 | O135 | E135 | Existing backup and service recovery authority |
| F95 | `session.observe` | Supporting only | O23, O57, O63, O64, O65, O68 | S11 | Existing Browser session authority; renderer for its own sessions |
| F96 | `observability.ingest` | O130, O131, O132 | O109, O130, O131, O132, O133, O134 | S21 | Existing log / telemetry / evidence authority |
| F97 | `conductor.catalog` | Supporting only | O01, O13, O114 | P01 | Existing Conductor and external effect owner |
| F98 | `conductor.actions` | Supporting only | O01, O02, O03, O13, O16, O17, O19, O20, O122, O123 | P02, P03, P04, P05, P06, P07 | Existing Conductor and external effect owner |
| F99 | `construction.projects` | Supporting only | O47, O54, O69, O70, O72, O74, O85, O86, O87, O88, O89, O91 | P08, P09, P10, P11, P12, P13, P14, P17, P20, P21 | Game Editor project / GPU Forge / Revision Control |
| F100 | `construction.project_files` | Supporting only | O72, O74, O86, O87, O88, O91 | P15, P16 | Game Editor project / GPU Forge / Revision Control |
| F101 | `construction.gameplay` | Supporting only | O74, O76, O100 | P18 | Game Editor project / GPU Forge / Revision Control |
| F102 | `simulation.gameplay` | Supporting only | O76, O78, O79, O80 | P22 | Existing game runtime or Astrometric core and renderer |
| F103 | `application.annotations` | Supporting only | O98, O103, O106 | P27 | MCEL compiler / observation / proof / promotion |
| F104 | `application.prove` | Supporting only | O100, O104, O106, O110, O111 | P29 | MCEL compiler / observation / proof / promotion |

## Readiness and dependency decisions

Do not interpret an R row as implemented target API. Each endpoint begins `PROPOSED_NOT_BOUND`; the next patch must classify each as `INCUMBENT_BOUND`, `ADAPTER_REQUIRED`, or `STUBBED` after inspecting current routes. A conditional contract must be explicitly disabled unless its application requirement is accepted. Maintain all 136 operations in the ledger even if four are deferred. Shared obligations: principal scope; immutable intention for effects; authoritative receipts; resource admission; evidence identity; no duplicate scheduler or domain store. O08/O09 apply only at safe checkpoints, not arbitrary process suspension. O16 is achieved by owner-side commit/dedup and recovery, not by reading a receipt alone. O92 requires owner-side publication plus independent replay/ack. O120 requires authoritative enrollment plus readback; O129 requires ledger/Worker settlement plus readback. O130–132 require authenticated evidence ingestion plus scoped observation.

## Implementation sequence after specification review

1. Reconcile the current checkout against the route observations, bind existing exact contracts without duplicate public routes, and resolve unresolved type/enum schemas. Preserve the existing clients during migration.
2. Build an isolated mock API and registry from the approved contracts. Test every endpoint against typed schemas, auth/denial, lifecycle and fixture behavior; mock receipts cannot enter live ledgers. Missing live implementation returns a machine-readable unavailable result, never fabricated success.
3. Wire incumbent functions and prove real effects independently of UI. Replace only remaining mandatory stubs with qualified mechanisms. Use application parity workflows below as the cutover order; contracts do not require all 75 technologies.
4. Run contract tests and separate live functional/resilience tests; admit managed services through Coolify progressively. Zero mandatory production stubs and zero unverified critical effects before cutover. Do not delete incumbent routes before parity and rollback acceptance.

The endpoint specification includes the application-specific parity obligations and binding evidence. The next patch is the **mock/stub contract implementation**, not a technology deployment patch.
