# SC22 — Probability-function substitution

> **Current disposition (2026-12-11):** Base-geometric native transfer is deprecated; historical ridge substitution is retained as bounded evidence but deprecated as the foundation for contextual individual-shim integration. Exact probability functions remain retained. See [the binding deprecation policy](INTELLIGENCE_QUALIFICATION.md#0-method-admission-and-deprecation). Historical findings and commands below are preserved for reproduction, not a recommendation to repeat them.

## Governing correction

SC21 live frozen-Wide opening-turn run (`SC21-first-1`, operator-supplied console summary, 2026-12-10): 300 model calls, 150 paired comparisons, 150 abstentions, zero neural selection overrides. The three individual reference arms and mathematical trajectory arm each changed one decision. Nomination-math and nomination-wide each nominated six roots and selected one, but the Wide nomination comparisons all abstained. Identical turn totals do not establish identical actions or neural competence. Do not extend the generic Wide signed-preference tournament as the primary integration path. Preserve its historical sources and negative evidence.

The earlier GS03 screen found 7/9 synthetic probability questions within tolerance for the base-geometric readout (post-hoc best-family result, narrow sample); GS03P found component-probability matched-ridge MAE of .144 base and .146 LoRA in its small examination; GS03P2/P3 observed complementary trajectory and component readouts. These findings justify a transfer experiment, not admission. See [GS03 findings](SC08_GS03_INTELLIGENCE_RESEARCH_FINDINGS.md), [GS03P](SC08_GS03P_PROBABILITY_RELATIONAL_PROMPTS.md) and [GS03P3](SC08_GS03P3_COMPLEMENTARY_INTELLIGENCE.md). The probability targets are conditional frequencies under two supplied observation hypotheses, not empirical enemy-action probabilities. SC16D's separate Bayesian posterior/arms-race faculties are not silently reinterpreted as calibrated opponent intent.

## Exact mathematical reformulation and neural substitutions

Retain native legal actions, SC18 security tier and dominance, SC20C relative-power control, native simulation and execution, fixed opponent policies, role objective weights, and the existing four-turn responsive horizon. The original SC20C relative-only planner is the `math` arm. Reuse the observation-bound isolated forecast bridge from SC21; both hypothesis paths, all five historical objective components, and initial/minimum retention counts come from the existing native forecasts. Wait is a reference, not necessarily an eligible action. No hidden realized outcomes enter the prompts.

The exact historical probability operators are C = sum_h p_h sum_f normalized_w_f win(candidate_hf,wait_hf), and T_p = (1/2) sum_checkpoint sum_h p_h win(weighted_utility(candidate),weighted_utility(wait)). Here win is 1 for greater, 0 for less, 1/2 for equality using historical epsilon 1e-8; p=(.65,.35). T_p uses one isolated tick and the four-turn responsive endpoint. C uses responsive endpoints. The original GS03P and GS03P2 prompt constructors and independent scalar-loop references must agree before a decision. These are computable reference functions. They are not an estimate of actual future enemy intent.

Old score: .75 U + .0625 (G+B+T+W) + .4 R where R is the SC20C relative term for military candidates with that term available. New score: .75 U + .0625 (C+B+T_p+W) + .4 R. U, B, W and R are retained. G and T are replaced by probability operators, not claimed to be numerically equivalent to them. The existing 75/25 allocation and four-slot weighting are retained for the first matched examination; no newly tuned coefficient. This is a changed exact mathematical objective, to be tested independently before attributing effects to the model. The existing native argmax transport records the selected eligible key; recomputed actual new values are preserved in each decision receipt. Stable tie-break prefers the incumbent, then the old score and legal index.

| Arm | C | T_p |
|---|---|---|
| math | original G | original T |
| probability-math | exact | exact |
| component-geometric | historical base geometric | exact |
| component-ridge | historical base component-probability matched ridge | exact |
| trajectory-lora | exact | historical LoRA trajectory matched ridge |
| both-ridge | historical base component ridge | historical LoRA trajectory ridge |

The geometric readout is loaded from its saved GS03A1 file with GS03P hash binding. The matched ridges are reconstructed from the original GS03P2 three training groups, with historical held-out prompt exclusion and original representation and fixed regularization. No fitting on SC22 game decisions; verify parity with the original scalar ridge calculation. Verify the GS03P/GS03P2 plans, parent/deck/cache receipts, source hashes, actual model tensor identity, tokenizer, dtype, context and execution identity. Disable the adapter for base captures; retain it for LoRA captures. No native Wide score, generic final-logit extraction, ordinal tournament or affix conditioning is used. Keep explicit individual bias/shard work separate until the probability faculties qualify; learned individual probability and preference shards are not established by this patch.

An out-of-range finite neural answer invalidates that decision's neural composition and explicitly returns the original mathematical incumbent. Nonfinite values fail the run. No clipping neural output or feeding the exact teacher into a failed neural slot. Record out-of-range counts, active neural decisions/overrides, exact agreement on active decisions, raw output MAE and a constant-half comparator per operator, training-prompt overlap, prompt and activation hashes, exact score vector, selection and native replay. A fallback never counts as active neural competence. Compare each neural arm against both `math` and `probability-math`. Report non-informative exact probability positions separately from composed score variation.

## Local run

From `nanojev`, with the existing `$py` interpreter or the activated Python environment:

```powershell
$base = "..\runtime\reports\space-captain-sc08b"
$plan = "..\runtime\reports\nanojev_ai16\cfd11cd9206243f6aad048b3b35b49fd-s1602026-b8\plan.json"
python -u -m tools.nanojev_sc22_probability `
    --root "../runtime/reports/space-captain/SC22-first" `
    --ai16-plan $plan `
    --gs03-lineage "$base\GS03P2-prompt-bakeoff-01" "$base\GS03P-prompt-modes-01" "$base\GS03A-screen-01" "$base\GS03A-recovery-01" "$base\GS03-baseline-01" `
    --seeds 62027170 --turns 1 --scenarios directed `
    --arms math probability-math component-geometric component-ridge trajectory-lora both-ridge
```

Historical directories must exist exactly as supplied; no substitute readout if lineage or identity is missing. Change path arguments to the actual original directories if they differ. New output root required. Run CPU-only exact control with `--arms math probability-math` and no lineage if desired. Use the summary's `operators`, `activeNeuralDecisions`, `activeNeuralOverrides`, `fallbacks`, `matchedProbability` and native results before longer campaigns. Initial one-turn comparison tests integration, not generalization; a longer matched examination must exercise informative positions and independent seeds. Do not use one-turn totals alone for admission.

## Backend evidence and limitations

38 tests passed: `python -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc22_probability.py tests/test_sc21_campaign.py tests/test_sc08b_gs03p.py tests/test_sc08b_gs03p2.py`. In the reconstructed NanoJev tree using the supplied SC15H game-law source, the one-turn `math` control completed with 19 replayed transitions and the archived SC21 opening totals. The exact-probability arm executed three native decisions before the execution timeout: ruler research -> reform, industry expansion at system 0 -> expansion at system 1, military recruitment unchanged. All three replay; all three had informative probability values. Twelve additional counterfactual native single-step transitions (four substitution arms at each of those three positions, 50 test-double readouts) replayed successfully. These are not closed-loop neural campaigns. The evidence archive preserves the interrupted prefix and complete math control; final source changes after the run strengthen live lineage and reporting, and the final verifier rechecks the retained decisions. Model files and GS03P2 runtime caches are not in the supplied export; historical loader live execution and the full probability campaign are pending. No production admission; SC18 remains the default. SC20C's independent relative-only examination (one historical improvement, four identical pairs, one minor fleet/energy tradeoff) does not prove universal non-regression. Food sufficiency in betrayal campaigns remains an open problem. No native game law changes.

## Live cutover disposition and next qualification (SC22A)

The operator's completed `SC22-first` report establishes active component-ridge substitution (22 calls, 6/6 active exact agreement, three overrides, no fallbacks) and active trajectory/combined substitution (each four of six exact agreements). Base geometric was out of range on all 22 calls and fell back at all six decisions. No specialist beat its matched constant-half absolute MAE. These observations supersede the pending-live statements in the earlier backend section; they do not admit any specialist to production. The full table and provenance are in [SC22A directional shim qualification](SC22A_DIRECTIONAL_SHIM_QUALIFICATION.md).

The operator's next goal is correctly directed response to individually replaceable and simultaneous shims, not merely lower numerical MAE. SC22A preserves the original five-component probability contracts and frozen lineage, varies objective weights by signed strengths, uses single controls, a five-column L8 and full foldover, and checks new combinations against independent exact probability targets. It also derives readout-feature shims from calibration activations and applies them to held-out forecast features without modifying model tensors. Do not conflate this with the older seven-faculty bias vector or a learned individual affix shard. Generic Wide and invalid geometric heads are not the forward smoke path. No production cutover yet.

## SC22A live evidence and SC22B research continuation

The live shim qualification completed 344 calls with zero exact historical training-prompt overlap. Learned component-probability feature shims were directionally correct on 24/28 informative L8/foldover rows and 7/8 unseen combinations, compared with explicit conditioning's 22/28 and 5/8. Only 4/20 individual learned responses and 2/10 main-effect signs were correct; no combined neutral rows were preserved (0/4). Held-out trajectory directions had zero informative coverage. These results establish preliminary compositional response, not superior strategic competence or cutover admission. See [SC22A](SC22A_DIRECTIONAL_SHIM_QUALIFICATION.md) for complete live disposition, and [SC22B](SC22B_CROSS_SPECIALIST_SHIM_BAKEOFF.md) for base/LoRA component, win probability, pairwise and trajectory expansion, exact references, label-free orthogonal contrast learning and separately reported native transfer. SC18 remains production authority.

## SC22B live disposition and SC22C context-dependent application

The completed SC22B cross-specialist smoke (2,408 live calls) did not generalize the SC22A composition success. Preserve the positive SC22A counts but record controlled learned array 84/200 central and 69/200 orthogonal, native 19/80 and 20/80. A fixed feature shift before a largely linear frozen ridge can impose essentially the same output differential across unlike circumstances. [SC22C](SC22C_CONTEXT_DEPENDENT_SHIMS.md) preserves the experimental probability slots and tests label-free multiplicative, context-conditioned additive and actual earlier-transformer-layer application, with exact context contrasts and opposite-direction checks. No generic Wide fallback, no calibrated enemy-intent claim, no native law or production cutover. Superior gameplay remains to be demonstrated.


## SC23A — deterministic operator substitution (2026-12-11)

See [SC23A deterministic inference architecture](SC23A_DETERMINISTIC_INFERENCE_ARCHITECTURE.md). Before any neural substitution, implement exact deterministic head contracts and qualify the resulting native game behavior. The preferred neutral witness preserves the SC18/SC20C objective (geometric-capability and faculty-trajectory contracts); the SC22 probability/trajectory/preference formulation remains a separate challenger because it changes strategic priorities. 76 regression tests pass, source-bound SC18 replay preserves 38 transitions and fresh neutral stable-base peace preserves 38 matched transitions. Probability challenger parity and a one-turn all-civilization personality witness do not qualify neural inference or superiority. Stable-base extended campaigns and personality qualification remain open. All deprecations and existing production authority remain binding.
