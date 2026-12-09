# NJHE05A — Qwen first-operation optimization bakeoff

Requires the applied NJHE05 comparison patch and accepted NJHE03 plan and NJHE04I Cerium GPU report. Run from `nanojev`: `docker\njhe05a\run.ps1`. Uses the existing CUDA 13.0.3 image and qualified checkout, read-only, without rebuilding them. Host and container need the same dependencies as NJHE05. No production changes.

## Experimental scope

The first RMSNorm and complete 2048 x 1024 Q projection from the pinned Qwen3-0.6B checkpoint. Both real weight digests are checked against the accepted plan. All four tokens of the same prompt are measured, with offset 0 default and offset 1 available for confirmation. Native FP32 references and matched synchronized wall times plus CUDA-event times are freshly generated on the host GPU. The full native forward is also measured as context, not a denominator for node results. The query input is the independently computed native normalization output; this is an isolated operation benchmark, not a continuous encrypted normalization-to-query chain. The only decryption is requester-side at each independent case's terminal boundary. No intermediate plaintext fallback.

| Case | Change |
| --- | --- |
| norm_control | Original per-token degree-31 circuit and packing, terminal accuracy now tested |
| norm_cache | Same circuit; reuse identical symbolic refreshes within the stage |
| norm_degree | Refresh reuse plus choose lowest odd Chebyshev degree with <=0.1% sampled relative rsqrt error across each accepted public interval |
| norm_common | Same optimization but shared public interval and common polynomial for all tokens, still four ciphertexts |
| norm_packed | Same common polynomial, pack four tokens in independent SIMD lanes of one ciphertext |
| q_control | Original padded BSGS projection, four ciphertexts |
| q_packed | Original padded BSGS projection, one ciphertext with four tokens |
| q_periodic | Two square 1024-row BSGS tiles, periodically repeated input and diagonals, one packed input, two ciphertext outputs |
| q_chunked | Same periodic tiles, bounded groups of diagonals per compile stage, sum encrypted partials across stages |

The periodic layout is inspired by Cerium's periodic plaintext/BSGS technique. Explicit compressed-plaintext DSL encoding is **not enabled or certified** in this patch; it measures periodic packing and bounded graph size, not the published upstream optimized Llama kernel. If these cases succeed, explicit compression and continuous normalization→projection integration are subsequent experiments. No assumption that the original calibrated polynomial intervals are valid for arbitrary prompts. The polynomial choice is public, independent of the benchmark input; the terminal output is checked against exact native values. Sampled range error is not a rigorous bound. The stricter node acceptance threshold is relative L2 <=1%, cosine >=0.999; the original NJHE05 threshold is also reported.

## Outputs and controls

Reports: `runtime/reports/nanojev-he/NJHE05A/bakeoff-*/report.json`, with per-case `trial.json` and `run.log`. Compare matched node worker wall, staged load and client crypto separately. Ratios only admitted after complete node scope, correct plan, no intermediate decryption, accepted differential, and successful container exit. Historical normalization (507.742s, 128 bootstraps) is explicitly labeled unaccepted numerically. A failed control does not create a fictitious control denominator. The storage percentages refer to peak staged artifacts relative to checkpoint, not a full compiled model. GPU memory figures are device-wide sampled readings; native reading is after the host workload, not allocator peak. No full-model percentages are inferred.

`docker\njhe05a\run.ps1 -Cases norm_packed,q_chunked` selects a smaller run; `-Offset 1` uses the second prompt; `-Chunk 64` reduces compile graph size for chunked query if register allocation fails. Default chunk 128. Default stage limit 1800s, trial limit 7200s, host/container disk reserve 12GiB, memory 18g, build threads 2. Each case runs in its own disposable volume. Cases continue after compiler/accuracy failures; disk reserve or cleanup warning stops remaining cases. Only scratch fixtures and this run's disposable resources are removed; no existing volumes or images are pruned. Native stage requires local pinned checkpoint or existing NJHE03 cache (no network).

Local validation: `python -m pytest -q nanojev/tests/test_nanojev_he05a_bakeoff.py` from the main_computer root. These tests verify full-size matrix mathematics and report admission; actual CUDA, Cerium compilation, runtime ABI and numerical accuracy require live acceptance. Research only; no cryptographic security audit or independent process trust boundary.
