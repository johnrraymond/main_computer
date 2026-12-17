# Agent Runtime and Recovery

Start here: [Agent and RAG Overview](agent-rag-overview.md)

The runtime keeps long-running model and tool work observable, cancellable, resumable, and separated from mutation authority.

## High-level operations

- **Start run** — Create a run identifier, policy snapshot, target scope, and audit record.
- **Inspect run** — Return current phase, terminal status, evidence, calls, repairs, and artifacts.
- **Stream run events** — Emit request, wait, content, tool, repair, artifact, and terminal events.
- **Cancel run** — Stop active provider or tool work without silently undoing completed writes.
- **Resume run** — Continue only resumable phases and preserve original lineage.
- **Retry phase** — Repeat a failed phase under explicit limits.
- **Recover after restart** — Reconstruct state from persisted records and reject stale targets.
- **Finalize run** — Write one explicit terminal result and retention metadata.

## Mounted and reference components

```text
main_computer/chat_ai_subprocess.py
main_computer/viewport_routes_rag_assisted_thinking.py
main_computer/ai/rag/orchestration.py
main_computer/rag_code_edit_agent_guidance_smoke.py
```

`chat_ai_subprocess.py` owns subprocess lifecycle, provider event translation, cancellation, and logs for mounted chat/RAG work. The code-edit guidance harness exercises long-running agent steering, restart probes, Ring 3 calls, and recovery-shaped reports.

## Run phases

A general run may include:

```text
intake
→ scope
→ retrieval
→ model or consensus stage
→ deterministic validation
→ repair
→ proposal
→ artifact
→ dry-run
→ approval
→ apply
→ verification
→ terminal result
```

Not every operation uses every phase.

## Resume rules

- Preserve request, policy, scope, source hashes, and prior successful outputs.
- Do not repeat an apply or commit merely because a process restarted.
- Recheck target hashes before resuming edit, artifact, or apply stages.
- Give each retry a new attempt identifier linked to the original phase.
- Enforce bounded retry and repair counts.
- Mark non-resumable states explicitly.

## Audit record

A run record should retain event times, model/provider metadata, prompt and evidence hashes, selected paths, validator outcomes, rejected candidates, repair attempts, artifact hashes, approval data, apply results, verification results, warnings, and terminal status.

Audit summaries should explain inputs, observations, decisions, uncertainties, and next state without storing private model chain-of-thought.

## Continuous paid agent missions — implementation audit (LRA01)

Source-inspected on December 12, 2026 against `main_computer_test-20261212-112844.zip` (uploaded copy). The following is an implementation gap analysis and proposed integration contract, not a claim of production admission or live qualification.

| Existing owner | Implemented boundary | Remaining integration |
| --- | --- | --- |
| `main_computer/agent_shape_smoke.py` | Mission/job/result/evaluation contracts; one paid-job-shaped run; next-task proposals; event and command artifacts | Execute subsequent eligible tasks; persist mission-level state; connect production requester |
| `main_computer/exp_fdb_agent_control.py`, `exp_fdb_agent_runtime.py` | Detached Docker process, read-only source mount, writable run directory, health probe, heartbeat, child supervision and termination | Production transport and restart/reconciliation; existing child exit ends supervision |
| `main_computer/rag_code_edit_agent_guidance_smoke.py` | `write_run_state`, `load_run_state`, completed-stage and restart tracking, guidance commands and Ring 3 reference paths | Reuse applicable checkpoint mechanisms without promoting the scenario-specific harness wholesale |
| `main_computer/slh/public_requests.py` | Organization-funded public admission, durable request identity, policy revision, cumulative ceiling, device and network/account binding, accepted-session lookup | Bind an authorized agent caller and durable mission/job identity; do not bypass gateway authorization |
| `main_computer/stable_hub_temporal.py` | Opt-in accepted-session lifecycle supervision; FDB outbox reconciliation | Keep session lifecycle and accounting separate from mission orchestration |
| `main_computer/task_manager.py` | Process observation/control and declared server lifecycle scheduling | Present agent state and invoke authorized agent controls, not a second workflow scheduler |

### Precise limitations of the agent shape

`AgentShapeSmokeRunner.run()` (lines 1283–1416) writes `next_tasks.json` and exits. `AgentRunWorkflow` is recorded metadata, not an implemented Temporal workflow. `apply_control_commands()` (801–819) applies instruction, pause, resume and cancellation flags; `set_budget` and `approve_next_task` only emit observed events. Command replay and durable pause/resume across restarts are not established. `evaluate_digest_result()` (698–733) scores contract/section presence, not independently verified truth; `pay_decision` is advisory, not a settlement receipt. Follow-up proposals are generated even when evaluation requires review (1387–1402). A `passed` run does not establish useful-work acceptance. Production must gate new work on validated results or explicitly authorized repair, and must never treat model-proposed work as spending authority.

### Proposed continuous mission contract (not implemented)

Reuse the existing agent vocabulary and persist the mission, immutable identity/scope, policy revision, authorized budget, current job and phase, completed results, pending task proposals, command cursor, and explicit terminal reason. Before any external paid submission persist the exact stable request ID and work payload. On restart reconcile the existing admission/session before any new dispatch. Unknown outcomes must stop new purchases for that job; retry only with the same request identity and unchanged payload under the existing gateway rules. Do not repeat completed mutations or commits; recheck current source hashes at mutation boundaries.

