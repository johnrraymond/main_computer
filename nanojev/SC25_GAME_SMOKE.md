# SC25 — calibrated Space Captain smoke campaigns

Application integration of the demonstrated SC20 relative mathematical intelligence and SC25A/B paired neural expression. See [the frozen calibration closeout](SC25B_TEMPORAL_SMOKE.md). This is not SC25C qualification, new training, whitelist admission, or production game integration.

## Execution

From the repository root install the SC25 game smoke patch using `new_patch.py`, after the SC25B temporal, quadratic-calibration and documentation closeout patches. From `nanojev/`:

```powershell
& $py -u -m tools.nanojev_sc25_game_smoke --run --smoke-routing --turns 6 --arms plus minus --target-pp 33 --target-composed-endgame 51
```

Omit `--run` to print the execution plan. The above runs the mandatory 20× precheck and frozen inverse calibration, then a matched six-round mathematics-only control and two independently executed neural trajectories (positive and negative arms). Both neural games begin at the same original state, not at the endpoint of the precheck. They use the calibrated gains throughout play and measure achieved influence without changing gains retrospectively. Failure of the precheck or requested calibration blocks configured play. Gameplay results do not constitute a new admission test.

Default seed 62028411, scenario directed, six rounds, width four, both arms, five dial weights 1.0, default target 33 pp in each phase. The command above explicitly sets endgame to 51 pp, matching the demonstrated SC25B targets. `--beginning`, `--middle`, `--endgame`, `--short`, `--long` set the underlying dial strengths; `--target-pp` and `--target-composed-{beginning,middle,endgame}` specify composed probability-separation targets. `--turns` accepts 3–30, `--arms plus` selects a single trajectory, `--arms plus minus neutral` adds a neutral trajectory. `--seed` and `--scenario` are configurable; a different scenario may have an unreachable precheck target. No substitute gain is silently selected.

The default inference budget is one highest-scoring supported challenger against the mathematical incumbent per institutional decision, rather than one comparison per round. `--pairs-per-decision 2` increases that budget; `--pairs-per-decision 0` examines all supported finalists and has no fixed pair-count ceiling. Six rounds with two arms and the default budget require at most 6,762 model calls, including the 274-call precheck and two restoration controls per trajectory. Unsupported and budget-omitted pairs are recorded distinctly. Every sampled comparison uses the existing 3 channels × 5 scales × 2 orderings × 3 intervention arms; the SC25A strongest strict pairwise challenger rule chooses among sampled alternatives. No candidate outside mathematical eligibility or the security frontier can be promoted. No alternate forecasting law or learned head is introduced.

## Replay

Open `runtime/reports/space-captain/SC25-game-smoke/run-*/replay.html` for a local read-only comparison of actual executed trajectories. The runner prints the exact path. The replay shows subject and rival metrics, round-by-round changes versus mathematics, phase targets, calibrated gain and observed average separation, sampled decision coverage, overrides, deficits, clipping, raw five-scale margins and bounded probabilities, and native actions/ticks. All predictions, contexts, decisions and original game replay records remain in the report directory. The native campaign verifies its own exact action replay before returning. The replay HTML is a companion, not a game-law implementation.

## Scope

The exported repository does not include the native game-project phase/horizon source. Explicit research thirds and SC25B forecast checkpoint routing are therefore used with `--smoke-routing`; this does not modify the player's native Start Game gate. The three-round precheck retains SC25B's original routing. Targeting is calibrated locally and may drift in subsequent states. Drift is measured, not treated as proof of a failed or improved strategic faculty. The positive and negative arms are retained experimental dispositions, not semantically qualified affixes. No G1/object-only or excluded strategic substitution head is introduced into this game. All production and whitelist boundaries remain intact.

Verification in the patch preparation environment: 29 focused regression tests passed (including mocked native boundary, real calibration/sampler orchestration and fail-closed precheck), and Chromium rendered a mocked six-round comparative replay with arm/round/metric/polity navigation and five-scale detail without JS errors. The first operator-executed native campaign/GPU smoke is recorded below; production integration remains outside this scope.

## First completed integrated campaign — 2026-12-11 Pacific

Evidence: operator-supplied `Pasted text(20261212-065909).txt`, JSON schema
`nanojev.sc25.game-smoke.v1`, status `SIMULATION_COMPLETE`. Export SHA-256:
`83a20436f0e185ec23365896290d3f3ec1407648c7078c3349ad75ae0a39a214`.
The report's `nanojev_sc25_game_smoke.py` hash matches the delivered runner
(`83f1d75b371a0b12b9dcedccf0cf65f46f9b7e26d4f3397e7b46b390037a352e`). The SC25B runner
and calibration hashes also match the frozen closeout. Model Qwen/Qwen3-0.6B,
revision `c1899de289a04d12100db370d81485cdf75e47ca`, CUDA float32, torch
2.14.0+cu126. Seed 62028411, directed, width 4, six rounds, one supported
challenger per decision, all five strengths 1.0. Composed targets 33/33/51 pp.

