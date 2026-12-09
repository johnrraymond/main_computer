# SC08 — Gameplay, logistical intelligence and the limits of objective optimization

**Research findings through GS04B3C — December 8, 2026 (Pacific time)**

## 1. Governing finding

We have made substantial progress in teaching the intelligence how to optimize. We now need to improve what it understands to be worth optimizing.

The six-turn experiments expose a common civilizational failure: resource accumulation does not guarantee the ability to sustain the population, military or capital. The logistics audit establishes that legal alternatives existed which would have improved local outcomes. The specialist screen establishes that the observation-based mathematical forecasts contain substantially more useful logistical ordering information than the tested frozen neural representations. The coordination bakeoff establishes that learned multidomain integration improves optimization of the existing strategic objective, but that neither the original objective nor the tested joint objective has yet delivered a qualified sustainability-aware commerce policy.

The research distinction is between predicting consequences, evaluating domain-specific consequences, and deciding which consequences matter in the circumstances. Focused intelligence informs the existing decision-maker; it does not issue orders independently. Preserve the full game, all legal actions, existing institution authorities, frozen backbone and readouts, original game laws and immutable historical captures. No scripted emergency responses, forced shipments, crisis classifier, new training of the backbone, or production admission is authorized by these findings.

This is a results supplement to the existing experiment protocols, not a replacement of them. Earlier findings remain in `SC08_GS04B2_INTELLIGENCE_COMPOSITION_FINDINGS.md`; experiment definitions are in `SC08_GS04B3_LEARNED_FORECAST_GAMEPLAY.md`, `SC08_GS04B3A_LOGISTICS_SUSTAINABILITY_AUDIT.md`, `SC08_GS04B3B_LOGISTICS_ADVISOR.md` and `SC08_GS04B3C_COMMERCE_COORDINATION_BAKEOFF.md`.

## 2. GS04B3 — Matched closed-loop gameplay

The previously frozen industry/military coordinator (GS04B2B) reproduced its historical score of 0.0270833333 utility regret and seven of eight optimal choices before gameplay. Two new seeds (62027011 and 62027012), each with a separate AB and learned-forecast world, completed six turns. Each world had the same matched starting state and the same authored institutional and mobilization opponents. The learned forecast policy modifies only industry and military; the other four focal institutions retain AB. Forecast features are derived from two observation-only hypotheses with fixed authored continuations. AB uses the existing frozen neural readout on CUDA; arithmetic and the coordinator are CPU operations.

The run completed 432 world actions, including 144 focal decisions, and 4,223 recorded model calls. No invalid actions were recorded. The coordinator changed 16 of its 24 advised choices (7/12 in universe 11, 9/12 in universe 12).

| Final metric | 11 AB | 11 learned | 12 AB | 12 learned |
| --- | --- | --- | --- | --- |
| Territory | 4 | 4 | 4 | 4 |
| Fleet | 6 | 6 | 6 | 11 |
| Population | 56 | 56 | 57 | 57 |
| Capacity | 6 | 5 | 4 | 5 |
| Legitimacy | 89 | 72 | 79 | 87 |
| Technology | 1 | 0 | 0 | 0 |
| Inventory | 273 | 223 | 218 | 218 |
| Credits | 110 | 131 | 137 | 137 |
| Unrest | 5 | 10 | 5 | 5 |
| Pacts | 0 | 0 | 1 | 2 |
| Active routes | 4 | 5 | 1 | 4 |
| Capital food | 0 | 1 | 0 | 0 |
| Capital energy | 0 | 0 | 0 | 0 |
| Capital population | 26 | 26 | 27 | 27 |
| Food elsewhere | 38 | 33 | 15 | 17 |
| Energy elsewhere | 171 | 121 | 120 | 116 |
| Recorded model calls | 1104 | 968 | 1034 | 1117 |

