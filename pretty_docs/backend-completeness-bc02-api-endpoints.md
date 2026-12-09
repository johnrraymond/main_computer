# BC02A — Target backend API endpoint specification

## Contract status and scope

This is the proposed contract inventory for the final MCEL cutover, not a new live API. The O×F matrix (`backend-completeness-bc02-oxf-matrix.md`) maps all 136 original operations to 104 functional families. This document specifies 192 method/path contracts including lifecycle helpers and application parity. `/api/backend/v1` is a **provisional canonical naming scheme**: before implementing a route, reconcile it with the current repository. If an incumbent endpoint already satisfies the same contract, bind its existing route or translate at the existing API boundary; do not add a second public route or service solely to match this spelling. The target API is logically complete against this enumerated baseline, not proven exhaustive against the latest application source. No endpoint is mounted by this patch.

## 1. Common contract

### Transport and ownership

- JSON requests/responses except explicit binary content and negotiated stream transport. Every path ID is an opaque scoped identifier, not a filesystem path or a credential. Query parameters appear with `?` in the input column. `-` means no additional body; common headers and path parameters still apply. `T?` is optional; `T[]` is a bounded array. Unspecified fields must be rejected in the eventual schemas. `Json` is a deliberately unresolved, bounded domain-specific object to be replaced with the appropriate existing schema or a versioned discriminated schema before the mock implementation is accepted. No arbitrary provider configuration, shell arguments, host paths or secrets via `Json`.
- Authenticate the transport through existing authorities; derive principal and scope server-side. For bootstrap authentication use the established credential exchange, not a recursive requirement for an authenticated principal. Do not place raw credentials in paths, responses, events or logs. Keep current localhost, same-origin, CSRF and network controls; remote access requires an explicit admitted transport. `/internal/` contracts are owner-to-owner only, not callable by arbitrary application users. Prefer in-process binding where appropriate; they need not be separate HTTP listeners.
- Mutation requests carry `Idempotency-Key` (per principal, authority, operation and immutable payload), expected version where applicable, and existing authorization/confirmation references. The owner derives stable intention identity and effect keys. Retry same intent with same payload returns the same durable receipt or ongoing state; conflicting reuse returns 409. An irreversible external effect that cannot be safely replayed enters reconciliation, not automatic repetition. A successful submission is not proof of an effect or settlement.
- Read-only requests are scoped and paginated; never mutate state through GET. POST queries can be non-mutating and need not create a job or effect receipt. DELETE and PATCH require existing scoped authority and conflict checks; conditional request headers (If-Match where relevant) carry versions for deletes without bodies. A read cannot reveal inaccessible existence. No generic transaction, evaluator, resource lease or execution route grants broader permission than its underlying authority.
- `Job` results use 202 when work is accepted but unfinished and 200 for an existing terminal result or immediate read. Completed result carries a real owner-issued receipt; failed job has typed problem evidence. Synchronous creations use 201 or 200 on idempotent replay; normal reads and controls use 200 or 202 as applicable. Every successful response includes `request_id`, `operation_id`, `api_version`, `mode` (`live` or `mock`), and `data`; mock mode also includes fixture ID. For bytes/stream use headers carrying equivalent identity and negotiated media type. Current incumbent HTTP responses are adapted rather than changed without compatibility acceptance.

### Error and availability semantics

| Status | Code / purpose |
|---|---|
| 400 / 422 | `INVALID_REQUEST` / `INVALID_SCHEMA`: no operation effect |
| 401 | `AUTHENTICATION_REQUIRED` or invalid/expired credential |
| 403 | `FORBIDDEN`: scope, policy, origin, confirmation or approval denied |
| 404 | `NOT_FOUND`: scoped resource absent or hidden |
| 409 | `CONFLICT`, `IDEMPOTENCY_CONFLICT`, `INVALID_TRANSITION`, `STALE_VERSION`, `RECONCILIATION_REQUIRED` |
| 413 | `PAYLOAD_TOO_LARGE` |
| 429 | `RESOURCE_LIMIT` / `RATE_LIMITED`; bounded retry advice when known |
| 501 | `CAPABILITY_NOT_IMPLEMENTED`: contract declared, no live effect |
| 503 | `DEPENDENCY_UNAVAILABLE` or `CAPABILITY_DISABLED`: dependency not admitted, conditional contract disabled, or temporarily unavailable |
| 502 / 504 | `UPSTREAM_FAILURE` / `DEADLINE_EXCEEDED`; no false success, owner reconciles uncertain effects |

Problem shape: `code`, redacted `message`, `request_id`, `operation_id`, `retryable`, optional scoped `evidence` and `details`. Job errors also retain immutable intention/attempt identities. Distinguish partial results from complete success; report unavailable upstreams and unsupported capabilities, not empty fabricated results.

### Lifecycle

Jobs: accepted → queued → running → succeeded / failed / canceled. Queued may be canceled directly; running may enter cancel_requested, checkpointing → suspended → queued, retry_wait → queued, or reconciling after uncertain worker/effect outcome. Terminal state and committed receipt are immutable; explicit retry of a retryable failed attempt creates a new attempt under the same authorized intention, not a second committed effect; retain prior terminal attempt history. Suspend is cooperative and only for advertised checkpointable jobs. Cancellation does not undo a committed effect. Scheduled occurrence identity is derived from immutable schedule ID and due occurrence; recurrence defines missed-tick policy and time zone, not UI timers. A disconnect does not cancel a detached job. Remote worker admission, paid-work and financial gates remain unchanged.

Sessions: creating → ready → closing → closed, with failed/expired/degraded explicit; attachments can detach and reconnect without recreating the session. Server restart recovery is a separately advertised capability. Session input and simulation steps are ordered by owner version/tick. Snapshot restore requires compatible schema/runtime and a verified digest; participant synchronization stays conditional. Frame/stream access is scoped and bounded; preserve existing browser JSON frame, Astrometric JPEG/MJPEG, and authenticated transport until negotiated replacements pass.

### Common types (design-level schemas)

| Type | Required structure and invariant |
|---|---|
| Id, Text, Int, Bool, Time, Digest | Opaque scoped ID; bounded UTF-8 string; finite integer; boolean; RFC 3339 timestamp with offset; lowercase SHA-256 hex (64 chars). Limits and units per domain. |
| Ref | `id`, `kind`, `authority`, `version`; optional `sha256`, `media_type`, `size`; owner resolves scoped identity, never trusts supplied authority or host path. |
| JobSpec | `kind`, `operation_id`, `inputs:Ref[]`, `parameters` (kind-specific schema), `limits:Limits`, `lifetime` (detached or session-bound), optional schedule/placement and approval refs; approved job kind only. |
| Job | `job_id`, `intention_id`, `attempt_id`, `owner`, `state`, `version`, timestamps, progress, checkpoint/ref when supported, outputs, error and receipt refs; never fabricate terminal state. |
| Schedule / Recurrence / RetryPolicy | Schedule ID, version, enabled, spec, next due; recurrence uses interval or calendar rule, timezone, start/end and missed-tick policy; retry policy includes attempts, backoff, deadline and allowed failure classes. |
| WorkflowStep / Edge | Step ID, approved JobSpec, input/output bindings; edges identify typed source and target IDs and condition; reject cycles where DAG required, denied dependencies and dangling IDs. Graph relationships additionally carry predicate and provenance. |
| Limits / Placement / Usage | CPU, memory bytes, disk bytes, wall duration, optional GPU count/type, network policy; placement is admitted local/remote resource selection; usage includes measured quantity/unit/window/source and job/lease identity. |
| CommandSpec | Pinned executable or approved script reference, bounded args, scoped inputs, admitted working environment, allowlisted environment refs; no raw secret or host escape. |
| Receipt | `receipt_id`, `intention_id`, `effect_key`, `authority`, `state`, `committed_at`, input/output evidence and optional settlement ref; immutable authoritative result; mock receipt explicitly non-admissible. |
| Session | `session_id`, `kind`, owner, state, version, expiry, advertised capabilities, resource scope and attachment count; optional checkpoint/state ref. |
| StreamRef / Event | Scoped stream ID, transport, expiry, resume cursor; event ID, topic, sequence, timestamp, originating intention/receipt and payload ref; replay/ack is distinct from effect commit. |
| Hit / Model | Source/object ref, title, score with method, provenance; model ID/version, provider owner, capabilities, availability, supported context/limits and optional cost policy reference. |
| Capability / Health / Decision | Capability operation ID, contract version, binding status, admission status, owner, evidence and reason; health state ready/degraded/unavailable/unknown, timestamp and evidence; decision allow/deny, policy version, scope, reason, expiry. |
| Metric / Problem | Metric name, numeric value, unit, time, source and scope; problem as above. |
| InputEvent | Discriminated keyboard/pointer/scroll/text/controller event, bounded coordinates, tick/version and session; validate domain allowlist. |
| CredentialInput | Existing typed credential exchange (opaque credential handle or protected credential input only where incumbent authority requires it); no serialization into diagnostics or mock/live receipts. |

The following closed enum values are proposed contract vocabulary, not assertions about incumbent implementation strings. Map to existing action constants; unsupported variant returns explicit unavailable rather than silent fallback.