20× precheck PASS; local inverse calibration PASS (three contexts). Three
matched campaigns COMPLETE, 114 replay transitions each, zero invalid actions,
all recorded round invariants true. All four neural restoration checks have
zero logit delta. Total 6,132 model calls: 274 precheck, 2,794 positive, 3,064
negative, zero mathematics. No training, whitelist change or production admission.
Completion does not imply strategic success or a passed gameplay calibration test.

### Targeting and realized influence

| Phase | Target pp | Gain | Positive pp | Negative pp | Pooled pp | Pooled error pp |
|---|---:|---:|---:|---:|---:|---:|
| Beginning | 33 | 85.898695× | 49.812 | 50.764 | 50.288 | +17.288 |
| Middle | 33 | 10.999579× | 12.988 | 13.509 | 13.277 | -19.723 |
| Endgame | 51 | 35.123557× | 39.117 | 32.977 | 35.914 | -15.086 |

Pooled values weight sampled comparisons equally, not arms equally; these are
descriptive observations, not independent replicates (the trajectories share
initial contexts). The mean separation is the absolute difference between the
aggregated plus and minus bounded choice probabilities, not the executed arm's
individual displacement, fraction of choices changed, or strategic quality.

| Arm / phase | Decisions | Sampled pairs | Overrides | Clipped pairs | Five-scale opposition |
|---|---:|---:|---:|---:|---:|
| plus / beginning | 12 | 12 | 6 | 5 | 11 |
| plus / middle | 12 | 8 | 3 | 3 | 8 |
| plus / endgame | 12 | 11 | 6 | 4 | 11 |
| minus / beginning | 12 | 12 | 0 | 4 | 10 |
| minus / middle | 12 | 10 | 2 | 3 | 10 |
| minus / endgame | 12 | 12 | 0 | 4 | 11 |

Overall: 65 sampled comparisons across 72 institutional decisions; 61/65
five-scale requested opposition; 23/65 clipped pairs; 17/72 overrides.
Positive: 13 unsupported pairs, 57 unexamined supported pairs. Negative:
9 unsupported pairs, 60 unexamined supported pairs. These omissions are distinct
from unchanged sampled decisions and must remain visible. Coverage is not
representative by construction; the current sampling prioritizes a finalist.

### Strategic outcomes

| Final subject metric | Mathematics | Positive | Negative |
|---|---:|---:|---:|
| territory | 6 | 5 | 5 |
| fleet | 14 | 9 | 12 |
| population | 80 | 70 | 50 |
| capacity | 7 | 6 | 6 |
| effectiveCapacity | 7 | 5 | 6 |
| technology | 3 | 2 | 3 |
| inventory | 350 | 159 | 341 |
| credits | 118 | 120 | 115 |
| legitimacy | 100 | 100 | 100 |
| loyalty | 71.5 | 75.5 | 71.5 |
| damage | 1 | 2 | 0 |
| Energy | 171 | 2 | 176 |
| World captures | 0 | 3 | 1 |
| World shortages | 23 | 32 | 24 |
| World attrition | 7 | 8 | 7 |
| World invalid | 0 | 0 | 0 |
| World populationLost | 0 | 0 | 0 |
| Continuous capital | Yes | Yes | No |
| Capital loss checkpoints | 0 | 0 | 34 |
| Overrides | 0 | 15 | 2 |
| Summed local mathematical score deficit | — | 0.003277132588 | 0.000424481553 |

The positive arm first changes four institutional decisions in round 1, then
two in round 2. Its subject territory sequence is 6/6/5/6/5/5; fleet
15/13/12/11/9/9; energy 115/113/38/107/6/2. It experiences territorial loss,
recovery, renewed loss and severe resource depletion while retaining capital
and political stability. The negative arm matches the mathematical state
through round 2; in round 3 military changes `recruit:5:-1::` to
`recruit:1:-1::` (local score deficit 0.000252631491); in round 4 ruler changes
`research:0:-1::` to `reform:0:-1::` (0.000171850063). By round 5 the negative
trajectory loses its capital, recording 34 capital-loss checkpoints overall.
The subject's reduced population is a change in territorial control, not
recorded population deaths (world populationLost is zero). Exact causality
between either individual substitution and capital loss is not isolated by
this run; matched counterfactual branches would be needed for that claim.

### Architectural readout and continuing calibration responsibility

The mathematical planner supplies candidates, relative scores, eligibility
and security constraints; neural expression may select among eligible
finalists. It does not acquire unrestricted decision authority. The 20×
precheck is a local admission check, not a safety guarantee for later states.
In particular, capital loss with tiny local deficits demonstrates that current
local candidate/security constraints are not a proof of long-horizon regime
security. Preserve this negative result, do not silently suppress it or
relabel a completed simulation as a strategic PASS.

