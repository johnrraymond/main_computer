# SC22B — Cross-specialist directional and compositional shim bakeoff

> **Current disposition (2026-12-11):** Negative generalization evidence is retained. Both fixed additive learning methods and the historical ridge contextual-shim application are deprecated; orthogonal design itself is retained. See [the binding deprecation policy](INTELLIGENCE_QUALIFICATION.md#0-method-admission-and-deprecation). Historical findings and commands below are preserved for reproduction, not a recommendation to repeat them.

## Governing objective and retained success

The forward research objective is superior neural competence: apply replaceable shims and obtain the mathematically appropriate directional response, alone and in combination, with useful transfer to unseen positions. Numerical calibration remains a diagnostic, not the primary objective. The live SC22A result warrants retaining learned feature-level composition: component probability produced 24/28 correct directional array responses (12/14 each polarity) and 7/8 correct unseen combinations, compared with explicit conditioning's 22/28 and 5/8. Individual learned responses were only 4/20, main-effect directions 2/10, combined neutral preservation 0/4. The trajectory held-out deck had no informative directional rows. These are observed results from 344 calls, not a claim of independently addressable axes, nonlinear backbone composition, strategic advantage, or a production cutover. [SC22A](SC22A_DIRECTIONAL_SHIM_QUALIFICATION.md) records exact denominators, negative controls, and report identity. SC18 remains production authority; SC22 is an optional experimental replacement of mathematical terms only. Neither generic Wide nor invalid geometric readouts are rehabilitated.

## Broader historical readout examination

Test the existing five historical objective-weight inputs (progress, security, welfare, economy, legitimacy), not seven invented dimensions. Use the GS03P/P2 original prompt constructors, declared hypothesis probabilities .65/.35, actual tie tolerance 1e-8 and original group-balanced scalar ridge fitting. Restore the base and LoRA matched readouts separately from the verified GS03P2 feature cache, using original training groups only, excluding exact evaluation-prompt overlaps and including historical reverse rows for pairwise. Verify identity and parity with the original fitting function before capture. Use the existing SC22 lineage checker and feature capture boundary. Default four arms:

| Mode | Backbone | Reference |
|---|---|---|
| component_probability | Base | weighted component-win frequency across matched responsive forecasts |
| win_probability | Base | weighted-utility win probability across responsive hypotheses |
| pairwise | Base | sign of expected-utility difference, encoded 0, .5, 1 |
| trajectory | LoRA | weighted-utility win frequency across two checkpoints and hypotheses |

`--both-models` evaluates the full 2 × 4 matched-ridge matrix. The pairwise function is a discrete comparison label, not a calibrated probability. Survival probability is not an objective-weight function: its exact response to these five shims is identically zero. It needs a distinct threshold/event intervention deck, not a spurious pass on neutral rows. Other historical arithmetic, relative scalar, worst-case and semantic families require their own compatible reference/perturbation contracts; no inference about them is made here. Native minimax, security and execution remain untouched. The probability values here describe supplied forecasts, not empirical enemy intent.

## Experimental design

Reuse SC22A's five-column L8 and sign-reversed foldover, 10 single signed interventions, four sign combinations outside the array, a neutral baseline, scale-null and repeat. Default 33 rows; half-strength option 43. Change only original objective weights using w'_j = w_j 2^s_j. Exact references independently use Fraction arithmetic and check parity with historical constructors. A positive shim does not imply a positive output; compare the actual direction. The design does not identify all interactions. Main contrasts may still contain higher odd-order effects. Separate single, reversal, main effect, simultaneous, unseen combinations, neutrality and strength-increment metrics. Keep the predeclared .002 neural deadband and 1e-9 exact deadband; no clipping or silent teacher fallback. Record zero informative cases as undefined directional accuracy.

Controlled forecast fixtures are deterministically generated in disjoint calibration and held-out seed ranges, with 3 + 3 positions per family by default. Each selected fixture has mathematically informative single, orthogonal and unseen responses. Alternate a required positive and negative direction across blocks, since discrete endpoint pairwise labels cannot have both poles in the same position. Selection depends only on exact response coverage, never neural performance. These are controlled score vectors, NOT native game simulations; use them to isolate direction in sensitive positions. In addition, try up to two distinct verified native SC22 decision positions per family, held out entirely from new shim learning. Report actual native coverage (including zero); require informative single/array/unseen rows for selection, and record the source path, line and SHA-256. Do not pool native and controlled results. No new game campaigns needed for this smoke. If native coverage is inadequate, collect more exact-probability campaigns before claiming gameplay transfer. Archived partial native evidence had two eligible component positions and none for the other three families under this stricter rule. This is a coverage limitation, not a measured failure of those heads.

## Two label-free learned mechanisms

Keep the original explicit prompt conditioning as a control. The first learned mechanism reproduces SC22A's central activation differences, averaging (h(+e_j)-h(-e_j))/2 over the three calibration fixtures. The second learns the same five vectors from all simultaneous orthogonal rows: Z = mean_b(X^T H_b / 16), with X the 16 × 5 sign matrix. No exact targets enter either shard estimator. Do not fit direction signs, strengths, normalization or thresholds on held-out responses. Save both sets as independently replaceable vectors, hashed and identified by specialist/model. Apply h' = h_neutral + s^T Z only to held-out feature vectors, run the original frozen ridge, and compare with the exact function for that combination. This is an additive edit at the readout-feature boundary, not a transformer-layer edit. Because composition is imposed additively, success does not demonstrate nonlinear backbone compositionality. A constant shared feature shift may not represent context-dependent objective preference; such failures are reported, not corrected by the teacher. Zero-shim readout parity is required. Exact historical training-prompt overlap refuses calibration or excludes the affected held-out block. Controlled and native aggregate reports include correct/wrong/abstained/invalid counts, both polarities, nulls, constant-half, reverse and shuffle controls. Examine comparisons on identical probe sets. For a broad qualification, require independent-world transfer, consistent directions and null preservation, then matched gameplay advantage; this smoke does not automatically admit a winner.

## Local run

From nanojev, use the same `$py`, `$plan`, `$base` as SC22A:

```powershell
& $py -u -m tools.nanojev_sc22b_shim_bakeoff `
    --root "../runtime/reports/space-captain/SC22B-first" `
    --campaign-root "../runtime/reports/space-captain/SC22-first" `
    --ai16-plan $plan `
    --gs03-lineage "$base\GS03P2-prompt-bakeoff-01" "$base\GS03P-prompt-modes-01" "$base\GS03A-screen-01" "$base\GS03A-recovery-01" "$base\GS03-baseline-01" `
    --blocks 6 --native-blocks 2 --half-strength
```

Default models: 1,032 controlled calls at 43 rows × 6 positions × 4 modes; up to 344 additional native calls. Both learned methods use those same captures, no additional backbone calls. `--both-models` doubles the call budget; omit `--half-strength` for 792 controlled calls and up to 264 native calls. `--math-only --native-blocks 0` runs deterministic reference checks with no historical lineage or model. Reports: `plan.json`, `prompt-records.jsonl`, `evaluated-records.jsonl`, `representation-shards.json`, `summary.json`; fresh root required. `summary.heldout` is organized by model/mode, cohort, path (reference/prompt/single/orthogonal), and examination group. `summary.nativeCoverage` explicitly reports native positions selected; absence of that cohort is not a pass. Output is local under runtime/reports. Partial runs leave completed capture rows; use a fresh root for repeat. No production code changed.

## Executed backend evidence

32 targeted and retained tests passed, covering all four historical mathematical contracts, positive and negative reference coverage in both partitions, neutral scaling, repeat, independent arithmetic, no-label central and orthogonal shard estimation, overlap refusal and a complete 792-call-count deterministic test-double harness (not model inference). The default 33-row mathematical control completed all four families and 24 controlled blocks (792 rows); additional archive-native control selected two component positions (66 rows). All informative exact-reference directions reproduced their targets. Actual historical model tensors/cache and the complete local SC22 campaign are not present in this environment, so the expanded live readouts and native coverage remain to be measured by the operator. No claimed new neural success.

## Live SC22B disposition (supersedes pending-live statements)

2,408 live historical inference calls completed, 56 arm-position blocks, zero exact training-prompt overlap. Controlled held-out learned array direction: central 84/200, orthogonal 69/200; unseen combinations 26/56 and 18/56; strength 6/80 and 4/80. Native array direction 19/80 and 20/80; native coverage component 2, win 1, pairwise 0, trajectory 1. Base component central unseen combinations were 11/12 controlled but 3/8 native. SC22A's preliminary composition result remains recorded; generalized independent direction and strength were not established. The forward experiment is [SC22C](SC22C_CONTEXT_DEPENDENT_SHIMS.md), which records the exact source report hash, full live counts, architectural limitation of fixed additive shifts before a linear readout, and context-dependent feature and earlier-layer interventions. No production admission.
