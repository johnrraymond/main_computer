# NJHE10J2 — Headless signed inference engine substitution

Research only. The existing native game, planner, SC27M two-stage selector,
calibration row, phase enablement, scale set, temporal channels, reverse
orientation convention, donor identity and native execution/replay authority
are unchanged. No HUD, game patches or production admission.

## Run

From `nanojev` with its existing CUDA-capable Python environment:

```powershell
& $py -u docker/njhe10i/engine_bakeoff.py
```

Default: separate three-round native calibration seed 62028810, three-round
held-out seed 62028811, two pairs per stage, existing Fast-3 profile. This
profile has 54 logical readouts per case (3 scales x 3 temporal channels x
2 orientations x 3 signed arms). `--profile reference-5` uses the existing
90-readout native reference profile in every inference arm. For a quicker
first execution, use `--turns 1 --calibration-turns 1 --pairs 1`. For broader
sampling, supply fresh `--seeds` and `--calibration-seeds` lists. Do not reuse
NJHE10I or schedule-reference seeds. Optional `--math-control` adds the
mathematical-only arm. `--report` and `--reference` bind exact NJHE10I and
SC27 schedule-report paths; otherwise the latest compatible reports are
selected. A reference receipt/source/runtime mismatch blocks the experiment.
Requires the already-used local `nanojev-njhe03-openfhe:1.5.1-ubuntu24.04`
Docker image; no image pull or network is requested.

## Directional representation boundary

NJHE10I's saved functions emit one neutral benchmark score; they do not
contain an internal donor-layer intervention or the native game A/B logit
scale. Applying the same score to all three arms would invalidate the
comparison. J2 therefore first runs the existing Qwen game sampler and
captures all actual neutral/plus/minus margins, including the real frozen
donor injection. It verifies prompt hashes, input token identities, label
identities and complete request coverage. It fits each candidate's neutral
score scale and affine residual, plus independently measured affine
corrections for the two signed contrasts, retaining the candidate's existing
quadratic terms (with the calibrated scale). Fit coefficients are frozen
before the held-out games. The exact same adapted NPZ and donor-bound
calibration are used by the clear and HE arms. This is an experimental
approximation of the donor *response*, not an assertion of exact internal
layer-intervention equivalence or admission of the prior neutral-only model.
The native teacher and game are never trained or modified. Reported prior
benchmark accuracies describe source artifacts, not adapted artifacts.

## Five matched worlds

1. Native Qwen with real donor interventions.
2. Adapted affine candidate in clear.
3. The identical adapted affine candidate using live CKKS.
4. Adapted quadratic candidate in clear.
5. The identical adapted quadratic candidate using live CKKS.

All use the same selected native profile and identical initial state. Once
trajectories diverge, their prompts naturally diverge as well; report only
shared exact prompt/token/label identities for readout comparisons. Existing
SC27M comparisons report native action and state divergences, final economic
outcomes, timings, capital continuity and replay checks. Translation effects
(native versus clear), encryption effects (clear versus HE), and combined
effects (native versus HE) are distinguished. No winner is imposed.

The persistent OpenFHE subprocess batches independent input/readout blocks
within the 8192-slot ciphertext, computes the arm-specific affine score and
optional squared terms, and returns decrypted margins *before* the game
selector chooses an action. The game cannot continue on an HE error or
missing direction. No clear model fallback. The post-game numerical audit
checks every actual HE readout against the identical clear coefficients; it
is not used to drive gameplay. Keys and evaluation are colocated in a local
research container, not a distributed confidentiality qualification.

Reports: `runtime/reports/nanojev-he/NJHE10J2/run-*/report.json`, with signed
calibration receipt, adapted model hashes, individual worlds, predictions,
trajectory receipts, HE requests/responses and pairwise comparisons. Status
`BAKEOFF_COMPLETE_RESEARCH_ONLY` means execution finished, not that the
model is useful, that encryption is numerically equivalent, or that either
candidate is qualified. Any difference in actual gameplay remains evidence.

Local verification: synthetic directional fit and block-packing differential,
full request coverage, exact native prompt binding, no fallback on worker
failure, matched readout accounting and the actual SC27M profile/evaluator.
Real CUDA, OpenFHE and complete native game execution require the operator's
local environment; this patch does not claim to have performed them.
