# SC08 — Strategic objectives, numerical representations and mathematical-neural composition

Research findings through GS04B3D1 — December 8, 2026 (Pacific time)

## 1. Governing finding

We have made substantial progress in teaching the intelligence how to optimize. We now need to improve what it understands to be worth optimizing. Objective design and neural representation are interdependent research problems: a useful objective must distinguish meaningful alternatives, and its representation must permit the intelligence to exploit its established competencies. Do not eliminate an objective on CPU results alone before examining its neural representation, and do not interpret neural failure on a mathematically noninformative question as evidence of intellectual incapacity.

GS04B3D established that direct observation-based mathematical utility optimization can outperform the earlier learned multidomain coordinator against the original utility objective. It also established that this objective does not adequately protect population. The first matched neural examination was substantially noninformative. GS04B3D1 repaired the representation, not the model: the three collapsed probes became informative across the archive, and Wide's repaired geometric scalar readout demonstrated useful but incomplete ordering ability. The repaired geometric and weakest-first objectives preserve more population at a cost to the original utility score. No production objective or neural composition has been admitted.

This findings supplement extends `SC08_GS04B3_GAMEPLAY_LOGISTICS_COORDINATION_FINDINGS.md`. The experimental protocols remain `SC08_GS04B3D_JOINT_OBJECTIVE_REPRESENTATION_BAKEOFF.md` and `SC08_GS04B3D1_INFORMATIVE_REPRESENTATION_REPAIR.md`. The companion `SC08_GS04B3D_OBJECTIVE_REPRESENTATION_RESULTS.md` preserves every reported aggregate CPU and matched decision arm, per-universe utility/population comparisons, and representation discrimination diagnostics. Keep the original sealed reports and captures as the authoritative numerical evidence.

## 2. Experimental scope and controls

| Parameter | B3D | B3D1 |
| --- | ---: | ---: |
| Archived CPU positions | 24 | 24 |
| Legal CPU candidates | 1,226 | 1,226 |
| Matched CPU/GPU positions | 4 | 4 |
| Matched legal candidates | 221 | 221 |
| New committed model calls | 884 | 428 |
| New backbone training | None | None |
| Status | COMPLETE | COMPLETE |
| Live admission | False | False |

The two universe seeds are 62027011 and 62027012, each represented by an AB world and a learned-forecast world from the six-turn campaigns. All four matched positions are the turn-three commerce decisions. B3D1 reselected all four through its mathematical gate; no outcome or neural score was used to select them. There is complete historical overlap, not independent replication. All legal candidate orders remain represented. The CPU fits have 12 positions per opposite-seed fold; the matched neural fits have two per opposite-seed fold. Entire seeds are excluded from their own fit. Four worlds and 24 correlated positions do not constitute 24 independent universes.

The observation-based forecasts use two authored hypotheses and four projected checkpoints. The privileged exact continuation is an offline comparator, not information available to the live decision-maker. Neither the two-hypothesis frequencies nor paired checkpoint fractions are calibrated probabilities of real events. Worst-case diagnostics concern the modeled continuations only. Counterfactual suffix replay substitutes a single decision and retains the following recorded orders; alternatives with illegal later orders are marked incomparable rather than repaired. Results are conditional estimates, not new played campaigns.

The seven faculties are retention of capital/territory, capital population retention, local capital food and energy coverage, effective productive capacity, existing military component and whole-polity fleet retention. Each is normalized to [0,1] by the experiment's definitions. These are experimental measures, not certified universal values; several are correlated. Nominal coverage is not a guarantee of actual endurance. The original utility remains unchanged and is a common evaluation metric, not the sole definition of civilization quality.

## 3. GS04B3D — Joint objective and representation experiment

