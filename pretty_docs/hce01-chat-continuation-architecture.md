# HCE01 — Stateful Chat Pathway Architecture

**Main Computer Engineering | Proposed architecture | 2026-12-17**  
**Suggested repository location:** `pretty_docs/hce01-chat-continuation-architecture.md`

## 1. Purpose and governing decisions

Main Computer currently purchases independent model completions. For a conversation, the requester supplies the applicable history again on each request. This makes the worker interchangeable, but does not establish any obligation to retain the history or its computed inference state. Repeated transmission and repeated prefix evaluation increase the cost of continuing a conversation.

HCE01 adds a new `/chat` pathway through the requester, Hub, worker, and SLH-managed worker infrastructure. A chat-capable worker shall be able to retain the history and native inference state of a conversation across separately authorized completions. The requester can then send the next message rather than retransmit the previous conversation. The worker advertises and accepts an explicit cache-retention quality of service (QoS) commitment. The Hub observes fulfillment of those commitments and makes that evidence available for worker selection.

The following decisions govern the design:

- Preserve the existing stateless `chat.completions` operation and its current endpoint, selection rules, authorization, accounting and compatibility. Existing requesters and workers need not migrate.
- Add stateful chat as an independently advertised, qualified operation. It is not a change in the meaning of `chat.completions`.
- Preserve the requester's authoritative conversation. A worker's retained history and inference state are replaceable resources, not the sole copy of the conversation.
- Keep individual turns independently authorized, accounted for and settled using existing Hub machinery. A conversation is not an indefinitely open paid work session.
- Treat the methodologies of `tools.wec06c_smoke` and subsequent WEC research as the basis for direct native worker inference and verification. Ollama is not the target runtime for stateful chat.
- Do not assume portable native inference snapshots, verified cache claims, or financial penalties are available in the initial implementation.

## 2. Existing implementation and integration boundaries

The following observations are from the supplied `main_computer_test-20261217-133601(1).zip` snapshot; they are not claims of live qualification.

| Existing boundary | Evidence and architectural consequence |
|---|---|
| Hub request ingress | `main_computer/stable_hub.py`, `_handle_work_request_impl` and `do_POST`: `/api/hub/v1/work/requests` validates the request model/operation, requester multisession authorization and request identity. Keep this path intact. |
| Model and market contract | `main_computer/model_execution_contract.py` is called by Hub and worker; `main_computer/worker_market_contract.py`, `normalize_worker_market_profile` and `normalize_request_market_constraints`, normalize operations, models, rings, price and capacity. Extend the contract explicitly for stateful chat. |
| Market selection | `main_computer/stable_hub_worker_sessions.py`, `StableHubWorkerMarketDirectory.select_worker_for_work`: eligible workers are filtered by model, operations, ring, capacity and price, then sorted deterministically. Add a distinct chat selection policy, not a global change to completion routing. |
| Worker transport | `main_computer/worker_live_session.py`, `_handle_work_offer`, `_handle_work_authorized`: authenticated live sessions support prepared work followed by durable authorization. Reuse the transport; do not start billable computation on preparation alone. |
| Local worker execution | `main_computer/viewport_routes_energy.py`, `_worker_live_session_thread_id_for_offer`: thread identity is derived from the individual session/request/run. `main_computer/chat_ai_subprocess.py`, `_worker_live_session_chat_messages_from_command` and `_run_worker_live_session_chat_completion_child`: reconstruct caller messages and invoke a provider for the job. New chat state must outlive a job and be isolated from this stateless execution path. |
| Managed workers | `main_computer/slh/managed_gateway.py`, `_MarketplaceSlot`: reserves a managed worker for an individual offer and executes through the scheduler. Extend scheduling with retained-context ownership and memory admission; do not release a promised chat context when a turn finishes. |
| Native inference research | `tools/wec06b_python_model.py`, `PythonModel.render`, `reset`, `decode`, `prefill`, `run`: single-message templating, explicit token positions, single sequence, reset before generation, native logits and token evaluation. `tools/wec06c_smoke.py` and `pretty_docs/wec06c-smoke.md` establish the isolated native experiment workflow. These are starting primitives, not evidence that persistent multi-chat inference already works. |

Existing work-session continuation URLs reconnect to a work result stream; they do not identify a reusable inference context. Do not overload those tokens with chat identity or retention promises.

## 3. Two independent pathways

```text
                    REQUESTER
              /                 \
   Stateless completion       Stateful /chat
              |                 |
   Existing work ingress      Chat coordinator
              |                 |
              +---- HUB --------+
              |  identity, market, authorization,
              |  work-session accounting, settlement
              |                 |
   Completion execution       Chat execution + retention lease
              |                 |
   Existing provider           Native worker context manager
                                |
                      History + tokens + inference memory
```

The `/chat` coordinator owns chat-specific orchestration, not another marketplace or ledger. It resolves a chat's current worker and revision, negotiates retention, constructs a normal authorized paid turn, and records its outcome. Completion requests can still be executed by any eligible stateless worker; stateful chat requests can only be executed by workers advertising the new operation and satisfying its qualification policy.

The Hub should not require a worker to expose a new public listener. In the current Stable Hub topology the worker receives work over an authenticated outbound live connection. `/chat` names the logical application pathway, the new Hub/requester API, and the corresponding worker dispatch. A local worker or SLH adapter may expose an internal `/chat` interface where needed; the public transport remains the existing authenticated mechanism.

## 4. Proposed protocol and identity

Exact URL spelling and wire schema are proposed for implementation review; `chat` is distinct from the existing `chat.completions` operation.

| Operation | Proposed Hub interface | Meaning |
|---|---|---|
| Start | `POST /api/hub/v1/chat` | Select a chat worker, negotiate retention, submit initial history and execute first turn. |
| Continue | `POST /api/hub/v1/chat/{chat_id}` | Send new messages and expected revision to the assigned worker. |
| Status | `GET /api/hub/v1/chat/{chat_id}` | Return owner-authorized revision, retention deadline, current service state and outstanding turn status. |
| Recover | `POST /api/hub/v1/chat/{chat_id}/recover` | Explicitly approve reconstruction from requester history on an eligible worker, with quoted cost. |
| Release | `DELETE /api/hub/v1/chat/{chat_id}` | Release reserved resources and terminate this chat's service lease; not a deletion of requester history. |

Use the existing accepted-work stream for each turn, including streaming, cancellation and reconnection. Status is not a substitute for turn result delivery. All proposed interfaces require the same authenticated requester scope as the existing work pathway. The worker's internal dispatcher recognizes `operation: chat` with a versioned chat action (`start`, `continue`, `recover`); control actions use authenticated, fenced lease management messages. Internal field names may be finalized during contract implementation.

