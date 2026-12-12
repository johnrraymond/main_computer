# NJHE05E11C — Intrinsic encrypted computation: bootstrap reduction

E10 qualified two independent four-token requests in one 32K-slot ciphertext using the same key context, 13 bootstraps, and the 2048/2048 register profile. E11A (denser packing) and E11B (stage-major resident scheduling) are deferred to the broader encrypted KV-cache architecture; see `pretty_docs/nanojev/NJHE05E11AB_DEFERRED_ENCRYPTED_KV_CACHE_ARCHITECTURE.md`. Neither is a prerequisite to this experiment.

## Scope and objective

Isolated real Qwen3-0.6B layer-0 post-head-normalization/RoPE Q/K/V → causal attention context. Six squaring rounds, the existing Coarse3 approximation, 32768 slots, four distinct tokens, one request (replicated lanes), the qualified Cerium commit/image/volume, existing key/prime parameters and divisor 8. Use fresh key contexts and fresh ciphertexts in each trial. No full-block or full-model performance claim, no security audit, no production change.

The primary outcome is fewer actual bootstraps with lower measured worker computation time, not fewer calls to `ready`, fewer program loads, or higher throughput from packing. First target <10 bootstraps; stretch target <=5. Both targets remain experimental.

## Level ledger

Record every call to `ready`, `refresh`, `mul`, `scale`, `shift`, `add`, `pmul_raw`, `mod`, `lift`, `unlift`, `raw_rotate`, `stride_sum`, `scaled_stride_sum`, `lane_scale`, `estrin`, and `fast_normalize`: stage, invocation/parent ID, input/output level and nominal scale, requested level where applicable, public scalar/encoding scale where available, and bootstrap counter before/after. Only `refresh` counter increments count as actual bootstraps; nested callers' inclusive deltas are not summed. Distinguish cache-hit refreshes from actual refreshes and reconcile each stage with its compiled-stage bootstrap count and the trial total. No secret values inspected, no extra decryptions, no secret-dependent branch.

## Candidates, in screening order

1. `control` — unchanged Coarse3 mathematical circuit, expected 13 bootstraps. The common ledger also traces the control.
2. `fused_affine` — absorb the public denominator coordinate scale into the existing lifted key-switch reduction. In the original circuit, `d = stride_sum(x,16,4)` and `t = scale(d,2/(hi-lo)) - (lo+hi)/(hi-lo)`. Encode `2/(hi-lo)` at the same dropped-prime scale instead of the lift's encoded unity, perform exactly the same rotations and additions, rescale once, then add the public shift. Evaluate the same normalized-coordinate polynomial. This removes one plaintext-rescale operation per normalization *where the circuit can use the lifted reduction without a compensating refresh*. No change to the polynomial approximation.
3. `fused_pack` — additionally fold score scaling into the already required key-position packing mask. Refuse refresh on unscaled scores or their packing operation. This is a separate candidate because its effects on later refresh placement may differ.
4. `fused_pack_early` — additionally request level 12 at exponential ingress. This is a public metadata-only refresh policy. It may save later branches or may add work; earlier E5 results do not qualify this new combination.
5. `raw_cubic` — absorb only the cubic reciprocal affine coordinate transform into the fixed power-basis coefficients. Unlike the fused denominator method, this changes coefficient magnitudes.
6. `raw` — absorb all reciprocal coordinate transforms into fixed coefficients. This is a numerical-risk candidate: high-degree raw coefficients can amplify errors and cancellation. Admit only on the original terminal checks. Do not treat real-arithmetic equivalence as CKKS accuracy.

All new arithmetic retains the exact Coarse3 approximation in real arithmetic. `raw_policy.json` contains the precomputed public coefficients, checked against the original on dense interval grids. The full-slot symbolic differential and lifted-rescale tests are unit tests, not live cryptographic qualification.

## Run and acceptance

From `nanojev`:

```powershell
 docker\njhe05e11c\run.ps1
```

Uses the existing read-only Cerium qualified image and volume, network-disabled disposable GPU containers, host/container disk reserves, stage/trial time budgets, and Linux-local atomic reports plus stdout telemetry. Fresh native references and exact predecessor E4 evidence are required. Source hashes for the existing qualified arithmetic are checked on host and worker. E10's warm throughput results remain historical context; this intentionally uses the simpler E4 isolated execution harness and does **not** claim warm or resident latency improvements. This isolates intrinsic worker computation, without imposing E8's old square ABI on the changed depth schedules.

Two fresh controls per fixture (four controls); one screening trial per fixture per candidate, then two new independent confirmation trials for the selected candidate. Stop screening early only on a qualifying <10-bootstrap candidate unless `-AllCandidates` is passed. `PASS_BOOTSTRAP_REDUCTION` requires all four selected candidate trials to have fewer than 13 actual bootstraps and worker computation <=90% of the matching fresh control median. Every trial must pass the existing 1% relative L2, 0.999 minimum cosine, all-slot probability/context/carried-V checks, public approximation and terminal-only decryption gates. The final probability refresh must still carry at least level 10 to all four context consumers. Separate flags record achievement of <10 and <=5 bootstraps. No winner is promoted on failure; `FRONTIER_BOOTSTRAP_REDUCTION` preserves the evidence.

Reports: `runtime/reports/nanojev-he/NJHE05E11C/resume-*/report.json`; per-trial reports and logs include the full level ledger, per-stage refresh causes and native comparison. No automatic changes to E10, E11AB or production code. After a live winner, separately integrate into canonical warm/resident and batch-two paths, requalify both packing orders, then incorporate it into the continuous block and backbone. Packing/scheduling work stays deferred.
