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

37 focused tests passed in the supplied source export, using the existing archived decision fixture and mocked native campaign/reader. Includes original SC25 regressions, conditional re-anchoring, stage restrictions, independent arm configuration, zero-target/off bypass, 4-campaign orchestration and replay. Native game/GPU execution was unavailable during patch verification; the subsequent operator run is recorded in the live closeout below. The native phase classifier remains absent from the export: explicit research thirds and checkpoint prompt routing only. Direct file navigation was blocked in the test environment; Chromium HTML-content navigation exercised campaign/round/metric/polity/decision controls. No production admission.

## Live smoke closeout — 2026-12-12 (Pacific)

**Disposition: SC26A smoke objective fulfilled; research application evidence closed.**
The operator's completed `nanojev.sc26a.execution-smoke.v1` report records
`SIMULATION_COMPLETE`, directed scenario, seed 62028411, six rounds, width four,
all five temporal/horizon weights 1.0, one supported challenger per enabled stage,
and all six subject institutions configured `plus,plus` subject to the mode gate.
The two rival civilizations retain the existing opponent policy. The model is
`Qwen/Qwen3-0.6B`, revision `c1899de289a04d12100db370d81485cdf75e47ca`, CUDA
float32. The 20× precheck and same-state conditional quadratic inversion passed.
This closes the smoke, not faculty qualification, semantic personality validation,
production admission or a whitelist change. No new run is required solely for closure.

Evidence identity: the supplied JSON report (`Pasted text(20261212-173548).txt`)
SHA-256 `4a24c2c25cb941b11ba0b1f16ad81190b9dec5fd6e87334b65c944f20ebef072`.
Recorded SC26A runner SHA-256 `fa7f368f6b78bf37967887546d50271434020a2968b6277676fb9df1048e1fb7`
matches the delivered SC26A patch. Preserve the original report, native source
fingerprints, raw pair observations and replay receipts under the documented run
path. The report contains recorded smoke checks and per-round hashes; this
closeout independently recomputes decision counts and totals from the report but
is not a new native execution or a replay-receipt revalidation.

### Structural evidence

| Check | Math | Strategic | Execution | Combined |
|---|---:|---:|---:|---:|
| Campaign completed | Yes | Yes | Yes | Yes |
| Activity/execution boundary | n/a | PASS | PASS | PASS |
| Action budget | Control | PASS | PASS | PASS |
| Native round invariants | PASS | PASS | PASS | PASS |
| Neural restoration | n/a | PASS | PASS | PASS |
| Invalid actions | 0 | 0 | 0 | 0 |
| Capital loss checkpoints (subject) | 0 | 0 | 0 | 0 |
| Replay transitions | 114 | 114 | 114 | 114 |
| Subject activity changes | 0 | 3 | 0 | 4 |
| Subject execution changes | 0 | 0 | 11 | 11 |
| Distinct overridden subject orders | 0 | 3 | 11 | 15 |

Archived mathematical baseline comparison: PASS. Each campaign retains 18
orders plus one tick per round. There are 36 subject institutional activations
per campaign; 108 subject decision records in the three expression campaigns.
All six restoration controls report exact zero maximum logit delta. All four
campaigns have continuous subject capital retention. These are structural and
observed results, not a guarantee of strategic security. Independently selectable
institution arms are implemented and covered by the earlier regression tests;
this live run used common plus settings, not six isolated institution experiments.

### Expression coverage and local score cost

| Mode | Strategic pairs | Execution pairs | No strategic alternative | No execution alternative | Unsupported pairs | Supported but omitted | Local deficit sum |
|---|---:|---:|---:|---:|---:|---:|---:|
| Strategic | 33 | 0 | 3 | disabled | 11 | 14 | 0.010364019502 |
| Execution | 0 | 19 | disabled | 17 | 0 | 15 | 0.000459095940 |
| Combined | 31 | 22 | 5 | 14 | 11 | 32 | 0.003277132588 |

105 sampled gameplay pairs (64 strategic, 41 execution); each uses 90 model
calls. Model calls including restoration: strategic 2,974, execution 1,714,
combined 4,774; mandatory precheck 274; total 9,736 of the 13,246 estimated
maximum. Four campaigns produced 456 replay transitions (excluding precheck).
A comparison is not a distinct independent state, especially when two stages
occur during one activation. No-alternative counts are not failed inference and
must not be interpreted as lack of personality or intelligence.

| Institution | Strategic-only activity changes | Execution-only parameter changes | Combined activity changes | Combined parameter changes |
|---|---:|---:|---:|---:|
| Ruler | 0 | 0 | 3 | 0 |
| Industry | 2 | 0 | 1 | 1 |
| Military | 0 | 2 | 0 | 1 |
| Civic | 1 | 5 | 0 | 6 |
| Intelligence | 0 | 3 | 0 | 2 |
| Commerce | 0 | 1 | 0 | 1 |

The execution-only run changes Civic relief destinations five times, Military
recruitment locations twice, Intelligence reconnaissance targets three times,
and a Commerce route once. Ruler had no supported same-kind pair in this run;
Industry sampled one execution pair without an override. This is coverage of
the current action space, not a comparative rating of institutions. Strategic-only
activity changes were Industry wait → expand (rounds 2 and 6) and Civic
wait → relief (round 6). The combined run also demonstrates conditional
re-anchoring when activity changes. These are observable execution preferences,
not established affix meanings or persistent semantic personalities.

### Final subject state and world consequences

