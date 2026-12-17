# NJAD01A — Direct Weight Distillation

## Research status — 2026-12-16

**FAILED_OBJECTIVE — SUSPENDED.** See the [NJAD01 research closeout](NJAD01_RESEARCH_CLOSEOUT.md) for the final disposition and evidence. The restricted pilot exported 64,568,296 bytes (61.58 MiB), with 0% held-out top-1 agreement and 97.06% relative logit RMSE. Exact affine fusion succeeded numerically (maximum absolute discrepancy 1.49e-8), but that did not preserve the restricted reference behavior. The standalone token-ID diagnostic was not a complete Qwen4 model. Historical instructions below are preserved for reproducibility, not an active research plan.

Research-only plaintext smoke test. No Ollama model modification, downloads of model weights, encryption, or production admission. Run from the Main Computer repository root. Reuses `njhe10i/rewrite.py` for the SiLU derivative and exact affine adjoint fusion.

## Run

The Python environment needs NumPy and the upstream `gguf` reader/dequantizer. Install the dependency if absent (`python -m pip install gguf`). No full donor dequantization is performed. The model paths are obtained from `ollama show qwen4:35b-a3b-q4_K_M --modelfile`, including all `FROM` lines. Use repeated `--blob PATH` to override discovery and `--primary INDEX` to override the largest embedding-bearing GGUF heuristic. The inventory reports each blob and does not assume the smaller blob is a draft model. `--verify-sha256` optionally hashes all source bytes and checks digest-named blobs; without it, digests are declared filenames, not recomputed hashes. Source size and modification time are checked at completion.

```powershell
python -u nanojev/docker/njad01a/host.py
```

For inventory alone, add `--inventory-only`. For a deliberately larger restricted experiment use `--rank 64 --calibration 128 --holdout 32 --layers 0 1` (only if those layers exist). Defaults are rank 32, 96 calibration and 24 independent held-out token IDs, first two supported layers, expert 0. `--chunk` controls number of rows dequantized at once; `--max-matrix-mib` bounds the combined decoded selected expert triplet (not total process memory); `--max-artifact-mib` bounds the projected tables (not total process memory). Unknown quantization or tensor layouts fail explicitly with a preserved inventory rather than silently substituting synthetic data. A missing separate output tensor uses the embedding table as a tied head assumption; verify against the checkpoint architecture before interpreting results.

Reports and `affine.npz` are written under `runtime/reports/nanojev-ad/NJAD01A/run-*/`. Use the path printed by the run. To exercise the independent NumPy-only artifact without reading the donor:

```powershell
python nanojev/docker/njad01a/inference.py "<run-directory>/affine.npz" --token 42 --steps 8
```

## Mathematical and evidence contract

Select an orthonormal basis U from calibration-only frozen token embeddings. For each supported dense or explicit MoE gate/up/down tensor triplet, select one expert, evaluate the residual gated MLP at the current reference x0 and project its actual frozen-weight Jacobian. The subgraph is `F(x) = x + down(SiLU(gate x) * up x)`. Its centered reduced row-vector tangent is `z' = z A`, where `A = (U^T J_F(x0) U)^T`. Advance the full-space reference through each selected expert. Fuse the matrices by NJHE10I's exact adjoint and compare staged versus fused outputs. The embedding and output vocabulary tables are projected in row chunks; the artifact contains both tables, the fused matrix and the full head bias. The reference is the *same restricted nonlinear chain* evaluated on held-out token embeddings, not the original Qwen forward pass.

Report held-out logit RMSE, relative RMSE and top-1 agreement against that restricted reference, input-projection error, per-layer hidden-state error, exact fusion error, artifact bytes and standalone token-ID latency. Reference head-batch timing and student single-token timing are not directly comparable. Source-size/artifact-size ratio is a footprint comparison, not equivalent-model compression. `PASS_RESTRICTED_AFFINE_PILOT` means the experiment completed; it does not mean accuracy passed a threshold. The inventory lists all tensors, including those not used.

Not included: attention, recurrent/state-space blocks, routing, other experts, native block norms, final normalization, tokenizer, context, real Qwen generation, and teacher reasoning comparison. The standalone greedy token-ID loop is a diagnostic only. It cannot be substituted for the existing worker model. NJAD01B needs the architecture-specific forward contract and actual teacher activation/logit comparisons to evaluate useful intelligence and speedup. No full-model claims follow from this pilot.

## Tests

```powershell
python -m pytest -q nanojev/docker/njad01a/test_njad01a.py
```

Includes finite-difference tangent comparison, multiple FROM discovery, synthetic expert triplet projection/fusion/standalone output, held-out separation, and real tiny GGUF fixture when the optional package is available.
