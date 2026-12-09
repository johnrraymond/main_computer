# GS04B3D2 — General geometric strategic composition

## Research question

Can a domain-neutral mathematical composition architecture combine conventional
utility, geometric interdependence, bottleneck resilience and neural geometric
judgments better than the individual sources? Does the resulting mathematical
coordinator transfer to different numerical environments without refitting?

Space Captain is a measurement environment, not the definition of intelligence.
This tranche neither modifies gameplay nor proposes a universal game utility.
It preserves every legal action and the existing observation boundary.

## Evidence and lineage

GS04B3C established strong retrospective utility optimization by multidomain
composition. GS04B3D found direct forecast utility optimization stronger still
(mean regret 0.1559167 versus AB 1.8786667 across 24 commerce positions).
GS04B3D1 repaired degeneracy caused by zeros in terminal geometric and
minimum-based representations. The four repaired probes passed the discrimination
screen on all 24 positions. On four matched positions, Wide geometric scalar
pair accuracy was 0.6212643 against privileged conditional continuation,
0.6553179 against the identical forecast representation. This is evidence of
relative numerical discrimination, NOT evidence that neural fusion beats direct
mathematics. The neural question used already-computed panels, not raw products.

The repaired geometry and bottleneck both reached mean population regret 0.25
versus AB 0.7916667 on 24 positions, while sacrificing original strategic utility.
The appropriate next experiment is composition, not new inference or training.

Required report roots beneath runtime/reports/space-captain-sc08b:

- GS04B-focused-advisors-01
- GS04B3-learned-forecast-gameplay-01
- GS04B3A-logistics-audit-01
- GS04B3B-logistics-advisor-01
- GS04B3C-commerce-coordination-01
- GS04B3D1-representation-repair-01

The exact B3D1 plan hash is
`31594a90807bdca271b8d10a41663677becfd04f9af71fae73f065214add1441`.
The runner uses the existing archive verification and locking authorities,
validates plan and source hashes, sealed assessment and capture receipts,
reconstructs the complete candidate set from the audited traces, and reproduces
historical AB, mathematical objective and selected neural score vectors and
choices. It verifies 428 committed historical model calls. It will reject missing
or drifting receipts rather than regenerate neural scores or silently change
the deck. The original source reports and executable laws are not rewritten.

## Separation of responsibilities

`tools/strategic_composition.py` is a numerical library with only a NumPy
dependency. It has no import from the game, no role or resource labels, and no
model loading. The Space Captain adapter in `tools/nanojev_sc08b_gs04b3d2.py`
reconstructs the existing domain-specific faculty definitions and utility. A
separate environment can supply its own meaningful normalized faculties and
utility. These semantics cannot be assumed to transfer merely because the
composition is generic.

The core accepts an array with axes candidate, scenario, checkpoint, faculty.
Every dimension may vary; higher is better and each faculty is in [0,1]. Utility
is supplied separately as candidate-by-scenario values. The coverage helper
computes min(1, available/required), with zero requirement defined as full
coverage. Inputs must be finite and valid. The adapter is responsible for
normalizing real-world quantities; arbitrary variables need not share a valid
coverage interpretation. Equal scenario weight is a declared assumption.

For each checkpoint:

- Shifted geometric mean: exp(mean(log(x + .05))) - .05.
- Weakest-first mean: sort x ascending, weight by 2^(-rank), normalize weights.
- Additive mean: mean(x).

Geometry and weakest-first panels retain D1 rounding to 0..1000, averaged over
scenarios and checkpoints and scaled to [0,1]. Additive trajectory uses the
unrounded mean of all checkpoint panels. The minimax-like score averages expected
terminal additive coverage and the minimum additive checkpoint over the supplied
scenarios. These are distinct from actual calibrated expected losses or an
exhaustive adversarial search. Unrounded additive/minimax are new generic
variants; the older quantized versions are retained as archived comparators.

The repaired geometric and bottleneck scores must reproduce the historical D1
references. Sorting faculties canonicalizes reduction order and prevents the
position of an interchangeable faculty from giving it a different weight.
The weakest-first score deliberately emphasizes low-valued faculties, not names.
Adding a new capability may change the objective; dimensional support is NOT
invariance to a different problem. A zero can be truly catastrophic in some
domains, so the shift .05 is an experimental modeling assumption, not a universal
law. It permits discrimination during depletion, but is not a survival guarantee.

## Composition experiment

Every score is evaluated on the same complete legal candidate set. Fixed blends
use centered or ordinary midranks, with ties given half credit; score magnitudes
from different units are not simply added. The existing game tie-break remains
unchanged; ties in the synthetic deck are evaluated as a set. Ordinal ranks are
candidate-set relative: adding a candidate may affect a blend, which is a known
limitation. No claim of independence of irrelevant alternatives is made.

Primary fixed controls: utility alone, geometry alone, bottleneck alone,
trajectory alone, minimax alone; equal geometry/bottleneck and all-math blends.
Utility is composed with each geometric, weakest-first, geometric/weakest-first,
trajectory and minimax measure at 25%, 50% and 75% advisory weight. AB, AB+utility
and AB+geometry remain controls. On the captured deck the geometric scalar Wide
score and the historical LoRA combined readout are added separately and together,
with and without AB. LoRA is the historical complementary probe combination,
not a separately validated specialist for geometry. The fixed neural blend gives
25% to the neural block and 75% to the equal utility/geometry math composition;
AB-assisted variants retain 50% AB weight. These are prespecified experimental
weights and not selected after viewing results.

