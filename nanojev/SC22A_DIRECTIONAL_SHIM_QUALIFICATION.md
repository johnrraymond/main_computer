# SC22A — Directional and composable probability shims

> **Current disposition (2026-12-11):** Positive composition evidence is retained (24/28, 7/8), but SC22B/C failed generalization and contextual reversal. Fixed additive shims are deprecated for contextual individual control. See [the binding deprecation policy](INTELLIGENCE_QUALIFICATION.md#0-method-admission-and-deprecation). Historical findings and commands below are preserved for reproduction, not a recommendation to repeat them.

## Governing objective

SC22A is a smoke examination of controllable neural competence, not another scalar approximation bakeoff. Given a fixed native conditional forecast, intervene on an explicit objective shim and compare the *change* in the frozen specialist output with the independently calculated change in its probability reference. A constant .5 readout can have small absolute MAE, but cannot respond to an informative intervention. Absolute MAE and output bounds remain recorded; correctly directed responses are the primary examination. Superior competitive competence is a separate subsequent comparison against exact and constant controls, not implied by directional responsiveness.

## Probability cutover status (operator-provided live SC22 console results)

All six one-turn arms of `SC22-first` (directed hostility, seed 62027170) completed. The two actual substitutions are component probability C and trajectory probability T_p; see [SC22](SC22_PROBABILITY_SUBSTITUTION.md). The geometric head was invalid on all 22 calls and fell back on all six decisions. Do not clip it into the probability interval. The active component ridge used 22 model calls, zero out-of-range or fallback events, changed three decisions from the old mathematical incumbent, and agreed with the exact probability composition at all six active decision positions. Trajectory LoRA: 22 calls, zero fallbacks, three overrides, four of six exact-winner agreements. Combined ridge: 44 calls, zero fallbacks, one override, four of six exact-winner agreements. The numerical error results were:

| Operator | MAE | Constant .5 MAE |
|---|---:|---:|
| Component geometric | 55.767948 | .110408 |
| Component ridge | .133388 | .126953 |
| Trajectory LoRA | .351165 | .294318 |
| Combined component ridge | .125312 | .110408 |
| Combined trajectory ridge | .323357 | .264773 |

No specialist beat its same-row constant-half baseline for absolute MAE. This is genuine operational substitution but not superior intelligence. The component ridge matched the reported exact-probability opening-turn state, including legitimacy 81, unrest 0 and technology 0. Original math ended with legitimacy 69, unrest 7 and technology 1. The old control, exact probability control and real neural output remain distinct authorities; probability mathematics is a changed objective. No admission or claim of empirical enemy intent. The raw local SC22 receipts remain in the operator's runtime tree; the above is operator-supplied summary evidence, not independently re-executed here.

## Exact intervention design

The retained GS03P/P2 probability operators have **five** objective components: progress, security, welfare, economy, legitimacy. They do not consume the old seven anonymous SC18 faculty weights; no arbitrary mapping is introduced. For fixed observation, candidate, wait, two branch probabilities (.65,.35), checkpoint vectors and original nonnegative weights w, let the independently replaceable shim be s in R^5. Set

`w'_j = w_j 2^s_j`, and normalize only inside the existing probability calculation.

The zero shim preserves the original prompt exactly. A positive shim increases that objective's relative weight, not necessarily the candidate's overall probability. The expected sign is calculated from the actual reference, not assumed from the sign of the shim. C uses a weighted component-win frequency; T_p uses discrete weighted-utility comparisons. The trajectory reference can be locally flat even under substantial weight changes. Scaling all weights by the same positive constant leaves the exact function invariant. The reference is computed independently using Fraction arithmetic, including historical tie tolerance 1e-8, then checked against the retained historical prompt and scalar-loop oracles. Shims are supplied as changed objective weights in the original prompt format. No expected answer, direction, outcome label, affix or extra instruction is included. No change to native forecasts, law, or actual game decisions.

Per fixed forecast and head, the default design has 33 runs: neutral 1, single positive/negative 10, five-column Taguchi L8 8, full sign-reversed foldover 8, four sign combinations not present in the 16-run array, scale-null 1, and exact neutral repeat 1. `--half-strength` adds ten single-axis ±0.5 levels, for 43. Main-effect contrasts are the high-minus-low mean divided by two. The full foldover cancels two-factor contamination of main contrasts; higher odd interactions can remain aliased and distinct two-factor effects are not all identifiable. These are finite contrasts, not infinitesimal derivatives. All five factors are applied simultaneously in the array. Their normalized probability responses may interact or be nonmonotonic; compare each combination with its own exact reference. Do not impose linearity or a diagonal response matrix.

The runner uses the already recorded `*-probability-math/records.jsonl` from SC22, verifies each source's mathematical receipts with SC22, and picks distinct decision positions by deterministic reference-only coverage (one candidate per position; no selection on neural performance). The first two blocks calibrate a feature-space shard, the remaining blocks are held out from that calibration. The blocks can be correlated positions from one campaign, not independent generalization across worlds. Source paths and hashes, position identities, full data, exact targets and prompts are saved before any inference. If too few distinct informative positions exist, the runner refuses; if a particular mode has no informative rows, the summary reports zero coverage and undefined directional accuracy. This is a smoke deck enriched for mathematical response, not a representative gameplay sample.

## Two different shim tests

1. **Explicit conditioning:** apply the weight intervention and capture the specialist's raw output and original representation, preserving lineage, original prompts and frozen head. Use base-ridge for C and lora-ridge for T_p. Neither generic Wide nor failed base-geometric is used. Compare each raw output against its own neutral baseline.
2. **Learned representation shim:** from the first two calibration positions only, estimate each direction as the mean central difference `(h(+e_j)-h(-e_j))/2` of the original selected readout features. These directions are learned from activations, not target labels. Save independently replaceable vectors in `representation-shards.json`. For a held-out position, add the sum of its requested shim directions to the neutral feature vector and apply the same frozen historical ridge readout. Check exact zero-shim output parity. Compare the resulting changes with the independent exact probability reference and with explicit conditioning. This is an actual additive edit at the captured **readout-feature boundary**, not an injection into a hidden transformer layer or a learned individual affix shard. Additive composition is imposed at that boundary; it does not prove the backbone's nonlinear composition. A common additive direction may fail when the correct directional effect depends on the forecast. Such failure is useful negative evidence. Scale-null and repeat are trivially unchanged for the additive path, not independent evidence of selectivity.

## Evidence and interpretation

For each mode, block, and path, report positive/negative direction counts, balanced directional accuracy (only when both signs are represented), incorrect, abstained, out-of-range, exact-neutral and neutral-preservation counts. A raw output outside [0,1] is invalid, never clipped or replaced by the oracle. Invalid comparisons count against informative direction accuracy. Nonfinite output fails the run. No exact-neutral case is credited as informative success. Default neural change deadband .002 probability units; exact direction deadband 1e-9; predeclare the tolerance and do not tune it against held-out results. Compare single-shim reversal, optional full-versus-half strength contrasts, L8/foldover main-effect signs, individual combined rows and unseen combinations. Report per-axis exact and observed main effects. Constant .5, sign-inverted changes and deterministic shuffled pairing are negative controls; the same forecast/neutral reference is retained. Original-training prompt overlaps are recorded; any held-out block with such overlap is excluded from aggregate neural transfer metrics. `heldoutCoverage` describes available reference coverage separately. Null exact responses and zero target directions do not qualify active competence.

A complete report means all scheduled rows ran, not that the model passed. Look for both positive and negative responses, superiority to constant/reversed/shuffled controls, nontrivial foldover and unseen-combination responses, and preserved nulls. A smoke run is a gate to a larger preregistered independent-world examination, not enough to claim superior intelligence or production admission. The current mathematical function can be computed exactly without inference; neural competence must ultimately establish useful conditional generalization or decision advantage. Learned individual affix shards, empirical opponent-event likelihood and long-horizon economic sufficiency remain open.

## Local execution

From `nanojev` using the same interpreter, `$plan` and `$base` that completed SC22:

```powershell
& $py -u -m tools.nanojev_sc22a_shim_smoke `
    --root "../runtime/reports/space-captain/SC22A-first" `
    --campaign-root "../runtime/reports/space-captain/SC22-first" `
    --ai16-plan $plan `
    --gs03-lineage "$base\GS03P2-prompt-bakeoff-01" "$base\GS03P-prompt-modes-01" "$base\GS03A-screen-01" "$base\GS03A-recovery-01" "$base\GS03-baseline-01" `
    --blocks 4 --modes component_probability trajectory --half-strength
```

344 calls (4 positions × 2 heads × 43 rows); no new campaigns, no training and no extra inference for the feature-space edits. Omit `--half-strength` for 264 calls. Use `--modes component_probability` to focus the strongest observed specialist, or `--math-only` with no lineage to inspect coverage and reference calculations without loading the model. A fresh output root is required. The historical loader verifies the actual readout and model identities and refuses missing lineage. Output `summary.json`, `plan.json`, `prompt-records.jsonl`, `records.json` and `representation-shards.json` under the requested runtime directory. A partial run leaves the completed prompt records; use a fresh root for a repeat, not an overwrite. No automatic production modification.

```powershell
$r = Get-Content "../runtime/reports/space-captain/SC22A-first/summary.json" -Raw | ConvertFrom-Json
$r.status
$r.modelCalls
$r.heldoutCoverage | ConvertTo-Json -Depth 8
$r.heldoutPrompt | ConvertTo-Json -Depth 8
$r.heldoutRepresentation | ConvertTo-Json -Depth 8
```

## Backend acceptance

25 targeted and retained tests passed, including foldover orthogonality and main-effect/two-factor separation, neutral/reversal/scaling, independent exact arithmetic, negative controls, and a frozen synthetic readout verifying additive-shard calibration/held-out separation. A math-only examination on the three archived exact-probability native decision positions completed 258 rows (3 × 2 × 43), with zero neural calls. Component probability had informative positive and negative effects; the trajectory probability was flat across this selected archived deck. This is a real limitation of those positions, not evidence against trajectory inference. The local full SC22 campaign has additional positions; actual held-out coverage is reported at run time. No live neural results were generated here. The frozen model and historical runtime feature caches remain local to the operator. No production admission or game-law changes.

## Executed live SC22A disposition (supersedes pending-live status above)

Operator report `SC22A-first/summary.json`, supplied as `Pasted text(20261211-075309).txt`; SHA-256 `937351f470474a1167b0aefde0ce091675b0ed7539b5870ffe94d083e26aadb6`. Status COMPLETE, 344 live model calls, 344 rows, zero exact historical training-prompt overlaps. Calibration: route and relief; held-out from shim calibration: recruit and reconnaissance. These are four positions from one campaign, not four independent worlds.

| Component probability examination | Explicit conditioning | Learned feature shim |
|---|---:|---:|
| Individual directions | 12/20 | 4/20 |
| Single-axis reversal | 6/10 | 3/10 |
| Strength increment | 12/20 | 4/20 |
| L8 and foldover combined | 22/28 | 24/28 |
| Unseen combinations | 5/8 | 7/8 |
| Main-effect signs | 5/10 | 2/10 |
| Exact-neutral array rows preserved | 0/4 | 0/4 |
| Scale-null preserved | 0/2 | 2/2 |
| Repeat preserved | 2/2 | 2/2 |

The 24/28 composition result includes 12/14 positive and 12/14 negative changes. Across the pooled single/array/unseen informative rows (not just the array), the learned path's reversed control was 9/56 and its shuffled control 24/56; constant-half 0/56. The original learned path itself was 35/56 on that same pooled set. Do not compare pooled controls to array-only denominators as though matched. Learned composition succeeds provisionally on this small sample, with weak single-axis control, poor strength response, and failed combined null preservation. The scale-null and repeat are automatic zero edits at the feature boundary, not independent demonstrations of semantic selectivity. The trajectory held-out reference was flat: no informative singles, array or unseen rows; learned trajectory preserved just 8/32 neutral array rows and 2/8 neutral unseen rows. Its directional competence is not established, and its spurious neutral responses are a negative finding. No production admission, independent-world or competitive superiority established. Preserve this positive composition evidence; do not interpret it as seven or five independently qualified faculties. See [SC22B](SC22B_CROSS_SPECIALIST_SHIM_BAKEOFF.md) for the expanded, label-free composition experiment.

## Later transfer evidence

Preserve the actual SC22A positive combination counts (24/28 array and 7/8 unseen) and negative individual/null counts. SC22B's wider live examination failed to establish reliable transfer, particularly strength sensitivity. [SC22C](SC22C_CONTEXT_DEPENDENT_SHIMS.md) records the later evidence, tests context-sensitive application rather than reinterpreting this narrow success, and retains SC18 production authority.