| Enum | Proposed values |
|---|---|
| AgentControl | suspend, resume, cancel |
| ConfigKind / ConfigAction | profile, prompt, composable; create, save, duplicate, delete, reset, set_active (kind-specific restrictions) |
| NavigationAction / DomAction | navigate, back, forward, reload; query, inspect, click, fill (bounded selector and permitted origin) |
| TransferDirection / AttachAction / AuthStateAction | upload, download; attach, detach; retain, restore, clear (scoped encrypted auth state only) |
| SimulationControl / SnapshotAction / ParticipantAction | pause, resume, stop; save, restore; join, leave, reconnect |
| ServiceAction / ReconcileMode / VersionAction | start, stop, restart; inspect, apply; upgrade, rollback |
| EvidenceKind | metric, trace, log, diagnostic |
| AnnotationAction | read, save, delete |
| EntryKind / EntryAction | file, asset, script; read, create, write, upload, move, delete (kind-specific allowlist) |
| PackAction | load, source |
| TacticalAction | prepare, start_battle, stop_battle, decide, reset |
| SurfaceAction | open, touch, release |

Where request parameters are optional, discriminants determine required fields: resume requires a checkpoint, navigate requires URL, DOM fill requires value, restore requires snapshot/state ref, upload requires artifact, move requires destination, mutation requires expected version when editing existing state, apply requires approval, and rollback requires a verified compatible target. Path IDs, common headers, bounds, allowed enum combinations, field-level schemas, pagination defaults and binary/stream protocol must be made machine-validating in the next patch; this document is a typed interface design rather than final OpenAPI.

## 2. Endpoint inventory

Paths in this table are relative to proposed `/api/backend/v1`. E rows are primary operation contracts, S rows are lifecycle/authority helpers, P rows are application-specific parity obligations discovered from the baseline. O IDs map back to the matrix. All rows start unbound; incumbent candidates are listed in the O×F matrix and route reconciliation below. X means all linked operations are conditional. A POST may be a read-only query or a job/mutation as described in its postcondition. All protected effects inherit the common authority and receipt law.

### Primary operation contracts

