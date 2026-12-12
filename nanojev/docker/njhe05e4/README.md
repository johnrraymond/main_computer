# NJHE05E4 — speed-first attention bakeoff

This is an isolated research harness; it does not change NanoJev production inference. It uses the qualified Cerium image and the pinned Qwen checkpoint, the previously accepted packed 16-head, four-token attention layout and the 2048/2048 virtual-register configuration. It does not certify an entire block, full backbone, or cryptographic security.

## Run

From `main_computer/nanojev`, after installing the repo-relative ZIP with `new_patch.py` from the main repository root:

```powershell
docker\njhe05e4\run.ps1
```

The latest NJHE05E3 report is selected automatically. `-PriorReport <path>` can select an exact earlier successful E3 report. The original E1/E2/E3 reports and their per-trial files must remain present. `-AllCandidates` additionally runs the degree-seven candidate even if one of the cheaper candidates passes the speed gate. The default uses both fixtures for the first two candidates, stopping a candidate after the first failed fixture, and runs the third only if neither of the cheaper candidates meets the speed gate. Two independent confirmation trials are required for the winner. Reports are under `runtime/reports/nanojev-he/NJHE05E4`.

## Mathematical reduction

For a positive row vector p, normalizing it by any positive scalar has no effect on its final exactly normalized distribution after repeated squaring. Hence intermediate reciprocals need only control row magnitude; precision is concentrated in the final normalization. For an interval [a,b], let t=(2d-a-b)/(b-a). The polynomial reciprocal R_d of degree d is constructed from

    1 - x R_d(x) = T_(d+1)(t) / T_(d+1)(-(a+b)/(b-a)).

The numerator vanishes at x=0, and exact polynomial division yields degree d. The Chebyshev residual gives an analytic relative-error bound on the fixed public interval. If the preceding row sum is in [1-e,1+e], the sum of squared nonnegative entries is bounded by [(1-e)^2/4,(1+e)^2]. Policies check these bounds including an extra .002 row-sum margin. This is a plaintext mathematical bound, not an established bound on CKKS noise or negative/complex leakage. No private-data-dependent interval selection, clipping, or decryption is allowed.

* `coarse3`: degree-three initial and first four square reciprocals, degree-five penultimate reciprocal, degree-nine final reciprocal.
* `direct5`: degree-five initial and first five square reciprocals, degree-seven final reciprocal.
* `direct7`: degree-seven initial and square reciprocals.

All use a degree-seven exponential on [-1,1], six squaring rounds, balanced power-basis (Estrin) evaluation with shared powers, fused causal mask and division by public token count, and one shared final probability readiness operation before four context consumers. The final readiness requirement is level >=10; the measured context bootstrap count is reported, not assumed to be zero. The complete circuit retains all 18 named stages, the original three-input initial ciphertext boundary, the V identity check, full-slot probability/context tests and original numerical thresholds.

## Comparisons and gate

Native eager FP32 and optional SDPA time the same *post-head-normalization/RoPE Q/K/V to causal attention context* workload on the RTX 3060, with Q/K/V resident on the GPU, 20 warmup and 50 measured synchronized calls per fixture. CUDA event time and synchronized wall time are reported separately. Raw fixture byte hashes match the native and encrypted runs; native input construction uses the original pinned weights. No comparison to an entire native block is substituted for this measurement.

The four accepted historical E3 Newton 2048/2048 controls (34 bootstraps, median worker time approximately 104.49 s) are re-admitted from their original reports and matching E2/E1 evidence. Historical input hashes were not recorded, so prior comparison is same pinned plan, image, device and deterministic fixture configuration, not independently proven byte equality. No historical ciphertext is reused. New trials run in separate owned disposable work volumes and retain the existing disk, time and memory guards. No production Docker image changes.

Each candidate must pass unchanged 1% relative-L2 and .999 cosine gates, complete all 18 stages with zero intermediate decryptions, preserve the V identity and full-slot checks, and pass the public approximation gate (.001 maximum probability error) on both actual public fixtures. A speed pass also requires fewer than 34 bootstraps in every trial and at least 10% median worker-time reduction on each fixture against the two prior controls. Independent confirmation runs must themselves pass that gain criterion. `PASS_ACCELERATED_ATTENTION` means this gate passed; under 10 seconds and under 10 bootstraps are separately reported aspirational targets. `FRONTIER_SPEED_GAIN` means no reproducible qualifying speed gain. Winner selection prioritizes actual worker time among eligible candidates, not inferred speed from arithmetic counts. The report separates cold host time, worker loading plus execution, and worker execution; reports percentages relative to native attention and historical encrypted control.

Persistent compiled-program and encoded-key reuse across requests is not implemented here. It requires a separately verified compile/manifest/key-context cache contract in the installed backend. The cold measurements include compilation, public encoding, and loading; there is no invented warm-cache measurement. The existing shared bootstrap runtime and refresh cache are preserved. The Python tests establish algebra and admission logic, not live GPU correctness, resource headroom or performance.
