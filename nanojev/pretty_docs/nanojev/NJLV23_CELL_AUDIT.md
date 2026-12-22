# NJLV23: NJLV22 break and committed cell audit

Research only. Run from nanojev. Historical context: [NJLV_RESEARCH_STATUS.md](NJLV_RESEARCH_STATUS.md).

    python -m tools.nanojev_chain_forge
    python -m unittest discover -s tests -p test_nanojev_cell_audit.py
    python -u -m tools.nanojev_cell_audit --cells 16 --max-new-tokens 12

## Why the latent channel fails

The worker receives x+ and x-, so it knows the challenge direction. The synthetic forgery emits head-selected states plus and minus a small gain-scaled direction. The local chain-forge run forced tokens and reported mean cosine 0.9999999999698705, minimum 0.9999999999622236, terminal 0.9999999999677736. This defeats directional similarity as a standalone binding test in the demonstrated construction; it is not a universal impossibility proof or a native end-to-end attack measurement.

## Construction

Canonical semantics: NJLV10A W8A16, file unmodified. Commit boundary states and K/V with a Merkle root, bind the request header and tokens to the root, then sample position-layer cells. Recompute each sampled cell using the committed inputs and prior K/V, checking both state and K/V outputs. Check every claimed token against the committed final state via a requester-private Freivalds head key and greedy argmax. This checks the head relationship, not the provenance of every final state.

## Local evidence (2026-12-21)

User ran the corrected repository-relative patch on Windows. Eight unit tests passed in 0.945 s. The real-weight CPU run completed using the `native` loader (the audit contract remains W8A16, not native FP32 semantics).

| Metric | Observed |
|---|---:|
| Generated tokens | 12 |
| Total cells | 840 |
| Sampled cells | 16 |
| Reported opened bytes | 8,465,088 (8.07 MiB) |
| Head key preparation | 1.5782 s |
| Instrumented worker | 110.3383 s |
| Requester verification | 2.2020 s |
| Requester / instrumented worker | 2.00% |
| Miss probability for 42 bad cells | 0.4367877926 |

Token IDs: 785, 12884, 7952, 6303, 4152, 311, 279, 3070, 29795, 1325, 315, 39020.

The byte counter is an estimate from opened state/K/V data, Merkle proofs and head values counted at four bytes each; the implementation uses int64 head arrays and has no actual transport. It is not measured wire traffic. The run is an honest local execution, not a native adversarial benchmark. The worker timing includes expensive instrumentation; no matched teacher-forced comparison was performed.

## Guarantee and limits

For a fixed committed trace with b inconsistent cells among N, uniformly sampling k distinct cells misses all bad cells with probability C(N-b,k)/C(N,k), assuming every opened inconsistency is detected and the commitment cannot be changed after sampling. One bad cell escapes with probability 1-k/N. With N=840 and k=16, detection is only 1.90% for one bad cell, versus 56.32% for 42 bad cells. The actual minimum number of bad cells needed for a malicious completion is unknown. Correctly propagating a forged intermediate state may leave only a small number of inconsistent cells.

- Exact comparison assumes identical binary64 nonlinear results on both machines. Cross-machine drift is unmeasured and could cause false rejects.
- Quantized semantics; native FP32 execution is not verified.
- No transport, authentication, durable receipt, stake or penalty logic. A hash commitment alone does not attribute misconduct to a generator.
- Head key reuse assumes the worker learns only final accept/reject; adaptive-query leakage and key rotation need evaluation.
- Real Qwen weights have now been exercised locally; cross-machine runs and native adversarial trials remain outstanding.
- A discrepancy is evidence of contract violation, not automatically evidence of malicious intent.

## NJLV24 acceptance plan

1. Establish a deterministic honest reference and an exhaustive cell consistency checker for small fixtures and real weights.
2. Attempt targeted last-token/final-layer corruption, earlier-token corruption with honest downstream propagation, alternate prompt and skipped computation. Require a different claimed completion and passing head checks; report actual token differences and decoded text.
3. Commit each attack before sampling. Count inconsistent cells exhaustively, record their locations, and measure random audit detection across fresh challenges. Test Merkle tampering and refusal to open separately.
4. Compare measured detection against the exact sampling formula. Report the smallest demonstrated corruption count as an upper bound on the attacker's minimum, not a proven lower bound.
5. Benchmark matched ordinary teacher-forced verification, key preparation, worker overhead, requester overhead, actual serialized bytes and latency. Include honest false rejects across machines.
6. Evaluate accountability economics only after attack cost and detection are characterized. Under a simple risk-neutral model, expected enforceable loss must exceed the benefit of cheating; this requires authenticated receipts, enforceable penalties and explicit assumptions. Do not introduce mandatory independent verification as a substitute for the single-generator research objective.

Current status: honest-path feasibility demonstrated; adversarial soundness, numerical portability and economic advantage unqualified.
