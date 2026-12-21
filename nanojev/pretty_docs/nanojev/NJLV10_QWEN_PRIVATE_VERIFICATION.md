# NJLV10 — Qwen3-0.6B private algebraic verification

Research-only. Actual pinned Qwen weights, full vocabulary head, CPU W8A16
canonical inference. No watermark. No worker-side fingerprint. No duplicate
dense model inference within the verifier. Native FP32 execution is not proven.

## Exact model source and contract

Load the same offline Qwen3-0.6B snapshot and tokenizer qualified by NJLV02A
through the existing native loader. Require the measured source SHA-256,
snapshot revision, model file hashes, tokenizer/template hashes and shape
identity. Validate Qwen3 topology: width 1024, 28 blocks, 16 query heads,
8 KV heads, 128-dimensional heads, 3072 intermediate channels, 151936
vocabulary entries, tied output head, RMSNorm epsilon and RoPE theta.
Fail on a changed model identity or incompatible contract, never substitute
a different model. The fixture is an explicitly selected synthetic GQA test,
not a fallback. No model weights are bundled in the patch.

Derive int8 weights per output row using a canonical symmetric scale and
round-to-nearest-even. Activations use dynamic symmetric int16 rounding per
linear input; the original embedding and layer-normalization weights are
trusted pinned values. Preserve grouped-query causal KV cache, Q/K per-head
RMSNorm, half-split RoPE, attention output projection, SwiGLU feed-forward,
residuals, final normalization, and the complete tied head. The attention
score uses quantized Q/K and per-position K scales; quantize the coefficients
of probabilities times V scales before the value product. Greedy selection
uses deterministic lowest-index tie breaking and EOS or fixed budget stopping.

Nonlinear calculations and dequantization have canonical NumPy CPU binary64
semantics. This is an independently defined quantized Qwen computation,
not guaranteed bit-identical to Hugging Face FP32 Qwen or GGUF Q4 execution.
Compare native generated token sequences only as an offline quality measure,
not as an input to the private verifier. A native/quantized difference is
reported, never silently treated as preserved. Exact equivalence across
different BLAS/CPU numerical environments is not qualified.

## Conditional mathematical guarantee

Commit the complete raw integer accumulator frames and canonical token choices
to the quantized model identity, request nonce, exact prompt IDs and generation
budget. Open the commitment before privately drawing any challenge projections.
The worker returns no private keys or fingerprint. The requester uses pinned
weight matrices to form private projected weights and evaluates the canonical
nonlinear functions directly on the checked integer results. The checker never
calls worker inference.

For fixed integer relation A W = Y, check Y R = A (W R). For dynamic causal
attention, maintain projected K and V cache prefixes after checking the
corresponding linear outputs; check QK scores and weighted V outputs against
those private projections. The verifier independently derives every
quantization scale, Q/K norm, rotary transformation, softmax, SiLU, residual,
layer connection, token choice and stopping decision.

All products have explicit signed integer accumulator range bounds. Use two
distinct primes p1=16,777,213 and p2=16,777,199. The allowed signed integer
range is narrower than their product. A nonzero difference between true and
claimed bounded accumulators must remain nonzero modulo at least one prime.
For a fixed nonzero residual over that field, each independent uniform
projection column accepts with probability 1/p. Therefore k fresh columns in
each field give a conservative upper bound min(p1,p2)^(-k) for any fixed
invalid committed transcript. It is NOT the product of both field bounds:
a difference can vanish in one field. With six columns this is approximately
144 conditional bits. Apply the bound to the first inconsistent relation;
there is no multiplication of confidence by token count or layer count.
Directly evaluated canonical equations can reject deterministically.

Worker integer products and fixed projected weights use integer-valued
binary64 GEMM only with a sum-of-absolute-products bound below 2^53, so
multiplication and addition remain exact under conventional binary64
arithmetic; no reduced-precision kernels permitted. Remaining field
vector products use explicitly bounded chunks to avoid int64 overflow.
This proof is relative to the pinned model, canonical quantized semantics,
range checks, complete fixed trace, independent secret verifier challenge,
and correct implementations. It is neither a posterior probability nor
an empirical attack success rate. Multiple retries require aggregate error
accounting. No physical execution proof or network authentication is provided.

## Experiment and cost

The native reference runs once before quantization only to compare completion
quality. Its cost is reported separately. Quantization setup is separately
reported. For every quantized request report worker wall time, wire bytes,
commitment check, fresh private weight preparation, private verification,
total requester time, matrix MAC counts, first common greedy prefix and
exact native output match if measured. Frame encoding uses int32 only when
all accumulator values fit; otherwise int64. Do not claim network compression
or transport savings. NumPy BLAS is an initial CPU research baseline, not an
optimized inference backend. Sparse/MoE or native floating-point proof is not
implemented. Genuinely economical verification requires considering requester
preparation, exact verifier computation, communication and optimized native
inference, not only the toy worker time.

Run from NanoJev, installed pinned snapshot required:

    python -u -m tools.nanojev_qwen_private_verification --engine native --device cpu --threads 4 --max-prompts 1 --max-new-tokens 12 --banks 6 --block-rows 2048 --include-text

Default prompt asks why the sky appears blue. Custom JSONL is supported.
The default native run is cache-only and fails closed on missing model or
dependency. A fixture-only check is available using --engine fixture.
The flag --skip-native-comparison skips offline quality comparison, not
verification. Native quality or performance failure must be retained.
Progress and JSON report are visible under runtime/reports/nanojev-latent/NJLV10.
No production integration or security qualification is implied.

Tests on the development host are synthetic, including a mock tensor adapter,
grouped-query geometry, full toy head, exact bounded GEMM and modular chunks,
CRT bounds, honest committed causal traces and explicit no-worker-call checker.
No actual Qwen weights are available on that development host.

## NJLV10A — default RoPE configuration compatibility

The first native run verified the exact model and tokenizer identities and
completed its 12-token native baseline, but stopped at QWEN_CONFIG_DRIFT.
Transformers versions expose default rotary parameters in different fields.
Normalize legacy rope_theta and default rope_parameters/rope_scaling
dictionaries without changing model topology or arithmetic semantics.
The raw snapshot remains hash-pinned. Check every observed rotary frequency,
reject conflicting values, non-default scaling, partial rotary, extra
unrecognized rotary parameters, sliding attention and shape drift.
Record resolved representations on success; report field-specific expected
and observed values on failure. Repeat the existing NJLV10 native command.
The new tests cover the no-legacy-field runtime adapter and reject conflicting
or non-default rotary configuration. Native execution remains to be rerun.
