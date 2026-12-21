# NJLV04G — 35B-scale full-model GGUF latent watermark experiment

Research only. This additive patch leaves the NJLV02A/NJLV03/NJLV03A/NJLV04A modules and
source pins untouched. Default model is the existing local Ollama tag
`qwen4:35b-a3b-q4_K_M`. No registry requests, installs, downloads, re-quantization,
or Ollama API are performed by the runner. The file is located through the local
Ollama manifest and verified against its SHA-256 digest. An explicit local GGUF file
is also permitted and its SHA-256 is reported. Total parameters must be in
30–45 billion; architecture must be Qwen; input table dimensions must agree with
the loaded native model. The model may be a mixture of experts.

## Native preflight

From the activated NanoJev virtual environment:

```powershell
python -m pip show llama-cpp-python gguf
python -u -m tools.nanojev_gguf_latent_bakeoff --gguf-probe-only --device cpu
```

Both packages must be present. Install gguf if absent; use a llama-cpp-python build
whose llama.cpp backend supports the exact local GGUF architecture and desired
CPU or GPU hardware. No backend support is presumed. The probe hashes the whole
local file and loads the real model. It fails closed for unavailable ABI, unsupported
model/template, invalid shape or unacceptable parity. There is no text-generation
API or fixture fallback. GGUF chat template is the default; `--gguf-prompt-format raw`
is an explicit alternate experiment, not mixed with chat-format results. If the
Ollama root differs, give `--ollama-models-root PATH` or `--gguf-path PATH`.
Ollama can report the local blob path via `ollama show --modelfile qwen4:35b-a3b-q4_K_M`.
Default CPU uses zero GPU layers; for a compatible GPU build with enough memory,
`--device cuda --gguf-gpu-layers 999` requests full offload, and the backend logs
should be checked for placement. This is a request, not measured device residency.
Avoid simultaneous heavy inference using the same machine.

Preflight compares native token-ID and dequantized embedding paths for the same
input, both at the last prompt token and in a two-position full token/embedding
batch. Fixed parity limits default max=.001, RMS=.0001; both comparisons and the
greedy token must pass. Also report separate cached-vs-batched residuals and check
their greedy token agreement. Changed output under the watermark must be nonzero.
Any tolerance change is an explicit, recorded experiment, not automatic adaptation.

## Pilot

```powershell
python -u -m tools.nanojev_gguf_latent_bakeoff --device cpu --max-calibration 2 --max-prompts 1 --max-new-tokens 12 --challenge-repeats 4 --fault-repeats 4 --include-text
```

The complete decoder and language-model head execute through llama.cpp for each
marked generation and both marked and clean aligned teacher-forced reference
passes. Every returned logit row is read at the full vocabulary width as FP32.
The sign mask is on the selected dequantized input embedding rows; all downstream
weights are the local GGUF weights. No affine substitute. Full model hooks for
individual hidden-layer state changes are **not available** in this backend.
Input coordinate upsets and output logit faults are measured separately.
The sketch geometry is hard-coded to two 4096-bucket banks over the full vocabulary.
Each prompt is limited to 256 input tokens including chat formatting; context
and output budgets are bounded. Holdout deck is reused; only prompt text is used.
No fabricated-fingerprint arm, real fingerprint handoff, or economic hardness
measurement is performed.

Thresholds are frozen on disjoint calibration inputs, capturing full, sparse,
and sketch residuals on both marked and zero-offset trajectories. The worker's
actual sketch is decoded and compared with the independently computed marked
reference; subtract the clean reference sketch to extract the transformed mark.
Record displacement, cosine, residual, hashes, greedy preservation, measured
model/encoding/verification timings and actual in-process honest frame bytes.
Random fault coordinates are fixed before challenge seeds. Random single/multiple
logit upsets, mantissa bit flips and one-ULP changes are diagnosed on fixed arrays.
Sparse samples and fuzzy sketches are checked separately and jointly; faults are
offline diagnostic changes, not retransmitted modified frames. Exact projection
recomputation checks the first differential trial per challenge.

Reports: `runtime/reports/nanojev-latent/NJLV04G/run-*/report.json`, with path
printed before model loading. The report retains per-prompt/round counts and
observed miss fractions conditional on an accepted honest reference. Repeated
challenges on the same prompts and faults are not statistically independent.
Do not turn these observed diagnostic rates into a security-bit estimate or
a work-factor guarantee. Sketches are not proven consistent with a Merkle root;
the requester still computes full model reference passes. Transport byte counts
exclude TLS/network and do not measure actual network latency. The quantized
backend is not the original unquantized 0.6B model. Compare actual residuals.

## Local qualification

```powershell
python -m unittest discover -s tests -p "test_nanojev_gguf_latent_bakeoff.py" -v
```

Fixture mode is explicitly labeled FIXTURE_ONLY. It checks schema and the
measurement machinery but does not establish native large-model performance.
Native preflight must pass on the machine holding the model.