The CPU comparison considered original utility, expected terminal additive/geometric/bottleneck, average additive trajectory and a limited minimax-style blend of expected terminal additive and the minimum additive score over the eight modeled checkpoints. Original panels are rounded to integers 0–100 before mathematical or neural evaluation. The GPU receives already calculated objective panels; the experiment does not measure neural multiplication, roots or general arithmetic. The frozen Wide readout and experimental transferred LoRA combination use the same deck. Four probes were geometric scalar, geometric pairwise, bottleneck comparative probability and additive trajectory. Existing AB, fixed fusion, learned ridge composition (regularization 0.1, equal decision weight), direct-utility ablations, privileged comparators and shuffle controls were retained.

### 3.1 Mathematical utility ablation

| 24-position architecture | Utility regret | Population regret |
| --- | ---: | ---: |
| AB | 1.878667 | 0.791667 |
| B3C archived multidomain utility | 0.231833 | 0.708333 |
| B3C archived multidomain joint | 0.260000 | 0.625000 |
| Direct mathematical utility | 0.155917 | 0.750000 |
| AB + mathematical utility | 0.755167 | 0.708333 |
| Learned mathematics, no direct utility | 1.540500 | 0.541667 |
| Learned mathematics + direct utility, utility target | 0.167500 | 0.708333 |
| Learned AB + mathematics + utility, utility target | 0.279833 | 0.708333 |
| Privileged utility | 0.000000 | 0.791667 |

Direct mathematical utility reduces original strategic regret by 91.70% relative to AB and improves upon the archived B3C multidomain utility arm by 0.075917. The direct utility forecast explains much of the previous optimization benefit. This is evidence from explicit information ablations, not proof that neural information has no value in general. A fixed blend with AB can degrade a good mathematical score; complementary architecture must be earned experimentally.

The privileged original-utility optimum has the same mean population regret as AB. Therefore even perfect selection for that objective does not resolve this population-preservation problem on the archived cases. A low utility regret cannot be used as sole admission evidence.

### 3.2 Original objective results

| Objective (CPU-only) | Utility regret | Population regret | Mean suffix food delta | Mean suffix energy delta | Mean suffix fleet delta |
| --- | ---: | ---: | ---: | ---: | ---: |
| math-additive | 1.471500 | 0.541667 | +0.166667 | +0.250000 | +0.250000 |
| math-geometric | 1.214667 | 0.791667 | +0.166667 | +0.291667 | +0.041667 |
| math-bottleneck | 1.086000 | 0.791667 | +0.166667 | +0.291667 | +0.041667 |
| math-trajectory | 1.931000 | 0.458333 | +1.041667 | +0.583333 | +0.375000 |
| math-minimax | 1.664417 | 0.500000 | +0.291667 | +0.250000 | +0.333333 |

The trajectory objective has slightly worse original utility regret than AB but improves food, energy and fleet in comparable recorded continuations, with one population improvement and one regression. The original geometric and bottleneck objectives provide no mean population-regret improvement. These outcomes motivated investigating the mathematical representations rather than altering the model.

### 3.3 Failed neural examination

On the four matched positions, original geometric scalar, geometric pairwise and bottleneck probability each had zero informative positions. Both mathematical and neural pair accuracies are undefined (null), not zero and not evidence of model failure. Each mode had 221 candidate prompts, so 663 of 884 evaluations were allocated to modes with no informative reference comparisons. The additive trajectory remained informative in all four positions: mathematical pair accuracy against privileged continuation 91.4765%, Wide 50.0384%, AB 48.3387%, Wide against identical forecast arithmetic 48.9795%. This isolated trajectory readout is near chance on the matched screen.

Despite that, fixed trajectory fusion gave useful conditional results: mathematical trajectory alone achieved 2.007 utility regret / 1.00 population regret; math+neural trajectory 1.714 / 0.50; AB+math+neural trajectory 1.6835 / 0.25. The latter changed two recorded suffixes favorably for population and one adversely; average suffix population +0.25, food +0.75, energy −0.50, fleet −0.25. The population-regret reduction versus matched AB (1.75) was 85.71%, not a proof of improved long-run sustainability. The full learned composition achieved 0.6185 / 0.75, while math+utility learning reached 0.02 / 1.50. These are tradeoffs rather than a single ranking of intelligence.

