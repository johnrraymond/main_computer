# NJAD01D — 7 GB executable native baseline

## Research status — 2026-12-16

**FAILED_OBJECTIVE — SUSPENDED.** See the [NJAD01 research closeout](NJAD01_RESEARCH_CLOSEOUT.md) for the final disposition and evidence. The actual text-only baseline was 6,902,149,024 bytes (5.227x smaller than the primary donor), with 64 of 256 routed experts per layer and PLE removed. NJAD01D1 direct inference loaded the existing file without Ollama registration or an additional weight copy. The candidate scored 0/8 reasoning and 0/8 structured fields, producing repetitive incoherent text. The historical registration-based default below is superseded for research inference by `baseline_in_situ.py`; no registration or further execution is requested while the branch is suspended. Historical instructions below are preserved for reproducibility, not an active research plan.

Objective: build a real, independently loadable text-generation candidate under a hard decimal 7,000,000,000-byte weight-file budget and establish an actual donor-versus-candidate inference baseline. NJAD01C did not identify a high-fidelity affine candidate within budget; this is a deliberately separate native pruning/ablation control, not a claim that affine distillation has succeeded. It is not a replacement for the production model.

## Method

- Discover installed GGUF files using `ollama show <model> --modelfile`; select the largest primary blob and require the observed qwen4exp architecture and expert layout. Keep the original blobs read-only. No additional donor download.
- Preserve hidden width, layer count, native attention, state-space computation, hyper-connections, shared experts, vocabulary and native quantized tensor bytes. Preserve the full tokenizer metadata byte-for-byte.
- Omit the PLE n-gram table and PLE-associated weights/metadata. This is a large ablation, not a lossless embedding compression; it may significantly hurt intelligence. The current upstream qwen4exp implementation permits absent PLE metadata (https://github.com/ggml-org/llama.cpp/blob/master/src/models/qwen4exp.cpp); compatibility with the installed Ollama build is unverified.
- Reduce routed expert count uniformly to the largest multiple of the original active-expert count fitting the exact serialized budget. Choose retained router rows by deterministic greedy angular coverage, then copy matching gate/up/down expert slices and router rows with consistent indices. Router coverage is a heuristic, not measured routing frequency. No weight averaging, affine transformation, or residual training is performed. Eight experts per token remain active for the supplied donor.
- The auxiliary vision blob is excluded: text-only baseline. With the supplied inventory, expect 64 routed experts per layer and roughly 6.9 GB, subject to the real header and alignment.
- Write a genuine GGUF, stream original quantized bytes, verify structural bounds, exact byte count and SHA-256. Fail on unsupported formats or incomplete shapes; do not pad to 7 GB, use the original model at inference time, or substitute an API relay.

## Run from repository root

```powershell
python -u nanojev/docker/njad01a/baseline.py
```

The default run creates `qwen4-baseline-7gb.gguf`, registers a new dedicated local Ollama tag `nanojev-qwen4-baseline:7gb`, and checks that its only weight blob is byte-identical to the exported GGUF. It then executes the existing LRA03C1C reasoning and structured-output cases on the original and candidate sequentially with identical options. It records actual answers, correctness, completion, token generation speed, load/wall times and (if available) an Ollama residency snapshot (not peak memory). It does not change inference defaults. If import fails, the file and error report are retained, and no inference result is claimed. The 16-field smoke battery does not certify 99% general intelligence even if all answers match.

The candidate GGUF and report live under `runtime/reports/nanojev-ad/NJAD01D/run-*/`. Ollama may create a second copy; budget approximately 14 GB of free disk for the two copies, not counting the existing donor. The cap is for the actual text-model weight file, not disk occupied by duplicate copies or runtime memory.

For export without Ollama registration or inference:

```powershell
python -u nanojev/docker/njad01a/baseline.py --export-only
```

An installed compatible qwen4exp llama.cpp CLI can also be pointed directly at the exported file (use a build that supports PLE omission). Runtime compatibility must be validated locally; a structurally valid GGUF is not proof that any specific runtime accepts it. Do not call this measured until the candidate actually generates answers.

For repeated default runs choose a unique `--tag nanojev-qwen4-baseline:7gb-v2` or explicitly remove the old tag. If you no longer want this baseline, remove only that tag via `ollama rm nanojev-qwen4-baseline:7gb`, and delete the exact staged `qwen4-baseline-7gb.gguf` in its report directory. Never remove the original Ollama blobs directly.

The prior NJAD host smoke tests remain unchanged. Future affine candidates should be actual standalone artifacts evaluated against this control and the full donor with a larger held-out benchmark.

## Verification

```powershell
python -m pytest -q nanojev/docker/njad01a/test_baseline.py
```

Synthetic GGUF tests cover budget enforcement, raw native quantized expert slices, metadata preservation, exact router/expert alignment, donor immutability, truncation, and no overwrite. No live Qwen4 weights or compatible inference runtime were available in the development environment.
