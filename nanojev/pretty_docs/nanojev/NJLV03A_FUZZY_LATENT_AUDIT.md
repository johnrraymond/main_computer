# NJLV03A — calibrated fuzzy latent integrity and single-upset sensitivity

Research only. Requires NJLV03 and NJLV02A exact producer bytes (hash-pinned
in the runner). No runtime changes, training, faculty readmission, strategic
substitution or new inference head. The relevant NanoJev diagnostic methodology
is the paired, same-coordinate activation fuzz of G2-0085
(`tools/nanojev_gamer_v1_g2_causal_activation_fuzz_0085.py`, paired
L2/cosine) and the signed reference displacement geometry of
G1/G2-0138 (`G1_G2_0138_WOBBLE_VERIFICATION.md`). The new count-sketch
projection is an adaptation for output transport, not a reused learned reader,
not proof of the older methods' strategic applicability.

## Experiment

NJLV03's native report showed small cached vs batched numerical deviations,
with much larger watermark signal. Sparse Merkle openings alone have little
chance of sampling a single deliberately changed vocabulary coordinate.
NJLV03A examines a second, *global numerical* channel:

- Worker uses the exact marked embedding and the complete native Qwen backbone
  and head for greedy generation. Retain the full fp32 logits and commit the
  token IDs and Merkle root. Requester chooses a fresh nonce after the root.
- Two independent signed bucket maps cover every vocabulary coordinate at every
  emitted token step. Each bucket is a signed sum divided by the square root
  of its population, accumulated and transported as fp64. More buckets dilute
  individual deviations less, but increase response size. Maps use SHAKE-256
  from the challenge nonce; identical keys produce identical layouts.
- Requester independently evaluates every output position through one
  teacher-forced full-head marked reference and one equally aligned clean
  reference. Project both. Compare worker minus clean against marked minus
  clean (the residual equals worker minus marked). Record differential L2,
  cosine, and signed residual maximum and RMS. Cosine alone cannot detect a
  small localized change in an otherwise aligned vector.
- Fuzzy membership score is max(observed maximum / calibrated maximum,
  observed RMS / calibrated RMS); accept at score <= 1 with valid full-head
  greedy tokens. Both scales use 2x the largest honest calibration observation
  (configurable fixed margin), with a declared floor. Calibrate on mark and
  null cached-vs-batched data, separately per sketch width, plus a sparse and
  full-oracle envelope. Freeze the thresholds and hash before holdout.
  No post-holdout threshold selection, and no distributional coverage guarantee.
- Compare a real sparse Merkle opening (three steps / two blocks by default)
  with the fuzzy sketch. Report actual frame lengths for the four-frame global
  sketch exchange and the additional independent sparse audit frames.
  The full-coordinate oracle is offline and not transmitted.

## Upset controls

For every held-out prompt, choose all output-fault positions and signs before
the challenge nonce. Independent random distinct positions, counts 1, 4, 16,
64, absolute logit changes 0.0001, 0.001, 0.01, 0.1, 1.0. Additional single
one-ULP perturbations and literal FP32 mantissa-bit flips at positions 0, 10,
20. ULP is one next representable float, not necessarily a one-bit flip.
All changes are measured after FP32 rounding. Compute injected sketch values
using the exact linear differential, check against full recomputation on the
first injection of each width. These are paired offline fault simulations,
not separate end-to-end adversarial host exchanges. Report detection,
actual changed-coordinate count, overlap with the sparse sample, sparse
detection, combined detection, full oracle detection, geometry and score.
Report new detections only among accepted honest pairs separately so an
already-rejected honest transcript cannot masquerade as an upset detection.

Real full-model input interventions: omitted mark, wrong seed, one or eight
embedding coordinates changed by 2% of input RMS. All follow the same claimed
token history to isolate causal effects. A changed completion token is checked
against all full-head greedy decisions. The input and output perturbation
populations differ; do not equate logit or embedding faults with arbitrary
internal weight or hardware faults.

## Trust and economy

The commitment and sparse openings bind the exact audited blocks. The global
sketch is NOT cryptographically proven consistent with the committed logits.
A Byzantine worker can fabricate its sketch or compute the correct sketch
without doing what it claims. Independent sketches reduce random cancellation,
not provide cryptographic soundness. False tolerable changes, cancellation,
and unsampled corruption remain possible. No guarantee of detecting every
single bit flip, and no security proof of full inference. No TLS, RTT,
authentication, or proof system measured. This is a sensitivity bakeoff for
the future verifier.

Request, commitment, challenge and fp64 sketch bytes are actual in-process
frames. The sketch response is 80-byte header + 8 * steps * 2 * width
bytes. Combined audit additionally sends the separately bound sparse
challenge and openings. Stage timings include input packing/reconstruction,
inference, commitment, geometry setup, sketch, frame parsing, independent
marked/clean full-head references and fuzzy comparison. Diagnostic controls
are excluded from reported online costs. Both references evaluate all emitted
positions; compare marked-only and clean-extraction cost independently.
No claim that these are cheaper than the NJLV03 sampled head on native until
measured.

## Run

From the activated NanoJev virtual environment:

```powershell
python -m unittest discover -s tests -p test_nanojev_fuzzy_latent_audit.py -v
python -u -m tools.nanojev_fuzzy_latent_audit --max-prompts 4 --fault-repeats 16
```

Native with the prior prompt file, using four separate built-in calibration
prompts and the one prior prompt as a held-out case:

```powershell
python -u -m tools.nanojev_fuzzy_latent_audit --engine native --device cpu --prompts-jsonl .\njlv02-prompts.jsonl --max-prompts 1 --max-new-tokens 12 --widths 16 64 256 1024 --fault-repeats 32
```

For a more representative independent cohort, supply separate JSONL files
with id and prompt fields using `--calibration-jsonl` and `--prompts-jsonl`;
duplicate prompt text across sets is rejected. Increase `--max-calibration`
and `--max-prompts` on sufficiently large input files. Use a new report root
per calibration policy. Source/model hashes, frozen thresholds, per-arm
evidence, actual wire sizes, and timings appear incrementally under
`runtime/reports/nanojev-latent/NJLV03A`. Status is research-only or honest
mismatch / blocked; negative fault observations remain in the report.

Fixture tests use a synthetic recurrent model, not a Transformer; its
sequential reference is exact and consequently the numerical floor dominates.
Native Qwen must be run locally. A fixture observation is not a native
sensitivity guarantee or qualification.