## 4. GS04B3D1 — Diagnose and repair the examination

### 4.1 Confirmed root cause

A product or geometric mean becomes zero when any component is zero; a minimum remains zero regardless of changes to other components when one component is zero. The new preflight confirms that 19 of 24 positions have a zero terminal faculty in every candidate/hypothesis evaluation. All four original matched positions have this property. The remaining fifth nonpassing position has sparse nonzero terminal outcomes but fails the discrimination threshold. Only four positions, the turn-one decisions, passed all three old geometric/bottleneck gates. The observed zero collapse is a representation defect, not a finding that an exhausted resource is strategically irrelevant.

The replacement geometry uses a shifted geometric mean of normalized faculties:

`G(x) = exp(mean(log(x_i + 0.05))) - 0.05`.

The shift preserves monotonicity and endpoint normalization while preventing a single zero from annihilating distinctions among other capabilities. It is an experimental parameter, not a learned coefficient or survival guarantee. The weakest-first representation sorts the seven faculties in ascending order and uses weights `2**(-rank)` for ranks 0 through 6, normalized by the sum of weights. It retains sensitivity to the weakest capability while permitting improvements elsewhere to affect the result. This is a softened bottleneck rather than strict minimax or a hard constraint.

Both repaired objectives use rounded integer panels 0–1000 across both hypotheses and all four ticks; their direct mathematical objectives use the full-path mean divided by ten for a 0–100 scale. The scalar probe uses the mean of eight integer values; both repaired comparison probes use the fraction of eight corresponding checkpoints favoring the candidate (ties half), relative to the original prompt reference action. Additive trajectory remains unchanged. Repair changes the formula, quantization and terminal-versus-path representation together; the observed improvement cannot be attributed uniquely to the 0.05 shift. Original utility, additive, trajectory and minimax remain intact. Historical original geometry/bottleneck controls have the `archived-B3C-original-math-*` prefix in the shared engine, but they represent B3D, not a B3C learned policy.

### 4.2 Mandatory preflight

For each probe and position, at least 10% of unordered candidate pairs must have distinct arithmetic reference values, with variation outside the reference action itself. Preflight uses only observation forecasts, never privileged labels or neural performance. Require two qualified positions from each seed and prefer the original matched positions. If the gate or prepared budget cannot be satisfied, stop with `BLOCKED_NONINFORMATIVE_EXAM` before model inference. Do not weaken the gate after observing results.

| Probe | Original positions passing | Repaired positions passing |
| --- | ---: | ---: |
| geometric-scalar | 4/24 | 24/24 |
| geometric-pairwise | 4/24 | 24/24 |
| bottleneck-probability | 4/24 | 24/24 |
| additive-trajectory | 24/24 | 24/24 |

All four historical positions requalified; all 221 candidate orders were retained. Repaired prompt strings omit action names where the numerical question does not require them, allowing deduplication without removing candidates. Committed new calls fell from 884 to 428 (51.58% fewer). This is a property of the prepared deck, not a measured inference speedup. Additive trajectory was evaluated again and is unchanged in the reported results. The resume-safe ceiling counts unique strings per position; uncommitted interrupted calls may be repeated. No manual budget pauses are imposed.

### 4.3 Neural ordering evidence

Pair accuracy below refers to ordering against the privileged continuation target except the final column, which compares Wide to the identical observation-forecast reference arithmetic. All four repaired modes have four informative matched positions.

| Probe | Math | Wide | AB | Wide vs identical forecast |
| --- | ---: | ---: | ---: | ---: |
| geometric-scalar | 92.3516% | 62.1264% | 49.7852% | 65.5318% |
| geometric-pairwise | 92.0399% | 49.7498% | 46.1268% | 54.3494% |
| bottleneck-probability | 92.0022% | 45.6740% | 49.1465% | 43.5521% |
| additive-trajectory | 91.4765% | 50.0384% | 48.3387% | 48.9795% |