Learned modes use ridge .1 on equal-decision-weight centered rank features.
Each coefficient applies to a generic type of judgment (utility, geometric,
bottleneck, trajectory, minimax, AB, Wide, LoRA), never a named resource or
an action. Math-only and geometry-only, math+AB, math+Wide, math+Wide+LoRA,
math+AB+Wide and full inputs compete. The two targets are separately:

1. Existing exact utility rank.
2. Equal weight to exact utility rank and rank of the average realized anonymous
   path coverage. This is an experimental alternative target, not the game's
   utility and not proof of a universally correct objective.

Fit on one entire universe seed and score the other; reverse the fold. Privileged
outcomes are fit labels and assessment measurements only. Fitting and choosing
models using this archive does not constitute independent qualification.

The full mathematical screen uses 24 positions and 1,226 legal candidates.
The neural comparison uses exactly the four D1 positions (221 legal candidates).
Math-only baselines are refit on the same four positions for the neural comparison,
so differing training-set sizes are not mistaken for neural contribution.
The earlier B3C/D1 arms retain their historical fitting scope and are named
archived comparators. Neural-only shuffle controls use 32 fixed-seed joint
permutations per position, preserve math and AB, and use the unchanged fitted
coefficients. This is inference-time alignment ablation rather than shuffled
refitting. Report all repetitions and their aggregate; 128 decisions across
four positions are not 128 independent positions.

Common outcome metrics remain strategic utility regret, population regret,
terminal changes relative to AB, avoidable capital/territory losses, and recorded
suffix compatibility and consequences. Incompatible continuations are excluded
from suffix averages and counted; they are not replaced by invented continuations.
Four-tick forecasts and privileged replay are conditional on the existing authored
continuation and do not establish actual closed-loop results. No automatic winner,
qualification or deployment is asserted.

## Generalizability examinations

The mathematical invariance screen checks faculty permutation, aligned scenario
permutation, candidate permutation, unit-equivalent coverage normalization, and
positive affine utility transformation at the rank level. It checks candidate
permutation equivariance of every fixed and fitted composition with cached
scores aligned to their candidates. Arbitrary changes in units require consistent
normalization of numerator and denominator. A changed physical problem is not an
invariance. Mathematical comparisons use a 1e-10 numerical tolerance; the old
D1 reference parity is required as a separate check. The run reports
FAIL_INVARIANCE if any check fails. Cached neural scores cannot be used to verify
neural invariance to rewritten prompts or altered dimensions.

`tools/strategic_composition_transfer.py` provides two new deterministic synthetic
laws independent of the game code:

- Inventory: replenishment, carried stock with depreciation, and lost unmet demand.
- Service: renewable capacity, unsatisfied work accumulating as backlog.

Both use anonymous capabilities, generated candidate allocations and independent
realized scenario draws. The forecast scenarios and realized scenarios use the
same synthetic law but distinct demand/supply draws. Transfer labels are NOT
used for calibration or selection. There are 36 positions (two domains × six
seeds × three dimensionalities), 12 candidates each, 432 candidates in total;
3/5/9 faculties and variable 2/3 scenario and 3/5 checkpoint lengths. Utility is
weighted service delivered less intervention cost; separate outcomes are realized
mean coverage, worst coverage, unmet demand, utility regret and coverage regret.
Each domain's regret is in its own synthetic units and should not be compared
across domains without normalization. Ties are averaged over the maximal set.

Fit all prespecified math-only coefficients on the 24 game positions, seal them
before transfer, and reuse without refitting. Fixed arms compete in both domains
and every dimensionality. This provides evidence about mathematical transfer,
not production readiness or cross-domain neural intelligence. The synthetic
laws were constructed to stress dependencies and resource sufficiency; they do
not prove transfer to arbitrary real-world systems. A true subsequent
qualification requires fresh Space Captain universes and independent external
numerical tasks, and new frozen-head inference for neural transfer.

## Execution and reports

Apply with the established main_computer new_patch.py workflow. From nanojev:

```powershell
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_gs04b3d2.py
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_gs04b3d2 `
    --gs04b "$base\GS04B-focused-advisors-01" `
    --gs04b3 "$base\GS04B3-learned-forecast-gameplay-01" `
    --gs04b3a "$base\GS04B3A-logistics-audit-01" `
    --gs04b3b "$base\GS04B3B-logistics-advisor-01" `
    --gs04b3c "$base\GS04B3C-commerce-coordination-01" `
    --gs04b3d1 "$base\GS04B3D1-representation-repair-01" `
    --root "$base\GS04B3D2-geometric-composition-01"
Get-Content -Raw "$base\GS04B3D2-geometric-composition-01\summary-report.json"
```

One finite CPU invocation; zero model calls. No stage flags or artificial
budget pauses. Restarting after interruption deterministically revalidates the
sources and repeats the CPU assessment; output plan and transfer coefficients
are sealed. The report directory holds plan.json, cpu-assessment.json,
matched-assessment.json, transfer-coefficients.json, transfer-assessment.json
and summary-report.json. Failure details are written to failure.json. The
summary reports separate full/matched results, per-seed results, shuffle controls,
transfer results by domain and dimensionality, and the invariance outcome. The
sealed assessment retains per-position results and learned fold coefficients.

## Verification status at patch creation

13 focused tests passed in 6.35 seconds in the available exported-law/source
fixture environment, including variable dimensions, numerical invariance,
nonfinite/invalid input rejection, zero-collapse repair, exact-label isolation,
seed-separated fitting, neural-only shuffled alignment, frozen transfer,
assessment reporting and an actual exported game-law trace. The 36-position
transfer test used controlled test coefficients, not the user's live archived
fit. The complete original archive is resident on the user's installation,
not available here. End-to-end original receipt verification and actual archived
composition/transfer results are pending the run. No production model was loaded,
no game law was changed, and no prior file was replaced.