| ID | F | Method and proposed path | Input fields | Output fields | Linked O | Functional postcondition |
|---|---|---|---|---|---|---|
| E01 | F01 | `POST /execution/jobs` | `spec:JobSpec` | `job:Job` | O01, O14 | Return durable intention ID; close initiating client and retrieve same job. |
| E02 | F02 | `POST /execution/schedules` | `spec:JobSpec,due_at:Time` | `schedule:Schedule` | O02 | Scheduled operation executes once after its due time, across restart. |
| E03 | F02 | `POST /execution/schedules/recurring` | `spec:JobSpec,recurrence:Recurrence` | `schedule:Schedule` | O03 | Three recurrences with defined missed-tick behavior and stop control. |
| E04 | F03 | `POST /execution/triggers` | `spec:JobSpec,subscription:Ref,filter:Json` | `trigger:Ref` | O04 | Duplicate event cannot produce duplicate consequential action. |
| E05 | F04 | `POST /execution/workflows` | `steps:WorkflowStep[],dependencies:Edge[]` | `job:Job` | O05 | Dependency success/failure branches; downstream step not run on denied predecessor. |
| E06 | F04 | `POST /execution/batches` | `jobs:JobSpec[],max_parallel:Int` | `job:Job` | O06 | Two isolated jobs overlap without corrupting receipts. |
| E07 | F05 | `POST /execution/dispatches` | `job_id:Id,partitions:Ref[],placement:Placement` | `job:Job` | O07 | Two admitted resources execute separate units; ownership recorded. |
| E08 | F06 | `POST /execution/jobs/{job_id}/suspend` | `expected_version:Int` | `job:Job` | O08 | Pause supported job at safe boundary; unsupported job refuses honestly. |
| E09 | F06 | `POST /execution/jobs/{job_id}/resume` | `checkpoint:Ref,expected_version:Int` | `job:Job` | O09 | Resume same intention and checkpoint without repeating committed effects. |
| E10 | F06 | `POST /execution/jobs/{job_id}/cancel` | `expected_version:Int,reason:Text` | `job:Job` | O10 | Cancel queued/running job; distinguish canceled from irreversible completed effect. |
| E11 | F06 | `POST /execution/jobs/{job_id}/retry` | `expected_version:Int,policy:RetryPolicy` | `job:Job` | O11 | Retry transient failure with bounded policy, stable intention and attempt IDs. |
| E12 | F07 | `POST /execution/jobs/{job_id}/recover` | `expected_version:Int` | `job:Job` | O12 | Kill worker mid-job and recover terminal state without duplicate effect. |
| E13 | F08 | `GET /execution/jobs/{job_id}` | `-` | `job:Job` | O13 | Independent client observes monotonic state/attempt history. |
| E15 | F05 | `POST /execution/delegations` | `job_id:Id,resource:Ref,authorization:Ref` | `job:Job` | O15 | Remote execution owner and principal verified; no bypass of paid-work gate. |
| E16 | F09 | `GET /execution/jobs/{job_id}/receipt` | `-` | `receipt:Receipt` | O16 | Retry/concurrent submit/crash around effect commit yields one effect and immutable receipt. |
| E17 | F10 | `POST /computation/python` | `program:Ref,inputs:Ref[],limits:Limits` | `job:Job` | O17 | Run bounded script and return stdout, exit and artifact receipt. |
| E18 | F10 | `POST /computation/javascript` | `program:Ref,inputs:Ref[],limits:Limits` | `job:Job` | O18 | Run deterministic JS fixture with denied out-of-scope access. |
| E19 | F10 | `POST /computation/commands` | `command:CommandSpec,limits:Limits` | `job:Job` | O19 | Explicit authorized command, exit code and timeout. |
| E20 | F10 | `POST /computation/native` | `executable:Ref,args:Text[],inputs:Ref[],limits:Limits` | `job:Job` | O20 | Pinned executable, input/output identity and bounded failure. |
| E21 | F10 | `POST /computation/containers` | `image:Ref,command:CommandSpec,limits:Limits` | `job:Job` | O21 | Isolated workload, cleanup and resource receipt. |
| E22 | F10 | `POST /computation/gpu` | `workload:Ref,inputs:Ref[],limits:Limits` | `job:Job` | O22 | Admitted GPU job executes within budget, releases lease on failure. |
| E23 (X) | F11 | `POST /computation/sessions` | `runtime:Text,limits:Limits` | `session:Session` | O23 | If required: reconnect to kernel, interrupt, delete and deny stale session. |
| E24 | F11 | `POST /computation/sessions/{session_id}/invocations` | `program:Ref,inputs:Ref[],expected_version:Int` | `job:Job` | O24 | Two calls share correct state; cross-principal access denied. |
| E25 | F12 | `POST /computation/parallel` | `workload:Ref,partitions:Ref[],reducer:Ref,limits:Limits` | `job:Job` | O25 | Compare deterministic split/reduce against single execution and worker-loss case. |
| E26 | F13 | `POST /computation/math` | `expression:Text,mode:Text,precision:Int` | `job:Job` | O26 | Known analytic reference and tolerance; preserve symbolic semantics. |
| E27 | F14 | `POST /computation/scientific-runs` | `model:Ref,parameters:Json,units:Text,limits:Limits` | `job:Job` | O27 | Reproduce known scientific case and convergence/error bounds. |
| E28 | F15 | `POST /verification/computations` | `result:Ref,oracle:Ref,tolerance:Json` | `job:Job` | O28 | Verifier detects intentionally corrupted output, not same algorithm alone. |
| E29 | F16 | `POST /knowledge/web-search` | `query:Text,providers:Text[],limit:Int` | `hits:Hit[],failures:Problem[]` | O29 | Query two isolated sources; provenance, failure and denied network scope. |
| E30 | F17 | `POST /knowledge/retrievals` | `source:Ref,version:Text` | `content:Ref,provenance:Ref` | O30 | Retrieve exact source identity/content; handle unavailable source. |
| E31 | F18 | `POST /knowledge/extractions` | `source:Ref,schema:Ref` | `job:Job` | O31 | Extract expected fields with source identity and malformed input denial. |
| E32 | F19 | `POST /knowledge/indexes/{index_id}/updates` | `sources:Ref[],deletions:Ref[],expected_version:Int` | `job:Job` | O32 | Index versioned corpus; update/delete and reconcile stale records. |
| E33 | F20 | `POST /knowledge/lexical-search` | `index:Ref,query:Text,limit:Int` | `hits:Hit[]` | O33 | Golden exact term queries and deleted document exclusion. |
| E34 | F20 | `POST /knowledge/semantic-search` | `index:Ref,query:Text,embedding_model:Ref,limit:Int` | `hits:Hit[]` | O34 | Known-neighbor retrieval, identity/tenant separation and stale version denial. |
| E35 | F21 | `POST /knowledge/graphs/{graph_id}/relationships` | `edges:Edge[],expected_version:Int` | `version:Ref` | O35 | Versioned graph preserves object identities and provenance. |
| E36 | F21 | `POST /knowledge/graphs/{graph_id}/queries` | `query:Text,version:Text,limit:Int` | `matches:Json[],provenance:Ref` | O36 | Known relationship query returns only authorized matching version. |
| E37 | F21 | `POST /knowledge/graphs/{graph_id}/traversals` | `start:Ref,max_depth:Int,edge_types:Text[],limit:Int` | `matches:Json[],provenance:Ref` | O37 | Correct bounded multi-hop traversal and cycle handling. |
| E38 | F12 | `POST /computation/datasets/transform` | `inputs:Ref[],transformation:Ref,limits:Limits` | `job:Job` | O38 | Aggregate fixture against independent expected result; no source mutation. |
| E39 | F22 | `GET /knowledge/provenance/{evidence_id}` | `-` | `provenance:Ref,chain:Ref[]` | O39 | Every result links source/version/hash and transformation receipt. |
| E40 | F23 | `POST /knowledge/source-watches` | `source:Ref,baseline:Ref,policy:Json` | `watch:Ref` | O40 | Change, deletion and stale index detected without phantom updates. |
| E41 | F24 | `POST /persistence/reconstructions` | `object:Ref,version:Text,evidence:Ref[]` | `job:Job` | O41 | Reconstruct specified historical version, not latest approximation. |
| E42 | F25 | `GET /intelligence/models` | `?capability:Text` | `models:Model[]` | O42 | Catalog actual availability and capability; offline model not offered as ready. |
| E43 | F26 | `POST /intelligence/inferences/local` | `model:Ref,input:Ref,profile:Ref,limits:Limits` | `job:Job` | O43 | Authorized local inference, streaming completion and failure receipt. |
| E44 | F26 | `POST /intelligence/inferences/remote` | `model:Ref,input:Ref,profile:Ref,authorization:Ref,limits:Limits` | `job:Job` | O44 | Remote result with identity, settlement constraints and no unauthorized fallback. |
| E45 | F26 | `POST /intelligence/embeddings` | `model:Ref,input:Ref,limits:Limits` | `job:Job` | O45 | Fixed dimension/model ID, deterministic fixture and version compatibility. |
| E46 | F27 | `POST /intelligence/routing-decisions` | `requirements:Json,profile:Ref,limits:Limits` | `decision:Ref,eligible:Model[]` | O46 | Explicit policy chooses eligible backend; refuses unavailable capability. |
| E47 | F26 | `POST /intelligence/inferences/structured` | `model:Ref,input:Ref,schema:Ref,profile:Ref,limits:Limits` | `job:Job` | O47 | Schema validation and bounded repair; invalid output never applied. |
| E48 | F28 | `POST /intelligence/tool-invocations` | `run_id:Id,tool:Ref,args:Json,authorization:Ref` | `job:Job` | O48 | Authorized tool executes; denied call cannot mutate state. |
| E49 | F29 | `POST /intelligence/contexts` | `sources:Ref[],query:Text,budget:Int` | `context:Ref,provenance:Ref` | O49 | Budgeted, provenance-bearing context excludes inaccessible records. |
| E50 | F30 | `POST /intelligence/agents/runs` | `goal:Text,profile:Ref,context:Ref,tools:Ref[],limits:Limits` | `job:Job` | O50 | Multi-step task with tool policy and terminal receipt. |
| E51 | F30 | `POST /intelligence/agents/runs/{job_id}/control` | `action:AgentControl,expected_version:Int,checkpoint:Ref?` | `job:Job` | O51 | Checkpoint interrupted process and resume once without replayed effects. |
| E52 | F30 | `GET /intelligence/agents/runs/{job_id}` | `-` | `job:Job,checkpoint:Ref?` | O52 | Independent process reloads same run, with principal-scoped state. |
| E53 | F31 | `POST /intelligence/evaluations` | `models:Ref[],corpus:Ref,rubric:Ref,limits:Limits` | `job:Job` | O53 | Same inputs, rubric and model identity; reproducible comparison. |
| E54 | F15 | `POST /verification/model-outputs` | `output:Ref,oracle:Ref,schema:Ref?` | `job:Job` | O54 | Reject incorrect structured proposal and forbidden effect; no model self-certification. |
| E55 | F32 | `GET /intelligence/calls` | `?job_id:Id,cursor:Text?` | `calls:Json[],cursor:Text?` | O55 | Correlate call/tool/receipt without leaking secrets. |
| E56 | F33 | `POST /intelligence/configurations` | `kind:ConfigKind,action:ConfigAction,target:Ref?,value:Json?,expected_version:Int?` | `configuration:Ref` | O56 | Version update/reset and active-profile selection with authorization. |
| E57 | F34 | `POST /sessions/browser` | `policy:Ref,limits:Limits` | `session:Session` | O57 | Independent session created and bound to principal. |
| E58 | F35 | `POST /sessions/{session_id}/navigation` | `action:NavigationAction,url:Text?,expected_version:Int` | `session:Session` | O58 | Navigate known fixture; deny disallowed address. |
| E59 | F36 | `POST /sessions/{session_id}/dom` | `action:DomAction,selector:Text,value:Json?,expected_version:Int` | `result:Json,session:Session` | O59 | Query known element and mutate via permitted action; inspect result. |
| E60 | F37 | `POST /sessions/{session_id}/evaluations` | `program:Ref,origin:Text,limits:Limits` | `job:Job` | O60 | Run bounded script on admitted page; deny disallowed origin/effect. |
| E61 | F38 | `GET /sessions/{session_id}/frame` | `-` | `artifact:Ref,frame_version:Int` | O61 | Capture frame with page/session identity. |
| E62 | F39 | `POST /sessions/{session_id}/transfers` | `direction:TransferDirection,artifact:Ref?,target:Text,limits:Limits` | `job:Job` | O62 | Upload/download known bytes; reject path traversal and cross-session access. |
| E63 | F40 | `POST /sessions/{session_id}/attachments` | `action:AttachAction,attachment_id:Id?` | `session:Session,attachment:Ref?` | O63 | Detach UI and reconnect same state; separate server-restart semantics. |
| E64 | F41 | `POST /sessions/{session_id}/auth-state` | `action:AuthStateAction,credential:Ref?,state:Ref?` | `session:Session,state:Ref?` | O64 | Retain intended auth state, isolate principals, revoke on close. |
| E65 (X) | F34 | `POST /sessions/graphical` | `application:Ref,policy:Ref,limits:Limits` | `session:Session` | O65 | Only if application demands generic desktop: create isolated admitted session. |
| E66 | F38 | `GET /sessions/{session_id}/stream` | `?cursor:Text?` | `stream:StreamRef` | O66 | Frame stream remains responsive after reconnect; no cross-session frames. |
| E67 | F42 | `POST /sessions/{session_id}/input` | `event:InputEvent,expected_version:Int` | `session:Session` | O67 | Input changes intended session only; unauthorized input rejected. |
| E68 | F43 | `DELETE /sessions/{session_id}` | `-` | `receipt:Receipt` | O68 | Close resources, deny stale session IDs and verify no leaks. |
| E69 | F44 | `POST /construction/geometry/2d` | `project:Ref,spec:Ref,limits:Limits` | `job:Job` | O69 | Create object via canonical project mutation and reload. |
| E70 | F44 | `POST /construction/geometry/3d` | `project:Ref,spec:Ref,limits:Limits` | `job:Job` | O70 | Build known mesh, verify geometry and import into existing project format. |
| E71 | F44 | `POST /construction/geometry/transforms` | `object:Ref,transform:Json,units:Text` | `job:Job` | O71 | Transform object, independently verify coordinates and revision. |
| E72 | F45 | `POST /construction/geometry/conversions` | `object:Ref,format:Text,units:Text,axes:Text` | `job:Job` | O72 | Round-trip supported geometry with units/axes/material identity and validation. |
| E73 | F46 | `POST /construction/materials` | `project:Ref,spec:Ref,limits:Limits` | `job:Job` | O73 | Generate known atlas/material, validate bytes, bind to correct project revision. |
| E74 | F47 | `POST /construction/scenes/{scene_id}/edits` | `project:Ref,changes:Ref,expected_version:Int` | `version:Ref,receipt:Receipt` | O74 | Create/edit scene transaction; reject stale revision and invalid asset reference. |
| E75 | F48 | `POST /simulation/renders` | `scene:Ref,camera:Json,settings:Json,limits:Limits` | `job:Job` | O75 | Render expected frame/artifact with version and camera identity. |
| E76 | F49 | `POST /simulation/runs` | `project:Ref,configuration:Ref,seed:Int,limits:Limits` | `session:Session` | O76 | Run existing game fixture with deterministic input trace where supported. |
| E77 | F50 | `POST /simulation/runs/{session_id}/steps` | `count:Int,expected_tick:Int` | `snapshot:Ref,tick:Int` | O77 | Fixed seed/input, state hashes/tolerances; document nondeterministic boundaries. |
| E78 | F51 | `POST /simulation/runs/{session_id}/input` | `event:InputEvent,expected_tick:Int` | `receipt:Receipt,tick:Int` | O78 | Authorized input reaches correct simulation tick, duplicate policy tested. |
| E79 | F52 | `GET /simulation/runs/{session_id}` | `-` | `snapshot:Ref,tick:Int,session:Session` | O79 | Independent snapshot exposes expected state and version. |
| E80 | F53 | `POST /simulation/runs/{session_id}/snapshots` | `action:SnapshotAction,snapshot:Ref?,expected_tick:Int` | `snapshot:Ref,session:Session` | O80 | Save state, destroy disposable runtime, restore state and continue. |
| E81 (X) | F54 | `POST /simulation/runs/{session_id}/participants` | `action:ParticipantAction,participant:Ref,expected_tick:Int` | `membership:Ref` | O81 | Only if required: concurrent participants, ordering, reconnect and denied illegal actions. |
| E82 | F14 | `POST /computation/relativity` | `metric:Ref,initial_conditions:Json,units:Text,tolerance:Json,limits:Limits` | `job:Job` | O82 | Known Schwarzschild/Kerr reference as applicable; stated units and tolerance. |
| E83 | F14 | `POST /computation/ray-traces` | `scene:Ref,rays:Ref,units:Text,tolerance:Json,limits:Limits` | `job:Job` | O83 | Known reference rays plus rendered output; compare CPU/GPU if applicable. |
| E84 | F15 | `POST /verification/invariants` | `object:Ref,invariants:Ref,tolerance:Json` | `job:Job` | O84 | Independent invariant checks and deliberate invalid geometry/numerical case. |
| E85 | F55 | `POST /persistence/records` | `collection:Ref,record:Json,expected_version:Int?` | `record:Ref,receipt:Receipt` | O85 | Persist/reload record; transactional requirements mapped by domain. |
| E86 | F56 | `POST /persistence/artifacts` | `media_type:Text,size:Int,sha256:Digest,upload:Ref` | `artifact:Ref,receipt:Receipt` | O86 | Byte-exact durable object with owner, digest and cleanup policy. |
| E87 | F57 | `GET /persistence/objects/{object_id}` | `?version:Text` | `object:Ref` | O87 | Read intended version and deny other principal/path. |
| E88 | F58 | `POST /persistence/transactions` | `authority:Text,changes:Ref,expected_version:Int` | `receipt:Receipt` | O88 | Atomic state change, conflict rejection, crash recovery. |
| E89 | F59 | `POST /persistence/objects/{object_id}/versions` | `base:Ref,changes:Ref,message:Text` | `version:Ref,receipt:Receipt` | O89 | Version identity, commit/revert and stale-edit refusal. |
| E90 | F60 | `POST /persistence/synchronizations` | `source:Ref,destination:Ref,expected_version:Int` | `job:Job` | O90 | Synchronize versions, detect divergent edits; no bypass of revision lock. |
| E91 | F61 | `POST /persistence/conflicts/{conflict_id}/resolutions` | `strategy:Text,base:Ref,resolution:Ref,expected_version:Int` | `receipt:Receipt` | O91 | Concurrent conflicting changes produce explicit conflict or lawful merge. |
| E92 | F62 | `POST /events/subscriptions` | `topics:Text[],cursor:Text?,filter:Json` | `subscription:Ref,stream:StreamRef` | O92 | Two independent subscribers, replay and duplicate handling. |
| E93 (X) | F63 | `POST /persistence/collaboration-sessions` | `document:Ref,policy:Ref` | `session:Session` | O93 | If required: independent peers converge, enforce access and persist edits. |
| E94 | F24 | `POST /persistence/historical-versions` | `object:Ref,version:Text` | `job:Job` | O94 | Restore specified version and verify digest. |
| E95 | F64 | `POST /recovery/backups` | `scope:Ref,consistency:Text,limits:Limits` | `job:Job` | O95 | Consistent backup manifest for selected state and artifacts. |
| E96 | F65 | `POST /recovery/restores` | `backup:Ref,target:Ref,plan:Ref,approval:Ref` | `job:Job` | O96 | Destructive disposable recovery with original authority and data. |
| E97 | F66 | `POST /recovery/verifications` | `backup:Ref,restored:Ref` | `job:Job` | O97 | Compare hashes, database consistency and independently read restored state. |
| E98 | F67 | `POST /verification/applications` | `spec:Ref,workspace:Ref` | `application:Ref,receipt:Receipt` | O98 | Construct canonical app from defined requirements; no alternate authoring authority. |
| E99 | F68 | `POST /verification/compilations` | `application:Ref,configuration:Ref` | `job:Job` | O99 | Compile deterministic fixture; diagnostics for invalid spec. |
| E100 | F69 | `POST /verification/validations` | `spec:Ref,schema:Ref` | `job:Job` | O100 | Reject invalid schema, missing bindings and prohibited effects. |
| E101 | F70 | `POST /verification/environments` | `package:Ref,policy:Ref,limits:Limits` | `session:Session` | O101 | Instantiate package with isolated workspace and explicit capability grant. |
| E102 | F70 | `POST /verification/environments/{session_id}/runs` | `entrypoint:Ref,inputs:Ref[],limits:Limits` | `job:Job` | O102 | Standalone app runs against permitted backend without legacy app page. |
| E103 | F71 | `GET /verification/environments/{session_id}/observation` | `-` | `observation:Ref` | O103 | Inspect live semantic/runtime state tied to app/version. |
| E104 | F72 | `POST /verification/tests/functional` | `target:Ref,suite:Ref,limits:Limits` | `job:Job` | O104 | Run real effect tests and distinguish skip/fail/pass. |
| E105 | F72 | `POST /verification/tests/presentation` | `target:Ref,suite:Ref,limits:Limits` | `job:Job` | O105 | Measure real presentation and verify reversible theme lifecycle. |
| E106 | F72 | `POST /verification/tests/semantic` | `target:Ref,suite:Ref,limits:Limits` | `job:Job` | O106 | Semantic intent maps to observed correct state/effect. |
| E107 | F72 | `POST /verification/tests/api` | `target:Ref,suite:Ref,limits:Limits` | `job:Job` | O107 | Positive, negative, malformed and unauthorized request tests. |
| E108 | F72 | `POST /verification/tests/regression` | `target:Ref,suite:Ref,limits:Limits` | `job:Job` | O108 | Run baseline and changed dependency regressions, report skipped cases. |
| E109 | F73 | `POST /verification/evidence` | `target:Ref,observations:Ref[],scope:Text` | `evidence:Ref` | O109 | Structured report with scope, revision and artifact references. |
| E110 | F15 | `POST /verification/comparisons` | `expected:Ref,observed:Ref,oracle:Ref` | `job:Job` | O110 | Inject known violation; acceptance fails with specific evidence. |
| E111 | F74 | `POST /verification/publications` | `artifact:Ref,proof:Ref,approval:Ref` | `receipt:Receipt` | O111 | Publish only proven version with immutable identity and authorization. |
| E112 | F74 | `POST /verification/deployments` | `application:Ref,proof:Ref,target:Ref,approval:Ref` | `job:Job` | O112 | Activate selected version; verify app registry and health. |
| E113 | F74 | `POST /verification/deployments/{deployment_id}/rollback` | `version:Ref,plan:Ref,approval:Ref` | `job:Job` | O113 | Failed candidate rolls back without loss of user state. |
| E114 | F75 | `GET /infrastructure/capabilities` | `?scope:Text` | `capabilities:Capability[]` | O114 | Inventory version, endpoint, owner and qualification evidence; stale entries marked. |
| E115 | F76 | `POST /infrastructure/services` | `spec:Ref,target:Ref,approval:Ref` | `job:Job` | O115 | Provision isolated service; no production changes without approval. |
| E116 | F77 | `POST /infrastructure/services/{service_id}/configuration` | `configuration:Ref,expected_version:Int,approval:Ref` | `job:Job` | O116 | Apply scoped configuration, preserve secrets and detect drift. |
| E117 | F78 | `POST /infrastructure/services/{service_id}/lifecycle` | `action:ServiceAction,approval:Ref` | `job:Job` | O117 | Start/stop admitted service without impacting others. |
| E118 | F79 | `GET /infrastructure/services/{service_id}/health` | `-` | `health:Health` | O118 | Report degraded/unknown truthfully, not just running container. |
| E119 | F80 | `POST /infrastructure/services/{service_id}/reconciliation` | `desired:Ref,mode:ReconcileMode,approval:Ref?` | `job:Job` | O119 | Detect divergence; approved correction or blocked disposition. |
| E120 | F81 | `GET /governance/services/{service_id}/identity` | `-` | `identity:Ref` | O120 | Verify service identity across deployment/restart; deny spoofed identity. |
| E121 | F82 | `POST /governance/authentications` | `credential:CredentialInput,target:Ref` | `principal:Ref,expiry:Time` | O121 | Valid principal succeeds; expired/wrong credential denied. |
| E122 | F83 | `POST /governance/authorization-decisions` | `operation_id:Text,target:Ref,intention:Id` | `decision:Decision` | O122 | Allow scoped operation; refuse unauthorized effects regardless of backend. |
| E123 | F84 | `POST /governance/credentials` | `target:Ref,scope:Text[],expires_at:Time,approval:Ref?` | `credential:Ref` | O123 | Credential bound to principal, target and expiry. |
| E124 | F84 | `POST /governance/credentials/{credential_id}/revocation` | `reason:Text` | `receipt:Receipt` | O124 | Revoke and verify no new authorized effects with old credential. |
| E125 | F85 | `POST /governance/environments` | `policy:Ref,limits:Limits` | `environment:Ref` | O125 | Deny cross-workspace/secret/network access; cleanup verified. |
| E126 | F86 | `POST /governance/resource-leases` | `workload:Ref,placement:Placement,limits:Limits` | `lease:Ref` | O126 | Admit within CPU/GPU/disk budget, refuse excess and release lease. |
| E127 | F87 | `GET /governance/resource-leases/{lease_id}/usage` | `-` | `usage:Usage` | O127 | Measure job-attributable resource use with stated accuracy. |
| E128 | F86 | `POST /governance/resource-leases/{lease_id}/enforcement` | `policy:Ref,expected_version:Int` | `decision:Decision` | O128 | Bounded denial before over-allocation; no global prune or safety bypass. |
| E129 | F88 | `GET /governance/intentions/{intention_id}/settlement` | `-` | `receipt:Receipt` | O129 | One paid intention settles once; denied/unpaid action cannot charge. |
| E130 | F89 | `GET /observability/metrics` | `?target_id:Id,from:Time,to:Time` | `samples:Metric[]` | O130 | Metric source/unit/job identity; known fixture values independently observed. |
| E131 | F90 | `GET /observability/traces/{trace_id}` | `-` | `trace:Ref` | O131 | Trace spans correlate to authoritative job ID without secrets. |
| E132 | F91 | `GET /observability/logs` | `?target_id:Id,cursor:Text?` | `entries:Json[],cursor:Text?` | O132 | Collect structured logs, redaction and bounded retention. |
| E133 | F92 | `GET /observability/intentions/{intention_id}` | `-` | `evidence:Ref[]` | O133 | Join job, trace, logs, artifact and terminal receipt deterministically. |
| E134 | F93 | `GET /observability/failures` | `?target_id:Id,cursor:Text?` | `failures:Problem[],cursor:Text?` | O134 | Detect failed service and record cause, not false success. |
| E135 | F94 | `POST /recovery/services/{service_id}` | `plan:Ref,approval:Ref` | `job:Job` | O135 | Interrupt service and prove correct recovery/blocked terminal state. |
| E136 | F78 | `POST /infrastructure/services/{service_id}/versions` | `action:VersionAction,version:Ref,plan:Ref,approval:Ref` | `job:Job` | O136 | Upgrade isolated version, fail it, restore previous compatible state. |

