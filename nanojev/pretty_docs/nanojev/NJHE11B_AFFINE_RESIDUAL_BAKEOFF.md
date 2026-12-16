# NJHE11B — Affine residual correction bake-off

This is a standalone successor to NJHE11A. Applying or running NJHE11A is not required. No directional shim, game planner, managed service, original experiment source, or production artifact is modified. The original rank-128, 16-bin, layer-26 grouped affine source is frozen; every competitor is an additive affine correction fused into its 2,049-coefficient scorer. This corrects the NJHE10I underlying reasoning function, not the later 6,147-coefficient directional service artifact. Integration of any qualified result is a separate experiment.

## Run from Main Computer root (PowerShell)

```powershell
$source = Get-ChildItem .\runtime\reports\nanojev-he\NJHE10I -Recurse -Filter report.json |
    Where-Object { Test-Path (Join-Path $_.DirectoryName 'spectral-16-128-prefix-group-rollout-4-26.npz') } |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $source) { throw 'Original NJHE10I artifact/report not found' }
python -u .\nanojev\docker\njhe10i\residual_bakeoff.py --source-report $source.FullName
```

Run tests with `python -m pytest -q nanojev/docker/njhe10i/test_residual_bakeoff.py` (or from the script directory `python -m unittest -v test_residual_bakeoff`). Requires the original donor checkpoint and tokenizer, original report, original deck and selected artifact. The driver verifies source/artifact/deck hashes, donor identity, seed contract and historical baseline metrics; mismatches block the experiment rather than silently substitute. Default CUDA matches original report. The original fit and screen sets are retained; original confirmation is replayed for integrity only, never used for fitting or ranking. Four fresh seeds 62028810–62028813 are reserved for final comparison. One donor forward pass per prompt obtains projected input and weighted layer-26 activations, then all candidates are fitted offline. For the historical 16-case-per-domain contract, the total is 1,408 prompt readouts, 118 trials across ten families (actual count recorded in report), with 256 fit, 128 screen, 256 original confirm and 512 fresh readouts, plus 256 teacher-probe readouts. Pairs, not raw prompt readouts, are the primary domain-accuracy unit.

## Families

- R00 original scorer; R01 bias and gain; R02 sparse/full residual ridge (NJHE11A grid).
- R03 PCA-truncated regression; R04 covariance-spectrum regularization; R05 robust output-error minimization via Huber iterative reweighting; R06 domain-balanced and confident-disagreement importance weighting.
- R07 mixed raw and antisymmetrized paired residual fitting (zero intercept on pair rows); R08 activation-guided residual subspace derived from actual weighted layer-26 donor states, using a cross-covariance SVD in the fit row space; R10 combined teacher and domain-label paired correction.

These are adaptations of general residual repair ideas, not exact implementations or claimed replications of EoRA, QERA, SLIM or SHIFT-LLM. R08 does not recover or modify the original grouped intermediate chain; it guides a correction in the existing input basis. R09 expanded spectral information is intentionally deferred because changing the public basis changes the fixed architecture and potentially the HE schedule. No nonlinear feature additions are included. All correction vectors use only existing input coordinates; no runtime activation or domain metadata is required. All eligible candidates must not increase coefficient count, ciphertext multiplications, rotations, additions, secret depth or slots according to the existing schedule proxy. Packed clear arithmetic is checked for all family winners; actual encrypted execution is not part of this experiment.

## Selection and evaluation

Screen ranking: swap-corrected domain accuracy, then paired teacher agreement, then teacher MAE, then prefer the baseline on ties. The overall winner and each family winner are frozen and hashed before any fresh evaluation. Family winner comparison on fresh seeds is descriptive; selecting a different winner on those observations would require new independent confirmation seeds. The primary status requires higher pooled fresh domain accuracy, no reduction in paired teacher agreement and no increase in teacher MAE against the frozen baseline. No production admission. Results include residual mean, standard deviation, RMSE, maximum absolute error, paired disagreement MAE, paired residual standard deviation and domain-level accuracy/error. Baseline replay does not qualify the new model. All fresh measurements are held-out benchmark measurements, not game results.

## Reports and reuse

`runtime/reports/nanojev-he/NJHE11B/run-*/report.json`: every screen trial, frozen primary and per-family winners, historical/fresh/per-seed results, schedules, actual coefficient hashes and packed arithmetic errors. `paired-data.npz` contains input, donor score and donor hidden activation observations; paired metadata JSON binds hashes. `predictions.npz` contains raw score predictions for baseline, primary and family winners, aligned with `deck.json`. Use `--cache <path-to-paired-data.npz>` on repeat runs using the same source report, driver and runtime settings; hash mismatches are rejected. `affine-residual-candidate.npz` and family winner artifacts are experimental only. Do not deploy directly as the directional J2 service artifact.

A successful test requires subsequent independent gameplay validation through unchanged directional shims, and live HE validation. No promise of improvement is made.