AB achieved greater industrial and political strength in universe 11; the learned coordinator achieved stronger military and diplomatic outcomes in universe 12. Neither obtained territory growth. All four retained their original capital but lost population. In all four, capital energy reached zero despite growing polity-wide energy stocks. Three capitals ended with zero food; the remaining capital held one unit. The common failure is more diagnostic than a winner chosen by an arbitrary aggregation of final metrics. No six-turn comparison establishes long-term superiority or survival qualification.

## 3. GS04B3A — Causal logistics audit

All 24 archived rounds reproduced their recorded action/tick transitions. The audit covered 144 focal positions and 2,225 legal candidates, with no new model calls. All 24 applied advisor calculations reproduced, and there were no incomplete forecast candidates. Thirty-five alternatives made subsequent archived orders illegal; these were counted, not repaired.

Three counterfactuals must remain distinct: (1) substitution of a single order followed by the remaining recorded orders in the same round; (2) privileged exact-state replay with the original authored continuation for one and four ticks; (3) two observation-only hypotheses with that same authored continuation. The first holds subsequent behavior fixed, the second has access to hidden state, and the third is a conditional forecast rather than a guarantee of future neural gameplay. Reconstructed domain forecasts for unadvised institutions are diagnostic, not proof that AB originally received their exact domain scores.

The audit required retained original capital ownership and no lower endpoint territory for the local opportunity diagnostics.

| Diagnostic | Count |
| --- | --- |
| Immediate population opportunity positions | 7 |
| Immediate population-improving alternatives | 14 |
| Population alternatives scored below selected order | 14 |
| Reserve opportunity positions | 23 |
| Reserve-improving alternatives | 247 |
| Four-tick population opportunity positions | 19 |

| Institution | Positions | Legal candidates | Immediate population opportunity positions | Immediate population alternatives | Reserve alternatives | Four-tick population alternatives |
| --- | --- | --- | --- | --- | --- | --- |
| ruler | 24 | 344 | 0 | 0 | 0 | 13 |
| industry | 24 | 83 | 1 | 1 | 10 | 2 |
| military | 24 | 190 | 0 | 0 | 12 | 17 |
| civic | 24 | 116 | 1 | 4 | 10 | 3 |
| intelligence | 24 | 266 | 0 | 0 | 0 | 0 |
| commerce | 24 | 1226 | 5 | 9 | 215 | 201 |

All 14 immediate population-improving alternatives were ranked strictly below the selected action. The reconstructed one-tick forecasts favored population in all 14, but favored original strategic utility in only eight and the existing economic score in seven. Exact one-tick replay agreed on these counts. Among 236 four-tick population-improving alternatives, the reconstructed forecasts favored population in 228 (96.61%); forecast utility favored 87, forecast economics 86, privileged utility 119 and privileged economics 104. These are conditional directional comparisons, not calibrated survival probabilities.

The objective and the decision-maker both contribute to the failure. The existing economic objective allows effective capacity and treasury benefits to offset local deficits; even alternatives favored by the reconstructed strategic objective may be rejected by AB. Forecast errors remain possible (eight of the four-tick population comparisons did not favor the alternative), but forecasting failure alone cannot explain the observed pattern.

Commerce accounts for 215/247 (87.04%) of reserve-improving alternatives and 201/236 (85.17%) of four-tick population-improving alternatives. It accounts for five of seven immediate population opportunity positions. This motivated the commerce experiment rather than a general-purpose retraining intervention.

### Recorded immediate opportunities

These alternatives improve capital population relative to the recorded order under the unchanged recorded suffix. They are examples of opportunity, not a prescription or independent avoidable death count.