### Supporting lifecycle and authority contracts

| ID | F | Method and proposed path | Input fields | Output fields | Linked O | Functional postcondition |
|---|---|---|---|---|---|---|
| S01 | F08 | `GET /execution/jobs` | `?state:Text?,cursor:Text?,limit:Int` | `jobs:Job[],cursor:Text?` | O01, O13, O14 | List only caller-visible jobs, including those submitted before reconnect. |
| S02 | F02 | `GET /execution/schedules` | `?cursor:Text?,limit:Int` | `schedules:Schedule[],cursor:Text?` | O02, O03 | List durable schedule definitions and next due times. |
| S03 | F02 | `PATCH /execution/schedules/{schedule_id}` | `enabled:Bool,recurrence:Recurrence?,due_at:Time?,expected_version:Int` | `schedule:Schedule` | O02, O03 | Enable, disable or reschedule under same scheduler authority. |
| S04 | F02 | `DELETE /execution/schedules/{schedule_id}` | `-` | `receipt:Receipt` | O02, O03 | Stop future occurrences; do not silently cancel existing jobs. |
| S05 | F08 | `GET /execution/jobs/{job_id}/events` | `?cursor:Text?` | `stream:StreamRef` | O13, O14, O55 | Replay job progress and inference chunks from cursor; separate terminal receipt. |
| S06 | F62 | `DELETE /events/subscriptions/{subscription_id}` | `-` | `receipt:Receipt` | O04, O92 | Terminate subscription and reject stale stream access. |
| S07 | F62 | `POST /events/subscriptions/{subscription_id}/acknowledgements` | `event_id:Id,cursor:Text` | `receipt:Receipt` | O04, O92 | Acknowledge receipt, not a consequential effect commit. |
| S08 | F56 | `POST /persistence/uploads` | `size:Int,sha256:Digest,media_type:Text` | `upload:Ref` | O62, O86 | Allocate bounded upload in authority-owned staging. |
| S09 | F56 | `PUT /persistence/uploads/{upload_id}/content` | `binary body; Content-Length and digest` | `upload:Ref` | O62, O86 | Write staged bytes; verify length/digest before final registration. |
| S10 | F57 | `GET /persistence/artifacts/{object_id}/content` | `?version:Text` | `binary body; digest and media type headers` | O62, O86, O87 | Download authorized exact version, not a host path. |
| S11 | F95 | `GET /sessions/{session_id}` | `-` | `session:Session` | O23, O57, O63, O64, O65, O68 | Get session state without creating a new session. |
| S12 | F42 | `POST /sessions/{session_id}/viewport` | `width:Int,height:Int,expected_version:Int` | `session:Session` | O57, O61, O66, O67 | Resize admitted browser/graphical viewport. |
| S13 | F49 | `POST /simulation/runs/{session_id}/control` | `action:SimulationControl,expected_tick:Int` | `session:Session` | O76, O77, O80 | Pause/resume/stop simulation; retain terminal snapshot where supported. |
| S14 | F33 | `GET /intelligence/configurations` | `?kind:ConfigKind,scope:Text` | `configurations:Ref[]` | O42, O56 | Read profiles, prompts and composables; preserve compiled preview and active selection. |
| S15 | F79 | `GET /infrastructure/services` | `?scope:Text,cursor:Text?` | `services:Ref[],cursor:Text?` | O114, O118 | Read current deployment inventory without creating authority. |
| S16 | F65 | `POST /recovery/restore-plans` | `backup:Ref,target:Ref` | `plan:Ref,conflicts:Json[]` | O96, O97 | Dry-run and inspect restore impact; does not restore. |
| S17 | F86 | `DELETE /governance/resource-leases/{lease_id}` | `-` | `receipt:Receipt` | O126, O128 | Release an owned lease; no arbitrary termination of other users' work. |
| S18 | F62 | `POST /internal/events/publications` | `event:Event,receipt:Ref` | `receipt:Receipt` | O04, O16, O40, O92 | Owner-only publish committed event or outbox record; not arbitrary client publication. |
| S19 | F81 | `POST /internal/governance/service-enrollments` | `deployment:Ref,attestation:Ref,approval:Ref` | `identity:Ref` | O120 | Existing identity authority performs approved enrollment, never trusts client-asserted identity. |
| S20 | F88 | `POST /internal/governance/settlement-requests` | `intention:Id,effect_receipt:Ref,authorization:Ref` | `receipt:Receipt` | O16, O129 | Only incumbent ledger/Worker authority may validate and settle; no client-supplied amount. |
| S21 | F96 | `POST /internal/observability/evidence` | `kind:EvidenceKind,target:Ref,records:Ref[]` | `receipt:Receipt` | O109, O130, O131, O132, O133, O134 | Authenticated collectors attach source identity, redact and persist telemetry. |
| S22 | F09 | `POST /internal/execution/effects/commit` | `intention:Id,effect_key:Text,expected_version:Int,effect_evidence:Ref` | `receipt:Receipt` | O01, O08, O09, O10, O11, O12, O16, O88, O129 | Commit/deduplicate only through actual effect owner; unknown outcome stays reconciling. |
| S23 | F03 | `DELETE /execution/triggers/{trigger_id}` | `-` | `receipt:Receipt` | O04 | Disable future triggered executions under owner authority. |
| S24 | F70 | `DELETE /verification/environments/{session_id}` | `-` | `receipt:Receipt` | O101, O102, O103 | Dispose isolated preview/runtime; retain approved evidence only. |
| S25 | F43 | `POST /sessions/{session_id}/interrupt` | `reason:Text,expected_version:Int` | `session:Session` | O23, O24, O68 | Interrupt active invocation when supported; not equivalent to ending session. |