| Identifier | Scope |
|---|---|
| `chat_id` | Stable identity of one conversation, scoped to its authorized requester. |
| `lineage_id`, `revision`, `history_digest` | Identify the exact committed semantic history and branch. |
| `lease_id`, `lease_generation` | Identify a particular accepted cache-retention commitment and its fencing generation. |
| `worker_id`, ownership epoch, runtime instance ID | Identify the accountable worker and current runtime residency. |
| `request_id`, `session_id`, `run_id` | Existing individual turn idempotency, authorized execution and run identities. |

Illustrative start payload (authentication envelope omitted here, not optional in production):

```json
{
  "request_id": "r1",
  "model": "<qualified model identity>",
  "ring": "ring-3",
  "messages": [{"role": "user", "content": "Initial question"}],
  "qos": {"min_retention_seconds": 1800, "reserved_context_tokens": 8192},
  "max_output_tokens": 1024
}
```

The accepted response identifies the chat, assigned worker, lease, retention deadline, agreed context budget and price, work-session stream and initial revision. The terminal response carries the new committed revision, history digest, retained-state status, applicable deadline and usage evidence. The requester must persist the accepted history/result before relying upon subsequent continuation.

Illustrative continuation payload:

```json
{
  "request_id": "r2",
  "expected_revision": 1,
  "expected_history_digest": "<digest returned for revision 1>",
  "messages": [{"role": "user", "content": "Now explain the consequences."}],
  "max_output_tokens": 1024
}
```

Do not send the system prompt or previous messages again on a successful continuation. Preserve ordered roles, tool calls/results and attachment identities when supported by the qualified operation; reject unsupported message types rather than silently reinterpret them. Changing a prior message, model, or incompatible template is a branch or explicit reconstruction, not a normal append.

## 5. Worker QoS and retention commitments

A worker coming online may offer both completion and chat, completion only, or chat only. Chat capability and QoS must be explicit, versioned, authenticated and bound to the offered model/runtime qualification. Absence of the new fields means no guaranteed chat service.

Proposed profile fields:

```json
{
  "capabilities": ["chat.completions", "chat"],
  "chat_qos": {
    "contract_version": 1,
    "available_until": "<UTC timestamp>",
    "retention_seconds": 3600,
    "max_context_tokens_per_chat": 32768,
    "max_retained_chats": 4,
    "available_context_capacity": 65536,
    "runtime_qualification_id": "<qualified WEC profile>",
    "retention_policy": "resident-context"
  }
}
```

These figures are examples, not default settings. The worker must reserve actual model-specific memory, including output headroom, before a commitment is accepted. Token capacity is an external admission unit; it cannot substitute for measuring native memory consumption, including recurrent state and runtime overhead. Generation concurrency remains separate from retained-chat capacity. A worker may retain several idle chats while serving another authorized turn.

Three clocks must remain separate: the existing Hub connection ownership lease, the worker's advertised operating window, and the accepted retention deadline of each chat. The operating window is not itself a reservation. A chat commitment is accepted by the worker and recorded durably by the Hub; neither an advertisement nor a heartbeat is proof of reserved memory.

The initial retention interval starts when the successful first turn is committed and its context is confirmed ready. Until then the normal accepted-work obligation applies. A successful subsequent turn renews the interval if renewal was included in the accepted terms and the operating window permits it. The Hub returns an absolute UTC deadline after every commit. A worker must not admit a new chat or renewal it cannot honor. It may accept a turn before expiry only under terms that permit it to finish; no eviction while an authorized turn is running. A queued turn has explicitly bounded admission/wait terms; mere cache retention does not promise instant generation.

If the requester needs an uninterrupted minimum interval, a worker with insufficient remaining availability is ineligible. A worker may withdraw new offers and drain, but must continue serving existing accepted commitments until expiry or authorized release, or record a breach. A revised market offer cannot shorten an existing contract. Worker shutdown, managed-worker withdrawal and runtime replacement must respect this rule.

## 6. Continuation, consistency and failure

### 6.1 Normal execution

1. Authenticate requester and resolve the chat under its requester scope. Validate operation, model, ring, policy, expected revision and request identity.
2. On start, select an eligible worker and obtain a capacity reservation and accepted terms. On continuation, route to the lease holder through its owning Hub, preserving the existing security and affordability constraints.
3. Use the current work offer/accept/authorize mechanism. Before authorization, reserve resources but do not perform paid inference. Bind authorization to chat, action, lease generation, expected revision and payload digest, in addition to the existing model and operation.
4. Worker checks its exact local state, stages the turn and evaluates only the new token suffix when possible. Stream provisional output through the existing work session.
5. Worker reports the terminal result and actual retained-state descriptor. The Hub commits the next revision using a compare-and-set on the previous revision and fencing generation. Couple the turn outcome and accounting through the existing durable session mechanism with an idempotent reconciliation record; no independent second charge.
6. The requester receives the committed result and updated retention deadline. A retry of the same request ID and payload returns the existing session/result; reuse with a different payload fails. A stale revision is rejected rather than appended to the wrong history.

One in-flight mutation per chat is the initial rule. Parallel chats are permitted subject to capacity. Streaming output is provisional until committed. If a crash occurs between generation and commit, reconcile by session identity; staged inference state is not the committed head. If the worker cannot prove it has restored the committed prefix, mark its cache unavailable and reconstruct explicitly. Cancellation or partial output does not implicitly append a turn. Any explicit partial-commit feature requires its own protocol and evidence.

### 6.2 Recovery

The requester retains the complete authorized semantic transcript. The Hub need not store plaintext history. On a lease miss, early departure, eviction, incompatible runtime, or corrupted context, the Hub reports `chat_recovery_required` with the last committed revision and an outcome reason. It must not silently submit the entire conversation to a different worker, purchase a new prefill, or weaken trust constraints.

With the requester's approval (including a previously authorized automatic recovery policy and cost ceiling), the Hub chooses an eligible worker, starts a new lease generation and reconstructs from the authoritative history. The recovery request identifies the committed revision and digest. Full prefill is allowed and reported as such. No completed tool operation is replayed merely to reconstruct its recorded result. An incompatible model requires a separate explicit choice. Native snapshot transfer can be added later, after qualification, and is never a correctness dependency.

Reconnection of the same worker must be authenticated and fenced. It may resume an existing commitment only if the runtime instance and retained state remain valid and the reconnect policy permits it. A new runtime with the same worker identity is not evidence that the cache survived. Cross-Hub reconnects preserve commitments and event history. A stale owner or old worker lease generation cannot commit work.

### 6.3 State model

