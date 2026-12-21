# NJLV07 — conditional non-transferability audit

Scope: Qwen3-0.6B pinned native FP32 full model and full output head, or the
explicit synthetic fixture. This is a research diagnostic, not an admission gate.

## Governing question

Can watermark acceptance constrain the returned completion, even if the worker
knows the full marked input and all resulting inference states? Do not assume the
worker receives or can extract a verifier fingerprint. No key, noise baseline,
expected projection, or private projection map is sent to the worker.

NJLV06's differential test compares G(raw)-G(noise) to G(reference)-G(noise).
Its residual equals G(raw-reference) in exact arithmetic. This makes residual
checking relevant to correctness, but a calibrated two-bank fuzzy score alone
does not provide a security probability. In particular, the existence of a
detectable keyed perturbation is not a proof of non-transferability.

## Conditional theorem

Let the worker commit a token transcript and full raw FP32 logits. Validate the
binding and termination before sampling independent private signs. Let the
reference be the independently evaluated marked model on the exact claimed
causal history. Require that every claimed token be the unique argmax of its
returned row. Let m be its positive gap to the runner-up.

If a claimed token disagrees with the reference's canonical greedy token, the
largest absolute difference between that raw row and its reference is at least
m/2. Otherwise both competing logits could shift by less than m/2 and could not
reverse their order. This applies at the first discrepant token; it does not
require independent errors across generation steps.

Use a private independent unbiased sign on every logit coordinate in each bank,
sum signed logits in fixed partition buckets, compare the committed raw sums
against independent reference sums. For the residual coordinate of magnitude
at least m/2, condition on all other signs in its bucket. At least one of its
two sign choices yields an absolute bucket residual at least m/2. A threshold
of m/4 (with a conservative binary64 rounding allowance) therefore admits any
fixed wrong greedy transcript with probability at most 1/2 per bank, under the
assumptions in the report. With B independent banks the bound is 2^-B.

Example bounds: B=16, 32, 64, 128 give 2^-16, 2^-32, 2^-64, 2^-128 respectively.
These are worst-case upper bounds for one fixed invalid committed transcript and
one fixed certification setting, not measured attack rates, posterior
probabilities, or key-recovery work factors. A system allowing multiple attempts
or multiple alternative settings must budget their aggregate failure
probability; correlated prefix results are not independent trials. OS CSPRNG
signs are modeled as independent. Exact arithmetic is assumed in the theorem;
the implementation's conservative allowance assumes normal IEEE binary64
summation and finite FP32 inputs.

The bucket width changes the aggregation geometry and honest numerical
acceptance. It does not by itself increase this conservative soundness
exponent. This construction is also applicable to unmarked inputs: the
independent model reference plus private checks, rather than the watermark
alone, provides conditional correctness. Do not infer physical worker
execution or absence of replay from correctness.

## Experiment

- Freeze NJLV06 watermark thresholds on distinct calibration prompts.
- Retain requester-only signal and noise, pinned model, and bound complete
  response with full head. Keep private random sign checks separate from the
  NJLV06 two-bank watermark comparator.
- Measure honest acceptance, background-only rejection, full-reference
  greedy agreement, margins, independent bank certificates, wire and timings.
- Abstain on ties, non-greedy returned tokens or numerical error greater than
  the margin allowance. Record reference agreement independently of the
  conditional projection result.
- Record standalone_watermark_proof: false and
  independent_full_reference_required: true. A certificate is relative to
  the exact independent teacher-forced reference, not every heterogeneous
  execution backend. No production or cryptographic hiding claim.

No genuine fingerprint is supplied to the worker; no adaptive fabrication
search, worker oracle, secret disclosure, or generated forged model evidence.
The test suite uses only abstract residuals to check the sign-symmetry lemma,
honest fixtures and ordinary noncanonical label rejection.

Run from NanoJev, with NJLV06 installed:

    python -u -m tools.nanojev_latent_nontransferability --engine native --device cpu --max-calibration 2 --max-prompts 2 --max-new-tokens 12 --relative .005 --noise-ratios 64 --widths 256 1024 4096 --banks 16 32 64 --include-text

Output is written to runtime/reports/nanojev-latent/NJLV07/<run>/report.json
under the repository root. Native thresholds are frozen before holdout.
The next gate is whether the reference projections can be obtained more
cheaply than independent inference, with a justified correctness guarantee.
If that dependency cannot be removed or economically reduced, do not promote
the watermark-only verification concept.
