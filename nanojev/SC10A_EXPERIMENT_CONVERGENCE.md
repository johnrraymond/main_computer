# SC10A — Experimental capability convergence

## Scope

One opt-in Python entry point for the existing Current and Restructured games, V3 and 75/25 mathematical evaluation, original and targeted nomination, and the frozen Wide readout. No training, game-law modification, dominance change, or production cutover. All SC08/SC09 files remain byte-identical; old entry points and replay readers remain available.

## Decisions

- `tools.nanojev_sc10a_experiment` invokes the existing composition or omission runner for mathematical forecasts and nominations. There is no new forecast or search method.
- The historical V3 neural block is adapted once into the forward entry point, using the existing frozen model loader, D1 faculty tensor, Wide prompts, discrimination gate, rank arithmetic and bounded increment. The archived V3 file is left unchanged because sealed recordings bind its bytes.
- Neural influence is one of 0, 2.5, 5 or 10. Zero is an explicit mathematical control; a nonzero setting requires the frozen model. A missing model fails rather than silently disabling neural inference. The original discrimination gate and nondominated-frontier gate still apply; a legitimately nondiscriminating decision makes zero calls. Cache hits can also make an applied decision cost zero new calls.
- V3 + Wide retains the original V3 score vector. For 75/25 + Wide, apply the same absolute neural increment once, after the mathematical composition: `U_final = U_75_25 + 0.025*(influence/10)*(rank-0.5)`. At influence 5, the maximum absolute adjustment is 0.00625. This hybrid composition is an experimental integration choice, not a qualified claim of superiority. Dominance eligibility cannot be overridden by neural scores.
- Manual control and delegation use the existing player UI. `--player` delegates to the configured policy, including Wide if enabled; manual orders do not invoke the model. The player decides when to delegate. No new automatic per-institution assignment mechanism is introduced.
- The new sealed schema records all configuration options and source hashes. Replay routes to the appropriate historical reader for V3, composition, and omission recordings. New verification recomputes composition, nomination from recorded components, gate, prompt deck, ranks and score selection from receipts. It does not rerun model inference or game transitions. No historical source discrepancy is bypassed.

## Run from nanojev

```powershell
python -m tools.nanojev_sc10a_experiment --help
python -m tools.nanojev_sc10a_experiment --version current --composition 75-25 --screening uncovered-runway --neural-influence 5 --headless --turns 1 --root "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC10A-current-hybrid-smoke"
```

Default mode is autonomous with the existing interactive observer; `--headless` exits after completion. `--player` opens the manual/delegation UI. `--replay --root <recording>` opens an existing recording without model inference. `--verify --root <recording>` verifies a completed recording, reports model calls and applied neural decisions. `--compare-baseline <recording>` with `--verify` checks identical selected orders and complete state hashes against a reference. Use separate roots for distinct configurations. An existing identical sealed plan may resume; a different plan cannot overwrite it. The existing `--base` points to the frozen parent report directory, not the output directory.

## Qualification

Offline tests on the 20261209-133006 snapshot with the supplied SC09 baseline and original V3 neural audit ZIPs: six passed, eight skipped. The archive checks covered all 432 SC09 mathematical score vectors and selected plans, independently recomputed receipt compositions, and all 144 original neural-assisted decision positions (recorded Wide outputs/call counts substituted for inference where applicable). The combined targeted/Wide path was additionally exercised with recorded forecasts and synthetic readouts, including bounded eligibility and delegated receipt checks. These are offline integration and recorded-receipt tests, not new gameplay or live model inference.

The eight live one-decision/recovery tests were skipped because the external `game_projects` laboratory is absent from the supplied snapshot. The actual frozen CUDA model and parent reports were not supplied either. Run the focused tests locally and perform matched one-turn hybrid smoke runs before committing to longer hybrid campaigns. Existing SC09 games need not be rerun merely to repeat these offline checks. A full new-run baseline comparison remains available as a stronger optional acceptance check.

Optional archive tests:

```powershell
$env:SC10A_BASELINE_ZIP = "$env:USERPROFILE\Downloads\SC09-baseline-20261209-135337.zip"
$env:SC10A_NEURAL_ZIP = "$env:USERPROFILE\Downloads\SC08-transformation-trade-audit(2).zip"
python -m pytest -q --confcutdir=tests tests/test_sc10a_experiment.py
```

If either archive path is not available, omit its corresponding environment variable; the optional archive tests will skip. No model calls occur in this test suite. Live hybrid execution must be checked separately.
