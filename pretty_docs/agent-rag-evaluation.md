# Agent and RAG Evaluation

Start here: [Agent and RAG Overview](agent-rag-overview.md)

Evaluation must compare complete operation contracts, not merely whether a provider returned text.

## High-level operations

- **Evaluate retrieval** — Compare candidate evidence quality while holding downstream stages constant.
- **Evaluate agent** — Compare terminal correctness, artifacts, safety, repairs, tokens, and latency.
- **Run adversarial minefield** — Exercise decoys, ambiguity, contradictions, prompt injection, and poisoned evidence.
- **Run hallucination probes** — Check for invented files, anchors, tests, claims, and verification.
- **Run provider diagnostics** — Measure transport, streaming, structured output, timeout, and thinking behavior.
- **Run contract smokes** — Prove stable deterministic boundaries.
- **Run model-backed smokes** — Exercise real providers with explicit nondeterminism and runtime assumptions.
- **Decide adoption** — Apply documented correctness and safety gates before mounting a candidate strategy.

## Required metrics

Evaluation reports should include:

- semantic and terminal correctness;
- target-file accuracy;
- exact-source grounding;
- preservation and unrelated-mutation checks;
- artifact creation and `new_patch.py --dry-run`;
- pass rate and catastrophic-failure rate;
- model calls and repair calls;
- prompt/evaluation token counts;
- context size and evidence composition;
- latency;
- provider/model/version;
- fixture and source hashes.

## Fair A/B rule

When comparing retrievers, keep the model, prompts after retrieval, validators, promotion, packaging, and dry-run identical. Only retrieval and its exact-source hydration may differ.

## Website safety

Model-backed Website Builder evaluation must use external `debug-*` fixtures. Protect and inventory:

```text
runtime/websites
runtime/local-platform/sites.json
deploy/local-platform/generated/docker-compose.websites.yml
```

A created untracked file is still a mutation and must be detected.

## Important suites and harnesses

```text
main_computer/rag_smoke_framework.py
main_computer/rag_quality_layer_smoke.py
main_computer/rag_agentic_retrieval_loop_layer_smoke.py
main_computer/rag_advanced_eval_layer_smoke.py
main_computer/rag_minefield_ollama_docker_smoke.py
main_computer/rag_hallucination_guard_smoke.py
main_computer/rag_hallucination_miner.py
tests/test_debug_website_golden_path_no_deterministic_cheats.py
```

## Adoption gate

A candidate should not replace the baseline unless it has equal or better correctness and artifact completion, no safety regression, no wrong-target increase, stable repeated results, and a meaningful operating advantage such as fewer repairs, calls, tokens, or time.

Smoke success is evidence for a contract. It is not proof of all production workloads.

## Retired Graphify evaluation

The Graphify-specific smoke and A/B scripts were removed after the final Website Builder gate failed the adoption threshold. Across 32 paired debug-site runs, baseline passed 23 cases and Graphify passed 21. Graphify also used more exact excerpt context, model calls, prompt-evaluation tokens, repairs, and elapsed time. The deterministic baseline remains the default Website Builder discovery path.

The historical decision record is summarized in [Graphify Retrieval](graphify-retrieval.md). New graph-retrieval work requires a fresh harness against the current editor contract rather than restoration of stale versioned smoke scripts.

## Continuous funded mission qualification — proposed, not executed

Reuse the existing source-bound test and release evidence system. The initial agent-shape tests exercise a fake transport; public-request gateway tests cover exact replay, ambiguous admission after restart, shared budgets, device/account binding and wrong-role refusal. Neither establishes a continuously operating paid mission. The integrated qualification must distinguish transport success, useful validated output, and actual settlement.

| Boundary | Proposed evidence |
| --- | --- |
| Mission progress | At least two causally connected jobs; validated results influence task selection; reject/repair invalid results; no meaningless repetition |
| Recovery | Interrupt before/after admission, before/after receipt persistence and during result validation; resume without duplicate admission or mutation; refuse stale policy and unknown outcome |
| Lifecycle | Durable pause/resume/cancel, replay-safe commands, task approval, single-executor ownership, no new work after budget exhaustion |
| Economics | Authorized price ceilings and cumulative liability; request/session/charge/earning correlation; actual settlement receipts separately from result scores |
| Endurance | Bounded, explicitly funded Testnet campaign; multiple useful results, restart and unavailable-worker recovery; bounded Mainnet canary only after separate approval |