### Application-specific parity contracts

| ID | F | Method and proposed path | Input fields | Output fields | Linked O | Functional postcondition |
|---|---|---|---|---|---|---|
| P01 | F97 | `GET /conductor/actions` | `?scope:Text` | `actions:Ref[]` | O01, O13, O114 | Discover allowed scripts and action-specific schemas, confirmation and scheduling policy. |
| P02 | F98 | `POST /conductor/actions/dns-plan` | `record:Json` | `plan:Ref,changes:Json[]` | O01, O122 | Read-only desired DNS record plan via existing DNS owner. |
| P03 | F98 | `POST /conductor/actions/dns-upsert` | `plan:Ref,approval:Ref` | `job:Job` | O01, O16, O122 | Apply exactly approved DNS plan; retain incumbent confirmation and receipt rules. |
| P04 | F98 | `POST /conductor/actions/secret-generation` | `spec:Ref,approval:Ref` | `job:Job` | O01, O123 | Generate secret in incumbent secure store; return scoped handle, not logs or plaintext receipt. |
| P05 | F98 | `POST /conductor/actions/ssl-key-generation` | `spec:Ref,approval:Ref` | `job:Job` | O01, O20, O123 | Generate key/certificate using existing SSL function; private key remains restricted. |
| P06 | F98 | `POST /conductor/actions/script-run` | `script:Ref,args:Json,approval:Ref,due_at:Time?` | `job:Job` | O01, O02, O17, O19 | Run a discovered approved script by pinned identity rather than arbitrary shell authority. |
| P07 | F98 | `POST /internal/conductor/run-due` | `limit:Int` | `jobs:Job[]` | O02, O03, O13 | Existing scheduler tick only; no public override of clock or schedule ownership. |
| P08 | F99 | `GET /construction/projects` | `?cursor:Text?,limit:Int` | `projects:Ref[],cursor:Text?` | O74, O85, O87 | Discover canonical Game Editor projects. |
| P09 | F99 | `POST /construction/projects` | `name:Text,template:Ref?` | `project:Ref,receipt:Receipt` | O69, O70, O74, O85 | Create canonical project with default validated schema. |
| P10 | F99 | `GET /construction/projects/{project_id}` | `-` | `project:Ref,document:Ref` | O74, O87 | Read exact project and current revision. |
| P11 | F99 | `PATCH /construction/projects/{project_id}` | `changes:Ref,expected_version:Int` | `project:Ref,receipt:Receipt` | O74, O88, O91 | Apply project edit under revision/conflict authority. |
| P12 | F99 | `POST /construction/projects/{project_id}/duplicates` | `name:Text,version:Text` | `project:Ref,receipt:Receipt` | O74, O89 | Duplicate authorized exact version. |
| P13 | F99 | `POST /construction/projects/imports` | `artifact:Ref,name:Text` | `job:Job` | O72, O74, O86 | Validate package and import without path traversal. |
| P14 | F99 | `POST /construction/projects/{project_id}/exports` | `version:Text` | `job:Job` | O72, O86, O87 | Export canonical project bundle with manifest and digest. |
| P15 | F100 | `GET /construction/projects/{project_id}/entries` | `?kind:EntryKind,cursor:Text?` | `entries:Ref[],cursor:Text?` | O74, O86, O87 | List files, assets or scripts scoped to project. |
| P16 | F100 | `POST /construction/projects/{project_id}/entries/actions` | `kind:EntryKind,action:EntryAction,path:Text,artifact:Ref?,destination:Text?,expected_version:Int?` | `entry:Ref?,receipt:Receipt?` | O72, O74, O86, O87, O88, O91 | Read/create/write/upload/move/delete according to entry kind; preserve expected hashes and lock authority. |
| P17 | F99 | `POST /construction/projects/{project_id}/annotations` | `action:AnnotationAction,target:Ref,value:Json?,expected_version:Int` | `receipt:Receipt` | O74, O85, O91 | Preserve project annotation identity and version. |
| P18 | F101 | `POST /construction/projects/{project_id}/gameplay-packs` | `action:PackAction,pack:Ref,expected_version:Int` | `pack:Ref,receipt:Receipt?` | O74, O76, O100 | Load approved gameplay pack or retrieve its pinned JS source; never silently activate unverified code. |
| P19 | F46 | `POST /construction/projects/{project_id}/effect-atlases` | `spec:Ref,limits:Limits` | `job:Job` | O22, O73, O75 | Existing GPU Forge effect-atlas baking. |
| P20 | F99 | `POST /construction/projects/{project_id}/edit-proposals` | `goal:Text,context:Ref,expected_version:Int` | `job:Job` | O47, O54, O74 | Produce a version-scoped edit proposal through incumbent chat/RAG path. |
| P21 | F99 | `POST /construction/projects/{project_id}/proposal-applications` | `proposal:Ref,proof:Ref,approval:Ref,expected_version:Int` | `receipt:Receipt` | O54, O74, O88, O91 | Apply independently validated proposal; reject stale hashes or forbidden paths. |
| P22 | F102 | `POST /simulation/runs/{session_id}/tactical-actions` | `action:TacticalAction,parameters:Json,expected_tick:Int` | `session:Session,receipt:Receipt` | O76, O78, O79, O80 | Prepare, start/stop battle, decide or reset through tactical authority. |
| P23 | F48 | `POST /simulation/renders/{render_id}/camera` | `camera:Json,expected_version:Int` | `receipt:Receipt` | O75, O78, O83 | Apply camera command to intended renderer without scientific-state mutation outside scope. |
| P24 | F48 | `GET /simulation/renders/{render_id}/frame` | `-` | `artifact:Ref,frame_version:Int` | O61, O66, O75, O83 | Read frame and preserve existing binary JPEG compatibility. |
| P25 | F48 | `GET /simulation/renders/{render_id}/stream` | `?cursor:Text?` | `stream:StreamRef` | O66, O75, O83 | Existing bounded MJPEG stream or equivalent negotiated transport. |
| P26 | F48 | `POST /simulation/renders/{render_id}/lifecycle` | `action:ServiceAction,approval:Ref` | `job:Job` | O22, O75, O117 | Existing renderer start/stop/restart under approved resource ownership. |
| P27 | F103 | `POST /verification/applications/{application_id}/annotations` | `action:AnnotationAction,target:Ref,value:Json?,expected_version:Int?` | `annotations:Ref[],receipt:Receipt?` | O98, O103, O106 | Read/save/delete MCEL Lab annotations with semantic target identity. |
| P28 | F71 | `POST /verification/environments/{session_id}/inspections` | `selector:Ref,mode:Text` | `observation:Ref` | O103, O105, O106 | Inspect point/semantic node and preview state via existing MCEL observation owner. |
| P29 | F104 | `POST /verification/proofs` | `application:Ref,version:Text,evidence:Ref[],requirements:Ref` | `job:Job` | O100, O104, O106, O110, O111 | Generate existing MCEL proof; promotion refuses failed or stale proof. |
| P30 | F40 | `POST /sessions/browser-surfaces` | `action:SurfaceAction,session_id:Id?` | `session:Session` | O57, O63, O68 | Preserve existing browser surface lease open/touch/release semantics. |
| P31 | F48 | `GET /simulation/renders/{render_id}/diagnostics` | `-` | `health:Health,evidence:Ref[]` | O79, O118, O134 | Retain renderer diagnostics without inventing GPU measurements. |
| P32 | F32 | `GET /intelligence/calls/{call_id}` | `-` | `call:Ref,evidence:Ref[]` | O55, O133 | Inspect specific AI call, timing and trace with redaction. |