Chat states: `opening`, `active`, `recovery_required`, `released`. Turn states use the existing work-session lifecycle. Cache lease states: `reserved`, `retained`, `expired`, `released`, `breached`. Expiry is a normal end of a cache commitment, not destruction of the semantic chat; another lease may be purchased. A lease that has breached retains its historical terminal record after successful recovery. Timeout and retry decisions use Hub-authoritative time with an explicit reconnect grace policy; worker wall-clock assertions are not authoritative.

## 7. Native worker runtime and WEC research

A persistent native inference service must survive the completion subprocess or task that initiated a chat. Keep a resident model and a context manager, with a bounded queue and independent chat contexts. Initially one context per chat may be simpler to qualify; shared model weights, sequence-slot reuse and advanced scheduling can follow measured resource qualification.

The runtime adapter must expose model identity and qualification, tokenization/template identity, allocate/reserve, append/prefill, generate, inspect token evidence, cancel, reset/rollback, release, and report actual resource usage. Optional export/import operations are separately advertised. The Hub depends on these observable capabilities, not specific llama.cpp Python bindings or a particular WEC release. Keep `tools.wec06c_smoke` experimental; extract qualified production mechanisms instead of turning the smoke harness into a daemon.

A worker holds two logically distinct resources for a chat: ordered semantic messages and the exact model-specific inference prefix. The latter includes the token trajectory, template, model weights and native context layout, and any attention/recurrent memory required to continue. A rendered transcript is not automatically identical to the cached token sequence. The runtime must compute the exact canonical next prompt, establish the longest valid reusable prefix, and evaluate its suffix. If a template rewrites previous thinking markers or truncates history, the worker must safely roll back or rebuild; it must never use incompatible memory. The final generated token and any required delimiters must be committed to native state or explicitly evaluated at the next append. Report actual reused and newly evaluated tokens.

Fingerprint model artifact, tokenizer, template, runtime/ABI, context configuration and applicable verification profile. Keep sampling settings and token evidence needed by the evolving WEC methodology. Any stateful implementation must preserve token-level inspection and independent teacher-forced verification. Existing WEC06C evidence does not establish this multi-turn capability. Qualify it against an independent cold reconstruction with the same canonical prefix and controlled generation parameters, including thinking mode and models with recurrent memory. Establish numerical comparison tolerances per qualified runtime; don't assume identical sampled text alone proves cache reuse or correctness.

The worker shall isolate chats by requester scope, trust boundary, lease and lineage; never reuse private context across requesters merely because a prefix matches. On release or expiry, discard retained semantic content, native context and temporary artifacts according to the agreed retention/deletion policy. Do not promise that untrusted hardware can prove physical erasure. Do not add prompts, hidden tokens or attachments to Hub metadata or ordinary operational logs. Existing completion logging behavior is not a precedent for new chat content handling.

## 8. Hub persistence and reliability

Extend the existing FoundationDB-backed Stable Hub infrastructure with an independently keyed chat directory. Do not put indefinitely growing transcripts or native cache blobs in the existing shared worker-session JSON document. The requester remains responsible for its durable transcript. The Hub retains only the minimum metadata necessary for authorized routing, continuity, accounting and reliability, with appropriately scoped digests and identifiers.

Proposed logical key layout (not a final FoundationDB encoding):

```text
chat / requester_scope / chat_id / head
chat / requester_scope / chat_id / revision / revision_id
chat / requester_scope / chat_id / lease / lease_generation
chat / requester_scope / chat_id / turn / request_id
chat / worker_id / active_lease / lease_id
chat / worker_id / commitment_event / event_id
```

Records identify committed revision, lineage, bound model and qualification, worker ownership, lease deadline, capacity reservation, work-session link and terminal outcome. Use bounded per-chat transactions, compare-and-set revisions and idempotent event records. Keep chat retention independent from work-stream retention and preserve enough committed turn metadata to reconcile outcomes before accepted-work records are purged. The directory must be visible to authorized Hubs in the same shared topology, with a single fenced lease owner. Store no reusable authentication secrets or cross-requester lookup indexes accessible to unauthorized callers.

### 8.1 Reliability evidence

A worker's offer is a claim. A worker's accepted commitment is an obligation. A verified result is evidence of computational behavior. These are different things.

| Observed event | Reliability classification |
|---|---|
| Worker remains reachable and meets contracted obligations through the advertised operating commitment | Availability fulfilled |
| Accepted retention interval ends normally | Retention commitment completed, subject to the evidence available |
| Worker disappears before an accepted deadline beyond its reconnect grace | Availability/retention breach, classified without double-counting the incident in a composite metric |
| Live worker loses a reserved context or silently rebuilds instead of providing contracted reuse | Retention breach |
| Valid continuation cannot be admitted or completed within accepted service terms | Service failure; attribute the cause |
| Requester releases chat or violates its agreed context limit | Not a worker breach |
| Hub outage prevents observation | Infrastructure failure or unknown outcome; do not automatically blame worker |
| Worker returns corrupted or unqualified inference evidence | Computational integrity failure, handled under the WEC trust policy |

Record accepted and actual time, observed interruption, recovery time, negotiated duration, affected chat/worker/lease identifiers, evidence type and outcome. One outage may affect multiple leases; retain both incident-level and lease-level records. Use independently observed Hub events where possible; worker reports alone cannot establish fulfillment. A heartbeat establishes reachability, not cache residency. Continuation probes and runtime evidence establish stronger observations, but WEC research must determine what qualifies as trustworthy proof. Unprobed intervals should not be represented as independently verified residency.

Publish separate statistics for availability, retention, completion delivery and computational integrity, with sample count, total promised duration, duration buckets, observed breach counts and observation coverage. New workers begin with insufficient evidence, not perfect reliability. An identity change must not silently inherit an established reputation or wipe attributable outstanding commitments. The precise identity and reputation inheritance policy remains a separate trust decision.

## 9. Routing, accounting and requester experience

Initial `/chat` selection uses existing eligibility constraints plus accepted chat capability, remaining operating window, available memory, agreed retention and applicable reliability policy. Once a lease is active, the normal continuation routes to the same worker; it does not reopen a price auction for each turn. The worker still must satisfy authorization, ring, model, capacity and credit constraints. If a requirement cannot be satisfied, return a specific failure or recovery choice, not a silent downgrade to stateless completion.

A requester should see the worker's offered retention duration and reliability evidence before committing. After acceptance show the current retained-until time, reserved context budget, worker status and whether the latest turn reused the cache. If the context is lost, distinguish early breach from normal expiration and disclose the reconstruction cost before purchasing recovery. The UI may offer ordinary completion as an explicitly chosen alternative; this must not appear as successful retained continuation.