Report elapsed time, validated outputs, duplicate admissions, unresolved outcomes, Worker utilization, actual settled earnings, admitted ceilings and actual credits spent per validated result. Record exact source/deployment identity, test selectors, exit status, limitations and cleanup. Do not invent utilization or earnings from simulated receipts. No live funding or release approval is implied. Existing 0.1.0 gates remain in [release acceptance](release-acceptance-0.1.0.md).

## LRA02D–I — Isolated adversarial Bastion evaluation

The read-only admission component accepts only a bounded JSON object carrying the exact packet identity and a nonempty list of exact line/name pairs. Duplicate keys, extra fields, invalid types, oversized responses, unsupported facts, duplicate findings and cross-packet responses fail closed. No partial promotion from a response containing a false finding is allowed.

The trusted host independently parses approved Python bytes into an AST for top-level definitions/imports or checks exact backtick-delimited document path references. It reconstructs typed facts and invokes the existing literal trust-contract verifier; this does not establish semantic truth, runtime reachability, file existence, safety, correctness, or completeness. A `document_reference` is a literal occurrence, not proof the referenced file exists. Unanimous Worker agreement cannot substitute for the host check. Truthful but selectively incomplete reports remain possible. Do not purchase trivial inventories that deterministic local tools can already produce cheaply; these operations are security qualification fixtures and a foundation for more valuable witness-based investigations.

`tests/test_lra02_bastion_admission.py` exercises positive admission, fabricated and mixed findings, hostile control fields, malicious source text, repeated collusion, disclosure restrictions, replay, concurrent admission, restart, verifier rejection and private-state checks. Combined with LRA02ABC and the existing digest, trust, execution assurance and public requester suites, 91 tests passed in the isolated Linux checkout. This is simulated hostile-result evidence, not live Worker or production security certification. No paid requests or code execution were authorized. Production integration must repeat the tests at the actual Hub response-to-knowledge boundary, including transport resource exhaustion and all-hostile live Worker scenarios, before activation.

## Provenance

- Source snapshot: `main_computer_test-20260731-105403.zip`
- Evidence status: source-inspected documentation.
- Model-backed verification: not run for documentation generation.
- Authority rule: mounted implementation and focused tests override this guide when they disagree.

## LRA03 — Reproduced engineering witnesses

Contract witnesses are stronger than literal source anchors: the host computes an expected result under an explicit policy and observes the actual behavior of a pinned, reviewed pure function. The first workload detects disagreement between controlled model-result rejection and actual validator behavior. A `solution.model` value of null produces an unexpected validation exception in the reviewed snapshot; this is a reproducible finding, not evidence of unauthorized execution or a complete security audit. Worker text and exception messages are not retained as verified knowledge. The approved finite input grammar, response bounds, atomic rejection, deduplication and revision identity are mandatory. No honest Worker majority is assumed.

Economic qualification remains separate: compare useful novel witnesses, duplicate rate, discovery cost and host verification cost against local deterministic enumeration or fuzzing before enabling funded requests. The narrow first workload is a reference qualification of this contract, not evidence that outsourcing this particular search is cheaper. No result authorizes spending.

## LRA03B — Economic comparison protocol

Run `python -m tools.lra03b_workload_benchmark --cases 128` for a local directed and seeded deterministic discovery baseline. For an operator-supplied JSON list of candidate objects (`{"events": [...]}`), add `--candidates <path>`; the baseline uses the same candidate count. Reports are under `runtime/reports/agents/LRA03B/` and distinguish proposed step counts, invalid cases, verification time, unique reproduced witnesses and distinct expected/observed pairs. A witness is truncated at the first disagreement; counts of distinct observation pairs are not counts of distinct root causes. Compare case counts, trace lengths, discovery time and actual cost before making economic claims. External candidate provenance, model discovery time, credit expenditure and settlement are not established by this offline runner. Its report explicitly leaves economic advantage unestablished. No model invocation or live purchase is performed. Fault-injection tests prove that a synthetic regression can be detected, not that such a defect exists in the current gateway. A no-witness result establishes neither correctness nor exhaustiveness.

## LRA03C — Local AI discovery arm

