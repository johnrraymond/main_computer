# NJHE10I — Frozen-weight rewriting and progressive fusion

Research campaign; no production admission. Prerequisites: the NJHE09E source and previously applied NJHE10 and NJHE10H patches, existing NanoJev Python environment and cached pinned Qwen3-0.6B. The existing NJHE10 OpenFHE image is reused for actual encrypted evaluation. No full-model export or additional quantization.

## Objective and evidence boundary

NJHE10H reported 82.03% independent swap-corrected decision accuracy from a layer-26 weighted pooled supervised probe, versus 57.03% for its matched randomized model. Its embedding-only translated candidates did not qualify. These are results on the four-family arithmetic decision deck, not general language or closed-loop game accuracy. NJHE10I seeks to preserve the useful intermediate computations by progressively rewriting the path to the readout rather than fitting the decision directly from an embedding alone.

The six target readout contracts (layer, pooling, PCA rank) are fixed in advance from NJHE10H: (2, contrast, 128), (10, contrast, 255), (15, mean, 128), (18, contrast, 64), (26, weighted, 128), (27, contrast, 255). Each probe is independently refitted on new probe seeds. Requested rank is capped at available calibration rank. A fresh architecture-matched randomized Qwen control is fitted using the same readout contract. A single randomized checkpoint is a diagnostic control, not a statistical population of random networks.

## Mathematical territory sampled

The fixed-grid default combines two bases (stratified frozen-weight spectral basis and activation covariance basis fitted on probe rows), four latent widths (16, 32, 64, 128), two token-bin resolutions (8, 16), and two causal mixing kernels (prefix and recent). Each combination evaluates six target depths, direct teacher-fit control and seven stage-rewrite paths per kernel. The default makes up to 1,440 initial scoring records, plus up to 24 nonlinear correction attempts; chain failures may reduce that count and are reported. Actual independent parameter and circuit counts, not configuration names, are recorded.

Direct rewrite: project frozen value and output matrices through the chosen subspace, expanding grouped-query value heads in native order. Replace Q/K-dependent attention and rotary dynamics with a fixed causal bin mixing matrix C. At offline calibration means, linearize RMSNorm and the gated SiLU MLP using the derivative of SiLU and the actual gate/up/down weights. The post-attention normalization reference is captured with a forward pre-hook. The projected residual block is represented as

    Z' = Z A + C Z B + b

with direct A = I + M and B = V_O (I + M), where M is the projected MLP derivative and V_O is the projected value/output derivative. The direct path fits an intercept only. The hybrid path fits local residual corrections to the direct operator, and the rollout path fits on the student's accumulated state. Grouped maps reconstruct teacher checkpoints at strides 2, 4 or 8, with teacher-forced or rollout calibration. These grouped maps are fitted from intermediate activations, not direct weight identities. All chains stop at the preregistered target depths.

A scalar readout fitted to the actual teacher checkpoint is propagated backward through the chain by the exact adjoint:

    w_prev = w A^T + C^T w B^T
    b_prev = b_readout + sum(w * b_block)

The fused circuit is one affine score over the public fixed token embedding projection. Compare exact chain execution and fused evaluation before screening. This algebraic fusion does not expand linear expressivity; improvements over a direct affine control, if any, arise from structural priors and intermediate calibration. Selected high-scoring screen candidates also receive separately fitted two- or four-term quadratic corrections, compiled and charged as genuine nonlinear ciphertext operations. These corrections are not a full rewrite of the original attention/MLP nonlinearities.

## Experimental contract

- Seeds 62028700–62028706: two for probe fitting, two for block reconstruction/distillation, one for screening and two for independent confirmation. Basis calibration is probe-only. RMSNorm reference and residual fitting are distillation-only. Confirmation scores are not used for selection. Default 16 mirrored cases per family per seed.
- Absolute swap-corrected accuracy, raw single-input accuracy, strict two-order accuracy, paired teacher agreement, per-family results and per-seed confirmation are distinct. The swap correction evaluates both question orders and therefore needs two encrypted invocations; the measured component-median sum is doubled explicitly, not labeled as measured wall-clock pair latency.
- Provisional gate: at least 70% swap-corrected accuracy, at most 10 percentage points below the corresponding teacher, at least 80% paired teacher agreement and at least five percentage points teacher advantage over its matched random control. Both confirmation seeds must independently pass. Gate parameters are diagnostic, not production admission. The direct gold fit and direct teacher fit on identical inputs are independent comparison controls; gains over them are reported, not assumed. Diagnostic finalists are still confirmed if no screen candidate qualifies, but cannot enter HE.
- Candidates are compared by actual packed schedule, score quality and exact artifact hash within their input encoding/target contract. Preserve best accuracy, low-cost frontier representative and diverse target/mode finalists. Only confirmed candidates reach the existing OpenFHE 128-bit-classical kernel. Numerical agreement does not establish game intelligence.
- Final artifacts contain compact float64 scorer coefficients and public projection basis; no model export or new quantization. The pretrained checkpoint retains its existing load precision. The report separately counts public projection coefficients; the original embedding table is reused. `rewrite.encode_tokens` documents and executes the fixed requester encoding. Tokenization, embedding lookup, public projection, packing, setup and transport are not included in reported HE component timings. No contextual backbone executes at inference.

## Execution

From the repository root:

```powershell
python -u nanojev/docker/njhe10i/host.py
```

Optional `--fixture` exercises deterministic synthetic data and never makes a pretrained or HE claim. `--clear-only` runs the live clear campaign without Docker. `--ranks 16 32 64 --bins 8` restricts the grid for diagnostic runs. `--cases`, `--batch`, `--threads`, `--device` and `--he-timeout` are explicit. Reports under `runtime/reports/nanojev-he/NJHE10I/run-*/report.json`; frozen shortlist, deck and compact selected artifacts in the same directory. `report.json` is updated as the grid advances.

## Remaining unexplored space

Actual content-dependent Q/K attention approximation, per-head and per-layer subspaces, higher-order local Taylor/polynomial blocks and nonlinear inter-block fusion, native model answer generation, alternate ciphertext layouts, stronger varied prompt/game distributions and closed-loop Space Captain evaluation. This campaign measures one specific progressive rewriting territory rather than claiming to have translated the entire general-purpose model.