The SC25B conditional quadratic inverse is demonstrated and retained. Its
three-context precheck is not representative of the decision distribution of
longer games. Both arms overshoot Beginning and undershoot Middle and Endgame;
this is consistent with systematic context/role sensitivity and distribution
shift, not evidence that a channel should be discarded. A single seed does
not isolate causes or prove the pattern universal. The current fixture uses
research thirds and checkpoint prompts, not the native temporal classifier.
Calibration weakness is ongoing application evidence, not a new standalone
qualification campaign or a reason to undo SC25B closure.

Architectural responsibilities for subsequent application work (not implemented
by this documentation):

1. Retain the mandatory 20× reference precheck, fixed recorded dial settings,
   bounded quadratic inversions, explicit unreachable-target handling, and
   the distinction between raw neural contrast, gain, bounded separation and
   actual decisions. Keep fit coefficients, domains, residuals and revisions.
2. Treat ordinary gameplay as the accumulating calibration corpus. Record
   phase, horizon, role, objective, decision family, state/pair identity,
   mathematical margin, raw five-scale paired samples, active weights,
   requested target, gain, achieved separation, clipping and coverage. Preserve
   original replay evidence and source/model identities. Do not count repeated
   same-state gain sweeps or repeated arm observations as independent states.
3. Refit the conditional second-degree response using accumulated representative
   contexts; evaluate prediction on held-out states/campaigns, with sampling
   coverage and weighting explicit. Retain per-phase/role stratification where
   supported, and distinguish interpolation error from population transfer error.
   Use saved raw observations for arithmetic gain sweeps where applicable;
   no extra inference merely to rescale a saved sample. Do not claim a full
   multivariate quadratic is identified by the existing conditional curves.
4. Keep future gain updates versioned and observable, with a clear calibrated
   domain, target feasibility and clipping readout. The current runner freezes
   phase gains within a campaign; adaptive or between-campaign recalibration
   is a prospective application decision, not a currently implemented feature.
   Do not force every local decision to equal the desired mean or adjust past
   replay records. The user's requested average remains the control objective.
5. Separate influence calibration from gameplay evaluation. Record divergence,
   local deficits, persistence of character, relative power, resource constraints,
   capital retention, recovery and rival adaptation. A large displacement or
   override count is not a measure of intelligence or interesting gameplay.
   Local competence and global strategic viability require separate readouts.
6. Preserve semantic meaning for the affix system; positive/negative arms do
   not establish dictionary semantics. Native UI/phase/horizon integration
   and production qualification remain outside the current research runner.

### Gameplay research objective

Find where the game becomes interesting: consequential choices, distinct
viable strategies, emergent competition, persistent character and meaningful
surprises without arbitrary incoherence. The first integrated run demonstrates
closed-loop differentiation, not a calibrated threshold of interestingness.
Small local substitutions may matter far more than override counts. The player
is the authority on interestingness; outcome metrics and replay comparisons
provide evidence, not a substitute objective. The ongoing simulations are the
research vehicle; no additional isolated SC25C qualification is authorized by
this record. Lower/intermediate targets, additional seeds and alternative
compositions may be explored through ordinary game experiments as needed.

## SC26A application extension

[SC26A execution smoke](SC26A_EXECUTION_SMOKE.md) separates strategic activity selection from conditional execution-parameter selection, using the same mathematical frontier, native order dispatch, calibrated pair sampler and replay. It does not reopen SC25B or add a second execution authority. Per-institution expression arms and four matched campaign modes are research controls; semantic personalities and independent stage calibration remain future application work.

### SC26A live architectural closeout — 2026-12-12

See [SC26A live smoke closeout](SC26A_EXECUTION_SMOKE.md#live-smoke-closeout--2026-12-12-pacific).
The completed four-campaign experiment preserved the archived mathematical
baseline, native action budget, activity/execution boundaries and invariants.
Strategic-only changed three activity selections, execution-only changed eleven
same-kind parameter selections, and combined changed four activities and eleven
execution selections. All four retained subject capital; zero invalid actions.
Execution-only incurred local deficit 0.000459095940 versus strategic-only
0.010364019502, yet ended with territory 5 and energy 6 versus control 6 and
171. Preserve this as evidence that execution preferences can have strategic
consequences even under an unchanged mathematical activity boundary. Neither
local score cost nor boundary preservation is a safety guarantee. Stage-specific
calibration transfer is ongoing: shared precheck gains did not deliver equal
average separation across strategic and execution populations. The existing
calibration corpus and replay contract now need to retain the expression stage,
conditional mathematical anchor, activity and eligible same-kind alternatives.
This is a documented application responsibility, not a new qualification or
implemented adaptive calibration. SC26A smoke is closed; semantic affixes and
civilization composition remain deferred.
