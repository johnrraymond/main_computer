# NanoJev inference accountability — research history and current status

Status: 2026-12-21, through NJLV23. Research only; no production security certification.

## Objective and acceptance criteria

Hold a single untrusted inference generator accountable for unfaithful completions. The requester need not hide the prompt or prevent every malicious response before delivery. It must be possible to detect and attribute violations at sufficiently low cost to support challenges and penalties through the Byzantine Scheduler and Byzantine Ledger. A computational discrepancy is evidence of unfaithful execution, not by itself proof of intent.

The generator must not be assumed honest, nor assumed unable to inspect its inputs. Do not require an independent monitor on every request. Preserve the intended completion under the specified inference contract. Compare verification cost against ordinary teacher-forced batched verification, not merely sequential generation or an instrumented worker. Measure preparation, computation, communication, storage and latency separately. A signature attributes a claim; it does not prove the computation.

## Research history

The following is a retrospective of reported experiments, not a fresh reproduction of all historical runs. Cohorts, models and timing environments differ; percentages are not directly interchangeable.

| Stage | Approach and observed result | Disposition |
|---|---|---|
| NJLV01 | Synthetic latent transport and compression cost. | Wire-cost baseline only. |
| NJLV02 | Native Qwen3-0.6B, 28 layers, width 1024; small input perturbations detectable with clean reference. | Signal exists; reference cost unresolved. |
| NJLV03 | Fuzzy latent detection. | Detection is not binding. |
| NJLV04/G | Installed Qwen 35B GGUF investigation; CUDA shim probe succeeded, runtime/model compatibility blocked full experiment. | Returned to 0.6B. |
| NJLV05 | Requester extraction: 2/2 accepted, 24/24 tokens preserved; 7.38 MB; requester 526 ms versus worker 958 ms. | Clean reference still required. |
| NJLV06 | Keyed perturbations plus background noise: 90/90 honest, 360/360 unrelated keys rejected; inconsistent completions rejected with independent reference. | Not a transfer-resistance proof. |
| NJLV07 | Independent projection banks. | Reference dependence remained. |
| NJLV08 | Residual subtraction cancels background but retains reference dependence; explored private Freivalds projections. | Pivot toward checking computation. |
| NJLV09 | Toy transformer trace checking: worker 8.92 s, requester 1.46 s, trace 14.25 MB. | Feasibility only. |
| NJLV10 | Actual Qwen W8A16 contract: 12/12 tokens matched native sample; worker 64.87 s, requester 13.27 s, 66.46 MB. | Quantized contract, not proof of native FP32. |
| NJLV11A | Optimized trace: worker 57.44 s, requester 6.74 s, 55.54 MB; ordinary native generation 1.64 s. | Instrumented comparison insufficient. |
| NJLV11B | Native teacher-forced control: 12/12 exact, sequential 1372 ms versus batched 283 ms; 144 B payload. | Required economic baseline. |
| NJLV12 | Calibrated decoder: 8-bit recovery 46.875% per bit, 0/16 exact fingerprints, 16/16 preserved. | Decoder ineffective. |
| NJLV12A | Joint encoder/decoder training through frozen Qwen; strong recovery possible but checkpoint runs preserved 0/32 completions per mode. | Excessive perturbation. |
| NJLV12B | Learned perturbation median ~45% RMS; 1%, 0.1%, 0.01% caps preserved 16/16 but recovered only 4/16 (four-class chance). | Need preservation-constrained optimization. |
| NJLV12C | Sweep: 1.5% preserved 48/48 matched-history trials; 1% preserved 32/32 autoregressive trials; recovery remained at chance. | Sample-specific boundary, not universal. |
| NJLV13 | 1.5%: clean-reference recovery 48/48, cheap recovery 15/48; autoregressive recovery 4/16. Ordinary variation ~79x class signal. | Background interference identified. |
| NJLV14 | Covariance projection: holdout preservation 63/64, recovery 16/64 (chance). | Nuisance suppression insufficient. |
| NJLV15 | Whole-completion low-bit extraction: lowest bits unstable across numerical schedules; full precision recovery 15/48, preservation 31/48. | Rounding noise dominates low bits. |
| NJLV16 | Guarded quantization buckets stabilized numerical readout; selected holdout recovery 12/48 (chance), preservation 36/48. | Stability not detection. |
| NJLV17 | Train bounded encoder against fixed buckets: recovery 11/48, preservation 33/48, joint 6/48. | No reliable channel. |
| NJLV18 | Direct per-prompt optimization: 0/16 jointly recovered and preserved 64-token completion; 16-token prefix optimized. | Fixed buckets retired; not impossibility proof. |
| NJLV19 | Differential paired runs, 0.5%: 31/32 recovery, 32/32 preservation, 31/32 forged alternate completions accepted; extraction 0.139 ms. | Common-mode transplantation defeats binding. |
| NJLV20 | Two signed participants: single dishonest participant rejected in tested cases, collusion accepted 16/16; requester 0.227 ms. | Off-objective as mandatory verification; do not adopt as watermark solution. |
| NJLV21 | Pair normalization and positional checks: 31/32 preserved, 23/32 honest accepted; original transplantation 0/23, individual substitutions 19–23/23 accepted. | Local consistency does not bind sequence. |
| NJLV22 | Prefix-dependent challenges and terminal check: 8/8 preserved; original recovery 0/8, exploratory corrected 6/8; alternate completions accepted 7/8; 65 exchanges. | Chaining does not bind computation to original prompt. |
| NJLV23 | Synthetic chain forgery and committed random cell audit; local real-weight run completed, 8 unit tests passed. | Current research direction; security/economics open. |

## Why the latent approach was suspended

A watermark may survive inference without establishing that the intended computation occurred. For paired states, adding the same offset to both preserves their difference. Normalization checks can reject that particular attack but do not prevent rearrangement or replacement of valid states. Prefix challenges can bind a reported history while the generator executes a different prompt. NJLV23 additionally demonstrates a synthetic construction of head-selected states with a near-perfect directional score. None of this proves every possible latent watermark impossible; it defeats the tested constructions. Resume latent research only with a materially new binding argument.

## Current direction

NJLV23 commits intermediate states and K/V, samples position-layer cells after commitment, recomputes selected cells, and checks every output token against the committed final state using a private Freivalds head key. This is probabilistic computation auditing, not a watermark or complete proof. See [NJLV23_CELL_AUDIT.md](NJLV23_CELL_AUDIT.md) for the local run, assumptions and next acceptance gates.

NJLV24 should measure the minimum demonstrated number of inconsistent cells needed to force a different completion. In particular, attempt a final-layer targeted edit and propagation of a forged state through otherwise correctly executed downstream cells. Count actual inconsistent cells with an exhaustive reference checker, then compare random audit detection to the exact hypergeometric prediction. An observed attack supplies an upper bound on the minimum corruption cost, not a lower bound. A failed attack is not a security proof.

Do not claim production readiness until attribution, durable commitment, challenge ordering, numerical portability, private-key lifecycle, economic deterrence and the teacher-forced cost comparison are established.
