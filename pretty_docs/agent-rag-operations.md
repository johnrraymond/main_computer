# Agent and RAG Operations

Start here: [Agent and RAG Overview](agent-rag-overview.md)

This is the quick-scan public operation catalog. Operations describe product-level behavior; individual smoke scripts and helper functions are implementation details.

## Retrieval and evidence

- **Inspect target** — Read a bounded repository, site, game, project, or dataset without mutation.
- **Retrieve evidence** — Find relevant files, symbols, excerpts, logs, records, or media.
- **Route retrieval** — Choose lexical, semantic, graph, web, multimodal, or hybrid retrieval.
- **Expand retrieval** — Broaden evidence with HyDE, step-back, RAPTOR, TreeRAG, or GraphRAG.
- **Grade evidence** — Decide whether evidence is relevant, sufficient, stale, contradictory, or poisoned.
- **Disambiguate evidence** — Resolve competing symbols, repeated literals, duplicate files, or unclear targets.
- **Search external sources** — Retrieve current web evidence when local material is insufficient or stale.
- **Fuse evidence** — Merge local, graph, web, log, and model-derived evidence into one traceable bundle.
- **Compact context** — Reduce large evidence sets while preserving provenance and critical detail.
- **Analyze multimodal evidence** — Ground a result across images, logs, JSON, source, and other media.

## User-facing reasoning

- **Answer question** — Produce a grounded answer without proposing a mutation.
- **Diagnose problem** — Separate verified causes, likely causes, uncertainties, and missing evidence.
- **Plan change** — Select targets, anchors, postconditions, risks, and tests without writing.
- **Clarify request** — Ask for missing scope or intent rather than guessing.
- **Report already satisfied** — Confirm the requested end state already exists and avoid needless edits.

## Change and artifact lifecycle

- **Propose change** — Generate verified full-file end states without touching the live target.
- **Validate proposal** — Check paths, hashes, anchors, preservation rules, scope, and model claims.
- **Promote replacement** — Convert a validated proposal into complete replacement-file content.
- **Build artifact** — Package repository-relative replacement files and explicit operations.
- **Dry-run artifact** — Run `python new_patch.py <artifact.zip> --dry-run` without writing.
- **Apply approved change** — Apply only a current, approved, validated artifact.
- **Verify change** — Confirm postconditions, tests, preservation, and absence of unrelated mutation.

## Agent control

- **Route action** — Decide whether the request needs answering, diagnosis, planning, editing, clarification, or refusal.
- **Plan tool use** — Select safe tools and order their execution.
- **Run tool loop** — Execute bounded plan → tool → observe → verify cycles.
- **Run editor task** — Orchestrate retrieval, grounding, proposal, artifact, dry-run, and optional apply.
- **Run console action** — Convert natural language into validated terminal, computer, or repo-edit actions.
- **Run autonomous task** — Execute a complete operation sequence under an explicit policy.
- **Inspect run** — Return the phase, evidence, calls, repairs, artifacts, and terminal state.
- **Resume run** — Continue an interrupted run without repeating completed writes.
- **Cancel run** — Stop active work while preserving state and audit evidence.

### Continuous mission operations — planned integration

These extend the existing agent-control vocabulary; they do not declare mounted endpoints. The current agent shape supports one job and emits subsequent proposals. Start/inspect/stream/cancel/resume remain the existing operation names. For a continuous mission, selecting the next eligible task, reconciling the current request, applying persisted commands, and validating results are phases of the same run rather than separate agent authorities. `pause_after_current_job`, `add_instruction`, `set_budget` and `approve_next_task` already occur in the reference command schema; the last two are observation-only today. Effective budget changes and task approvals require authorization and durable binding. See [runtime and recovery](agent-runtime-and-recovery.md).

## Byzantine and Ring 3

- **Run consensus decision** — Fan out to untrusted workers and reviewers, then select or reject deterministically.
- **Validate quorum** — Verify membership, role separation, complete visibility, lineage hashes, and configured fault bounds.
- **Reject poisoned evidence** — Detect path escapes, false authority, test weakening, and compromised candidate results.
- **Compact consensus evidence** — Expand, check, verify, fork, and reduce tainted results into a host-verifiable state.
- **Run consensus agent task** — Repeat consensus at action, planning, and edit-generation boundaries.

## Retired Graphify evaluation operations

The repository no longer retains Graphify-specific smoke or A/B harnesses. These operation names describe the retired evaluation surface, not mounted product behavior. The deterministic baseline remains the Website Builder default.

- **Build graph** — Historically extracted a scoped structural graph and source manifest.
- **Query graph** — Historically ranked relevant nodes, files, communities, and relationships.
- **Explain graph result** — Recorded why a node or file was selected.
- **Find graph paths** — Traced relationships between files, symbols, routes, imports, and assets.
- **Hydrate graph evidence** — Resolved graph selections to exact current source and hashes before any editing stage.
- **Invalidate graph** — Rejected or rebuilt stale graphs when source, scope, configuration, or Graphify version changed.

Any future graph retriever must be reintroduced behind the existing grounding, promotion, artifact, and dry-run gates rather than treated as an apply authority.

## Model boundary

