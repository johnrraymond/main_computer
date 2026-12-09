# SC08 GS04B — Focused Intelligence: Experimental Findings and Research Requirements

By John R. Raymond

Research record: December 8, 2026. Covers completed GS04B and GS04B1 native experiments. This is an additive findings document; the experimental specifications, game laws, model checkpoints, receipts and earlier research records remain unchanged.

## 1. Governing architectural requirement

The objective is to construct focused intelligence capable of informing decision-level AI. An advisor is a faculty of knowledge, not an additional institution with action authority. A military advisor must be able to illuminate the military consequences of an industrial decision; an economic advisor must be able to illuminate the economic consequences of a military decision. The decision-level intelligence retains responsibility for the final selection among the complete legal action set.

The proposed hierarchy is a hierarchy of information and synthesis, not a hierarchy of command. A specialized faculty may itself receive information from narrower faculties. We want to independently develop, examine and compose these faculties without requiring a new general-purpose model for each improvement. Sharing a frozen backbone is permitted; each faculty can use a different numerical readout, representation or eventually independently trained head where supported by evidence.

The guiding principle is strengths-aligned extraction: discover the mathematical tasks that a head can already perform effectively, formulate domain problems around those capabilities, and use exact game-law outcomes for supervision and examination. Do not assume that a complicated expression defining the examination target is also a good question for a numerical head. Do not confuse a new question, a changed rank, or calibrated score with a demonstrated increase in intelligence.

## 2. Why this investigation began

The earlier GS03 experiments found that question formulation and complementary readouts materially changed numerical decision quality: context-matched scalar, pairwise, probability-like and trajectory representations were useful in different circumstances. GS04 established closed-loop execution through existing game laws; the AB4 history blend improved archived decision regret in GS04A1 but the initial two-turn matched gameplay experiment did not establish a corresponding civilization-wide advantage. Those results motivate focused intelligence and better information integration rather than simply more global head tuning. They do not prove that an advisor hierarchy will improve long-horizon play.

The original GS04B experiment asked a frozen Wide head to evaluate compound military and economic formulas. Its independently fitted scalar rank calibration could not improve candidate ordering when the coefficient was positive. GS04B1 tested alternative representations and complementary heads without new gradient training. This distinction between modifying a question, extracting existing competence, and creating new competence must be preserved.

## 3. Experimental boundary and provenance

Both experiments used eight positions (56 legal candidates), four fitting positions on seeds 62027003 and 62027004, and four examination positions on seeds 62027005 and 62027006. Each seed supplied one industrial and one military decision, with five and nine candidates respectively. The optional ruler block was omitted because its inclusion would exceed the GS04B call ceiling (549 unique calls for the expanded set). All candidates in each admitted position were retained. GS04B1 reused exactly these cases and targets; the examination cases were therefore already known to the research process.

Targets are the retained LabPlanning military/security and economic components and role-weighted overall utility after four ticks of conditional replay with existing observation-only institutional/mobilization continuation. These are conditional benchmark outcomes, not observed alternative futures, guaranteed future events, or universal game-theoretic optima. The GS04B replay benchmark is not directly comparable with the earlier GS04 responsive utility benchmark. The model receives permitted observations and hypothetical forecasts, not hidden replay targets. No new game laws, affixes, generated-answer parsing, scripted advisor decisions or gradient training were introduced.

| Run | Completion | New native evaluations | Plan hash |
|---|---|---:|---|
| GS04B | COMPLETE | 291 | `bf0c91d6f2bbd11892456266c052219476e1d3a0e2afe4b95e544db2511e7797` |
| GS04B1 | COMPLETE | 436 cumulative (72 final invocation) | `13ecbe29bfb5c7a4cfcfcf5ce5288b6a9c41abcd96aae5e8dd66ee149e0d11a6` |

GS04B1 reports `BAdapterAllPositions: true`; the existing LoRA combined adapter completed on all positions. Native completion resolves the earlier pending runtime verification for these exercised cases. It does not qualify the policy for live gameplay.

Sources (relative to the main_computer checkout):

- `runtime/reports/space-captain-sc08b/GS04B-focused-advisors-01/summary-report.json` — schema `nanojev.gs04b.focused-advisors.v1`, qualification `SEED_HELDOUT_ADVISOR_DIAGNOSTIC_NOT_LIVE_POLICY_ADMISSION`.
- `runtime/reports/space-captain-sc08b/GS04B1-specialist-representations-01/summary-report.json` — schema `nanojev.gs04b1.specialist-representations.v1`, qualification `RETROSPECTIVE_SPECIALIST_SCREEN_NOT_LIVE_ADMISSION`.
- `nanojev/tools/nanojev_sc08b_gs04b.py`, `nanojev/tools/nanojev_sc08b_gs04b1.py`, and their corresponding experiment specifications. The released patch sources and complete pasted reports were inspected when preparing this record.
- SHA-256 of pasted report source bytes: GS04B `38982e10a11fb768200b2d214c0dfb22d796af025366ea3d922ecc6e682da98e`; GS04B1 `8b2ffdcf3adab06620b05d36b729f347a616242cc4da979b7cd7ed8c61a48dd9`. These identify the supplied text files, not necessarily the original on-disk report bytes.

