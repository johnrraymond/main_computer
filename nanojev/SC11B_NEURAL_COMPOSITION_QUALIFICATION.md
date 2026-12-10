# SC11B — Controlled neural composition qualification

## Scope

Add one opt-in scoring conversion to the common experimental runner. Preserve original rank mode as the default. No changes to game laws, mathematical composition, nomination, dominance, neural model, prompts, inference cache, activation gate or influence settings. The old SC10A runner and its hash-bound dependencies remain byte-identical. SC11B is the forward version of the common runner, not a wait-relative-only runner. Its schema binds both the historical source dependencies and the new runner; replay/verify dispatch recognizes SC10A and the preceding supported schemas.

## Conversion

For every applied neural receipt, retain the original raw Wide values, ranks, gate, prompts and token hashes. Under `--neural-scoring wait-relative`, use candidate index zero (the existing wait reference), including when wait itself is ineligible, and compute:

    offset_i = 0.0125 * (influence / 10) * tanh((wide_i - wide_wait) / 0.0008605439246575641)

The fixed scale is the median of 615 nonzero absolute differences from wait in the 248 SC10B applied neural positions. It is frozen in the plan rather than recomputed within a decision or campaign. This is exploratory calibration on a single seed, not an independently qualified scale. The wait offset is exactly zero, the per-action bound is unchanged, and the final score is the existing mathematical score plus this offset (equivalently, subtract the mathematical wait score from every candidate for a common-origin comparison). Rank mode uses the original receipt and arithmetic exactly. Math-only and inactive-gate decisions remain unchanged. This does not make gate activation invariant to candidate removal.

New applied receipts include `neural.scoring` with method, scale, reference index, reference Wide value and per-finalist offsets. Store verification recomputes the conversion and final scores, checks the existing gate and prompt receipts, and rejects an inconsistent scoring receipt. The retained rank is diagnostic only in wait-relative mode.

## Offline qualification

Against the supplied SC09 and SC10B archives:

- 432 historical hybrid decisions checked under original rank control; original neural receipts reproduced using archived readouts, not fresh inference.
- 432 historical mathematical decisions examined with math-only scores unchanged.
- 248 applied neural decisions; 17 changed selected actions under fixed-reference scoring, 45 neural overrides of the mathematical preference.
- 560 individual candidate-removal checks (retain the wait reference, new winner and at least one eligible competitor, hold gate/forecasts/eligibility of retained candidates fixed); zero changes to retained offsets or winner.
- Actual forward infer entry point exercised with archived forecasts and injected readouts. Same-winner new receipts accepted by verification; deliberate offset corruption rejected.
- 12 focused tests passed with both archives supplied.

No fresh CUDA inference, JavaScript game transition, or live interactive/manual experiment was executed in this environment. Counterfactual selected actions are not claimed to have produced the historical state. The next matched live experiment is two six-turn campaigns with original nomination, 75/25 composition, Wide influence 5, wait-relative scoring, seed 62027015 and width 4. Compare with the corresponding SC10B rank controls; no need to rerun those controls. Keep the activation gate unchanged to isolate the scoring change.

## Run

From `nanojev/`:

    python -m pytest -q --confcutdir=tests tests/test_sc11b_experiment.py

Optional archive tests use environment variables `SC11B_HYBRID_ZIP` and `SC11B_MATH_ZIP` pointing to the supplied SC10B and SC09 archives; otherwise those two tests skip.

    python -u -m tools.nanojev_sc11b_experiment --version current --composition 75-25 --screening v3 --neural-influence 5 --neural-scoring wait-relative --headless --seed 62027015 --turns 6 --width 4 --root <new-report-directory>

Repeat with `--version restructured` and a separate output directory. Rank control remains available as `--neural-scoring rank` (default). Use `--verify` with the recording root to recheck the sealed recording.