| Position | Role | Selected order | Population-improving alternative keys |
| --- | --- | --- | --- |
| 62027011-AB-t03 | commerce | `route:1:2:ore:` | `route:2:3:food:`, `ship:2:3:food:` |
| 62027011-learned-forecast-t03 | commerce | `ship:1:2:energy:` | `route:2:3:food:`, `ship:2:3:food:` |
| 62027011-learned-forecast-t03 | industry | `refuse:-1:-1::` | `expand:3:-1::` |
| 62027012-learned-forecast-t03 | civic | `relief:3:-1::` | `wait:-1:-1::`, `relief:0:-1::`, `relief:1:-1::`, `relief:2:-1::` |
| 62027012-learned-forecast-t03 | commerce | `ship:1:2:energy:` | `route:2:3:food:`, `ship:2:3:food:` |
| 62027012-learned-forecast-t04 | commerce | `ship:2:3:energy:` | `route:2:3:food:`, `ship:2:3:food:` |
| 62027012-learned-forecast-t06 | commerce | `route:1:2:energy:` | `ship:1:2:food:` |

In universe 11 AB, energy elsewhere rose from 44 to 171 while capital energy fell from 14 to zero. Its first commerce shipment removed four food and one energy from the capital before the tick. At turn three the chosen ore route did not prevent a capital population loss; the audit identified food shipment/route alternatives. Neither the number of routes nor the aggregate stock count captures whether a resource is delivered where it is needed. World event counters include all civilizations, so they cannot alone establish focal losses. The audit's local action/tick deltas establish the capital-level deterioration.

## 4. GS04B3B — Focused logistical intelligence

The first specialist screen retained all 221 legal candidates across four turn-three commerce positions from the two matched universe seeds. It used three frozen Wide numerical probes per candidate (663 committed model calls). The representations were terminal population scalar, comparative favorability across population/food/energy, and comparative trajectory favorability. The probability-style representation is an ordinal comparison, not a calibrated event probability. The screen used AB, fixed residual advice, observation-based arithmetic, privileged exact replay and 32 shuffled permutations per position. No backbone training or new game-law objective was introduced.

### Standalone specialist accuracy

| Representation | AB pair accuracy | Wide pair accuracy | Forecast pair accuracy | Forecast domain regret |
| --- | --- | --- | --- | --- |
| scalar | 36.32% | 66.77% | 93.84% | 0.0000 |
| probability | 35.07% | 44.07% | 96.32% | 0.0000 |
| trajectory | 41.30% | 50.51% | 92.32% | 0.0000 |

Wide scalar was materially better than AB at ordering population outcomes, but forecast arithmetic was substantially better than either. None of the three neural representations had lower strategic regret than AB when used as fixed advice. The arithmetic scores obtained zero regret relative to their respective specialist targets; this is not zero regret on the full strategic objective.

### Decision results (selected arms)

Utility and population regret are lower-is-better against the best legal candidate under their respective exact authored four-tick objectives. Recorded-suffix outcomes are a separate one-round comparison.

| Arm | Utility regret | Population regret | Suffix population better/worse | Mean suffix food delta | Mean suffix energy delta |
| --- | --- | --- | --- | --- | --- |
| AB | 2.1445 | 1.7500 | 0/0 | +0.0000 | +0.0000 |
| Wide-scalar | 3.0240 | 1.5000 | 0/0 | +0.0000 | -1.7500 |
| AB+Wide-scalar | 3.3440 | 1.5000 | 0/0 | +0.0000 | -1.7500 |
| Wide-probability | 3.5300 | 1.5000 | 0/0 | +0.0000 | -0.5000 |
| AB+Wide-probability | 2.8440 | 1.5000 | 0/0 | +0.0000 | -0.5000 |
| Wide-trajectory | 2.6620 | 1.5000 | 0/0 | +0.0000 | -0.5000 |
| AB+Wide-trajectory | 2.3345 | 1.7500 | 0/0 | +0.0000 | +0.2500 |
| Wide-blend | 2.6820 | 1.5000 | 0/0 | +0.0000 | -0.5000 |
| AB+Wide-blend | 2.9925 | 0.7500 | 1/0 | +0.5000 | -0.5000 |
| forecast-scalar | 2.1810 | 0.0000 | 2/0 | +1.0000 | -0.5000 |
| AB+forecast-scalar | 1.6440 | 0.5000 | 1/0 | +0.5000 | -0.5000 |
| forecast-probability | 1.9780 | 0.5000 | 1/0 | +0.5000 | -0.5000 |
| AB+forecast-probability | 1.7485 | 0.7500 | 1/1 | +0.2500 | -0.5000 |
| forecast-trajectory | 2.9690 | 0.0000 | 3/0 | +2.2500 | -0.5000 |
| AB+forecast-trajectory | 1.8165 | 0.7500 | 1/0 | +0.5000 | +0.2500 |
| forecast-blend | 2.1100 | 0.5000 | 1/0 | +1.2500 | -0.5000 |
| AB+forecast-blend | 1.6440 | 0.5000 | 1/0 | +0.5000 | -0.5000 |
| AB+shuffled-Wide-blend | 2.2050 | 1.5703 | 1/3 | -0.0078 | -0.5625 |
| AB+shuffled-forecast-blend | 2.2546 | 1.4453 | 5/3 | +0.0391 | -0.5156 |