## 4. GS04B: exact advice establishes a conditional target

| Decision architecture | Mean overall regret | Optimal / 4 |
|---|---:|---:|
| AB | 1.517628 | 1 |
| learned-AB | 1.461378 | 1 |
| AB+military | 2.769071 | 0 |
| AB+economic | 2.769071 | 0 |
| AB+both | 2.769071 | 0 |
| shuffled-both | 2.769071 | 0 |
| privileged-domain-control | 0.000000 | 4 |

Random expected mean regret: 1.976955. Lower regret is better.

| Domain | AB pair accuracy | Formula advisor pair accuracy | AB domain regret | Formula advisor domain regret |
|---|---:|---:|---:|---:|
| military | 44.83% | 47.59% | 0.6500 | 2.1500 |
| economic | 49.48% | 57.33% | 2.2750 | 1.2125 |

The fitted military and economic rank calibration coefficients were respectively 0.1031728002 and 0.0739739512. Positive linear scaling around a common center preserves order; neither coefficient could improve the specialist's top selection. The economic specialist nevertheless reduced its domain regret by 46.7% relative to AB. Military domain regret increased. All three advisor arms matched the shuffled-advice control in selected actions, so no incremental integration benefit was established.

The original learned coordinator receiving exact conditional domain component ranks selected four of four optimal actions, achieving zero regret. This is a privileged, offline control. It shows that the supplied domain information and this coordinator were sufficient on these four positions. It does not establish that perfect advice alone guarantees optimal decisions under arbitrary integration, objectives, hidden information or adversarial response.

At `62027005-t1-a2`, unchanged AB and Learned AB selected `recruit:0:-1::` with zero regret. All learned advisor arms and shuffled advice selected `recruit:1:-1::` with 5.230769 regret. This single wrong tie-break accounts for the entire increase relative to Learned AB. Separately, Learned AB inverted the industrial baseline ranking on the fit data: its effective industry coefficient was negative (0.0590442278 - 0.0957030567), selecting wait in the first exam seed with regret 5.6 and expansion in the second with regret 0.091667. Thus both inaccurate advice and integration instability need examination.

## 5. GS04B1: discover mathematical specialization before training

GS04B1 supplied observation-only two-hypothesis trajectories, checkpointed at ticks one and four. The tested numerical targets were terminal mean scalar, comparison against a reference action, terminal hypothesis win fraction, and multi-checkpoint win fraction. The fractions count ties as one half and are not calibrated event probabilities. Forecasts are hypothetical reconstructions, not actual hidden outcomes. The old formula prompts had different inputs, so improvements over the original formula cannot be attributed to wording alone.

The existing Wide readout was used for each of the four new representations; equal-rank Wide blending and transfer of the existing LoRA combined readout were evaluated. A Wide+LoRA arm blends Wide scalar with LoRA combined. The following results are direct examination measurements, not new fit-selected policies.

| Representation | Military pair accuracy | Military domain regret | Economic pair accuracy | Economic domain regret |
|---|---:|---:|---:|---:|
| formula-Wide | 47.59% | 2.1500 | 57.33% | 1.2125 |
| Wide-scalar | 36.68% | 2.7000 | 48.02% | 1.5375 |
| Wide-pairwise | 41.04% | 3.5000 | 63.53% | 0.7625 |
| Wide-probability | 41.99% | 3.2750 | 61.21% | 0.4500 |
| Wide-trajectory | 54.35% | 2.8500 | 61.12% | 0.9000 |
| Wide-blend | 44.61% | 3.2750 | 64.78% | 0.4500 |
| LoRA-combined | 71.56% | 1.5750 | 50.95% | 3.2500 |
| Wide+LoRA | 60.26% | 1.5000 | 39.70% | 1.1625 |
| AB | 44.83% | 0.6500 | 49.48% | 2.2750 |
| constant | 50.00% | 1.9250 | 50.00% | 2.7750 |
| forecast-scalar | 74.19% | 1.0750 | 73.19% | 0.7000 |
| forecast-pairwise | 63.59% | 1.0750 | 67.63% | 0.9125 |
| forecast-probability | 72.55% | 1.0750 | 72.07% | 0.2625 |
| forecast-trajectory | 68.70% | 0.1500 | 57.20% | 0.9750 |