## 3. Incumbent route reconciliation

The following observations are from actual route literals and handler branches in the December 6 export, not an executed HTTP inventory. The matching of these route groups to target contracts is a binding candidate, not a guarantee of equivalent schema or scope. Preserve all existing consumers until contract parity and migration acceptance. For older `/api/applications/git/*` routes, the current Revision Control `/api/revision` authority supersedes the legacy API; do not reinstate old Git Tools.

### Conductor and execution

Target contracts: E01–E16, P01–P07, S01–S05. Preserve localhost and confirmations; scheduler ownership, checkpoints, receipts and remote admission still need reconciliation.

| Observed method | Route literal / prefix | Source location (export) |
|---|---|---|
| GET | `/api/applications/conductor/status` | `main_computer/viewport_route_dispatch.py:2375` |
| GET | `/api/applications/task/authority/session` | `main_computer/viewport_route_dispatch.py:2214` |
| GET | `/api/applications/worker/mcel-observation` | `main_computer/viewport_route_dispatch.py:2491` |
| GET | `/api/applications/worker/network-session` | `main_computer/viewport_route_dispatch.py:2488` |
| GET | `/api/applications/worker/runtime-status` | `main_computer/viewport_route_dispatch.py:2494` |
| GET | `/api/applications/worker/settings` | `main_computer/viewport_route_dispatch.py:2497` |
| GET | `/api/applications/worker/wallet-funding/config` | `main_computer/viewport_route_dispatch.py:2479` |
| GET | `/api/executor/artifacts/` | `main_computer/viewport_route_dispatch.py:2342` |
| GET | `/api/executor/status` | `main_computer/viewport_route_dispatch.py:2336` |
| GET | `/api/executor/uploads` | `main_computer/viewport_route_dispatch.py:2339` |
| POST | `/api/applications/conductor/action` | `main_computer/viewport_route_dispatch.py:2839` |
| POST | `/api/applications/conductor/run-due` | `main_computer/viewport_route_dispatch.py:2842` |
| POST | `/api/applications/task/action` | `main_computer/viewport_route_dispatch.py:2859` |
| POST | `/api/applications/task/ai` | `main_computer/viewport_route_dispatch.py:2871` |
| POST | `/api/applications/task/overview` | `main_computer/viewport_route_dispatch.py:2845` |
| POST | `/api/applications/task/schedule/create` | `main_computer/viewport_route_dispatch.py:2865` |
| POST | `/api/applications/task/schedule/delete` | `main_computer/viewport_route_dispatch.py:2868` |
| POST | `/api/applications/task/schedule/run` | `main_computer/viewport_route_dispatch.py:2856` |
| POST | `/api/applications/task/schedules` | `main_computer/viewport_route_dispatch.py:2862` |
| POST | `/api/applications/worker/enrollment` | `main_computer/viewport_route_dispatch.py:2548` |
| POST | `/api/applications/worker/hub-health` | `main_computer/viewport_route_dispatch.py:2895` |
| POST | `/api/applications/worker/multisession-key/request` | `main_computer/viewport_route_dispatch.py:2898` |
| POST | `/api/applications/worker/multisession-key/revoke` | `main_computer/viewport_route_dispatch.py:2901` |
| POST | `/api/applications/worker/multisession-keys/load` | `main_computer/viewport_route_dispatch.py:2904` |
| POST | `/api/applications/worker/network-session` | `main_computer/viewport_route_dispatch.py:2883` |
| POST | `/api/applications/worker/offer-sync` | `main_computer/viewport_route_dispatch.py:2892` |
| POST | `/api/applications/worker/runtime-sync` | `main_computer/viewport_route_dispatch.py:2889` |
| POST | `/api/applications/worker/settings` | `main_computer/viewport_route_dispatch.py:2874` |
| POST | `/api/applications/worker/wallet-balance` | `main_computer/viewport_route_dispatch.py:2907` |
| POST | `/api/applications/worker/wallet-funding/balance` | `main_computer/viewport_route_dispatch.py:2910` |
| POST | `/api/applications/worker/wallet-funding/complete` | `main_computer/viewport_route_dispatch.py:2913` |
| POST | `/api/applications/worker/work-now` | `main_computer/viewport_route_dispatch.py:2886` |
| POST | `/api/executor/ai` | `main_computer/viewport_route_dispatch.py:2687` |
| POST | `/api/executor/run` | `main_computer/viewport_route_dispatch.py:2690` |
| POST | `/api/executor/uploads` | `main_computer/viewport_route_dispatch.py:2693` |

### AI Control and knowledge

Target contracts: E29–E56, S14, P32. Profiles, prompts, composables and calls are established; search/RAG and agent checkpoint code may require direct service binding.

