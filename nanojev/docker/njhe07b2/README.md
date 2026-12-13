# NJHE07B2 — Decision dependency graph

## Scope

NJHE07B2 consumes the passed NJHE07B1 decision contract, not the original 90-readout research sampler. It binds the contract to its receipt hash and the retained NJHE03 model topology to its differential receipt. The historical-reference path remains historical; actual-play receipts must match current decision-source hashes. No new inference, model loading, encryption, bootstrapping or gameplay modification occurs in the default runner.

The graph compiler (`decision_graph.py`) validates the retained Qwen IR's layer dependencies and generates an executable token-range DAG. For each exact input identity within a comparison:

- Execute blocks 0–13 once, regardless of required signed/neutral arms.
- Branch only the final token after block 13. Earlier causal tokens remain invariant. Preserve original token positions, Q/K normalization, RoPE, grouped-query attention, residual and MLP operations.
- Compute shared earlier-token K/V once per remaining block. At the final block, earlier tokens need K/V and their input normalization only, not their Q projection, attention outputs, post-attention MLP or final norm.
- Omit the first-token query and softmax: its causal context is exactly its value. A one-token prompt needs no Q/K at all.
- Normalize only final-token outputs and request only the two selected vocabulary rows. The projection callback is a required backend operation; it is not a full vocabulary computation. Reuse the NJHE06A selected-head arithmetic when lowering to Cerium.
- Reverse-walk from terminals to discard unreferenced nodes. The interpreter releases logical intermediate references on last use. It does not claim physical GPU memory reclamation or resident ciphertext caching.

All five W values, orderings, required arms, and the previous decision contract remain intact. Sharing is within the same exact input group only; no assumption about common prefixes of different prompts, repeated rounds, ciphertexts, contexts or cryptographic keys. A template may be reused for shape without sharing values.

## Run

From `main_computer/nanojev`:

```powershell
docker\njhe07b2\run.ps1 -Python $py
```

By default uses the newest passing NJHE07B1 scope report and retained NJHE03 compiler receipt. Use `-ScopeReport <path>` or `-Plan <path>` for exact receipt selection. Zero-work contracts require no model plan. Missing sequence token counts block instead of guessing. Outputs: `runtime/reports/nanojev-he/NJHE07B2/run-*/report.json` and `decision-graph.json`. The latter contains reusable graph templates, exact input hashes, readout mappings, and logical work counts. Prompt content and model weights are not copied into it.

## Local verification

The retained historical NJHE06A receipts produce 120 required readouts in 60 exact input groups, across 12 sequence lengths (399–862). The compiler compares against independent full passes for the SAME 120 retained arms, not the already removed 60 research arms.

| Logical computation | Independent | Shared |
|---|---:|---:|
| Query projection token rows | 2,252,656 | 1,085,382 |
| Key/value projection token rows (each) | 2,252,656 | 1,127,168 |
| Gate/up/down projection token rows (each) | 2,252,656 | 1,087,002 |
| Causal score pairs per query head | 797,250,048 | 384,991,806 |
| Output projection token rows | 80,452 | 120 |

240 selected logits, no full-vocabulary output. These are deterministic graph work counts, not HE operation counts, memory estimates or measured speedups. The 80,452 output projection token rows correspond to projecting all tokens in the independent native model; the 120 rows are selected two-logit projections only. The historical head remains the only qualified encrypted terminal projection.

87 focused tests passed (NJHE07B, NJHE07B1 and NJHE07B2), including 20 exact small-model intervention/sequence differential cases, fixed polynomial differential, static depth adapter, provenance and input-group checks. No real-weight full backbone or encrypted DAG was executed. Historical real-input graph construction is not native numerical parity at real prompt lengths.

## Modulus-chain boundary

The graph interpreter consumes the existing IR arithmetic interface. `audit_fixed_lowering` accepts an explicit fixed arithmetic/level adapter and two-output projection; it uses NJHE07B's existing level ledger and rejects a mismatched sequence length. The test proves this wiring on a small fixed historical arithmetic lowering. No legacy adapter is selected by the operational runner. A longer chain does not by itself make invalid polynomial domains or unqualified encrypted operations correct. The retained NJHE03 topology has four-token polynomial ranges; they are NOT copied or extrapolated to the long-prompt graph. The real SC26A modulus chain and requester specification therefore remain null.

Next: fix the corrected long-context nonlinear arithmetic and packing for the emitted dependency graph, validate only those required outputs, then perform deterministic level accounting using that fixed adapter. No new bootstrap bakeoff until that boundary is satisfied. Preserve earlier reports and do not change gameplay calibration or admit production code from this graph-only pass.