Reuse existing turn settlement and credit-hold mechanisms. For the first implementation, keep pricing compatible with the existing supported work price contract; disclose whether retention is included in the quote and do not introduce an unimplemented memory-rental charge. Capture separate metering fields before changing pricing:

- transmitted new content bytes and recovery-history bytes;
- canonical context tokens, reused prefix tokens and newly evaluated prefill tokens;
- generated tokens, including the categories needed for the WEC verification policy;
- time to first token, prefill time, decode time and end-to-end latency;
- reserved and actual context memory, retention interval and reconstruction events;
- charged amount, charge basis and authorized recovery cost, where applicable.

Do not charge for the same completed turn again following retry or stream reconnection. Any recovery charge must be separately disclosed and authorized. Future pricing may distinguish new prefill, output generation, retained memory over time and verification. Reliability can later influence expected recovery cost and marketplace selection. Compensation, penalties, collateral and memory-time tariffs are deliberately deferred until observations and accounting are qualified.

For N equal-sized incremental context additions of T tokens, an idealized cold stateless path evaluates T × N × (N+1)/2 prefix tokens, while exact retained continuation evaluates T × N new prefix tokens. Actual generation, attention over prior tokens, verification, transfer and retention costs remain. This is a model for the benefit, not measured performance. A successful feature must demonstrate actual savings rather than merely report cache hits.

## 10. Trust boundaries and Byzantine recovery

The `/chat` pathway may expose history to a worker for longer than the stateless pathway. The requester must knowingly select that retention policy. It must respect existing authorization, wallet/account, model and trust-ring constraints; it must not weaken a Hub-blind or encrypted pathway by introducing plaintext transcript storage. Any separate encrypted provider pathway requires its own compatibility qualification before offering `/chat` there.

The worker's cache descriptor is an optimization hint, not an authority for truth or settlement. Verify output and enforce model execution policies independently of a worker's declared cache status. Bind every result to the chat lineage, expected revision, worker ownership epoch, lease generation and work session. A verifier may retain its own independently constructed state under a separate lease; accepting the generator's claimed native state is not independent verification.

For long-running agents, a Monitor may invalidate a previously committed result and all descendants that depend on it. Chat lineage must therefore support fencing and invalidation independently of the work-session result stream. Preserve the invalidated branch for audit where authorized; prevent further mutation of it. Start a new lineage from the last accepted checkpoint, using an independently qualified surviving cache if available or explicit reconstruction from the requester. No cached descendant of an invalidated prefix can be treated as a valid continuation. External tool side effects need their existing agent-level recovery semantics; rewinding an inference cache does not reverse them.

## 11. Implementation sequence

The following phase names are proposed, not existing release labels.

| Phase | Deliverable and exit criterion |
|---|---|
| HCE01A — Contract | Document and implement the new operation, message/identity schemas, QoS advertisement and capability negotiation. Legacy completion acceptance remains unchanged. |
| HCE01B — Hub directory and leases | Scoped persistence, capacity reservations, renewal/expiry, owner fencing, durable commitment events and status endpoints. Deterministic clock tests exercise lifecycle and Hub restart. |
| HCE01C — Native continuation | WEC-derived resident model runtime supports exact token-prefix reuse, history appends, bounded context, release, cancellation and independent cold-reference comparison. No Ollama dependency in this path. |
| HCE01D — End-to-end chat routing | Requester and Hub `/chat` dispatch, authenticated work authorization, streaming, revision commit and settlement; worker/SLH continuation routing. Prove delta-only transport and real reuse. |
| HCE01E — QoS and worker failure | Multi-worker tests of early dropout, normal expiry, reconnect, explicit recovery, memory overcommit rejection and reliability history. |
| HCE01F — Requester integration | Chat Console and relevant clients can select chat-capable workers, display deadlines and reliability, retain authoritative transcript and approve recovery. Keep stateless mode available. |
| HCE01G — Verification integration | WEC qualification policy evolves without replacing Hub chat contracts; test independent verification contexts and invalidation/recovery of conversational lineage. |
| Later research | Portable snapshots, multi-context optimization, retention pricing, redundancy and penalties based on measured evidence. |

Use narrowly scoped changes at each phase, retaining the existing acceptance gates. The existing Stable Hub Lab is the primary integration and interactive qualification environment. Extend it alongside each phase, beginning with HCE01A; section 15 defines the mandatory lab deliverables and acceptance progression. Do not declare HCE01 complete on the strength of simulated routing, a successful model load or a worker heartbeat.

## 12. Required acceptance evidence

Proposed primary entry point: `python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage A` (see section 15). The proposed `python -u -m tools.hce01_chat_smoke` may remain a thin optional command-line wrapper over the same campaigns, not a separate lab or second implementation. Reports should be written under `runtime/reports/hce01-chat/`. The experiment must use the real qualified native inference runtime for performance and computational correctness claims; deterministic fixtures are useful for protocol and failure tests but insufficient for native inference qualification.

| ID | Required test | PASS evidence |
|---|---|---|
| CHAT-01 | Legacy regression | Existing stateless request and worker acceptance paths continue to function without new chat fields. |
| CHAT-02 | New capability | Legacy worker is never selected for `/chat`; qualified worker advertises and accepts bounded terms. |
| CHAT-03 | Three or more turns | Stable chat and lease identity, distinct authorized turn sessions; follow-up payload contains new messages only. No old history crosses the worker transport on a resident cache hit. |
| CHAT-04 | Native reuse | Instrument actual native prefill/decode calls; show the number of prefix tokens reused and suffix tokens evaluated, without resetting and processing the old prefix. Compare against a cold reference using the same canonical prompt. |
| CHAT-05 | Performance | Paired warm and cold runs with identical model, settings and context lengths. Record network bytes, actual prefill tokens, time to first token, latency, memory and metered/charged cost. Report distributions and any regressions; no fabricated hit counters. |
| CHAT-06 | Capacity | Retain two or more isolated chats, reject overcommit without evicting promised contexts, and respect the advertised memory and concurrency limits. |
| CHAT-07 | Commitment | Renew a lease under its negotiated policy, test natural expiry and requester release, and verify a withdrawn offer does not shorten accepted commitments. |
| CHAT-08 | Early dropout | Remove Worker A before the deadline. Hub detects lost service, preserves revision and breach evidence, presents recovery choice and reconstructs on Worker B only when authorized. Report full prefill and its cost. |
| CHAT-09 | Retry and concurrency | Retry same request, reject changed-payload duplicate and stale revision, race two continuations, interrupt a stream, cancel and reconcile crash boundaries. Exactly one committed turn and charge for each successful request. |
| CHAT-10 | Ownership and privacy | Hub restart/cross-Hub routing, reconnect fencing, wrong-requester access denial, old lease rejection, no cross-chat memory leakage, no new plaintext Hub metadata/logs. |
| CHAT-11 | Template and context boundaries | Validate multi-turn thinking/template differences, final-token handling, incompatible fingerprint, context exhaustion and safe rebuild/branch behavior. |
| CHAT-12 | Trust and recovery | Reject stale/unqualified evidence; invalidate a dependent branch and continue from the correct valid revision without replaying recorded side effects. |

