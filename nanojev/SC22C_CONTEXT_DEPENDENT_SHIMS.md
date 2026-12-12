# SC22C — Context-dependent neural shim application

> **Closed — negative live qualification.** The experiment below is historical; see [live closeout](#live-closeout-and-disposition) and the [binding method deprecation policy](INTELLIGENCE_QUALIFICATION.md#0-method-admission-and-deprecation).

## Objective and authority

Superior neural competence means the same independently replaceable individual shim changes how the intelligence evaluates its circumstances, rather than imposing a fixed final-answer bias. In particular, a security shim can favor an action in one position and disfavor that action in another. Preserve the SC22 probability cutover's exact operator semantics, frozen historical GS03P2 matched ridge heads, independent Fraction references, five genuine objective-weight inputs and SC18 native security/execution authority. No generic Wide, no new head training, no outcome or teacher labels in the shim estimators, no changes to production composition or native game laws. This is a qualification smoke, not a gameplay cutover.

## Retained live evidence: SC22A and SC22B

SC22A's 344 live calls produced 24/28 correct learned component-probability array directions and 7/8 unseen combinations on two held-out native positions. Individual direction was 4/20, main-effect signs 2/10, and combined null preservation 0/4. This preliminary composition success remains historical evidence; it is not independently qualified control or nonlinear backbone composition.

The operator's SC22B `runtime/reports/space-captain/SC22B-first/summary.json` completed 2,408 calls, 56 arm-position blocks, eight matched readouts and zero exact historical training-prompt overlaps. The supplied report export (raw UTF-8 file bytes) SHA-256 is `2c7019f69e0087e0c2b9cd3da0dd86127d0c8d57ac024f80ef9e12c20016975c`. Controlled and native cohorts are separate. Counts below include abstentions and invalid responses as failures, and exclude exact-neutral rows from the directional denominators.

| Controlled held-out examination | Prompt | Central difference | L8/foldover contrast |
|---|---:|---:|---:|
| Individual direction | 37/116 | 30/116 | 26/116 |
| Combined array | 82/200 | 84/200 | 69/200 |
| Unseen combinations | 25/56 | 26/56 | 18/56 |
| Strength increment | 31/80 | 6/80 | 4/80 |
| Main-effect signs | 31/114 | 38/114 | 34/114 |

| Controlled array directions | Central difference | L8/foldover contrast |
|---|---:|---:|
| Base component probability | 22/42 | 8/42 |
| LoRA component probability | 6/42 | 6/42 |
| Base win probability | 9/17 | 11/17 |
| LoRA win probability | 11/17 | 9/17 |
| Base pairwise | 3/18 | 3/18 |
| LoRA pairwise | 8/18 | 7/18 |
| Base trajectory | 13/23 | 13/23 |
| LoRA trajectory | 12/23 | 12/23 |

Native array direction: prompt 25/80, central difference 19/80, orthogonal 20/80. Native unseen combination direction: 6/20 for each mechanism. Native coverage: two component, one win, zero pairwise and one trajectory position, each examined by both base and LoRA. These are not eight independent worlds. Base component central-difference unseen combinations were 11/12 controlled but only 3/8 native (SC22A 7/8 native). SC22B is negative generalization evidence, not a disproof of the initial composition observation. No mechanism is admitted.

## Why the application boundary matters

The historical readout applies frozen feature standardization, clipping and a linear ridge. In an unclipped region, write `N(h)=w^T h+b` with standardization absorbed into w and b. A shared fixed additive intervention `h'=h(x)+s^T Z` yields `Delta N=s^T Z w`: no context in its output differential. Feature clipping can introduce context dependence but does not guarantee a meaningful one. Learning the same constant vectors from more orthogonal rows cannot generally solve this structural constraint. The experiment now explicitly tests contextual response differences and opposite-direction responses, not just global sign agreement.

## SC22C mechanisms

For each frozen model/mode and each calibration position b, retain neutral readout feature vector x_b and the five local contrast vectors D_b. Learn contrasts separately using paired signed single interventions and all 16 orthogonal rows (`D_b=X^T H_b/16`). No oracle labels, exact directions, future outcomes or held-out activations enter the estimator. Historical ridge parameters are unchanged. Retain original explicit prompts, exact references and both fixed additive controls. Add four feature-level candidates:

1. **Multiplicative, central or orthogonal learning:** fit diagonal through-origin slopes `G_j = mean_b(x_b ⊙ D_bj)/(mean_b(x_b²)+lambda)`, with fixed `lambda=max(1e-12,.01*median(mean_b(x_b²)))`. Apply `h'=x⊙(1+s^T G)`. Even an unclipped linear readout can now produce context-dependent changes. No output clipping or teacher fallback is added.
2. **Context-conditioned additive, central or orthogonal learning:** use normalized neutral features to fit a local response atlas. Standardize by calibration mean and per-feature scale floored at .1 times global calibration RMS (minimum 1e-8); kernel is Gaussian RBF on mean squared normalized feature distance, bandwidth the median nonzero calibration distance (fallback 1). Fit residual contrast matrices around their calibration mean with fixed kernel ridge penalty .1. At a held-out neutral vector x, derive `D(x)=mean(D)+k(x,X) alpha`; apply `h'=x+s^T D(x)`. This is feature-conditioned interpolation/extrapolation toward the mean, not a new learned backbone or proof of semantic abstraction. Both mechanisms use fixed strength one; no test-set tuning.

3. **Actual earlier transformer layer intervention (optional `--layer-shim`, included in full examination):** capture all-token mean residual outputs at zero-based decoder layer 4 during the same original neutral and signed prompt forwards. Derive fixed central contrast directions from the calibration blocks, at that boundary rather than the final readout features. For every held-out intervention, run the identical neutral prompt through the actual frozen model and scoped forward hook, adding the composed residual direction at layer 4 to every token's residual. Later layers and the original historical feature capture/readout then evaluate the modified state. The hook must fire once, preserve shape, dtype and output container, and be removed in `finally`; no weight mutation or adapter training. Layer index is predeclared and must precede layer-9 features. The same neutral token hash is required for each injection. Verify zero-shim score parity and a separate unhooked forward after each block. Save applied delta hash/RMS, output-feature and layer-activation hashes and token identity. The all-token mean/broadcast is one experimental choice, not token-aligned semantic reconstruction; it may fail. Do not optimize the layer or gain on the test deck. Actual model and tokenizer identity and historical fit parity must pass existing SC22B validation. No inference fallback if the layer layout is unsupported.

## Design and measurements

All four probability/relational families (component, win, pairwise, trajectory) and both base/LoRA readouts remain available. Survival probability is invariant under the current five weight shims and needs a different intervention contract. Reuse the 43-row neutral/signed single/half-strength/L8/foldover/unseen/scale/repeat design. New controlled seeds are offset by 400,000 from SC22B; default 4 calibration and 4 held-out positions per family. Disjoint calibration and held-out controlled windows are selected using only exact informative coverage. The native cohort is separately held out from fitting but **reuses the SC22 source campaign**, so it is not a new independent-world confirmation. Controlled fixtures are not native game forecasts. Report coverage; do not treat absent native pairwise or flat references as passes. Future independent competitive campaigns are still required.

Retain all SC22B metrics, including .002 neural deadband, 1e-9 exact deadband, both signs, neutrality, strength, direction, negative controls and explicit invalid/abstention counts. Add two governing measures, within each arm and cohort, for identical shim s across held-out positions a,b:

- Context contrast: compare sign of `[N_a(s)-N_a(0)]-[N_b(s)-N_b(0)]` with its exact counterpart. Fixed output bias yields zero; nonzero exact contrasts require nonzero neural response.
- Opposite context: when exact effects at a and b have opposite nonzero signs, require **both** predicted effects to match their own exact directions. This defeats the constant-direction shortcut, even if the model otherwise ranks combined rows well.

Pair counts share underlying positions and are descriptive, not independent Bernoulli samples. Do not pool models or controlled/native cohorts to claim qualification. No automatic promotion, no cherry-picked best layer or head, no fitted correction to the target signs. If the feature methods fail, the actual earlier-layer arm determines whether downstream evaluation helps; if it too fails, retain negative evidence and reconsider the historical representation and intervention boundary before attempting gameplay.

## Run

From the Main Computer repository root, apply `nanojev_SC22C_context_dependent_shims.zip` using `new_patch.py`; then from `nanojev`:

```powershell
& $py -u -m tools.nanojev_sc22c_context_shims `
    --root "../runtime/reports/space-captain/SC22C-first" `
    --campaign-root "../runtime/reports/space-captain/SC22-first" `
    --ai16-plan $plan `
    --gs03-lineage `
        "$base\GS03P2-prompt-bakeoff-01" `
        "$base\GS03P-prompt-modes-01" `
        "$base\GS03A-screen-01" `
        "$base\GS03A-recovery-01" `
        "$base\GS03-baseline-01" `
    --blocks 8 --native-blocks 2 --both-models --half-strength --layer-shim
```

Full controlled budget: 2,752 original forwards and 1,408 layer/recovery forwards; up to 1,392 additional native forwards (5,552 total maximum), depending on informative coverage. With the SC22B native coverage of eight arm-position pairs, expected total is 4,856; actual counts are reported. The four new feature-level mechanisms add no backbone forwards. Omit `--layer-shim` for the cheaper feature-only smoke; it cannot qualify internal layer interventions. `--math-only --native-blocks 0 --both-models --half-strength` checks independent references without model weights. `--blocks 6` is a smaller 3+3 controlled smoke. Use a fresh output root for each run. No background work, no automatic production admission.

Reports: `capture/plan.json`, `capture/prompt-records.jsonl`, `capture/evaluated-records.jsonl`, `capture/representation-shards.json`, `capture/summary.json`, `context-shards.json`, `evaluated-records.jsonl`, `summary.json`. Full captured features remain in the capture subtree; final evaluated records retain scalar results and intervention receipts. Source and parameter fingerprints are recorded. Output is under runtime/reports on the operator's machine. The final summary distinguishes original capture calls and extra layer calls; heldout is indexed by arm, cohort, method and metric. A partial run is not COMPLETE.

## Executed backend acceptance

42 tests passed: `python -m pytest -q --confcutdir=tests tests/test_sc22c_context_shims.py tests/test_sc22b_shim_bakeoff.py tests/test_sc22a_shim_smoke.py tests/test_sc22_probability.py`. This includes fixed-bias rejection, true context-dependent reversal on constructed activations, no-label fitting, neutral/reversal/strength/composition algebra, fresh controlled seed disjointness, all eight end-to-end test-double readouts, call accounting, and real PyTorch scoped hook application and restoration on a small test module. The PyTorch hook test is not a pretrained Qwen/PEFT inference test.

The math-only CLI completed 64 arm-position blocks × 43 rows = 2,752 exact reference rows; 32 held-out arm-position blocks. Exact context differences: 1,166/1,166; exact opposite-context checks: 434/434 (counts include mirrored base/LoRA arms). No model calls, no native world claims. The original model weights, historical runtime caches and actual SC22 native campaign are unavailable in the build environment. Real historical layer compatibility, neural direction, strength, neutral preservation, generalization and competitive superiority await the local run. Production remains SC18.

## Live closeout and disposition

Operator report `runtime/reports/space-captain/SC22C-first/summary.json`, supplied 2026-12-11, export byte SHA-256 `510895699a96d4a4c8cc3bab9dff07764db10a3c5df2940f7828f7801bb01f87`. COMPLETE, historical-GS03P2, 4,856 model calls (3,096 capture, 1,760 layer), layer 4, seed offset 400000, productionAdmitted=false. The complete JSON was parsed; sums below pool arm-position examinations descriptively, not independent-world samples. Native source cohort reused; only component probability provides cross-position contextual coverage. Directional denominator excludes exact-neutral cases and includes abstentions/invalid responses as failures.

| Method | Controlled context | Controlled opposite | Controlled unseen combination | Native context | Native opposite |
|---|---:|---:|---:|---:|---:|
| Exact reference | 1166/1166 | 434/434 | 80/80 | 76/76 | 46/46 |
| Explicit prompt | 506/1166 | 44/434 | 28/80 | 36/76 | 6/46 |
| Fixed additive (single) | 0/1166 | 0/434 | 36/80 | 0/76 | 0/46 |
| Fixed additive (L8) | 0/1166 | 0/434 | 28/80 | 0/76 | 0/46 |
| Multiplicative (single) | 2/1166 | 0/434 | 33/80 | 0/76 | 0/46 |
| Multiplicative (L8) | 0/1166 | 0/434 | 27/80 | 0/76 | 0/46 |
| RBF context (single) | 189/1166 | 3/434 | 40/80 | 0/76 | 0/46 |
| RBF context (L8) | 203/1166 | 5/434 | 33/80 | 0/76 | 0/46 |
| Layer 4 additive (single) | 177/1166 | 1/434 | 17/80 | 3/76 | 0/46 |

All learned methods failed native opposite-context reversal. The fixed additive control failed as predicted by its algebra. Context-conditioned variants allow context-dependent output in principle but did not establish correct reversal; the tested internal-layer configuration did not solve it. Preserve SC22A's positive composition observation and SC22B's negative generalization. This is not proof that the backbone lacks the information or that all future shims must fail. Earlier G1/G2 binding and GS03 arithmetic/relational weaknesses were already documented. The [binding deprecation policy](INTELLIGENCE_QUALIFICATION.md#0-method-admission-and-deprecation) now governs forward selection: all tested legacy shim configurations are deprecated for contextual individual control; SC22D generic extraction sweep suspended. Do not repeat the run or choose another layer merely because this run failed. Production remains SC18.