| Metric | Math | Strategic | Execution | Combined |
|---|---:|---:|---:|---:|
| Territory | 6 | 6 | 5 | 5 |
| Fleet | 14 | 15 | 11 | 9 |
| Population | 80 | 80 | 69 | 70 |
| Capacity | 7 | 10 | 5 | 6 |
| Effective capacity | 7 | 9 | 4 | 5 |
| Technology | 3 | 3 | 3 | 2 |
| Energy | 171 | 165 | 6 | 2 |
| Inventory | 350 | 341 | 177 | 159 |
| Credits | 118 | 108 | 140 | 120 |
| Legitimacy | 100 | 100 | 98 | 100 |
| Unrest | 0 | 0 | 5 | 0 |
| Active routes | 6 | 6 | 4 | 5 |
| World shortages | 23 | 26 | 23 | 32 |
| World production | 740 | 737 | 658 | 651 |
| World captures | 0 | 0 | 3 | 3 |
| World blocked routes | 4 | 5 | 9 | 10 |
| World attrition | 7 | 8 | 6 | 8 |

World metrics are accumulated across all civilizations, not subject-only losses.
Strategic-only expression preserved the subject territory/population and increased
fleet and productive capacity relative to control, while consuming more credits
and ending with slightly lower reserves. This is a mixed outcome, not proof of
superiority. Execution-only retained the mathematical activity at each of its
own visited states, yet ended with one fewer territory, eleven fewer population,
energy 6 versus 171 and effective capacity 4 versus 7. Its cumulative local
mathematical score deficit was about 22.6 times smaller than strategic-only.
Combined ended with energy 2 and fleet 9. The changes to later mathematical
activity choices are endogenous consequences of changed states; activity
preservation is conditional on each current state, not equality of the entire
activity sequence to the control. The run does not isolate which individual
parameter change caused the downstream losses or establish universal effects.
A small local deficit or an unchanged activity is not a long-horizon safety bound.

### Calibration transfer evidence

The requested quantity is mean absolute plus/minus probability separation in
percentage points (pp), not the percentage of decisions overridden or probability
of strategic success. The three-context precheck inverse measured 32.998421,
32.999124 and 50.998966 pp at gains 85.898694887, 10.999578901 and 35.123556924.
Same-context inversion passes the 2 pp tolerance. The live stage populations
are different; the measured gameplay transfer is below. Counts in parentheses
are sampled pairs, not all institutional activations.

| Phase | Target pp | Strategic-only S | Execution-only E | Combined S | Combined E |
|---|---:|---:|---:|---:|---:|
| Beginning | 33 | 52.32 (12) | 54.43 (8) | 51.32 (12) | 52.90 (9) |
| Middle | 33 | 27.27 (11) | 11.83 (4) | 31.25 (8) | 11.25 (6) |
| Endgame | 51 | 50.38 (10) | 33.70 (7) | 56.21 (11) | 35.84 (7) |

Beginning overshoots in all enabled stages; Middle undershoots; Endgame
strategic is near or above target, while execution undershoots materially.
Stage, institution, phase, state and action-family sensitivity remain confounded
in these finite samples. Independent arms do not imply independently calibrated
influence. Record stage as part of the continuing gameplay calibration corpus
and retain both anchors and the conditional candidate set. Preserve original
SC25B inversion; do not treat these gameplay transfer errors as a failure of
its local fit. Future stage-aware, institution-aware targeting is application
work, not implemented or authorized as a new qualification by this record.

### Architectural readout and extension boundary

1. Institution denotes the authority and objective, not the personality.
   Mathematics retains the evaluation of complete legal orders and their
   predicted consequences. Strategic expression selects among eligible native
   activity representatives; execution expression selects among eligible
   same-kind orders relative to the conditional mathematical anchor. These
   are two expression boundaries, not two independent execution engines.
2. Both stages resolve to one authorized native order. Do not add turns,
   resources, objective functions or transition authority merely to express a
   personality. The mathematical bypass, eligibility and security frontier,
   original score evidence, action budget, invariants and replay remain binding.
3. Execution parameter choices can materially alter later strategic conditions.
   Preserve local score deficits and strategic trajectory measures separately.
   Do not infer safety from same-kind selection, low score deficit or capital
   survival in one run. Relative power, resource continuity and recovery matter.
4. Existing action kinds are the smoke classification, not a universal semantic
   decomposition. New activity families or mechanics require their own native
   legality, consequence and forecasting support. No new native decision point,
   persistent multistage executor integration or game mechanic was demonstrated
   here. Reuse established execution authority rather than duplicate it.
5. The independent institution/stage configuration is available for gameplay
   experiments. Semantic affix assignment, persistent institutional character,
   and compositional civilization design remain deferred. The player determines
   what makes the game interesting; these observed trajectories are evidence,
   not an optimization target or proof of interestingness.

Limitations: one seed, six rounds, one subject polity, common plus settings,
limited sampled finalist coverage, shared gain coefficients, explicit research
thirds and checkpoint prompt channels instead of native temporal dispatch.
No independent held-out gameplay calibration, production integration or universal
competence claim. SC26A is closed at the requested smoke-test scope; subsequent
ordinary gameplay may reuse the mechanism and accumulate evidence without
reopening its structural smoke merely to repeat this result.

## Playable research application

[SC26A Play / Replay](SC26A_PLAY_UI.md) exposes this same smoke architecture as a local interactive game. It retains the mandatory precheck, original eligible/security frontier, native action budget, matched mathematical control and receipt-based replay. Player orders are recorded separately from AI strategic and execution expression. The existing four-arm smoke remains unchanged.
