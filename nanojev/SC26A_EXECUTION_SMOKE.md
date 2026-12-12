# SC26A — Strategic and execution expression smoke

Research-only application of the demonstrated SC25 machinery. See [SC25 game smoke](SC25_GAME_SMOKE.md) and [SC25B calibration](SC25B_TEMPORAL_SMOKE.md). No faculty requalification, training, new game laws, or whitelist changes. Semantic affixes and civilization composition remain deferred.

## Contract

Four matched campaigns start from one native initial state. The mathematical control has no inference. Strategic expression samples the best mathematical representative of each eligible native action kind against the global incumbent. Execution expression compares same-kind finalists against the best mathematical order of the selected kind. Combined expression performs these two stages sequentially, re-anchoring the second stage if the selected kind changes. The native action kind (`orders[i].k`) is the smoke definition of activity; no semantic grouping or new abstract objective is inferred. A different action kind is a strategic change; an override within the chosen kind is an execution change. In strategic-only mode the final order is the best mathematical order conditional on the selected kind. In execution-only mode the original kind is immutable.

All candidates originate in the unchanged mathematical eligible frontier and security frontier. The restricted comparison detail used by the incumbent-based SC24C/SC25A projection preserves original in-family scores, observations and forecasts; scores outside the comparison scope are capped below its anchor solely for the projection's global-maximum check. This temporary view is never executed. The original mathematical scores and eligibility remain the source of truth, and only the final selected score is promoted using the existing SC19E scorer interface. No extra actions are authorized. Each round still has eighteen native orders and one tick; six subject institutions are expressive and rivals retain the existing opponent policy. No additional persistent executor or game authority.

A missing supported alternative retains the relevant mathematical anchor. Disabled stages and zero phase targets bypass inference and use mathematics, rather than neutral neural preference. `neutral` is an explicitly selectable neural arm, not equivalent to off. Positive/negative arms are experimental dispositions, not semantic personalities. Per-institution stage arms are independent; calibration targets and temporal dials remain shared. Combined mode can use two batteries per activation; both stages use the frozen SC25B phase gain, not separately calibrated or additive percentage budgets. Report measured drift separately by stage, institution and phase. No claim of independent targeting across stages.

## Run

From `nanojev` with the established NanoJev Python environment:

```powershell
& $py -u -m tools.nanojev_sc26a_execution_smoke --run --smoke-routing --turns 6
```

Omit `--run` to preview the plan without inference. Defaults: seed 62028411, directed, 6 rounds, native width 4, target 33 pp Beginning/Middle, 51 pp Endgame, all five dial weights 1.0, mandatory 20x precheck. All six roles default to `plus,plus`. One highest-scoring supported challenger per enabled stage by default. `--pairs-per-decision 0` examines all supported stage candidates; 1–4 caps each stage independently. The default upper bound is 13,246 model calls including the precheck and restoration (actual depends on available alternatives). The runner reuses the original precheck and quadratic inverse; a failed gate stops configured gameplay.

Example independent institution controls (strategic arm, execution arm):

```powershell
& $py -u -m tools.nanojev_sc26a_execution_smoke --run --smoke-routing --turns 6 --institution military=off,minus --institution commerce=plus,off
```

Repeated `--institution ROLE=STRATEGIC,EXECUTION` is permitted for distinct roles; roles ruler, industry, military, civic, intelligence, commerce. Each arm is off, plus, minus or neutral. Mode restrictions take precedence over these settings. `--target-pp` sets default beginning/middle; override any phase with `--target-composed-beginning`, `--target-composed-middle`, `--target-composed-endgame`. To turn all phases off, explicitly set `--target-pp 0 --target-composed-endgame 0`. Existing dials, seed, scenario, device, threads, tolerance and duration controls retained.

## Evidence and acceptance

The runner writes `runtime/reports/space-captain/SC26A-execution-smoke/run-*/report.json` and `replay.html` (exact paths printed). Native replay receipts, original scores, raw sampled contexts/logits, pair observations, stage anchors, conditional mathematical choice, executed order, activity family, expression category, unsupported/budget-omitted coverage and restoration stay in the run directory. The replay shows all four trajectories, subject/rival metrics, phase targets and observed separation, per-institution counts and stage separation, per-decision stage arms and alternatives, pair details and native transitions. Each stage uses the existing 90-call battery. The report includes per-phase/per-institution stage-specific separation, not just pooled averages. The baseline is compared against the archived SC25 six-round state hashes only if seed/scenario/horizon and complete recorded native and mathematical source fingerprints match. Otherwise the matched mathematical control is used and archived parity is explicitly not applicable.

Structural checks enforce eligibility, security frontier, activity preservation in execution mode, conditional mathematical execution in strategic mode, original action budget, native tick invariants and override accounting. SC25's restoration tolerance remains 1e-5; actual logit differences are recorded. `smokeChecks` distinguishes observed strategic/execution overrides from `NOT_OBSERVED`; lack of an override is not a structural failure and does not prove expressive capability. Capital loss, score deficit, calibration drift and strategic quality are observations, not suppressed. No semantic claims follow from these controls.

## Patch verification

37 focused tests passed in the supplied source export, using the existing archived decision fixture and mocked native campaign/reader. Includes original SC25 regressions, conditional re-anchoring, stage restrictions, independent arm configuration, zero-target/off bypass, 4-campaign orchestration and replay. Native game/GPU execution is not available here; real six-round smoke remains to be run by the operator. The native phase classifier remains absent from the export: explicit research thirds and checkpoint prompt routing only. Direct file navigation was blocked in the test environment; Chromium HTML-content navigation exercised campaign/round/metric/polity/decision controls. No production admission.