The live benchmark should compare equal conversations through `/chat.completions` and `/chat`; distinguish normal model residency from conversation-prefix residency. A worker that retains only textual history passes a bandwidth test but fails CHAT-04. A worker that caches native state but accepts a wrong prefix fails correctness. A system that recovers after dropout but discards the breach record fails QoS accounting.

## 13. Open decisions and limitations

The proposed operation name, routes, schema, renewal convention, grace interval, memory quota units, pricing model and numerical qualification tolerances require implementation review. No fixed retention duration, reliability threshold, or new tariff has been imposed. Initial recovery relies on the requester's transcript, not portable native snapshots. Whether and how native state can be safely transferred between workers must be separately researched. The current WEC research is changing; this specification makes its qualification interface versioned rather than freezing its present experimental implementation.

This document is an architectural proposal based on source inspection and the governing feature requirements. No code has been changed, no runtime has been executed, and no acceptance or performance claim is made.

**Architectural acceptance principle:** `/chat` is a new service that purchases continued access to retained computation for a bounded, observable interval. `/chat.completions` remains the independent, stateless service. Both use the same Main Computer trust and economic infrastructure.

## 14. Detailed patch plan

This section expands the phase-level sequence in section 11 into individually reviewable repository patches. The architecture and acceptance requirements in sections 1–13 remain governing. The sequence below describes the implementation plan. Section 16 records the HCE01A implementation and its limited qualification; later phases remain planned. Preserve the legacy stateless completion pathway throughout. HCE01B and HCE01C may proceed independently once HCE01A establishes their shared contracts; HCE01D integrates both. The WEC research remains free to evolve independently of the Hub contracts.

### HCE01A — Architectural and protocol foundation

| Patch | Scope | Exit criterion |
|---|---|---|
| HCE01A1 — Documentation and baseline | Install this specification, inventory the requester/Hub/Worker/SLH completion pathway, establish the HCE acceptance matrix and record existing completion regression evidence. Document HCE/WEC component boundaries. Install the Stable Hub Lab campaign and interactive experiment scaffold specified in section 15. | Existing stateless behavior has a recorded baseline; documentation does not imply that the baseline has already been executed. |
| HCE01A2 — Stateful operation contract | Add separately advertised `chat` operation alongside `chat.completions`; define versioned chat identity, revision, lineage, start/continue/recover/release, retention terms, context capacity, qualification references and specific errors. Integrate with `main_computer/model_execution_contract.py` and `main_computer/worker_market_contract.py`. | Legacy workers remain eligible for ordinary completions but not stateful chat; no unqualified production chat advertisement. |
| HCE01A3 — Worker QoS advertisement | Extend market registration to advertise operating deadline, retention duration, capacity, qualification and contract version. Distinguish an offer from an accepted, immutable commitment. | Hub recognizes eligible chat offers without changing legacy selection or treating advertised capacity as verified availability. |

Illustrative QoS profile (not default service terms):

```json
{
  "chat_qos": {
    "contract_version": 1,
    "available_until": "<UTC timestamp>",
    "retention_seconds": 3600,
    "max_context_tokens_per_chat": 32768,
    "max_retained_chats": 4,
    "available_context_capacity": 65536,
    "runtime_qualification_id": "<qualification>"
  }
}
```

The first implementation bundle should combine HCE01A1–A3 as `MCEL_HCE01A_chat_contracts.zip`. Include shared contracts, legacy regression tests, the initial Stable Hub Lab campaign, its interactive experiment scaffold and runbook instructions. Implement HCE01A-L in the same bundle (section 15). Do not implement native inference or advertise production chat service in this bundle.

### HCE01B — Hub conversational infrastructure

| Patch | Scope | Exit criterion |
|---|---|---|
| HCE01B1 — FoundationDB chat directory | Add independently keyed, requester-scoped chat metadata, heads, revisions, leases, turns, worker lease indexes and commitment events as described in section 8. Do not store plaintext transcripts or native cache blobs in the Hub directory. | Authorized chat metadata survives Hub restart and is accessible across eligible Hub instances. |
| HCE01B2 — Lease management | Separate connection ownership, operating commitment and chat retention. Implement reservation, acceptance, renewal, expiry, release, fencing, reconnect grace and durable breach recording. | Deterministic clock tests establish that accepted commitments cannot be silently shortened, erased or overcommitted. |
| HCE01B3 — Conversation-aware routing | Extend `StableHubWorkerMarketDirectory` with distinct chat eligibility and selection. Route continuations to the current fenced lease owner, rather than reopening the market for every turn. | Fixture tests prove affinity while preserving model, trust, authorization, credit and resource constraints and unchanged stateless routing. |
| HCE01B4 — Hub endpoints | Implement start, continue, status, recover and release interfaces from section 4; reuse existing authorization, work streaming and settlement. | Deterministic fixture workers complete incremental conversations; no claim of native computational reuse. |

### HCE01C — Native worker conversational execution

WEC06C and subsequent experiments supply the native inference methodologies and verification requirements. Do not promote `tools.wec06c_smoke` into a production daemon or bind the Hub protocol to its current implementation. The target stateful worker is not Ollama-based.

| Patch | Scope | Exit criterion |
|---|---|---|
| HCE01C1 — Persistent native runtime boundary | Extract suitable WEC-derived capabilities into a production-oriented runtime interface that outlives an individual turn: model residency, context allocation, tokenization, prefill, generation, inspection and release. | Multiple independent requests share resident model weights without requiring a model reload for each request. |
| HCE01C2 — History and native continuation | Preserve ordered semantic history and exact inference prefix. Qualify template rendering, thinking tokens, final-token handling, context positions, native memory, fingerprint compatibility and suffix evaluation. | Instrumented execution demonstrates actual prefix reuse and correctness against independent cold reconstruction. |
| HCE01C3 — Multiple retained chats | Separate model residency, generation concurrency and reserved context memory. Alternate isolated contexts without clearing unrelated chats. | At least two independent chats retain their state across interleaved requests, with no context leakage or unnecessary old-prefix evaluation. |
| HCE01C4 — Retention enforcement | Reserve capacity, enforce deadlines, release expired contexts, drain gracefully and reject requests that exceed available capacity. | Overcommit is rejected without evicting another requester's promised state. |
| HCE01C5 — Native performance qualification | Compare paired stateless cold-context and retained warm-context execution using the same resident model and canonical conversation. Measure actual prefix evaluation, network payload (when integrated), time to first token, generation, memory, latency and cost basis. | Demonstrated computational savings with cold-reference correctness; report measured regressions and limitations rather than theoretical ratios as results. Transport and settlement savings are finalized in HCE01D3. |