Interpretation:

- Economic Wide probability and Wide blend both achieve 0.450 domain regret, an 80.2% reduction relative to AB (2.275), and a 62.9% reduction relative to original formula-Wide (1.2125). The blend has higher pair accuracy (64.8%) than probability (61.2%). These are retrospective leaders, not independently qualified selections.
- Military LoRA-combined reaches 71.6% pair accuracy, whereas Wide+LoRA gives the lowest neural specialist military regret (1.500). Neither beats AB's military domain regret of 0.650. Better average ordering is not sufficient to guarantee better best-action selection.
- The exact observation-only forecast trajectory achieves 0.150 military regret, and forecast probability achieves 0.2625 economic regret. Useful domain information is present in the supplied hypothetical forecasts. Neural extraction can lose this information; forecast arithmetic itself is imperfect and different representations target different quantities. Preserve both non-neural and neural controls. Do not train a neural head merely to reproduce arithmetic already available cheaply unless that serves a separate measured research objective.
- The fit-only selection, including both leave-one-fit-seed-out folds, chose formula-Wide for military and Wide-scalar for economics. The chosen economic representation has domain regret 1.5375, not the retrospective 0.450 leader. Selecting by domain regret on four fit positions does not establish reliable transfer or guarantee downstream utility improvement. The best domain specialist and most useful marginal advisor need not be the same.

## 6. GS04B1: incremental advice and decision authority

Let A, M and E denote centered candidate ranks of the unchanged AB, fit-selected military and fit-selected economic outputs. The single-advisor fixed policies are A + 0.5 M and A + 0.5 E. The dual-advisor policy is A + 0.25(M + E). This keeps the AB coefficient at one but does not guarantee that its action ranking remains unchanged. The residual arm is A + w_M M + w_E E, with nonnegative weights learned from cross-fit predictions (w_M = 0, w_E = 0.0640390731). The forecast-fixed and exact-domain-fixed controls use the dual-advisor rule with forecast scalar ranks and privileged terminal component ranks respectively.

| Decision architecture | Mean overall regret | Optimal / 4 |
|---|---:|---:|
| AB | 1.517628 | 1 |
| AB+military-fixed | 2.825321 | 0 |
| AB+economic-fixed | 0.095833 | 3 |
| AB+both-fixed | 0.134295 | 2 |
| AB+residual | 1.517628 | 1 |
| shuffled-fixed | 1.441987 | 1 |
| shuffled-residual | 2.825321 | 0 |
| forecast-fixed | 1.421795 | 2 |
| exact-domain-fixed | 1.517628 | 1 |

| Examination position | AB action / regret | AB+economic-fixed action / regret |
|---|---|---|
| 62027005-t0-a1 | `expand:2:-1::` / 0.383333 | `expand:2:-1::` / 0.383333 |
| 62027005-t1-a2 | `recruit:0:-1::` / 0.000000 | `recruit:0:-1::` / 0.000000 |
| 62027006-t0-a1 | `wait:-1:-1::` / 5.533333 | `expand:2:-1::` / 0.000000 |
| 62027006-t1-a2 | `recruit:1:-1::` / 0.153846 | `recruit:0:-1::` / 0.000000 |

The economic-only fixed arm reduces mean strategic regret from 1.517628 to 0.095833 (93.7%) and increases optimal decisions from one to three. Industry regret falls from 2.958333 to 0.191667; military decision regret falls from 0.076923 to zero. Seed 62027005 is unchanged (0.191667); seed 62027006 improves from 2.843590 to zero. Most of the gain comes from correcting a single high-regret industrial wait decision; shuffled-fixed advice also corrects that particular decision but makes a large military error elsewhere. The original economic-only shuffled control in GS04B1 is absent: shuffled-fixed shuffles both advisors, so future economic-only confirmation needs a matched shuffled-economic control and multiple deterministic permutations.

This is evidence that advice can be useful outside its specialist's nominal action domain. It is not a 93.7% increase in general intelligence, a demonstrated gain in live civilization capability, or proof of broad generalization. There are only four previously examined positions, two per role, and neither capital nor territory loss opportunities. The economic advisor's contribution to selecting different actions is real on these cases; its robustness remains open.

The dual-advisor arm is slightly worse than the economic-only arm. The fit-derived residual arm leaves all AB selections unchanged. The exact-domain-fixed arm also leaves all AB selections unchanged, whereas the original learned privileged control was optimal on all four. Accurate advice is not by itself sufficient under every integrator. The method of synthesis, relative influence, preservation of useful baseline judgment, and decision context are independent research problems. Do not conflate GS04B's privileged learned control with GS04B1's privileged fixed control.