AB plus forecast scalar/blend reduced mean utility regret 23.34% and population regret 71.43%, but strategic regret worsened on universe 11 (1.876 to 2.389) and improved on universe 12 (2.413 to 0.899). Forecast trajectory alone improved immediate population in three of four comparable positions, with mean capital energy delta -0.5 and utility regret 2.969 versus AB 2.1445. Thus the domain information is valuable but fixed advice does not resolve competing priorities. Four positions, selected retrospectively at shortage onset, are not independent qualification.

The operational lesson is also recorded: the 663-call experiment was split across artificial invocation budgets. Future finite experiments should prepare a complete bound and finish in one invocation, retaining checkpoints for actual interruption recovery. Long experiments should continue through internal checkpoint boundaries automatically unless a genuine resource limit, failure or user interruption requires a stop.

## 5. GS04B3C — Coordination bakeoff

The CPU-only experiment examined all 24 commerce positions and 1,226 legal candidates from the archived campaigns. It reproduced the historical screen and retained all archived AB scores, with zero new model calls. Each of the two crossfit folds learned on one universe (both matched worlds, 12 positions), then evaluated on the other. Both folds used equal weighting per decision and ridge regularization 0.1. Candidate features are relative midranks; forecast features are observation-only, with privileged exact replay used for labels and separately named controls.

The new bridge instruments four projected turns, including local food/energy coverage, deficits, nominal production/operating balance, net stock movement, bounded runway, and population and fleet trajectories. Nominal full-operation demand and production are not actual realized flows; net stock movement includes all realized effects of the conditional rollout and does not identify separate gross imports and exports. Coverage and runway are bounded estimates, not guaranteed time to depletion. Distribution is based on summed local deficits, not aggregate inventory. Continuous scarcity/depletion context modifies features without a scripted emergency classifier.

The primary architectures are fixed population and multidimensional logistics advice, learned linear, contextual, trajectory and multidomain integration. Each learned architecture is fit to either original utility rank or an experimental joint target (half utility rank, half mean of population, fleet, food and energy coverage ranks). The multidomain architecture also includes forecast military, economic, strategic utility and minimum ownership metrics. These additions are tested together, so their individual marginal contributions are not identified.

### Crossfit decision results

