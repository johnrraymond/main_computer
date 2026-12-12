# SC08 GS03 — Unconditioned intelligence: findings and research direction

> **Current disposition (2026-12-11):** Historical faculty-specific evidence is retained. Do not choose generic Wide or the failed native geometric probability transfer for new integration, or infer contextual control from the narrow probability result. See [the binding deprecation policy](INTELLIGENCE_QUALIFICATION.md#0-method-admission-and-deprecation). Historical findings and commands below are preserved for reproduction, not a recommendation to repeat them.

Status: evidence and research decisions through GS03P3, 2026-12-08. Diagnostic research, not production admission. This document supplements [the governing SC08 requirements](SC08_AFFIX_COMPETITIVE_RESEARCH.md), not replaces them. The earlier experimental specifications remain historical records. The sequence proposed in GS03A is refined by the evidence below.

## 1. The problem we are actually solving

The objective is a real autonomous grand-strategy universe, not a mathematical examination for its own sake. An AI must exercise judgment through the same game authority, available observations, legal orders and state transitions as a human. It must recognize threats, opportunities and institutional objectives, act in unfamiliar circumstances, and sustain a functioning civilization. Affixes will eventually differentiate dispositions and be investigated through controlled transformations and experience; raw affix experiments and completion conditioning remain deferred while unconditioned competence is being established. The existing completion implementation and evidence must be retained.

The new governing research proposal is to **restructure the mathematical questions around the intelligence that can actually be recovered**, rather than assume a single scalar calculator is the correct interface. Change the prompt, representation, extraction, objective or coordination of numerical heads; do not simplify the game or replace intelligence with authored strategies. The game laws remain exact. Numerical decisions must directly determine legal orders without parsing generated prose, extracting JSON answers, keyword-to-action mapping, hidden heuristic fallback, or access to authoritative future labels during live inference. Numerical transport and generic coordination are permissible research mechanisms; neither is a substitute for demonstrating intelligent choices. Distinguish lawful simulated forecasts from offline counterfactual truth. Preserve the human/AI authority and visibility boundary.

The current working hypothesis is complementary intelligence: a representation can support several mathematical perspectives on the same state and alternatives. Different perspectives may recover different useful capabilities. A single fixed average is not necessarily an adequate decision authority. General mathematical competence remains a research goal, but we should not require every foundation to be solved before testing whether a different representation achieves the actual game objective.

## 2. Evidence chronology and provenance

All numerical results below are from the user's completed run reports, not a new execution in this documentation patch. The report schema and plan hash identify the evidence; run roots are relative to `runtime/reports/space-captain-sc08b/` in the main repository. Keep the corresponding plans, source identities, captures, training checkpoints and full per-position records. Do not delete the interrupted large-run cache or overwrite historical checkpoints. The same archived positions recur across the bakeoffs; repeated measurement is not independent replication.

| Run | Report/root | Qualification |
|---|---|---|
| GS03 | `GS03-baseline-01/report.json` | HELDOUT_DIAGNOSTIC_NOT_LIVE_POLICY_ADMISSION |
| GS03A1 | `GS03A-screen-01/report.json` | SMALL_SCREEN_NOT_PRODUCTION_ADMISSION |
| GS03P | `GS03P-prompt-modes-01/summary-report.json` | MATCHED_SMALL_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION |
| GS03P2 | `GS03P2-prompt-bakeoff-01/summary-report.json` | MATCHED_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION |
| GS03P3 | `GS03P3-complementary-01/summary-report.json` | SMALL_COMPLEMENTARY_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION |

- GS03: `sc08.gs03.unconditioned.v1`; plan `972c8310fbe63339cd83ff61f84024c67703d2129270d68eb1f38ef9863d147f`. Supplied evidence `Pasted text(20261208-173501).txt`, SHA-256 `829d5b73cb0a97a3e596789cffdff3a40d5da7ce256ca132f883f70e6e576932`.
- GS03A1: `nanojev.gs03a.screen.v1`; plan `9807c093f420b387fe7b97329620637b4f54e0478081e417c25bdace6192d8fb`. Supplied evidence `Pasted text(20261208-184727).txt`, SHA-256 `0569898166a2449f8a45ad776bc88cf2078c9062e470fabac89c686a97e91524`.
- GS03P: `nanojev.gs03p.prompt-modes.v1`; plan `547ab1408e1f7d8e18f06068001157d2c4ee0df8d2a2b2ee4d61e96ddf699415`. Supplied evidence `Pasted text(20261208-190750).txt`, SHA-256 `7997b99d127fad49552a11397656107a8bae9f1c701239d8099a31e0bc87644a`.
- GS03P2: `nanojev.gs03p2.small-prompt-bakeoff.v1`; plan `c33b515c787366ac42f1f55db01dad89ec03b28886a5f6ed1971f93fa875686e`. Supplied evidence `Pasted text(20261208-192600).txt`, SHA-256 `3519754099c52cb998ef409770511eb62fdee03736a9183a3542684a781437d1`.
- GS03P3: `nanojev.gs03p3.complementary-intelligence.v1`; plan `1bf1a1cde13196da65e7b0ccd5906c6774444ccc84b763d6b54f88a838fba098`. Supplied evidence `summary-report.json`, SHA-256 `ca7f5df37413381c98db1b1d067ee6275da72ae9e2a625d7bee626d58f4b2ac1`.

## 3. GS03: separate game forecasting from learned judgment

GS03 evaluated 21 positions (12 fit, 9 held out), five prompt/projection formulations, 545 alternatives per formulation, and 2,725 model calls. The held-out positions are three seat rotations of one competitive specialization, not nine independent worlds. Common responsive truth is the comparison target; regret is the difference between the best legal action's conditional outcome utility and the selected action's utility, averaged by position. It is not prediction MAE. Pair accuracy is ranking accuracy; ties and uninformative positions require explicit treatment. Capital and territory loss counts are separate from aggregate utility.

| Formulation | Native pair accuracy | Native regret | Exact forecast regret | Ridge-truth regret | Ridge-truth avoidable capital losses |
|---|---:|---:|---:|---:|---:|
| original-one | 0.514 | 2.625 | 1.004 | 2.719 | 2 |
| compact-one | 0.412 | 2.274 | 1.004 | 0.973 | 0 |
| compact-wait | 0.379 | 3.070 | 1.055 | 1.088 | 1 |
| compact-responsive | 0.362 | 2.890 | 0.582 | 2.290 | 2 |
| rich-responsive | 0.429 | 2.226 | 0.582 | 1.989 | 2 |

Common random regret was 2.271. Four native formulations exceeded that regret. Responsive exact forecasting improved over passive waiting (1.055 to 0.582 regret, 2/9 to 7/9 optimal decisions), without establishing reliable survival. The compact-one ridge-truth control already avoided both historical capital losses in GS03. Thus the later P2 finding is not the first such result in the entire research program; its significance is a new prompt/readout combination followed by a newly inspected crisis witness in P3. The two axes of failure are forecast quality and extraction/decision quality. Exact forecast arithmetic is not an oracle of the responsive replay. Do not treat a weak learned head as proof the game must be simplified, or a successful exact calculation as proof that the strategic objective is adequate.

## 4. GS03A1: small head-training screen

The original GS03A plan required 8,028 unique prompts per backbone mode (16,056 total forwards). It was interrupted in favor of the smaller screen. GS03A1 completed with 600 train, 180 dev, 240 exam and 119 historical regression rows (1,139 rows, 982 unique prompts; 87.8% reduction in unique prompts). It tested 24 arms, including 18 neural training arms, on frozen base and LoRA representations. The backbone remains the same Qwen3-0.6B checkpoint; base means adapter disabled. The exam has seven strategic positions; regression has six. No training-prompt overlap with the other splits was reported. All ten synthetic families are covered, but not all 146 game families and no commerce position in the strategic exam. Reported artifact bytes: 675,992,865. Reuse compatible activation blocks rather than pay for repeated backbone inference. Do not interpret the full planned deck as completed.

| Head | Dev-selected step | Dev selection loss at 0 | Best dev loss | At 300 |
|---|---:|---:|---:|---:|
| lora-continued-wide | 0 | 1.418 | 1.418 | 2.220 |
| lora-continued-revised | 0 | 1.418 | 1.418 | 2.091 |
| lora-fresh-wide-final | 50 | 2.072 | 1.325 | 2.160 |
| lora-joint | 50 | 1.807 | 1.442 | 1.764 |
| lora-consequences | 50 | 0.960 | 0.175 | 0.211 |
| base-fresh-wide-selected | 200 | 2.006 | 1.419 | 1.829 |
| base-outcome | 50 | 3.515 | 1.526 | 2.560 |

Loss is only comparable within a given objective/arm, not across arbitrary training objectives. Both continued Wide objectives chose step zero; fresh Wide with the same final-layer input chose step 50. This is evidence against blind continuation at the tested learning rate and curriculum, not proof that the inherited weights cannot improve. Both modes selected `layer9_final` on dev from the five extraction options; extraction is material. The LoRA joint head reduced exam regret from the continued/original Wide's 3.049 to 0.686 (77.5%) but did not resolve the two historical capital losses. Base geometric achieved 0.762 strategic truth ranking with regret 1.420; base fresh Wide using the selected representation achieved regret 1.242. Random was 1.693. Exact arithmetic achieved zero regret on these seven exam positions. Ranking and selected-action regret can disagree.

### Mathematical competency witnesses

Best observed within-tolerance fractions by synthetic family (different heads; not a single qualified intelligence):

| Family | Exam questions | Best observed accuracy | Witness |
|---|---:|---:|---|
| arithmetic | 6 | 0.0% | lora-geometric |
| signed_difference | 15 | 20.0% | base-geometric |
| zero_line | 10 | 20.0% | lora-geometric |
| magnitude | 9 | 33.3% | base-fresh-wide-selected |
| comparison | 6 | 33.3% | base-geometric |
| probability | 9 | 77.8% | base-geometric |
| ratio | 9 | 11.1% | base-fresh-wide-selected |
| weighted_aggregation | 6 | 0.0% | lora-geometric |
| temporal | 9 | 0.0% | lora-geometric |
| composition | 6 | 16.7% | base-geometric |

Probability (7/9 within tolerance on base geometric) was the strongest observed synthetic family, with relative ranking also promising. The other families, particularly signed differences, zero line, arithmetic, aggregation and time, are weak. This justifies a prompt-formulation test, not an assertion of universal probability competence. Exact numerical accuracy, calibrated risk estimation, ordinal judgment and outcome selection are distinct. Base and LoRA each have advantages depending on the readout; neither dominates universally. The multi-dimensional consequence heads also have differing strengths, motivating specialized capabilities rather than one scalar bottleneck. Small counts, one seed, and post-hoc best-family selection preclude independent qualification.

## 5. GS03P: formulate questions around accessible intelligence

The operator proposed restructuring game prompts around stronger mathematical modes. GS03P reused complete legal sets and the same forecast information for matched scalar, relative and probability formulations, with exact controls. Nine positions (3 fit, 4 exam, 2 historical crisis), 92 candidates, 570 new forwards plus cache imports. Capture time 72.328 reported seconds (not end-to-end time). No additional neural optimization. Ridge fits use train only. The frozen heads are scalar-trained transfer diagnostics.

| Original Wide prompt mode | Exam regret | Historical crisis regret |
|---|---:|---:|
| original | 2.814 | 4.245 |
| matched_scalar | 0.377 | 0.730 |
| relative | 2.655 | 3.963 |
| win_probability | 2.178 | 2.895 |
| component_probability | 2.580 | 2.721 |
| survival_probability | 0.931 | 3.739 |

The matched scalar prompt reduced original Wide exam regret by 86.6% and historical crisis regret by 82.8% without changing its weights or exact mathematical objective. That makes question construction/information organization a first-class research dimension. It does not establish that probability is a superior universal interface. Component-probability matched ridge MAE was 0.144 (base) and 0.146 (LoRA) in exam; bounded values alone do not establish calibration or improvement over a constant baseline. Survival probability exact labels were uninformative in all six evaluation positions. All learned configurations failed at least one historical crisis. Perfectly calculating a non-discriminating target cannot solve the decision. These probabilities describe two assumed forecast hypotheses, not calibrated real-world or simulated event frequencies. Probability of outperforming waiting, component improvement, and expected utility are different mathematical objectives.

## 6. GS03P2: direct comparison and trajectory formulation

Same nine positions and 92 alternatives, 348 unique prompts per mode including 228 imported, 240 new forwards and 34.656 reported capture seconds. No gradient training. A fixed non-wait anchor connects every legal alternative; one reversed comparison per position tests order sensitivity. Combined means fixed equal ranks of pairwise, component probability and trajectory; no exam-selected weights. Trajectory compares an isolated tick and responsive horizon, not a complete path under the same policy.

| Candidate | Exam regret | Historical crisis regret | Crisis losses |
|---|---:|---:|---:|
| lora-native-wide/original | 2.814 | 4.245 | 2/2 |
| lora-native-wide/matched_scalar | 0.377 | 0.730 | 1/2 |
| lora-joint/original | 0.075 | 4.707 | 2/2 |
| base-matched-ridge/combined | 0.377 | 0.410 | 1/2 |
| lora-matched-ridge/combined | 1.132 | 0.000 | 0/2 |
| lora-matched-ridge/trajectory | 2.363 | 0.000 | 0/2 |
| lora-centered-ridge/trajectory | 2.482 | 0.000 | 0/2 |
| original | 0.000 | 1.421 | 1/2 |
| pairwise | 1.010 | 4.137 | 2/2 |

The LoRA matched-ridge combined arm recovered optimal decisions on both historical crisis positions and beat random ordinary regret (1.669). Trajectory alone did likewise in crisis but not ordinary positions. Learned direct ternary comparisons achieved 26.8–31.7% exam accuracy on 41 forward edges; several scalar-trained heads gave out-of-range answers. Even exact pairwise ranking failed both crisis positions: collapsing magnitude into ordinal labels and comparing against one anchor can create decision-destroying ties. Deprioritize this specific ternary-anchor formulation as an independent decision authority; do not assume all relational representations are disqualified. Combined results may retain useful signals from individually weak components; ablate before removing them.

## 7. GS03P3: complementary ordinary and crisis intelligence

Completed, 240 new forwards, 33.764 reported capture seconds, 468 unique prompts per mode (348 imported). All fits remain on the original three training positions. Fixed equal midrank blends, not adaptive crisis detection. New worst-case questions request minimum utility of two assumed responsive hypotheses. Exact arithmetic controls calculate their declared formulations, not inaccessible replay truth.

Fresh archive selection added only two complete positions: competition-passive step 92 industry actor a01, four legal actions; heldout-F-mobilization-rotation-1 step 219 military actor a02, five legal actions (recorded loss step 243). The second rotation was skipped because no complete affordable new position with available projections existed. The new crisis is a previously unexamined state in a familiar world, not an independent universe. It contains one real avoidable capital-loss opportunity under the specified replay; the two historical positions contain two. Ordinary positions have none. Report loss rates with this denominator rather than all positions.

| Configuration | Exam (4) regret | Historical crisis (2) regret | Fresh ordinary (1) regret | Fresh crisis (1) regret | Pooled (8) regret | Avoidable capital losses (3) |
|---|---:|---:|---:|---:|---:|---:|
| A/wide-context | 0.377 | 0.730 | 1.067 | 6.060 | 1.262 | 2/3 |
| B/lora-combined | 1.132 | 0.000 | 1.067 | 0.000 | 0.699 | 0/3 |
| C/base-combined | 0.377 | 0.410 | 0.250 | 0.000 | 0.322 | 1/3 |
| D/lora-trajectory | 2.363 | 0.000 | 0.000 | 0.000 | 1.181 | 0/3 |
| E/wide-plus-trajectory | 0.377 | 0.000 | 0.000 | 6.252 | 0.970 | 1/3 |
| F/joint-plus-crisis | 1.215 | 1.474 | 0.000 | 0.000 | 0.976 | 1/3 |
| F2/wide-plus-lora-combined | 1.191 | 0.000 | 1.067 | 0.000 | 0.729 | 0/3 |
| control/exact-scalar | 0.000 | 1.421 | 0.000 | 3.537 | 0.797 | 2/3 |
| control/exact-trajectory | 1.037 | 1.421 | 5.133 | 3.537 | 1.958 | 2/3 |
| control/exact-combined | 0.000 | 1.421 | 0.250 | 3.537 | 0.829 | 2/3 |
| reference/joint-original | 0.075 | 4.707 | 1.067 | 6.060 | 2.105 | 3/3 |
| G/lora-worst-case | 2.548 | 3.233 | 0.000 | 6.060 | 2.839 | 2/3 |
| G/lora-wide-plus-worst | 0.377 | 0.000 | 0.000 | 6.060 | 0.946 | 1/3 |
| G/lora-combined-plus-worst | 1.191 | 3.233 | 0.000 | 0.000 | 1.404 | 1/3 |
| G/base-worst-case | 1.990 | 2.497 | 0.000 | 0.000 | 1.619 | 2/3 |
| G/base-wide-plus-worst | 0.449 | 3.451 | 0.000 | 6.060 | 1.845 | 3/3 |
| G/base-combined-plus-worst | 0.449 | 4.309 | 0.000 | 0.000 | 1.302 | 2/3 |
| G/wide-worst-case-frozen | 1.023 | 2.497 | 5.133 | 6.060 | 2.535 | 3/3 |
| control/exact-worst-case | 0.000 | 1.421 | 0.000 | 3.537 | 0.797 | 2/3 |

Pooled regret is a descriptive equal-position mean: (4 × exam + 2 × regression + fresh ordinary + fresh crisis)/8. It is not a population estimate or a new qualification score. Ordinary regret and catastrophic loss are separate objective dimensions. B (LoRA combined) is the strongest pooled utility result among configurations with no avoidable capital loss (0.699); C (base combined) is the strongest pooled result overall (0.323), but loses one capital. D (LoRA trajectory) chooses the optimum in both new positions and all three crisis positions, yet performs worse than random on the four ordinary exam positions. F2 also avoids all three losses. B, D and F2 all choose optimal actions on the new crisis. Exact scalar, exact combined, exact trajectory and exact worst-case all fail the new crisis and one historical crisis. This supports investigation of learned decision geometry beyond exact arithmetic on imperfect forecasts; it does not establish superiority to an omniscient oracle or in live campaigns.

Counterexample to naive averaging: E (Wide + trajectory) preserved ordinary exam performance and historical survival but loses the capital in the fresh crisis, whereas D alone selects the optimum. Worst-case minimum utility alone is not a sufficient crisis objective: exact worst-case matches exact scalar regret/loss counts; LoRA worst-case ridge fails the fresh crisis. Worst-case formulations may still contain complementary signals but are not promoted. A proper minimax investigation needs informative plausible adverse trajectories, not simply the minimum of two forecasts which miss the threat. The best learned selection can disagree with its exact teacher because the teacher objective/forecast is imperfect; do not mistake this for demonstrated accurate numerical probability estimation.

## 8. Research decisions and next experiment (proposed, not executed)

Retain the original three-run structure: (1) diagnostic recovery and prompt/coordination research, (2) targeted representation training where warranted, (3) independent strategic qualification. The P-series refines Run 1. Do not undertake broad LoRA training simply because the original plan said to do so. The operator's goal is to achieve intelligent gameplay through available capabilities; the best next use of resources is a small complementary coordination bakeoff with unfamiliar positions.

Freeze B, C, D as the leading research candidates and A as the original-Wide reference. Preserve F2 as a survival-oriented comparator. Implementations and artifacts remain versioned; no new production default. Evaluate B+C, C+D, and optionally B+D as fixed generic rank combinations, plus a learned coordination candidate only if training data are sufficient. Compare against constituent heads and exact controls. An adaptive gate is a hypothesis, not yet a feature: it should use available observation/activation and head-agreement information, not known loss labels, actor IDs, scenario names, archived chronology, or manually programmed crisis responses at inference. Learn only on training data; freeze selection, weights, gates and thresholds before testing. If training coverage is inadequate, report BLOCKED for adaptive learning instead of fitting to test positions. Report whether head disagreement actually predicts errors or consequential loss on untouched cases. Separate ablations of prompt, backbone, extraction and readout from changes in target or aggregation. Preserve B's constituent signals until their marginal contribution has been tested.

Keep the next run small: cache-only comparisons first, then target approximately 240 new unique prompt/model evaluations, hard ceiling 400 across both modes; select whole legal sets within budget, not partial action menus. Allocate almost all new calls to unfamiliar decision positions rather than more question variants. Seek both ordinary and informative crisis opportunities, with additional distinct world seeds/topologies wherever affordable. Use label-blind selection for the ordinary sample and predeclared threat-stress sampling for crises; disclose sampling and skipped cases. Generate exact conditional counterfactuals offline for assessment, not for live decision selection. No gradient or LoRA training in the initial fixed-combination screen. Any learned coordinator should have a small independent fit/dev corpus and a separate sealed evaluation; if additional budget is needed, make it a separate run. Maintain explicit cache identity, plan hashing, progress and resumption. No new huge corpus or full Cartesian tournament by default. The proposed budget is a ceiling/target, not a promise of a specific wall time or sufficient statistical power.

Selection criteria: avoid catastrophic losses where a lawful alternative would avoid them; compare utility regret and ranking on the same complete positions; measure ordinary trade-offs, optimal choices, capital/territory loss opportunities, and performance by institutional role. Distinguish false alarms (conservative actions sacrificing ordinary opportunities) from missed threats. Report head disagreement and ablations; do not choose a winner on a composite that hides survival failure. Current three-crisis evidence motivates a larger independent witness, not a statistical threshold. Use fresh sealed worlds and action states for confirmation; if necessary expand only the promising configurations. The future live campaign must assess sustained behavior, resource and institutional development, autonomous response to unfamiliar opponents, and lawful human takeover/return. Do not use offline truth or scenario-conditioned switches in production.

## 9. Qualification boundary and preservation law

Established: native numerical execution exists in the prior game harness; the head-training screen completed; prompt wording/organization can substantially alter decisions on matched states; several distinct readout/formulation combinations achieved lower regret than the prior Wide; three configurations avoided three observed avoidable capital losses including one new archived state. None establishes general strategic intelligence, calibrated future probabilities, independent competitive superiority, learned adaptive coordination, or affix effectiveness. All P-series positions reuse familiar topology and continuation laws; the only new crisis witness is still in a historically examined rotation. No live closed-loop campaign with these new architectures has been certified. No production checkpoint is replaced. The B07–B12 research gates and the original dictionary/morphing/experience-coupling requirements remain outstanding. Restore affix research only after establishing suitable unconditioned intelligence, and preserve all prior artifacts and negative results.

Research principle: **maximize information gained per experimental run, not question count or training duration.**
