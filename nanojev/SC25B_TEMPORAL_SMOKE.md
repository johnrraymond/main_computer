# SC25B — Temporal shim smoke and 20× precheck

**Closed 2026-12-11:** [Live targeting closeout](#sc25b-live-closeout--2026-12-11) records the operator-accepted result and supersedes proposals for a separate SC25C qualification experiment. Earlier sections retain the executable research contract.

Operator-requested bounded research continuation of SC25A. No training, production admission, affix qualification, whitelist change or mathematical-law replacement. Preserve native eligibility, security, initial state, source hashes, raw inference and exact replay. The objective is measurable, coupled strategic differentiation without discarding mathematical competence, not proof of strategic superiority or of a shim's semantic identity.

## Design and settings

Use the resolution-V half fraction of the five two-level temporal switches (Beginning, Middle, Endgame, Short, Long), crossed with 33× and 89× output gain. This is 32 orthogonal configurations (16 at each gain); the five main effects and ten two-factor interactions among the temporal switches are estimable assuming higher-order alias terms negligible. All six factors' main and two-factor contrasts are recorded, without significance claims on a single seed. Historical SC25A calibration is approximately 33 and 51 percentage points of mean probability separation at these gains, not guaranteed authority over answers. The 20× precheck is fixed and independent of the selected game gain.

Supplementary configurations are outside the orthogonal array and must not be included in its contrasts:

- Row 33: all five temporal weights 2.0, gain 33×.
- Row 34: all five temporal weights 2.0, gain 89×.
- Row 35: selected dial values, fixed 20× precheck gain.
- Row 36: selected dial values, selected game gain (default 20×).

The five configurable floating-point strengths default to 1.0, with 0 disabling a channel; `--double-everything` doubles those selected strengths. Gain is separately configurable, not doubled implicitly. Smoke bounds: strengths 0..8, gain 0..1000, finite values only. These are operational bounds, not qualification thresholds. The experimental composition is the mean of active, individually weighted raw channel contrasts relative to their own neutral responses, anchored to the phase-channel neutral. Use an unweighted active-channel denominator so doubling every active dial doubles raw displacement, not just the numerator and denominator together. This doubles readout contrast, NOT the model's residual vector or the guaranteed applied probability shift. Gain, tanh and probability clipping remain distinct. The underlying SC25A donor, residual strength, pinned model and frozen weights remain untouched.

## Game and replay smoke scope

The native game-project source directory is absent from the supplied NanoJev and main-computer source exports. Consequently this runner is explicitly a disposable smoke fixture using the existing SC19E native campaign and replay hooks, SC20C mathematical planner, and SC25A sampling. **No claim of integration with the production game's existing temporal boundary classifier, game-setup screen, or interactive start action.** `--smoke-routing` is mandatory; without it live execution refuses. Three rounds exercise beginning, middle and end once each; short channel supplies the first native forecast checkpoint, long channel supplies the full existing forecast. This is an experimental prompt-routing fixture, not an implementation or replacement of the real game's phase/horizon laws.

One supported eligible pair is sampled per round on each actual trajectory; other decisions use original mathematical scores. Unsupported pairs are recorded. Every sampled pair uses three channels (phase, short, long), five scales 120/110/100/90/80, both answer orders and three neural arms (90 forwards); all 32 orthogonal and four supplemental configurations are computed on those same observations without extra calls. Preserve exact prompt and input identity, raw individual margins, choice mass, neutral restoration, equal-mean operational SC25A readout and separate trapezoidal raw integral. The raw integral is a diagnostic, not an unannounced replacement of SC25A's operative equal-mean rule. Same-state counterfactuals are not alternative closed-loop trajectories. Selected rows are each separately executed from the original state. Each completed three-round run uses 270 query forwards plus two donor captures and two restoration controls; mathematical control uses zero inference.

The default live smoke runs the matched mathematical control, 20× precheck, neutral neural control, all-on rows 16/32, and doubled rows 33/34 (1644 forwards total). `--all` executes the entire L32 plus both doubled rows after the precheck and neutral control (9864 forwards); closed-loop factorial contrasts require all 32 original rows. `--rows` selects a subset. `--precheck-only` executes only the mathematical control and fixed-20× disposable precheck (274 forwards). `--start-game` explicitly authorizes the configured research trajectory after the precheck (548 forwards total). The precheck is always freshly executed with the same seed and dial settings, not a stale receipt. It must complete native replay, preserve game invariants, restore neutral logits and not degrade capital retention relative to the mathematical baseline. A failed/blocked check stops the selected game and subsequent bakeoff; no requirement to improve fleet size or all outcome metrics. A passed check is a smoke gate only, not production authorization or a guarantee about higher gain. The selected research game resets to the original initial state, not the endpoint of the precheck. Actual interactive player start gating remains blocked on the native game source export.

## Commands (from nanojev)

```powershell
# Print settings and design without inference.
& $py -m tools.nanojev_sc25b_temporal_smoke
# Bounded bakeoff including double-all arms, and precheck first.
& $py -u -m tools.nanojev_sc25b_temporal_smoke --run --smoke-routing
# Just the mandatory 20x precheck.
& $py -u -m tools.nanojev_sc25b_temporal_smoke --run --smoke-routing --precheck-only
# Fresh precheck at 20x, then configured disposable game at 33x.
& $py -u -m tools.nanojev_sc25b_temporal_smoke --run --smoke-routing --start-game --beginning 1.0 --middle 1.0 --endgame 1.0 --short 1.0 --long 1.0 --gain 33
```

Add `--double-everything` to the selected settings if desired. All reports, raw predictions, matched initial states, replay records and generated `replay.html` are beneath `runtime/reports/space-captain/SC25B-temporal-smoke/run-*`. Open `replay.html` to inspect actual round outcomes vs the matched baseline, configured weights, precheck status, sampled scales, native/20×/33×/89× and custom-gain readouts, clipping, and the 32-row array plus supplemental rows. Selecting counterfactual rows does not alter the native action log. The page is read-only, not the production game setup UI.

Local verification: 37 focused tests passed across SC24A/C/D, SC25A and SC25B, including mock native campaign receipts and precheck gate success/failure, configurable settings, orthogonality and raw doubled displacement. Actual GPU and native game execution must occur against the operator's checkout; not verified by mock tests.

## SC25B inverse quadratic calibration extension

The 20× disposable precheck remains unchanged. Before admitting any subsequent
research game, fit calibration curves from its frozen paired, five-scale raw
margin receipts. No additional inference, changes to native game laws, model
weights, affix semantics or whitelist. This is output-gain calibration only.
The default smoke checks reference targets of 33 and 51 **percentage points**
of mean absolute plus/minus probability separation, not percentage of decisions
changed or neural authority. Diagnostic mode records unreachable targets and
retains the original 20× configured-game default. Explicit requested targets
must pass or the configured game is blocked.

For each fixed set of user strengths the fit is quadratic in amplification
`x=(gain-origin)/scale`, with coefficients `[c,b,a]` for `c+b*x+a*x*x`.
The sweep spans 0..178×, includes 20/33/89× and uses held-out midpoint
readouts of the same raw margins. A single global least-squares quadratic is
tried first; if inadequate, a bounded local quadratic on three neighboring
training gains is used. Training and midpoint errors must be within tolerance
(default 2 pp), as must the exact nonlinear readout at the inverse gain. No
extrapolation. Record all coefficients, ranks, error measurements, rejected
inversions and nearest sampled responses. A local fit is not a global model.
The sweep and local fitting are inexpensive arithmetic, not independent
neural experiments. Calibration does not depend on doubling model weights.

Five isolated curves: Beginning/Middle/Endgame each have one context; Short/Long
average across the three contexts. Three composed curves: one per phase,
with all configured active channels and the existing averaging law. This
conditions the fit on the current dial strengths rather than claiming a fully
identified six-variable quadratic interaction surface. A new configuration
requires fresh calibration. Independent channel targets are standalone
readout targets; combined outcomes are measured separately, not promised to
match all isolated targets simultaneously. Choose either independent-channel
or composed-phase mode per invocation.

```powershell
# Run precheck and target 33 pp composed separation at each phase, then launch
# only when all three inversions verify.
& $py -u -m tools.nanojev_sc25b_temporal_smoke --run --smoke-routing --start-game --target-pp 33
# Override a specific composed phase (example; will block if unverified).
& $py -u -m tools.nanojev_sc25b_temporal_smoke --run --smoke-routing --start-game --target-pp 33 --target-composed-endgame 51
# Independently calibrate the requested horizon channels; other gains stay
# at the configured --gain (default 20). Combined influence is not guaranteed.
& $py -u -m tools.nanojev_sc25b_temporal_smoke --run --smoke-routing --start-game --target-short 33 --target-long 51
# Fit an existing report with no GPU/model calls. Use --target-* to inspect
# requested inversions; without targets, produce the diagnostic reference curves.
& $py -u -m tools.nanojev_sc25b_temporal_smoke --calibration-report 'C:\path\to\report.json'
```

`--target-beginning`, `--target-middle`, `--target-endgame`, `--target-short`,
`--target-long` set isolated channel targets. `--target-pp` sets the composed
phase target, overridable by `--target-composed-{beginning,middle,endgame}`.
`--calibration-tolerance-pp` adjusts the explicit 2 pp default (0 < value <=10).
The raw strength options and gain remain backward compatible. The report's
`inverseCalibration` and `configuredCalibrationRow` store fitted and effective
values; `calibrationObserved` records new-trajectory measurements and drift.
The replay distinguishes scalar reference sweeps from actual per-channel gains.

A PASS verifies the inverse on the precheck contexts, not generalization. The
configured run starts from the original state; no extra forward passes beyond
existing SC25B counts (548 for precheck plus configured game). The sampled
configured trajectory may coincide with the precheck; it is not a sealed
independent holdout. Drift is reported, not silently recalibrated. Native
phase/horizon routing and the production player gate remain unbound. This is a
bounded research smoke, not operational admission or a change to AI18 policy.

## SC25B live closeout — 2026-12-11

**Disposition: TARGETING_MECHANISM_DEMONSTRATED; research sequence closed.**
Operator decision: the demonstrated ability to target average influence is sufficient
for this work. Freeze the mechanism and evidence; no SC25C calibration-generalization
campaign, full trajectory bakeoff, stronger shim, new training, or semantic
qualification is a prerequisite for closure. This decision does not convert the
receipt's `qualification: false`, `productionAdmitted: false`,
`whitelistModified: false`, or `nativeTemporalBinding: false` to true. Preserve
AI18 method admission and the existing mathematical decision authority unchanged.

### Governing design and retained knowledge

The desired result is distinguishable strategic expression while preserving
mathematical competence, not maximum probability movement, mandatory decision
reversal or superiority over the baseline. A user specifies desired average
influence at a temporal juncture; the fitted second-degree response supplies
output amplification. Short/Long are forecast-horizon channels; Beginning/Middle/
Endgame are temporal channels. Their unequal response is a calibration problem,
not evidence that a channel is strategically better or should be discarded.
Maintain the existing game laws and the coupling of strategic outcomes; the
player does not directly set fleet size or other outcome metrics. The precheck is
fixed at 20×, the initial reference and no-target configured gain are 20×, and
all five raw dial weights default to 1.0. Retain the 33/89× Taguchi brackets and
2× weighted-contrast arms as calibration observations, not recommended universal
gains or mandatory runtime doubling. Doubling all weights is arithmetic contrast
scaling, not an independent doubled neural intervention.

For each context use W=120,110,100,90,80 and both option orders, under neutral,
positive and negative arms. Retain raw oriented margins and local trapezoidal
integrals separately from the operational equal mean of bounded signals.
Neutral-centered gain amplifies the measured channel contrast, not the neutral
margin itself. The response variable is mean absolute opposing-arm probability
separation in percentage points (pp), not a fraction of decisions controlled,
probability of winning, or accuracy. This is a fitted local average; individual
decisions need not meet the target. Keep clipping, common-direction responses,
mathematical score deficits and restoration evidence visible.

For a fixed composition, fit `P(A)=c+b*x+a*x^2`, `x=(A-origin)/scale`, by
least squares. Solve `P(A)=target` only within an adequate fitted domain; use a
verified local quadratic when the global fit fails. Verify the inverse against
the original bounded readout, report unreachable/unverified targets explicitly,
and block configured research execution if an explicitly required target fails.
No new model call is required for the gain sweep or inversion. Preserve the
20× disposable precheck and reset to the identical initial state before the
configured trajectory. Replay the requested, predicted and observed influence,
actual gains, fit domains, errors, clipping and matched baseline outcomes.
Do not reinterpret a same-state gain holdout as independent gameplay validation.

Semantic identity is a separate affix-system problem. Begin with single-word
affixes from the established dictionary, then compose descriptions. Their
behavioral consequences can be measured against mathematical and neutral neural
controls through the retained targeting mechanism. The current shim is an
instrument; no semantic label or dictionary entry is admitted by this result.

### Live receipt

Source: operator-supplied `Pasted text(20261212-053109).txt` (JSON report;
2026-12-12 UTC / 2026-12-11 Pacific). This filename identifies the supplied
export, not a claimed local report directory. Original report and raw replay
receipts remain the evidence authority; this section is their durable summary.

- Supplied report SHA-256: `d274adeca99a2c7e5c4d84ae599c985bb449a5fc475d1e9492157ff1aa721d0f`.
- Model: `Qwen/Qwen3-0.6B`, revision `c1899de289a04d12100db370d81485cdf75e47ca`, CUDA float32, torch `2.14.0+cu126`.
- Directed scenario, seed `62028411`, three rounds, width 4, all dial weights 1.0; mathematical baseline plus rows 35 (20× precheck) and 36 (calibrated game).
- `SMOKE_COMPLETE`; precheck, inverse calibration and configured observation each `PASS`. 548 model calls (274 per neural run); baseline zero; no training.
- Source identity verified byte-for-byte against the delivered calibration patch:
  - `nanojev_sc25b_temporal_smoke.py`: `fb07d1354315a34c2b5510d46a088507d45b96edd2865cc97422962407298f20`.
  - `nanojev_sc25b_calibration.py`: `a79d2add80328e84c50d6de3be2a812b7dfaed07c9da60d470a9d64fe6e70c46`.

| Phase / sampled pair | Reference 20× (pp) | Target (pp) | Inverse gain | Observed (pp) | Error (pp) |
|---|---:|---:|---:|---:|---:|
| Beginning / `T01-A00-X14-Y13` | 7.434065 | 33 | 85.898694887× | 32.998421429 | -0.001578571 |
| Middle / `T02-A01-X0-Y3` | 42.788093 | 33 | 10.999578901× | 32.999123580 | -0.000876420 |
| Endgame / `T03-A02-X16-Y2` | 30.970945 | 51 | 35.123556924× | 50.998965515 | -0.001034485 |

Mean absolute targeting error: **0.001163158 pp**, versus the configured 2 pp tolerance. All three inversions selected local rank-3 quadratics. Coefficients below are in normalized gain coordinates and are conditional on the observed composition, not universal dial constants.

| Phase | Gain domain | Origin | Scale | c | b | a | Max midpoint error (pp) |
|---|---|---:|---:|---:|---:|---:|---:|
| Beginning | 75–100 | 75 | 25 | 28.803037649556 | 9.720134227672 | -0.213147252568 | 0.002938416 |
| Middle | 8–12 | 8 | 4 | 27.997932435915 | 7.307737418011 | -0.849956244897 | 0.000876592 |
| Endgame | 33–45 | 33 | 12 | 48.437924062060 | 14.731296124701 | -1.431206163816 | 0.000910570 |

The configured trajectory repeated the same three decision contexts and their raw
observations. Each executed run retained continuous capital, zero capital-loss
checkpoints, zero overrides, all round invariants, zero invalid actions, and 57
replay transitions. Both restoration checks in each neural run had exact zero
logit delta. All three state hashes matched the mathematical control for both
runs. The three selected configurations had five-of-five requested opposition;
Middle clipped the negative arm. The 32 orthogonal configurations and two
supplementary doubled configurations were scored on common states, not each
executed as separate campaigns. Final subject metrics were identical:
fleet 13 (round sequence 15/11/13), territory 6, population 80, capacity 7,
legitimacy 77, technology 1, inventory 298, credits 163, unrest 0, damage 1,
active routes 3 and pacts 1. This establishes preserved observed competence
on this fixture; it does not establish changed choices, strategic improvement
or superiority, nor independent generalization. The full multivariate quadratic
interaction surface was not identified; the admitted targeting mechanism is the
conditional scalar response per isolated channel or composed phase.

### Frozen reproduction and scope

Use the existing SC25B runner; do not rerun solely to reconfirm closure.
For future application-specific use the live reproduction command is:

```powershell
& $py -u -m tools.nanojev_sc25b_temporal_smoke --run --smoke-routing --start-game --target-pp 33 --target-composed-endgame 51
```

The smoke fixture uses one sampled pair per round, explicit three-round phase
routing and forecast checkpoints 1 / 1..4, not the production game's native
phase/horizon dispatch. It demonstrates configurable targeting before the
research game, not an installed production Start Game gate. Native binding,
independent-state validation and semantic composition are retained limitations,
not newly authorized work or barriers to the operator's documentation closeout.
If a later application needs different coverage or native integration, scope that
work to the application and reuse this record rather than reopening qualification of the demonstrated
targeting mechanism. Keep the mathematical baseline, raw margins and replay
contract intact. No runtime or whitelist changes are made by this closeout.


### Application integration

The settled SC25B mechanism is consumed by [SC25 calibrated game smoke campaigns](SC25_GAME_SMOKE.md). This is application work, not a reopening of calibration qualification. The campaign runner retains the mandatory 20× precheck and produces longer independently executed mathematical and neural trajectories and comparative replay readouts.

### Continuing application calibration — 2026-12-11

See [first completed integrated campaign](SC25_GAME_SMOKE.md#first-completed-integrated-campaign--2026-12-11-pacific)
for the live evidence and governing application readout. The settled local
quadratic targeting mechanism is not a settled universal calibration. In the
six-round game, pooled sampled separation was 50.288/13.277/35.914 pp against
33/33/51 pp requested, despite the verified three-context precheck. The
calibration weakness is therefore a continuing responsibility of gameplay
instrumentation and future calibration refinement. Ordinary campaigns supply
new raw decision contexts for that purpose; preserve the evidence, measure
transfer error and feasibility, and retain user-targeted average influence.
No new qualification phase, change to the frozen SC25B code or whitelist,
or automatic recalibration is implied by this documentation update.

### SC26A stage-specific application evidence — 2026-12-12

[SC26A live smoke closeout](SC26A_EXECUTION_SMOKE.md#live-smoke-closeout--2026-12-12-pacific)
reuses the frozen same-context quadratic inverse and demonstrates independently
selectable activity and execution-parameter expression. At common targets
33/33/51 pp, strategic-only gameplay observed 52.32/27.27/50.38 pp (12/11/10
pairs), and execution-only observed 54.43/11.83/33.70 pp (8/4/7 pairs).
Combined strategic observed 51.32/31.25/56.21 pp (12/8/11 pairs), and combined
execution 52.90/11.25/35.84 pp (9/6/7 pairs). These are sampled gameplay means,
not independent calibration sets, and demonstrate continuing transfer error
rather than a failed precheck inverse. The gain is shared across both stages;
there is no implemented independent stage or institution calibration. Keep
stage, conditional activity and anchor, eligible set and coverage alongside
the existing raw observations in ordinary gameplay evidence. Do not infer
universal stage sensitivity or force every decision to meet the average target.
No changes to the frozen targeting code, coefficients or whitelist, and no
new qualification, are authorized by this documentation closeout.
