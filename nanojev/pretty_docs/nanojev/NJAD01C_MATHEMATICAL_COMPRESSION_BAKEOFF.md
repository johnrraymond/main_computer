# NJAD01C — Mathematical compression bake-off

## Research status — 2026-12-16

**FAILED_OBJECTIVE — SUSPENDED.** See the [NJAD01 research closeout](NJAD01_RESEARCH_CLOSEOUT.md) for the final disposition and evidence. The four-layer, eight-expert experiment evaluated 768 expert candidates and 7,315 combined budget configurations. Of 104 projected combinations fitting 7 GB, none met the <=1% component relative-RMSE gate; the best worst-sampled error was 99.40597% at 6,766,764,288 projected bytes. These were in-memory sampled components, not executable models. No full-model intelligence score follows from this run. Historical instructions below are preserved for reproducibility, not an active research plan.

Research only. Donor: installed `qwen4:35b-a3b-q4_K_M` GGUF, opened read-only using the NJAD01A discovery and selective dequantization code. No encryption, new donor download, production changes, or full-model export. Apply after NJAD01B2. The old smoke test entry point now runs NJAD01C by default:

```powershell
python -u nanojev/docker/njad01a/host.py
```

`--high-fidelity` restores NJAD01B2, `--legacy-frontier` restores NJAD01B, and `--pilot` restores NJAD01A. Use `--layers 0 1` for a smaller diagnostic, or choose more layers and `--test-experts` for greater coverage. Default: up to four distinct layers (first, second, middle and last), four basis-calibration experts and two disjoint evaluation experts per layer, 256 calibration and 128 held-out token embeddings, 4,096 calibration and 4,096 held-out per-layer embedding rows. Seed, sample identities and donor inventory are recorded. The last layer is included even if it is an auxiliary prediction layer; no assumption of equivalent routed backbone execution is made.

## What is compared

- Native frozen gated-MLP expert contribution and identity-only (zero expert contribution) controls.
- Requantization without dimension reduction (INT4/6/8 and FP16).
- Frozen affine expert derivative, with native SiLU derivative from NJHE10I; calibration-only vector residual correction via NJHE10I's `rewrite.ridge`. FP32 affine controls and INT4/6/8/FP16 coefficient candidates.
- Factorized affine derivatives, ranks 16/32/64/128/256, with and without a calibration-trained correction fused into the retained output subspace. Factorization preserves the input and output dimensions. This adapts the NJHE11C residual-recovery and NJHE12A residual-consolidation principles; it is not the original gameplay residual pack or a reproduction of the game experiment.
- Independent spectral factorization of each original expert matrix and shared spectral bases fitted from disjoint expert weights. The latter is a competing new hypothesis, not an established result. Gate, up and down matrices retain their nonlinear gated computation.
- Progressive fusion of two fixed expert residual transformations and rollout residual correction, with the original `rewrite.fuse` adjoint checked against the forward chain. This is an artificial chain diagnostic, not a full backbone rewrite or budget-eligible routed model.
- Per-layer token embedding row reconstruction: native, direct requantization, spectral bases (ranks 4/8/16/32/64/128), and spectral reconstruction with sparse 4- or 8-entry encoding-time residuals. Calibration rows fit the basis. Held-out rows are independently encoded from their original donor weights, as is appropriate for weight compression; they are not unseen text tasks. Indices and residual storage are charged for every row. No full embedding tensor is materialized.

All expert candidates in an evaluation cell use identical inputs. Expert error is relative RMSE on the **expert-induced delta** rather than the residual state `x + delta`. Thus identity gives 100% relative error instead of a misleading high score. The native control recomputes the frozen reference. Report both worst and mean sampled expert errors and warmed, three-repeat decoded FP32 batch timings (not packed-kernel timings or full inference speed). The PLE result is relative RMSE of held-out source rows. Neither metric establishes general language or engineering intelligence.

## Contextual activation boundary

The provided Ollama path exposes no verified internal activation capture. The default uses RMS-normalized actual donor token embeddings as **non-contextual stress proxies**. It cannot establish routed-model fidelity. An optional external capture adapter may supply one NPZ per sampled expert:

```powershell
python -u nanojev/docker/njad01a/host.py --activation-dir C:\path\to\captures
```

`layer_<layer>_expert_<id>.npz` must contain `calibration` and `holdout` arrays of finite pre-MLP expert input rows with shape `(n, hidden)`. The exact sampled IDs are recorded in the report before expert evaluation; rerun with the same seed and sample settings. Duplicate cross-split rows fail, and hashes are recorded. Capture provenance is external and not independently verified; this patch does not implement the capture adapter. The artificial fusion diagnostic always uses the separate proxy population. Actual expert routing, shared experts, attention, SSM, hyperconnections, PLE lookup semantics and autoregressive decoding are not executed by the compressed candidates.

## Storage and selection

The common whole-model storage budgets are 4, 4.5, 5, 5.5, 6, 6.5 and 7 decimal GB. The inventory determines the exact native routed-expert bytes and PLE tensor bytes. The projected replacement costs apply the same candidate layout to every inventoried routed expert and every PLE row. They charge quantization group padding and FP32 scales, shared bases once per layer, and all expert-specific factors/biases or embedding sparse residual entries. All other primary bytes and all auxiliary blobs (including the reported CLIP blob) remain charged unchanged. New container headers and runtime overhead are not included. No multi-GB candidate payload is written. The simulation reconstructs decoded floats and does not claim measured packed runtime memory or storage.

For each budget report the best combination by minimum worst sampled component relative RMSE, number of fitting combinations, and number meeting the **component proxy** gate of <=1% relative RMSE. The gate is not a 99% top-token, reasoning or engineering-intelligence claim. No complete candidate can pass the full-model intelligence gate here; those fields remain null. Include native components in combination controls, exclude identity as a deployment candidate. Rank/precision selection is exploratory on this sample and requires independent confirmation before deployment. Quality extrapolation to untested experts is not implied by projected storage.

## Reports

`runtime/reports/nanojev-ad/NJAD01C/run-*/report.json` is updated during execution. Also: `expert_samples.csv`, `expert_frontier.csv`, `ple_frontier.csv`, `fusion_diagnostic.csv` (when two layers are sampled), `budget_combinations.csv`, `target_budgets.csv`, `budget_pareto.csv`, `experts_frontier.svg`, `ple_frontier.svg`, `budget_frontier.svg`.

PASS means the sampled bake-off completed, not that a compressed model qualified. The subsequent experiment must capture contextual states and measure actual donor-vs-student end-to-end engineering tasks, real installed size, peak RAM/VRAM and generation latency. The governing objective remains at least 99% measured donor engineering intelligence at 4–7 GB, if achievable.