Wide geometric scalar is the strongest neural probe in this examination: 62.1264% against privileged continuation and 65.5318% against identical forecast arithmetic. Its mean selected domain regret is 44.4375 against math 0.875 and AB 88.625 in the repaired scalar's panel units. Do not compare that raw scalar regret to the [0,1] fraction-probe regrets. This is evidence of above-chance ordering on this screen, not accurate geometric computation or superiority to mathematical evaluation. The four individual privileged pair accuracies are 65.81%, 42.90%, 73.20%, 66.59%; one case is below chance. Pairwise geometry and trajectory are near chance on average, and bottleneck probability is below chance. The arithmetic versions remain much stronger. Do not spend equal new inference on all modes without evidence of complementary contribution.

## 5. Repaired objective and composition outcomes

### 5.1 Full CPU archive

| Architecture | Utility regret | Population regret | Comparable suffixes | Suffix population better/worse | Mean suffix population | Food | Energy | Fleet |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| AB | 1.878667 | 0.791667 | 24/24 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| archived-B3C-fixed-population | 1.715667 | 0.291667 | 24/24 | 1/0 | +0.041667 | +0.416667 | -0.083333 | -0.041667 |
| archived-B3C-multidomain-utility | 0.231833 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.090909 | +0.363636 |
| math-utility | 0.155917 | 0.750000 | 22/24 | 0/1 | -0.045455 | +0.000000 | +0.045455 | +0.227273 |
| archived-B3C-original-math-geometric | 1.214667 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| archived-B3C-original-math-bottleneck | 1.086000 | 0.791667 | 24/24 | 0/1 | -0.041667 | +0.166667 | +0.291667 | +0.041667 |
| math-geometric | 2.056917 | 0.250000 | 24/24 | 2/1 | +0.041667 | +1.041667 | +0.458333 | +0.291667 |
| math-bottleneck | 2.024583 | 0.250000 | 24/24 | 2/1 | +0.041667 | +1.041667 | +0.625000 | +0.291667 |
| AB+math-bottleneck | 1.372500 | 0.541667 | 24/24 | 1/1 | +0.000000 | +0.583333 | +0.458333 | +0.250000 |
| math-trajectory | 1.931000 | 0.458333 | 24/24 | 1/1 | +0.000000 | +1.041667 | +0.583333 | +0.375000 |
| learned-math+utility-utility | 0.171500 | 0.708333 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.090909 | +0.454545 |
| learned-AB+math+utility-utility | 0.290667 | 0.625000 | 22/24 | 0/1 | -0.045455 | +0.181818 | +0.136364 | +0.409091 |

Repaired geometry and bottleneck reduce population regret from 0.791667 to 0.25, a 68.42% reduction, while increasing original utility regret above AB. Each improves population in two comparable suffixes and worsens it in one. Their average suffix population, food, energy and fleet deltas are all positive, but the individual regression remains material. Both improve population regret in both seeds: 0.75 to 0.166667 (seed 11) and 0.833333 to 0.333333 (seed 12). Direct utility improves utility regret in both seeds; the repaired bottleneck has worse utility than AB in seed 12. These measures must not be collapsed into an unapproved universal objective.

### 5.2 Four matched positions

