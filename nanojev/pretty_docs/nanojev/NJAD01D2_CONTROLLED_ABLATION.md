# NJAD01D2 — Controlled Qwen4 ablation

## Research status — 2026-12-16

**FAILED_OBJECTIVE — SUSPENDED.** See the [NJAD01 research closeout](NJAD01_RESEARCH_CLOSEOUT.md) for the final disposition and evidence. The executed ablation produced strict raw/chat scores of 3/3 + 3/3 for the donor, 2/3 + 2/3 for PLE removal, 2/3 + 0/3 for expert pruning, and 0/3 + 0/3 for the combined baseline. The runner reported `ABLATION_MEASURED EXPERT_PRUNING_ALONE_FAILS`. PLE removal met the narrow coherence gate but lost two probes; expert pruning failed the chat gate, and both together failed all probes. This is conditional evidence on the tested configuration, not proof that all pruning or PLE compression is impossible. Historical instructions below are preserved for reproducibility, not an active research plan.

Requires NJAD01D and NJAD01D1. Run from repository root:

```powershell
$artifact = 'runtime\reports\nanojev-ad\NJAD01D\run-20261216T223956849220Z\qwen4-baseline-7gb.gguf'
python -u nanojev/docker/njad01a/ablation.py --artifact "$artifact"
```

Four arms, using the same installed direct llama-server executable, context, seed and GPU layer request:

1. Original primary donor (no export, no auxiliary multimodal blob).
2. PLE removal only, all original routed experts in original order.
3. Expert pruning only, original PLE tensors and metadata. Uses the same retained expert IDs as NJAD01D.
4. Existing 7 GB combined ablation (no export).

Default short smoke: three raw completion probes (8 tokens each) and three chat probes (64 tokens each, request thinking disabled). Record literal outputs, timings, errors, and logs. Gates require at least two correct out of three completed probes in each applicable channel. Raw failure of the donor stops the experiment before allocating temporary weights; donor chat failure leaves only raw generation qualified for attribution. API errors are not scored as incorrect answers. Chat thinking control depends on runtime support. These narrow probes are not a measure of general intelligence or proof of intrinsic architectural necessity.

For additional qualification on arms that pass both coherence gates, add `--engineering --num-predict 512` (the original two-case unconstrained battery; may truncate). For full byte comparison against the source add `--full-payload-verify`; default checks exact headers/size and samples beginning/middle/end bytes of each retained expert segment or untouched tensor. No second full-file hash pass is required. The exporter streams native quantized slices without requantizing. Model copies are not registered with Ollama. GPU placement depends on runtime and available memory; `--gpu-layers` can override the default 99.

Each temporary GGUF is removed after its inference process exits, including ordinary failure or Ctrl+C. A hard process kill may leave files in the fresh run directory; inspect before removing them. Original donor and existing 7 GB artifact are never deleted or overwritten. Need free disk for the largest single temporary arm (~22 GB, plus 128 MiB preflight margin), not both arms simultaneously. Existing model remains on disk.

Reports: `runtime/reports/nanojev-ad/NJAD01D2/run-*/report.json` plus per-arm server logs. No production changes or 99% certification. Attribution is conditional on donor control, runtime support, and probe validity; an export/loader defect cannot be ruled out by sampled byte validation alone. If a model cannot load, the comparison is incomplete rather than a scored failure. The ablations are controls, not new trained distillations.
