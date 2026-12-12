# NanoJev intelligence composition

Research handbook — revision 4, 2026-12-10; SC16 faculty recovery and SC17 competitive mathematical qualification; earlier qualification ledger retained.

Companion documents: [classification](INTELLIGENCE_CLASSIFICATION.md), [confidence matrix](INTELLIGENCE_CONFIDENCE_MATRIX.md), [qualification](INTELLIGENCE_QUALIFICATION.md).

**Current selection authority:** [method admission and deprecation](INTELLIGENCE_QUALIFICATION.md#0-method-admission-and-deprecation). SC18 remains the production default; the old Wide flow, probability-specialist substitution and SC22 feature/layer shims are historical experimental paths, not forward recommendations.

## 1. Governing architecture

Composition is the disciplined application of existing faculties to a problem. It is not an assertion that a sum of scores constitutes intelligence. Separate observation, representation, prediction, opportunity recognition, valuation, learned judgment, eligibility and execution. The legal game authority is independent of the planner. Institution A's forecast of B's response neither grants A authority over B nor guarantees B will respond. Different civilizations may value the same transfer differently.

Historical executable flow (SC10A/SC11B; Wide use deprecated for new strategic integration):

```text
Lawful observation + own permitted history
  -> complete legal action set, including wait
  -> preliminary observation-derived forecasts
  -> bounded nomination (V3 or uncovered-runway)
  -> deep conditional and coordinated forecasts
  -> mathematical valuations + existing dominance eligibility
  -> neural participation gate + frozen Wide numerical readouts if admitted
  -> bounded score composition
  -> select eligible order (or manual legal order)
  -> game-authoritative transition + sealed recording
  -> next institutional observation
```

This is receding decision-making: only the selected legal order is committed, not the entire forecast. Historical runners implement different controlled arms and are preserved for source-bound replay. SC11B remains the historical two-civilization experimental entry point; the SC18 forward expanded-universe atomic entry point is described below. Neither replaces the older default gameplay launcher. No model training or law modification is needed to vary the existing experimental controls.

## 2. Numerical representation and mathematical composition

D2's generic numerical input has axes candidate, scenario, checkpoint, faculty. Values are finite, normalized to [0,1] with higher meaning better; adapter-defined utility is separate. Coverage is min(1, available/required), with zero requirement interpreted as full coverage. This interpretation is appropriate only where supply and requirement have that meaning. Preserve the domain adapter and the generic library as separate responsibilities.

Existing D1/D2 functions (`tools/strategic_composition.py`):

- Geometry: shifted geometric mean `exp(mean(log(x + 0.05))) - 0.05`; shift avoids collapse of all products in depletion. It does not declare a catastrophic zero safe.
- Bottleneck: weakest-first sorted mean, weights proportional to `2**(-rank)`, normalized. It is not a raw minimum.
- Trajectory: additive mean across checkpoints and scenarios.
- Minimax-like: combines expected terminal additive coverage and minimum additive checkpoint coverage over the provided scenarios. This is bounded to the declared hypothesis set; it is not a full search of adversary strategies.

Geometry and bottleneck retain the D1 rounded panels in the existing implementation. Do not substitute alternative rounding or formulas in a control. The source implements the exact transformations and tie semantics; the handbook is explanatory, not a replacement specification. See [D2](SC08_GS04B3D2_GEOMETRIC_STRATEGIC_COMPOSITION.md).

The V3 planner uses a 22-component representation; original D1/D2 evaluates seven capabilities with different semantics. Expanding a vector does not preserve an objective automatically. The SC08 correction recovers the original D1/D2 faculties rather than applying the same functions to an arbitrary larger vector:

```
M_75_25(a) = 0.75 * V3(a) + 0.25 * (G(a) + B(a) + T(a) + X(a)) / 4
```

G, B, T and X are original geometric, bottleneck, trajectory and minimax components. Each contributes 0.0625 of the final mathematical weight. V3 utility and original components are evaluated from the same admitted forecast. This does not create a starvation veto or a universal utility. In SC09, both versions preserved population under this composition; Current shortages rose relative to V3 (7 to 9), while Restructured fell (3 to 1). Improvement in one faculty does not guarantee all faculties improve. See [existing composition](SC08_EXISTING_COMPOSITION_QUALIFICATION.md).

## 3. Learned judgment and integration methods

| Method | Inputs and integration | Compatibility and limitation |
|---|---|---|
| Fixed Wide/LoRA blend (historical AB) | Centered midranks of distinct numerical readouts | Ordinary and crisis information may complement; naive averaging can destroy a crisis preference; ordinal scale depends on deck |
| Fixed focused residual | Existing AB plus bounded centered specialist rank | Isolate domain advice and general policy; GS04B2A failed fresh replication of economic improvement |
| Learned regularized coordinator | Fit on disjoint development cases, assess on complete fresh legal sets | Can learn relevance; exact components are privileged diagnostic only; GS04B3C failed its joint qualification gate |
| Neural contextual advice | Numerical prompts include candidate/reference and associated specialist information | Compare correct association, no advice and shuffled advice; do not treat readout as calibrated probability |
| V3/75-25 plus Wide rank | Existing gate, per-candidate frozen Wide readout, bounded centered relative rank | Works in SC10A and SC10B; unrelated/dead candidates can affect relative scores |
| V3/75-25 plus wait-relative Wide | Same gate, same readout and fixed wait anchor; bounded continuous score difference | SC11B eliminates scoring dependence with gate held fixed; live economic benefits demonstrated, overall superiority unqualified |

Domain knowledge, representation, learned recovery, advice relevance and integration must be evaluated separately. A failure of the composite does not prove a failure of the head. A privileged exact teacher can expose lack of integration value; it may not be used prospectively. No new neural training is justified solely by the latest scoring problem.

### Relative ranking (SC10A control)

For a candidate a with neural score N(a), the midrank in a set C of n evaluated alternatives is `(number below + 0.5 * number tied) / n` (including the action itself in the tie count). With influence parameter alpha in {0, 2.5, 5, 10}:

```
U_rank(a) = M(a) + 0.025 * (alpha / 10) * (rank(a,C) - 0.5)
```

Apply once after the selected mathematical composition. At alpha=5 the absolute offset is bounded by 0.00625; a pairwise score difference may change by up to 0.0125. At zero influence there are no neural calls. A nonzero influence requires the frozen model, not silent fallback. Dominance eligibility continues to bind selection. The original neural discrimination and frontier gates remain in force. Cached readouts can make participation cost zero new calls.

Relative ranking normalizes different score ranges but loses cardinal differences and couples the action's adjustment to its neighbors. Even a dominated candidate can affect the ranks under the original conversion. At Restructured checkpoint 18, substituting a nonwinning ore route changed the ranking contributions of two food orders, reversing the winner without changing their mathematical scores. This is not evidence that every such reversal is bad. SC11A exploration reported 15 reversals in 559 removal checks (13/248 applied positions), with gate fixed; eligible-only ranking does not remove the general dependence. Original SC10B raw scores are deterministic for repeated recorded identical prompts; that is consistency, not correctness.

### Wait-relative conversion (SC11B challenger)

Use the existing wait candidate (index zero), even if wait is ineligible. Preserve raw Wide values, ranks for diagnosis, prompts and activation receipt. Let w be wait and s be the frozen exploratory scale:

```
s = 0.0008605439246575641
D(a) = N(a) - N(w)
offset(a) = 0.0125 * (alpha / 10) * tanh(D(a) / s)
U_wait(a) = M(a) + offset(a)
```

Equivalently subtract M(w) from all scores. The wait offset is zero. The bound at alpha=5 is unchanged. s is the median of 615 nonzero absolute differences from wait across 248 applied SC10B positions; it is not refitted inside an examination or per finalist deck. The transformation preserves signed differences monotonically but compresses large differences. It assumes the Wide differences carry useful relative magnitude; it does not establish calibrated cardinal utility or calibrated probability. A stable anchor must be available and evaluated in the same context. If prompt, forecast, reference, gate or eligibility changes, invariance does not follow. Missing evidence must fail the existing verification rules rather than silently rebase to a different anchor.

Offline qualification: 432 rank-control and 432 math-only historical positions checked; 17 selections changed among applied decisions; 45 mathematical preferences overridden rather than 55. Zero reversals in 560 candidate-removal tests when retaining the winner, wait and an eligible competitor and fixing forecasts, gate and retained eligibility. The 560 SC11B checks use a different retained winner from the 559 SC11A rank checks; do not treat the denominators as identical matched trials. SC11B preserves prior source bytes. Live SC11B now demonstrates the mechanism across two six-turn campaigns (EV15). The first same-state divergences are attributable to scoring conversion, not new model behavior. Current preserves its major aggregate outcomes and improves capital reserves; Restructured eliminates shortages while sacrificing capital energy, capacity and fleet. This supports a narrower economic application, not universal superiority. See [SC11B](SC11B_NEURAL_COMPOSITION_QUALIFICATION.md).

## 4. Compatibility and cost of composition

| Coupling | Present mode | Constraint / next question |
|---|---|---|
| Game law × planner | Current/Restructured share planner | Changing physical laws changes feasible consequences; compare within law first |
| Representation × mathematical faculty | V3 and original D1/D2 | Normalize semantics, not just range; preserve original seven-capability adapter |
| Preliminary forecast × nomination | V3 and uncovered-runway | Same-state finalist budget; preserve wait and conditional opportunity |
| Nomination × deep forecast | Bounded deep examination | Admitted alternative can still lose; distinguish omission, forecast, eligibility and valuation |
| Mathematical composition × neural readout | SC10A/SC11B, V3 or 75/25 | No change in model/prompt authority; bounded residual, same eligibility |
| Nomination × neural rank | Original control | Candidate-set-dependent adjustment; negative evidence against invariance |
| Nomination × wait-relative | Forward exploratory reference with original nomination | Independent offsets with fixed gate/reference; live same-seed qualification complete; targeted nomination with wait-relative remains unqualified |
| Nomination × activation gate | Both scoring modes | SC11A reports 100 active-to-inactive changes under 559 removals; no new gate yet justified |
| Specialist × coordinator | GS04 diagnostic runners | Do not claim integration value from specialist accuracy; independent seed control needed |
| Institutional prediction × autonomous response | Shared game authority | Compare predicted complementary order with actual subsequent order; forecast is not commitment |
| Affix × unconditioned numerical intelligence | Historical research lineage | Competitive conditioning and experience effects unqualified; do not expand before unconditioned basis is understood |

Numerical composition is cheap relative to forecast construction and model inference. Report full legal-set size, root and deep forecast counts, scenario/tick counts, unique neural calls, cache hits, runtime, memory and storage when comparing computational efficiency. Same-width policies can have different workloads after state divergence. Do not substitute offline arithmetic timing for live model or simulation costs.

## 5. What the hybrid commerce witness establishes

SC10B Current V3, Current 75/25 and Current targeted all established an agreement; the latter two completed a trade, whereas V3 did not. SC09 math-only campaigns completed none. The recorded audit attributes neural changes to acceptance of the agreement and food-sale offer, and corrected mathematical preference to acceptance of the purchase. Four units of food were delivered for the existing credit price. Comparisons of acceptance utility between campaigns are from different states, not a matched same-state causal estimate. This is a positive functional-complementarity witness: neither tested mathematical-only configuration nor original V3 hybrid accomplished the entire chain. It is not a proof that each faculty is necessary in all worlds, that the transaction was always optimal, or that sustained bilateral exchange exists.

SC10B Restructured targeted suffered five shortages and one population loss, versus one shortage and no loss under 75/25 original nomination. Rank coupling is one demonstrated source of trajectory divergence; it is not yet a complete explanation of downstream losses. Do not declare targeted nomination obsolete; keep it as a challenger. The wait-relative method preserved the recorded commerce decisions in offline reevaluation. SC11B then completed one Current trade in fresh gameplay; it did not establish recurring foreign exchange. This is preservation of the observed outcome, not evidence that every order or partner incentive was identical.

### SC11B live comparison and its interpretation

| Law | Policy | Population | Lost | Shortages | Production | Capacity | Fleet | Attrition | Trade | Capital food | Capital energy |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| current | math | 120 | 0 | 9 | 443 | 14 | 31 | 3 | 0 | 12 | 15 |
| current | rank | 120 | 0 | 5 | 439 | 14 | 26 | 2 | 1 | 14 | 9 |
| current | wait | 120 | 0 | 5 | 439 | 14 | 26 | 2 | 1 | 16 | 11 |
| restructured | math | 125 | 0 | 1 | 450 | 15 | 33 | 1 | 0 | 9 | 14 |
| restructured | rank | 126 | 0 | 1 | 448 | 15 | 30 | 0 | 0 | 14 | 17 |
| restructured | wait | 126 | 0 | 0 | 450 | 14 | 26 | 0 | 0 | 16 | 10 |

All rows use seed 62027015, six turns, 75/25 and original nomination. The hybrid arms use influence 5. The deterministic control has zero neural influence. A smaller fleet is neither intrinsically good nor bad: military capacity and actual strategic competence are different. No combat occurs in the two wait-relative campaigns. Lower accumulated shortages do not establish sustainable future reserves. We cannot infer generalization from switching physical laws within one initial universe. The first unfamiliar-world probe is SC12A; if it is informative, backfill the matching deterministic and/or rank trajectory as required by the specific claim.

## 6. Configuration and authority

| Research role | Configuration | Status |
|---|---|---|
| Original mathematical control | v3 / v3 / influence 0 | SC09 |
| Mathematical research reference | 75-25 / v3 / influence 0 | SC09 |
| Nomination challenger | 75-25 / uncovered-runway / influence 0 or 5 | SC09/SC10B mixed |
| Hybrid rank control | 75-25 / v3 / influence 5 / rank | SC10B completed; retain for comparison |
| Historical exploratory hybrid reference | 75-25 / v3 / influence 5 / wait-relative | SC11B live complete; deprecated for new Wide integration |

Use `tools.nanojev_sc11b_experiment` for historical two-civilization research. Select `--version`, `--composition`, `--screening`, `--neural-influence`, `--neural-scoring`, `--seed`, `--turns`, `--width`, `--root` explicitly; `--headless` or existing interactive/`--player` mode as required. The common runner does not introduce automatic per-institution assignment. Preserve historical source-bound runners and reports. No change to operational defaults, no universal architecture claim and no automatic adoption on the basis of this handbook.

## 7. SC15 closeout — optional temporal composition

SC14B atomic mathematics (75/25, V3, influence 0, four ticks) is the preserved comparative reference. `tools.nanojev_space_captain` now delegates new atomic math runs to SC18 by default; use `--legacy-atomic` for a new SC14B control. Existing atomic recordings route by sealed schema to their original verifier and resume authority. As of SC16D, fresh generic Wide experiments require explicit `--legacy-wide --neural-influence 5`; historical verification is unchanged. `--faculty-audit` and optional `--faculty-live` use the typed shadow dispatcher, not strategic neural authority. `--bundles` delegates to SC15H1 (with SC15I integrity fixes); `--bundles --adaptive-horizon` delegates to SC15K. The optional bundle and Wide paths remain research configurations, not part of SC18 admission. See [SC16A](SC16A_BUNDLE_PROJECT_CLOSEOUT.md).

The bundle mechanism nominates sequences under the existing legal-order authority. Single-action proposals retain their atomic identity. A winning virtual label projects to its first real order; remaining stages are retained in checkpoint-bound intention memory. Changed guards trigger strategic reconsideration; continuation must remain legal. In adaptive mode all compared finalists share a horizon, while the neural faculty sees the unchanged four-tick prefix. No forced authorization or extra score weight is admissible.

SC15I/J/K/M did not authorize a new multistage undertaking in their autonomous campaigns. SC15L did find a conditional mathematical multistage winner in one historical state, without changing weights. The extended horizon improves some relative scores and changes atomic choices; it does not prove benefit from persistent execution. Explicit compact intention remains shadow research only. The three-slot variant increased autonomous decision time without demonstrating authorization or strategic advantage over SC15J; do not adopt it by default. Throughput-aware valuation also remains diagnostic.

## 8. SC17 competitive synthesis — candidate authority, not default

The experimental flow in `tools/sc17l_synthesis.js` and `tools/nanojev_sc17l_synthesis.py` reuses SC14B and its native legal enumeration. First, enumerate legal root alternatives. At the military root, build observation-only hypotheses; evaluate independent rival staging, treaty rupture and direct attacks, and joint direct attack/raid/rupture responses until the next friendly military activation. Other actors wait in these bounded security branches. Rank alternatives lexicographically by (joint capital-loss flag, number of independently dangerous rivals), minimizing both. If every alternative fails a tier, preserve the least-dangerous tier and report unresolved risk. Nominate a bounded number of legal alternatives if the tier lacks representation; optionally nominate one attack. Then recompute ordinary nondominance and the existing 75/25 composition inside the security tier. Add the frozen experimental 0.4 relative-power term to eligible finalists only. No weights inside the original 75/25 composition are modified. Do not let an unsafe ordinary candidate dominate a safer candidate.

Relative valuation uses the worst bilateral shifted-geometric power share across military, effective productive capacity and territory. The four-turn paths are existing mathematical forecasts, not full coalition minimax. Rival intent predictions and local economic reconnaissance are recorded but never allowed to eliminate adverse branches. Dependency-sensitive valuation has no admitted scoring term. Decision-sensitive reconnaissance may nominate a candidate, but none of the SC17L nominations was selected; do not force it or claim that it computes net information value. The SC17L threat prior is not a calibrated bound: 19 of 24 synthesis military decisions remain unresolved under the joint envelope. Continued observation, wider response planning and economic sustainability are open.

The SC17L candidate runner and documentation were supplied separately from the evidence. At SC17L closeout, the SC14B/SC16D launcher remained unchanged; no general production admission is implied by those eight-turn results. See [SC17L qualification](SC17L_MATHEMATICAL_QUALIFICATION.md) for reproduction, results and limits.

## 9. SC18 default atomic composition

The existing forward launcher selects `tools.nanojev_space_captain_planner` for new atomic math runs. It uses `space_captain_security.js` only to extend SC14B's plan and legal-root screening: no native law, topology, ordinary candidate score, 75/25 weight, forecast horizon or transition executor is replaced. The selected military action must be in the best lexicographic security tier `(jointLoss, independentLossCount)` over all legal roots, then in the ordinary nondominated subset of represented tier candidates. If the original shortlist misses that tier entirely, admit at most two additional roots by the original short score; the ordinary V3 budget and wait reference remain intact. Those roots use the same four-tick trajectory with the original caller's capital identifiers. With no tier constraint, ordinary selection is unchanged.

The complete security envelope, loss witnesses, original shortlist, ordinary preferred key, promoted keys, eligible tier, composition, scores and selected conditional plans are recorded in versioned SC18 decision receipts. The old SC14B receipt format and source hashes are unchanged. Excluded candidates receive finite scores strictly below eligible candidates when tier recomposition is needed. The existing game authority executes only the selected numeric argmax. Unresolved danger is retained in receipts rather than declared safe.

No 0.4 relative weighting, experimental extra attack/recon nomination, enemy-intent filtering or economic-intelligence score is admitted. Relative, dependency and intent research remains accessible in its historical candidate, not imported into the default scoring path. Scope and regression evidence: [SC18 production mathematical intelligence](SC18_PRODUCTION_MATHEMATICAL_INTELLIGENCE.md).

### SC21 ordinal frontier experiment

[SC21](SC21_NEURAL_STRATEGIC_FRONTIER.md) tests a replacement for scalar neural supplementation: mathematical legal/security/dominance authority is retained, and a frozen readout supplies ordinal preference on the surviving deep candidates. Its separate nomination operator can request one extra native forecast within the same security tier. Explicit individual shards and historical specialist conditioning have separate matched exact references. The original 75/25 and SC20C relative-power mathematical composition remains the incumbent and tie-break control. No production admission or claim that Wide is a calibrated utility function.

### SC22 probability-function substitution (research)

[SC22](SC22_PROBABILITY_SUBSTITUTION.md) supersedes generic Wide ordinal comparison as the forward research direction, not historical verification. The first exact reformulation changes the original `.75 U + .0625 (G+B+T+W) + .4 R` to `.75 U + .0625 (C+B+T_p+W) + .4 R`; C and T_p are the historical conditional component-win and checkpoint-win probabilities under the supplied .65/.35 distribution. They replace the geometric and trajectory terms; utility, bottleneck, minimax and relative power are preserved. Matched experimental arms substitute a lineage-verified neural readout for C, T_p or both, without fitting on game outcomes. The exact reformulation is a changed objective, not mathematical equivalence to SC20C. No neural alteration of security tiers, native consequences, or opponent probabilities. Invalid out-of-range neural results explicitly select the original mathematical incumbent. No production changes.

### SC22A — Directional intervention at the probability operators

The SC22 probability reformulation remains the native experimental composition; no arbitrary neural score or Wide tournament. For C and T_p, the historical five-component weight vector w is independently shimmed by `w'_j = w_j 2^s_j` and normalized within the existing operator. This is an intervention on its inputs, not on native laws or the whole planner's score. Compare `N(w')-N(w)` with the independently computed `P(w')-P(w)`; absolute numerical calibration and direction are different requirements. All signed combinations use their own exact targets, including flat trajectory cases. Separately, learn additive directions from central activation differences on calibration forecasts and apply them to held-out neutral readout representations before the same frozen ridge. This is not transformer-layer injection or learned identity conditioning. See [SC22A](SC22A_DIRECTIONAL_SHIM_QUALIFICATION.md). Neither path has production authority.

### SC22B — Composable learned-feature shim research

SC22A's live component probability result (24/28 informative array responses and 7/8 unseen combinations) supports further development of feature-level composition, not independently qualified faculties. Central activation difference and L8/foldover contrast estimates are both examined, learned without oracle labels on disjoint calibration positions and added to held-out neutral features before the original ridge readout. [SC22B](SC22B_CROSS_SPECIALIST_SHIM_BAKEOFF.md) tests component, hypothesis-win probability, pairwise comparison and checkpoint trajectory separately with actual historical base/LoRA readouts; all exact probability/label functions retain historical semantics. Native game decisions are not changed by this smoke. Preserve the SC22 experimental mathematical slots, SC18 security/execution and existing production default. The intervention is feature-space addition, not direct backbone weight or transformer-layer modification, and neither opponent-event probabilities nor affix-specific individual shards have been qualified.

### SC22C — Context-sensitive intervention boundary

Fixed additive directions before the frozen mostly linear ridge have an essentially context-independent output effect in the unclipped region. [SC22C](SC22C_CONTEXT_DEPENDENT_SHIMS.md) now tests `h'=h⊙(1+s^T G)` and `h'=h+s^T D(h)` (calibration-only RBF contrast atlas), retaining both historical central and orthogonal learning and exact controls. A separate scoped earlier-layer intervention broadcasts a learned residual direction before later transformer evaluation, using the same neutral prompt and frozen head. These are distinct experimental application mechanisms, not changes to SC22's exact component/checkpoint probability definitions or SC18 security/native execution. Compare identical shim effects across contexts, especially opposite exact signs. No target-informed shim fitting, no new production weighting, no admission on test doubles.

### SC22C closeout — forward selection

The [live qualification](SC22C_CONTEXT_DEPENDENT_SHIMS.md#live-closeout-and-disposition) failed native contextual reversal for every learned mechanism. Do not extend or silently reuse the deprecated configurations. Keep the exact mathematical slots and existing production default; consult the later geometric recovery and typed addressing evidence before a new neural integration. No blanket deprecation of neural conditioning, probability or Taguchi design follows.


## SC23A — deterministic operator substitution (2026-12-11)

See [SC23A deterministic inference architecture](SC23A_DETERMINISTIC_INFERENCE_ARCHITECTURE.md). Before any neural substitution, implement exact deterministic head contracts and qualify the resulting native game behavior. The preferred neutral witness preserves the SC18/SC20C objective (geometric-capability and faculty-trajectory contracts); the SC22 probability/trajectory/preference formulation remains a separate challenger because it changes strategic priorities. 76 regression tests pass, source-bound SC18 replay preserves 38 transitions and fresh neutral stable-base peace preserves 38 matched transitions. Probability challenger parity and a one-turn all-civilization personality witness do not qualify neural inference or superiority. Stable-base extended campaigns and personality qualification remain open. All deprecations and existing production authority remain binding.

### SC23B neutral real-inference gate

See [SC23B](SC23B_NATIVE_INFERENCE_QUALIFICATION.md). The actual native candidate replaces only the two SC23A stable score slots after offline error and native selection gates. Fresh numerical heads are fit against deterministic contract labels; frozen decoder identity and all head weights are recorded before held-out prediction. No teacher output is passed into inference or corrected into the live score. Legal/security/forecast/remaining composition unchanged. Neutral actual competence is not established until the real-model run succeeds; do not infer personality capability from the interface or unit tests.

## SC23C retained-head composition

[SC23C](SC23C_RETAINED_BAYES_SUBSTITUTION.md) preserves the original relative-power objective by expressing each nonzero capability share as an equal-prior Bayesian posterior. The original narrow SC16D Bayesian route is the sole experimental inference substitution. Native two-turn deterministic parity established; retained-model live execution not yet verified. No training or personality intervention; SC23B fresh readouts retired.

## SC23D — integrated personality qualification

See [SC23D](SC23D_CIVILIZATION_PERSONALITY_SHIMS.md) for the single native run replacing the SC23C neutral-only entry. The unchanged retained Bayesian faculty is examined with original AI16 token-address interventions, independent calibration and held-out directional effects, L8 multi-site composition, and matched neutral and per-civilization gameplay. The mock defines a precise prior-odds perception effect; actual inference uses the original unchanged native prompt and selected existing token address, never a teacher adjustment. This is a research candidate, not admission or a revival of generic Wide/failed feature shims. No new head or fitting.

### AI18 before further neural composition

Retain the stable mathematical authority and SC23A deterministic inference/personality contracts. SC23D's real neutral Bayesian readout failed; do not advance through an invalid baseline. Use the [AI18 frozen inference audit](AI18_COMPREHENSIVE_INFERENCE_AUDIT.md) to compare actual retained techniques, including fixed/adaptive conditioning and old sealed shims, before adapting additional mathematical locations. Keep neutral competence, directional competence, cross-context response, and closed-loop competitive transfer separate. Neither separate-site L8 composition nor a frozen readout's successful scalar prediction certifies same-forward cross-head composition or general strategic intelligence.

### AI18 whitelist constraint on composition (2026-12-11)

Use the [faculty-scoped whitelist](AI18_FACULTY_WHITELIST.md) rather than the older recommendation for a full audit. 0122-A's object reconstruction is retained; its relation/graph binding and counterfactual outputs are excluded. A composed system must not pass those outputs into authoritative mathematical decisions on the strength of object F1. The stable deterministic mathematical base and exact reference mocks remain available. Qualify only existing retained inference contracts, first neutral then shim influence/composition, with fresh relevant cases. No new training or automatic fallback; do not select a blocked or blacklisted method.


### AI18K — Current operator disposition (2026-12-11)

See [binding faculty adjudication](AI18_FACULTY_WHITELIST.md#ai18k--operator-adjudication). Whitelist Taguchi/L8-selected multifactor conditioning within its demonstrated scope, not SC22 independent contextual shims. Graylist AI16 adaptive addressing and recovered native checkpoints 100/200/300/400 (400 blocked, no measured recovery denominator for the others). Blacklist the tested unconditioned native vocabulary mathematical/strategic substitution, not literal recognition or AI15 conditioned vocabulary. Earlier experimental authorizations for these entries are closed; no new inference, repair, fallback or production admission. Preserve existing integrated G1, AI15, fixed-address, Dual and other dispositions.
