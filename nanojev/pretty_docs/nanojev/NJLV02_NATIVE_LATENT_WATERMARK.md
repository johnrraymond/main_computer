# NJLV02 — Native full-generation transformed watermark

Research-only extension of NJLV01. The earlier affine and synthetic cost
results are retained; **no affine model, affine release, adapter or specialized
readout is used here**. No training, strategic faculty readmission, previous
audit rerun, game campaign, runtime changes, model downloads or fallback.

## Run

From the repository root apply the raw replacement ZIP, then from nanojev:

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
python -m unittest discover -s tests -p test_nanojev_native_latent_verification.py -v
python -u -m tools.nanojev_native_latent_verification --modes token32 dense_fp32 dense_fp16 token32_seed --relative 0 .001 .02 --max-new-tokens 12 --repeats 2
```

Fixture uses a synthetic recurrent causal model with a full 256-coordinate
vocabulary prediction head; no trained transformer or semantic capability.
It exercises full greedy generation, aligned replay, framing and extraction.

**Actual native Qwen3-0.6B** — choose one short, ordinary generation prompt
first (not an A/B readout). Example:

```powershell
'{"id":"native-1","prompt":"Explain why the sky appears blue in one short sentence."}' |
    Set-Content -Encoding UTF8 .\njlv02-prompts.jsonl
python -u -m tools.nanojev_native_latent_verification --engine native --device cpu --prompts-jsonl .\njlv02-prompts.jsonl --max-prompts 1 --max-new-tokens 8 --modes dense_fp32 --relative 0 .001 .02 --include-text
```

Optional CUDA: replace `--device cpu` with `--device cuda` (explicit opt-in).
Native needs cached pinned Qwen3-0.6B revision
`c1899de289a04d12100db370d81485cdf75e47ca`, NumPy, Torch, Transformers
and Hugging Face Hub. Cache-only safetensors, FP32, eager attention; report the
resolved revision, file hashes, tokenizer signature and template identity;
fail if model identity, full head shape, or 28 layers disagree. The hashes
identify the measured local files; they do not independently attest cache
integrity against an external manifest. The real model was absent from the
authoring snapshot, so actual native execution must be qualified locally.
NJLV02A fixes the observed Windows loader failure: the actual pinned snapshot,
architecture, and full output head matched, but Transformers returned
`config._commit_hash=None`. Resolve the exact pinned cache snapshot first
and load **both** model and tokenizer directly from that directory. A null
private config commit field is then permissible; a conflicting non-null
commit, incorrect pinned snapshot path, or any mismatched model type,
hidden width, layer count, vocabulary size or output-head shape still fails.
Report the resolved snapshot and observed config commit field independently.
The local file hashes remain evidence of the bytes measured, not an external
attestation. No mutable revision lookup or model substitution is permitted.

Default maximum of 8 output tokens, early EOS honored. No context truncation.
Several independent full-model passes per cell; start bounded. Native
`--include-text` writes local generated and baseline completions to the report.

Each actual forward runs the entire causal LM through its full vocabulary
output head. Use KV cache after prefill, feed the exact previous token, and
take the last position's **entire** vocabulary logits, not selected output
rows. If the installed model supports a last-position-logits argument, use
it (still all vocabulary coordinates); otherwise use the full forward
result and select the last position afterward. Raw float32 logits are returned
for every generated token along with token IDs.

## Extraction

For embedding matrix X and signed random bitfield R, form
X' = X + relative * RMS(X) * R. Requester applies the challenge in dense modes;
seeded transport discloses the seed and reconstructs at worker; ordinary
token32 is a negative control. Zero-amplitude controls are mandatory.
FP16 clean comparator uses the same wire cast as the marked input. The same
bitfield is reused across matched transport/amplitude cells, not across repeats.

The worker's actual greedy completion may diverge from the clean completion.
Comparing logits at mismatched autoregressive histories would confound the
watermark with different generated text. Therefore the verifier computes clean,
marked-reference and wrong-key logits **conditioned on the exact returned
token prefix**, using teacher-forced replay. Independent clean free generation
is measured for token parity, not used to align differing histories.

Let L'(t) be returned full-vocab logits for step t and L0(t) be clean logits
on that same history. Extract d(t) = L'(t) - L0(t).
The extractor builds a deterministic, domain-separated signed projection P
from an independent 32-byte laboratory key and computes S(t) = d(t) P.
Default P has 16 columns and is scaled by 1/sqrt(vocab). The returned
transformed watermark is the full sequence of S(t) vectors, as stored in the
report. It is a measured fingerprint, not a decoder of the original bitfield.
The report includes the expected/other-key signature, per-step logit RMS,
fingerprint norm, wrong-key distance, and per-step and whole-sequence
acceptance under the stated tolerances. A whole-sequence rejection does not
imply the signal remained detectable on every late token.

Raw response includes full logits, so the requester may choose its projection
without disclosing it to the worker. The panel also reports what the compact
signature response would cost if it were transmitted; **this is an estimate,
not a working compact proof protocol**. A worker supplying only an unverified
sketch could fabricate it. Keys are reproducible from public lab seed, case ID
and repeat, not production secrets. Detection of unchanged, other-key or
one-coordinate altered logits and of substituted token IDs is empirical, not
a security bound. Argmax consistency, no early termination without EOS, and
no tokens after EOS are checked separately. The full reference verifier still
recomputes the full model, charged separately from inference and extraction.
A correct output cannot identify which physical worker did the computation.

The report counts actual laboratory request/response frame bytes (not TLS,
network packet framing or authentication), token-only ordinary baseline,
and measured generation prefill/decode, serialization, watermark encoding,
clean replay, extractor setup/extraction, full reference and comparison.
Independent attack diagnostic and free-baseline forwards and optional
evidence disk writes are outside the protected serving/reference timings.
No artificial network latency is asserted. For native full logits the return
size grows with output-token count and vocabulary size.

## Re-extract without a model

Pass `--save-evidence` to retain full float32 actual/clean/reference/wrong
logits and deterministic laboratory extractor key in compressed NPZs beside
the run report. This can use significant disk, is disabled by default, and
is not included in wire measurements. The files contain numerical model
outputs and a reproducible, nonsecret lab key; keep them local. Per-row
`evidence.path` and SHA-256 are recorded. Re-extract from one of those paths:

```powershell
python -m tools.nanojev_native_latent_verification --extract-evidence "<actual evidence NPZ path>"
```

This does not load a model; compare the emitted signature SHA-256 and evidence
SHA-256 to the report. Floating reduction implementations may differ across
platforms, so compare numerically if bytes differ.

Reports: `runtime/reports/nanojev-latent/NJLV02/run-*/report.json`.
MEASURED_RESEARCH_ONLY means the measured honest reference comparisons passed,
not that every wrong challenge was rejected, the completion was preserved,
or a proof is secure. Missing model/dependencies and numeric failures stay
explicit. No production admission.