### HCE01D — End-to-end infrastructure integration

| Patch | Scope | Exit criterion |
|---|---|---|
| HCE01D1 — Worker live session | Connect the native runtime to `main_computer/worker_live_session.py` and its execution boundary. Keep chat state independent of individual paid work sessions. Commit revisions with fencing and retry-safe semantics. | Three or more real successive completions use one retained conversation with separately authorized and settled sessions. |
| HCE01D2 — SLH managed worker | Extend `main_computer/slh/managed_gateway.py` and managed scheduling to preserve context ownership and capacity between turns. Do not recycle a worker holding an outstanding commitment unless an authorized recovery mechanism fulfills it or a breach is recorded. | Managed worker remains available between turns without keeping a completed paid session open. |
| HCE01D3 — Accounting and transport | Measure incremental versus reconstruction bytes, reused and newly evaluated prefix tokens, generated tokens, retention resources and reconstruction costs. Retain existing supported pricing and disclose charge basis. | Delta-only continuation over the real transport, actual native reuse, no duplicate settlement, no silent reconstruction or unauthorized charge. |

### HCE01E — QoS and worker reliability

| Patch | Scope | Exit criterion |
|---|---|---|
| HCE01E1 — Fulfillment accounting | Record normal expiry, voluntary release, premature departure, premature eviction, valid continuation failure, infrastructure failure/unknown and computational integrity events under section 8.1. | Reconnects and Hub restarts cannot erase attributable failures; observation gaps are not counted as proven fulfillment. |
| HCE01E2 — Reliability profiles | Publish availability, context retention, completion delivery and computational integrity independently, with sample counts, duration buckets and evidence coverage. | Requesters distinguish established reliability from insufficient evidence; untested workers are not assigned perfect ratings. |
| HCE01E3 — Dropout and recovery | Run two workers: A accepts a lease, completes successive turns and terminates before the deadline; B is an eligible recovery candidate. Also test normal expiration. | Record breach durably, preserve committed revision, disclose reconstruction cost and recover only with requester authorization or an already authorized policy. Normal expiration is not a breach. |
| HCE01E4 — Reliability-aware selection | Add requester-selectable minimum QoS and reliability constraints to chat selection. Retain existing stateless policy. | Selection reflects the requested continuity service rather than solely the cheapest isolated completion. |

### HCE01F — Requester and Chat Console integration

| Patch | Scope | Exit criterion |
|---|---|---|
| HCE01F1 — Requester chat client | Maintain durable authoritative history at the requester and send only new messages and expected revision on continuation. Keep stateless completion supported. | Client starts, continues, queries, releases and explicitly recovers a chat; retries do not duplicate turns. |
| HCE01F2 — Chat Console | Expose offered QoS/reliability before acceptance; display selected worker, service status, retention deadline, revision, context usage, reserved capacity and latest reuse evidence. | Users know how long the retained service is promised and can distinguish verified reuse from unqualified worker claims. |
| HCE01F3 — Expiration and recovery UX | Distinguish fulfilled expiry, early breach and unknown status. Present a reconstruction quote and an explicit recovery choice, retaining the stateless alternative. | Complete user-facing continuation and recovery workflow without hidden retransmission or reconstruction charges. |

### HCE01G — WEC verification and Byzantine recovery

| Patch | Scope | Exit criterion |
|---|---|---|
| HCE01G1 — Versioned native qualification | Integrate applicable evolving WEC qualification requirements without permanently binding the Hub to WEC06C or replacing the chat contracts. | Unqualified or incompatible runtime evidence is rejected; qualification versions can evolve independently. |
| HCE01G2 — Persistent verification contexts | Permit independent verifiers to retain their own native contexts under separate leases. Preserve teacher-forced evaluation and token-level evidence as required by WEC. | Verification gains prefix reuse without depending on the generating worker's unverified cached state. |
| HCE01G3 — Lineage invalidation | Connect chat lineage and fencing to the Byzantine Monitor and bastioned recovery architecture. Invalidate dependent descendants and recover from the last accepted checkpoint. | Monitor-triggered rollback rejects stale branches and resumes valid history without replaying completed external side effects solely to reconstruct context. |

### Acceptance runner and qualification progression

Extend the existing Stable Hub Lab runner incrementally alongside implementation. The primary commands below are proposed, not currently implemented; an optional compatibility wrapper must delegate to the same campaign:

```powershell
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage A
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage B
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage all
```

Write evidence under `runtime/reports/hce01-chat/`. Stage reports must distinguish fixture, native runtime, real transport and end-to-end evidence. Keep existing acceptance gates in force; the complete CHAT-01–CHAT-12 matrix in section 12 is authoritative. A partial stage PASS does not certify the whole feature. Each patch must specify and execute its applicable regression and acceptance tests before claiming qualification; record skipped, unavailable and failed requirements explicitly.

| Gate | Principal stages | Evidence |
|---|---|---|
| Legacy compatibility and capability | A, all subsequent stages | CHAT-01, CHAT-02; unchanged stateless service |
| Protocol and persistence | B, D | CHAT-03, CHAT-07, CHAT-09, CHAT-10; fixture results distinguished from live results |
| Native reuse and isolation | C, D | CHAT-04, CHAT-05, CHAT-06, CHAT-11; actual native calls and independent cold reference |
| End-to-end economics and settlement | D | CHAT-03, CHAT-05, CHAT-09; actual transmission, computation and accounting |
| QoS, reliability and worker replacement | E, F | CHAT-07, CHAT-08, CHAT-10; durable events and authorized recovery |
| Requester workflow | F | Applicable CHAT-03, CHAT-07, CHAT-08, CHAT-09, CHAT-10 evidence exposed accurately to users |
| Verification and lineage recovery | G | CHAT-12 and applicable earlier gates; independent verification and invalidation |

Portable cache migration, replicated inference state, separate memory-time tariffs, financial penalties and advanced marketplace optimization remain later research. They are not prerequisites for initial `/chat` qualification, nor implied by the first implementation patch.


## 15. Stable Hub Lab — continuous development and qualification

### 15.1 Governing decision