| Observed method | Route literal / prefix | Source location (export) |
|---|---|---|
| GET | `/api/activity/events` | `main_computer/viewport_route_dispatch.py:2361` |
| GET | `/api/activity/meta-model` | `main_computer/viewport_route_dispatch.py:2378` |
| GET | `/api/activity/ollama-ps` | `main_computer/viewport_route_dispatch.py:2427` |
| GET | `/api/activity/snapshot` | `main_computer/viewport_route_dispatch.py:1983` |
| GET | `/api/applications/ai-control/calls` | `main_computer/viewport_route_dispatch.py:2353` |
| GET | `/api/applications/ai-control/profiles` | `main_computer/viewport_route_dispatch.py:2349` |
| GET | `/api/applications/ai-control/prompts` | `main_computer/viewport_route_dispatch.py:2345` |
| GET | `/api/applications/chat-console/ai/capacity` | `main_computer/viewport_route_dispatch.py:2454` |
| GET | `/api/applications/chat-console/ai/run-result` | `main_computer/viewport_route_dispatch.py:2457` |
| GET | `/api/applications/chat-console/attachments/` | `main_computer/viewport_route_dispatch.py:2460` |
| POST | `/api/activity/event` | `main_computer/viewport_route_dispatch.py:2702` |
| POST | `/api/activity/filter` | `main_computer/viewport_route_dispatch.py:2708` |
| POST | `/api/applications/ai-control/profiles/action` | `main_computer/viewport_route_dispatch.py:2742` |
| POST | `/api/applications/ai-control/prompts/override` | `main_computer/viewport_route_dispatch.py:2726` |
| POST | `/api/applications/chat-console/ai/remote-overflow/assess` | `main_computer/viewport_route_dispatch.py:2815` |
| POST | `/api/applications/chat-console/ai/remote-overflow/hub-readiness` | `main_computer/viewport_route_dispatch.py:2818` |
| POST | `/api/applications/chat-console/ai/remote-overflow/hub-submit` | `main_computer/viewport_route_dispatch.py:2827` |
| POST | `/api/applications/chat-console/ai/remote-overflow/mock-submit` | `main_computer/viewport_route_dispatch.py:2830` |
| POST | `/api/applications/chat-console/ai/remote-overflow/requester-authorize` | `main_computer/viewport_route_dispatch.py:2821` |
| POST | `/api/applications/chat-console/ai/remote-overflow/requester-verify` | `main_computer/viewport_route_dispatch.py:2824` |
| POST | `/api/applications/chat-console/ai/stop` | `main_computer/viewport_route_dispatch.py:2812` |
| POST | `/api/applications/chat-console/attachments` | `main_computer/viewport_route_dispatch.py:2836` |
| POST | `/api/applications/chat-console/cell/evaluate` | `main_computer/viewport_route_dispatch.py:2806` |
| POST | `/api/applications/chat-console/rag-assisted-thinking/evaluate` | `main_computer/viewport_route_dispatch.py:2809` |
| POST | `/api/applications/chat-console/shared-variables/export` | `main_computer/viewport_route_dispatch.py:2833` |

### Browser

Target contracts: E57–E68, S11–S12, P30. Existing control accepts start/navigate/back/forward/reload/click/scroll/key/type/resize/close and surface-start/touch/close. Same-origin loopback and size limits remain; do not widen network scope silently.

| Observed method | Route literal / prefix | Source location (export) |
|---|---|---|
| GET | `/api/applications/browser/frame` | `main_computer/viewport_route_dispatch.py:1979` |
| POST | `/api/applications/browser/control` | `main_computer/viewport_route_dispatch.py:2552` |

### Game Editor and Game Surface

Target contracts: E69–E81, P08–P22. Project/file/asset/script/gameplay operations retain project schema, expected hashes, validation and revision ownership.

| Observed method | Route literal / prefix | Source location (export) |
|---|---|---|
| GET | `/api/applications/game-editor/asset/read` | `main_computer/viewport_route_dispatch.py:2503` |
| GET | `/api/applications/game/tactical-ai/status` | `main_computer/viewport_route_dispatch.py:2500` |
| POST | `/api/applications/game-editor/` | `main_computer/viewport_route_dispatch.py:3166` |
| POST | `/api/applications/game/tactical-ai/` | `main_computer/viewport_route_dispatch.py:3163` |
| POST | `/api/applications/game/tactical-ai/battle/start` | `main_computer/viewport_routes_game.py:218` |
| POST | `/api/applications/game/tactical-ai/battle/stop` | `main_computer/viewport_routes_game.py:220` |
| POST | `/api/applications/game/tactical-ai/captain/decide` | `main_computer/viewport_routes_game.py:214` |
| POST | `/api/applications/game/tactical-ai/prepare` | `main_computer/viewport_routes_game.py:216` |
| POST | `/api/applications/game/tactical-ai/reset` | `main_computer/viewport_routes_game.py:222` |
| POST | `/api/applications/game-editor/asset/delete` | `main_computer/viewport_routes_game.py:302` |
| POST | `/api/applications/game-editor/asset/move` | `main_computer/viewport_routes_game.py:305` |
| POST | `/api/applications/game-editor/asset/upload` | `main_computer/viewport_routes_game.py:299` |
| POST | `/api/applications/game-editor/assets` | `main_computer/viewport_routes_game.py:290` |
| POST | `/api/applications/game-editor/chat/apply-rag-proposal` | `main_computer/viewport_routes_game.py:254` |
| POST | `/api/applications/game-editor/chat/edit` | `main_computer/viewport_routes_game.py:251` |
| POST | `/api/applications/game-editor/file/delete` | `main_computer/viewport_routes_game.py:284` |
| POST | `/api/applications/game-editor/file/move` | `main_computer/viewport_routes_game.py:287` |
| POST | `/api/applications/game-editor/file/read` | `main_computer/viewport_routes_game.py:278` |
| POST | `/api/applications/game-editor/file/write` | `main_computer/viewport_routes_game.py:281` |
| POST | `/api/applications/game-editor/files/list` | `main_computer/viewport_routes_game.py:275` |
| POST | `/api/applications/game-editor/gameplay-pack/js-source` | `main_computer/viewport_routes_game.py:248` |
| POST | `/api/applications/game-editor/gameplay-pack/load` | `main_computer/viewport_routes_game.py:245` |
| POST | `/api/applications/game-editor/gpu-forge/bake-effect-atlas` | `main_computer/viewport_routes_game.py:296` |
| POST | `/api/applications/game-editor/gpu-forge/status` | `main_computer/viewport_routes_game.py:293` |
| POST | `/api/applications/game-editor/project/annotation/write` | `main_computer/viewport_routes_game.py:260` |
| POST | `/api/applications/game-editor/project/create` | `main_computer/viewport_routes_game.py:263` |
| POST | `/api/applications/game-editor/project/duplicate` | `main_computer/viewport_routes_game.py:266` |
| POST | `/api/applications/game-editor/project/export` | `main_computer/viewport_routes_game.py:269` |
| POST | `/api/applications/game-editor/project/import` | `main_computer/viewport_routes_game.py:272` |
| POST | `/api/applications/game-editor/project/read` | `main_computer/viewport_routes_game.py:242` |
| POST | `/api/applications/game-editor/project/write` | `main_computer/viewport_routes_game.py:257` |
| POST | `/api/applications/game-editor/projects` | `main_computer/viewport_routes_game.py:239` |
| POST | `/api/applications/game-editor/script/create` | `main_computer/viewport_routes_game.py:319` |
| POST | `/api/applications/game-editor/script/delete` | `main_computer/viewport_routes_game.py:324` |
| POST | `/api/applications/game-editor/script/read` | `main_computer/viewport_routes_game.py:311` |
| POST | `/api/applications/game-editor/script/write` | `main_computer/viewport_routes_game.py:315` |
| POST | `/api/applications/game-editor/scripts` | `main_computer/viewport_routes_game.py:308` |

### Astrometric

Target contracts: E22,E26–E28,E66,E75,E82–E84,P23–P26,P31. Keep renderer frame binary JPEG, MJPEG streaming, camera and diagnostic semantics. Scientific core remains owner of calculation.

| Observed method | Route literal / prefix | Source location (export) |
|---|---|---|
| GET | `/api/applications/astrometric/diagnostics` | `main_computer/viewport_route_dispatch.py:2259` |
| GET | `/api/applications/astrometric/frame.jpg` | `main_computer/viewport_route_dispatch.py:2262` |
| GET | `/api/applications/astrometric/status` | `main_computer/viewport_route_dispatch.py:2256` |
| GET | `/api/applications/astrometric/stream.mjpg` | `main_computer/viewport_route_dispatch.py:2265` |
| POST | `/api/applications/astrometric/action` | `main_computer/viewport_route_dispatch.py:2696` |
| POST | `/api/applications/astrometric/camera` | `main_computer/viewport_route_dispatch.py:2699` |

### MCEL Lab

Target contracts: E98–E113,P27–P29,S24. Compiler/proof/promotion are Python service paths in source; do not infer HTTP exposure. Existing diagnostics and annotations routes are candidates.

| Observed method | Route literal / prefix | Source location (export) |
|---|---|---|
| GET | `/api/mcel/diagnostics/events` | `main_computer/viewport_route_dispatch.py:2512` |
| GET | `/api/mcel/diagnostics/summary` | `main_computer/viewport_route_dispatch.py:2515` |
| POST | `/api/applications/mcel/annotations/delete` | `main_computer/viewport_route_dispatch.py:3118` |
| POST | `/api/applications/mcel/annotations/read` | `main_computer/viewport_route_dispatch.py:3112` |
| POST | `/api/applications/mcel/annotations/save` | `main_computer/viewport_route_dispatch.py:3115` |
| POST | `/api/mcel/diagnostics/events` | `main_computer/viewport_route_dispatch.py:3109` |

