# 0126 — Preservation-Constrained Directional Reconstruction and Correction Atlas

Research only. Original weights, 0124 references, 0125 trials and their seals remain read-only. No production promotion, certification or G3 unlock is authorized.

## Motivation and prior evidence

0125 completed with `NO_SAFE_IMPROVING_CANDIDATE`; no candidate saved and no fresh confirmation predictions. Single-step calibration found 0.0001, 0.001 and 0.0025 acceptable under the measured fit/development preservation gates. The 0.0025 single update changed 404,840,471 FP32 scalar weights. This does not establish globally invariant functionality.

The cumulative joint arm at radius 0.001 lowered development acquisition loss from 10.01932235 to 2.35163394 and ended at development KL 0.08033369, but lost a previously correct development decision and a G1 object. Its training KL fell from 0.22929431 at step 6 to 0.07917533 at step 12 while training acquisition loss fell from 4.74896772 to 2.24271473. The adaptive arms stopped when they could not find an admissible scale along their current joint gradient. The radius-0.0025 sequential fuzz correction lowered development KL from 1.71248572 to 0.53108366 and retained four generated correct answers by count; the historical summary did not establish the identity of the retained answers. These are the actual 0125 operator results, not a claim of certified mathematical acquisition.

0126 asks whether correction characteristics predict preservation of *individual* acquired functionality, and whether they can be used to navigate the preservation boundary. It is not another unrestricted radius sweep.

## Commands

Extract into the repository root. From `nanojev`:

```powershell
& $py -u -m tools.nanojev_gamer_v1_correction_atlas_0126 audit
& $py -u -m tools.nanojev_gamer_v1_correction_atlas_0126 selftest
& $py -u -m tools.nanojev_gamer_v1_correction_atlas_0126 run --device cuda
```

Requires installed 0124 and 0125 sources matching the completed 0125 identity, the original local cached Qwen, full reference tensors, selection lock, all 0125 fit receipts and `NO_SAFE_IMPROVING_CANDIDATE` result. 0125 source SHA-256 is `8c391f0c5fb1eb209b2679115eefcf4c95f1e89064f0d63d7a29f71dd7fe1835`, verified against the actual previous patch and live audit. Parent validation reuses actual 0125 context and reference checks. 0125 untouched confirmation may be used only after the 0126 winner is fixed; the audit refuses already present 0125 predictions or prediction lock. Operator-side access cannot be ruled out by a file guard.

Default radius 0.001, 12 proposed updates, repair radius cap twice current raw radius, aggregate KL 0.1. All full backbone scalar weights remain eligible, FP32, no adapter. Config is sealed. A smaller preliminary run can be started in a separate named output directory, e.g. `run --device cuda --steps 3 --output ../runtime/reports/gamer-v1/g1-g2-correction-atlas-0126-pilot`; it is not the matched 12-step bakeoff. Do not reuse output for changed config. Can run `prepare`, then `trial --arm G_combined` with matching config to isolate a live mechanism; `run` will reuse completed arm receipts. Incomplete arms restart with a new attempt directory, preserving incomplete journals. Each trial runs in a separate process. Default seven full final checkpoints, including failures: ~17 GB total plus journals and existing reference; CPU RAM and GPU requirements are significantly higher than a reader experiment. Finite-direction arms temporarily keep several full CPU gradient vectors and snapshots. Time per step is much greater than 0125 because actual generation and G1 evaluation are repeated for every nonlinear candidate. No measured live resource estimate is available.

## Seven experimental arms

| Arm | Method |
|---|---|
| A_joint_control | Reproduce fixed 0.001 joint acquisition + KL update; no correction, no intermediate rollback. |
| B_adaptive_weight | Increase joint KL weighting with budget consumption; compare one- and two-factor KL descent repairs. |
| C_margin_constraints | Target the worst relative positive original fit preservation margin; compare with KL descent. |
| D_projected | Remove components of actual proposed acquisition displacement along local aggregate-KL and individual-margin gradient constraints using a small Gram pseudoinverse. |
| E_multidirection_fuzz | Centered finite differences on full-weight KL, margin and acquisition directions; solve a regularized per-case response reconstruction and nonlinear line search. |
| F_targeted_g1 | Distill original frozen G1 raw object scores, top-64 absolute raw score drifts and original top-two score margins; also try individual margin correction. |
| G_combined | Combine G1, individual margin and KL directions with projection and finite-difference reconstruction. |

These are matched **proposal budgets**, not matched computation; repair attempts and wall time are recorded. Except A, joint raw proposal followed by independent candidate repairs starts from the same current weights. All candidate directions have full-weight access; D/G are sampled gradient constraints, not exact nullspaces of the model. E/G use a small coefficient solve on sampled full-weight directions, not a dense Jacobian over all 596 million parameters. The finite-difference response is per-fit-case square-root KL plus positive margin-deficit residuals; G1 uses a separate differentiable score/margin surrogate and an exact graph regression check. Its raw-score proxy is not proof of object admission margin equivalence. Actual G1 differentiability is explicitly checked and errors if disconnected. Real Qwen G1 gradient path is not locally verified.

## The matched correction experiment

At each step:

