# Byzantine RAG and Ring 3

Start here: [Agent and RAG Overview](agent-rag-overview.md)

Status: mounted CLI/reference pathway plus deterministic and live-provider contract harnesses.

## Trust model

Every worker, reviewer, verifier, merge result, and Hub response is untrusted. No individual AI result receives mutation authority.

```text
host-owned prompt, scope, evidence, and constraints
→ untrusted worker fanout
→ separate reviewer fanout with complete worker visibility
→ host validation of records, membership, lineage, and policy
→ deterministic host selection or rejection
→ selected result authorizes only the next phase
```

Consensus is not apply authority.

## High-level operations

- **Run consensus decision** — Collect worker and reviewer candidates, then select or reject deterministically.
- **Validate quorum** — Check configured membership, observed membership, role separation, complete visibility, and hashes.
- **Reject poison** — Reject path traversal, forbidden files, test weakening, shell authority, false verification, and constraint overrides.
- **Compact evidence** — Expand inquiry/check/verify/merge/fork evidence and collapse it into one host-verifiable state.
- **Run consensus agent task** — Repeat consensus independently for action selection, planning, and edit generation.
- **Resume/recover** — Preserve phase lineage and avoid replaying completed mutation steps after interruption.

## Ring 3 poisoning path

`main_computer/rag_code_edit_agent_guidance_smoke.py` models poisoned candidates and validates each one before selection. The host may continue only when a unique policy-valid result survives.

Key implementation names include:

```text
Ring3PoisoningConsensusAgent
ring3_worker_results_for_scenario
validate_ring3_worker_result
select_ring3_consensus_candidate
run_ring3_poisoning_consensus_apply
```

## Evidence expansion and compaction

The evidence-compaction path performs bounded inquiry, check, verify, merge, fork, observation, and host compaction. Verifiers may also be compromised, so their claims are mined for evidence rather than trusted.

Key implementation names include:

```text
Ring3EvidenceCompactionAgent
ring3_inquiry_results_for_scenario
ring3_check_packets
ring3_verify_results_for_check
ring3_merge_results_from_verify
fork_and_observe_ring3_candidate
run_ring3_evidence_compaction_apply
```

## Data god mode

`main_computer/cli.py` exposes the full reference pathway through `main-computer data ... --god-mode`. The CLI applies minimum worker/reviewer counts, can use a Ring 3 Hub worker pool, and reports whether the full Byzantine reference path completed.

Each AI-derived phase collapses before the next phase:

```text
action consensus
→ host action boundary
→ planning consensus
→ host planning boundary
→ editor consensus
→ host editor boundary
→ static preflight
→ sandbox
→ host apply
→ verification
→ commit boundary
```

## Fault-model limit

This is a repository-specific Byzantine reference contract with explicit configured counts and modeled fault bounds. Documentation and reports must not describe it as a universal proof of Byzantine fault tolerance.

## Commands

```powershell
python -m main_computer.rag_code_edit_agent_guidance_smoke --ring3-poisoning-smoke
python -m main_computer.rag_code_edit_agent_guidance_smoke --ring3-evidence-compaction-smoke
main-computer data "inspect this task" --god-mode --agent
```

## Focused tests

```text
tests/test_rag_code_edit_agent_guidance_smoke.py
tests/test_data_god_mode_cli.py
```

These cover poisoning, evidence compaction, worker/reviewer contracts, Ring 3 metadata, CLI option handling, Hub integration, and reference-path reporting.

## LRA02D–I — All-hostile admission rule

Consensus and reviewer validity are not truth or admission authority. The first institutional agent uses a narrow deterministic source-fact predicate in `main_computer/ai/rag/agent_bastion.py`; even every Worker reporting the same fabricated fact cannot make it valid. A hostile population may withhold all useful facts or return selected true facts; neither completeness nor availability is guaranteed. For complex judgments without a suitable independent verification contract, quarantine or abstain. Do not automatically purchase replacement results, relax quorum, or let Workers set their own verification criteria.

The isolated regression suite simulates repeated collusion and injection. This is not a live-network Byzantine fault-tolerance proof. The complete production dispatch, admission, knowledge consumption and financial boundary still requires adversarial integration tests.

## Provenance

- Source snapshot: `main_computer_test-20260730-145547.zip`
- Evidence status: source-inspected documentation.
- Model-backed verification: not run for documentation generation.
- Authority rule: mounted implementation and focused tests override this guide when they disagree.

## LRA02A–C: fail-closed reference boundaries

The live action, planning and editor selector in `rag_code_edit_agent_guidance_smoke.py` must never fall back to invalid or majority-rejected candidates. Each reviewer must return a nonempty rationale and a complete, non-overlapping partition of host-assigned candidate IDs into ranked and rejected lists. The reviewer identity is assigned by the host; conflicting echoed identities or hashes invalidate the record. Duplicate reviewer identities do not vote. The selection threshold is a strict majority of the assigned review records, not of the subset that passes validation. A candidate must pass its host contract and be ranked by that majority. The existing phase-level requirement that all reviewer contracts pass remains stricter than the selector threshold. Empty pools, invalid candidate membership, or insufficient valid reviewers produce an explicit abstention. The action caller must not delegate from the expected fixture endstate when the boundary fails; planning and editor callers must also stop on failed phase contracts.

These are reference-harness safeguards, not proof of reviewer independence, semantic truth, or security against every hostile population. A valid ballot or majority is advisory; it does not admit claims into production knowledge, authorize spending, or grant execution authority. Production engineering findings still require independent evidence verification. Do not expose these reference paths as the institutional agent without subsequent Bastion qualification.

The digest prototype in `agent_shape_smoke.py` scores Worker-supplied structure only. Diagnostic wrappers do not supply evidence; incomplete responses produce review status and no follow-up proposals. Even a structurally complete digest is unverified: its follow-up artifact is explicitly advisory, and `pay_decision` is `needs_review`, not a financial instruction. Marketplace settlement remains independently governed by the Hub.