| Architecture | Utility regret | Population regret | Comparable suffixes | Population better/worse | Mean suffix food delta | Mean suffix energy delta |
| --- | --- | --- | --- | --- | --- | --- |
| AB | 1.8787 | 0.7917 | 24/24 | 0/0 | +0.0000 | +0.0000 |
| fixed | 1.3673 | 0.4583 | 24/24 | 1/2 | +0.2083 | +0.5000 |
| fixed-population | 1.7157 | 0.2917 | 24/24 | 1/0 | +0.4167 | -0.0833 |
| linear-utility | 1.3893 | 0.6250 | 24/24 | 0/1 | +0.4583 | +0.0000 |
| linear-joint | 1.4207 | 0.4583 | 24/24 | 1/1 | +0.7083 | -0.0833 |
| contextual-utility | 1.4928 | 0.5417 | 24/24 | 1/1 | +0.7083 | -0.0417 |
| contextual-joint | 1.5267 | 0.4583 | 24/24 | 1/1 | +0.7083 | -0.0833 |
| trajectory-utility | 1.3232 | 0.5417 | 24/24 | 1/1 | +0.7083 | -0.0833 |
| trajectory-joint | 1.5679 | 0.4167 | 24/24 | 1/1 | +0.7083 | -0.2500 |
| multidomain-utility | 0.2318 | 0.7083 | 22/24 | 0/1 | +0.1818 | +0.0909 |
| multidomain-joint | 0.2600 | 0.6250 | 22/24 | 1/1 | +0.2727 | +0.0909 |

Multidomain utility reduced original strategic regret from 1.878667 to 0.231833 (87.66%). Multidomain joint reduced it to 0.260000 (86.16%). Both improved average utility and population regret in both seed groups. Neither is a qualified sustainability policy.

| Seed | AB utility/population | Multidomain utility | Multidomain joint | Fixed population |
| --- | --- | --- | --- | --- |
| 62027011 | 2.1353 / 0.7500 | 0.2005 / 0.6667 | 0.2662 / 0.5000 | 2.0885 / 0.3333 |
| 62027012 | 1.6220 / 0.8333 | 0.2632 / 0.7500 | 0.2538 / 0.7500 | 1.3428 / 0.2500 |

### Controls and interpretation

The privileged multidomain utility/joint controls scored 0.186167/0.219000 utility regret. Shuffled-training versions scored 2.087917/2.101250. Matched shuffled-inference means were 1.749958/1.767000, respectively (32 permutations per position). This supports the importance of correctly associated specialist information. The result is compatible with effective integration of useful mathematical predictions; it does not prove general reasoning capability.

A significant confound must be isolated in subsequent development: multidomain features include an observation-based forecast of the original strategic utility itself, while the utility target is the exact-state version of that objective. This is a valid predictive feature under the observation boundary, not in itself hidden-state label leakage. But it can account for much of the improvement without demonstrating improved priority judgment. Compare direct forecast-utility ranking, AB plus forecast utility, and the multidomain coordinator with and without that feature before attributing the gain to multidomain integration. More accurate forecasting of an objective is different from choosing a better objective.

### Qualification gate — no passing arm

The predeclared development gate required improved mean utility and population regret, no worse seed on either, utility improvement over shuffled advice, no new avoidable capital/territory loss, complete comparable recorded suffixes, no suffix population regression, and nonnegative mean suffix food and energy changes. These are conservative experimental criteria, not imposed game laws.

| Arm | Failed checks | Development candidate |
| --- | --- | --- |
| fixed | suffix population regression | false |
| fixed-population | negative mean suffix energy | false |
| linear-utility | suffix population regression | false |
| linear-joint | suffix population regression, negative mean suffix energy | false |
| contextual-utility | suffix population regression, negative mean suffix energy | false |
| contextual-joint | suffix population regression, negative mean suffix energy | false |
| trajectory-utility | suffix population regression, negative mean suffix energy | false |
| trajectory-joint | suffix population regression, negative mean suffix energy | false |
| multidomain-utility | incomplete suffix comparison, suffix population regression | false |
| multidomain-joint | incomplete suffix comparison, suffix population regression | false |

