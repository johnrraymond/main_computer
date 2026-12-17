# NJAD01B — Targeted compression frontier

## Research status — 2026-12-16

**FAILED_OBJECTIVE — SUSPENDED.** See the [NJAD01 research closeout](NJAD01_RESEARCH_CLOSEOUT.md) for the final disposition and evidence. The full-width affine restricted candidate matched 124/128 held-out top tokens (96.875%) at a projected 4,086,245,376 bytes; full-width projected nonlinear control matched 128/128 at 4,094,642,176 bytes. At rank 1508, pure affine agreement fell to 26.5625%. These were restricted payload projections, not exported full-model weights or engineering-intelligence measurements. The subsequent equivalent-scope inventory showed that the native restricted donor was much smaller than the full-width FP32 candidate. Historical instructions below are preserved for reproducibility, not an active research plan.

NJAD01B extends the existing NJAD01A smoke test. The default command is unchanged:

```powershell
python -u nanojev/docker/njad01a/host.py
```

Use `--pilot` (or explicit `--rank`) for the original single-artifact test. `--inventory-only` remains available. The default target ratios are 6, 8, 12, 16, 24, 32, 48 and 64 against the measured primary GGUF byte count. Override with `--target-ratios 6 16 64`. The donor is read-only; no encryption, downloads, production changes or new dependencies beyond the existing NumPy/GGUF requirements.

## Method

- One common calibration population of 4,096 distinct uniformly sampled token IDs and a disjoint 128-token holdout; override with `--calibration` and `--holdout`. Calibration must exceed hidden width. This is not a representative language or engineering task corpus.
- A nested spectral basis obtained from the frozen embeddings' calibration covariance; identical reference weights, token IDs, and nonlinear full-space restricted teacher for all widths and families.
- The same fixed expert and selected gated MLP residual subgraph as NJAD01A (two layers by default). `--layers` and `--expert` retain their existing meanings. The selected dequantized expert triplets are retained within the aggregate `--max-matrix-mib` budget.
- Three families: pure weight-derived affine tangent/fusion; a calibration-only ridge affine correction consolidated into the fused operator and latent bias; and projected nonlinear gated MLPs retaining SiLU and the elementwise product. The residual here is a small methodological control, not a gameplay residual pack or additional nonlinear neural model. `--residual-ridge` controls ridge regularization.
- Solve each budget for the largest feasible integer latent width, capped at the donor hidden width. Count FP32 embedding and output-head tables, head bias, and each family's latent operator(s) and biases. Distinct ratios that map to an identical family/width share a single evaluation. Full-width controls are always evaluated. A width-capped row is not an exact budget match. A row with no feasible width is explicitly unmeasured.
- Compute full-vocabulary held-out logit agreement and RMSE using streamed original output-head rows and reconstructed hidden states, algebraically equivalent to the projected head. Compare with the exact restricted nonlinear teacher. This avoids writing multi-GB candidate weights. These are exact array payload counts for the specified layouts, not measured serialized/installed artifact sizes. No independently runnable candidate artifacts are exported by NJAD01B. This is not an inference latency benchmark.

## Outputs

`runtime/reports/nanojev-ad/NJAD01B/run-*/` contains:

- `report.json`: donor inventory, planned budget rows, calibration/holdout IDs, actual evaluated width, theoretical restricted payload, target utilization, fidelity metrics, and the measured restricted size/top-1 Pareto frontier.
- `frontier.csv`: all target rows and three full-width controls.
- `frontier_agreement.svg`: measured restricted top-1 agreement versus payload GB (log x-axis).
- `frontier_error.svg`: measured relative logit RMSE versus payload GB (log x-axis).

The original Qwen4 model is not a valid 100% full-model point on these restricted plots; only the exact restricted subgraph is the teacher. Attention, recurrent state, routing, other experts, per-layer embeddings, hyperconnections, normalization, tokenizer, and real autoregressive generation remain outside the tested scope. Full-model intelligence and speedup remain null. A successful measurement status indicates the experiment ran, not that its fidelity passed an intelligence threshold. No adaptive sampling or full-model deployment is implemented here. An actual intelligence–installed-size curve requires complete independently executable model candidates and the engineering qualification battery.

The full sweep is substantially more expensive than NJAD01A; stdout identifies the rank and vocabulary progress. `--target-ratios 16 64 --holdout 32` is a smaller diagnostic, not the default research matrix. The original pilot can still export `affine.npz` with `--pilot`.