HCE is not to be developed behind a separate smoke application and integrated with the Hub Lab only after implementation. The existing Stable Hub Lab is the development and qualification environment for the feature, with the interactive Byzantine Agent Lab as its operator surface. Each HCE phase must add the corresponding lab experiment, observations and regressions in the same patch (or in its required companion lab patch). A phase is not complete until the applicable lab gate has been run and its evidence recorded. Early fixture gates must not be represented as native or live qualification.

The existing headless and interactive entry points are distinct, but should share one HCE campaign implementation and report/event schema. Existing arithmetic, RAG, agent-live, market, worker-cycle, and recovery experiments remain available and unchanged in behavior. Production code must not depend on lab fixtures or observer code.

### 15.2 Existing repository integration points

The following files exist in the inspected repository snapshot. Proposed HCE additions are identified separately below.

| Existing source | Integration responsibility |
|---|---|
| `tools/stable_hub_lab/run_lab.py` | Existing topology validation, smoke-cluster supervision, campaign CLI and verifier dispatch. Register the HCE campaign here. |
| `tools/stable_hub_lab/worker_cycle_regressions.py` | Reuse established authenticated requester/Worker, market-isolation and accounting test patterns; retain independent stateless regressions. |
| `tools/stable_hub_lab/rag_live.py`, `agent_live.py`, `rag_observer.py` | Existing live lab and event/observer patterns. Reuse appropriate boundaries without coupling HCE to a RAG mission. |
| `tools/byzantine_agent_smoke.py` | Existing interactive laboratory host and authenticated local observer API. Register a separate chat experiment controller. |
| `tools/stable_hub_lab/rag_observer_ui.html`, `rag_observer_ui.js` | Existing left-hand experiment navigation and chat-like observer UI; add a dedicated Stateful Chat experiment and reuse compatible presentation patterns. |
| `pretty_docs/stable-hub-lab-runbook.md` | Extend the operator runbook in HCE01A-L with new commands, isolation requirements and evidence interpretation; update at each subsequent phase. |
| `tests/test_stable_hub_lab_contract.py`, `tests/test_stable_hub_lab_worker_cycle_regressions.py` | Preserve existing lab contracts and add focused HCE-specific tests rather than weakening old ones. |
| `tools/wec06c_smoke.py` and subsequent WEC qualification tools | Source of evolving native inference/verification methodologies and qualified runtime evidence, not an independent replacement for the Hub Lab or a production daemon. |

Stage A uses `tools/stable_hub_lab/stateful_chat.py` (shared campaign and evidence), the existing authenticated interactive host and navigation assets, and `tests/test_stable_hub_lab_chat_continuation.py`. A dedicated chat observer lifecycle may be added as later phases require. Exact module partition is subject to implementation review. Both headless and interactive controls invoke the same production service boundaries and campaign primitives; neither implements an alternative chat protocol.

### 15.3 Mandatory lab milestones in the patch sequence

The suffix `-L` denotes the lab deliverable within its associated phase, not a new serial development phase. Add each relevant scenario with the subpatch introducing its capability. Implement a phase's first lab work before, or together with, that feature, not after the phase has been declared complete. HCE01B and C retain their independent dependency paths.

| Milestone | When | Headless campaign and interactive lab changes | Gate |
|---|---|---|---|
| HCE01A-L | A1–A3; first implementation ZIP | Establish `Stateful Chat` experiment navigation, shared report and event schema, baseline stateless transcript/cost view, fixture Worker offer cards and capability/QoS checks. Show unimplemented stages as unavailable; no dummy successes. | CHAT-01/02 baseline and contract tests; old workers still complete ordinary requests; no live native-chat claims. |
| HCE01B-L | B1 directory, B2 leases, B3 routing, B4 endpoints | Add start/send/status/release controls with deterministic workers and clock; display chat IDs, revisions, ownership, reservation, deadlines and routing evidence. Add Hub restart/cross-Hub, expiry, retry, race and stale-revision cases as each capability lands. | CHAT-03/07/09/10 at applicable fixture or actual Hub/FDB level; fixture transport and live transport distinguished. |
| HCE01C-L | C1 runtime, C2 continuation, C3 isolation, C4 admission, C5 benchmark | Add WEC-derived native runtime lane, independent cold reference, two interleaved conversations, capacity/eviction controls and warm/cold metrics. Run native prefill instrumentation; do not require completed Hub `/chat` transport yet. | CHAT-04/05/06/11 native evidence, with transport/settlement explicitly pending until D. |
| HCE01D-L | D1 Worker live session, D2 SLH, D3 accounting | Wire Stateful Chat experiment to authenticated real local Hub/Worker and SLH pathways. Add three-turn legacy-vs-chat comparison through real transport, worker/turn identities, request bytes, prefix evaluation, settlement and cost. | CHAT-03/04/05/09 live, with actual native reuse, delta-only messages, distinct paid turns and ledger reconciliation. |
| HCE01E-L | E1 events, E2 profiles, E3 recovery, E4 selection | Add normal expiry, early Worker exit, cache loss, reconnect and recovery scenarios. Display offered/accepted QoS, observed outcomes, historical reliability, recovery quote and explicit authorization; use a second eligible Worker. | CHAT-07/08/10; attributable breaches persist, normal expiry is not penalized, recovery is authorized and correctly charged. |
| HCE01F-L | F1 client, F2 Chat Console, F3 recovery UX | Drive the production requester client from the lab and compare its observed state with Hub/Worker reports; qualify the real Chat Console separately. Verify deadline/recovery display and stateless selection. | Relevant CHAT-03/07/08/09/10; lab UI success alone does not certify the production Chat Console. |
| HCE01G-L | G1 qualification, G2 verifier context, G3 lineage | Add independent verifier cache metrics, qualification/version evidence and a deterministic Monitor rejection/rollback experiment. Observe invalidated and restored revisions, separate worker/verifier states and recorded external operations. | CHAT-12 plus relevant earlier gates; stale lineage rejected, no repeated completed side effects, no generator-supplied cache masquerading as independent evidence. |

### 15.4 Interactive experiment

Add `Stateful Chat` as a selectable experiment in the existing left navigation, not as a modal or a new unrelated application. Preserve existing default experiment behavior. The new experiment should have a configuration view, chat conversation, Worker/Hub state, comparison/economics and results/history views. Build the simplest usable view in A-L and extend it as genuine capabilities become available.

The conversation area is chat-like: sending a message initiates one turn; stream responses and show the associated execution evidence in collapsible step details, rather than presenting protocol frames as assistant prose. Automatically collapse superseded execution details unless the operator reopens them. Configuration offers stateless baseline and stateful chat modes, fixture versus qualified native execution, worker offers and applicable retention terms. Display which mode is active, and never silently substitute one for another. Real-native and live-transport controls remain explicitly unavailable until implemented and qualified at their respective stages.