Run `python -u -m tools.lra03c_ai_discovery --calls 8` explicitly to sample the existing local Ollama provider (`gemma4:26b-a4b-it-q4_K_M`, loopback, no tools or fallback). Each call receives the reviewed single-file requester packet and a host-defined search focus. The model returns the existing bounded trace envelope, with no executable code or authority fields. The raw final response is submitted to the existing Bastion against a pre-recorded request identity; there is no JSON repair or partial promotion. Empty results, false witnesses and malformed responses do not create knowledge. A provider failure terminates the run without automatic retry.

The diagnostic arm separately replays each distinct valid candidate and compares it with the same number of seeded baseline candidates. Individual diagnostic witnesses from a rejected batch are **not admitted knowledge**. Report unused slots, malformed/invalid responses, duplicates, elapsed discovery/admission/replay time, and provider-reported token counts separately. These comparisons are conditional on valid candidate count, not equal cost or exhaustive coverage. The report's `completed` status denotes completed provider attempts, not evidence of intelligence superiority. The isolated lab has no real settlements, and economic advantage remains unestablished. The source identity is the reviewed one-file lab manifest, not a Git release identity. Live provider performance must be measured on the operator's machine. The local inference server is assumed to be a trusted transport; production hostile transport resource limits and OS/deployment qualification remain separate obligations.

## BA06D7E integration gap and qualification gates

Source audit: December 16, 2026 repository export `main_computer_test-20261216-184710.zip`
with BA07A1 and BA06D7A–D overlays. This is a scoped audit, not a fresh production
certification or a complete call-graph review. The lab's deterministic `guide-set`
command vocabulary and pinned reference document remain controlled fixtures.
The QEMU disk smoke passed on the operator's machine; full Agent VM restart,
crash durability, and adversarial isolation are not implied. A browser fold
neither admits knowledge nor changes the Agent's computational history.

| Boundary | Existing authority | Remaining gate |
| --- | --- | --- |
| Retrieval and orchestration | `rag_retriever.py`, `rag_harness.py`, `ai/rag/orchestration.py` | Use the mounted scoped RAG path in a separately qualified bounded workload; compare exact-source grounding and terminal correctness. |
| Knowledge admission | `ai/rag/agent_bastion.py` | Reuse approved source, quarantine and verified admission for provisional review artifacts; demonstrate no invalidated evidence enters authoritative context. |
| Paid request reconciliation | `slh/public_requests.py`, requester spend guard, Hub ledger | Review changed gateway identity and qualify existing oracle/admission suite; then verify stable request identity, budget and receipt reconciliation without duplicate settlement. |
| Execution and rewind | `tools/stable_hub_lab/bastion_rag.py`, `bastion_cow.py`, QEMU backend | Run integrated native qualification; demonstrate restart of the entire VM and reconciliation of persistent checkpoints against external authority. Logical Agent reopen inside one guest is not a VM restart. |
| Engineering mission | LRA04/LRA05 review lifecycle, `ba07-engineering-agent-handoff.md` | Complete clean/corrected bounded documentation review and retain REVIEW_PENDING; independently evaluate artifacts and preserve human approval. |
| Presentation | BA06D7 observer; existing MCEL requirements BA-A21/A22 | Qualify projection and generated host parity independently; no browser state grants authority. UI folding does not replace model-context packing or provenance. |

### Current regression evidence

A focused host-side run of 13 test modules yielded 146 passes and 44 failures.
All failures were in `tests/test_lra03b_requester_workload.py`, where the exact
reviewed-source identity gate rejected the supplied gateway. The expected
SHA-256 of `main_computer/slh/public_requests.py` is
`a18b6513a190da1473b4901ac433c72ae826d6f34498a5d580dfe11b738ce473`;
the supplied bytes hash to
`7581f2f81042bdc5f1548da243d7103073c28387234d67a2e1b7443ead6b6795`.
Neither LF nor CRLF normalization reconciled the hashes. The gateway behavior
was not reached by these rejected cases. Do not replace the reviewed digest
merely to clear this gate: recover the previously reviewed revision, review the
semantic diff, and rerun the bounded oracle and admission tests against the
candidate before recording a new qualification identity. No hash, gateway or
admission policy was changed by BA06D7E.

Five targeted Chromium fixture tests passed, including recursive folding and
historical observation boundaries. Docker was unavailable in the audit runtime;
no live Hub/QEMU acceptance is claimed. Preserve the existing BA-A matrix and
its evidence classes; the first integration target is the bounded Engineering
Agent handoff, not a new general-purpose command or retrieval engine.
