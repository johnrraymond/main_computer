# NJHE09B — HE-oriented mathematics bakeoff (SC27M Fast-3)

This is a clear-arithmetic decision screen, not a native CUDA quantization
benchmark, a security qualification or a live HE backend. Run from `nanojev`:

```powershell
docker\njhe09b\run.ps1 -Python $py
```

Requires NJHE09A and NJHE07B2/B3 already applied, the retained completed SC27M
FP16 matched-game report with its exact predictions/decision/context receipts,
its reference/donor receipt, the retained NJHE03 compiled-backbone receipt and
the pinned local Qwen3-0.6B checkpoint/tokenizer. No new downloads or game runs.

NJHE09B1: Historical matched-game wrapper drift is recorded before replay,
not treated as current game qualification. Only the outer five-file SC27M
harness manifest may differ, and every recorded hash must be present and valid.
NJHE09A retains its strict default. NJHE09B reconstructs all recorded prompts,
validates context and readout coverage, token identity, archived reduced
probabilities and selected orders, and requires live Fast-3 and shared-graph
control parity before screening candidates. The independent SC27H reference
source and receipt checks, checkpoint, tokenizer, donor and NJHE03 weight
bindings remain strict. No source equivalence or production admission follows.
Runtime fingerprint differences are recorded, not silently ignored.

## Scope and candidates

All input cases come exclusively from the recorded SC27M Fast-3 combined
strategic/execution game. Retain 120/100/80, both orientations, active channels,
neutral/selected-plus arms, donor intervention after layer 13 and selected
A/B logits. No unused minus-arm or full-vocabulary projection. Reuse invariant
prefix and earlier-token states using the NJHE07B2 causal graph. The actual
FP16 reference uses NJHE09A's selected-output batched path; M0 also validates the
shared FP32 mathematical graph against the archived decisions. This prevents
clear simulator differences from masquerading as quantization improvements.

One disjoint complete calibration stage; two complete held-out stages by
default (one strategic and one execution), not all 48 comparisons. Same held-out
inputs and decisions for every candidate. Set `-MaxStages 999` to screen all
remaining stages in the selected seed. `-SmokeReport`, `-Seed`, `-Plan`,
`-Candidate M6q,M8` permit selection. `-DegreeCap 3|7|15|31` (default 15) and
`-MaxErrorPP 3` change the screening policy, not the game. Default acceptance:
all pair preference signs and selected orders agree with the archived reference,
and maximum composed probability error is <= 3 percentage points. This threshold
is provisional, not established by the game or a security specification.

| ID | Arithmetic |
| --- | --- |
| M0 | Live Fast-3 FP16 control, plus shared FP32 exact-nonlinear graph control |
| M1 | Symmetric dyadic W8A8 |
| M2 | Symmetric dyadic W6A6 |
| M3 | Symmetric dyadic W4A4 |
| M4 | Mixed static W/A 4–8 bits (Q/K/head 8, V/up 4, other linears 6) |
| M5 | Ternary weights, static 8-bit activations |
| M4w | Same mixed dyadic weights, continuous activations; no secret rounding |
| M6 | M4w + capped balanced Chebyshev RMSNorm, SiLU, exponential-square and reciprocal |
| M6q | M4w + polynomial RMSNorm/SiLU + positive-quadratic attention and reciprocal |
| M7 | M4w + calibrated public constant RMS normalization; exact SiLU/softmax |
| M8 | M6q + public constant RMS normalization |

M1–M5 use actual quantized values but dequantized floating-point simulation of
integer dot products. They retain exact nonlinear functions. Rounding/clipping
is secret-dependent in an encrypted implementation and is explicitly counted,
not assumed cheap or free. M4w/M6/M6q/M7/M8 do not round or clip secret activations.
Q/K, V and MLP weights plus only the two selected output rows are quantized;
embeddings, donor, and learned norm weights remain unchanged. No training.
M6/M6q/M8 are polynomial/constant candidates for subsequent CKKS lowering, not
qualified CKKS programs. M6q/M8 replace softmax rather than claim equivalence:
public affine mapping of scores to [0.5,1.5], squaring, and polynomial reciprocal
of their row mean. Public causal row lengths and masks replace secret division.
On calibrated in-domain scores this gives a reciprocal domain [0.25,2.25].
M6 instead fits a polynomial to exp(score/2) after a fixed public shift, squares
it, and uses a reciprocal of the row mean. Its empirical denominator range can
fail independently; M6q/M8 remain available. Chebyshev interpolation is not a
certified minimax fit. Report sampled local error and escapes; no secret adaptive
coefficients or clipping to hide out-of-domain values. A candidate with an
observed polynomial-domain escape cannot enter the HE shortlist.

## Reports and meaning

`runtime/reports/nanojev-he/NJHE09B/run-*/report.json`, `decision-contract.json`,
`ranges.json`, and `fixed-policy.json` bind source identity, receipt hashes,
actual held-out stage coverage, coefficients and public activation bounds.
Candidates report pair/decision agreement, maximum probability error, range
escapes, clear-simulation elapsed time, peak GPU allocation, logical scalar
operation counts, secret-rounding count and worst-case integer-dot accumulator
width. Clear latency includes instrumentation and is NOT encrypted latency.
M6/M6q/M8 also report conservative logical product depth and a modeled initial
RNS level bound under the retained NJHE07B3 token/row primitive cost assumptions;
public scalar costs, layout, degree and level choices still need actual lowering.
This is not a measured or exact Cerium schedule, security estimate, wire size,
or GPU execution time. Rank only decision-preserving, in-domain fully polynomial
candidates by modeled level cost and polynomial operation count. A smaller bit
width alone is not an HE speedup. No raw ciphertext memory/ingress estimate
from the unsupported no-bootstrap chain is used for admission.

A successful clear screen is only a shortlist for backend lowering and resident
encrypted timing. No encrypted embedding conversion, private ingress, security,
full game equivalence or production admission follows. Prior AES/HERA/Rubato
negative evidence stays in force; this runner does not repeat them.