The comparison view runs equivalent canonical conversations through both pathways. Use identical model, settings and scripted transcript for paired cold/warm measurements; replay the reference tokens for exact-prefix checks where needed rather than assuming independently generated histories are identical. Keep independent generation correctness tests as well. Show current worker, chat/lease/revision, deadline and remaining commitment, per-turn request bytes, evaluated/reused tokens, generation, latency, context usage, accounting and evidence provenance. Show full-history reconstruction as reconstruction rather than cache reuse. Do not claim cost savings from token-volume estimates alone; distinguish estimates, metered usage and actual charges.

The reliability scenario offers two isolated test Workers with different retention terms. The operator starts a chat, sends subsequent messages, observes affinity and native reuse, and then selects a controlled early-stop or normal-expiry action. Stop only the experiment's owned disposable Worker, never an arbitrary process. Show breach/expiry evidence, recovery quote and an explicit authorized recovery action. Preserve the original conversational history at the requester and report the additional prefill and cost when recovery uses Worker B. Fixture clock advance and real-time process tests must be labeled separately. The operator can run scripted scenarios automatically or step through them interactively; both use the same assertions.

### 15.5 Headless entry points, isolation and evidence

Existing command (preserve):

```powershell
python -u -m tools.stable_hub_lab.run_lab --verify-worker-cycle-local
```

Proposed new commands, added incrementally rather than claimed to exist today:

```powershell
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage A
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage B
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage C
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage D
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage E
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage F
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage G
python -u -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage all
```

Use the existing interactive host invocation (`python -u -m tools.byzantine_agent_smoke --run --open`); select Stateful Chat once A-L is implemented. The Stage A interactive experiment and CLI options are implemented; other stages remain unavailable and return non-success. Follow the existing runbook for local smoke topology/cluster startup and validation. Campaigns that own a disposable cluster must use isolated namespaces and ports, unique run capabilities and disposable test accounts; campaigns using the existing smoke cluster must explicitly validate its identity and isolate test workers. Neither may target production or mutate Mainnet/Testnet. Report progress, phase timeouts and failing step immediately; do not conflate waiting with deadlock. Keep existing worker-cycle and other regression gates in force.

Each run produces one canonical report under `runtime/reports/hce01-chat/<run-id>/`, with a stage result and per-test evidence, model/runtime/qualification fingerprints when applicable, topology/worker identities, actual timing and usage, and a redacted event trace that can be viewed by the interactive experiment. Do not persist credentials, plaintext conversation payloads or sensitive native cache material in ordinary lab reports. Fixtures use synthetic transcripts; any transcript necessary for live debugging remains within the authorized test boundary. Mark unimplemented or unavailable gates explicitly; `NOT_RUN`, `BLOCKED`, fixture PASS and actual live PASS are distinct. An `all` run must not certify HCE01 if required gates are missing or failed.

### 15.6 First patch adjustment

`MCEL_HCE01A_chat_contracts.zip` now includes HCE01A1–A3 **and HCE01A-L**. It must deliver the contract and marketplace schema, baseline regression, Stable Hub Lab campaign scaffold, selectable interactive Stateful Chat experiment, fixture capability/QoS checks and the runbook changes. It must not implement or advertise unqualified native conversational service. Subsequent patches extend this same experiment and qualification campaign in lockstep with production functionality. There is no separate final lab-integration phase.


## 16. HCE01A implementation and evidence boundary

HCE01A1-A3 and HCE01A-L are implemented at the contract and offline laboratory boundary. No production `/chat` route, durable chat lease, native inference or live stateful worker advertisement is enabled. The existing `input.kind="chat"` continues to resolve to `chat.completions`. Explicit `operation="chat"` (or a required `chat` capability) is refused by the generic work contract to prevent accidental routing through the old dispatcher. `normalize_worker_market_profile(..., chat_preview=True)` validates candidate chat offers for the offline lab; production registration rejects chat capability or chat QoS until the actual pathway is admitted. The preview flag is an internal validation option, never requester input or a qualification decision.

`main_computer/chat_execution_contract.py` owns version 1 candidate action envelopes, identity and revision fields, history digest and lease generation, QoS, accepted-term shape and error vocabulary. Start/recover carry model/ring and reservation terms, continue carries incremental user messages and expected revision/fence, and release carries identity/fence. Only text messages are supported by this initial schema; tool calls, results and attachments require a later explicit contract. The validated commitment shape bounds its retention deadline by the operating window, but does not create, renew or reserve a lease. Actual qualification identity verification, availability, admission, authority and durable ownership are not asserted by the preview.

`tools.stable_hub_lab.stateful_chat.qualify` runs the same Stage A campaign for the headless CLI and the interactive authenticated local host. It uses synthetic transcripts and a fixed fixture clock, two candidate offers and one legacy profile. The baseline shows serialized request size, not measured network traffic, tokens, latency or charges. The in-memory market is exercised through its real registration/selection functions. Reports mark native and live chat execution false, and stages B-G NOT_RUN. An `all` run fails closed while those stages are unavailable.

Implementation verification in the isolated snapshot (not production certification):

- `python -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage A`: 12 contract/fixture checks PASS, exit 0.
- `python -m tools.stable_hub_lab.run_lab --verify-chat --chat-stage all`: exit 1 as required; A PASS, B-G NOT_RUN.
- `python -m pytest -q --confcutdir=tests tests/test_stable_hub_lab_chat_continuation.py tests/test_model_execution_contract_patch1.py tests/test_stable_hub_worker_market.py tests/test_stable_hub_lab_contract.py tests/test_byzantine_agent_experiments.py::test_paired_head_compiles tests/test_byzantine_agent_experiments.py::test_http_authority_and_preview tests/test_stable_hub_worker_live_session.py::test_worker_live_session_uses_open_websocket_and_fdb_style_owner_directory`: 33 passed. Covers new local HTTP authority and shared campaign, existing market/model contracts, old laboratory surface, and the existing local WebSocket worker-session test. No real FDB cluster or WEC native runtime was started.
- `node --check tools/stable_hub_lab/rag_observer_ui.js`: exit 0. Browser visual/interaction testing has not been performed.

The full CHAT-01/02 production acceptance requirements remain open beyond these stage-specific fixture and regression observations. Next: HCE01B1 and its lab companion for the durable Hub chat directory, or HCE01C1 in parallel for the native runtime boundary. Do not enable the production operation before the transport, authorization, qualification and retention admission path is implemented.
