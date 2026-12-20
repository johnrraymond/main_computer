# NJLV05 — requester-only transformed fingerprint baseline

Target: the existing Qwen/Qwen3-0.6B revision
c1899de289a04d12100db370d81485cdf75e47ca (via NJLV02A native loader).
This additive experiment preserves the previous pinned source files and native
FP32 model, 28 layers, 1024 hidden width and full 151936-coordinate language head.
No GGUF, CUDA llama.cpp or new model download. Native CPU is the default.

The new protocol separates the evidence from the fingerprint. A fresh mark
seed is consumed by the requester locally; dense FP32 marked embeddings are
serialized. The worker receives only the request, the model and the generation
budget. It performs full autoregressive greedy generation and returns a
canonical commitment and a raw full-logit frame with the generated token IDs.
It never receives the clean embedding table rows, private mark seed, extraction
projection, reference logits or reference fingerprint through the protocol.
This is an in-process simulated endpoint boundary, not an enforced sandbox.
The marked embeddings do not provide prompt confidentiality, and an untrusted
model owner may still infer information about the input.

The requester parses the commitment, checks that the exact response token IDs
match, rebuilds the complete logit Merkle root, independently evaluates the
marked and unmarked input on the exact claimed token history, and only then
creates a fresh private two-bank 4096-bucket FP64 projection. It extracts the
differential fingerprint by subtracting the clean projected reference. The
worker never computes or transmits a fingerprint. The report retains a digest
and statistics of the extracted values, not private mask/projection material.
Digest equality is not the fuzzy acceptance criterion.

A numerical envelope for raw logits and fingerprint residual is frozen using
separate calibration prompts, including marked and clean sequential-vs-batch
controls. The holdout report checks the full raw output, private fuzzy score,
all greedy tokens (both raw and independently recomputed), and whether the
watermark is distinguishable from a zero displacement. A locally rendered
completion is included only if these gates pass. There is no independent
free-text response field from the worker.

The primary research cost is explicit: the requester still runs both full
batched reference passes. Dense inputs cost 4096 payload bytes per prompt token
and raw FP32 full-head responses cost 607744 payload bytes per generated token,
plus the token IDs and framing. Count actual bytes of all serialized in-process
frames; network latency, transport overhead and authentication are not modeled.
Measure worker, requester, packing, binding, projection and verification
separately. Clean generated completion for preservation is a diagnostic control
and its cost is reported separately.

This is a strict full-reference baseline, not a cryptographic proof, a
production-admitted verifier, a private-computation guarantee, or a lower
bound on forgery cost. No independent reconstruction or attacker-oracle arm is
run. A future compact mechanism must preserve the binding and requester-only
extraction properties established here while reducing the raw evidence and
reference computation costs.

## Run

From the activated NanoJev environment:

```powershell
python -u -m tools.nanojev_private_latent_audit --engine native --device cpu --max-calibration 2 --max-prompts 2 --max-new-tokens 12 --relative .001 --include-text
```

Native parity/numerical mismatch is reported as
REFERENCE_OR_WATERMARK_MISMATCH rather than silently changing the thresholds.
The report path is printed before model load, under
runtime/reports/nanojev-latent/NJLV05. The fixture may be used for local
protocol tests, but will be explicitly labeled FIXTURE_ONLY.

```powershell
python -m unittest discover -s tests -p "test_nanojev_private_latent_audit.py" -v
```
