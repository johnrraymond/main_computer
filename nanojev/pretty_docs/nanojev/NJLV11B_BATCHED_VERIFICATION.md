# NJLV11B — batched verification economic gate (research only)

## Objective

Reduce requester cost, including verification preparation and wire transfer, below local generation. The user-provided actual NJLV11A report measured 1.638 s native greedy generation, 6.744 s requester checking, and 55.54 MB uncompressed communication. The previous source bindings are pinned to that report. This patch creates a new tool; no prior verifier or runtime is modified.

## Two distinct solutions to measure

A verifier receives the claimed completion before checking it. It can evaluate causal positions layer-by-layer in parallel instead of regenerating them sequentially.

1. **Native teacher-forced control:** token-only communication; full local Qwen FP32 forward over prompt + proposed completion except its last token, checking the full-vocabulary argmax at each predicted position. The control compares against ordinary sequential native KV-cache generation with no copying of a dense logit history. No private projection proof, and no physical execution claim. Because floating-point batched and sequential evaluation can differ near ties, the test reports mismatch and fails closed. The control is explicitly a local full-model recomputation, not reduced arithmetic. It establishes the most important economic baseline. For deterministic greedy generation only; not a stochastic sampling proof.
2. **Exact W8A16 batched verifier:** all fixed linear output frames not directly recomputed are checked with fresh private bounded integer projections. Causal attention is recomputed exactly, all nonlinearities and full vocabulary head are evaluated. Several trace/compute trade-offs are exposed; there is no hidden switch to full replay. The token-only mode is an explicit full W8A16 replay control, not an algebraic proof.

## Windows commands (CPU, no compiler or CUDA changes)

From NanoJev, first run the fast native-only comparison:

    python -u -m tools.nanojev_qwen_batched_verification --engine native-control --device cpu --max-new-tokens 12 --include-text

Then run the exact hybrid experiment, with native baseline and native teacher-forced control also captured:

    python -u -m tools.nanojev_qwen_batched_verification --engine native --device cpu --mode thin-down --kernel fp64 --max-new-tokens 12 --include-text

Optionally add `--codec shuffle-zstd` if the zstandard Python package is installed for the exact compressed bytes measured on the backend. The default no-codec path reports actual raw bytes. Optional `--compare-njlv11a` reruns the older projected verifier on the same model and prompt. The older worker is still slow when using portable FP64, but it does not determine the new requester performance. Native kernel is optional, exactly as in NJLV11A, and is used for worker generation only.

Run `--mode direct-attention direct-attention-head hybrid-attention-head thin-down-o thin-down token-only` to explore all modes, or use the 48-output-token budget for scaling. It runs the worker for each selected mode, so the full bake-off is longer. All modes are required to match the first computed token sequence. The test prints a report path immediately under runtime/reports/nanojev-latent/NJLV11B/.

## Mathematical contract

One prime p = 68719476767 = 2^36+31, validated by deterministic trial division at startup, exceeds twice the maximum signed W8A16 accumulator magnitude for the supported fixed matrix dimensions. Every relation enforces this range separately before checking. Four independent uniformly sampled projection banks over this field give p^-4 (more than 144 bits) for a fixed nonzero residual, conditional on the committed trace being fixed before private challenges, their ideal independence, no exposure/reuse, trusted model and canonical exact arithmetic. Split field coefficients into 18-bit limbs; the binary64 partial sums used by BLAS fit the exact integer mantissa range. Modular reduction uses 2^36 = -31 in this field, with bounded signed integer intermediates. Independent tests compare exact Python integer field calculations including wide vectors.

Layer-major processing parses the entire canonical committed position-major wire; token positions and tags, counts, signs, integer range, EOS and budget are checked. Claimed tokens become the teacher-forced history, not unverified acceptance evidence. Every causal head checks the claimed greedy token. No linear relations are skipped: each is projected or directly recomputed in each mode. If batched nonlinear floating evaluation drifts from the original canonical position-wise computation, the projected modes fail closed when a checked relation differs; independent equivalence fixtures compare attention, quantization, rotary and output token behavior. Native floating-point equivalence is not guaranteed.

## Full geometry backend results

Linux CPU, entirely synthetic weights, Qwen3-0.6B geometry (28 layers, 1024 hidden width, 151936 full vocabulary), 24 prompt tokens. All modes produced the same sequence as the original verifier. Four-bank soundness applies only to modes with projected operations. Direct fractions below are the fraction of fixed matrix MACs recomputed locally; preparation and field operations are separate.

| 12 generated tokens | Requester | Wire (shuffle-Zstd) | Local direct fixed MAC share |
|---|---:|---:|---:|
| NJLV11A same-run control | 3.027 s | 46.99 MB | 0% |
| direct-attention | 1.665 s | 46.99 MB | 0% |
| direct-attention-head | 1.532 s | 40.93 MB | 10.8% |
| hybrid-attention-head | 1.337 s | 23.75 MB | 46.5% |
| thin-down | 1.135 s | 3.32 MB | 82.2% |
| token-only | 1.232 s | 310 B | 100% |

The thin-down path at 100 Mbps adds an estimated 0.265 s pure payload serialization time (1.400 s combined requester + serialization on this backend). This is NOT a comparison to actual native Qwen on the same hardware; the user-provided 1.638 s baseline was from a different machine. At 48 tokens, thin-down measured 1.976 s requester plus 0.522 s estimated 100 Mbps serialization and 6.52 MB wire; token-only measured 2.066 s and 317 bytes. The extra thin-down-o mode measured 2.052 s and 12.98 MB (73.1% direct fixed MACs); lower local recomputation need not be the lowest elapsed cost.

The original independent verification objective and wall-clock cost are distinct. Thin-down keeps algebraic verification of every down projection but directly recomputes much of the model; token-only checks all operations locally and sends only tokens. A native teacher-forced check may be the best economic solution for deterministic greedy output, but no native Qwen weights or PyTorch were available in this backend. Its performance and token agreement must be established on the actual host before qualification. A native comparison and break-even link speed are included in actual reports. Real network/TLS, worker-side economics, production authentication and concurrency are not measured.

No patch file changes a production endpoint or deploys an automated worker.