### Managed infrastructure and governance

Target contracts: E114–E136,S15–S22. Preserve Coolify, SLH/SEH, Worker, Stable Hub authority and resource/financial restrictions. No generic unrestricted admin route.

| Observed method | Route literal / prefix | Source location (export) |
|---|---|---|
| GET | `/api/applications/deployment/controllers` | `main_computer/viewport_route_dispatch.py:2316` |
| GET | `/api/applications/slh/identities` | `main_computer/viewport_route_dispatch.py:2008` |
| GET | `/api/applications/slh/observe` | `main_computer/viewport_route_dispatch.py:2029` |
| GET | `/api/applications/task/authority/session` | `main_computer/viewport_route_dispatch.py:2214` |
| GET | `/api/applications/worker/mcel-observation` | `main_computer/viewport_route_dispatch.py:2491` |
| GET | `/api/applications/worker/network-session` | `main_computer/viewport_route_dispatch.py:2488` |
| GET | `/api/applications/worker/runtime-status` | `main_computer/viewport_route_dispatch.py:2494` |
| GET | `/api/applications/worker/settings` | `main_computer/viewport_route_dispatch.py:2497` |
| GET | `/api/applications/worker/wallet-funding/config` | `main_computer/viewport_route_dispatch.py:2479` |
| GET | `/api/control-panel/level-1-telemetry` | `main_computer/viewport_route_dispatch.py:2005` |
| GET | `/api/control-panel/level-4-diagnostic` | `main_computer/viewport_route_dispatch.py:2002` |
| GET | `/api/control-panel/status` | `main_computer/viewport_route_dispatch.py:2371` |
| GET | `/api/control-panel/supervisor/status` | `main_computer/viewport_route_dispatch.py:1996` |
| GET | `/api/control-panel/system-sanity/stream` | `main_computer/viewport_route_dispatch.py:1999` |
| POST | `/api/applications/deployment/controller/save` | `main_computer/viewport_route_dispatch.py:2757` |
| POST | `/api/applications/slh/identity-notebook` | `main_computer/viewport_route_dispatch.py:2585` |
| POST | `/api/applications/slh/network/connect` | `main_computer/viewport_route_dispatch.py:2589` |
| POST | `/api/applications/slh/network/inspect` | `main_computer/viewport_route_dispatch.py:2593` |
| POST | `/api/applications/slh/remote-seh/connect` | `main_computer/viewport_route_dispatch.py:2565` |
| POST | `/api/applications/slh/seh/deployment` | `main_computer/viewport_route_dispatch.py:2557` |
| POST | `/api/applications/slh/seh/lifecycle` | `main_computer/viewport_route_dispatch.py:2561` |
| POST | `/api/applications/slh/setup/action` | `main_computer/viewport_route_dispatch.py:2607` |
| POST | `/api/applications/slh/software-authenticator` | `main_computer/viewport_route_dispatch.py:2569` |
| POST | `/api/applications/slh/worker/rename` | `main_computer/viewport_route_dispatch.py:2642` |
| POST | `/api/applications/worker/enrollment` | `main_computer/viewport_route_dispatch.py:2548` |
| POST | `/api/applications/worker/hub-health` | `main_computer/viewport_route_dispatch.py:2895` |
| POST | `/api/applications/worker/multisession-key/request` | `main_computer/viewport_route_dispatch.py:2898` |
| POST | `/api/applications/worker/multisession-key/revoke` | `main_computer/viewport_route_dispatch.py:2901` |
| POST | `/api/applications/worker/multisession-keys/load` | `main_computer/viewport_route_dispatch.py:2904` |
| POST | `/api/applications/worker/network-session` | `main_computer/viewport_route_dispatch.py:2883` |
| POST | `/api/applications/worker/offer-sync` | `main_computer/viewport_route_dispatch.py:2892` |
| POST | `/api/applications/worker/runtime-sync` | `main_computer/viewport_route_dispatch.py:2889` |
| POST | `/api/applications/worker/settings` | `main_computer/viewport_route_dispatch.py:2874` |
| POST | `/api/applications/worker/wallet-balance` | `main_computer/viewport_route_dispatch.py:2907` |
| POST | `/api/applications/worker/wallet-funding/balance` | `main_computer/viewport_route_dispatch.py:2910` |
| POST | `/api/applications/worker/wallet-funding/complete` | `main_computer/viewport_route_dispatch.py:2913` |
| POST | `/api/applications/worker/work-now` | `main_computer/viewport_route_dispatch.py:2886` |
| POST | `/api/control-panel/supervisor/action` | `main_computer/viewport_route_dispatch.py:2684` |

### Additional incumbent source bindings

- `main_computer/ai_web_search.py`, `rag_retriever.py`, `mcel_knowledge/semantic_graph.py`: search, retrieval, graph and provenance are existing functional paths; inspect service signatures before mounting an API. SearXNG is an integration candidate, not an authorization boundary.
- `main_computer/mcel_app_compile.py`, `mcel_app_prove.py`, `mcel_app_promote.py`, `mcel_acceptance_runner.py`: canonical MCEL compile/prove/promote/test functions. Do not invent a second compiler or truth gate.
- `main_computer/revision_service/service.py`, `viewport_routes_revision_service.py`: Revision Control stays authoritative for version and publication; inspect `/api/revision` subroutes in current checkout.
- `main_computer/bootstrap/data_recovery.py`, `software_rollback.py`: existing backup, restore and rollback owner. Verify target plan/approval and destructive disposable recovery before new mechanisms.
- `main_computer/astrometric_renderer_service.py`, `astrometric_core.py`, `game_gpu_forge_service.py`: retain scientific/render/asset authorities; Blender is a converter/construction candidate under existing project identity.
- `main_computer/task_http_authority.py`, `slh/authority.py`, `worker_earnings_settlement.py`: retain identity, admission, authorization, issuance/revocation and settlement ownership. S19/S20/S22 are conceptual owner operations, not an external administrative API.

## 4. Mock and stub implementation acceptance plan (next patch)

| Gate | Requirement |
|---|---|
| Contract registration | Every approved method/path has an operation/function ID, owner, version, binding classification and availability; no accidental shadowing of incumbent route. |
| Isolated mock | Explicit mock mode with its own disposable storage, fixture principal, deterministic clock/IDs and reset controls restricted to tests. Every required endpoint has deterministic success and failure fixtures. No network/provider/ledger/Coolify mutation from mock. |
| Production stub | Unbound operation returns typed 501; deferred/unadmitted returns typed 503. No HTTP-success fiction, live effect receipt, automatic alternative mechanism or implicit mock fallback. |
| Schema | Request and response validation incl. wrong types, unexpected fields, missing required discriminant data, body bounds, path scope and version conflicts. |
| Lifecycle | Job submission, independent progress, checkpoint/refusal, resume, cancellation, recovery, idempotency and receipt validation; session reconnect/expiry, stream replay and artifact digest. |
| Authority | Denied principal, wrong scope, expired/revoked credential, stale version, conflicting intention and unauthorized internal call produce no effects. |
| Parity | Run real incumbent workflows before replacing route transport; compare behavior, not just field names. Preserve existing MCEL semantic/presentation laws. |
| Evidence | Per-operation contract test and separate live functional test. Report PASS/FAIL/BLOCKED/NOT_RUN independently. Mock pass is not live pass or managed certification. |
| Cutover | Every mandatory O and P obligation has accepted binding and real effect evidence; no required stubs. Four conditional operations remain explicit disabled unless activated. Managed readiness and rollback proven independently. |

### Application workflow gates

| Application | Minimum concrete workflow | Contract anchors |
|---|---|---|
| Conductor | Discover authorized script, confirm/schedule, run independently, interrupt/recover, inspect terminal receipt; separately exercise DNS plan/apply, secret and SSL operations in disposable scope. | E01–E16, P01–P07, S01–S05,S22 |
| AI Control | Read profile/prompt/composable catalogs, edit/reset active configuration, infer locally/remotely through policy, search/retrieve and execute authorized tool; inspect actual call and recover agent where required. | E29–E56, S14,P32 |
| Browser | Open, navigate, inspect/input/evaluate, resize/frame, transfer exact bytes, detach/reconnect, close; refuse out-of-origin and stale requests. | E57–E68, S08–S12,P30 |
| MCEL Lab | Construct blueprint, compile, validate, instantiate preview, inspect semantic state, annotate, prove, promote and rollback with real independent acceptance. | E98–E113, P27–P29,S24 |
| Game Editor | Create/read/edit/duplicate/import/export project, list/mutate files/assets/scripts, load gameplay pack, bake asset, validate and revision-commit proposal. | E69–E75, E85–E91,P08–P21 |
| Game Surface | Execute existing WebGL project, perform tactical actions, input and observe state, snapshot/restore where supported, render. | E76–E80, S13,P22 |
| Astrometric | Run bounded scientific/GPU calculation, verify invariant, start/control renderer, manipulate camera, retrieve JPEG and MJPEG, inspect diagnostics, recover. | E22,E26–E28,E75,E82–E84,P23–P26,P31 |

These are first-pass target contracts. Review application-specific schemas and source drift before generating stubs; no new deployment or functional change is authorized by this specification. The JSON ledger records the same relations and proposed shapes for tooling; it is not an executable API schema.
