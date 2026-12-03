# G12-0142 — Comprehensive mathematical surface diagnostic

## Purpose

Measure every hypothesis A–L raised after G12-0141 in one campaign. Reuse actual
matrix-free derivative columns across lanes; distinguish historical evidence,
fresh interventions, reduced-space approximations, and independent validation.
This is a diagnostic, not production promotion or certification.

## Installation and execution

Extract the ZIP at the main_computer repository root. Run from its nanojev
subdirectory in the NanoJev virtual environment:

```powershell
$py = "$PWD\.venv\Scripts\python.exe"
& $py -u -m tools.nanojev_gamer_v1_surface_diagnostic_0142 audit
& $py -u -m tools.nanojev_gamer_v1_surface_diagnostic_0142 run --device cuda
```

The audit uses the completed `../runtime/reports/gamer-v1/g1-g2-wobble-causality-0141/result.json`.
It does not load a model or use CUDA. The run audits again, then performs isolated
measurements on available verified parents (100, 112, 118). It does not stop,
attach to, or write training checkpoints. CUDA admission checks available memory;
resource contention is still possible. Do not lower the memory admission threshold
merely to run alongside an already active GPU job.

Results are under `../runtime/reports/gamer-v1/g1-g2-surface-diagnostic-0142/<run-id>/`.
Repeat the identical run command to reuse completed, verified journals; add
`--retry-failed` to retry failed parent infrastructure. Changes to source assets,
settings or implementation may change the run identity. Do not treat a measured
lane or process exit code as a hypothesis pass: inspect `report.json` coverage,
per-lane measurements, qualifications and blocked reasons.

Use `--source-report PATH` for a relocated 0141 report; use `--parent-checkpoint
STEP=PATH` for a relocated retained checkpoint. Checkpoint and parent-state
identity are verified against available evidence. `--require-historical` prevents
fallback to fresh-surface-only measurements when historical reconstruction cannot
be validated. Default operation keeps fresh measurements explicitly separate.
Use `--thinking-report PATH` if the AI14B reference report is relocated.

## Lane map

| Lane | Measurement |
|---|---|
| A | One shared first direction, five scaled readouts, historical replay comparison where possible. |
| B | Actual matrix-free kernel columns, projected sample coupling and block Frobenius interactions. |
| C | Observed spectrum, held-probe approximation error, symmetric finite-difference curvature. |
| D | Coupling/response change using the same probes at a second weight state. |
| E | Equal-rank stochastic probe bakeoff, structured row sampling, held derivative probes and measured candidate movements. |
| F | Stale operator versus secant transport versus refreshed correction at the same first endpoint. |
| G | Fixed-first-state second-movement amplitude/sign/damping sweep under radius cap. |
| H | Online secant feedback using observed prediction error, with guarded candidate and continuation measurements. |
| I | Separate CPU consumer of completed, versioned derivative columns while GPU owner proceeds; serial-equivalence check. |
| J | Frozen question-conditioned hidden and finite-response features, ridge numerical readout with noise/permutation controls. |
| K | Verified AI14B token bodies; empty/ordered/shuffled conditions, finite responses and free generation. |
| L | Math-only, joint, and preservation-only objectives; lock fit-qualified endpoints before independent scoring. |

## Interpretation and limits

* Offline 0141 analysis includes all 30 measured movements and 150 derivative
  pairs. A fitted threshold based on recorded second-movement scaling is a
  retrospective diagnostic, not an independently validated pre-solve controller.
* The source snapshot available at implementation ended at 0137. Historical
  coordinate reconstruction uses retained assets and the existing 0129/0132/0134
  solver lineage; exact reproduction of the unavailable 0141 source is not assumed.
  If historical assets or starting residuals cannot be validated, fresh-surface
  measurements are marked accordingly (or blocked in strict mode).
* A–H share measured columns. Default budget per parent is up to ten parent-state
  kernel products and six transported-state products, plus VJPs, actual trial
  moves, forward evaluations, guards, independent generation and feature work.
  Adaptive stopping uses a held probe. These counts do not establish wall-clock
  speedup; the augmented objective differs from the 0141 objective.
* Projected coupling can miss unsampled directions. Observed rank is bounded by
  probe count. Row subsampling is transductive, not independent generalization.
* G holds the first endpoint fixed; it does not reproduce the matched-path
  experiment. H is a numerical secant controller, not a trained neural controller.
* I deliberately excludes reads of partially overwritten GPU tensors; GPU owner
  remains singular. It measures real CPU overlap and numerical equivalence, not
  concurrent GPU weight writes or proven end-to-end acceleration.
* J is a standalone diagnostic numerical readout, not modification of the deployed
  numerical head. Response features require a fixed, fit-derived perturbation and
  two state evaluations; report those costs. Held-out answer labels are not inputs.
* K requires compatible original AI14B token assets, template and tokenizer; block
  instead of silently substituting unrelated tokens. It measures finite responses,
  not proof that the thinking and learning surfaces are identical.
* L measures fresh mathematical and semantic-preservation tasks. Passing sampled
  guards is not general memory certification. Original confirmation is not opened.
* Parent snapshots are restored in memory; no production weights are changed.
  The available local tests exercise real report analysis and a small numerical
  fixture; live Qwen/CUDA validation requires the retained checkpoints on the host.

## Tests

```powershell
$env:G12_0141_TEST_REPORT = (Resolve-Path "..\runtime\reports\gamer-v1\g1-g2-wobble-causality-0141\result.json").Path
& $py -m pytest -q .\tests\test_nanojev_surface_diagnostic_0142.py
```

The test suite includes the exact uploaded 0141 report, low-rank numerical
invariants, spawn-worker equivalence, journal integrity, and an end-to-end fixture
with all twelve diagnostic lanes. It does not certify the full CUDA execution.