| Architecture | Utility regret | Population regret | Comparable suffixes | Suffix population better/worse | Mean suffix population | Food | Energy | Fleet |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| AB | 2.144500 | 1.750000 | 4/4 | 0/0 | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| math-utility | 0.134000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| math-geometric | 2.539500 | 0.250000 | 4/4 | 2/0 | +0.500000 | +1.750000 | +0.250000 | -0.250000 |
| math-bottleneck | 2.539500 | 0.250000 | 4/4 | 2/0 | +0.500000 | +1.750000 | +0.250000 | -0.250000 |
| neural-geometric-scalar | 1.630500 | 0.750000 | 3/4 | 1/0 | +0.333333 | +0.666667 | -0.666667 | +0.000000 |
| AB+neural-geometric-scalar | 1.733500 | 1.250000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | -0.250000 |
| math+neural-geometric | 2.316000 | 0.500000 | 4/4 | 2/0 | +0.500000 | +1.000000 | +0.000000 | +0.000000 |
| math+neural-bottleneck | 1.956000 | 0.500000 | 4/4 | 2/0 | +0.500000 | +1.000000 | +0.000000 | -0.250000 |
| AB+math+neural-bottleneck | 1.836500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| math+neural-trajectory | 1.956000 | 0.500000 | 4/4 | 2/0 | +0.500000 | +1.000000 | +0.000000 | -0.250000 |
| learned-math+utility-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |
| learned-math+neural-joint | 1.331000 | 1.000000 | 4/4 | 1/0 | +0.250000 | +0.500000 | +0.250000 | +0.000000 |
| learned-full-utility | 0.618500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| learned-full-joint | 0.998500 | 0.750000 | 4/4 | 1/0 | +0.250000 | +0.500000 | -0.500000 | +0.000000 |
| shuffled-learned-full-utility | 2.636000 | 1.500000 | 4/4 | 0/0 | +0.000000 | +0.000000 | -0.500000 | +0.000000 |
| neural-shuffled-learned-full-utility | 0.020000 | 1.500000 | 3/4 | 0/0 | +0.000000 | +0.000000 | -0.666667 | +0.000000 |

The repaired math-only geometric and bottleneck arms have identical aggregate matched outcomes: 2.5395 utility regret / 0.25 population regret, two favorable suffixes, no adverse suffix population changes, mean food +1.75 and energy +0.25. Fleet declines 0.25 in the comparable suffix mean. Math+neural bottleneck improves utility relative to that math-only arm, but raises population regret to 0.50. This fixed fusion uses the complementary neural representation; it is not an isolated geometric-scalar ablation. Wide geometric scalar alone has 1.6305 / 0.75 but one incompatible recorded continuation, so its suffix mean covers only three cases. Adding AB to the scalar worsens both regrets relative to the scalar alone. The previous B3D trajectory fusion remains a comparator rather than an assumed invariant: in B3D1 the complementary mixture changed and the AB+math+neural trajectory arm now has 1.941 / 1.00 with one better and one worse suffix.

The full learned utility composition retains 0.6185 / 0.75; the full learned joint target now gives 0.9985 / 0.75. The neural-only shuffled full utility arm gives 0.02 / 1.50 (three comparable suffixes), exactly the reported learned math+utility utility arm's aggregate regrets. The completely shuffled full utility arm gives 2.636 / 1.50. Thus useful mathematical alignment is clear, but the incremental neural contribution is not proven on both common objectives: it improves population regret against the neural-only shuffled comparator while worsening original utility. The comparison is not a randomized statistical test with independent universes. We must preserve the control and investigate the tradeoff instead of declaring neural superiority from the 62.13% scalar score.

No selected arm demonstrates an actual avoidable capital or territory loss in these reported comparisons. These positions do not provide a demonstrated capital-loss avoidance qualification. No architecture is frozen or admitted to gameplay.

## 6. Research conclusions and next stage

The evidence supports retaining direct mathematical utility as a serious comparator, using repaired geometry and weakest-first measures for sustainability information, and investigating Wide geometric scalar as a candidate complementary channel. Probability, pairwise and trajectory representations remain useful research hypotheses in the broader project; their present readouts do not earn an automatic role in this composition. Forecasting ability, objective quality, neural numerical ordering and realized strategic choice are distinct quantities. An objective can be well predicted and poorly chosen; a neural readout can order a target above chance yet select weak actions; a composite can reduce population regret while damaging utility. All three distinctions matter.

