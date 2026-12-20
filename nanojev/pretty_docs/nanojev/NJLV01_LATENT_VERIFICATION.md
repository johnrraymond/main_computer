# NJLV01 — latent-space challenge and communication-cost bakeoff

This isolated CPU research diagnostic measures a new integrity mechanism, not an
AI18 faculty reassessment, strategic substitution, homomorphic encryption or
production admission. No training, checkpoint mutation, network/model download,
game campaign, fallback or managed service changes. The initial NumPy fixture
uses NanoJev's 1024-dimensional token embeddings and 16x128 projected feature
shape but has random synthetic parameters. It does not measure a trained model.
The live affine adapter uses the pinned NJHE10J2 release and repository encoder;
the opt-in native adapter uses the same pinned Qwen3-0.6B base with a neutral
literal A/B next-token readout, not a claim of strategic competence. The AI18
whitelist/dispositions and existing HE evidence remain unchanged.

## Run

From the Main Computer repository root, apply the patch, then from nanojev:

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
python -m unittest discover -s tests -p test_nanojev_latent_verification_bakeoff.py -v
python -u -m tools.nanojev_latent_verification_bakeoff --tokens 128 512 2048 --relative 0 .001 .02 --repeats 2 --compression
```

For actual frozen affine measurements, use the locally exported NJHE10J2
payload directory (do not substitute the residual release or download remote
Python) and a small independently selected JSONL deck. Each nonblank line is an
object with a unique string id and a literal choice prompt. Example:
`{"id":"literal-1","prompt":"Identify the letter A. Choice A: A. Choice B: B."}`.
For a meaningful workload comparison, choose representative existing authorized
prompts; this runner does not regenerate game receipts or claim game equivalence.

```powershell
$release = "..\runtime\reports\nanojev-he\releases\njhe10j2-affine-20261215\payload"
python -u -m tools.nanojev_latent_verification_bakeoff --engine affine --release-dir $release --prompts-jsonl .\njlv01-prompts.jsonl --relative 0 .001 .02 --repeats 2 --compression
```

Explicit native CPU screen (start with **one** short literal prompt; repeats
and max tokens are bounded; several reference/attack forwards per row):

```powershell
python -u -m tools.nanojev_latent_verification_bakeoff --engine native --release-dir $release --prompts-jsonl .\njlv01-prompts.jsonl --max-prompts 1 --max-tokens 256 --relative 0 .02 --repeats 1
```

Native requires locally cached pinned model/tokenizer files with matching
hashes, PyTorch, Transformers and CPU RAM for the FP32 model. Both live modes
fail explicitly if their required artifacts/dependencies are absent. The native
adapter records the config hash and refuses extra or missing safetensors.
The affine model uses the repository's exact embedding cast (FP16 then FP32)
and feature encoder. The native FP32 control uses embeddings obtained from the
same pinned model's own lookup; the inference API takes inputs_embeds for all
native modes so the transport comparison is matched. The native projected arm
is explicitly unsupported: an affine projection cannot replace a contextual
transformer input. No fallback to a fake model. No CUDA is required or used.

## Matched experimental arms

- token32: ordinary 32-bit token IDs (zero-perturbation control at every amplitude).
- dense_fp32: requester embeds and adds a full signed SHAKE-256 bitfield, wire FP32.
- dense_fp16: same perturbed embedding tensor, binary FP16 wire.
- projected_fp16: apply the bitfield to the whole embedding tensor **before**
  the 16-bin/128-rank affine feature projection; transport FP16 features.
- token32_seed: transmit token IDs plus 32-byte seed and 8-byte relative
  amplitude; worker reconstructs. Not equivalent to a hidden challenge and
  not presumed more secure. The challenge is deterministic for a fixture
  case/repeat; different amplitudes are matched on the same bitfield.
- Zero-amplitude controls are mandatory. A positive relative value is scale
  times the embedding RMS. The scorer-boundary changed-coordinate fraction,
  max score delta and decision parity are reported without presuming success.
  A replay accepted after quantization or at a small amplitude is evidence,
  not silently discarded.

The actual byte frames are explicit little-endian laboratory frames, not
existing NanoJev HTTP traffic. A 41-byte request header includes identifiers,
mode, two label IDs, token count and byte length. A 36-byte response header
includes the request ID, score and trace counts and byte length. Affine
returns three float64 margins; native returns two float64 selected logits.
Both payload and complete framed sizes are recorded. The token18 formula and
historical NJHE08A ten-times-UTF8 budget are reference comparisons only.
For live input, per-row UTF8 denominator is the exact question string (not the
chat-template bytes); no averaging may hide a violation. For fixtures no
fictional UTF8 denominator is invented. Optional --compression measures real
DEFLATE level 1 framing, compression/decompression time and exact roundtrip,
separate from raw path latency; no claim about actual network/TLS traffic.
--evidence trace adds the actual intermediate returned tensor(s) as FP32 bytes:
affine features, or all native hidden states at the input and layer outputs.
These are not a full arithmetic execution trace or compact proof.

## Measurement and verification boundaries

Each request stages tokenization, requester lookup, bitfield, projection,
serialization, worker parsing, worker lookup/seed expansion/projection,
inference, response packing, requester parsing, independent full-reference
verification. Missing stages cost zero in summary (no hidden fallback).
Model setup and warmup, compression and negative-control diagnostic forwards
are separate from the reported uncompressed service/verified timings. Paired
incremental cost compares the verified candidate to the unverified token
control on the same prompt/repeat/amplitude. All stored stage times are
milliseconds; aggregate medians are descriptive, not latency guarantees.

The requester regenerates the expected input independently, applies exact wire
precision, and recomputes the whole specified scorer. It compares scores and
any requested trace with explicit atol/rtol, checks the request ID/frame
length and rejects nonfinite values. It tests unmodified, different-bitfield
and changed-score responses whose IDs are forged to match. The expected
replay is indistinguishable at amplitude zero. The naive response IDs are
not authenticated and the seeds are reproducible rather than secret. A valid
score/trace is evidence of consistency for this tested reference, not proof
that a particular worker physically executed a particular computation. Full
reference verification is deliberately charged; this experiment does **not**
claim a sub-inference verification cost. A compact randomized trace proof
should be a separate next experiment, not substituted for this baseline.

The JSON report is written atomically at each completed mode group and at
finalization; an unavailable model produces BLOCKED_OR_FAILED, with no
synthetic substitution. MEASURED_RESEARCH_ONLY means the benchmark ran and
honest reference comparisons passed, not that every attack failed or that the
mechanism is qualified. Reports are under
`runtime/reports/nanojev-latent/NJLV01/run-*/report.json` or explicit --output.
No existing receipts are overwritten. Report includes source and model hashes,
request counts, per-case evidence, exact bytes, modes, attack acceptance and
stage timings. Inspect negative results and honest-reference mismatch before
any expansion.