1. Evaluate and fingerprint the incoming committed state. Form raw acquisition update from the joint gradient (B has adaptive weighting).
2. Measure the *uncorrected* proposed state, including fit/dev choice IDs, margins, generated answers, loss, KL, preservation cases and G1 predictions.
3. Generate multiple independent corrective alternatives at the exact same no-correction state, each at two scales. Restore the exact no-correction tensor snapshot between alternatives. Preserve all candidate receipts, whether eligible, rejected or selected. The raw no-correction proposal is the within-step matched counterfactual.
4. Require no loss of the same correct fit answers or choices from the no-correction proposal, no more than 0.03 increase in fit acquisition loss relative to that proposal, an improvement in preservation priority, no original or previously committed fit decision/free-answer losses, fit mean KL <=0.1, and exact exposed G1 regression pass. Require progress vs the incoming committed fit loss. Among eligible repairs and the safe raw candidate, choose by fit free exact, choice exact, loss and KL. Dev is observed but not used in gradient generation or per-step acceptance. G1 exposed cases are correction controls, not independent confirmation.
5. Restore the chosen alternative and verify its exact full tensor fingerprint, or roll back to the incoming state. On rollback halve the next proposed radius; after three consecutive rollbacks stop that arm. The no-correction arm intentionally proceeds even when unsafe to provide a matched baseline. Delayed stability tracks the previous accepted correction's acquired answer identities through the next committed state (including a rollback if applicable).

Preservation recovery is `(KL_before - KL_after) / KL_before`, undefined if initial KL is effectively zero. Acquisition retention is intersection of the newly correct pre-correction IDs (relative to original backbone) with the post-correction correct IDs, divided by the number newly correct before correction. If no acquisition existed, retention is null, not 100%. All correct answers, newly acquired answers, newly lost answers, and recovered original preservation IDs are separately tracked. Same-count answer substitution is explicitly rejected on fitting cases. Development ID retention is measured, not enforced per-step. Final selection requires both fit and dev original-correct decision and generation retention, aggregate KL <=0.1, G1 pass, and at least one newly correct development choice or generated answer. An improvement in loss alone does not advance. Exact mathematical holdout requirements inherited from 0125: >=80% choices, >=60% free generation, measurable fresh gain, preservation and G1 gates. Only the fixed winner is predicted on the unused 0125 confirmation, using a separate guarded prediction process. 0124 blind data are exposed regression data, not new confirmation. No winner leaves confirmation untouched.

## Permanent correction atlas

Every attempt records before/after full-model parameter fingerprints; actual FP32 L2, changed scalar count, max absolute delta, per-layer changed count and energy fraction; full-weight directional delta hash; acquisition and KL gradient alignment; first-order predicted vs observed loss/KL change; finite-difference predicted vs observed response at actual applied scale; exact acquisition and preservation identity transitions; raw and repaired model observations; G1 graph details; chosen/rejected status; requested correction scale and coefficient recipe; post-selection fingerprint and next-step stability. The atlas retains negative evidence. `--retain-deltas` additionally writes exact complete candidate and committed model states (not rounded deltas); this can require hundreds of GB or more. Default records exact hashes/recipes and final full checkpoint per arm, not intermediate exact weight files; hashes alone cannot reconstruct an intermediate model. Rejected partial attempts of interrupted arms remain on disk but are not included in completed-arm aggregate statistics.

Aggregate `correction-atlas.json` includes paired recovery/retention, Pearson correlations pooled and per-arm, within-same-parent centered correlations (controls common starting model and step), layer energy correlations, first-order prediction MAE and sign agreement, and grouped leave-one-arm-out ridge predictions of continuous dev recovery, acquisition loss change and free-answer retention where defined. Report observation counts, undefined metrics, prediction MAE versus train-mean baseline, and held-out predictions. A candidate's correlation is not proof of causal mechanism; arms reuse the same prompts, proposals share model states, and within-arm temporal dependence remains. The predictor is a diagnostic exploratory model, not automatically used to choose corrections. Small samples or missing acquired answers may make correlation and predictive performance undefined. The next campaign can use predictive features only after additional independent validation. Matched branching, not pooled correlation alone, provides the controlled evidence for a correction's immediate measured effect.

Output `runtime/reports/gamer-v1/g1-g2-correction-atlas-0126/`:

- `identity.json`, `arms/<arm>/attempt-*/initial.json`, `step-*.json`, per-candidate JSON receipts.
- `arms/<arm>/checkpoint.pt`, `fit.json` with complete journal SHA-256 receipts.
- `selection.json`, optional `predictions.json` and `prediction-lock.json`, optional `confirmation-result.json`.
- `correction-atlas.json` and consolidated `result.json`.

No separate JSON download. Reference, source and prior evidence locks are checked. Completed arm and selection receipts are validated before reuse. Python answer-access hook inherited from 0124 is not an OS sandbox.

## Verification

Local selftest passed on CPU with actual small torch tensors: same-count swaps rejected, undefined retention null, preservation gates, projection with two nonorthogonal independent constraints, actual layerwise displacement and state restoration, centered finite differences, degenerate correlation handling, seven-arm real trial journal lifecycle on deterministic tiny-model fixture objectives, completed trial reuse, selection lock, atlas construction including finite-difference prediction error, and journal tamper refusal. Source syntax compilation passed. The actual 0125 source was inspected and hash matched live evidence. The installed 0124 source/model cache and actual CUDA run are unavailable locally; live reference loading, Qwen/G1 gradient execution, resource use and scientific results are not claimed verified. The full-width solver is a bounded experimental pilot, not a guarantee of universal preservation.