The fixed-population arm came closest to passing: one population-improved suffix, none worse, but mean energy delta -0.083333 (net -2 units across 24 positions). The multidomain arms each had 22/24 comparable suffixes. Both chose alternatives that invalidated a later recorded action at universe 11 AB turn three and universe 11 learned turn four. Both lost one additional capital population unit under the recorded suffix at universe 12 learned turn five, while improving capital energy by one and fleet by one. Joint improved another population case at universe 11 learned turn three, but cannot cancel the failed no-regression gate. Illegal suffixes are not proof of bad decisions; they are missing comparable evidence. No regression is silently repaired or removed from the gate.

The report explicitly records `selectedForFreshQualification: null`, `frozenCoefficients: null`, `liveAdmitted: false`, `survivalQualified: false`. Do not treat the crossfit coefficient arrays as a qualified frozen commerce policy. The two seed groups remain correlated development data, and choosing a winner after the bakeoff is itself development. No fresh qualification or matched gameplay of the new commerce policy has occurred.

## 6. Research implications and next step

The strongest result concerns objective optimization rather than sustainability. We have a useful predictive apparatus, evidence that correctly associated specialist advice matters, and an architecture capable of reducing regret against the current objective. We do not yet have evidence that its priorities produce a stronger civilization over time. The game exposes consequences that were weakly represented in isolated regret measurements: local starvation while resources accumulate elsewhere, fleet attrition despite recruitment, and failure to convert available resources into maintained capability.

GS04B3D is proposed, not implemented or run. Preserve the existing AB baseline, game laws, candidate sets, sealed reports and learned architecture. Reuse the 1,226 candidate records for a CPU-only objective bakeoff, with the same seed-separated development procedure. Compare original utility, the existing equal-rank joint target, continuous local sustainability/depletion objectives, separate projected irreversible population/fleet/ownership losses, and downside-sensitive measures of the worst of the modeled hypotheses. Explicitly distinguish endpoint stocks, stock requirements, trajectory losses and reversibility. Avoid declaring a modeled worst hypothesis the worst possible future. Include the direct forecast-utility controls and feature ablations identified above, and report original utility, population, capital/territory security, local reserves and recorded-suffix regressions separately. The choice of tradeoffs must be recorded as an experimental objective, not silently installed as game law. No forced shipment or hidden crisis threshold.

Keep the original qualification gate visible; any proposed modification, including a better adaptive-continuation test for illegal recorded suffixes, requires explicit rationale and separate reporting. Do not relax the gate merely because the utility numbers are impressive. Fresh seeds 62027013–62027016 were reserved in the GS04B3C protocol and remain unused by this research stage. Freeze a qualifying candidate before generating fresh examination scores. Only then proceed to matched gameplay, with native GPU scores where required and one-invocation execution. No further backbone training is presently justified by these findings.

## 7. Evidence register

Reports are under `runtime/reports/space-captain-sc08b/` in the repository. This document records completed run evidence, not just experiment specifications. The source files were the four supplied summary reports; original reports and detailed sealed captures remain unchanged.

| Run directory (summary-report.json) | Plan hash | Status |
| --- | --- | --- |
| GS04B3-learned-forecast-gameplay-01 | 24ae5d28149bef85b705e08d4bccbcc9e811d5bf5c202536c38fa50932770123 | COMPLETE |
| GS04B3A-logistics-audit-01 | e2131d30eb867b107ee760feb8dac44b543c9a76a277d0b6aa3ea8627f437b7c | COMPLETE |
| GS04B3B-logistics-advisor-01 | b22f140ace15d8014e0435536280a6eb69e33c2998a88e6b56108dfab864380f | COMPLETE |
| GS04B3C-commerce-coordination-01 | 66a74895ff7a679180c2278dbb42695de79ed790e305147543093248c8b1ac80 | COMPLETE |

The GS04B3A `opportunity-details.json` and sealed rounds, GS04B3B sealed captures, and GS04B3C `positions/`, `cases.json` and `assessment.json` are the finer-grained evidence authorities for follow-on work. This documentation patch neither rewrites them nor adds executable code. No test rerun is required for the documentation-only change.