- **Call model** — Make a provider-neutral request with recorded metadata.
- **Call structured model** — Request JSON or another schema-constrained response.
- **Stream model** — Emit content, timing, thinking state, and completion metadata incrementally.
- **Repair model output** — Correct malformed or invalid output under a bounded retry budget.
- **Critique model output** — Ask a separate model stage to identify unsupported or unsafe conclusions.
- **Validate trust claims** — Prevent model statements such as "verified" from becoming host authority.
- **Record model call** — Persist provider, prompt hashes, tokens, timing, lineage, and outcome.

## Evaluation and safety

- **Evaluate retrieval** — Compare correctness, evidence quality, context, calls, repairs, tokens, and latency.
- **Evaluate agent** — Compare full workflows, terminal states, artifacts, safety, and catastrophic failures.
- **Run adversarial minefield** — Exercise ambiguity, decoys, contradictions, prompt injection, and poisoned context.
- **Run hallucination probes** — Detect invented files, anchors, tests, claims, or verification.
- **Run provider diagnostics** — Test transport, streaming, timeout, JSON, thinking, and failure behavior.
- **Run contract smokes** — Verify stable boundaries without making smoke scripts the public API.

## Shared operation result

High-level operations should converge on a common envelope containing operation, status, `ok`, request/run identifiers, target scope, evidence, artifacts, warnings, errors, uncertainties, metrics, and an audit record. The exact schema may evolve, but terminal status must remain explicit.

## Bastion operations for the read-only Engineering Agent

Use the trusted `AgentBastion` interface in `main_computer/ai/rag/agent_bastion.py`:

- `prepare(path, kind)` checks explicit approved byte identity, scope and bounds. No Worker-chosen filesystem path may be passed as an instruction.
- `prepare_dispatch(packet, request_id=...)` persists the host-owned disclosure intent and produces the sole authorized public payload for the future requester adapter.
- `admit(packet, request_id=..., raw=...)` captures a bound result into quarantine, then verifies or rejects the complete response. The adapter must obtain the raw result from the corresponding authoritative Hub session, not trust a Worker-supplied receipt or request identity.
- `verified(packet)` projects only typed, host-reconstructed source facts for that exact approved packet. No raw response, executable artifact, arbitrary instructions, or Worker-proposed expenditure is returned.

Only the host may select subsequent tasks. Never append quarantined data to prompts as instructions, feed it to privileged tool selection, or include it in ordinary RAG retrieval. Rejected results have no follow-up or payment authority; marketplace payment remains separately governed. Repeating a bound request with different response bytes is a conflict, not a new valid result. Local storage and the trusted caller are part of Ring 0. No agent endpoint, transport or deployment is activated by these operations alone.

## Provenance

- Source snapshot: `main_computer_test-20260731-105403.zip`
- Evidence status: source-inspected documentation.
- Model-backed verification: not run for documentation generation.
- Authority rule: mounted implementation and focused tests override this guide when they disagree.

## LRA03 — Ring 3 counterexample discovery

The least-trusted ring may search for counterexamples; it never determines their truth. The first host-owned engineering workload is `model_result_counterexample_v1` for the reviewed `main_computer/model_execution_contract.py`. The trusted caller prepares this kind through the existing `AgentBastion.prepare`, dispatches the bound packet and submits returned JSON through `admit`. Workers receive the approved source and a fixed input grammar; they propose only bounded result data. Ring 0 independently computes the expected behavior and calls the reviewed pure validator with host-constructed inputs. Only actual discrepancies are admitted into the existing knowledge store. An empty response or a correct validator outcome proves no defect and grants no follow-up authority. No Worker-selected tests, commands, predicates or source execution are supported. Changed source or installed verifier identity blocks this workload until reviewed.

## LRA03B — Multi-stage requester counterexamples

`requester_recovery_counterexample_v1` is a second, explicitly registered `AgentBastion` workload. Ring 3 proposes only a list of 1–12 event identifiers from the host's finite grammar; at most eight witnesses per response. Ring 0 replays each trace in fresh private temporary state against the reviewed `slh/public_requests.py` implementation, with a synthetic Hub and an independent abstract oracle. The synthetic transport never performs a real purchase or uses production credentials. The event vocabulary covers receipt loss, exact/conflicting replay, restart, budget and enabled-state changes, account changes, readiness and reads. Only a reproduced observable discrepancy may enter the existing knowledge store. This is a lab adapter, not a production requester, settlement validator or an authorization to dispatch such packets externally. Source disclosure still requires the existing explicit approved manifest. The snapshot and installed gateway digest must match; dependencies and deployment identity still require normal release provenance review.

### LRA03C — Explicit local model sampling

Use `python -u -m tools.lra03c_ai_discovery --calls 8` with the installed local Gemma model. Start with `--calls 1` for a transport smoke. The runner creates a private run directory under `runtime/reports/agents/LRA03C/` containing the one-file approved snapshot, separate Bastion quarantine and knowledge databases, and `report.json`. It records dispatch intent before each model call and writes progress atomically. A stopped experiment is evidence of partial execution; restarting the CLI creates a new experiment, not a resumption of the prior run. Keep the state directory operator-owned; local OS ACL enforcement and provider transport resource bounds are deployment responsibilities. No Hub, wallet, paid request, tool execution, or automatic follow-up is permitted by this operation. Only the reviewed source packet is disclosed to the local provider. Do not substitute a remote or cloud-backed model without a separate disclosure review.