## 7. Research requirements preserved for subsequent work

The architecture must expose competence at three distinct levels:

1. A focused faculty should solve a well-defined numerical problem with measurable accuracy, top-action regret where relevant, and informative-case coverage. Examples include survival, attrition, logistics, vulnerability, opportunity, relative trajectory, production, resource sufficiency and distribution. These examples are research candidates, not established competent faculties.
2. A specialist advisor should combine only independently evaluated faculties into useful domain information. A specialist may use different representations or heads for different faculties. It may supply uncertainty or abstain from an unsupported assertion; it does not eliminate legal candidates or issue actions.
3. The decision-level intelligence should use advice to improve overall utility and worst-case outcomes across institutional roles, including conflicts between specialists. Evaluate advisor marginal contributions, agreement and disagreement, not merely aggregate domain accuracy. A hierarchy is warranted only where each extra level provides measurable value.

Preserve existing AB, AB4, the original formula-Wide specialists, the GS04B1 economic scalar and the exact/forecast controls. Preserve original model and checkpoint identities and independent train/exam boundaries. Do not overwrite the historical reports. Use numeric readouts and game-law outcomes, without text parsing, scripted strategic choices, legal-action pruning, or affixes at this stage. Keep runtime reports and reproducible receipts under the established report roots. Additional head or backbone training is not ruled out; first establish whether the remaining gap is in the observation, forecast, representation, extraction, or synthesis.

## 8. Proposed GS04B2 — focused faculty decomposition and fresh qualification

This section is a prospective experimental specification, not a report of completed results.

A. Freeze the successful economic scalar advisor and its fixed contribution as a reference before seeing fresh labels. Compare against Wide probability and Wide blend as separate candidates. For military intelligence, compare unchanged AB, LoRA-combined, Wide+LoRA, and appropriate trajectory controls; do not assume a higher pair accuracy is sufficient. Formulate smaller military faculties only where meaningful ground truth can be obtained from unchanged game-law replay. Measure survival, relative losses and resource sustainment separately before attempting a compound military score. If a proposed faculty has no informative target variation, report it as untested.

B. Generate diverse positions on entirely new universe seeds, including industrial and military actions, cross-domain actions when admitted, and genuinely informative survival/territory crises with legal preserving and losing alternatives. Use fit-only representation and integration selection; keep a fresh sealed final exam untouched. Inference sees observations and lawful hypothetical projections only. Exact actual replay components are examination labels or explicitly privileged controls. Cap native screening calls per invocation and admit whole legal sets only; do not quietly discard difficult actions. Use CPU replay first and small matched blocks to control GPU costs. Record all excluded fixture blocks and why they were excluded.

C. On identical targets compare AB, economic-only, military-only and both; include matched no-advice, repeated shuffled single- and dual-advice, fixed integration, original learned integration and nonnegative residual variants. Include corresponding exact and observation-only arithmetic controls for each integration architecture. Do not allow an old result on the reused exam positions to count as a fresh qualification. Where possible assess complementarity conditional on baseline uncertainty and on decision role; any learned confidence mechanism must be fitted without final exam labels.

D. Evaluate specialist domain regret, informative pair accuracy, action-specific error and tail regret; evaluate strategic mean/worst-case regret, changes relative to AB, optimal decisions, avoidable capital and territory losses, and differences by seed and role. For a fresh admission require reproducible positive marginal decision value beyond AB and matched shuffled advice, with no newly introduced avoidable catastrophic losses on informative crisis fixtures. Report uncertainty and sample size, not just averages. Test robust integration with exact advice to determine whether the ceiling is actually accessible. No promotion solely because a probe has higher pair accuracy.

E. Only after independent evidence of incremental decision value conduct matched closed-loop gameplay. Preserve the original opponents, game laws, legal action sets, independent seeds and existing controls. Assess civilization capability and survival over time, not simply local conditional regret. If a focused faculty still cannot use available information effectively, proceed to targeted numerical readout development using strength-aligned supervision and fresh examinations. If the forecast lacks information, address that boundary instead of blindly training a readout.

## 9. Findings to carry forward

The strongest demonstrated result is not that an advisor hierarchy is universally optimal. It is that the general decision layer can benefit from separately exposed domain information, and that the observed contribution depends on mathematical representation, domain, and synthesis. The economic advisor has shown promising cross-domain decision value without new gradient training. The military specialist has not yet surpassed the existing AB domain baseline. Exact advice is powerful in the earlier learned coordinator but ineffective under the later fixed combination on these cases. The research program is therefore to build intelligence from independently competent faculties, each aligned with demonstrated mathematical strengths, and verify the usefulness of their composition on new situations before relying on it in the actual game.