GS04B3D2 — Geometric strategic composition (proposed, not executed):

1. Reuse sealed B3D/B3D1 arithmetic and neural captures; verify baseline, candidate order, objective panels, capture identity and previous outcomes before fitting. Use the full 24-position archive for mathematical experiments; use the four matched positions for neural experiments. Do not claim neural measurements for the other 20 positions. No additional model evaluations or training are required for this retrospective stage.
2. Compare direct utility, repaired geometric, repaired bottleneck and unchanged trajectory; examine bounded fixed combinations and seed-separated learned coordination. Retain separate original utility and sustainability targets. Report the nondominated outcome tradeoffs, not only a winner by a new arbitrary scalar. Keep all legal actions and original game laws.
3. Isolate Wide geometric scalar, the existing complementary head mixture, AB, and the mathematical references using matched information ablations. Include mathematical-only, scalar-only, math+scalar, math+AB, math+complementary and neural-only shuffled controls. Preserve the earlier trajectory comparator. Require evidence beyond generic score perturbation before adding neural information.
4. Assess population, local food/energy, fleet, capacity, territory/capital, original utility, worst modeled path and recorded continuation compatibility; show per-seed and individual adverse cases. Objective-specific regret is diagnostic only. Do not silently optimize away the sustainability failure or introduce a scripted crisis policy.
5. Complete the finite experiment in one invocation with recoverable checkpoints. A later independent qualification must freeze candidate specifications and test fresh universes, including informative survival threats and growth opportunities. Real matched campaigns, not retrospective suffix substitution, are the next test of sustained civilization development. No production admission or policy cutover is implied by this document.

The choice of fixed shifts, weight schedule, panel scales and 10% threshold remains provisional. The next stage should reuse the successful repair rather than repeatedly redesign the examination; only change a representation if its diagnostic evidence requires it. Optionality still requires additional branch evaluation and is not established here.

## 7. Evidence and reproducibility

Report roots are relative to `runtime/reports/space-captain-sc08b/` in the repository. Preserve `plan.json`, `cpu-assessment.json`, `capture/`, `matched-assessment.json`, and `summary-report.json` in each respective experiment directory. The uploaded summary reports were parsed in full to generate this document and its companion results tables. The raw uploaded summaries are not bundled into this source patch; the existing runtime reports remain authoritative. This documentation operation does not rerun game laws, regression tests, model inference or acceptance.

- B3D: `GS04B3D-joint-objective-representation-01/summary-report.json`; schema `nanojev.gs04b3d.joint-objective-representation.v1`; qualification `RETROSPECTIVE_JOINT_SCREEN_NOT_LIVE_ADMISSION`; plan hash `b9c69297ac5e47aeb35033b9dd824b1f62862d38107c0c298f89c9c7bf302c4e`; uploaded report `Pasted text(20261209-020046).txt`; uploaded file SHA-256 `349243c99ce13d0c330265c4d28fb6641473d6f84eb7f876be92061a984ddff3`.
- B3D1: `GS04B3D1-representation-repair-01/summary-report.json`; schema `nanojev.gs04b3d1.informative-representation-repair.v1`; qualification `RETROSPECTIVE_REPAIRED_SCREEN_NOT_LIVE_ADMISSION`; plan hash `31594a90807bdca271b8d10a41663677becfd04f9af71fae73f065214add1441`; uploaded report `Pasted text(20261209-022410).txt`; uploaded file SHA-256 `012cbef498eea115a68c0d02bb985931fbc23952149abce1d73620a4e0b03e69`.
- Parent B3C plan hash: `66a74895ff7a679180c2278dbb42695de79ed790e305147543093248c8b1ac80`.

The local implementation tests previously reported six focused passes for B3D and seven for B3D1; the broader regression attempts stopped after fourteen and thirteen passing indicators respectively. Completed user runs provide archived execution evidence but do not retroactively certify the unfinished regression suites. No executable changes are made by this findings supplement.
