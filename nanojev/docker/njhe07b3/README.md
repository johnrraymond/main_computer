# NJHE07B3 — deterministic long-context operational lowering candidate

## Boundary

Consume the accepted NJHE07B2 selected-output DAG, the exact NJHE07B1 contract,
and the NJHE03 checkpoint-bound topology. No new game campaign, calibration
of institutional gains, unused arms, full-vocabulary mass, restoration probes,
HE execution, bootstrapping or production changes. The historical head receipt
is the only supported source of the signed donor direction in this runner;
current-play donor provenance is not yet wired. Zero-neural-work graphs need
no checkpoint.

The retained four-token polynomial ranges are **not** extrapolated. Recover
exact prompt text from the decision contract or the original NJHE06A
`selected-contexts.json`, checking its recorded SHA256. Tokenize with the pinned
SC26A reader and verify the exact input hash, token count, labels, revision and
all backbone weight digests. Reuse the original donor vector; never rerun its
two donor queries. Evaluate the pruned DAG with batched native FP32 operations,
one evaluation per required distinct input group. Share the invariant states
across signed/neutral arms; compute only two terminal logits per readout. Check
both logits against each archived native output (absolute tolerance .01).
Collect only min/max nonlinear inputs; separate first-token from other-token
ranges (the first-token attention sink can inflate the RMS interval by orders
of magnitude). Native score collection uses bounded query blocks and only
valid causal scores enter the ranges. The native reference does not qualify
the encrypted or polynomial graph.

## Fixed candidate arithmetic

* RMS inverse square root and SiLU: freeze Chebyshev coefficients from captured
  intervals with explicit margins, separate position classes, and fixed
  sampled local error <= 5e-5. The sampled gate is not a rigorous interval
  bound or an end-to-end accuracy guarantee. Degree search is deterministic
  approximation construction, not a performance bakeoff. Unsupported degree
  or out-of-range evidence is an explicit blocker.
* Attention: use the retained scale/square/normalize identity, with a fixed
  score limit derived from captured ranges plus margin and bounded by the
  checkpoint's public score bound. No encrypted-data-dependent branch. Use
  public causal length classes 2, 4, ..., up to the largest observed length.
  Initial exp on [-1,1], divide by actual public row length and mask padding.
  With positive p and row sum in [1-e,1+e], sum(p^2) is at least
  (1-e)^2/n and at most (1+e)^2. Derive reciprocal coefficients from the
  convergent Chebyshev expansion of 1/x and bound its truncation analytically.
  Intermediate relative reciprocal residual <= .01, final <= 1e-5. The
  .002 disturbance allowance is a candidate numerical assumption, not a
  qualified CKKS error bound. No four-token lower bound is reused.
* Explicit reference layout: 32,768 slots, 1,024-feature periodic tile per
  token ciphertext, separate head vectors (period 128), packed causal
  probability row (up to 1,024 keys), public masks, lifted rotations and
  reductions. Pack scalar scores into their public key positions before exp;
  extract each valid probability before multiplying its matching V head.
  Alias token slices/joins instead of copying arithmetic. The layout is a
  static accounting candidate, deliberately not a claim of optimal occupancy,
  physical caching or live compiler support. No extra independent model
  passes are represented. Physical multi-token lane packing and GPU scheduling
  are not qualified by this change.
* Reuse NJHE07B's RNS budget ledger and retained corrected primitive level
  rules: ciphertext product 3 limbs, public product or lifted reduction 1,
  periodic linear 2, head extraction 1, RoPE 2, selected projection 1.
  Balanced Chebyshev recurrence counts actual nonzero coefficient support.
  Analyze each distinct graph template once; all identical-shape instances
  reuse its level calculation. The minimum is exact for this specified
  abstract lowering/level model, not a proven global minimum or a live
  Cerium artifact. No refresh is inserted.

## Run

From `main_computer/nanojev`:

```powershell
docker\njhe07b3\run.ps1 -Python $py
```

Default native range capture uses CUDA and the local pinned model. Use
`-Device cpu` if necessary. `-GraphReport` selects an explicit accepted B2
receipt. If the original prompt context is not present at the recorded path,
use `-ContextFile <original selected-contexts.json>` (digest must match).
No new campaign should be run to recreate missing historical prompts.

Each accepted group is saved atomically to `range-receipt.json`. Subsequent
runs automatically reuse the matching receipt with the most completed groups,
or accept `-RangeReceipt <path>`. Binding includes graph, contract, topology,
and range-capture sources, not the polynomial compiler, so changing the
static policy does not force another native range capture. Every reused row
is checked for input/arm/site coverage, finite ranges and archived logit
parity. Do not delete previous receipts.

Outputs under `runtime/reports/nanojev-he/NJHE07B3/run-*/`:

- `range-receipt.json`: accepted native group ranges and selected logits.
- `fixed-lowering.json`: frozen coefficients, domain assumptions and layout.
- `depth-ledger.json`: exact candidate level budget by node and template,
  nominal RNS representation bytes and pinned prime-table feasibility.
- `report.json`: summary, artifact hashes, new/reused native work and blocker.

`PASS_STATIC_LONG_CONTEXT_CANDIDATE` means the fixed candidate and level
calculation completed; it is NOT full HE qualification. `full_prompt_chain`
and `requester_specification` remain null until the actual polynomial and
backend executable are qualified. `candidate_minimum_initial_level` is the
computed no-refresh reference. `NO_BOOTSTRAP_PARAMETER_COUNT_REJECTED` means
the candidate cannot be represented by the pinned prime table. Its nominal
payload estimate is not peak device memory, does not include eval keys or
scratch, and does not certify security. No GPU HE execution is attempted
regardless of count feasibility. A separate clear polynomial end-to-end
selected-logit/decision differential and live backend admission are required
before claiming a deployable chain. Preserve the source-bound evidence and do
not launch a bootstrap bakeoff merely because the static report passes.

Local verification: 23 new focused tests; 110 focused tests including prior
B/B1/B2 suites passed. A synthetic-range run exercised all 12 retained
long-context templates; that is not the real SC26A chain. The real checkpoint
and original contexts are needed on the user's machine for actual range capture.