A mission may select a validated eligible next task, dispatch it, await its authoritative result, verify it, checkpoint, and repeat. Pause stops new dispatch after the current job; resume rechecks policy and outstanding work. Cancel stops new admissions and reconciles already accepted work, without promising cancellation or refund of an accepted session. Budget changes require the existing authorized financial boundary and must not retroactively erase liability. Approval must bind the selected task and current policy. Commands need durable application and replay protection. Enforce a single active executor per mission or equivalent fencing before concurrent execution is permitted.

### Financial and scheduling boundaries

`PublicRequests.submit` persists admission before network submission; repeated identical requests can recover an accepted session. `get` may return `outcome_unknown` when no session receipt is retained. The gateway's cumulative admitted maximum-price ceilings are not a replenishing balance. Stable Hub/FDB remains authoritative for actual debits, results and settlement. Do not introduce a separate wallet, ledger or automatic refund/release of reserved ceilings. Any agent-specific campaign cap must be enforceable under the shared gateway budget; a container argument or model estimate is not financial authorization. No automatic funding, deployment or live purchase follows from this specification.

Task Manager owns observation and explicit operational controls. The mission runner selects useful work; Stable Hub selects eligible workers for admitted work. Whether to implement a separate agent Temporal workflow remains an integration decision after checking existing runtime capabilities; do not reuse the Hub session task queue as a mission scheduler.

### Consolidation sequence

| Patch | Scope |
| --- | --- |
| LRA01 | Source/documentation audit and reconciliation (this record) |
| LRA02 | Extract only reusable mission, job, evaluation and proposal contracts |
| LRA03 | Integrate checkpoint, command and restart mechanisms |
| LRA04 | Bind production requester and exact request reconciliation |
| LRA05 | Close the continuous loop; enforce controls, task validation and bounded spending |
| LRA06 | Reuse existing consensus and integrate a read-only codebase investigation workload |
| LRA07 | Supervision and Task Manager projection |
| LRA08 | Isolated fault tests and explicitly funded Testnet endurance qualification |
| LRA09 | Separately authorized bounded Mainnet qualification and release applicability review |

No new production subsystem is justified merely by a patch label. See [evaluation](agent-rag-evaluation.md) for proposed evidence and [release acceptance](release-acceptance-0.1.0.md) for the existing release policy.

## LRA02D–J — Read-only Bastion admission boundary

The initial institutional Engineering Agent must obtain all external intelligence through the Ring 0 Bastion before any knowledge or work-queue admission. `main_computer/ai/rag/agent_bastion.py` is an isolated reusable component, not a running agent, public endpoint, scheduler or payment authority. It is not mounted into the historical smoke runner. The latter remains a diagnostic-only path.

The trusted caller supplies an operator-reviewed public snapshot, its SHA-256 revision identity, an explicit path-to-byte-hash manifest and a separate private state directory. `prepare` validates the source and operation; `prepare_dispatch` records the host-assigned request-to-packet binding before returning the bounded public payload. The caller must also persist the exact financial request and reconcile it with `PublicRequests` before accepting the corresponding result. A Bastion dispatch intent does not establish a paid Hub admission, execution or settlement.

`admit` requires a matching persisted dispatch intent, quarantines the response before parsing, refuses conflicting replays, and atomically inserts only host-reconstructed verified source facts. The same request and response can safely be replayed after interruption. `verified` returns facts only for the exact current packet. Changes to approved source bytes, revision, or manifest cannot silently inherit previous facts. A successful receipt does not indicate completeness. The external Worker cannot set objectives, create executable follow-up work, authorize spending, or alter a verifier through this contract.

Initial release scope excludes candidate code execution and free-form semantic claim promotion. All later mission dispatch and result-to-knowledge paths must use this boundary; do not mount the diagnostic digest evaluator as an alternate route. Mission fencing, durable financial reconciliation, transport byte limits, quota/retention policy, approved snapshot publication provenance and deployment ACLs remain integration obligations. The component assumes a trusted local host, read-only approved snapshot and private state directories; it is not a sandbox against a compromised host. POSIX owner-only mode checks are implemented; Windows ACL and service identity qualification remain pending.

## Provenance

- Source snapshot: `main_computer_test-20260730-145547.zip`
- Evidence status: source-inspected documentation.
- Model-backed verification: not run for documentation generation.
- Authority rule: mounted implementation and focused tests override this guide when they disagree.

## December 16 — BA06D to Engineering Agent integration

The [Hub Lab closeout](byzantine-agent-mcel-lab.md#ba06d1d4--hub-lab-research-closeout-2026-12-16)
qualifies bounded retrospective correction and native checkpoint restoration
using live disposable Hub verification. It adds a recovery capability, not a
new authority to admit knowledge, execute commands or spend credits.

Keep `AgentBastion` as the independent verified-admission boundary. Provisional
inputs and their dependent artifacts belong only to an isolated, bounded
review workspace; a checkpoint does not make them verified knowledge. Existing
review, financial, scope and human approval boundaries remain unchanged.
The first integration workload is the fixed benign LRA documentation review,
with a host-owned deterministic evaluator and no source mutation or external
side effects. The [BA07 handoff](ba07-engineering-agent-handoff.md) establishes
the next acceptance gate and the distinction between laboratory recovery and
production admission. The earlier LRA consolidation table remains historical
planning, not a claim that the integration has shipped.
